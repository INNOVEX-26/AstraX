# Backend Handoff (Person 2 -> Person 1 and Person 3)

Reference for everyone who talks to the backend. Setup and run instructions are in
`README_BACKEND.md`. Live, always-correct schemas are at `/docs` and `/openapi.json`.

**Base URL:** `http://127.0.0.1:8000` (use the host's LAN IP when on different laptops)
**API prefix:** `/api/v1`
**Quick check:** `python check_backend.py --url <base-url>`

---

## 1. Rules everyone must follow

1. **The backend alone decides** `ais_status`, `risk_score`, `risk_reasons`, `review_label`. Fields with those names sent by a client are ignored and never stored.
2. **Synthetic data must stay labelled.** `scene_data_provenance` and `ais_data_provenance` are returned on every record. Show `SYNTHETIC` visibly in the UI.
3. **Never describe a detection as illegal or a "dark vessel"** because of its AIS status. The statuses mean "matched", "needs review", or "cannot compare".
4. **`risk_score` is a review-priority heuristic, not a probability.**
5. **Matching radius and time window are demo settings** and should be disclosed as such.

## 2. Routes

| Method | Route | Success | Notes |
|---|---|---|---|
| GET | `/api/v1/health` | 200 | `{"status":"ok","service":"maritime-backend","api_version":"v1"}` |
| POST | `/api/v1/detections/bulk` | **201** new batch, **200** exact retry | Idempotent on `batch_id` |
| GET | `/api/v1/detections` | 200 | Filters below; returns an **object**, not a bare array |
| GET | `/api/v1/detections/{detection_id}` | 200 | **Always pass `?batch_id=`** |
| GET | `/api/v1/metrics/summary` | 200 | Optional `?batch_id=` |
| GET | `/api/v1/ais/status` | 200 | Extra (not in the original contract): what AIS data was loaded |

Treat any 2xx on the bulk route as success.

## 3. POST /api/v1/detections/bulk (Person 1 -> backend)

```json
{
  "schema_version": "1.0",
  "batch_id": "string, required, unique per submission",
  "scene": {
    "scene_id": "string, required",
    "platform": "string or null",
    "product_type": "string or null",
    "acquisition_time_utc": "ISO-8601 WITH timezone, required (e.g. 2026-11-20T04:30:00Z)",
    "data_provenance": "SYNTHETIC | REAL (required)",
    "crs": "EPSG:4326 (default)",
    "footprint_bbox": {"min_longitude": 0, "min_latitude": 0, "max_longitude": 0, "max_latitude": 0}
  },
  "detector": {"name": "string, required", "version": "string or null", "model_name": "string or null"},
  "detections": [
    {
      "detection_id": "string, required, unique within the batch",
      "latitude": "-90..90",
      "longitude": "-180..180",
      "confidence": "0..1",
      "bbox_pixels": "[x_min, y_min, x_max, y_max] or null",
      "estimated_length_m": "number >= 0, or null",
      "cfar_confirmed": "boolean (default false)",
      "repeat_count": "integer >= 1 (default 1)",
      "geolocation_quality": "GOOD | MODERATE | POOR | UNKNOWN (default UNKNOWN)",
      "evidence_id": "plain id or null"
    }
  ]
}
```

Validation notes:
- `acquisition_time_utc` without a timezone is **rejected** (422). Offsets are converted to UTC.
- `footprint_bbox` is stored but **not** used to reject detections.
- `detection_id` and `batch_id` are trimmed; blank values are rejected.
- `evidence_id`: letters, digits, `_`, `.`, `-` only, max 200 characters, must not start with `.` or contain `..`. Blank becomes `null`. **File paths and URLs are rejected.**
- An empty `detections` list is valid (a scene with no ships).
- Unknown extra fields are ignored.
- **Use globally unique `detection_id` values** (for example `<scene_id>-<number>`) so lookups are never ambiguous.
- `repeat_count` must count independent scenes/observations only; the backend cannot verify it.

**Response (200/201):**
```json
{
  "batch_id": "...",
  "scene_id": "...",
  "scene_data_provenance": "SYNTHETIC",
  "idempotent_replay": false,
  "detection_count": 3,
  "detections": [ /* enriched records, section 4 */ ]
}
```
Retrying an identical batch returns **200** with `idempotent_replay: true` and the stored results.
Reusing a `batch_id` with **different** content returns **409 `BATCH_CONFLICT`**.

## 4. Enriched detection record (returned by every read route)

| Field | Type | Meaning |
|---|---|---|
| `detection_id`, `batch_id`, `scene_id` | string | Identifiers |
| `acquisition_time_utc` | ISO string (UTC) | Scene time; also the detection time |
| `scene_data_provenance` | `SYNTHETIC` / `REAL` | Provenance of the scene |
| `latitude`, `longitude` | number | Position |
| `confidence` | number 0..1 | Detector score (not a calibrated probability) |
| `detector` | string | Detector name |
| `estimated_length_m` | number or null | |
| `evidence_id` | string or null | Identifier only; the backend does not serve images |
| `cfar_confirmed` | boolean | |
| `repeat_count` | integer | |
| `geolocation_quality` | string | GOOD / MODERATE / POOR / UNKNOWN |
| `bbox_pixels` | number[4] or null | |
| `ais_status` | string | `AIS_MATCHED`, `UNMATCHED_CANDIDATE`, `AIS_DATA_UNAVAILABLE` |
| `ais_source` | string or null | Name of the AIS source |
| `ais_data_provenance` | `SYNTHETIC` / `REAL` / null | Provenance of the AIS data |
| `nearest_ais_distance_km` | number or null | Nearest AIS row inside the time window; null if none or unavailable |
| `nearest_ais_timestamp_utc` | ISO string or null | Time of that AIS row |
| `risk_score` | integer 0..100 | Review-priority heuristic |
| `risk_reasons` | string[] | Plain-language explanation lines |
| `review_label` | `REVIEW_REQUIRED` / `LOW_PRIORITY` | `REVIEW_REQUIRED` at or above the threshold |
| `risk_breakdown` | object | `{model, factors{...points}, max_points{...}, total_before_rounding}` |

`ais_status` meaning:

| Status | Meaning |
|---|---|
| `AIS_MATCHED` | An AIS row within the radius and time window was found |
| `UNMATCHED_CANDIDATE` | Inside declared AIS coverage, but no nearby row. Candidate for human review only |
| `AIS_DATA_UNAVAILABLE` | No AIS data, no declared coverage, or outside the coverage area/time. **No comparison is made and 0 mismatch points are added** |

## 5. GET /api/v1/detections (Person 3)

Query parameters (all optional):

| Parameter | Rule |
|---|---|
| `batch_id` | Exact match |
| `ais_status` | One of the three statuses, otherwise 422 |
| `min_risk` | Integer 0..100; returns `risk_score >= min_risk` |
| `limit` | 1..1000, default 500 |
| `offset` | >= 0, default 0 |

Response:
```json
{"detections": [ /* records */ ], "returned": 3, "total_matching": 3, "limit": 500, "offset": 0}
```
Sorted by `risk_score` descending (ties in insertion order). `total_matching` is the count
**before** `limit`/`offset`, so a UI can tell when the list was cut off.

## 6. GET /api/v1/detections/{detection_id}

Returns one record. Detection IDs are only unique within a batch, so always send
`?batch_id=<the record's batch_id>`.
- unknown ID -> **404** `DETECTION_NOT_FOUND`
- ID exists in more than one batch and no `batch_id` given -> **409** `AMBIGUOUS_DETECTION_ID`

## 7. GET /api/v1/metrics/summary

```json
{
  "total_detections": 3,
  "by_ais_status": {"AIS_MATCHED": 1, "UNMATCHED_CANDIDATE": 1, "AIS_DATA_UNAVAILABLE": 1},
  "high_priority_count": 1,
  "review_threshold": 50,
  "batch_count": 1,
  "scene_data_provenance": {"SYNTHETIC": 3},
  "batch_id": null
}
```
All three statuses are always present (0 when empty). `high_priority_count` = records labelled
`REVIEW_REQUIRED`. With `?batch_id=` the counts cover only that batch (an unknown batch gives zeros).

## 8. GET /api/v1/ais/status (extra)

Shows what was loaded at startup: `ais_records_loaded`, `csv_rows_total`, `csv_rows_skipped`,
`csv_skipped_by_reason`, `csv_error`, `coverage_loaded`, `coverage_declared`, `coverage_error`,
`source_name`, `data_provenance`, `time_start_utc`, `time_end_utc`, `bbox`, `coverage_notes`,
`warnings`. Useful for a "SYNTHETIC DATA" banner in the UI.

## 9. Errors

Always `{"error": {"code": "...", "message": "..."}}`.

| HTTP | `code` | When |
|---|---|---|
| 400 | `MALFORMED_JSON` | Body is not valid JSON |
| 404 | `DETECTION_NOT_FOUND` | Unknown detection ID |
| 404 | `NOT_FOUND` | Unknown route |
| 405 | `METHOD_NOT_ALLOWED` | Wrong HTTP method |
| 409 | `BATCH_CONFLICT` | `batch_id` reused with different content |
| 409 | `AMBIGUOUS_DETECTION_ID` | Same detection ID in several batches, no `batch_id` given |
| 413 | `PAYLOAD_TOO_LARGE` | Body over the size limit |
| 422 | `VALIDATION_ERROR` | Invalid body or query. The message names the field, e.g. `detections[0].latitude: Input should be less than or equal to 90` |
| 500 | `INTERNAL_ERROR` | Unexpected error (no internal details returned) |

## 10. Limits and defaults

| Item | Value | Env variable |
|---|---|---|
| Request body size | 5 MiB | `MAX_REQUEST_BYTES` |
| Detections per batch | 5000 | `MAX_DETECTIONS_PER_BATCH` |
| List `limit` | default 500, max 1000 | (fixed) |
| Matching radius | 5 km, inclusive | `MATCH_RADIUS_KM` |
| Matching time window | +/- 30 min, inclusive | `MATCH_TIME_WINDOW_MIN` |
| Review threshold | 50 | `REVIEW_THRESHOLD` |
| Extra CORS origins | none | `FRONTEND_ORIGIN` (comma-separated) |
| AIS files | `data/sample_ais.csv`, `data/sample_ais_coverage.json` | `AIS_CSV_PATH`, `AIS_COVERAGE_PATH` |
| Database | `sqlite:///./maritime.db` | `DATABASE_URL` |

CORS: `http://127.0.0.1:5173` and `http://localhost:5173` are always allowed; methods GET, POST, OPTIONS.

## 11. Score formula (max 100)

| Factor | Points |
|---|---|
| AIS mismatch | 35 if `UNMATCHED_CANDIDATE`, otherwise 0 |
| Detector confidence | 25 x confidence |
| CFAR corroboration | 15 if `cfar_confirmed` |
| Repeat observations | 5 per extra independent observation, max 15 (1 -> 0, 2 -> 5, 3 -> 10, 4+ -> 15) |
| Data quality | GOOD 10, MODERATE 5, POOR/UNKNOWN 0 |

Rounded half-up. A record with unavailable AIS can score at most 65.

## 12. Differences from `SHARED_INTEGRATION_CONTRACT.md`

The contract did not define these, so the backend chose:

| Topic | Backend behaviour |
|---|---|
| List response shape | Object with `detections`, `returned`, `total_matching`, `limit`, `offset` |
| Summary response shape | As section 7 |
| Detail route | Needs `?batch_id=`; 409 if ambiguous |
| Status codes for bulk | 201 for a new batch, 200 for an exact retry |
| `review_label` values | `REVIEW_REQUIRED` / `LOW_PRIORITY`, threshold 50 |
| Repeat points, quality points, matching radius and window | As sections 10 and 11 |
| Extra fields | `risk_breakdown` (includes a `model` name), `scene_data_provenance` |
| Extra route | `GET /api/v1/ais/status` |
| Contract example score | The contract's example shows a score of 65 for inputs that the formula scores at 82. The backend follows the formula |

## 13. Sample results (for checking your integration)

With the bundled sample files, `synthetic-demo-batch-001` produces:

| Detection | `ais_status` | `nearest_ais_distance_km` | `risk_score` | `review_label` |
|---|---|---|---|---|
| SYNTH-SHIP-001 | `AIS_MATCHED` | 0.078 | 47 | `LOW_PRIORITY` |
| SYNTH-SHIP-002 | `UNMATCHED_CANDIDATE` | 13.075 | 64 | `REVIEW_REQUIRED` |
| SYNTH-SHIP-003 | `AIS_DATA_UNAVAILABLE` | null | 22 | `LOW_PRIORITY` |

Summary for that batch: total 3, one of each status, high priority 1.
