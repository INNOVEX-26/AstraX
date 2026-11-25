# Remaining limitations

## Satellite data and processing

- No original Sentinel-1 SAFE archive was found in the local raw-input folder. Ignored Candidate B outputs include a 5001 × 5001 two-band Float32 BigTIFF with `Sigma0_VV`/`Sigma0_VH`, EPSG:32644, and 10 m pixel spacing; its VV/VH previews, SNAP graphs/log, receipts, and validation reports are also present. Read-only raster inspection succeeded, and the scene-validation report says `PASS_WITH_WARNINGS`. The receipt distinguishes a failed native SNAP output receipt from the completed derivative BigTIFF receipt. This supports raster readability and metadata checks, but without the original SAFE the input identity, processing provenance, and full containment in the actual source scene cannot be independently verified. No new SNAP run was started and no existing output was overwritten.
- A reproducible real 50 × 50 km ROI from an authenticated SAFE product, with source-footprint containment independently checked, remains unverified. The existing local derivative is approximately 50.01 km per side by its 5001-pixel dimensions and declared 10 m spacing. The synthetic suite validates ROI planning and graph construction, not real-scene geolocation or vessel accuracy.
- Automatic local UTM selection is implemented from SAFE manifest/geolocation metadata for ordinary UTM latitudes. Polar scenes outside UTM bounds require an explicitly selected appropriate projected CRS.
- Candidate B's scene-specific preflight script still points at one named local SAFE path and fixed ROI center; it is a reproducibility aid for that candidate, not a general job runner. Its execution remains blocked without the source product and SNAP installation.
- CFAR produces candidates, not vessel classifications. No independently sourced labelled reference set is available for precision, recall, false-alarm, or real-scene performance reporting. The generated synthetic SAR-style pack supports raster/annotation and CFAR smoke tests only; its geometric target labels are not expert annotations. YOLO has no verified SAR checkpoint, training provenance, or licence approval. The generated pack must not be represented as LS-SSDD or Sentinel-1.
- VV/VH matching is a conservative association by geographic footprint overlap or center distance (100 m default). It preserves source measurements and does not prove independent support. No labelled fusion benchmark exists.

## AIS and review

- The repository contains generated demo AIS CSV/coverage metadata and the original sample fixtures; all checked-in AIS rows are synthetic. No live AIS provider or radio receiver is configured. The LIVE demo seeder adds ten synthetic candidates over three scene batches with uploaded illustrative evidence; it is a repeatable integration fixture, not operational traffic data.
- Declared coverage is metadata about available records, not guaranteed radio reception. AIS interpolation is restricted to same-MMSI bracketed observations with speed consistency and reports an endpoint half-span metric, not a confidence bound.
- Review priority is a transparent 0–100 heuristic. AIS-unmatched candidates are not illegal-vessel findings. Threshold weights are project assumptions and are not calibrated to an operational human-review outcome dataset.

## Service and operations

- The local API has no authentication/authorization, rate limiting, or production storage controls. Do not expose the default server to an untrusted network.
- Evidence upload is retry-idempotent, but there is no retention/expiry job for evidence uploaded before a failed or abandoned batch. Add an owner-approved retention and orphan cleanup policy before long-running deployment.
- Database migration logic covers the current SQLite schema transitions but is not a general migration framework for other database engines or complex future schema histories.
- The frontend has unit tests with API-shaped mocks; the synthetic API integration validates real backend routes and frontend-consumed response fields. An interactive browser session with the LIVE UI against a separately running service was not automated in this environment.
- Local CI commands pass, but no remote GitHub Actions run has been observed for this unpushed branch.

## Community and licensing

- The repository licence remains a proposal pending the repository owner's approval. Optional Ultralytics/YOLO licensing needs a specific decision before a public MIT/Apache package release.
- The third-party inventory is preliminary. Check exact package notices, image sources, dataset rights, model weights, and contributor ownership again for the release commit.
