"""Drop vehicle reports we already published."""

from __future__ import annotations


class LatestByVehicle:
    """Remembers the newest report time per vehicle.

    The feed repeats about 7% of reports from one snapshot to the next. A report is new only if
    it is newer than the last one we published for that bus. Older reports are dropped too, which
    also protects downstream jobs from out-of-order data. State lives in memory: after a restart a
    few duplicates can reach Kafka, and Spark removes them again (see docs/adr/0002).
    """

    def __init__(self) -> None:
        self._last: dict[str, int] = {}

    def is_new(self, vehicle_id: str, vehicle_ts: int) -> bool:
        last = self._last.get(vehicle_id)
        if last is not None and vehicle_ts <= last:
            return False
        self._last[vehicle_id] = vehicle_ts
        return True

    def __len__(self) -> int:
        return len(self._last)
