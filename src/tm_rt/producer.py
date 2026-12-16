"""Command line entry point.

tm-producer live                       poll gtfs.transmilenio.gov.co and publish to Kafka
tm-producer replay data/archive/raw    replay archived snapshots into Kafka
add --dry-run to print what would be published, without Kafka
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

import requests

from tm_rt.archive import RawArchive
from tm_rt.config import Settings
from tm_rt.feed import FeedClient
from tm_rt.pipeline import AlertsPipeline, PositionsPipeline
from tm_rt.replay import list_snapshots, replay
from tm_rt.sinks import KafkaSink, MemorySink

log = logging.getLogger("tm_rt")
_stop = False


def _handle_stop(signum, frame) -> None:  # noqa: ARG001
    global _stop
    _stop = True
    log.info("stopping after the current poll...")


def _summary(kind: str, health: dict) -> str:
    if health.get("error"):
        return f"{kind}: ERROR {health['error']}"
    if not health["changed"]:
        frozen = " FROZEN" if health["frozen"] else ""
        return f"{kind}: unchanged (no new data for {health['seconds_since_new_data']}s){frozen}"
    text = (
        f"{kind}: {health['entities']} entities, {health['published']} published, "
        f"{health['duplicates']} duplicates, {health['invalid']} invalid"
    )
    if health["invalid_reasons"]:
        text += f" {health['invalid_reasons']}"
    if health.get("gap_s") and health["gap_s"] > 120:
        text += f" (gap {health['gap_s']:.0f}s)"
    return text


def _make_sink(settings: Settings, dry_run: bool):
    return MemorySink(keep=False) if dry_run else KafkaSink(settings.kafka_bootstrap)


def run_live(settings: Settings, dry_run: bool, save_raw: bool, once: bool) -> None:
    sink = _make_sink(settings, dry_run)
    archive = RawArchive(settings.raw_dir) if save_raw else None
    client = FeedClient(settings.feed_base_url, settings.http_timeout_s)
    pipelines = {
        "positions": PositionsPipeline(settings, sink, archive),
        "alerts": AlertsPipeline(settings, sink, archive),
    }
    next_alerts = 0.0
    log.info("polling %s every %.0fs (dry_run=%s)", settings.feed_base_url, settings.poll_interval_s, dry_run)
    while not _stop:
        started = time.time()
        kinds = ["positions"] + (["alerts"] if started >= next_alerts else [])
        if "alerts" in kinds:
            next_alerts = started + settings.alerts_interval_s
        for kind in kinds:
            try:
                snap = client.fetch(kind)
            except requests.RequestException as exc:
                health = pipelines[kind].record_error(f"{type(exc).__name__}: {exc}")
            else:
                health = pipelines[kind].process(snap)
            log.info(_summary(kind, health))
        if once:
            break
        time.sleep(max(1.0, settings.poll_interval_s - (time.time() - started)))
    sink.flush()


def run_replay(settings: Settings, path: str, speed: float, dry_run: bool, kinds: list[str]) -> None:
    files = list_snapshots(path, kinds)
    if not files:
        log.error("no archived snapshots found under %s", path)
        sys.exit(1)
    sink = _make_sink(settings, dry_run)
    pipelines = {"positions": PositionsPipeline(settings, sink), "alerts": AlertsPipeline(settings, sink)}
    log.info("replaying %d files from %s at speed %s (dry_run=%s)", len(files), path, speed or "max", dry_run)

    def on_result(item, health):
        log.info("%s  %s", item.path.name, _summary(item.kind, health))

    replay(files, pipelines, speed=speed, on_result=on_result, should_stop=lambda: _stop)
    sink.flush()
    if dry_run:
        log.info("dry run totals by topic: %s", dict(sink.counts))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="tm-producer", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    live = sub.add_parser("live", help="poll the live feed")
    live.add_argument("--dry-run", action="store_true", help="do not send to Kafka")
    live.add_argument("--no-save-raw", action="store_true", help="do not keep raw snapshots on disk")
    live.add_argument("--once", action="store_true", help="poll one time and exit")

    rep = sub.add_parser("replay", help="replay archived snapshots")
    rep.add_argument("path", help="folder with positions_*.pb.gz / alerts_*.pb.gz files")
    rep.add_argument("--speed", type=float, default=0.0, help="0 = as fast as possible, 10 = 10x real time")
    rep.add_argument("--kinds", nargs="+", default=["positions", "alerts"], choices=["positions", "alerts"])
    rep.add_argument("--dry-run", action="store_true", help="do not send to Kafka")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)
    settings = Settings.from_env()

    if args.command == "live":
        run_live(settings, args.dry_run, save_raw=not args.no_save_raw, once=args.once)
    else:
        run_replay(settings, args.path, args.speed, args.dry_run, args.kinds)


if __name__ == "__main__":
    main()
