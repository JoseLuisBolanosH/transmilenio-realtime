"""Helpers that build small, synthetic GTFS-Realtime messages for tests.

The shapes copy what the real TransMilenio feed sends (see docs/data-profile.md).
"""

from __future__ import annotations

import gzip

import pytest
from google.transit import gtfs_realtime_pb2

from tm_rt.config import Settings
from tm_rt.feed import Snapshot

FEED_TS = 1795004392  # 2026-11-18 12:19:52 UTC


def vehicle(
    entity_id="10156",
    ts=FEED_TS - 60,
    lat=4.5854,
    lon=-74.0949,
    trip="TTABA0652.15.12462",
    route="14053",
    stop="61871",
    seq=9,
    label="D0156",
    plate="TUO124",
):
    e = gtfs_realtime_pb2.FeedEntity()
    e.id = entity_id
    v = e.vehicle
    if trip:
        v.trip.trip_id = trip
        v.trip.start_time = "07:18:52"
        v.trip.start_date = "20261118"
    if route:
        v.trip.route_id = route
    if lat is not None:
        v.position.latitude = lat
        v.position.longitude = lon
    v.current_stop_sequence = seq
    if ts:
        v.timestamp = ts
    v.stop_id = stop
    if entity_id:
        v.vehicle.id = entity_id
    v.vehicle.label = label
    v.vehicle.license_plate = plate
    return e


def alert(alert_id="197056", route="10258", stop="52087"):
    e = gtfs_realtime_pb2.FeedEntity()
    e.id = alert_id
    a = e.alert
    period = a.active_period.add()
    period.start, period.end = 1791934257, 1794997083
    ie = a.informed_entity.add()
    ie.route_id, ie.stop_id = route, stop
    a.cause = gtfs_realtime_pb2.Alert.UNKNOWN_CAUSE
    a.effect = gtfs_realtime_pb2.Alert.DETOUR
    a.header_text.translation.add(text="TP-73 GAITAN", language="es")
    a.description_text.translation.add(text="Novedad en la operacion", language="es")
    return e


def feed(entities, header_ts=FEED_TS) -> bytes:
    msg = gtfs_realtime_pb2.FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = header_ts
    for e in entities:
        msg.entity.append(e)
    return msg.SerializeToString()


def snapshot(raw: bytes, kind="positions", fetched_at=FEED_TS + 10, source="replay", gz=False) -> Snapshot:
    return Snapshot(kind=kind, raw=gzip.compress(raw) if gz else raw, fetched_at=fetched_at, source=source)


@pytest.fixture
def settings() -> Settings:
    return Settings()


# --- Static GTFS (milestone 2) ---------------------------------------------------------------

MINI_GTFS = {
    "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n"
    "TM,TransMilenio,https://www.transmilenio.gov.co,America/Bogota\n",
    "routes.txt": "route_id,agency_id,route_short_name,route_long_name,route_type\n"
    "14053,TM,B12,Portal Norte - Calle 76,3\n"
    "10258,TM,C17,Portal Sur - Las Aguas,3\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n"
    "61871,Calle 76,4.6658,-74.0567\n"
    "52087,Las Aguas,4.6026,-74.0669\n",
    "trips.txt": "route_id,service_id,trip_id,trip_headsign\n"
    "14053,LV,TTABA0652.15.12462,\n"
    "10258,LV,TTABA0700.01.10001,\n",
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
    "TTABA0652.15.12462,07:18:52,07:18:52,61871,1\n"
    "TTABA0652.15.12462,07:31:10,07:31:10,52087,2\n"
    "TTABA0700.01.10001,23:58:00,23:58:00,52087,1\n"
    "TTABA0700.01.10001,24:06:30,24:06:30,61871,2\n",
    "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
    "start_date,end_date\n"
    "LV,1,1,1,1,1,0,0,20261101,20261231\n",
}


def make_gtfs_zip(path, changes=None, drop=(), folder="", raw=None):
    """Write a small GTFS zip. `changes` replaces file texts, `drop` removes files,
    `raw` adds files as exact bytes (to test BOMs, CRLF and other encodings)."""
    import zipfile

    files = {**MINI_GTFS, **(changes or {})}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in files.items():
            if name not in drop:
                zf.writestr(folder + name, text)
        for name, data in (raw or {}).items():
            zf.writestr(folder + name, data)
    return path


@pytest.fixture
def pg_conn():
    """A connection to the test PostgreSQL. Skips the test when no server is running,
    unless TM_REQUIRE_PG=1 (set in CI, so the tests can never be skipped there by mistake)."""
    import os

    import psycopg

    dsn = os.environ.get("TM_TEST_PG_DSN", "postgresql://tm:tm@localhost:5432/transmilenio")
    try:
        conn = psycopg.connect(dsn, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        if os.environ.get("TM_REQUIRE_PG") == "1":
            raise
        pytest.skip("PostgreSQL is not running (docker compose up -d postgres)")
    yield conn
    conn.close()


@pytest.fixture
def pg_schema(pg_conn):
    """A throwaway schema name; its tables are dropped after the test."""
    import uuid

    from psycopg import sql

    name = f"test_{uuid.uuid4().hex[:8]}"
    yield name
    for schema in (name, f"{name}_staging", f"{name}_meta"):
        pg_conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
