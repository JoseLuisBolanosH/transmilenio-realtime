"""Download and decode GTFS-Realtime files."""

from __future__ import annotations

import gzip
import hashlib
import time
from dataclasses import dataclass

import requests
from google.transit import gtfs_realtime_pb2
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

GZIP_MAGIC = b"\x1f\x8b"


@dataclass(frozen=True)
class Snapshot:
    """One download (or one archived file) of a feed file."""

    kind: str  # "positions" or "alerts"
    raw: bytes  # bytes as received; may be gzip-compressed (archived files are)
    fetched_at: float  # unix seconds when it was downloaded
    source: str  # "live" or "replay"
    http_status: int | None = None
    latency_ms: float | None = None

    @property
    def payload(self) -> bytes:
        """Protobuf bytes, decompressed if needed."""
        return gzip.decompress(self.raw) if self.raw[:2] == GZIP_MAGIC else self.raw

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.payload).hexdigest()


def decode(payload: bytes) -> gtfs_realtime_pb2.FeedMessage:
    """Parse protobuf bytes (plain or gzip) into a FeedMessage."""
    if payload[:2] == GZIP_MAGIC:
        payload = gzip.decompress(payload)
    message = gtfs_realtime_pb2.FeedMessage()
    message.ParseFromString(payload)
    return message


class FeedClient:
    """HTTP client for gtfs.transmilenio.gov.co with retries on server errors."""

    FILES = {"positions": "positions.pb", "alerts": "alerts.pb", "tripupdates": "tripupdates.pb"}

    def __init__(self, base_url: str, timeout_s: float = 20.0, session: requests.Session | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.session = session or self._make_session()

    @staticmethod
    def _make_session() -> requests.Session:
        session = requests.Session()
        retry = Retry(total=2, backoff_factor=1.0, status_forcelist=[500, 502, 503, 504])
        session.mount("https://", HTTPAdapter(max_retries=retry))
        session.headers["User-Agent"] = "tm-rt/0.1 (portfolio project; respectful polling)"
        return session

    def fetch(self, kind: str) -> Snapshot:
        url = f"{self.base_url}/{self.FILES[kind]}"
        started = time.time()
        response = self.session.get(url, timeout=self.timeout_s)
        response.raise_for_status()
        return Snapshot(
            kind=kind,
            raw=response.content,
            fetched_at=started,
            source="live",
            http_status=response.status_code,
            latency_ms=round((time.time() - started) * 1000, 1),
        )

    def manifest(self) -> dict:
        response = self.session.get(f"{self.base_url}/manifest.json", timeout=self.timeout_s)
        response.raise_for_status()
        return response.json()
