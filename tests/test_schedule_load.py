"""Loading GTFS zips into PostgreSQL. Needs a running server: docker compose up -d postgres."""

import pytest
from conftest import make_gtfs_zip
from psycopg import sql

from tm_rt.schedule.gtfs_zip import GtfsFormatError
from tm_rt.schedule.load import current_version, load_gtfs

pytestmark = pytest.mark.postgres


def count(conn, schema, table):
    query = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(schema, table))
    return conn.execute(query).fetchone()[0]


def test_load_creates_one_text_table_per_file(pg_conn, pg_schema, tmp_path):
    path = make_gtfs_zip(tmp_path / "GTFS_20261217T091944Z.zip")
    result = load_gtfs(pg_conn, path, schema=pg_schema)

    assert result.status == "loaded" and result.version_id is not None
    assert result.row_counts == {
        "agency": 1,
        "calendar": 1,
        "routes": 2,
        "stop_times": 4,
        "stops": 2,
        "trips": 2,
    }
    assert count(pg_conn, pg_schema, "stop_times") == 4
    # Values stay exactly as published, including times after midnight; empty cells become NULL.
    late = pg_conn.execute(
        sql.SQL("SELECT arrival_time FROM {} WHERE stop_sequence = '2' AND trip_id LIKE 'TTABA0700%'").format(
            sql.Identifier(pg_schema, "stop_times")
        )
    ).fetchone()
    assert late == ("24:06:30",)
    headsign = pg_conn.execute(
        sql.SQL("SELECT trip_headsign FROM {}").format(sql.Identifier(pg_schema, "trips"))
    )
    assert {row[0] for row in headsign} == {None}
    # The join indexes exist
    indexes = pg_conn.execute(
        "SELECT indexdef FROM pg_indexes WHERE schemaname = %s AND tablename = 'stop_times'", (pg_schema,)
    ).fetchall()
    assert any("(trip_id, stop_sequence)" in row[0] for row in indexes)
    # The load is recorded as the current version
    with pg_conn.cursor() as cur:
        version = current_version(cur, pg_schema)
    assert version is not None and version[1] == path.name and version[5]["trips"] == 2


def test_same_file_is_skipped_and_new_version_replaces_the_old(pg_conn, pg_schema, tmp_path):
    first = make_gtfs_zip(tmp_path / "GTFS_20261216T091944Z.zip")
    v1 = load_gtfs(pg_conn, first, schema=pg_schema)
    assert load_gtfs(pg_conn, first, schema=pg_schema).status == "skipped"
    assert load_gtfs(pg_conn, first, schema=pg_schema, force=True).status == "loaded"

    second = make_gtfs_zip(
        tmp_path / "GTFS_20261217T091944Z.zip",
        changes={
            "routes.txt": "route_id,agency_id,route_short_name,route_long_name,route_type\n1,TM,A,A,3\n"
        },
    )
    v3 = load_gtfs(pg_conn, second, schema=pg_schema)
    assert count(pg_conn, pg_schema, "routes") == 1
    meta = sql.Identifier(f"{pg_schema}_meta", "feed_versions")
    rows = pg_conn.execute(
        sql.SQL("SELECT version_id, is_current FROM {} ORDER BY 1").format(meta)
    ).fetchall()
    assert len(rows) == 3 and [current for _, current in rows] == [False, False, True]
    assert rows[-1][0] == v3.version_id != v1.version_id
    staging = pg_conn.execute("SELECT to_regnamespace(%s)", (f"{pg_schema}_staging",)).fetchone()
    assert staging == (None,)  # the staging schema was renamed, nothing is left behind


def test_failed_load_keeps_the_current_schedule(pg_conn, pg_schema, tmp_path):
    good = make_gtfs_zip(tmp_path / "GTFS_20261216T091944Z.zip")
    load_gtfs(pg_conn, good, schema=pg_schema)
    broken = make_gtfs_zip(tmp_path / "GTFS_20261217T091944Z.zip", drop=("stop_times.txt",))
    with pytest.raises(GtfsFormatError, match="missing stop_times.txt"):
        load_gtfs(pg_conn, broken, schema=pg_schema)
    assert count(pg_conn, pg_schema, "stop_times") == 4
    with pg_conn.cursor() as cur:
        assert current_version(cur, pg_schema)[1] == good.name


def test_messy_files_are_repaired_row_by_row(pg_conn, pg_schema, tmp_path):
    stops = "stop_id,stop_name,stop_lat,stop_lon\r\n61871,Usaquén,4.69,-74.03\r\n52087,Las Aguas,4.60\r\n\r\n"
    trips = "route_id,service_id,trip_id\n14053,LV,T1,extra,\n10258,LV,T2\n"
    path = make_gtfs_zip(
        tmp_path / "messy.zip",
        drop=("stops.txt", "trips.txt"),
        raw={"stops.txt": stops.encode("cp1252"), "trips.txt": trips.encode()},
    )
    result = load_gtfs(pg_conn, path, schema=pg_schema)

    assert result.row_counts["stops"] == 2 and result.row_counts["trips"] == 2
    assert result.repaired_rows == {"stops": 1, "trips": 1}
    assert result.encodings == {"stops": "cp1252"}
    names = pg_conn.execute(
        sql.SQL("SELECT stop_name, stop_lon FROM {} ORDER BY stop_id DESC").format(
            sql.Identifier(pg_schema, "stops")
        )
    ).fetchall()
    assert names == [("Usaquén", "-74.03"), ("Las Aguas", None)]
