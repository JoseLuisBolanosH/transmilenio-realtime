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
