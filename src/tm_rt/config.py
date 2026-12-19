"""Settings read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def load_dotenv(path: str = ".env") -> None:
    """Read KEY=VALUE lines from .env without overriding variables that are already set."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    # Feed
    feed_base_url: str = "https://gtfs.transmilenio.gov.co"
    poll_interval_s: float = 10.0  # the feed refreshes about every 35 s; 10 s catches each change
    alerts_interval_s: float = 60.0
    http_timeout_s: float = 20.0
    frozen_after_s: int = 300  # no change for 5 min = feed frozen

    # Kafka
    kafka_bootstrap: str = "localhost:9092"
    topic_positions: str = "tm.positions.v1"
    topic_alerts: str = "tm.alerts.v1"
    topic_health: str = "tm.feed_health.v1"
    topic_dlq: str = "tm.dlq.v1"

    # Raw snapshots (same folder layout as the community archive)
    raw_dir: str = "data/raw"

    # Static schedule (GTFS.zip) and the PostgreSQL database that holds it
    gtfs_dir: str = "data/gtfs"
    pg_dsn: str = "postgresql://tm:tm@localhost:5432/transmilenio"
    pg_schema: str = "gtfs"  # tables of the current schedule; also <schema>_staging and <schema>_meta

    # Validation rules (based on the data profile in docs/data-profile.md)
    max_age_s: int = 600  # reports older than 10 min vs the feed header are dropped
    max_future_s: int = 60  # reports more than 1 min in the future are dropped
    lat_min: float = 4.30  # loose box around Bogota and Soacha
    lat_max: float = 5.00
    lon_min: float = -74.40
    lon_max: float = -73.80

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv()
        return cls(
            feed_base_url=_env("TM_FEED_BASE_URL", cls.feed_base_url).rstrip("/"),
            poll_interval_s=float(_env("TM_POLL_INTERVAL_S", str(cls.poll_interval_s))),
            alerts_interval_s=float(_env("TM_ALERTS_INTERVAL_S", str(cls.alerts_interval_s))),
            http_timeout_s=float(_env("TM_HTTP_TIMEOUT_S", str(cls.http_timeout_s))),
            frozen_after_s=int(_env("TM_FROZEN_AFTER_S", str(cls.frozen_after_s))),
            kafka_bootstrap=_env("KAFKA_BOOTSTRAP", cls.kafka_bootstrap),
            topic_positions=_env("TOPIC_POSITIONS", cls.topic_positions),
            topic_alerts=_env("TOPIC_ALERTS", cls.topic_alerts),
            topic_health=_env("TOPIC_HEALTH", cls.topic_health),
            topic_dlq=_env("TOPIC_DLQ", cls.topic_dlq),
            raw_dir=_env("TM_RAW_DIR", cls.raw_dir),
            gtfs_dir=_env("TM_GTFS_DIR", cls.gtfs_dir),
            pg_dsn=_env("TM_PG_DSN", cls.pg_dsn),
            pg_schema=_env("TM_PG_SCHEMA", cls.pg_schema),
            max_age_s=int(_env("TM_MAX_AGE_S", str(cls.max_age_s))),
            max_future_s=int(_env("TM_MAX_FUTURE_S", str(cls.max_future_s))),
        )
