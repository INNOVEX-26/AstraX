# Maritime Surveillance Backend (Person 2)

FastAPI + SQLite service that receives ship detections from the SAR detection
pipeline (Person 1), compares them with AIS data, calculates a **review-priority
score**, and serves the results to the map frontend (Person 3).

> **Demo integrity notice**
> - The bundled AIS data is **SYNTHETIC** and is labelled `SYNTHETIC` in every API response.
> - `AIS_DATA_UNAVAILABLE` and `UNMATCHED_CANDIDATE` mean "needs human review", **not** "illegal" or "dark vessel".
> - `risk_score` is a transparent heuristic for ordering a review queue. It is **not** a probability.
> - The matching radius (5 km) and time window (30 min) are **demo configuration**, not validated thresholds.

---

## 1. Requirements

- Python **3.11 or newer** (`python --version`)
- No internet access is needed at run time.

## 2. First-time setup

Run everything from the `backend/` folder.

**Windows (PowerShell)**
```
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
If activation is blocked, run `Set-ExecutionPolicy -Scope Process Bypass` once in that window.

**Mac / Linux**
```
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 3. Start the server

```
uvicorn app.main:app --host 127.0.0.1 --port 8000
```
(add `--reload` while developing)

- Health check: http://127.0.0.1:8000/api/v1/health -> `{"status":"ok","service":"maritime-backend","api_version":"v1"}`
- Interactive API docs: http://127.0.0.1:8000/docs

The SQLite database `maritime.db` is created automatically in `backend/` on first start.

**Other laptops on the same network:** start with `--host 0.0.0.0`, allow port 8000 through
the firewall, and share your LAN IP. If the frontend runs on another machine, also set
`FRONTEND_ORIGIN=http://<frontend-ip>:5173` (see section 5).

## 4. Quick check (also works for Person 1 and Person 3)

In a second terminal, with the virtual environment active:
```
python check_backend.py                                   # health, docs, AIS data, CORS
python check_backend.py --post data/sample_detection_batch.json   # also stores the sample batch
python check_backend.py --url http://192.168.1.20:8000    # a backend on another machine
python check_backend.py --origin http://localhost:5174    # also test one more frontend origin
```
`check_backend.py` uses only the Python standard library. Exit code 0 means all checks passed.

## 5. Configuration (environment variables)

`.env` files are **not** loaded automatically. Set variables in the terminal before starting uvicorn.

| Variable | Default | Meaning |
|---|---|---|
| `FRONTEND_ORIGIN` | empty | Extra allowed browser origins, comma-separated. `http://127.0.0.1:5173` and `http://localhost:5173` are always allowed. |
| `MATCH_RADIUS_KM` | `5` | AIS matching distance (inclusive). Demo assumption. |
| `MATCH_TIME_WINDOW_MIN` | `30` | AIS matching time window, +/- minutes around scene time (inclusive). Demo assumption. |
| `REVIEW_THRESHOLD` | `50` | Score at or above this gets label `REVIEW_REQUIRED`. |
| `MAX_REQUEST_BYTES` | `5242880` | Maximum request body size (5 MiB). Larger requests get HTTP 413. |
| `MAX_DETECTIONS_PER_BATCH` | `5000` | Maximum detections per batch. |
| `AIS_CSV_PATH` | `data/sample_ais.csv` | AIS records file. Relative paths are relative to `backend/`. |
| `AIS_COVERAGE_PATH` | `data/sample_ais_coverage.json` | AIS coverage declaration file. |
| `DATABASE_URL` | `sqlite:///./maritime.db` | Database location (relative to the folder you start uvicorn from, so start it in `backend/`). |

Setting a variable:
- PowerShell: `$env:MATCH_RADIUS_KM="10"`
- cmd: `set MATCH_RADIUS_KM=10`
- Mac/Linux: `export MATCH_RADIUS_KM=10`

Stored results are computed when a batch arrives. After changing matching or AIS settings,
stop the server, delete `maritime.db`, restart, and re-send the batch.

## 6. API summary

All routes are under `/api/v1`. Full field-level detail is in `BACKEND_HANDOFF.md` and at `/docs`.

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | Liveness check |
| POST | `/detections/bulk` | Ingest a detection batch (idempotent on `batch_id`) |
| GET | `/detections` | List enriched detections. Filters: `batch_id`, `ais_status`, `min_risk`, `limit`, `offset` |
| GET | `/detections/{detection_id}` | One detection. Pass `?batch_id=` (IDs are only unique per batch) |
| GET | `/metrics/summary` | Totals, per-status counts, high-priority count. Optional `?batch_id=` |
| GET | `/ais/status` | What AIS data was loaded (counts, skipped rows, provenance, coverage) |

