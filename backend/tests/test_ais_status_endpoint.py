from pathlib import Path

from app.main import app
from app.services.ais_store import AisStore, get_ais_store, load_ais_store

DATA = Path(__file__).resolve().parent.parent / "data"
URL = "/api/v1/ais/status"


def test_status_with_sample_data(client):
    store = load_ais_store(DATA / "sample_ais.csv", DATA / "sample_ais_coverage.json")
    app.dependency_overrides[get_ais_store] = lambda: store
    body = client.get(URL).json()
    assert body["ais_records_loaded"] == 2
    assert body["csv_rows_skipped"] == 0
    assert body["coverage_declared"] is True
    assert body["data_provenance"] == "SYNTHETIC"
    assert body["time_start_utc"] == "2026-11-20T04:00:00Z"
    assert body["bbox"]["max_latitude"] == 13.5


def test_status_with_nothing_loaded(client):
    app.dependency_overrides[get_ais_store] = lambda: AisStore()
    body = client.get(URL).json()
    assert body["ais_records_loaded"] == 0
    assert body["coverage_declared"] is False
    assert body["data_provenance"] is None