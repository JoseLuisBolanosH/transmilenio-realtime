"""Load a static GTFS zip into PostgreSQL.

Every file of the zip becomes a table with one TEXT column per header column: this is the raw landing
layer, it keeps the data exactly as published. The new tables are built in <schema>_staging and replace
<schema> in the same transaction, so a query never sees a half-loaded schedule, and a failed load leaves
the previous schedule untouched. Every load is recorded in <schema>_meta.feed_versions.
See docs/adr/0003-static-schedule-load.md.
"""

from __future__ import annotations

import hashlib
import logging
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from tm_rt.schedule.gtfs_zip import (
    GtfsFile,
    GtfsFormatError,
    detect_encoding,
    iter_rows,
    list_files,
    missing_files,
    published_at,
    read_header,
)

log = logging.getLogger("tm_rt")

# Indexes for the joins the pipeline needs (created only when the columns exist).
INDEXES: dict[str, list[tuple[str, ...]]] = {
    "routes": [("route_id",)],
    "stops": [("stop_id",)],
    "trips": [("trip_id",), ("route_id",), ("service_id",)],
    "stop_times": [("trip_id", "stop_sequence"), ("stop_id",)],
    "calendar": [("service_id",)],
    "calendar_dates": [("service_id", "date")],
}


@dataclass
class LoadResult:
    status: str  # "loaded" or "skipped" (this exact file is already the current schedule)
    file_name: str
    sha256: str
    version_id: int | None = None
    row_counts: dict[str, int] = field(default_factory=dict)
    repaired_rows: dict[str, int] = field(default_factory=dict)  # rows padded or cut to fit the header
    encodings: dict[str, str] = field(default_factory=dict)  # files that were not UTF-8
    seconds: float = 0.0


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_meta(cur: psycopg.Cursor, meta_schema: str) -> None:
    meta = sql.Identifier(meta_schema)
    cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(meta))
    cur.execute(
        sql.SQL(
            """
            CREATE TABLE IF NOT EXISTS {}.feed_versions (
                version_id    bigserial PRIMARY KEY,
                target_schema text        NOT NULL,
                file_name     text        NOT NULL,
                sha256        text        NOT NULL,
                published_at  timestamptz,
                loaded_at     timestamptz NOT NULL DEFAULT now(),
                is_current    boolean     NOT NULL DEFAULT false,
                row_counts    jsonb       NOT NULL,
                notes         jsonb       NOT NULL DEFAULT '{{}}',
                load_seconds  numeric
            )
            """
        ).format(meta)
    )
    cur.execute(
        sql.SQL(
            "CREATE UNIQUE INDEX IF NOT EXISTS feed_versions_one_current "
            "ON {}.feed_versions (target_schema) WHERE is_current"
        ).format(meta)
    )


def current_version(cur: psycopg.Cursor, schema: str) -> tuple | None:
    """(version_id, file_name, sha256, published_at, loaded_at, row_counts) of the loaded schedule."""
    cur.execute(
        sql.SQL(
            "SELECT version_id, file_name, sha256, published_at, loaded_at, row_counts "
            "FROM {}.feed_versions WHERE target_schema = %s AND is_current"
        ).format(sql.Identifier(f"{schema}_meta")),
        (schema,),
    )
    return cur.fetchone()


def _copy_fast(cur: psycopg.Cursor, zf: zipfile.ZipFile, gfile: GtfsFile, table: sql.Composable) -> int:
    """Stream the file's bytes straight into COPY. Fast, but needs clean UTF-8 CSV."""
    query = sql.SQL("COPY {} FROM STDIN WITH (FORMAT csv, HEADER true)").format(table)
    with cur.copy(query) as copy, zf.open(gfile.member) as handle:
        while chunk := handle.read(1 << 20):
            copy.write(chunk)
    return cur.rowcount


def _copy_repairing(
    cur: psycopg.Cursor,
    zf: zipfile.ZipFile,
    gfile: GtfsFile,
    table: sql.Composable,
    width: int,
    encoding: str,
) -> tuple[int, int]:
    """Parse the file row by row: decode it, skip blank lines, pad or cut rows to the header width."""
    rows = repaired = 0
    with cur.copy(sql.SQL("COPY {} FROM STDIN").format(table)) as copy:
        for row in iter_rows(zf, gfile.member, encoding):
            if len(row) != width:
                repaired += 1
                row = (row + [""] * width)[:width]
            copy.write_row([value if value != "" else None for value in row])
            rows += 1
    return rows, repaired


