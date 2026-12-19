"""Command line for the static schedule.

tm-schedule download                    get GTFS.zip when manifest.json announces a new version
tm-schedule profile [ZIP] [--out FILE]  describe the files of a GTFS zip (Markdown)
tm-schedule load [ZIP] [--force]        load it into PostgreSQL as the current schedule
tm-schedule status                      show the schedule version loaded in PostgreSQL
ZIP defaults to the newest zip in data/gtfs.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import psycopg
import requests
from psycopg.conninfo import conninfo_to_dict

from tm_rt.config import Settings
from tm_rt.feed import FeedClient
from tm_rt.schedule.download import download_gtfs
from tm_rt.schedule.gtfs_zip import GtfsFormatError
from tm_rt.schedule.load import current_version, load_gtfs
from tm_rt.schedule.profile import profile_zip, to_markdown

log = logging.getLogger("tm_rt")


def latest_zip(folder: str | Path) -> Path | None:
    """Newest zip in the folder. GTFS_<UTC time>.zip names sort in time order."""
    zips = sorted(Path(folder).glob("*.zip"))
    return zips[-1] if zips else None


def where(dsn: str) -> str:
    """host:port/database of a connection string, without the password (safe to print)."""
    parts = conninfo_to_dict(dsn)
    return f"{parts.get('host', 'localhost')}:{parts.get('port', 5432)}/{parts.get('dbname', '')}"


def _zip_argument(settings: Settings, value: str | None) -> Path:
    path = Path(value) if value else latest_zip(settings.gtfs_dir)
    if path is None or not path.exists():
        raise GtfsFormatError(
            f"no GTFS zip found (looked for {value or settings.gtfs_dir + '/*.zip'}); "
            "run `tm-schedule download` or pass the path of a zip"
        )
    return path


def cmd_download(settings: Settings) -> None:
    client = FeedClient(settings.feed_base_url, settings.http_timeout_s)
    path, new = download_gtfs(client, settings.gtfs_dir)
    size = path.stat().st_size / 1e6
    log.info("%s %s (%.1f MB)", "downloaded" if new else "already have", path, size)


def cmd_profile(settings: Settings, zip_arg: str | None, out: str | None) -> None:
    path = _zip_argument(settings, zip_arg)
    log.info("profiling %s (large files take a minute)...", path)
    text = to_markdown(profile_zip(path))
    if out:
        # newline="\n": LF line endings on every OS (Windows would write CRLF, and the
        # mixed-line-ending hook would stop the commit)
        Path(out).write_text(text, encoding="utf-8", newline="\n")
        log.info("wrote %s", out)
    else:
        print(text)


def cmd_load(settings: Settings, zip_arg: str | None, force: bool) -> None:
    path = _zip_argument(settings, zip_arg)
    log.info("loading %s into %s (schema %s)", path, where(settings.pg_dsn), settings.pg_schema)
    with psycopg.connect(settings.pg_dsn, autocommit=True) as conn:
        result = load_gtfs(conn, path, schema=settings.pg_schema, force=force)
    if result.status == "skipped":
        log.info(
            "%s is already the current schedule (version %s); use --force to reload",
            path.name,
            result.version_id,
        )
        return
    total = sum(result.row_counts.values())
    log.info("loaded version %s: %s rows in %.1f s", result.version_id, f"{total:,}", result.seconds)
    for table, rows in result.repaired_rows.items():
        log.warning("%s: %s rows did not match the header and were padded or cut", table, rows)
    for table, encoding in result.encodings.items():
        log.warning("%s: not UTF-8, read as %s", table, encoding)


def cmd_status(settings: Settings) -> None:
    with psycopg.connect(settings.pg_dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("SELECT to_regclass(%s)", (f"{settings.pg_schema}_meta.feed_versions",))
        row = cur.fetchone()
        current = current_version(cur, settings.pg_schema) if row and row[0] else None
    if current is None:
        log.info("no schedule loaded yet in %s; run `tm-schedule load`", where(settings.pg_dsn))
        return
    version_id, file_name, _sha256, _published, loaded, counts = current
    log.info("current schedule: version %s, %s, loaded %s", version_id, file_name, f"{loaded:%Y-%m-%d %H:%M}")
    for table, rows in sorted(counts.items()):
        log.info("  %-18s %12s rows", table, f"{rows:,}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="tm-schedule", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("download", help="download GTFS.zip if there is a new version")
    prof = sub.add_parser("profile", help="describe a GTFS zip")
    prof.add_argument("zip", nargs="?", help="path of the zip (default: newest in data/gtfs)")
    prof.add_argument("--out", help="write the Markdown report to this file")
    load = sub.add_parser("load", help="load a GTFS zip into PostgreSQL")
    load.add_argument("zip", nargs="?", help="path of the zip (default: newest in data/gtfs)")
    load.add_argument("--force", action="store_true", help="reload even if it is already the current version")
    sub.add_parser("status", help="show the loaded schedule version")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings.from_env()
    try:
        if args.command == "download":
            cmd_download(settings)
        elif args.command == "profile":
            cmd_profile(settings, args.zip, args.out)
        elif args.command == "load":
            cmd_load(settings, args.zip, args.force)
        else:
            cmd_status(settings)
    except GtfsFormatError as exc:
        log.error("%s", exc)
        sys.exit(1)
    except requests.RequestException as exc:
        log.error("could not download from %s: %s", settings.feed_base_url, exc)
        sys.exit(1)
    except psycopg.OperationalError as exc:
        log.error(
            "cannot connect to PostgreSQL at %s (is `docker compose up -d postgres` running?): %s",
            where(settings.pg_dsn),
            str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
