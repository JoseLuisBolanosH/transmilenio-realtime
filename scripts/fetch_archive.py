"""Download part of the community archive of TransMilenio's GTFS-Realtime feed.

The archive (https://github.com/Fozzy3/parallel-computing-final) holds snapshots from
2026-11-11 to 2026-11-24. It is large, so this script uses a sparse git checkout and only
downloads the day (and optionally the hour) you ask for.

    python scripts/fetch_archive.py 2026/11/18            # one full day (~3,500 files)
    python scripts/fetch_archive.py 2026/11/18 --hour 12  # 12:00-12:59 UTC = 7-8 a.m. in Bogota

Files land in data/archive/raw/YYYY/MM/DD/. They belong to the archive's author and to
TransMilenio: keep them out of your own repository (data/ is in .gitignore).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = "https://github.com/Fozzy3/parallel-computing-final"
DEST = Path("data/archive")


# Without these options git repacks after every small download and a day takes many minutes.
FAST = ["-c", "gc.auto=0", "-c", "maintenance.auto=false"]


def git(*args: str, cwd: Path | None = None) -> None:
    print("+ git", " ".join(args), file=sys.stderr)
    subprocess.run(["git", *FAST, *args], cwd=cwd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("day", help="YYYY/MM/DD, between 2026/11/11 and 2026/11/24")
    parser.add_argument("--hour", type=int, help="only this UTC hour (0-23); Bogota is UTC-5")
    args = parser.parse_args()

    if not re.fullmatch(r"\d{4}/\d{2}/\d{2}", args.day):
        parser.error("day must look like 2026/11/18")
    stamp = args.day.replace("/", "")
    when = f"{stamp}T{args.hour:02d}" if args.hour is not None else stamp

    if not (DEST / ".git").exists():
        DEST.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "--depth", "1", "--filter=blob:none", "--sparse", REPO, str(DEST))
        git("sparse-checkout", "set", "--no-cone", "/README.md", cwd=DEST)
    git(
        "sparse-checkout",
        "add",
        f"/raw/{args.day}/positions_{when}*",
        f"/raw/{args.day}/alerts_{when}*",
        cwd=DEST,
    )
    folder = DEST / "raw" / args.day
    count = len(list(folder.glob("*.pb.gz"))) if folder.exists() else 0
    print(f"{count} files in {folder}", file=sys.stderr)


if __name__ == "__main__":
    main()
