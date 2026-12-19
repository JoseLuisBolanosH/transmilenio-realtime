# TransMilenio Real-Time Pipeline

[![CI](https://github.com/JoseLuisBolanosH/transmilenio-realtime/actions/workflows/ci.yml/badge.svg)](https://github.com/JoseLuisBolanosH/transmilenio-realtime/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Kafka 4.4](https://img.shields.io/badge/kafka-4.4-black)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A streaming data pipeline for Bogotá's bus system. It reads the live position of the 5,500–7,000
buses that TransMilenio publishes through GTFS-Realtime, sends them through Kafka, processes them
with Spark Structured Streaming and stores the history in Apache Iceberg tables. The goal is to
answer operational questions in real time: how many buses each route runs, how often they really
pass, where they bunch together, and whether the feed itself is healthy.

> Status: **milestone 2 of 6 in progress** (static schedule in PostgreSQL). See the [roadmap](#roadmap).

## Architecture

```mermaid
flowchart LR
    feed["TransMilenio GTFS-RT<br/>positions.pb, alerts.pb"] --> producer["Producer (Python)<br/>validate, deduplicate,<br/>save raw snapshot"]
    archive["Archived snapshots<br/>(replay mode)"] --> producer
    producer --> kafka["Kafka 4.4 (KRaft)<br/>tm.positions.v1<br/>tm.alerts.v1<br/>tm.feed_health.v1<br/>tm.dlq.v1"]
    kafka --> spark["Spark 4.1<br/>Structured Streaming"]
    spark --> iceberg["Iceberg 1.12 on MinIO<br/>bronze / silver / gold"]
    spark --> pg["PostgreSQL<br/>last 48 h of metrics"]
    pg --> grafana["Grafana<br/>dashboard and alerts"]
    zip["GTFS.zip<br/>(daily schedule)"] --> airflow["Airflow"] --> dims["Schedule tables"] --> spark
```

Milestones 2–6 add the right side of the diagram (Spark, Iceberg, Grafana, Airflow).

## What the data looks like

Profile of 16 consecutive snapshots at the morning peak (2026-11-18, 07:20–07:30 Bogotá time).
Full report: [docs/data-profile.md](docs/data-profile.md).

| Measure | Value |
| --- | --- |
| Vehicles per snapshot | 5,522 – 5,618 |
| Feed refresh interval | ~35 s |
| Fields always present | trip, route, stop, stop sequence, lat/lon, report time, vehicle id, label, plate |
| Fields never present | speed, bearing, occupancy, stop status |
| Delay between bus report and publication | median 54 s, p95 80 s |
| Reports repeated from the previous snapshot | 7.3 % |
| Stale reports (> 10 min, sent to the DLQ) | 0.5 %, from 38 "ghost" vehicles |
| Invalid position (latitude 0) | 8 reports |

Real-world problems this project handles: repeated reports, a feed that refreshes its header
without new data, ghost vehicles, a feed that freezes for hours, no speed field, and no official
history. Decisions are recorded in [docs/adr](docs/adr).

## Quick start

You need Docker, Git and Python 3.12. Everything Python runs inside a virtual environment.

```bash
# 1. Create the virtual environment and install (Linux, macOS, WSL)
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest                                  # all tests should pass

# 2. Start Kafka, create the topics, open the UI at http://localhost:8080
docker compose up -d

# 3a. Live feed: poll every 10 s and publish to Kafka
tm-producer live

# 3b. Or replay archived data (works even when the feed is down)
python scripts/fetch_archive.py 2026/11/18 --hour 12      # 7-8 a.m. Bogotá: ~130 files, ~19 MB
tm-producer replay data/archive/raw/2026/11/18 --speed 10

# 4. Static schedule: download GTFS.zip, describe it, load it into PostgreSQL
tm-schedule download
tm-schedule profile --out docs/schedule-profile.md
tm-schedule load
tm-schedule status
```

On Windows PowerShell, step 1 is:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Useful flags: `--dry-run` (no Kafka, just print what would be sent), `--once` (one poll),
`--no-save-raw` (do not keep raw snapshots). Settings live in `.env` (copy `.env.example`).

## Development

Pre-commit hooks, type checking, a coverage floor and a protected `main` branch: the workflow is
described in [CONTRIBUTING.md](CONTRIBUTING.md) and changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Kafka topics

| Topic | Key | One message is | Retention |
| --- | --- | --- | --- |
| `tm.positions.v1` | vehicle id | one validated vehicle report | 3 days |
| `tm.alerts.v1` | alert id | one service alert | 7 days |
| `tm.feed_health.v1` | file name | one poll: changed or not, counts, latency, frozen flag | 7 days |
| `tm.dlq.v1` | — | one rejected report and the reason | 14 days |

## Static schedule in PostgreSQL

`tm-schedule load` turns every file of `GTFS.zip` into a table of the `gtfs` schema (`gtfs.routes`,
`gtfs.stops`, `gtfs.trips`, `gtfs.stop_times`, ...), with the values exactly as published. The new
version is built in a staging schema and swapped in one transaction, so queries never see a
half-loaded schedule; each load is logged in `gtfs_meta.feed_versions`. Details and trade-offs:
[ADR 0003](docs/adr/0003-static-schedule-load.md).

```sql
-- Planned stops of one trip, in order (all columns are text in the raw layer)
SELECT st.stop_sequence::int AS seq, st.arrival_time, s.stop_name
FROM gtfs.stop_times st JOIN gtfs.stops s USING (stop_id)
WHERE st.trip_id = 'TTABA0652.15.12462'
ORDER BY seq;
```

## Project structure

```text
src/tm_rt/        producer package: feed client, validation, deduplication, pipelines, replay
src/tm_rt/schedule/  static schedule: download, profile and load GTFS.zip into PostgreSQL
scripts/          explore_feed.py (data profile), fetch_archive.py (download archived days)
tests/            unit tests with synthetic feeds, plus an optional test on real snapshots
docs/             data profile and architecture decision records
docker-compose.yml  Kafka (KRaft), topic setup, Kafka UI, PostgreSQL, optional producer container
```

## Roadmap

- [x] 0. Explore the feed and write the data profile
- [x] 1. Producer into Kafka with validation, deduplication, raw archive and replay
- [ ] 2. Load the daily GTFS schedule and measure how many real-time trips match it
  - [x] Download only new versions, profile the files, raw load into PostgreSQL with an atomic swap
  - [ ] Typed schedule model and the real-time match report
- [ ] 3. Spark Structured Streaming into Iceberg (bronze and silver) on MinIO
- [ ] 4. Metrics (arrivals, headways, bunching, delay) and a Grafana dashboard
- [ ] 5. Airflow for the daily schedule and Iceberg maintenance; feed-frozen alerts
- [ ] 6. Write-up, demo video, optional AWS deployment with Terraform

## Data source and credits

- Real-time and schedule data: **TransMilenio S.A.**, published as open data since
  2026-11-04 at https://gtfs.transmilenio.gov.co. No license is stated; this project only reads
  the feed at a respectful rate and does not redistribute it.
- Archived snapshots used for replay: the community archive at
  https://github.com/Fozzy3/parallel-computing-final (2026-11-11 to 2026-11-24). Files are
  downloaded on demand and never committed here.

## License

Code: MIT (see [LICENSE](LICENSE)). Data: see above.
