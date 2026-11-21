import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from person1_app.review import assess_detection, review_report, create_review_overlay


def test_assessment_is_explainable_and_not_classifier():
    item = {"bbox_px": [10, 10, 18, 16], "confidence": 0.8,
            "detector_details": {"peak_to_background": 9.0}}
    result = assess_detection(item)
    assert 0 <= result["review_score"] <= 100
    assert result["review_tier"] in {"PRIORITY_REVIEW", "REVIEW", "LOW_PRIORITY"}
    assert "not a trained ship classifier" in result["limitations"]
    assert result["heuristic_components"]


def test_review_report_sorts_and_summarizes(tmp_path):
    src = tmp_path / "d.json"
    src.write_text(json.dumps({"detections": [
        {"detection_id": "low", "bbox_px": [1, 1, 3, 3], "confidence": 0.1},
        {"detection_id": "high", "bbox_px": [4, 4, 14, 10], "confidence": 0.95,
         "detector_details": {"peak_to_background": 12}},
    ]}))
    out = tmp_path / "review.json"
    r = review_report(src, out)
    assert out.exists()
    assert r["review"]["detections"][0]["detection_id"] == "high"
    assert sum(r["review"]["summary"].values()) == 2
    assert sum(r["review"]["priority_summary"].values()) == 2
    assert r["review"]["review_states"] == {"PENDING_REVIEW": 2}


def test_review_priority_is_continuous_explainable_and_not_probability():
    base = {"bbox_px": [0, 0, 3, 3], "detector_details": {"pixel_count": 4}}
    score_12 = assess_detection({**base, "detector_details": {"pixel_count": 4, "peak_to_background": 12}})
    score_120 = assess_detection({**base, "detector_details": {"pixel_count": 4, "peak_to_background": 120}})
    assert score_120["review_score"] > score_12["review_score"]
    assert score_120["review_state"] == "PENDING_REVIEW"
    assert score_120["human_label"] is None
    assert score_120["heuristic_components"]["geographical_screening_used_in_score"] is False
    assert "not a ship probability" in score_120["limitations"]


def test_review_priority_handles_missing_invalid_values_and_stable_ties():
    missing = assess_detection({"confidence": float("nan"), "bbox_px": [0, "bad", 2]})
    assert missing["review_score"] == 0
    assert missing["review_priority"] == "LOW"
    assert missing["reasons"]

    source = {"detections": [
        {"detection_id": "first", "bbox_px": [0, 0, 4, 2], "detector_details": {"peak_to_background": 5}},
        {"detection_id": "second", "bbox_px": [0, 0, 4, 2], "detector_details": {"peak_to_background": 5}},
    ]}
    assert assess_detection(source["detections"][0])["review_score"] == assess_detection(source["detections"][1])["review_score"]


def test_overlay_and_crops(tmp_path):
    raster = tmp_path / "test.tif"
    arr = np.random.default_rng(2).normal(size=(128, 128)).astype("float32")
    with rasterio.open(raster, "w", driver="GTiff", height=128, width=128, count=1,
                       dtype="float32", crs="EPSG:4326", transform=from_origin(10, 20, 0.01, 0.01)) as ds:
        ds.write(arr, 1)
    report = tmp_path / "d.json"
    report.write_text(json.dumps({"detections": [{"detection_id": "DET-000001", "bbox_px": [20, 20, 35, 40], "confidence": 0.7}]}))
    overlay = tmp_path / "overlay.png"
    crops = tmp_path / "crops"
    res = create_review_overlay(raster, report, overlay, crops)
    assert overlay.exists() and list(crops.glob("*.png"))
    assert res["evidence_crops_written"] == 1
