"""Records sent to Kafka, and the validation rules for vehicle positions."""

from __future__ import annotations

from pydantic import BaseModel, ValidationError

from tm_rt.config import Settings

SCHEMA_VERSION = 1


class VehiclePosition(BaseModel):
    """One vehicle report, as published to tm.positions.v1."""

    schema_version: int = SCHEMA_VERSION
    vehicle_id: str
    vehicle_label: str | None = None
    license_plate: str | None = None
    trip_id: str
    route_id: str
    start_date: str | None = None  # YYYYMMDD, service day of the trip
    start_time: str | None = None  # HH:MM:SS, can be > 24:00 for late trips
    stop_id: str | None = None
    stop_sequence: int | None = None
    lat: float
    lon: float
    vehicle_ts: int  # when the bus reported (event time, unix seconds)
    feed_ts: int  # feed header timestamp
    ingest_ts: int  # when we processed it
    source: str  # "live" or "replay"


def _or_none(value):
    return value if value not in ("", 0) else None


def position_fields(entity, feed_ts: int, ingest_ts: int, source: str) -> dict:
    """Flatten a FeedEntity with a vehicle into a plain dict (no validation yet)."""
    v = entity.vehicle
    return {
        "vehicle_id": v.vehicle.id or entity.id or None,
        "vehicle_label": _or_none(v.vehicle.label),
        "license_plate": _or_none(v.vehicle.license_plate),
        "trip_id": _or_none(v.trip.trip_id),
        "route_id": _or_none(v.trip.route_id),
        "start_date": _or_none(v.trip.start_date),
        "start_time": _or_none(v.trip.start_time),
        "stop_id": _or_none(v.stop_id),
        "stop_sequence": v.current_stop_sequence if v.HasField("current_stop_sequence") else None,
        "lat": v.position.latitude if v.HasField("position") else None,
        "lon": v.position.longitude if v.HasField("position") else None,
        "vehicle_ts": v.timestamp or None,
        "feed_ts": feed_ts,
        "ingest_ts": ingest_ts,
        "source": source,
    }


def validate_position(fields: dict, settings: Settings) -> tuple[VehiclePosition | None, str | None]:
    """Return (record, None) when valid, or (None, reason) when it must go to the DLQ."""
    if not fields.get("vehicle_id"):
        return None, "missing_vehicle_id"
    if not fields.get("trip_id") or not fields.get("route_id"):
        return None, "missing_trip"
    lat, lon = fields.get("lat"), fields.get("lon")
    # The real feed sometimes sends latitude 0 with longitude -79.49 (a point in the Pacific).
    if lat is None or lon is None or lat == 0 or lon == 0:
        return None, "missing_position"
    if not (settings.lat_min <= lat <= settings.lat_max and settings.lon_min <= lon <= settings.lon_max):
        return None, "out_of_area"
    ts = fields.get("vehicle_ts")
    if not ts:
        return None, "missing_timestamp"
    age = fields["feed_ts"] - ts
    if age > settings.max_age_s:
        return None, "stale"
    if age < -settings.max_future_s:
        return None, "future_timestamp"
    try:
        return VehiclePosition(**fields), None
    except ValidationError:
        return None, "schema_error"


def alert_records(message, feed_ts: int, ingest_ts: int, source: str) -> list[dict]:
    """Flatten the alerts of a FeedMessage, one dict per alert."""
    from google.transit import gtfs_realtime_pb2

    def first_text(translated) -> str | None:
        return translated.translation[0].text if translated.translation else None

    records = []
    for entity in message.entity:
        if not entity.HasField("alert"):
            continue
        a = entity.alert
        records.append(
            {
                "schema_version": SCHEMA_VERSION,
                "alert_id": entity.id,
                "cause": gtfs_realtime_pb2.Alert.Cause.Name(a.cause),
                "effect": gtfs_realtime_pb2.Alert.Effect.Name(a.effect),
                "header_text": first_text(a.header_text),
                "description_text": first_text(a.description_text),
                "url": first_text(a.url),
                "active_periods": [{"start": p.start or None, "end": p.end or None} for p in a.active_period],
                "informed_entities": [
                    {
                        "route_id": ie.route_id or None,
                        "stop_id": ie.stop_id or None,
                        "trip_id": ie.trip.trip_id if ie.HasField("trip") else None,
                    }
                    for ie in a.informed_entity
                ],
                "feed_ts": feed_ts,
                "ingest_ts": ingest_ts,
                "source": source,
            }
        )
    return records
