"""Tests for the command line (tm-producer) and the settings loader."""

import gzip
import logging
import os

import pytest
import requests
from conftest import alert, feed, snapshot, vehicle

from tm_rt import producer
from tm_rt.config import Settings


@pytest.fixture
def quiet_main(monkeypatch, tmp_path):
    """Run main() from an empty folder (no developer .env) without replacing the Ctrl+C handler."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(producer.signal, "signal", lambda *args: None)


def write_snapshot(folder, name, raw):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(gzip.compress(raw))


def test_summary_lines():
    base = {"error": None, "changed": True, "frozen": False, "seconds_since_new_data": None}
    changed = {
        **base,
        "entities": 3,
        "published": 2,
        "duplicates": 0,
        "invalid": 1,
        "invalid_reasons": {"stale": 1},
        "gap_s": 150,
    }
    assert producer._summary("positions", changed) == (
        "positions: 3 entities, 2 published, 0 duplicates, 1 invalid {'stale': 1} (gap 150s)"
    )
    frozen = {**base, "changed": False, "frozen": True, "seconds_since_new_data": 320}
    assert producer._summary("positions", frozen) == "positions: unchanged (no new data for 320s) FROZEN"
    assert producer._summary("alerts", {**base, "error": "HTTPError: 503"}) == "alerts: ERROR HTTPError: 503"


def test_replay_command_dry_run(tmp_path, quiet_main, caplog):
    day = tmp_path / "raw/2026/11/18"
    write_snapshot(day, "positions_20261118T122002Z.pb.gz", feed([vehicle("a"), vehicle("b", lat=0.0)]))
    write_snapshot(day, "alerts_20261118T122001Z.pb.gz", feed([alert()]))

    with caplog.at_level(logging.INFO, logger="tm_rt"):
        producer.main(["replay", str(day), "--dry-run"])

    totals = caplog.records[-1].getMessage()
    assert "tm.positions.v1': 1" in totals
    assert "tm.dlq.v1': 1" in totals
    assert "tm.alerts.v1': 1" in totals


def test_replay_command_without_files_exits(tmp_path, quiet_main):
    with pytest.raises(SystemExit) as exc:
        producer.main(["replay", str(tmp_path), "--dry-run"])
    assert exc.value.code == 1


class FakeClient:
    """Stands in for FeedClient: returns canned snapshots or raises a download error."""

    def __init__(self, *args, fail_on=(), **kwargs):
        self.fail_on = fail_on
        self.calls = []

    def fetch(self, kind):
        self.calls.append(kind)
        if kind in self.fail_on:
            raise requests.ConnectionError("feed in maintenance")
        if kind == "alerts":
            return snapshot(feed([alert()]), kind="alerts", source="live")
        return snapshot(feed([vehicle("a"), vehicle("b")]), source="live")


def test_live_once_saves_raw_snapshots(tmp_path, monkeypatch, caplog):
    monkeypatch.chdir(tmp_path)
    client = FakeClient()
    monkeypatch.setattr(producer, "FeedClient", lambda *a, **kw: client)

    with caplog.at_level(logging.INFO, logger="tm_rt"):
        producer.run_live(Settings(raw_dir=str(tmp_path / "raw")), dry_run=True, save_raw=True, once=True)

    assert client.calls == ["positions", "alerts"]
    saved = sorted(p.name.split("_")[0] for p in (tmp_path / "raw").rglob("*.pb.gz"))
    assert saved == ["alerts", "positions"]
    assert any("2 published" in r.getMessage() for r in caplog.records)


def test_live_once_survives_download_errors(tmp_path, monkeypatch, caplog):
    monkeypatch.chdir(tmp_path)
    client = FakeClient(fail_on=("positions", "alerts"))
    monkeypatch.setattr(producer, "FeedClient", lambda *a, **kw: client)

    with caplog.at_level(logging.INFO, logger="tm_rt"):
        producer.run_live(Settings(), dry_run=True, save_raw=False, once=True)

    errors = [r.getMessage() for r in caplog.records if "ERROR" in r.getMessage()]
    assert errors == [
        "positions: ERROR ConnectionError: feed in maintenance",
        "alerts: ERROR ConnectionError: feed in maintenance",
    ]
    assert not (tmp_path / "data").exists()


def test_settings_from_env_reads_dotenv_without_overriding(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, "environ", dict(os.environ))  # .env values must not leak into other tests
    (tmp_path / ".env").write_text(
        "# local settings\nTM_POLL_INTERVAL_S=15\nKAFKA_BOOTSTRAP='broker:29092'\nnot a setting\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("TM_POLL_INTERVAL_S", raising=False)
    monkeypatch.setenv("KAFKA_BOOTSTRAP", "from-shell:9092")
    monkeypatch.setenv("TM_FEED_BASE_URL", "https://example.org/feed/")

    settings = Settings.from_env()

    assert settings.poll_interval_s == 15.0
    assert settings.kafka_bootstrap == "from-shell:9092"  # the shell wins over .env
    assert settings.feed_base_url == "https://example.org/feed"
    assert settings.max_age_s == 600
