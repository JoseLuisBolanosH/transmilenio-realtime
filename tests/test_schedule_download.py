"""Downloading GTFS.zip only when manifest.json announces a new version (no network needed)."""

import io

import pytest
import requests
from conftest import make_gtfs_zip

from tm_rt.feed import FeedClient
from tm_rt.schedule.download import announced_version, download_gtfs, version_stamp
from tm_rt.schedule.gtfs_zip import GtfsFormatError


class FakeResponse:
    def __init__(self, body: bytes = b"", data=None, status: int = 200):
        self.body, self.data, self.status_code = body, data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")

    def json(self):
        return self.data

    def iter_content(self, chunk_size):
        stream = io.BytesIO(self.body)
        while chunk := stream.read(chunk_size):
            yield chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSession:
    def __init__(self, manifest, zip_bytes):
        self.manifest, self.zip_bytes, self.calls = manifest, zip_bytes, []

    def get(self, url, **kwargs):
        self.calls.append(url.rsplit("/", 1)[-1])
        if url.endswith("manifest.json"):
            return FakeResponse(data=self.manifest)
        return FakeResponse(body=self.zip_bytes)


MANIFEST = {
    "files": [
        {"file_name": "positions.pb"},
        {"file_name": "GTFS.zip", "last_modified": "2026-12-17T09:19:44Z"},
    ]
}


@pytest.fixture
def zip_bytes(tmp_path):
    return make_gtfs_zip(tmp_path / "source.zip").read_bytes()


def client_with(session):
    return FeedClient("https://gtfs.example.org", session=session)


def test_announced_version():
    assert announced_version(MANIFEST) == "2026-12-17T09:19:44Z"
    assert announced_version({"files": [{"file_name": "positions.pb"}]}) is None


@pytest.mark.parametrize(
    "value, stamp",
    [
        ("2026-12-17T09:19:44Z", "20261217T091944Z"),
        ("2026-12-17T04:19:44-05:00", "20261217T091944Z"),
        ("2026-12-17T09:19:44", "20261217T091944Z"),
        (1797499184, "20261217T091944Z"),
        (1797499184000, "20261217T091944Z"),
    ],
)
def test_version_stamp(value, stamp):
    assert version_stamp(value) == stamp


def test_downloads_once_per_version(tmp_path, zip_bytes):
    session = FakeSession(MANIFEST, zip_bytes)
    path, new = download_gtfs(client_with(session), tmp_path / "gtfs")
    assert new and path.name == "GTFS_20261217T091944Z.zip"
    assert path.read_bytes() == zip_bytes
    assert session.calls == ["manifest.json", "GTFS.zip"]

    path_again, new_again = download_gtfs(client_with(session), tmp_path / "gtfs")
    assert path_again == path and not new_again
    assert session.calls[-1] == "manifest.json"  # no second download


def test_broken_download_is_deleted(tmp_path):
    session = FakeSession(MANIFEST, b"<html>maintenance</html>")
    with pytest.raises(GtfsFormatError, match="not a valid zip"):
        download_gtfs(client_with(session), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_manifest_without_gtfs_zip(tmp_path):
    session = FakeSession({"files": []}, b"")
    with pytest.raises(GtfsFormatError, match="does not list GTFS.zip"):
        download_gtfs(client_with(session), tmp_path)