Errors always have the shape `{"error": {"code": "...", "message": "..."}}`.

## 7. How the backend decides

### AIS status (the backend is the only place this is decided)

1. **`AIS_DATA_UNAVAILABLE`**: no usable AIS records, or no declared coverage, or the detection's
   place/time is outside the declared coverage box and time window. An empty AIS file never
   implies coverage. Nothing is claimed about AIS.
2. Otherwise take the AIS rows within the time window of the scene time and find the nearest.
   - nearest within the radius -> **`AIS_MATCHED`**
   - otherwise -> **`UNMATCHED_CANDIDATE`** (inside declared coverage, no nearby AIS row)

`nearest_ais_distance_km` and `nearest_ais_timestamp_utc` describe the nearest row inside the
time window; they are `null` when there is none, and always `null` for `AIS_DATA_UNAVAILABLE`.

### Review-priority score (0-100)

| Factor | Points |
|---|---|
| AIS mismatch | 35 only if `UNMATCHED_CANDIDATE` (0 for matched and unavailable) |
| Detector confidence | 25 x confidence |
| CFAR corroboration | 15 if confirmed |
| Repeat observations | 5 per extra independent observation, max 15 |
| Data quality | GOOD 10, MODERATE 5, POOR/UNKNOWN 0 |

The total is rounded half-up. Every record returns `risk_reasons` (plain-language lines) and
`risk_breakdown` (points per factor). `review_label` is `REVIEW_REQUIRED` at or above the
threshold, otherwise `LOW_PRIORITY`.

`repeat_count` is supplied by Person 1 and cannot be verified here; it must count independent
scenes or observations only.

## 8. Replacing the AIS data

Both files are read **once at startup**. Replace them, then restart the server.

**AIS CSV** (UTF-8; a header row is required; column order does not matter):
```
mmsi,timestamp_utc,latitude,longitude,sog_knots,cog_deg,source,is_synthetic
999000001,2026-11-20T04:29:00Z,13.0505,80.3105,8.2,115,SYNTHETIC DEMO AIS,true
```
- `mmsi`: digits only, kept as text (leading zeros preserved)
- `timestamp_utc`: ISO-8601 **with** a timezone (`Z` or an offset); timestamps without a timezone are skipped
- `latitude` -90..90, `longitude` -180..180; `sog_knots` >= 0 and `cog_deg` 0..360 may be blank
- `source` must be non-empty; `is_synthetic` is `true`/`false`
- Bad rows are **skipped and counted**; see `GET /api/v1/ais/status` for counts and reasons

**Coverage JSON** (separate file; the AIS CSV alone never implies coverage):
```
{
  "source_name": "SYNTHETIC DEMO AIS",
  "data_provenance": "SYNTHETIC",
  "coverage_declared": true,
  "time_start_utc": "2026-11-20T04:00:00Z",
  "time_end_utc": "2026-11-20T05:00:00Z",
  "bbox": {"min_longitude": 79.5, "min_latitude": 12.5, "max_longitude": 81.0, "max_latitude": 13.5},
  "coverage_notes": "free text"
}
```
If the coverage says `REAL` but any AIS row is marked synthetic, the data is labelled `SYNTHETIC`.

## 9. Example

Send the sample batch (use `curl.exe` on Windows PowerShell, `curl` elsewhere):
```
curl.exe -X POST http://127.0.0.1:8000/api/v1/detections/bulk -H "Content-Type: application/json" --data "@data/sample_detection_batch.json"
```
First send returns HTTP **201**; sending the same batch again returns **200** with
`"idempotent_replay": true` and does not duplicate anything.

Expected results for the three sample detections:

| Detection | `ais_status` | nearest AIS | `risk_score` | `review_label` |
|---|---|---|---|---|
| SYNTH-SHIP-001 | `AIS_MATCHED` | 0.078 km | 47 | `LOW_PRIORITY` |
| SYNTH-SHIP-002 | `UNMATCHED_CANDIDATE` | 13.075 km | 64 | `REVIEW_REQUIRED` |
| SYNTH-SHIP-003 | `AIS_DATA_UNAVAILABLE` | none | 22 | `LOW_PRIORITY` |

