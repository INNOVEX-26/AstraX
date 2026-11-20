import numpy as np
import pytest
from rasterio.transform import from_origin

from person1_app.plugins.contracts import RasterAsset
from person1_app.plugins.conformance import run_detector_conformance
from person1_app.plugins.example_detector import ExamplePeakDetector
from person1_app.plugins.registry import validate_plugin


def test_example_detector_satisfies_candidate_contract():
    plugin = validate_plugin(ExamplePeakDetector())
    raster = RasterAsset(
        scene_id="SYNTHETIC-PLUGIN-TEST",
        data=np.array([[0.0, 0.0, 0.0], [0.0, 4.0, 0.0], [0.0, 0.0, 0.0]]),
        crs="EPSG:4326", transform=from_origin(80.0, 14.0, 0.01, 0.01),
        data_provenance="SYNTHETIC",
    )
    [candidate] = run_detector_conformance(plugin, raster, {"threshold": 2.0})
    payload = candidate.to_api_dict()
    assert candidate.schema_version == "1.0"
    assert candidate.source_detection_id == "EXAMPLE-000001"
    assert payload["latitude"] == pytest.approx(13.985)
    assert payload["longitude"] == pytest.approx(80.015)
    assert payload["bbox_pixels"] == [1.0, 1.0, 2.0, 2.0]


def test_example_detector_validates_config_and_skips_weak_peaks():
    plugin = ExamplePeakDetector()
    with pytest.raises(ValueError, match="finite number"):
        plugin.validate_config({"threshold": float("nan")})
    raster = RasterAsset("SYNTHETIC", np.ones((2, 2)), "EPSG:4326", from_origin(0, 2, 1, 1))
    assert run_detector_conformance(plugin, raster, {"threshold": 2}) == []
