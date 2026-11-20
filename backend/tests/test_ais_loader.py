from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.services.ais_loader import load_ais_csv

DATA = Path(__file__).resolve().parent.parent / "data"
HEADER = "mmsi,timestamp_utc,latitude,longitude,sog_knots,cog_deg,source,is_synthetic\n"
GOOD = "999000001,2026-11-20T04:29:00Z,13.05,80.31,8.2,115,SYNTHETIC DEMO AIS,true\n"


def write(tmp_path, text, encoding="utf-8"):
    p = tmp_path / "ais.csv"
    p.write_bytes(text.encode(encoding))
    return p


def test_sample_csv_loads():
    records, report = load_ais_csv(DATA / "sample_ais.csv")
    assert report.rows_loaded == 2 and report.rows_skipped == 0 and report.error is None
    r = records[0]
    assert r.mmsi == "999000001" and isinstance(r.mmsi, str)
    assert r.is_synthetic is True
    assert r.timestamp_utc == datetime(2026, 11, 20, 4, 29, tzinfo=timezone.utc)
    assert (r.latitude, r.longitude) == (13.0505, 80.3105)
    assert r.source == "SYNTHETIC DEMO AIS"


def test_mmsi_leading_zeros_preserved(tmp_path):
    records, _ = load_ais_csv(write(tmp_path, HEADER + GOOD.replace("999000001", "000123456")))
    assert records[0].mmsi == "000123456"


def test_zero_byte_file(tmp_path):
    records, report = load_ais_csv(write(tmp_path, ""))
    assert records == [] and report.file_found and "empty" in report.error


def test_header_only_file(tmp_path):
    records, report = load_ais_csv(write(tmp_path, HEADER))
    assert records == [] and report.rows_total == 0 and report.error is None


def test_missing_file_does_not_crash(tmp_path):
    records, report = load_ais_csv(tmp_path / "nope.csv")
    assert records == [] and report.file_found is False and "not found" in report.error


def test_missing_required_column(tmp_path):
    text = "mmsi,timestamp_utc,latitude,longitude\n999000001,2026-11-20T04:29:00Z,13,80\n"
    records, report = load_ais_csv(write(tmp_path, text))
    assert records == [] and "is_synthetic" in report.error


BAD_ROWS = [
    ("999000002,2026-11-20T04:29:00Z,95,80.31,8,115,SRC,true", "bad_latitude"),
    ("999000003,2026-11-20T04:29:00Z,13.05,abc,8,115,SRC,true", "bad_longitude"),
    ("999000004,2026-11-20T04:29:00,13.05,80.31,8,115,SRC,true", "naive_timestamp"),
    ("999000005,yesterday,13.05,80.31,8,115,SRC,true", "bad_timestamp"),
    ("ABC,2026-11-20T04:29:00Z,13.05,80.31,8,115,SRC,true", "bad_mmsi"),
    ("999000007,2026-11-20T04:29:00Z,13.05,80.31,8,115,,true", "missing_source"),
    ("999000008,2026-11-20T04:29:00Z,13.05,80.31,8,115,SRC,maybe", "bad_is_synthetic"),
    ("999000009,2026-11-20T04:29:00Z,13.05", "wrong_column_count"),
    ("999000010,2026-11-20T04:29:00Z,13.05,80.31,-5,115,SRC,true", "bad_sog"),
    ("999000011,2026-11-20T04:29:00Z,13.05,80.31,8,400,SRC,true", "bad_cog"),
]


@pytest.mark.parametrize("row,reason", BAD_ROWS)
def test_each_bad_row_is_skipped_with_reason(tmp_path, row, reason):
    records, report = load_ais_csv(write(tmp_path, HEADER + row + "\n"))
    assert records == []
    assert report.rows_skipped == 1
    assert report.skipped_by_reason == {reason: 1}


def test_bad_rows_skipped_good_rows_kept_and_counted(tmp_path):
    text = HEADER + GOOD + "\n".join(r for r, _ in BAD_ROWS) + "\n"
    records, report = load_ais_csv(write(tmp_path, text))
    assert len(records) == 1
    assert report.rows_total == len(BAD_ROWS) + 1
    assert report.rows_loaded == 1
    assert report.rows_skipped == len(BAD_ROWS)
    assert report.skipped_by_reason == {reason: 1 for _, reason in BAD_ROWS}


@pytest.mark.parametrize(
    "text,expected",
    [("true", True), ("TRUE", True), ("1", True),
     ("false", False), ("False", False), ("0", False), (" no ", False)],
)
def test_is_synthetic_parsed_as_real_boolean(tmp_path, text, expected):
    row = f"999000001,2026-11-20T04:29:00Z,13.05,80.31,8,115,SRC,{text}\n"
    records, _ = load_ais_csv(write(tmp_path, HEADER + row))
    assert records[0].is_synthetic is expected  # "false" must NOT become True


def test_blank_sog_and_cog_are_allowed(tmp_path):
    row = "999000001,2026-11-20T04:29:00Z,13.05,80.31,,,SRC,true\n"
    records, report = load_ais_csv(write(tmp_path, HEADER + row))
    assert report.rows_skipped == 0
    assert records[0].sog_knots is None and records[0].cog_deg is None


def test_blank_lines_are_not_counted(tmp_path):
    records, report = load_ais_csv(write(tmp_path, HEADER + "\n" + GOOD + "\n\n"))
    assert len(records) == 1 and report.rows_total == 1 and report.rows_skipped == 0


def test_excel_bom_header_is_handled(tmp_path):
    records, report = load_ais_csv(write(tmp_path, HEADER + GOOD, encoding="utf-8-sig"))
    assert len(records) == 1 and report.error is None


def test_timestamp_offset_converted_to_utc(tmp_path):
    row = "999000001,2026-11-20T10:00:00+05:30,13.05,80.31,8,115,SRC,true\n"
    records, _ = load_ais_csv(write(tmp_path, HEADER + row))
    assert records[0].timestamp_utc == datetime(2026, 11, 20, 4, 30, tzinfo=timezone.utc)