# AstraX

AstraX is the INNOVEX '26 maritime satellite analysis project. The executable Python application currently lives in [`person1_satellite_app`](person1_satellite_app/README.md) and implements Packages 1–6: Sentinel-1 input handling and SNAP preprocessing, candidate detection, review outputs, scene readiness checks, backend batch export, and Copernicus catalogue access.

## Architecture and data flow

```text
Sentinel-1 SAFE / ZIP ──(optional ESA SNAP GPT)──> calibrated GeoTIFF
                                                   │
                         CFAR or optional YOLO <───┘
                                  │ detection JSON + optional NPY crops
                    ┌─────────────┴─────────────┐
              review / overlay             API v1 export
                                              │
                                   optional HTTP backend

Copernicus catalogue search ──> product metadata ──> optional ZIP download
```

Modules are grouped by function: `ingest`, `raster`, and `snap` (Package 1); `tiling`, `cfar`, `yolo_adapter`, and `detection` (Package 2); `integration` (Package 3); `review` (Package 4); `scene_validation` (Package 5); and `catalogue` (Package 6). CLI entry points are in `person1_app.cli`.

## Setup

Requires Python 3.11 or later (project metadata allows <3.14). From the application directory:

```powershell
cd person1_satellite_app
py -3.11 -m venv .venv-person1
.\.venv-person1\Scripts\python.exe -m pip install --upgrade pip
.\.venv-person1\Scripts\python.exe -m pip install -e ".[test]"
```

Core dependencies are NumPy, Rasterio, PyProj, and Pillow. Pytest is the test extra. YOLO support is optional: install with `python -m pip install -e ".[yolo]"`; a compatible SAR ship model checkpoint is also required. ESA SNAP GPT is an external optional program required only for SNAP preprocessing. Real SAFE data is required to produce real-scene processing and detection results. A reachable backend is required only to deliver exported batches; offline sends are queued locally.

## Configuration and commands

Run commands from `person1_satellite_app` with its environment, using `python -m person1_app --help` for current syntax. Main commands are `scan`, `identify`, `inspect`, `preview`, `snap-process`, `detect`, `review`, `overlay`, `validate-scene`, `search-scenes`, `download-scene`, `export-batch`, `send-batch`, and `retry-pending`.

Examples and options are in the package README. SNAP requires a GPT executable path (`--gpt` or PATH), suitable polarization and target CRS, and may need network access for orbit files/DEM. Catalogue search uses the public Copernicus Data Space service. `download-scene` prompts for credentials unless `CDSE_ACCESS_TOKEN` is set; tokens are not persisted by the application. Backend URL is `MARITIME_BACKEND_URL` (default `http://127.0.0.1:8000`).

## Workflow and interpretation

Inspect and validate input first; preprocess SAFE data with SNAP when needed; run detection against a processed raster; visually review candidates and overlays; then optionally export and send a batch. `SYNTHETIC` inputs and test fixtures are for software checks only. They are not satellite observations and must not be reported as real detections. Detection output is a candidate report, not verified vessel truth: CFAR marks anomalous bright returns, and YOLO quality depends on model weights and training provenance. This project does not identify vessels, determine legality, or calculate AIS mismatch/risk.

See [`docs`](person1_satellite_app/docs/) for package details and reports. Full setup, output schema, contract, limitations, and tests are documented in [`person1_satellite_app/README.md`](person1_satellite_app/README.md). No claim of successful SNAP execution on a real scene or end-to-end backend deployment is made by the automated tests.
