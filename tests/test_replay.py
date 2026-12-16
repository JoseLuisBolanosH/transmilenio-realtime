import gzip
import os
from pathlib import Path

import pytest
from conftest import FEED_TS, feed, vehicle

from tm_rt.config import Settings
from tm_rt.pipeline import AlertsPipeline, PositionsPipeline
from tm_rt.replay import list_snapshots, parse_name, replay
from tm_rt.sinks import MemorySink


def write(folder: Path, name: str, raw: bytes) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(gzip.compress(raw))


def test_parse_name():
    item = parse_name(Path("positions_20261118T122002Z.pb.gz"))
    assert item.kind == "positions"
    assert item.fetched_at == FEED_TS + 10
    assert parse_name(Path("GTFS_20261124T091944Z.zip")) is None


def test_replay_in_time_order_with_speed(tmp_path):
    day = tmp_path / "raw/2026/11/18"
    write(day, "positions_20261118T122043Z.pb.gz", feed([vehicle("a", ts=FEED_TS - 20)], FEED_TS + 34))
    write(day, "positions_20261118T122002Z.pb.gz", feed([vehicle("a", ts=FEED_TS - 60)], FEED_TS))
    write(day, "alerts_20261118T122001Z.pb.gz", feed([]))
    files = list_snapshots(tmp_path)
    assert [f.path.name[:19] for f in files] == [
        "alerts_20261118T122",
        "positions_20261118T",
        "positions_20261118T",
    ]

    settings, sink, sleeps = Settings(), MemorySink(), []
    pipelines = {
        "positions": PositionsPipeline(settings, sink),
        "alerts": AlertsPipeline(settings, sink),
    }
    done = replay(files, pipelines, speed=10, sleep=sleeps.append)
    assert done == 3
    assert sleeps == [pytest.approx(0.1), pytest.approx(4.1)]  # (1 s, 41 s) / 10
    assert [p["vehicle_ts"] for p in sink.by_topic(settings.topic_positions)] == [FEED_TS - 60, FEED_TS - 20]


@pytest.mark.skipif(not os.environ.get("TM_SAMPLE_DIR"), reason="set TM_SAMPLE_DIR to real archived files")
def test_replay_real_archive():
    """Runs on real snapshots, e.g. TM_SAMPLE_DIR=data/archive/raw/2026/11/18"""
    files = list_snapshots(os.environ["TM_SAMPLE_DIR"], ["positions"])
    settings, sink = Settings(), MemorySink(keep=False)
    replay(files, {"positions": PositionsPipeline(settings, sink)})
    published = sink.counts[settings.topic_positions]
    assert published > 1000
    # invalid reports exist in the real feed but stay rare
    assert sink.counts[settings.topic_dlq] < 0.05 * published
