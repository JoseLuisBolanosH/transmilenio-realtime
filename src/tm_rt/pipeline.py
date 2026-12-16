"""Turn feed snapshots into Kafka messages.

The same code runs for live polling and for replay, so whatever works on archived days also
works on the live feed.
"""

from __future__ import annotations

import time
from collections import Counter

from google.protobuf.message import DecodeError

from tm_rt.archive import RawArchive
from tm_rt.config import Settings
from tm_rt.dedupe import LatestByVehicle
from tm_rt.feed import Snapshot, decode
from tm_rt.models import SCHEMA_VERSION, alert_records, position_fields, validate_position
from tm_rt.sinks import Sink


class _BasePipeline:
    kind = ""

    def __init__(self, settings: Settings, sink: Sink, archive: RawArchive | None = None, clock=time.time):
        self.settings = settings
        self.sink = sink
        self.archive = archive
        self.clock = clock
        self._last_hash: str | None = None
        self._last_snapshot_at: float | None = None
        self._last_new_data_at: float | None = None

    def _health(self, snap: Snapshot | None) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "file": self.kind,
            "source": snap.source if snap else "live",
            "fetched_ts": int(snap.fetched_at) if snap else int(self.clock()),
            "ingest_ts": int(self.clock()),
            "http_status": snap.http_status if snap else None,
            "latency_ms": snap.latency_ms if snap else None,
            "bytes": len(snap.raw) if snap else 0,
            "changed": False,
            "feed_ts": None,
            "entities": None,
            "published": 0,
            "duplicates": 0,
            "invalid": 0,
            "invalid_reasons": {},
            "gap_s": None,
            "seconds_since_new_data": None,
            "frozen": False,
            "error": None,
        }

    def _finish(self, health: dict, snap: Snapshot | None) -> dict:
        now = snap.fetched_at if snap else self.clock()
        if self._last_new_data_at is not None:
            since = int(now - self._last_new_data_at)
            health["seconds_since_new_data"] = since
            health["frozen"] = since >= self.settings.frozen_after_s
        self.sink.send(self.settings.topic_health, self.kind, health)
        self.sink.flush()
        return health

    def process(self, snap: Snapshot) -> dict:
        """Turn one downloaded snapshot into Kafka messages. Each pipeline implements it."""
        raise NotImplementedError

    def record_error(self, error: str) -> dict:
        """Called when the download itself failed."""
        health = self._health(None)
        health["error"] = error[:500]
        return self._finish(health, None)

    def _start(self, snap: Snapshot):
        """Common first steps. Returns (health, message) or (health, None) when there is nothing new."""
        health = self._health(snap)
        if self._last_snapshot_at is not None:
            health["gap_s"] = round(snap.fetched_at - self._last_snapshot_at, 1)
        self._last_snapshot_at = snap.fetched_at

        digest = snap.sha256
        if digest == self._last_hash:
            return health, None
        try:
            message = decode(snap.payload)
        except DecodeError as exc:
            health["error"] = f"decode_error: {exc}"
            return health, None
        self._last_hash = digest
        health["changed"] = True
        health["feed_ts"] = message.header.timestamp or int(snap.fetched_at)
        health["entities"] = len(message.entity)
        if self.archive is not None and snap.source == "live":
            self.archive.save(self.kind, snap.payload, snap.fetched_at)
        return health, message


class PositionsPipeline(_BasePipeline):
    kind = "positions"

    def __init__(self, settings: Settings, sink: Sink, archive: RawArchive | None = None, clock=time.time):
        super().__init__(settings, sink, archive, clock)
        self.dedupe = LatestByVehicle()

    def process(self, snap: Snapshot) -> dict:
        health, message = self._start(snap)
        if message is None:
            return self._finish(health, snap)

        feed_ts = health["feed_ts"]
        ingest_ts = int(self.clock())
        reasons: Counter[str] = Counter()
        published = duplicates = 0
        for entity in message.entity:
            if not entity.HasField("vehicle"):
                reasons["not_a_vehicle"] += 1
                continue
            fields = position_fields(entity, feed_ts, ingest_ts, snap.source)
            record, reason = validate_position(fields, self.settings)
            if record is None:
                reason = reason or "schema_error"
                reasons[reason] += 1
                self.sink.send(
                    self.settings.topic_dlq, None, {"reason": reason, "kind": self.kind, "fields": fields}
                )
                continue
            if not self.dedupe.is_new(record.vehicle_id, record.vehicle_ts):
                duplicates += 1
                continue
            self.sink.send(self.settings.topic_positions, record.vehicle_id, record.model_dump())
            published += 1

        if published:
            self._last_new_data_at = snap.fetched_at
        health.update(
            published=published,
            duplicates=duplicates,
            invalid=sum(reasons.values()),
            invalid_reasons=dict(reasons),
        )
        return self._finish(health, snap)


class AlertsPipeline(_BasePipeline):
    kind = "alerts"

    def process(self, snap: Snapshot) -> dict:
        health, message = self._start(snap)
        if message is None:
            return self._finish(health, snap)
        records = alert_records(message, health["feed_ts"], int(self.clock()), snap.source)
        for record in records:
            self.sink.send(self.settings.topic_alerts, record["alert_id"], record)
        self._last_new_data_at = snap.fetched_at
        health["published"] = len(records)
        return self._finish(health, snap)
