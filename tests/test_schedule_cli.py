"""The tm-schedule command line."""

import logging

import pytest
from conftest import make_gtfs_zip

from tm_rt.schedule import cli


@pytest.fixture
def in_tmp(tmp_path, monkeypatch):
    """Run from an empty folder, so a developer's own .env and data/ are not used."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_latest_zip_and_where(tmp_path):
    assert cli.latest_zip(tmp_path) is None
    make_gtfs_zip(tmp_path / "GTFS_20261216T091944Z.zip")
    newest = make_gtfs_zip(tmp_path / "GTFS_20261217T091944Z.zip")
    assert cli.latest_zip(tmp_path) == newest
    assert cli.where("postgresql://tm:secret@db.local:5433/transmilenio") == "db.local:5433/transmilenio"


def test_profile_command_writes_markdown(in_tmp):
    (in_tmp / "data/gtfs").mkdir(parents=True)
    make_gtfs_zip(in_tmp / "data/gtfs/GTFS_20261217T091944Z.zip")
    cli.main(["profile", "--out", "profile.md"])
    text = (in_tmp / "profile.md").read_text(encoding="utf-8")
    assert text.startswith("# Static schedule profile")
    assert "| trips.txt | 2 |" in text
    assert b"\r\n" not in (in_tmp / "profile.md").read_bytes()  # LF even on Windows


def test_profile_without_zip_exits_with_a_hint(in_tmp, caplog):
    with pytest.raises(SystemExit) as exc, caplog.at_level(logging.ERROR, logger="tm_rt"):
        cli.main(["profile"])
    assert exc.value.code == 1
    assert "run `tm-schedule download`" in caplog.text


def test_download_command(in_tmp, monkeypatch, caplog):
    calls = []

    def fake_download(client, folder):
        calls.append(folder)
        path = make_gtfs_zip(in_tmp / "GTFS_20261217T091944Z.zip")
        return path, True

    monkeypatch.setattr(cli, "download_gtfs", fake_download)
    with caplog.at_level(logging.INFO, logger="tm_rt"):
        cli.main(["download"])
    assert calls == ["data/gtfs"]
    assert "downloaded" in caplog.text


def test_download_error_exits(in_tmp, monkeypatch, caplog):
    import requests

    def offline(client, folder):
        raise requests.ConnectionError("maintenance")

    monkeypatch.setattr(cli, "download_gtfs", offline)
    with pytest.raises(SystemExit) as exc, caplog.at_level(logging.ERROR, logger="tm_rt"):
        cli.main(["download"])
    assert exc.value.code == 1 and "could not download" in caplog.text


def test_unreachable_database_gives_a_hint(in_tmp, monkeypatch, caplog):
    monkeypatch.setenv("TM_PG_DSN", "postgresql://tm:tm@127.0.0.1:1/transmilenio?connect_timeout=2")
    make_gtfs_zip(in_tmp / "g.zip")
    with pytest.raises(SystemExit) as exc, caplog.at_level(logging.ERROR, logger="tm_rt"):
        cli.main(["load", "g.zip"])
    assert exc.value.code == 2
    assert "docker compose up -d postgres" in caplog.text
    assert "tm:tm" not in caplog.text  # the password is never printed


@pytest.mark.postgres
def test_load_and_status_commands(in_tmp, monkeypatch, pg_conn, pg_schema, caplog):
    import os

    monkeypatch.setenv("TM_PG_SCHEMA", pg_schema)
    monkeypatch.setenv(
        "TM_PG_DSN", os.environ.get("TM_TEST_PG_DSN", "postgresql://tm:tm@localhost:5432/transmilenio")
    )
    make_gtfs_zip(in_tmp / "GTFS_20261217T091944Z.zip")
    with caplog.at_level(logging.INFO, logger="tm_rt"):
        cli.main(["status"])
        assert "no schedule loaded yet" in caplog.text
        cli.main(["load", "GTFS_20261217T091944Z.zip"])
        assert "loaded version" in caplog.text
        cli.main(["load", "GTFS_20261217T091944Z.zip"])
        assert "already the current schedule" in caplog.text
        cli.main(["status"])
    assert "current schedule: version" in caplog.text
    assert "stop_times" in caplog.text
