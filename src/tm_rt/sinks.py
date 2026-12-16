"""Where records go: Kafka in production, memory in tests and dry runs."""

from __future__ import annotations

import json
import logging
from collections import Counter
from typing import Protocol

log = logging.getLogger(__name__)


def to_json(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Sink(Protocol):
    def send(self, topic: str, key: str | None, value: dict) -> None: ...

    def flush(self) -> None: ...


class MemorySink:
    """Keeps messages in a list. Used by tests and by --dry-run."""

    def __init__(self, keep: bool = True) -> None:
        self.keep = keep
        self.messages: list[tuple[str, str | None, dict]] = []
        self.counts: Counter[str] = Counter()

    def send(self, topic: str, key: str | None, value: dict) -> None:
        self.counts[topic] += 1
        if self.keep:
            self.messages.append((topic, key, value))

    def flush(self) -> None:
        pass

    def by_topic(self, topic: str) -> list[dict]:
        return [value for t, _, value in self.messages if t == topic]


class KafkaSink:
    """Idempotent Kafka producer: retries never create duplicates inside Kafka."""

    CONFIG = {
        "enable.idempotence": True,  # no duplicates inside Kafka when the client retries
        "acks": "all",
        "compression.type": "lz4",
        "linger.ms": 50,  # wait up to 50 ms to send bigger, cheaper batches
    }

    def __init__(self, bootstrap_servers: str, client_id: str = "tm-rt-producer", producer=None) -> None:
        self.failed = 0
        if producer is None:
            from confluent_kafka import Producer

            producer = Producer(
                {"bootstrap.servers": bootstrap_servers, "client.id": client_id, **self.CONFIG}
            )
        self._producer = producer

    def _on_delivery(self, err, msg) -> None:
        if err is not None:
            self.failed += 1
            log.error("delivery failed for %s: %s", msg.topic(), err)

    def send(self, topic: str, key: str | None, value: dict) -> None:
        payload = to_json(value)
        while True:
            try:
                self._producer.produce(
                    topic,
                    key=key.encode("utf-8") if key else None,
                    value=payload,
                    on_delivery=self._on_delivery,
                )
                break
            except BufferError:
                # Local queue is full: let the producer send what it has, then retry.
                self._producer.poll(0.5)
        self._producer.poll(0)

    def flush(self) -> None:
        remaining = self._producer.flush(30)
        if remaining:
            log.warning("%d messages still waiting after flush", remaining)
