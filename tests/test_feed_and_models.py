import gzip

from conftest import FEED_TS, alert, feed, vehicle

from tm_rt.feed import decode
from tm_rt.models import alert_records, position_fields, validate_position


def test_decode_plain_and_gzip():
    raw = feed([vehicle()])
    assert decode(raw).header.timestamp == FEED_TS
    assert len(decode(gzip.compress(raw)).entity) == 1


def test_position_fields_flattens_entity():
    entity = decode(feed([vehicle()])).entity[0]
    fields = position_fields(entity, FEED_TS, FEED_TS + 5, "live")
    assert fields["vehicle_id"] == "10156"
    assert fields["route_id"] == "14053"
    assert fields["stop_sequence"] == 9
    assert fields["vehicle_ts"] == FEED_TS - 60
    assert fields["license_plate"] == "TUO124"


def _validate(entity, settings):
    fields = position_fields(decode(feed([entity])).entity[0], FEED_TS, FEED_TS, "live")
    return validate_position(fields, settings)


def test_valid_report(settings):
    record, reason = _validate(vehicle(), settings)
    assert reason is None
    assert record.vehicle_id == "10156"
    assert record.model_dump()["schema_version"] == 1


def test_stale_report_goes_to_dlq(settings):
    # one real report was 76 days old
    _, reason = _validate(vehicle(ts=FEED_TS - 76 * 86400), settings)
    assert reason == "stale"


def test_future_report_goes_to_dlq(settings):
    _, reason = _validate(vehicle(ts=FEED_TS + 3600), settings)
    assert reason == "future_timestamp"


def test_out_of_area(settings):
    _, reason = _validate(vehicle(lat=6.25, lon=-75.56), settings)  # Medellin
    assert reason == "out_of_area"


def test_missing_trip(settings):
    _, reason = _validate(vehicle(trip=None, route=None), settings)
    assert reason == "missing_trip"


def test_missing_position(settings):
    _, reason = _validate(vehicle(lat=None), settings)
    assert reason == "missing_position"


def test_zero_latitude_sentinel(settings):
    # seen in the real feed: lat 0.0, lon -79.4887
    _, reason = _validate(vehicle(lat=0.0, lon=-79.4887466430664), settings)
    assert reason == "missing_position"


def test_missing_timestamp(settings):
    _, reason = _validate(vehicle(ts=0), settings)
    assert reason == "missing_timestamp"


def test_alert_records():
    records = alert_records(decode(feed([alert()])), FEED_TS, FEED_TS, "live")
    assert len(records) == 1
    rec = records[0]
    assert rec["effect"] == "DETOUR"
    assert rec["informed_entities"] == [{"route_id": "10258", "stop_id": "52087", "trip_id": None}]
    assert rec["header_text"] == "TP-73 GAITAN"
