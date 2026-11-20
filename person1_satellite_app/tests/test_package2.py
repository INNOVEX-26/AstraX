from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from person1_app.cfar import CFARConfig, detect_cfar
from person1_app.detection import detect_raster, _nms
from person1_app.tiling import iter_tiles
from person1_app.yolo_adapter import prepare_yolo_image, YoloDetector


def test_tiles_cover_image_edges_and_respect_overlap():
    image = np.arange(100 * 130).reshape(100, 130)
    tiles = list(iter_tiles(image, tile_size=64, overlap=16))
    assert len(tiles) == 6
    assert max(t.y1 for t in tiles) == 100
    assert max(t.x1 for t in tiles) == 130
    assert all(t.image.shape == (t.height, t.width) for t in tiles)


def test_tiling_rejects_invalid_overlap():
    with pytest.raises(ValueError):
        list(iter_tiles(np.zeros((32, 32)), tile_size=16, overlap=16))


def test_cfar_detects_synthetic_bright_target():
    rng = np.random.default_rng(5)
    image = rng.exponential(scale=0.1, size=(96, 96)).astype(np.float32)
    image[45:49, 51:55] = 10.0
    cfg = CFARConfig(guard_radius=1, training_radius=5, probability_false_alarm=1e-4,
                     min_pixels=1, max_pixels=100, input_scale="linear", min_peak_to_background=2.0)
    detections = detect_cfar(image, cfg)
    assert detections
    assert any(d["bbox_px"][0] <= 51 and d["bbox_px"][2] >= 54 and
               d["bbox_px"][1] <= 45 and d["bbox_px"][3] >= 48 for d in detections)


def test_cfar_db_mode_is_supported():
    image = np.full((64, 64), -20.0, dtype=np.float32)
    image[30:33, 30:33] = -5.0
    cfg = CFARConfig(guard_radius=1, training_radius=4, probability_false_alarm=1e-4,
                     input_scale="db", min_peak_to_background=2.0)
    detections = detect_cfar(image, cfg)
    assert detections
    assert detections[0]["input_scale_used"] == "db"


def test_cfar_rejects_bad_dimensions_and_config():
    with pytest.raises(ValueError):
        detect_cfar(np.zeros((20, 20, 3)))
    with pytest.raises(ValueError):
        CFARConfig(training_radius=2, guard_radius=2).validate()


def test_yolo_preparation_converts_to_rgb_uint8():
    arr = np.arange(100, dtype=np.float32).reshape(10, 10)
    out = prepare_yolo_image(arr)
    assert out.shape == (10, 10, 3)
    assert out.dtype == np.uint8
    assert np.array_equal(out[:, :, 0], out[:, :, 2])


def test_yolo_preparation_handles_constant_and_nonfinite():
    constant = prepare_yolo_image(np.ones((8, 8), dtype=np.float32))
    assert constant.max() == 0
    with pytest.raises(ValueError):
        prepare_yolo_image(np.full((8, 8), np.nan))


def test_yolo_adapter_maps_fake_model_results():
    class FakeBoxes:
        xyxy = np.array([[2.0, 3.0, 9.0, 12.0]])
        conf = np.array([0.91])
        cls = np.array([0.0])
    class FakeResult:
        boxes = FakeBoxes()
        names = {0: "ship"}
    class FakeModel:
        names = {0: "ship"}
        def predict(self, *args, **kwargs):
            assert args[0].shape == (20, 20, 3)
            return [FakeResult()]
    detector = object.__new__(YoloDetector)
    detector.model = FakeModel()
    detector.device = "cpu"
    detector.confidence = 0.2
    detector.iou = 0.4
    out = detector.detect(np.ones((20, 20), dtype=np.float32))
    assert out[0]["bbox_px"] == [2, 3, 9, 12]
    assert out[0]["class_name"] == "ship"
    assert out[0]["confidence"] == pytest.approx(0.91)


def test_nms_suppresses_overlapping_duplicate_boxes():
    records = [
        {"bbox_px": [0, 0, 10, 10], "confidence": 0.7},
        {"bbox_px": [1, 1, 11, 11], "confidence": 0.9},
        {"bbox_px": [30, 30, 40, 40], "confidence": 0.8},
    ]
    kept = _nms(records, 0.4)
    assert len(kept) == 2
    assert kept[0]["confidence"] == 0.9


def test_detect_raster_writes_json_and_geographic_coordinates(tmp_path):
    tif = tmp_path / "synthetic_scene.tif"
    out = tmp_path / "detections.json"
    evidence = tmp_path / "evidence"
    rng = np.random.default_rng(10)
    image = rng.exponential(scale=0.1, size=(96, 96)).astype(np.float32)
    image[43:47, 50:54] = 20
    transform = from_origin(10.0, 20.0, 0.01, 0.01)
    with rasterio.open(tif, "w", driver="GTiff", width=96, height=96, count=1,
                       dtype="float32", crs="EPSG:4326", transform=transform) as ds:
        ds.write(image, 1)
    cfg = CFARConfig(guard_radius=1, training_radius=5, probability_false_alarm=1e-4,
                    min_pixels=1, max_pixels=100, input_scale="linear", min_peak_to_background=2.0)
    report = detect_raster(tif, out, detector="cfar", tile_size=96, overlap=0,
                           cfar_config=cfg, evidence_dir=evidence)
    assert report["status"] == "completed"
    assert report["detection_count"] >= 1
    assert out.exists()
    record = report["detections"][0]
    assert record["latitude"] is not None and record["longitude"] is not None
    assert 19.0 < record["latitude"] < 20.0
    assert 10.0 < record["longitude"] < 11.0
    assert Path(record["evidence_crop"]).exists()


def test_detect_raster_rejects_bad_band_and_yolo_without_weights(tmp_path):
    tif = tmp_path / "small.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=32, height=32, count=1,
                       dtype="float32", crs="EPSG:4326", transform=from_origin(0, 1, 1, 1)) as ds:
        ds.write(np.ones((32, 32), dtype=np.float32), 1)
    with pytest.raises(ValueError, match="Band"):
        detect_raster(tif, tmp_path / "x.json", band=2)
    with pytest.raises(ValueError, match="weights"):
        detect_raster(tif, tmp_path / "x.json", detector="yolo")
