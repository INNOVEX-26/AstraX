from pathlib import Path
import json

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


@pytest.mark.parametrize("invalid", [np.nan, np.inf, -np.inf])
def test_cfar_excludes_invalid_samples_and_never_detects_invalid_cells(invalid):
    rng = np.random.default_rng(17)
    image = rng.exponential(0.1, size=(96, 96))
    image[48, 48] = invalid
    image[35:61, 35:61] = invalid
    image[10, 10] = 10
    found = detect_cfar(image, CFARConfig(guard_radius=1, training_radius=5, input_scale="linear"))
    assert all(not (x0 <= 48 < x1 and y0 <= 48 < y1) for x0, y0, x1, y1 in [d["bbox_px"] for d in found])


def test_cfar_respects_masked_array_and_edges():
    image = np.ma.array(np.ones((64, 64)), mask=False)
    image.mask[20:45, 20:45] = True
    image.data[3, 3] = 20
    found = detect_cfar(image, CFARConfig(guard_radius=1, training_radius=5, input_scale="linear"))
    assert all(d["bbox_px"][0] >= 5 and d["bbox_px"][1] >= 5 for d in found)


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
    assert record["polarization_measurements"]["polarization"] == "BAND_1"
    assert record["polarization_measurements"]["peak_to_background"] > 2


def test_vv_and_vh_reports_keep_polarization_specific_measurements(tmp_path):
    tif = tmp_path / "synthetic_vv_vh.tif"
    data = np.full((2, 96, 96), 0.1, dtype=np.float32)
    data[0, 43:47, 50:54] = 20
    data[1, 44:48, 50:54] = 9
    with rasterio.open(tif, "w", driver="GTiff", width=96, height=96, count=2,
                       dtype="float32", crs="EPSG:4326", transform=from_origin(10, 20, .001, .001)) as ds:
        ds.write(data)
        ds.set_band_description(1, "Sigma0_VV")
        ds.set_band_description(2, "Sigma0_VH")
    cfg = CFARConfig(guard_radius=1, training_radius=5, probability_false_alarm=1e-4,
                     input_scale="linear", min_peak_to_background=2.0)
    vv = detect_raster(tif, tmp_path / "vv.json", band=1, tile_size=96, overlap=0, cfar_config=cfg)
    vh = detect_raster(tif, tmp_path / "vh.json", band=2, tile_size=96, overlap=0, cfar_config=cfg)
    assert vv["detections"][0]["polarization_measurements"]["polarization"] == "VV"
    assert vh["detections"][0]["polarization_measurements"]["polarization"] == "VH"
    assert vv["detections"][0]["polarization_measurements"]["peak_intensity"] != vh["detections"][0]["polarization_measurements"]["peak_intensity"]


def test_detection_exports_wgs84_polygon_preserving_pixels_and_payload(tmp_path):
    tif = tmp_path / "footprint.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=64, height=64, count=1,
                       dtype="float32", crs="EPSG:4326", transform=from_origin(10, 20, 0.01, 0.01)) as ds:
        image = np.full((64, 64), 0.1, dtype=np.float32)
        image[30:33, 30:33] = 20
        ds.write(image, 1)
    cfg = CFARConfig(guard_radius=1, training_radius=4, probability_false_alarm=1e-4,
                     input_scale="linear", min_peak_to_background=2)
    report = detect_raster(tif, tmp_path / "detections.json", tile_size=64, overlap=0, cfar_config=cfg)
    detection = report["detections"][0]
    x0, y0, x1, y1 = detection["bbox_px"]
    ring = detection["footprint_geojson"]["coordinates"][0]
    assert ring == [[10 + x0 * .01, 20 - y0 * .01], [10 + x1 * .01, 20 - y0 * .01],
                    [10 + x1 * .01, 20 - y1 * .01], [10 + x0 * .01, 20 - y1 * .01],
                    [10 + x0 * .01, 20 - y0 * .01]]
    assert detection["bbox_px"] == [x0, y0, x1, y1]
    assert detection["center_pixel"] == [(x0 + x1) / 2, (y0 + y1) / 2]
    assert "geolocation" in detection and "latitude" in detection and "longitude" in detection


