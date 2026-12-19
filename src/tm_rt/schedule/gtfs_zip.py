"""Read a static GTFS zip without extracting it.

A GTFS feed is a zip of CSV files (agency.txt, stops.txt, trips.txt, ...). This module lists those files,
reads their headers and streams their rows. Real feeds are not always clean, so it accepts a UTF-8 byte
order mark, CRLF line endings, files inside a sub-folder, odd column names and Windows-1252 text.
"""

from __future__ import annotations

import codecs
import csv
import io
import re
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

# Files that every GTFS feed must have, plus at least one of the two service calendars.
REQUIRED_FILES = ("agency", "stops", "routes", "trips", "stop_times")
SERVICE_FILES = ("calendar", "calendar_dates")

_NOT_ALLOWED = re.compile(r"[^a-z0-9_]+")
_STAMP = re.compile(r"(\d{8}T\d{6}Z)")


class GtfsFormatError(ValueError):
    """The zip is not a usable GTFS feed."""


@dataclass(frozen=True)
class GtfsFile:
    table: str  # name of the table it becomes, e.g. "stop_times"
    member: str  # path inside the zip, e.g. "gtfs/stop_times.txt"
    size: int  # uncompressed size in bytes


def clean_name(raw: str) -> str:
    """Turn a file or column name into a safe SQL identifier: ' Stop ID' -> 'stop_id'."""
    name = _NOT_ALLOWED.sub("_", raw.replace("\ufeff", "").strip().lower()).strip("_")
    if not name:
        name = "unnamed"
    if name[0].isdigit():
        name = f"c_{name}"
    return name


def list_files(zf: zipfile.ZipFile) -> list[GtfsFile]:
    """The .txt files of the feed, one per table, sorted by table name."""
    files: dict[str, GtfsFile] = {}
    for info in zf.infolist():
        path = PurePosixPath(info.filename)
        if info.is_dir() or path.suffix.lower() != ".txt":
            continue
        if path.name.startswith(".") or "__MACOSX" in path.parts:  # files added by macOS when zipping
            continue
        table = clean_name(path.stem)
        if table in files:
            raise GtfsFormatError(f"{table}.txt appears twice in the zip")
        files[table] = GtfsFile(table, info.filename, info.file_size)
    return [files[name] for name in sorted(files)]


def missing_files(tables: Iterable[str]) -> list[str]:
    """Required files that are not in the feed (empty list = all present)."""
    present = set(tables)
    missing = [f"{name}.txt" for name in REQUIRED_FILES if name not in present]
    if not present.intersection(SERVICE_FILES):
        missing.append("calendar.txt or calendar_dates.txt")
    return missing


def detect_encoding(zf: zipfile.ZipFile, member: str) -> str:
    """'utf-8-sig' when the whole file is valid UTF-8 (with or without BOM), otherwise 'cp1252'."""
    decoder = codecs.getincrementaldecoder("utf-8")()
    with zf.open(member) as handle:
        try:
            while chunk := handle.read(1 << 20):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            return "cp1252"
    return "utf-8-sig"


def _reader(handle, encoding: str):
    text = io.TextIOWrapper(handle, encoding=encoding, errors="replace", newline="")
    return csv.reader(text)


def read_header(zf: zipfile.ZipFile, member: str, encoding: str = "utf-8-sig") -> list[str]:
    """Column names of a file, cleaned; repeated names get a suffix (_2, _3, ...)."""
    with zf.open(member) as handle:
        header = next(_reader(handle, encoding), None)
    if not header or not any(cell.strip() for cell in header):
        raise GtfsFormatError(f"{member} has no header line")
    columns: list[str] = []
    for cell in header:
        name = base = clean_name(cell)
        n = 2
        while name in columns:
            name, n = f"{base}_{n}", n + 1
        columns.append(name)
    return columns


def iter_rows(zf: zipfile.ZipFile, member: str, encoding: str = "utf-8-sig") -> Iterator[list[str]]:
    """Data rows after the header, as lists of strings. Blank lines are skipped."""
    with zf.open(member) as handle:
        reader = _reader(handle, encoding)
        next(reader, None)
        for row in reader:
            if any(cell.strip() for cell in row):
                yield row


def published_at(path: str | Path) -> datetime | None:
    """Publication time encoded in names like GTFS_20261217T091944Z.zip (None if absent)."""
    match = _STAMP.search(Path(path).name)
    if not match:
        return None
    return datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
