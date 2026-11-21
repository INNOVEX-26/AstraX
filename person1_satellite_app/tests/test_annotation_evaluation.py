from __future__ import annotations

import pytest

from person1_app.evaluation import evaluate_annotations


def test_complete_labels_produce_confusion_metrics_and_groups():
    manifest = {"ground_truth_complete": True, "records": [
        {"detection_id": "1", "system_prediction": True, "human_label": "CONFIRMED_SHIP", "polarization": "VV", "land_shoreline_status": "OPEN_WATER", "detector_parameters": {"min_pixels": 3}},
        {"detection_id": "2", "system_prediction": True, "human_label": "NON_SHIP", "polarization": "VV", "land_shoreline_status": "OPEN_WATER", "detector_parameters": {"min_pixels": 3}},
        {"detection_id": "3", "system_prediction": False, "human_label": "NON_SHIP", "polarization": "VH", "land_shoreline_status": "LAND", "detector_parameters": {"min_pixels": 5}},
        {"detection_id": "4", "system_prediction": False, "human_label": "CONFIRMED_SHIP", "polarization": "VH", "land_shoreline_status": "LAND", "detector_parameters": {"min_pixels": 5}},
    ]}
    result = evaluate_annotations(manifest)
    overall = result["overall"]
    assert overall["confusion_matrix"] == {"true_positive": 1, "false_positive": 1, "true_negative": 1, "false_negative": 1}
    assert overall["precision"] == pytest.approx(0.5)
    assert overall["recall"] == pytest.approx(0.5)
    assert overall["f1"] == pytest.approx(0.5)
    assert overall["false_positive_rate"] == pytest.approx(0.5)
    assert overall["false_negative_rate"] == pytest.approx(0.5)
    assert set(result["by_polarization"]) == {"VV", "VH"}
    assert set(result["by_shoreline_category"]) == {"OPEN_WATER", "LAND"}
    assert len(result["by_cfar_configuration"]) == 2


def test_candidate_only_sample_does_not_claim_population_accuracy():
    result = evaluate_annotations({"ground_truth_complete": False, "records": [
        {"detection_id": "1", "system_prediction": True, "human_label": "CONFIRMED_SHIP", "polarization": "VV"},
        {"detection_id": "2", "system_prediction": True, "human_label": "NON_SHIP", "polarization": "VV"},
    ]})
    assert result["overall"]["sample_candidate_confirmation_rate"] == pytest.approx(0.5)
    assert result["overall"]["sample_candidate_confirmation_rate_is_population_estimate"] is False
    for name in ("precision", "recall", "f1", "false_positive_rate", "false_negative_rate"):
        assert result["overall"][name] is None
        assert all(row[name] is None for row in result["by_polarization"].values())


def test_uncertain_not_assessable_and_unlabelled_are_counted_separately():
    records = [
        {"detection_id": "1", "system_prediction": True, "human_label": "UNCERTAIN"},
        {"detection_id": "2", "system_prediction": True, "human_label": "NOT_ASSESSABLE"},
        {"detection_id": "3", "system_prediction": True, "human_label": None},
    ]
    result = evaluate_annotations({"records": records})
    assert result["overall"]["assessable_count"] == 0
    assert result["overall"]["ignored_labels"] == {"UNCERTAIN": 1, "NOT_ASSESSABLE": 1, "UNLABELLED": 1}


def test_assessable_label_requires_boolean_prediction():
    with pytest.raises(ValueError, match="system_prediction must be boolean"):
        evaluate_annotations({"records": [{"human_label": "NON_SHIP", "system_prediction": "yes"}]})
