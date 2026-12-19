# Shortcuts for Linux, macOS and WSL. On Windows PowerShell, use the commands in the README.
PY ?= python3
DAY ?= 2026/11/18
HOUR ?= 12

.PHONY: install up down topics test lint typecheck check schedule-download schedule-profile schedule-load psql explore-live profile-archive fetch-archive live replay replay-dry

install:            ## create the virtual environment, install everything and the git hooks
	$(PY) -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]" && pre-commit install

up:                 ## start Kafka, create topics, open the UI on :8080
	docker compose up -d

down:               ## stop and remove the containers
	docker compose down

topics:             ## list Kafka topics
	docker exec tm-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --list

test:               ## tests with the coverage report
	pytest --cov

lint:               ## ruff and file checks, same as on every commit
	pre-commit run --all-files

typecheck:
	mypy src

check: lint typecheck test   ## everything CI runs

schedule-download:  ## milestone 2: download GTFS.zip if TransMilenio published a new one
	tm-schedule download

schedule-profile:   ## milestone 2: describe the newest GTFS.zip
	tm-schedule profile --out docs/schedule-profile.md

schedule-load:      ## milestone 2: load the newest GTFS.zip into PostgreSQL
	tm-schedule load

psql:               ## open a SQL console on the project database
	docker exec -it tm-postgres psql -U tm -d transmilenio

explore-live:       ## milestone 0: profile the live feed
	$(PY) scripts/explore_feed.py --live --samples 6 --interval 10 --out docs/data-profile-live.md

fetch-archive:      ## download one hour of the community archive (DAY=2026/11/18 HOUR=12)
	$(PY) scripts/fetch_archive.py $(DAY) --hour $(HOUR)

profile-archive:    ## milestone 0: profile the downloaded archive
	$(PY) scripts/explore_feed.py data/archive/raw/$(DAY)/*.pb.gz --out docs/data-profile.md

live:               ## milestone 1: poll the live feed into Kafka
	tm-producer live

replay:             ## milestone 1: replay the archive into Kafka at 10x speed
	tm-producer replay data/archive/raw/$(DAY) --speed 10

replay-dry:         ## replay without Kafka, to check the data
	tm-producer replay data/archive/raw/$(DAY) --dry-run