def load_gtfs(
    conn: psycopg.Connection, zip_path: str | Path, *, schema: str = "gtfs", force: bool = False
) -> LoadResult:
    """Load zip_path as the current schedule in `schema`. The connection must be in autocommit mode."""
    path = Path(zip_path)
    started = time.monotonic()
    result = LoadResult(status="loaded", file_name=path.name, sha256=file_sha256(path))
    staging, meta = f"{schema}_staging", f"{schema}_meta"

    with conn.transaction(), conn.cursor() as cur:
        # One load at a time: a second loader waits here until the first one finishes.
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"tm_rt.load:{schema}",))
        ensure_meta(cur, meta)
        current = current_version(cur, schema)
        if current and current[2] == result.sha256 and not force:
            result.status, result.version_id = "skipped", current[0]
            return result

        cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(staging)))
        cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(staging)))

        with zipfile.ZipFile(path) as zf:
            files = list_files(zf)
            missing = missing_files(f.table for f in files)
            if missing:
                raise GtfsFormatError(f"{path.name} is missing {', '.join(missing)}")
            for gfile in files:
                _load_file(conn, cur, zf, gfile, staging, result)

        _create_indexes(cur, staging, result.row_counts)

        # The swap: the old schedule disappears and the new one takes its place in one step.
        cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
        cur.execute(
            sql.SQL("ALTER SCHEMA {} RENAME TO {}").format(sql.Identifier(staging), sql.Identifier(schema))
        )
        result.seconds = round(time.monotonic() - started, 1)
        cur.execute(
            sql.SQL(
                "UPDATE {}.feed_versions SET is_current = false WHERE target_schema = %s AND is_current"
            ).format(sql.Identifier(meta)),
            (schema,),
        )
        cur.execute(
            sql.SQL(
                "INSERT INTO {}.feed_versions (target_schema, file_name, sha256, published_at, "
                "is_current, row_counts, notes, load_seconds) "
                "VALUES (%s, %s, %s, %s, true, %s, %s, %s) RETURNING version_id"
            ).format(sql.Identifier(meta)),
            (
                schema,
                result.file_name,
                result.sha256,
                published_at(path),
                Jsonb(result.row_counts),
                Jsonb({"repaired_rows": result.repaired_rows, "encodings": result.encodings}),
                result.seconds,
            ),
        )
        row = cur.fetchone()
        result.version_id = row[0] if row else None
    return result


def _load_file(
    conn: psycopg.Connection,
    cur: psycopg.Cursor,
    zf: zipfile.ZipFile,
    gfile: GtfsFile,
    staging: str,
    result: LoadResult,
) -> None:
    columns = read_header(zf, gfile.member)
    table = sql.Identifier(staging, gfile.table)
    cur.execute(
        sql.SQL("CREATE TABLE {} ({})").format(
            table, sql.SQL(", ").join(sql.SQL("{} text").format(sql.Identifier(c)) for c in columns)
        )
    )
    try:
        with conn.transaction():  # a savepoint: a failed COPY is undone without losing the rest
            rows = _copy_fast(cur, zf, gfile, table)
    except psycopg.errors.DataError as exc:
        log.warning("%s: %s; loading it row by row", gfile.member, str(exc).splitlines()[0])
        encoding = detect_encoding(zf, gfile.member)
        with conn.transaction():
            rows, repaired = _copy_repairing(cur, zf, gfile, table, len(columns), encoding)
        if repaired:
            result.repaired_rows[gfile.table] = repaired
        if encoding != "utf-8-sig":
            result.encodings[gfile.table] = encoding
    result.row_counts[gfile.table] = rows
    log.info("%-18s %12s rows", gfile.table, f"{rows:,}")


def _create_indexes(cur: psycopg.Cursor, staging: str, tables: dict[str, int]) -> None:
    for table, column_sets in INDEXES.items():
        if table not in tables:
            continue
        cur.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s",
            (staging, table),
        )
        existing = {name for (name,) in cur.fetchall()}
        for columns in column_sets:
            if set(columns) <= existing:
                cur.execute(
                    sql.SQL("CREATE INDEX ON {} ({})").format(
                        sql.Identifier(staging, table), sql.SQL(", ").join(map(sql.Identifier, columns))
                    )
                )
        cur.execute(sql.SQL("ANALYZE {}").format(sql.Identifier(staging, table)))
