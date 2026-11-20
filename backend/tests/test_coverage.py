import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.services.coverage import load_coverage

DATA = Path(__file__).resolve().parent.parent / "data"


def at(h, m=0, s=0):
    return datetime(2026, 11, 20, h, m, s, tzinfo=timezone.utc)


def sample_cov():
    res = load_coverage(DATA / "sample_ais_coverage.json")
    assert res.error is None
    return res.coverage


def write_json(tmp_path, **overrides):
    d = json.loads((DATA / "sample_ais_coverage.json").read_text())
    d.update(overrides)
    p = tmp_path / "cov.json"
    p.write_text(json.dumps(d))
    return p


def test_inside_coverage():
    assert sample_cov().covers(13.05, 80.31, at(4, 30))
    assert sample_cov().covers(13.10, 80.42, at(4, 30))  # SYNTH-SHIP-002


def test_edges_are_inclusive():
    cov = sample_cov()
    assert cov.covers(13.5, 81.0, at(5, 0, 0))
    assert cov.covers(12.5, 79.5, at(4, 0, 0))


def test_outside_bbox():
    assert not sample_cov().covers(13.70, 80.80, at(4, 30))  # SYNTH-SHIP-003


@pytest.mark.parametrize("when", [at(3, 59, 59), at(5, 0, 1)])
def test_outside_time_window(when):
    assert not sample_cov().covers(13.05, 80.31, when)


def test_naive_time_never_covered():
    assert not sample_cov().covers(13.05, 80.31, datetime(2026, 11, 20, 4, 30))


def test_other_timezone_is_converted():
    ist = datetime.fromisoformat("2026-11-20T10:00:00+05:30")  # = 04:30 UTC
    assert sample_cov().covers(13.05, 80.31, ist)


def test_coverage_not_declared_means_no_coverage(tmp_path):
    cov = load_coverage(write_json(tmp_path, coverage_declared=False)).coverage
    assert cov is not None
    assert not cov.covers(13.05, 80.31, at(4, 30))


def test_missing_file(tmp_path):
    res = load_coverage(tmp_path / "nope.json")
    assert res.coverage is None and "not found" in res.error


def test_invalid_json(tmp_path):
    p = tmp_path / "cov.json"
    p.write_text("{oops")
    res = load_coverage(p)
    assert res.coverage is None and "not valid JSON" in res.error


def test_missing_bbox(tmp_path):
    d = json.loads((DATA / "sample_ais_coverage.json").read_text())
    del d["bbox"]
    p = tmp_path / "cov.json"
    p.write_text(json.dumps(d))
    res = load_coverage(p)
    assert res.coverage is None and "bbox" in res.error


def test_start_after_end(tmp_path):
    res = load_coverage(write_json(tmp_path, time_start_utc="2026-11-20T06:00:00Z"))
    assert res.coverage is None and "time_start_utc" in res.error


def test_bad_provenance_value(tmp_path):
    res = load_coverage(write_json(tmp_path, data_provenance="MAYBE"))
    assert res.coverage is None and "data_provenance" in res.error