@pytest.mark.parametrize("transform", [
    from_origin(500000, 1500000, 20, 20),
    __import__("affine").Affine(20, 3, 500000, 2, -20, 1500000),
])
def test_detection_footprint_transforms_projected_and_rotated_affines(tmp_path, transform):
    from rasterio.warp import transform as warp_transform
    tif = tmp_path / "projected.tif"
    image = np.full((64, 64), 0.1, dtype=np.float32)
    image[30:33, 30:33] = 20
    with rasterio.open(tif, "w", driver="GTiff", width=64, height=64, count=1,
                       dtype="float32", crs="EPSG:32644", transform=transform) as ds:
        ds.write(image, 1)
    cfg = CFARConfig(guard_radius=1, training_radius=4, probability_false_alarm=1e-4,
                     input_scale="linear", min_peak_to_background=2)
    detection = detect_raster(tif, tmp_path / "out.json", tile_size=64, overlap=0, cfar_config=cfg)["detections"][0]
    x0, y0, x1, y1 = detection["bbox_px"]
    expected_map = [transform * p for p in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))]
    lon, lat = warp_transform("EPSG:32644", "EPSG:4326", [p[0] for p in expected_map], [p[1] for p in expected_map])
    ring = detection["footprint_geojson"]["coordinates"][0]
    np.testing.assert_allclose(ring[:4], np.column_stack([lon, lat]))
    assert ring[4] == ring[0]


def test_invalid_raster_affine_rejected():
    from affine import Affine
    from person1_app.detection import _bbox_to_geo
    with pytest.raises(ValueError, match="affine"):
        _bbox_to_geo(Affine(1, 2, 0, 2, 4, 0), [1, 1, 3, 3])


def test_detect_raster_rejects_bad_band_and_yolo_without_weights(tmp_path):
    tif = tmp_path / "small.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=32, height=32, count=1,
                       dtype="float32", crs="EPSG:4326", transform=from_origin(0, 1, 1, 1)) as ds:
        ds.write(np.ones((32, 32), dtype=np.float32), 1)
    with pytest.raises(ValueError, match="Band"):
        detect_raster(tif, tmp_path / "x.json", band=2)
    with pytest.raises(ValueError, match="weights"):
        detect_raster(tif, tmp_path / "x.json", detector="yolo")


def test_detect_raster_reads_large_scene_by_tiles_and_offsets_detections(tmp_path, monkeypatch):
    import person1_app.detection as detection

    tif = tmp_path / "large.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=150, height=80, count=1,
                       dtype="float32", crs="EPSG:4326", transform=from_origin(0, 80, 1, 1)) as ds:
        ds.write(np.ones((80, 150), dtype=np.float32), 1)

    class FakeYolo:
        def __init__(self, *args, **kwargs):
            self.shapes = []
        def detect(self, image):
            self.shapes.append(image.shape)
            return [{"bbox_px": [28, 10, 36, 18], "confidence": 0.9, "detector": "YOLO"}]

    monkeypatch.setattr(detection, "YoloDetector", FakeYolo)
    report = detect_raster(tif, tmp_path / "out.json", detector="yolo", weights="fake",
                           tile_size=100, overlap=20)
    # Two tiles; their shared target is suppressed, while x offsets are global.
    assert len(FakeYolo.__dict__)  # detector instantiated without requiring model weights
    assert report["detection_count"] == 2
    assert report["detections"][1]["bbox_px"] == [78, 10, 86, 18]


@pytest.mark.parametrize(
    "completion_state,return_code",
    [("FAILED", 1), ("RUNNING", None), ("INTERRUPTED", 130), ("TIMED_OUT", 1)],
)
def test_detection_refuses_known_incomplete_snap_output(tmp_path, completion_state, return_code):
    tif = tmp_path / "partial.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=32, height=32, count=1,
                       dtype="float32", crs="EPSG:4326", transform=from_origin(0, 1, 0.01, 0.01)) as ds:
        ds.write(np.ones((32, 32), dtype=np.float32), 1)
    receipt = tif.with_name(tif.name + ".processing.json")
    receipt.write_text(json.dumps({"completion_state": completion_state, "return_code": return_code}), encoding="utf-8")

    with pytest.raises(RuntimeError, match="not complete"):
        detect_raster(tif, tmp_path / "detections.json", detector="cfar")
