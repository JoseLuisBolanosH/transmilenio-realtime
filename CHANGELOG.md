# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/): while the project is below 1.0, each finished
milestone is a new minor version (milestone 2 = 0.2.0, and so on).

## [Unreleased]

### Added

- `tm-schedule`: download GTFS.zip only when a new version is published, profile it and
  load it into PostgreSQL with an atomic swap (milestone 2, part 1).
- PostgreSQL 18 in Docker Compose and in CI.

### Fixed

- The coverage data file (`.coverage`) is no longer committed.

## [0.1.0] - 2026-12-16

### Added

- Milestone 0: feed profiler (`scripts/explore_feed.py`) and a profile of the morning peak
  of 2026-11-18 (`docs/data-profile.md`).
- Milestone 1: `tm-producer`, a Kafka producer with live and replay modes, validation rules,
  per-vehicle deduplication, a dead-letter topic, feed-health events and a raw snapshot archive.
- `scripts/fetch_archive.py` to download one day or hour of the community archive.
- Local Kafka 4.4 in KRaft mode with Docker Compose, topic creation and Kafka UI.
- Architecture decision records for replay mode and deduplication.
- Tooling: GitHub Actions CI (pre-commit hooks, mypy, pytest with an 85 % coverage floor,
  compose validation), pre-commit hooks, Dependabot for GitHub Actions, pull request template.

[Unreleased]: https://github.com/JoseLuisBolanosH/transmilenio-realtime/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/JoseLuisBolanosH/transmilenio-realtime/releases/tag/v0.1.0
