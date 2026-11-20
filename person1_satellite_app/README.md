# Person 1 Satellite Application (Packages 1–6)

Python CLI and library for Sentinel-1 scene preparation, ship-candidate detection, review, readiness validation, Copernicus catalogue access, and optional backend batch delivery. The six packages are implemented, but real-world accuracy and external service integrations have separate verification requirements described below.

## Architecture

| Package | Modules | Functionality |
|---|---|---|
| 1 | `ingest`, `raster`, `snap` | SAFE/ZIP identification and inventory, GeoTIFF inspection/preview, SNAP GPT graph execution |
| 2 | `tiling`, `cfar`, `yolo_adapter`, `detection` | Overlapping raster tiles; CFAR candidate detection; optional YOLO adapter; georeferenced JSON and optional NPY evidence crops |
| 3 | `integration` | Detection report to API v1 batch conversion; HTTP send and local pending queue |
| 4 | `review` | Heuristic review priority, sorted report, raster overlay and crops |
| 5 | `scene_validation` | Raster/metadata readiness checks and optional SNAP graph/log checks |
| 6 | `catalogue` | Copernicus catalogue search, authenticated product ZIP download and integrity checks |

Typical flow: identify and inspect input → optionally preprocess a SAFE product → detect on a processed GeoTIFF → review candidates/overlay → optionally export and send a backend batch. Catalogue search/download is a separate acquisition path.

## Install and dependencies

Requires Python `>=3.11,<3.14`. From this directory on Windows:

```powershell
py -3.11 -m venv .venv-person1
.\.venv-person1\Scripts\python.exe -m pip install --upgrade pip
.\.venv-person1\Scripts\python.exe -m pip install -e ".[test]"
```

Core requirements (`requirements.txt`): NumPy, Rasterio, PyProj, Pillow, and pytest. `pyproject.toml` defines pytest as the `test` extra and Ultralytics as the optional `yolo` extra. Install YOLO support with `python -m pip install -e ".[yolo]`. YOLO detection additionally requires a compatible checkpoint passed using `--weights`; model quality is not validated by this application.

ESA SNAP GPT is external software and is needed only for `snap-process`. SAFE satellite data is needed for actual scene processing. Catalogue search/download and backend posting require network/service availability; the rest of the CLI works offline subject to local files and installed optional dependencies.

## Configuration and CLI

Run from this directory: `python -m person1_app --help`. Install also exposes `person1-satellite`.

| Command | Purpose |
|---|---|
| `scan`, `identify` | Inventory raw SAFE folders, SAFE ZIPs, and GeoTIFFs; inspect one input |
| `inspect`, `preview` | Inspect raster metadata/statistics; write grayscale preview |
| `snap-process` | Run SNAP GRD workflow (GPT path, polarization, resolution, CRS configurable) |
| `scene-footprint` | Inspect a real Sentinel-1 SAFE ZIP and preview the footprint/50 km centre-fit area |
| `roi-process` | Validate and preprocess a selected 50 km × 50 km coastal ROI at 10 m |
| `detect` | CFAR (default) or YOLO on a raster; tile, threshold, scale, weights, and output configurable |
| `review`, `overlay` | Score/sort candidate review priority; draw raster overlay and crops |
| `validate-scene` | Check raster, metadata, value scale, and optionally SNAP graph/log |
| `search-scenes` | Search Sentinel-1 catalogue by bbox, dates and product type |
| `download-scene` | Download a catalogue product ZIP and verify archive/manifest |
| `export-batch`, `send-batch`, `retry-pending` | Convert, deliver, and retry API batches |

Use each command's `--help` for full options. `snap-process --gpt` accepts the GPT executable path (or it must be on PATH); select a suitable `--target-crs` for the scene rather than assuming the Chennai-area default. `MARITIME_BACKEND_URL` configures the backend base URL (default `http://127.0.0.1:8000`). Catalogue search targets the public Copernicus Data Space catalogue. Download prompts for a username/password when `CDSE_ACCESS_TOKEN` is absent; the access token is process-local and not persisted.

