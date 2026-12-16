"""Replay archived snapshots through the same pipelines used for the live feed."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from tm_rt.feed import Snapshot

FILENAME = re.compile(r"^(?P<kind>positions|alerts)_(?P<ts>\d{8}T\d{6}Z)\.pb(?:\.gz)?$")


@dataclass(frozen=True, order=True)
class ArchivedFile:
    fetched_at: float
    kind: str
    path: Path


def parse_name(path: Path) -> ArchivedFile | None:
    match = FILENAME.match(path.name)
    if not match:
        return None
    ts = datetime.strptime(match["ts"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    return ArchivedFile(ts.timestamp(), match["kind"], path)


def list_snapshots(root: str | Path, kinds: Iterable[str] = ("positions", "alerts")) -> list[ArchivedFile]:
    """All archived files under root (searched recursively), oldest first."""
    wanted = set(kinds)
    found = (parse_name(p) for p in Path(root).rglob("*.pb*"))
    return sorted(f for f in found if f is not None and f.kind in wanted)


def replay(
    files: list[ArchivedFile],
    pipelines: dict,
    speed: float = 0.0,
    sleep: Callable[[float], None] = time.sleep,
    on_result: Callable[[ArchivedFile, dict], None] | None = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> int:
    """Feed archived files to their pipeline in time order.

    speed=0 runs as fast as possible; speed=10 plays 10x faster than real time.
    Returns the number of files processed.
    """
    previous: float | None = None
    done = 0
    for item in files:
        if should_stop():
            break
        if speed > 0 and previous is not None:
            sleep(max(0.0, (item.fetched_at - previous) / speed))
        previous = item.fetched_at
        snap = Snapshot(
            kind=item.kind, raw=item.path.read_bytes(), fetched_at=item.fetched_at, source="replay"
        )
        result = pipelines[item.kind].process(snap)
        done += 1
        if on_result:
            on_result(item, result)
    return done
