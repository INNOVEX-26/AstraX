# Package 2 — Ship Detection Engine

## Scope

This package adds a tested first detection engine for processed single-band SAR GeoTIFFs:

- CA-CFAR in linear intensity or dB input (auto mode selects dB when the image median is negative).
- Overlapping tile generation for larger rasters.
- Optional Ultralytics YOLO adapter (YOLO is not installed by default).
- Pixel bounding boxes, detector metadata, confidence score, coordinate transformation to EPSG:4326 where the raster has a CRS.
- Overlap suppression, JSON report, and NPY evidence crops.
- CLI command `detect`.

## Important limitations

CFAR is a classical statistical candidate detector, not a trained ship classifier. It can mark bright clutter, coastlines, infrastructure, and other scatterers. Review detections visually and do not label these results as confirmed ships or illegal vessels.

The YOLO adapter is plumbing only. A checkpoint must be appropriate for SAR ship detection and its class labels must be reviewed. Generic COCO weights are not validated for SAR. The adapter is optional and requires `pip install -e ".[yolo]"` or `pip install ultralytics` in the application's Python environment.

CFAR works on calibrated intensity/power data. Use `--input-scale linear` for positive Sigma0 power; use `--input-scale db` for decibel data. `auto` uses a simple median sign heuristic and should be reviewed against the raster's units.

## CLI examples

From `person1_satellite_app` using the configured Python environment:

```powershell
python -m person1_app detect --input data\satellite\processed\sentinel1_sigma0.tif --detector cfar --output outputs\detections\cfar_detections.json
```

Parameters can be tuned for the scene:

```powershell
python -m person1_app detect --input data\satellite\processed\sentinel1_sigma0.tif --detector cfar --tile-size 1024 --overlap 128 --guard-radius 2 --training-radius 8 --pfa 0.00001 --input-scale linear --output outputs\detections\detections.json --evidence-dir outputs\evidence
```

Optional YOLO:

```powershell
python -m pip install ultralytics
python -m person1_app detect --input data\satellite\processed\sentinel1_sigma0.tif --detector yolo --weights ml\weights\sar_ship_model.pt --confidence 0.25 --output outputs\detections\yolo_detections.json
```

## Output schema (prototype)

Each detection has an ID, source scene, pixel bbox, center pixel, geospatial center and map bbox, CRS, detector, confidence, detector-specific details, and optional evidence crop path. Latitude/longitude are populated by transforming the raster's CRS to WGS84; if the raster has no CRS they are null.

## Tests

`tests/test_package2.py` tests tiling, edge coverage, CFAR bright-target detection in linear and dB data, invalid configuration, YOLO image preparation and fake-model adaptation, NMS, GeoTIFF processing/geolocation, evidence creation, and validation failures.
