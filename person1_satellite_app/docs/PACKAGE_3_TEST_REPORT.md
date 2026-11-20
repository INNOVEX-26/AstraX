# Package 3 Test Report

Date: 2026-11-20

## Scope

Shared API v1 batch export, metadata handling, local backend POST connector, offline queue, and retry queue.

## Automated verification

- `tests/test_package3.py`: **5 passed**
- Full Person 1 application test suite: **36 passed**
- CLI help confirms `export-batch`, `send-batch`, and `retry-pending` commands are registered.

## Cases covered

1. Batch export follows schema version 1.0 and maps CFAR/geolocation fields.
2. Explicit scene metadata and provenance are preserved.
3. Missing acquisition time, footprint and provenance remain missing/UNKNOWN rather than being fabricated.
4. GeoTIFF footprint extraction from georeferenced raster.
5. Backend unavailable -> payload saved in pending queue.
6. Retry success -> queued file removed.

## Not yet verified

- POST against Person 2's actual backend implementation.
- Real Sentinel-1 scene metadata and real detections.
- Evidence upload; local crops are not hosted and `evidence_id` stays null.
- Full multi-person frontend/backend integration.