### SNAP resource controls and completion records

SNAP resource defaults are read from `[tool.astrax.snap]` in `pyproject.toml`: Java heap limit `8G`, GPT parallelism `2`, tile cache `256M`, cache clearing enabled, and the existing `512 x 512` GPT tiles. `snap-process` passes GPT's supported `-q`, `-c`, and `-x` options. It applies `-Xmx8G` through the process-scoped `_JAVA_OPTIONS` environment override so the installed `gpt.vmoptions` arguments remain intact. The Java heap limit is not a cap on total process RSS or operating-system memory.

Override GPT settings per run with `--parallelism`, `--tile-cache`, and `--clear-cache` / `--no-clear-cache`; use `--snap-config` to select another TOML file with the same `[tool.astrax.snap]` table. Each run writes GPT output incrementally to a log and creates a `.processing.json` receipt containing completion state, return code, duration, resource settings, and validated raster metadata. AstraX refuses to overwrite an existing product or run artifact. `validate-scene` checks the receipt (auto-detected beside the raster), and `detect` refuses a raster with a known failed, interrupted, running, or changed receipt. A readable TIFF alone is not considered proof that SNAP finished.

### Sentinel-1 coastal ROI processing

The ROI workflow is fixed at 50,000 m × 50,000 m, 10 m output spacing, and VV+VH. `[tool.astrax.roi]` records these initial settings. `scene-footprint` inspects the SAFE manifest, VV/VH TIFF headers and annotation geolocation grids, then writes the scene metadata, footprint GeoJSON, and a SAFE quick-look preview with the eligible 50 km centre area shaded. The preview is informational; AstraX still validates the complete selected polygon against both SAFE manifest and source-geolocation footprints.

Select a centre in WGS84 or provide a WGS84 GeoJSON square in local UTM coordinates:

```powershell
python -m person1_app scene-footprint --input "PATH_TO_SENTINEL_SCENE.zip" --output-dir "reports/scene_footprint"
python -m person1_app roi-process --input "PATH_TO_SENTINEL_SCENE.zip" --center LONGITUDE LATITUDE --output-dir "outputs/roi_products/selected_roi"
python -m person1_app roi-process --input "PATH_TO_SENTINEL_SCENE.zip" --geojson "PATH_TO_ROI.geojson" --output-dir "outputs/roi_products/selected_roi"
```

`--roi-config` accepts JSON with exactly one selection: `{"center_lon_lat": [longitude, latitude]}`, `{"geojson_path": "roi.geojson"}`, or an inline `{"geojson": {...}}`. GeoJSON must be a valid, single-ring Polygon measuring 50 km × 50 km in its automatically selected local UTM CRS. Smaller/larger shapes and any selection not fully inside the scene are rejected with the intersection area; choose another location and retry. Each run writes `roi.geojson`, `roi_config.json`, `scene_metadata.json`, graph XML, GPT log and completion status/receipt, a BigTIFF, and `raster_inspection.json` in a new output directory.

For the ROI graph, SNAP's installed `Subset` operator is used with its documented `geoRegion` WKT and `copyMetadata` parameters. A 12.5 km margin around the requested square is subset after orbit correction and before thermal-noise removal, border-noise removal, calibration, and terrain correction. A final subset after terrain correction clips to the requested 50 km geometry. Orbit correction, noise removal, Sigma0 calibration, linear backscatter output, terrain correction, and sea NoData settings are retained from the existing graph. This graph layout is covered by synthetic tests; actual SNAP processing is intentionally left for the selected, validated ROI.

Example pipeline:

