"""Describe a static GTFS zip before loading it: files, rows, columns and a few schedule checks.

Same idea as milestone 0 for the real-time feed: look at the real data first, then design the model.
tm-schedule profile writes the result as Markdown (docs/schedule-profile.md).
"""

from __future__ import annotations

import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from tm_rt.schedule.gtfs_zip import iter_rows, list_files, missing_files, published_at, read_header
from tm_rt.schedule.load import file_sha256

ROUTE_TYPES = {"0": "tram", "1": "metro", "2": "rail", "3": "bus", "11": "trolleybus", "12": "monorail"}


def _hour(value: str) -> int | None:
    """Hour of a GTFS time like '25:10:00' (times after midnight go past 24)."""
    head = value.strip().split(":", 1)[0]
    return int(head) if head.isdigit() else None


def profile_zip(zip_path: str | Path) -> dict:
    path = Path(zip_path)
    report: dict = {
        "file": path.name,
        "size_mb": round(path.stat().st_size / 1e6, 1),
        "sha256": file_sha256(path),
        "published_at": published_at(path),
        "files": [],
        "checks": {},
    }
    with zipfile.ZipFile(path) as zf:
        files = list_files(zf)
        report["missing"] = missing_files(f.table for f in files)
        # trips before stop_times, so stop_times can be checked against the known trips
        order = sorted(files, key=lambda f: (f.table == "stop_times", f.table))
        trip_ids: set[str] = set()
        for gfile in order:
            columns = read_header(zf, gfile.member)
            index = {name: i for i, name in enumerate(columns)}
            never_filled = set(range(len(columns)))  # positions of columns with no value seen yet
            rows = 0
            check = _Check(gfile.table, index, trip_ids)
            for row in iter_rows(zf, gfile.member):
                rows += 1
                if never_filled:
                    never_filled -= {i for i in never_filled if i < len(row) and row[i].strip()}
                check.add(row)
            report["files"].append(
                {
                    "table": gfile.table,
                    "rows": rows,
                    "size_mb": round(gfile.size / 1e6, 1),
                    "columns": columns,
                    "empty_columns": [columns[i] for i in sorted(never_filled)],
                }
            )
            if check.result():
                report["checks"][gfile.table] = check.result()
    return report


class _Check:
    """Schedule checks for the files that matter most to the pipeline."""

    def __init__(self, table: str, index: dict[str, int], trip_ids: set[str]):
        self.table, self.index, self.trip_ids = table, index, trip_ids
        self.counter: Counter[str] = Counter()
        self.values: set[str] = set()
        self.low: str | None = None
        self.high: str | None = None
        self.max_hour = -1
        self.after_midnight = 0
        self.unknown_trips = 0

    def _get(self, row: list[str], column: str) -> str | None:
        i = self.index.get(column)
        return row[i].strip() if i is not None and i < len(row) else None

    def _span(self, value: str | None) -> None:
        if value:
            self.low = value if self.low is None else min(self.low, value)
            self.high = value if self.high is None else max(self.high, value)

    def add(self, row: list[str]) -> None:
        if self.table == "routes":
            self.counter[self._get(row, "route_type") or "?"] += 1
        elif self.table == "trips":
            trip = self._get(row, "trip_id")
            if trip:
                self.trip_ids.add(trip)
            self.values.add(self._get(row, "service_id") or "")
        elif self.table == "stop_times":
            trip = self._get(row, "trip_id") or ""
            self.values.add(trip)
            if self.trip_ids and trip not in self.trip_ids:
                self.unknown_trips += 1
            hour = _hour(self._get(row, "arrival_time") or "")
            if hour is not None:
                self.max_hour = max(self.max_hour, hour)
                self.after_midnight += hour >= 24
        elif self.table == "calendar":
            self._span(self._get(row, "start_date"))
            self._span(self._get(row, "end_date"))
        elif self.table == "calendar_dates":
            self._span(self._get(row, "date"))
            self.counter[self._get(row, "exception_type") or "?"] += 1

    def result(self) -> dict:
        if self.table == "routes":
            return {"route_types": {ROUTE_TYPES.get(k, k): v for k, v in self.counter.most_common()}}
        if self.table == "trips":
            return {"trips": len(self.trip_ids), "service_ids": len(self.values - {""})}
        if self.table == "stop_times":
            return {
                "trips_with_times": len(self.values - {""}),
                "rows_with_unknown_trip": self.unknown_trips,
                "latest_hour": self.max_hour,
                "rows_after_midnight": self.after_midnight,
            }
        if self.table in ("calendar", "calendar_dates") and self.low:
            out: dict = {"first_date": self.low, "last_date": self.high}
            if self.table == "calendar_dates":
                out["exception_types"] = {
                    "added" if k == "1" else "removed" if k == "2" else k: v for k, v in self.counter.items()
                }
            return out
        return {}


def to_markdown(report: dict, generated: datetime | None = None) -> str:
    when = (generated or datetime.now()).strftime("%Y-%m-%d %H:%M")
    published = report["published_at"].strftime("%Y-%m-%d %H:%M UTC") if report["published_at"] else "unknown"
    out = [
        "# Static schedule profile (GTFS.zip)",
        "",
        f"Generated {when} by `tm-schedule profile` from `{report['file']}` "
        f"({report['size_mb']} MB, published {published}).",
        "",
        f"SHA-256: `{report['sha256']}`",
        "",
        "## Files",
        "",
        "| File | Rows | Size (MB, unzipped) | Columns | Always empty |",
        "| --- | ---: | ---: | --- | --- |",
    ]
    for f in report["files"]:
        empty = ", ".join(f["empty_columns"]) or "—"
        out.append(
            f"| {f['table']}.txt | {f['rows']:,} | {f['size_mb']} | {', '.join(f['columns'])} | {empty} |"
        )
    out += ["", "## Checks", ""]
    if report["missing"]:
        out.append(f"- Missing required files: **{', '.join(report['missing'])}**")
    else:
        out.append("- All required GTFS files are present.")
    checks = report["checks"]
    if "routes" in checks:
        types = ", ".join(f"{k}: {v:,}" for k, v in checks["routes"]["route_types"].items())
        out.append(f"- Routes by type: {types}")
    if "trips" in checks:
        t = checks["trips"]
        out.append(f"- Trips: {t['trips']:,} distinct trip_id, {t['service_ids']:,} service calendars")
    if "stop_times" in checks:
        s = checks["stop_times"]
        out.append(
            f"- Stop times: {s['trips_with_times']:,} trips have times; "
            f"{s['rows_with_unknown_trip']:,} rows point to a trip that is not in trips.txt"
        )
        out.append(
            f"- Times after midnight (hour 24 or more): {s['rows_after_midnight']:,} rows, "
            f"latest hour {s['latest_hour']}"
        )
    for name in ("calendar", "calendar_dates"):
        if name in checks:
            c = checks[name]
            line = f"- {name}.txt covers {c['first_date']} to {c['last_date']}"
            if "exception_types" in c:
                line += " (" + ", ".join(f"{k}: {v:,}" for k, v in c["exception_types"].items()) + ")"
            out.append(line)
    return "\n".join(out) + "\n"
