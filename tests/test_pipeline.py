from conftest import FEED_TS, alert, feed, snapshot, vehicle

from tm_rt.archive import RawArchive
from tm_rt.dedupe import LatestByVehicle
from tm_rt.pipeline import AlertsPipeline, PositionsPipeline
from tm_rt.sinks import MemorySink


def test_dedupe_keeps_only_newer_reports():
    d = LatestByVehicle()
    assert d.is_new("bus1", 100)
    assert not d.is_new("bus1", 100)  # same report again
    assert not d.is_new("bus1", 90)  # older report
    assert d.is_new("bus1", 130)
    assert len(d) == 1


def make(settings, **kw):
    sink = MemorySink()
    return PositionsPipeline(settings, sink, clock=lambda: FEED_TS + 20, **kw), sink


def test_publishes_valid_and_routes_invalid_to_dlq(settings):
    pipe, sink = make(settings)
    raw = feed([vehicle("a"), vehicle("b", ts=FEED_TS - 76 * 86400), vehicle("c", lat=6.2, lon=-75.5)])
    health = pipe.process(snapshot(raw))

    assert health["changed"] and health["published"] == 1 and health["invalid"] == 2
    assert health["invalid_reasons"] == {"stale": 1, "out_of_area": 1}
    positions = sink.by_topic(settings.topic_positions)
    assert [p["vehicle_id"] for p in positions] == ["a"]
    assert {m["reason"] for m in sink.by_topic(settings.topic_dlq)} == {"stale", "out_of_area"}
    assert len(sink.by_topic(settings.topic_health)) == 1


def test_messages_are_keyed_by_vehicle(settings):
    pipe, sink = make(settings)
    pipe.process(snapshot(feed([vehicle("a"), vehicle("b")])))
    keys = [k for t, k, _ in sink.messages if t == settings.topic_positions]
    assert keys == ["a", "b"]


def test_identical_snapshot_is_skipped(settings):
    pipe, sink = make(settings)
    raw = feed([vehicle("a")])
    pipe.process(snapshot(raw, fetched_at=FEED_TS + 10))
    health = pipe.process(snapshot(raw, fetched_at=FEED_TS + 20))
    assert health["changed"] is False
    assert len(sink.by_topic(settings.topic_positions)) == 1


def test_refreshed_header_without_new_reports(settings):
    # Seen in the real feed: the header time changes but every report is the same.
    pipe, sink = make(settings)
    pipe.process(snapshot(feed([vehicle("a")], header_ts=FEED_TS), fetched_at=FEED_TS + 10))
    health = pipe.process(snapshot(feed([vehicle("a")], header_ts=FEED_TS + 35), fetched_at=FEED_TS + 45))
    assert health["changed"] is True
    assert health["published"] == 0 and health["duplicates"] == 1


def test_frozen_feed_is_flagged(settings):
    pipe, _ = make(settings)
    raw = feed([vehicle("a")])
    pipe.process(snapshot(raw, fetched_at=FEED_TS))
    health = pipe.process(snapshot(raw, fetched_at=FEED_TS + settings.frozen_after_s + 1))
    assert health["frozen"] is True
    assert health["seconds_since_new_data"] == settings.frozen_after_s + 1


def test_gzip_snapshots_work(settings):
    pipe, sink = make(settings)
    pipe.process(snapshot(feed([vehicle("a")]), gz=True))
    assert len(sink.by_topic(settings.topic_positions)) == 1


def test_bad_bytes_are_reported_not_raised(settings):
    pipe, sink = make(settings)
    health = pipe.process(snapshot(b"this is not protobuf \xff\xfe"))
    assert health["error"].startswith("decode_error")
    assert sink.by_topic(settings.topic_positions) == []


def test_download_error_is_reported(settings):
    pipe, sink = make(settings)
    health = pipe.record_error("ConnectTimeout: gtfs.transmilenio.gov.co")
    assert health["error"].startswith("ConnectTimeout")
    assert len(sink.by_topic(settings.topic_health)) == 1


def test_live_snapshots_are_archived(settings, tmp_path):
    archive = RawArchive(tmp_path)
    pipe, _ = make(settings, archive=archive)
    pipe.process(snapshot(feed([vehicle("a")]), source="live", fetched_at=FEED_TS + 10))
    files = list(tmp_path.rglob("*.pb.gz"))
    assert [f.name for f in files] == ["positions_20261118T122002Z.pb.gz"]
    assert files[0].parent.relative_to(tmp_path).as_posix() == "2026/11/18"
    assert not list(tmp_path.rglob("*.part"))


def test_alerts_pipeline(settings):
    sink = MemorySink()
    pipe = AlertsPipeline(settings, sink, clock=lambda: FEED_TS)
    health = pipe.process(snapshot(feed([alert("1"), alert("2")]), kind="alerts"))
    assert health["published"] == 2
    assert [k for t, k, _ in sink.messages if t == settings.topic_alerts] == ["1", "2"]
