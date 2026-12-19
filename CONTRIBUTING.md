# Contributing and development workflow

This file describes how the project is developed, so that anyone (including future me) can
set it up the same way and follow the same rules.

## Set up a development environment

You need Git, Python 3.12 (see `.python-version`) and Docker.

Windows (PowerShell):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
pre-commit install
```

Linux, macOS or WSL:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
pre-commit install
```

Every package lives inside `.venv`, which is never committed. A new dependency goes into
`pyproject.toml` first (runtime under `dependencies`, tools under `dev`), then
`pip install -e ".[dev]"` again, so the next person gets it too.

## Checks

The same checks run on your machine and in GitHub Actions:

| Check | Command | When it runs |
| --- | --- | --- |
| Lint and format (ruff and file hygiene) | `pre-commit run --all-files` | by itself on every `git commit` |
| Type check | `mypy src` | before opening a pull request |
| Tests and coverage (85 % minimum) | `pytest --cov` | before opening a pull request |

Tests marked `postgres` load data into a real database. Start it first with
`docker compose up -d postgres`; without it those tests are skipped on your machine. In CI they
run against a PostgreSQL service container and are never skipped (`TM_REQUIRE_PG=1`). Each test
works in its own throwaway schema, so your loaded schedule is not touched.

## Branches, commits and pull requests

- `main` is protected: changes arrive only through pull requests with green CI.
- One branch per change, named by type: `feat/static-gtfs`, `fix/stale-reports`,
  `docs/readme-demo`, `chore/update-actions`.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/):
  `feat: load the daily GTFS schedule`, `fix: drop reports with latitude 0`,
  `test: cover replay ordering`, `docs: explain the DLQ`, `ci: cache pip`, `chore: ...`.
- One issue per milestone; the pull request says `Closes #<issue>`.
- Pull requests are squash-merged, so each one becomes a single commit on `main`.

## Releases

Each finished milestone gets a version: update `CHANGELOG.md` and the `version` in
`pyproject.toml`, merge, then tag `main`:

```bash
git tag -a v0.2.0 -m "Milestone 2: static GTFS schedule"
git push origin v0.2.0
```

and create the GitHub release from that tag with the changelog notes.

## Data

Never commit data: `data/` is ignored, and the pre-commit hooks reject files over 500 KB.
Raw snapshots belong to TransMilenio and to the community archive (see the README).
