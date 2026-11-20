# Package 2 test report

## Results

- Package 2 unit tests: **11 passed**
- Combined Package 1 + Package 2 regression suite: **31 passed**
- CLI help and `detect --help`: passed
- Synthetic georeferenced GeoTIFF CLI run: passed
- Synthetic detection report: completed with 3 candidates
- Evidence crops written: 3
- ZIP integrity: checked after packaging

## Test coverage

- Tile edge coverage, overlap validation.
- CFAR detection on artificial bright targets in linear and dB data.
- CFAR input/configuration validation.
- YOLO input conversion and fake model output adapter.
- Duplicate suppression.
- GeoTIFF detection report with WGS84 coordinate conversion and evidence output.
- Invalid raster band and missing YOLO checkpoint handling.

## Limitations

Tests use synthetic data and mocked YOLO model results. No actual SAR scene, SAR-trained checkpoint, CUDA inference, or SNAP-generated scene was evaluated in this test environment. CFAR detections are candidate bright objects; clutter and false positives are expected on real imagery and require visual review/tuning.
