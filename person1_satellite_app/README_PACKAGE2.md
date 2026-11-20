# Person 1 — Package 2 setup and verification

This package adds the first detection engine to the existing Person 1 application.

## Merge into your project

Extract/merge the ZIP into your existing `AstraX\person1_satellite_app` folder. Do not replace the whole project or the existing virtual environment. The updated `person1_app\cli.py` adds the `detect` command; the new modules are `cfar.py`, `tiling.py`, `yolo_adapter.py`, and `detection.py`.

## Verify on Windows

From `C:\Users\ashwi\PycharmProjects\WelcomeScreen\AstraX\person1_satellite_app`:

```powershell
$Python = ".\.venv-person1\Scripts\python.exe"
& $Python -m pytest -q
& $Python -m person1_app --help
& $Python -m person1_app detect --help
```

Then run the complete synthetic pipeline:

```powershell
& $Python scripts\create_synthetic_sar_scene.py --output data\satellite\processed\synthetic_test_scene.tif
& $Python -m person1_app detect --input data\satellite\processed\synthetic_test_scene.tif --detector cfar --guard-radius 2 --training-radius 8 --pfa 0.00001 --input-scale linear --output outputs\detections\synthetic_cfar_test.json --evidence-dir outputs\evidence\synthetic_test
```

Or execute `scripts\verify_package2.ps1`.

The synthetic scene contains artificial speckle-like background and bright targets. It is strictly for testing software functionality, not for model evaluation or demo claims about real satellite data.

## First real-data attempt

After Package 1 preprocessing produces the processed Sentinel-1 GeoTIFF, try:

```powershell
& $Python -m person1_app detect --input data\satellite\processed\sentinel1_sigma0.tif --detector cfar --guard-radius 2 --training-radius 8 --pfa 0.00001 --input-scale linear --output outputs\detections\sentinel1_cfar_candidates.json --evidence-dir outputs\evidence\sentinel1
```

The detector settings are starting values. They must be tuned to pixel resolution, intensity scale, sea clutter, scene and target size. CFAR detections are candidates, not verified ships.

## YOLO option

YOLO inference remains optional and requires an appropriate SAR ship checkpoint. Do not use generic COCO weights as evidence of SAR ship-detection performance.

```powershell
& $Python -m pip install ultralytics
& $Python -m person1_app detect --input data\satellite\processed\sentinel1_sigma0.tif --detector yolo --weights ml\weights\sar_ship_model.pt --confidence 0.25 --output outputs\detections\sentinel1_yolo.json
```

The adapter accepts a checkpoint path, but its quality and class definitions are not validated until we test a specific checkpoint.