One record from the response (`SYNTH-SHIP-002`):
```json
{
  "detection_id": "SYNTH-SHIP-002",
  "batch_id": "synthetic-demo-batch-001",
  "scene_id": "S1A-SYNTHETIC-CHENNAI-001",
  "acquisition_time_utc": "2026-11-20T04:30:00Z",
  "scene_data_provenance": "SYNTHETIC",
  "latitude": 13.1,
  "longitude": 80.42,
  "confidence": 0.76,
  "detector": "CFAR",
  "estimated_length_m": null,
  "evidence_id": null,
  "cfar_confirmed": false,
  "repeat_count": 1,
  "geolocation_quality": "GOOD",
  "bbox_pixels": [300.0, 220.0, 327.0, 241.0],
  "ais_status": "UNMATCHED_CANDIDATE",
  "ais_source": "SYNTHETIC DEMO AIS",
  "ais_data_provenance": "SYNTHETIC",
  "nearest_ais_distance_km": 13.075,
  "nearest_ais_timestamp_utc": "2026-11-20T04:29:00Z",
  "risk_score": 64,
  "risk_reasons": [
    "No corresponding AIS record inside declared AIS coverage (candidate for human review; AIS data may be incomplete)",
    "Detector confidence 0.76 (a detector score, not a calibrated probability)",
    "No independent CFAR corroboration",
    "No repeat observation across independent scenes",
    "Geolocation quality GOOD"
  ],
  "review_label": "REVIEW_REQUIRED",
  "risk_breakdown": {
    "model": "review-priority-heuristic-v1",
    "factors": {"ais_mismatch": 35.0, "detector_confidence": 19.0, "cfar_corroboration": 0.0, "repeat_observations": 0.0, "data_quality": 10.0},
    "max_points": {"ais_mismatch": 35, "detector_confidence": 25, "cfar_corroboration": 15, "repeat_observations": 15, "data_quality": 10},
    "total_before_rounding": 64.0
  }
}
```

## 10. Tests

```
pytest -v
```
Each test uses its own temporary database; your `maritime.db` is not touched.

## 11. Troubleshooting

| Symptom | Fix |
|---|---|
| `uvicorn` not found / `ModuleNotFoundError` | Activate the virtual environment, then `pip install -r requirements.txt` |
| `Address already in use` | Another process uses port 8000. Stop it, or use `--port 8001` and tell the team |
| Browser shows a CORS error | The frontend origin is not allowed. Start with `FRONTEND_ORIGIN=http://localhost:<port>` (Vite moves to 5174 if 5173 is busy). Verify with `python check_backend.py --origin <origin>` |
| Everything is `AIS_DATA_UNAVAILABLE` | Open `/api/v1/ais/status`. Look at `warnings`, `csv_error`, `coverage_error`; check the files and `AIS_*_PATH` variables, then restart |
| HTTP 409 `BATCH_CONFLICT` | That `batch_id` already exists with different content. Use a new `batch_id` |
| HTTP 409 `AMBIGUOUS_DETECTION_ID` | Add `?batch_id=...` to the detail request |
| Old results after changing settings | Stop the server, delete `maritime.db`, restart, re-send the batch |
| Table or column errors after pulling new code | The schema changed. Stop the server, delete `maritime.db`, restart |

## 12. Project layout

```
backend/
  app/
    main.py            app setup, CORS, size limit, startup
    config.py          environment variables and defaults
    schemas.py         request and response models (validation)
    models.py db.py    SQLite tables and session
    errors.py          uniform error format
    middleware.py      request body size limit
    api/detections.py  bulk ingest, list, detail, summary
    api/ais.py         AIS status route
    services/
      ais_loader.py    AIS CSV parser (skips and counts bad rows)
      coverage.py      AIS coverage declaration
      ais_store.py     loaded AIS data + "is there coverage here?" rule
      ais_matcher.py   Haversine distance + the 3 AIS statuses
      risk_scoring.py  review-priority score, reasons, label
  data/                sample batch, sample AIS CSV, sample coverage JSON
  tests/               pytest suite
  check_backend.py     pre-flight check script (standard library only)
  .env.example  requirements.txt  pytest.ini
```

## 13. Known limitations

- AIS data is loaded once at startup; results are computed and stored at ingest time.
- AIS matching scans every AIS row per detection. Fine for demo-sized data; a very large AIS file would need pre-indexing.
- The backend trusts Person 1's `repeat_count`, confidence and geolocation quality.
- No authentication: intended for a local or trusted-network demo only.
- Evidence images are not served by this backend; `evidence_id` is only an identifier (or `null`).
