# AstraX architecture

```mermaid
flowchart LR
  A[SatelliteProvider] --> B[Preprocessor / SNAP]
  B --> C[Processed georeferenced rasters]
  C --> D[DetectorPlugin / CFAR or optional YOLO]
  D --> E[Candidate report and PNG review evidence]
  E --> F[API v1 batch connector]
  F --> G[FastAPI backend]
  H[AISProvider and declared coverage] --> G
  G --> I[Backend AIS association]
  I --> J[ReviewStrategy / review priority]
  J --> K[Detection and summary APIs]
  K --> L[React / Leaflet dashboard]
  G --> M[Private evidence storage]
  M --> L
```

## Data ownership

The satellite application owns its source product metadata, processed raster, candidate report, and visual evidence generation. The backend owns persistence, AIS status, AIS match explanations, and final `review_priority_score`. The dashboard presents returned data and never assigns AIS state or review scores to live records.

An unknown acquisition timestamp stays null. No file modification time is substituted. Without a timestamp, time-based AIS matching is skipped and the status is `AIS_DATA_UNAVAILABLE`. An unmatched candidate is returned only when usable AIS records and applicable declared coverage exist. Coverage describes data availability and does not guarantee radio reception.

Provenance values are `REAL`, `SYNTHETIC`, and `UNKNOWN`. DEMO frontend records are isolated from LIVE API records. Synthetic end-to-end tests are not real satellite evidence.

## Storage and service boundaries

The backend currently uses SQLAlchemy with SQLite and safe in-place/additive migrations. Evidence PNG files are stored under `ASTRAX_EVIDENCE_DIR`; the database stores a generated ID and metadata, not a client-supplied path. The frontend receives a controlled content URL. The default local API has no authentication and is not a production deployment configuration.

Plugin contracts and the shared output format are described in [PLUGIN_ARCHITECTURE.md](PLUGIN_ARCHITECTURE.md) and [DETECTION_OUTPUT_SCHEMA.md](DETECTION_OUTPUT_SCHEMA.md).
