# AstraX API v1 contract

Base prefix: `/api/v1`. JSON timestamps must include a timezone; returned timestamps are UTC. API-owned AIS and review fields are computed by the backend. Client-supplied `ais_status`, `risk_score`, or review-priority values are ignored and never used as authority.

## Endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Service/API version health check. |
| `POST /detections/bulk` | Validate and idempotently store one detection batch. |
| `GET /detections` | List records with optional `batch_id`, `ais_status`, `min_review_priority_score` (or deprecated `min_risk`), and `limit`. Default limit 100; maximum is `MAX_DETECTION_RESULTS` (500 by default). Response explicitly includes `count`, `limit`, and `truncated`. |
| `GET /detections/{detection_id}` | Return the complete record, scene, detector, review explanation, and evidence metadata. |
| `GET /metrics/summary` | Backend-calculated counts, averages, score distribution, and provenance counts. Empty averages are `null`. |
| `GET /ais/status` | Loaded AIS source, data/coverage state, warnings, and declared coverage meaning. |
| `POST /evidence` | Multipart upload of PNG evidence. Fields: `detection_id`, `source_scene_id`, `data_provenance`, and `file`. |
| `GET /evidence/{evidence_id}` | Evidence metadata, generated content URL, and provenance. |
| `GET /evidence/{evidence_id}/content` | Controlled PNG retrieval by generated evidence ID. |

If both score-threshold names are supplied, the list request is rejected. A limit above the configured maximum is rejected. `min_risk` is a temporary compatibility alias; use `min_review_priority_score` in new clients.

## Batch request

```json
{
  "schema_version": "1.0",
  "batch_id": "scene-x-cfar-run-20261120",
  "scene": {
    "scene_id": "scene-x",
    "platform": "Sentinel-1A",
    "product_type": "IW_GRDH_1S",
    "acquisition_time_utc": null,
    "data_provenance": "UNKNOWN",
    "crs": null,
    "footprint_bbox": null
  },
  "detector": {"name": "CFAR", "version": "0.1", "model_name": null},
  "detections": [{
    "detection_id": "scene-x:DET-000001",
    "source_detection_id": "DET-000001",
    "latitude": 13.2,
    "longitude": 80.4,
    "confidence": 0.82,
    "bbox_pixels": [10, 20, 17, 24],
    "estimated_length_m": null,
    "geolocation_quality": "UNKNOWN",
    "evidence_id": null
  }]
}
```

`acquisition_time_utc` is nullable. If it is missing, no timestamp is invented and time-based AIS matching is skipped; the stored response has `AIS_DATA_UNAVAILABLE` with a reason. Provenance is one of `REAL`, `SYNTHETIC`, or `UNKNOWN`. A missing CRS remains null. Coordinates and confidence must be finite and in range. Pixel boxes are `[x_min, y_min, x_max, y_max]` with positive width/height. Detection IDs must be unique within a batch and globally unique in storage.

Batch IDs are idempotency keys. Repeating the same batch ID with the same canonical validated payload returns the existing records and sets `idempotent_replay: true`. Reusing it with a different payload returns HTTP 409 `BATCH_CONFLICT`. Reusing a detection ID under another batch returns HTTP 409 `DETECTION_ID_CONFLICT`.

If an `evidence_id` is present, it must identify an uploaded PNG associated with the same detection ID, scene ID, and provenance. An arbitrary path is never accepted.

## Response shapes

Bulk ingestion returns `batch_id`, `scene_id`, `scene_data_provenance`, `idempotent_replay`, `detection_count`, and backend `detections`. A list returns:

```json
{"detections": [], "count": 0, "limit": 100, "truncated": false}
```

Detection responses include source/global IDs, scene and acquisition metadata, detector fields, coordinates, confidence, pixel bounds, evidence ID, all three AIS states, AIS reason/source/provenance/nearest-match fields, and `review_priority_score` with an explanation breakdown. `risk_score` is temporarily returned as a compatibility alias. The score ranks review work; it is not a probability of illegal activity.

The summary includes `total_detections`, counts for `AIS_MATCHED`, `UNMATCHED_CANDIDATE`, and `AIS_DATA_UNAVAILABLE`, `review_required_count`, nullable averages, `review_priority_distribution`, and `observations_by_provenance`.

Errors use `{"error":{"code":"...","message":"..."}}`. Validation errors are HTTP 422, conflicts HTTP 409, and missing records HTTP 404. Unknown acquisition time always produces `AIS_DATA_UNAVAILABLE`. `UNMATCHED_CANDIDATE` is meaningful only when usable AIS observations and applicable declared coverage exist; the coverage declaration does not guarantee radio reception.

## Machine-readable request schema

See [`schemas/api-v1-batch.schema.json`](schemas/api-v1-batch.schema.json). JSON Schema cannot express all server checks (global ID uniqueness, idempotency, evidence ownership, or configured maximum sizes); those remain backend validations.
