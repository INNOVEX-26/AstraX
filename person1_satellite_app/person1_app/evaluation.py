"""Evaluation helpers for manually annotated candidate manifests."""
from __future__ import annotations

from collections import Counter
from typing import Any


ASSESSABLE = {"CONFIRMED_SHIP": 1, "NON_SHIP": 0}
NON_EVALUABLE = {"UNCERTAIN", "NOT_ASSESSABLE", None, ""}


def _confusion(records: list[dict[str, Any]]) -> dict[str, Any]:
    tp = fp = tn = fn = 0
    ignored = Counter()
    for record in records:
        label = record.get("human_label")
        if label not in ASSESSABLE:
            ignored[str(label or "UNLABELLED")] += 1
            continue
        prediction = record.get("system_prediction")
        if not isinstance(prediction, bool):
            raise ValueError(f"{record.get('detection_id', 'record')}: system_prediction must be boolean")
        truth = ASSESSABLE[label]
        if prediction and truth:
            tp += 1
        elif prediction:
            fp += 1
        elif truth:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else None
    fpr = fp / (fp + tn) if fp + tn else None
    fnr = fn / (fn + tp) if fn + tp else None
    return {"assessable_count": tp + fp + tn + fn, "ignored_labels": dict(ignored),
            "confusion_matrix": {"true_positive": tp, "false_positive": fp,
                                 "true_negative": tn, "false_negative": fn},
            "precision": precision, "recall": recall, "f1": f1,
            "false_positive_rate": fpr, "false_negative_rate": fnr}


def evaluate_annotations(manifest: dict[str, Any]) -> dict[str, Any]:
    records = manifest.get("records", [])
    if not isinstance(records, list):
        raise ValueError("Annotation manifest records must be a list")
    labels = Counter(record.get("human_label") or "UNLABELLED" for record in records)
    complete = bool(manifest.get("ground_truth_complete", False))
    overall = _confusion(records)
    if not complete:
        # A sample drawn only from detector candidates cannot reveal missed ships.
        overall.update({"precision": None, "recall": None, "f1": None,
                        "false_positive_rate": None, "false_negative_rate": None,
                        "metric_limitation": "No exhaustive scene-level reference-target inventory; quantitative precision/recall/F1/FPR/FNR are not reported."})
        assessed = overall["confusion_matrix"]["true_positive"] + overall["confusion_matrix"]["false_positive"]
        overall["sample_candidate_confirmation_rate"] = (
            overall["confusion_matrix"]["true_positive"] / assessed if assessed else None
        )
        overall["sample_candidate_confirmation_rate_is_population_estimate"] = False

    def grouped(key):
        groups = {}
        for value in sorted({str(record.get(key) or "UNKNOWN") for record in records}):
            group_records = [r for r in records if str(r.get(key) or "UNKNOWN") == value]
            groups[value] = _confusion(group_records)
            if not complete:
                groups[value].update({"precision": None, "recall": None, "f1": None,
                                      "false_positive_rate": None, "false_negative_rate": None})
        return groups

    configs = {}
    for record in records:
        config = record.get("detector_parameters") or {}
        key = str(sorted(config.items()))
        configs.setdefault(key, []).append(record)
    by_config = {key: _confusion(group) for key, group in configs.items()}
    if not complete:
        for values in by_config.values():
            values.update({"precision": None, "recall": None, "f1": None,
                           "false_positive_rate": None, "false_negative_rate": None})
    return {"ground_truth_complete": complete, "total_records": len(records),
            "human_label_counts": dict(labels), "overall": overall,
            "by_polarization": grouped("polarization"),
            "by_shoreline_category": grouped("land_shoreline_status"),
            "by_cfar_configuration": by_config,
            "note": "UNCERTAIN, NOT_ASSESSABLE, and unlabelled records are counted separately and excluded from confusion metrics."}
