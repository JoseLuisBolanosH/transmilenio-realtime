"""Download GTFS.zip only when TransMilenio publishes a new version.

manifest.json lists every published file with its last_modified time. That time becomes part of the
file name (data/gtfs/GTFS_20261217T091944Z.zip), so a version already on disk is never downloaded again.
"""

from __future__ import annotations

import os
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from tm_rt.feed import FeedClient
from tm_rt.schedule.gtfs_zip import GtfsFormatError

GTFS_FILE = "GTFS.zip"


def announced_version(manifest: dict) -> str | int | float | None:
    """last_modified of GTFS.zip in manifest.json, or None when it is not listed."""
    for entry in manifest.get("files", []):
        if entry.get("file_name") == GTFS_FILE:
            return entry.get("last_modified")
    return None


def version_stamp(last_modified: str | int | float) -> str:
    """Normalize last_modified (ISO text or Unix time) to a UTC stamp such as 20261217T091944Z."""
    if isinstance(last_modified, int | float):
        seconds = last_modified / 1000 if last_modified > 1e11 else last_modified  # milliseconds?
        moment = datetime.fromtimestamp(seconds, tz=UTC)
    else:
        text = str(last_modified).strip().replace("Z", "+00:00")
        moment = datetime.fromisoformat(text)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def download_gtfs(client: FeedClient, dest_dir: str | Path) -> tuple[Path, bool]:
    """Download the announced GTFS.zip into dest_dir. Returns (path, True if it was downloaded now)."""
    version = announced_version(client.manifest())
    if version is None:
        raise GtfsFormatError("manifest.json does not list GTFS.zip")
    folder = Path(dest_dir)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"GTFS_{version_stamp(version)}.zip"
    if path.exists():
        return path, False

    part = path.with_name(path.name + ".part")
    with client.session.get(f"{client.base_url}/{GTFS_FILE}", stream=True, timeout=client.timeout_s) as resp:
        resp.raise_for_status()
        with open(part, "wb") as out:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                out.write(chunk)

    # Only a complete, readable zip gets the final name; a broken download is deleted.
    try:
        with zipfile.ZipFile(part) as zf:
            broken = zf.testzip()
    except zipfile.BadZipFile as exc:
        part.unlink()
        raise GtfsFormatError(f"the downloaded {GTFS_FILE} is not a valid zip") from exc
    if broken is not None:
        part.unlink()
        raise GtfsFormatError(f"the downloaded {GTFS_FILE} is damaged ({broken})")
    os.replace(part, path)
    return path, True
