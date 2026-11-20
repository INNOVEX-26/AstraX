# Detection output schema

The stable candidate output is versioned with the containing batch (`schema_version: "1.0"`). A candidate contains a globally namespaced `detection_id` plus the original `source_detection_id`, finite WGS84 center coordinates, confidence in `[0,1]`, optional pixel box and estimated length, a geolocation-quality label, and optional uploaded `evidence_id`.

```json
{
  "detection_id": "scene-42:CFAR-000001",
  "source_detection_id": "CFAR-000001",
  "latitude": 13.2,
  "longitude": 80.4,
  "confidence": 0.82,
  "bbox_pixels": [10, 20, 17, 24],
  "estimated_length_m": null,
  "geolocation_quality": "UNKNOWN",
  "evidence_id": null
}
```

The API rejects non-finite/out-of-range coordinates and confidence, malformed or non-positive pixel boxes, duplicate IDs within a batch, invalid provenance, naive timestamps, unsupported schema versions, and evidence IDs that do not belong to the submitted detection/scene/provenance. Detector-provided AIS status and review score are not candidate fields and are ignored if supplied as extra request data.

Use `null` for measurements or metadata that are genuinely unknown. Do not manufacture acquisition time, CRS, geolocation quality, vessel identity, or AIS status. See the complete batch JSON Schema in [`schemas/api-v1-batch.schema.json`](schemas/api-v1-batch.schema.json).