```powershell
python -m person1_app identify --input "data\satellite\raw\PRODUCT.SAFE"
python -m person1_app snap-process --input "data\satellite\raw\PRODUCT.SAFE" --output data\satellite\processed\scene.tif --gpt "C:\Program Files\esa-snap\bin\gpt.exe" --polarizations VV,VH --target-crs EPSG:32644
python -m person1_app validate-scene --input data\satellite\processed\scene.tif
python -m person1_app detect --input data\satellite\processed\scene.tif --detector cfar --output outputs\detections\detections.json
python -m person1_app review --input outputs\detections\detections.json --output outputs\review\review.json
python -m person1_app overlay --raster data\satellite\processed\scene.tif --detections outputs\detections\detections.json --output outputs\review\overlay.png
```

SNAP can require network access for orbit/DEM resources and substantial runtime/disk/RAM. Do not use synthetic scenes to claim real satellite findings.

## Detection output

`detect` writes a JSON report with report status, source input and scene ID, detector, detection count, and detections. Each candidate includes a generated `detection_id`, source file, band, pixel bounding box `[x_min,y_min,x_max,y_max]`, center pixel, raster-coordinate center/map bounding box, optional WGS84 footprint polygon, CRS, detector confidence/details, and optional evidence crop path. Missing raster CRS prevents WGS84 footprint output. Evidence crops are local NPY arrays, not backend-hosted evidence. Review output adds a heuristic score, tier, and component details; it does not turn a candidate into a confirmed vessel.

CFAR is a bright-return candidate detector and can flag clutter, coastlines, and infrastructure. Its auto input-scale choice is a heuristic; specify `linear` or `db` when units are known. YOLO requires optional Ultralytics and appropriate model weights. Neither detector is certified against ground truth here. Human image review is required.

## Backend integration contract

`export-batch` converts a detector report into schema version `1.0` JSON for `POST /api/v1/detections/bulk`. The batch includes `batch_id`, scene metadata, detector metadata, detections, creation time and source report. Supply verified scene fields with `--scene-metadata`; otherwise values may be `UNKNOWN`/null. Provenance is `REAL`, `SYNTHETIC`, or `UNKNOWN` and defaults to `UNKNOWN`. `evidence_id` is null; evidence upload is not implemented. `send-batch` posts JSON to the configured backend. Network failures and retryable HTTP errors are retained under `outputs/pending_batches`; 400/401/403/404 are retained as `failed_http` without automatic transient retry. 408/429/5xx remain retryable. `retry-pending` attempts queue files and removes a file only after success. Configure backend availability and authentication expectations with the backend operator; this client currently defines no auth mechanism or idempotency contract. A lost response can therefore leave duplicate-submission risk.

## Synthetic versus real data

Automated tests use synthetic rasters, minimal fake SAFE structures, mocked HTTP responses, and fake YOLO outputs. These validate software behavior only. `scripts/create_synthetic_sar_scene.py` also creates test imagery, not satellite data. Real detections require a genuine scene, known preprocessing/calibration, and suitable detector configuration; reliable performance additionally requires validation against labeled real SAR scenes. The checked-in example SNAP graph is not proof that SNAP ran successfully on the associated scene.

## Tests

From this directory with the project environment:

```powershell
python -m pytest
```

Run a package subset with `python -m pytest tests/test_package6.py`. Tests mock external services and SNAP boundaries; they do not require SNAP, live Copernicus, a live backend, or real satellite downloads. Current package reports are in `docs/`; their historical counts should not be interpreted as current full-suite results.

## Current limitations

- No demonstrated real-scene end-to-end validation or ground-truth detection evaluation.
- SNAP execution depends on the installed SNAP version, GPT, orbit/DEM resources, and suitable CRS; automated tests verify graph/subprocess behavior, not actual SNAP output quality.
- CFAR is not a ship classifier; YOLO is only an adapter and requires suitable external model weights.
- Scene readiness checks are validation aids, not proof of scientific calibration or detection quality.
- No vessel identity, AIS matching, risk score, illegality determination, or evidence hosting.
- Catalogue/download and backend operations depend on external service/network availability and credentials where applicable.
- Backend delivery has no documented idempotency key support; uncertain outcomes may be submitted more than once.
