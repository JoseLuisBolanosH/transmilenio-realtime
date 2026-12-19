"""Milestone 0: profile TransMilenio GTFS-Realtime snapshots and write a Markdown report.

Live feed (downloads a few snapshots, a few seconds apart):
    python scripts/explore_feed.py --live --samples 6 --interval 10 --out docs/data-profile.md

Archived files:
    python scripts/explore_feed.py data/archive/raw/2026/11/18/*.pb.gz --out docs/data-profile.md
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tm_rt.config import Settings
from tm_rt.feed import FeedClient, decode
from tm_rt.models import position_fields, validate_position
from tm_rt.replay import parse_name

BOGOTA = timedelta(hours=-5)


def fmt(ts: float) -> str:
    utc = datetime.fromtimestamp(ts, tz=UTC)
    return f"{utc:%Y-%m-%d %H:%M:%S} UTC ({(utc + BOGOTA):%H:%M:%S} Bogotá)"


def pct(part: int, total: int) -> str:
    return f"{100 * part / total:.1f} %" if total else "n/a"


def load_files(paths: list[str]) -> list[tuple[str, float, bytes]]:
    items = []
    for name in paths:
        path = Path(name)
        info = parse_name(path)
        fetched = info.fetched_at if info else path.stat().st_mtime
        kind = info.kind if info else ("alerts" if "alert" in path.name else "positions")
        items.append((kind, fetched, path.read_bytes()))
    return sorted(items, key=lambda x: x[1])


def load_live(settings: Settings, samples: int, interval: float) -> tuple[list, dict | None]:
    client = FeedClient(settings.feed_base_url, settings.http_timeout_s)
    manifest = None
    try:
        manifest = client.manifest()
    except Exception as exc:  # report it, keep going
        print(f"manifest.json failed: {exc}", file=sys.stderr)
    items = []
    for i in range(samples):
        for kind in ("positions", "alerts") if i == 0 else ("positions",):
            try:
                snap = client.fetch(kind)
                items.append((kind, snap.fetched_at, snap.raw))
                print(f"{kind}: {len(snap.raw):,} bytes in {snap.latency_ms} ms", file=sys.stderr)
            except Exception as exc:
                print(f"{kind} failed: {exc}", file=sys.stderr)
        if i < samples - 1:
            time.sleep(interval)
    return items, manifest


def profile(items: list, manifest: dict | None, settings: Settings, source: str) -> str:
    positions = [(t, decode(raw), len(raw)) for kind, t, raw in items if kind == "positions"]
    alerts = [(t, decode(raw)) for kind, t, raw in items if kind == "alerts"]
    out = ["# Data profile: TransMilenio GTFS-Realtime", ""]
    now = datetime.now(tz=UTC)
    out += [f"Generated {now:%Y-%m-%d %H:%M} UTC by `scripts/explore_feed.py` from {source}.", ""]

    if manifest:
        out += ["## manifest.json", "", "| File | Last modified |", "| --- | --- |"]
        for f in manifest.get("files", []):
            out.append(f"| {f.get('file_name')} | {f.get('last_modified')} |")
        out.append("")

    if not positions:
        out += ["No positions snapshots could be read.", ""]
        return "\n".join(out)

    out += ["## Snapshots", ""]
    out += [f"- {len(positions)} positions snapshots from {fmt(positions[0][0])} to {fmt(positions[-1][0])}"]
    headers = [m.header.timestamp for _, m, _ in positions]
    steps = [b - a for a, b in zip(headers, headers[1:], strict=False) if b > a]
    if steps:
        out.append(
            f"- Feed header changes every {statistics.median(steps):.0f} s (median), "
            f"longest gap {max(steps)} s"
        )
    size = statistics.median(s for _, _, s in positions)
    out.append(f"- Snapshot size: {size:,.0f} bytes (median, as stored)")
    out.append("")

    out += ["| Downloaded | Header time | Vehicles | New reports |", "| --- | --- | --- | --- |"]
    seen: set[tuple[str, int]] = set()
    total = repeated = 0
    fields_count: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    lags: list[int] = []
    routes: Counter[str] = Counter()
    vehicles: set[str] = set()
    prefixes: Counter[str] = Counter()
    entities = 0
    for t, msg, _ in positions:
        new = 0
        feed_ts = msg.header.timestamp
        for e in msg.entity:
            if not e.HasField("vehicle"):
                continue
            entities += 1
            f = position_fields(e, feed_ts, int(t), "profile")
            for name, value in f.items():
                if value is not None and name not in ("feed_ts", "ingest_ts", "source"):
                    fields_count[name] += 1
            v = e.vehicle
            fields_count["bearing"] += v.position.HasField("bearing")
            fields_count["speed"] += v.position.HasField("speed")
            fields_count["occupancy_status"] += v.HasField("occupancy_status")
            fields_count["current_status"] += v.HasField("current_status")
            _, reason = validate_position(f, settings)
            reasons[reason or "valid"] += 1
            if f["vehicle_ts"]:
                lags.append(feed_ts - f["vehicle_ts"])
            key = (f["vehicle_id"], f["vehicle_ts"])
            total += 1
            if key in seen:
                repeated += 1
            else:
                new += 1
                seen.add(key)
            routes[f["route_id"]] += 1
            vehicles.add(f["vehicle_id"])
            if f["vehicle_label"]:
                prefixes[f["vehicle_label"][0]] += 1
        out.append(f"| {fmt(t)} | {fmt(feed_ts)} | {len(msg.entity):,} | {new:,} |")
    out.append("")

    out += ["## Field coverage", "", "| Field | Present |", "| --- | --- |"]
    for name, count in sorted(fields_count.items(), key=lambda x: -x[1]):
        out.append(f"| `{name}` | {pct(count, entities)} |")
    out.append("")

    out += ["## Timing", ""]
    if lags:
        lags_sorted = sorted(lags)
        out.append(
            f"- Feed header minus vehicle report time: median {statistics.median(lags):.0f} s, "
            f"p95 {lags_sorted[int(0.95 * len(lags_sorted))]} s, max {max(lags):,} s"
        )
        out.append(
            f"- Older than 5 min: {pct(sum(x > 300 for x in lags), len(lags))}; "
            f"older than 30 min: {pct(sum(x > 1800 for x in lags), len(lags))}"
        )
    out.append(
        f"- Reports repeated from an earlier snapshot: {pct(repeated, total)} ({repeated:,} of {total:,})"
    )
    out.append("")

    out += ["## Validation with the current rules", "", "| Result | Reports | Share |", "| --- | --- | --- |"]
    for reason, count in reasons.most_common():
        out.append(f"| {reason} | {count:,} | {pct(count, entities)} |")
    out.append("")

    out += ["## Coverage", ""]
    out.append(f"- Distinct vehicles: {len(vehicles):,}; distinct routes: {len(routes):,}")
    out.append(f"- Busiest routes (reports): {', '.join(f'{r} ({c})' for r, c in routes.most_common(5))}")
    letters = ", ".join(f"{p}: {c:,}" for p, c in prefixes.most_common())
    out.append(f"- First letter of vehicle labels: {letters}")
    out.append("")

    if alerts:
        t, msg = alerts[-1]
        effects = Counter()
        for e in msg.entity:
            if e.HasField("alert"):
                from google.transit import gtfs_realtime_pb2

                effects[gtfs_realtime_pb2.Alert.Effect.Name(e.alert.effect)] += 1
        out += ["## Alerts", "", f"- {len(msg.entity)} alerts at {fmt(t)}"]
        out.append(f"- By effect: {', '.join(f'{k}: {v}' for k, v in effects.most_common())}")
        out.append("")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("files", nargs="*", help="archived positions_*.pb.gz / alerts_*.pb.gz files")
    parser.add_argument("--live", action="store_true", help="download from the live feed")
    parser.add_argument("--samples", type=int, default=6)
    parser.add_argument("--interval", type=float, default=10.0)
    parser.add_argument("--out", help="write the report to this file")
    args = parser.parse_args()
    settings = Settings.from_env()

    if args.live:
        items, manifest = load_live(settings, args.samples, args.interval)
        source = f"the live feed ({settings.feed_base_url})"
    elif args.files:
        items, manifest = load_files(args.files), None
        source = f"{len(args.files)} archived files"
    else:
        parser.error("give files or --live")
    report = profile(items, manifest, settings, source)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(report.rstrip("\n") + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(report)


if __name__ == "__main__":
    main()
