"""Reading and profiling a static GTFS zip (no database needed)."""

import zipfile
from datetime import UTC, datetime

import pytest
from conftest import make_gtfs_zip

from tm_rt.schedule.gtfs_zip import (
    GtfsFormatError,
    clean_name,
    detect_encoding,
    iter_rows,
    list_files,
    missing_files,
    published_at,
    read_header,
)
from tm_rt.schedule.profile import profile_zip, to_markdown


def test_clean_name_makes_safe_identifiers():
    assert clean_name("\ufeffStop_ID ") == "stop_id"
    assert clean_name("Nombre (es)") == "nombre_es"
    assert clean_name("2nd_name") == "c_2nd_name"
    assert clean_name("***") == "unnamed"


def test_list_files_ignores_folders_and_mac_extras(tmp_path):
    path = make_gtfs_zip(tmp_path / "g.zip", folder="gtfs/", raw={"__MACOSX/._stops.txt": b"x"})
    with zipfile.ZipFile(path) as zf:
        files = list_files(zf)
    assert [f.table for f in files] == [
        "agency",
        "calendar",
        "routes",
        "stop_times",
        "stops",
        "trips",
    ]
    assert files[0].member == "gtfs/agency.txt"


def test_duplicate_file_is_an_error(tmp_path):
    path = make_gtfs_zip(tmp_path / "g.zip", raw={"other/stops.txt": b"stop_id\n1\n"})
    with zipfile.ZipFile(path) as zf, pytest.raises(GtfsFormatError, match="twice"):
        list_files(zf)


def test_missing_files():
    assert missing_files(["agency", "stops", "routes", "trips", "stop_times", "calendar_dates"]) == []
    assert missing_files(["agency", "stops"]) == [
        "routes.txt",
        "trips.txt",
        "stop_times.txt",
        "calendar.txt or calendar_dates.txt",
    ]


def test_header_with_bom_crlf_and_repeated_names(tmp_path):
    data = "\ufeffstop_id,Stop Name,stop_name\r\n1,A,B\r\n\r\n2,C,D\r\n".encode()
    path = make_gtfs_zip(tmp_path / "g.zip", drop=("stops.txt",), raw={"stops.txt": data})
    with zipfile.ZipFile(path) as zf:
        assert read_header(zf, "stops.txt") == ["stop_id", "stop_name", "stop_name_2"]
        assert list(iter_rows(zf, "stops.txt")) == [["1", "A", "B"], ["2", "C", "D"]]


def test_empty_header_is_an_error(tmp_path):
    path = make_gtfs_zip(tmp_path / "g.zip", drop=("stops.txt",), raw={"stops.txt": b"\n1,2\n"})
    with zipfile.ZipFile(path) as zf, pytest.raises(GtfsFormatError, match="no header"):
        read_header(zf, "stops.txt")


def test_detect_encoding(tmp_path):
    path = make_gtfs_zip(
        tmp_path / "g.zip",
        raw={"utf8.txt": "nombre\nUsaquén\n".encode(), "win.txt": "nombre\nUsaquén\n".encode("cp1252")},
    )
    with zipfile.ZipFile(path) as zf:
        assert detect_encoding(zf, "utf8.txt") == "utf-8-sig"
        assert detect_encoding(zf, "win.txt") == "cp1252"
        assert list(iter_rows(zf, "win.txt", "cp1252")) == [["Usaquén"]]


def test_published_at_from_file_name():
    assert published_at("data/gtfs/GTFS_20261217T091944Z.zip") == datetime(
        2026, 12, 17, 9, 19, 44, tzinfo=UTC
    )
    assert published_at("my_feed.zip") is None


def test_profile_counts_rows_and_checks_the_schedule(tmp_path):
    path = make_gtfs_zip(
        tmp_path / "GTFS_20261217T091944Z.zip",
        changes={
            "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
            "TTABA0652.15.12462,07:18:52,07:18:52,61871,1\n"
            "TTABA0700.01.10001,24:06:30,24:06:30,61871,2\n"
            "GHOST,25:00:00,25:00:00,61871,1\n",
            "calendar_dates.txt": "service_id,date,exception_type\nLV,20261225,2\nLV,20261227,1\n",
        },
    )
    report = profile_zip(path)
    rows = {f["table"]: f["rows"] for f in report["files"]}
    assert rows == {
        "agency": 1,
        "calendar": 1,
        "calendar_dates": 2,
        "routes": 2,
        "stop_times": 3,
        "stops": 2,
        "trips": 2,
    }
    trips_file = next(f for f in report["files"] if f["table"] == "trips")
    assert trips_file["empty_columns"] == ["trip_headsign"]
    assert report["missing"] == []
    assert report["checks"]["routes"] == {"route_types": {"bus": 2}}
    assert report["checks"]["trips"] == {"trips": 2, "service_ids": 1}
    assert report["checks"]["stop_times"] == {
        "trips_with_times": 3,
        "rows_with_unknown_trip": 1,
        "latest_hour": 25,
        "rows_after_midnight": 2,
    }
    assert report["checks"]["calendar"] == {"first_date": "20261101", "last_date": "20261231"}
    assert report["checks"]["calendar_dates"]["exception_types"] == {"removed": 1, "added": 1}

    text = to_markdown(report, generated=datetime(2026, 12, 17, 10, 0))
    assert "published 2026-12-17 09:19 UTC" in text
    assert "| stop_times.txt | 3 |" in text
    assert "1 rows point to a trip that is not in trips.txt" in text
    assert "latest hour 25" in text
    assert "All required GTFS files are present." in text


def test_profile_reports_missing_files(tmp_path):
    report = profile_zip(make_gtfs_zip(tmp_path / "g.zip", drop=("calendar.txt", "agency.txt")))
    assert report["missing"] == ["agency.txt", "calendar.txt or calendar_dates.txt"]
    assert "Missing required files" in to_markdown(report)
