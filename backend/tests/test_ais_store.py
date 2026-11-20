import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.services.ais_store import AisStore, load_ais_store

DATA = Path(__file__).resolve().parent.parent / "data"
HEADER = "mmsi,timestamp_utc,latitude,longitude,sog_knots,cog_deg,source,is_synthetic\n"
SYNTH_ROW = "999000001,2026-11-20T04:29:00Z,13.05,80.31,8.2,115,SYNTHETIC DEMO AIS,true\n"
REAL_ROW = "123456789,2026-11-20T04:29:00Z,13.05,80.31,8.2,115,SOME PROVIDER,false\n"
T = datetime(2026, 11, 20, 4, 30, tzinfo=timezone.utc)


def cov_dict(**overrides):
    d = json.loads((DATA / "sample_ais_coverage.json").read_text())
    d.update(overrides)
    return d


def build(tmp_path, csv_text, cov=None):
    csv_p = tmp_path / "ais.csv"
    csv_p.write_bytes(csv_text.encode())
    cov_p = tmp_path / "cov.json"
    if cov is not None:
        cov_p.write_text(json.dumps(cov))  # cov=None -> coverage file does not exist
    return load_ais_store(csv_p, cov_p)


@pytest.mark.parametrize("csv_text", ["", HEADER])
def test_empty_csv_never_implies_coverage(tmp_path, csv_text):
    store = build(tmp_path, csv_text, cov_dict())
    assert store.coverage is not None and store.coverage.coverage_declared
    assert store.coverage_applies(13.05, 80.31, T) is False
    assert store.warnings


def test_missing_csv_never_implies_coverage(tmp_path):
    cov_p = tmp_path / "cov.json"
    cov_p.write_text(json.dumps(cov_dict()))
    store = load_ais_store(tmp_path / "nope.csv", cov_p)
    assert store.coverage_applies(13.05, 80.31, T) is False


def test_records_without_coverage_do_not_imply_coverage(tmp_path):
    store = build(tmp_path, HEADER + SYNTH_ROW, cov=None)
    assert len(store.records) == 1
    assert store.coverage is None and store.coverage_error
    assert store.coverage_applies(13.05, 80.31, T) is False


def test_sample_files_ship_1_2_covered_ship_3_not():
    store = load_ais_store(DATA / "sample_ais.csv", DATA / "sample_ais_coverage.json")
    assert store.warnings == []
    assert store.coverage_applies(13.05, 80.31, T) is True    # SYNTH-SHIP-001
    assert store.coverage_applies(13.10, 80.42, T) is True    # SYNTH-SHIP-002
    assert store.coverage_applies(13.70, 80.80, T) is False   # SYNTH-SHIP-003
    assert store.source_name == "SYNTHETIC DEMO AIS"


def test_sample_provenance_is_synthetic():
    store = load_ais_store(DATA / "sample_ais.csv", DATA / "sample_ais_coverage.json")
    assert store.provenance == "SYNTHETIC"


def test_synthetic_rows_override_real_coverage_label(tmp_path):
    store = build(tmp_path, HEADER + SYNTH_ROW, cov_dict(data_provenance="REAL"))
    assert store.provenance == "SYNTHETIC"
    assert any("synthetic" in w for w in store.warnings)


def test_real_label_only_when_everything_is_real(tmp_path):
    store = build(tmp_path, HEADER + REAL_ROW, cov_dict(data_provenance="REAL"))
    assert store.provenance == "REAL"


def test_no_data_means_no_provenance_claim():
    assert AisStore().provenance is None
    assert AisStore().coverage_applies(13.05, 80.31, T) is False