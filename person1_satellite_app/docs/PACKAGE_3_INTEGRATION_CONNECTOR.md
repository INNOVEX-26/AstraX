# Package 3 — Shared API Batch Export and Offline Connector

## What it adds

- Converts Person 1 detector output JSON into the shared API v1 request schema.
- Supports optional scene metadata JSON to avoid guessing Sentinel scene details.
- Automatically reads GeoTIFF footprint/CRS when possible; acquisition time is only extracted from known metadata tags.
- Marks provenance as `REAL`, `SYNTHETIC`, or `UNKNOWN`.
- Leaves acquisition time and scene footprint unset if not supplied; it does not invent them.
- Maps geolocation quality to `GOOD` only when coordinates and CRS are present and coordinates are valid; otherwise `UNKNOWN`/`POOR`.
- Sends JSON to `POST /api/v1/detections/bulk`.
- If the backend is unreachable or times out, writes the exact request into a local pending queue.
- Retries queued JSON and deletes the queue copy only after a successful HTTP response.

## Export

```powershell
python -m person1_app export-batch --input outputs/detections/detections.json --output outputs/integration/detection_batch.json --provenance UNKNOWN
```

For real scene metadata, create a JSON file (example):

```json
{
  "scene_id": "S1A_SCENE_ID",
  "platform": "Sentinel-1A",
  "product_type": "IW_GRDH_1S",
  "acquisition_time_utc": "2026-11-20T04:30:00Z",
  "data_provenance": "REAL",
  "crs": "EPSG:4326",
  "footprint_bbox": {
    "min_longitude": 79.5,
    "min_latitude": 12.5,
    "max_longitude": 81.0,
    "max_latitude": 13.5
  }
}
```

```powershell
python -m person1_app export-batch --input outputs/detections/detections.json --scene-metadata scene_metadata.json --output outputs/integration/detection_batch.json
```

**Do not copy the example metadata into a real-scene request without verifying it.**

## Send

```powershell
$env:MARITIME_BACKEND_URL = "http://127.0.0.1:8000"
python -m person1_app send-batch --input outputs/integration/detection_batch.json
```

A successful response returns exit code 0. If unavailable, the request is saved under `outputs/pending_batches/` and the command exits 3 so scripts can detect the queue state.

## Retry

```powershell
python -m person1_app retry-pending
```

## Limitations

- This does not upload evidence crops; `evidence_id` remains `null`.
- The connector assumes the backend route from `SHARED_INTEGRATION_CONTRACT.md`.
- No AIS status, risk score, or vessel identity is computed by Person 1.
- CFAR detections are candidates, not confirmed ships.
- The batch provenance is only as accurate as the metadata supplied by the operator.
