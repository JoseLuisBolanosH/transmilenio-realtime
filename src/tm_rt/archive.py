"""Save raw snapshots to disk.

TransMilenio publishes no history: a snapshot that is not saved is lost. Files use the same
layout as the community archive, so replay reads both:
    <root>/YYYY/MM/DD/<kind>_YYYYMMDDTHHMMSSZ.pb.gz
"""

from __future__ import annotations

import gzip
import os
from datetime import UTC, datetime
from pathlib import Path


class RawArchive:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def path_for(self, kind: str, fetched_at: float) -> Path:
        ts = datetime.fromtimestamp(fetched_at, tz=UTC)
        return self.root / f"{ts:%Y/%m/%d}" / f"{kind}_{ts:%Y%m%dT%H%M%SZ}.pb.gz"

    def save(self, kind: str, payload: bytes, fetched_at: float) -> Path:
        """Write gzip-compressed bytes atomically (write .part, then rename)."""
        path = self.path_for(kind, fetched_at)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        with open(part, "wb") as handle:
            handle.write(gzip.compress(payload, compresslevel=6))
        os.replace(part, path)
        return path
