"""Submit screened Candidate B batches to an explicitly isolated localhost backend and verify replay/evidence."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from urllib.request import urlopen

from person1_app.integration import send_batch


def get_json(url: str) -> dict:
    with urlopen(url, timeout=20) as response:
        if response.status != 200:
            raise RuntimeError(f"GET {url} returned HTTP {response.status}")
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-url", required=True)
    parser.add_argument("--vv-batch", type=Path, required=True)
    parser.add_argument("--vh-batch", type=Path, required=True)
    parser.add_argument("--vv-report", type=Path, required=True)
    parser.add_argument("--vh-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pending-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite integration report: {args.output}")
    base = args.backend_url.rstrip("/")
    health = get_json(base + "/api/v1/health")
    ais = get_json(base + "/api/v1/ais/status")
    if health.get("status") != "ok":
        raise RuntimeError("Isolated backend health check failed")
    if ais.get("ais_records_loaded") != 0 or ais.get("coverage_loaded") or ais.get("coverage_declared"):
        raise RuntimeError("AIS isolation precondition failed; no batches were sent")

    submission = {}
    for pol, batch_path in (("VV", args.vv_batch), ("VH", args.vh_batch)):
        first = send_batch(batch_path, base, timeout=60, pending_dir=args.pending_dir)
        if first.get("status") != "sent":
            raise RuntimeError(f"{pol} submission failed: {first.get('status')} ({first.get('error')})")
        first_body = json.loads(first["response"])
        replay = send_batch(batch_path, base, timeout=60, pending_dir=args.pending_dir)
        if replay.get("status") != "sent":
            raise RuntimeError(f"{pol} idempotency replay failed: {replay.get('status')}")
        replay_body = json.loads(replay["response"])
        if first_body.get("idempotent_replay") is not False or replay_body.get("idempotent_replay") is not True:
            raise RuntimeError(f"{pol} replay was not idempotent")
        submission[pol] = {"batch_id": first_body["batch_id"], "detection_count": first_body["detection_count"],
                           "first_submission_idempotent_replay": first_body["idempotent_replay"],
                           "second_submission_idempotent_replay": replay_body["idempotent_replay"]}

    records = get_json(base + "/api/v1/detections?limit=5000")["detections"]
    summaries = get_json(base + "/api/v1/metrics/summary")
    if len(records) != 1598 or summaries.get("total_detections") != 1598:
        raise RuntimeError(f"Expected 1598 unique records after replay; got {len(records)}")
    if len({item["detection_id"] for item in records}) != len(records):
        raise RuntimeError("Backend returned duplicate global detection IDs")
    counts = {pol: Counter() for pol in ("VV", "VH")}
    for item in records:
        pol = item.get("polarization")
        if pol not in counts:
            raise RuntimeError(f"Record has missing or invalid polarization: {item.get('detection_id')}")
        if item.get("scene_data_provenance") != "REAL" or item.get("review_state") != "PENDING_REVIEW":
            raise RuntimeError(f"Candidate provenance or pending review state is invalid: {item.get('detection_id')}")
        if item.get("cfar_confirmed") is not False or item.get("ais_status") != "AIS_DATA_UNAVAILABLE":
            raise RuntimeError(f"Candidate was incorrectly confirmed or AIS-isolation failed: {item.get('detection_id')}")
        if item.get("evidence_id") is None:
            raise RuntimeError(f"Candidate is missing uploaded evidence: {item.get('detection_id')}")
        counts[pol][item.get("coastal_classification") or "UNCLASSIFIED"] += 1

    source_counts = {}
    for pol, report_path in (("VV", args.vv_report), ("VH", args.vh_report)):
        report = json.loads(report_path.read_text(encoding="utf-8"))
        rows = report["detections"]
        expected = Counter(item.get("coastal_screening", {}).get("classification", "UNCLASSIFIED") for item in rows)
        if counts[pol] != expected:
            raise RuntimeError(f"{pol} backend classifications do not match screened report")
        source_ids = Counter(item.get("source_detection_id") for item in records if item.get("polarization") == pol)
        expected_ids = Counter(item.get("detection_id") for item in rows)
        if source_ids != expected_ids:
            raise RuntimeError(f"{pol} original detection IDs were changed, lost, or duplicated")
        source_counts[pol] = dict(expected)

    samples = {}
    for pol in ("VV", "VH"):
        item = next(row for row in records if row["polarization"] == pol)
        detail = get_json(base + "/api/v1/detections/" + item["detection_id"])
        evidence = get_json(base + "/api/v1/evidence/" + item["evidence_id"])
        with urlopen(base + evidence["content_url"], timeout=20) as response:
            png = response.read(128)
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError(f"{pol} evidence endpoint did not return a PNG")
        if detail.get("source_detection_id") != item.get("source_detection_id"):
            raise RuntimeError(f"{pol} detail endpoint did not preserve the original source ID")
        samples[pol] = {"detection_id": item["detection_id"], "source_detection_id": item["source_detection_id"],
                        "coastal_classification": detail.get("coastal_classification"),
                        "review_state": detail.get("review_state"), "evidence_id": evidence["evidence_id"],
                        "evidence_content_type": evidence["content_type"], "png_signature_valid": True}

    result = {"backend_url": base, "health": health, "ais_isolation": {
        "records_loaded": ais["ais_records_loaded"], "coverage_loaded": ais["coverage_loaded"],
        "coverage_declared": ais["coverage_declared"], "csv_error": ais["csv_error"],
        "coverage_error": ais["coverage_error"]}, "submissions": submission,
        "total_unique_detections_after_replay": len(records), "counts_by_polarization_and_coastal_class": source_counts,
        "scene_provenance_counts": summaries["observations_by_provenance"],
        "ais_unavailable_count": summaries["ais_unavailable_count"],
        "candidate_review_state_counts": dict(Counter(item["review_state"] for item in records)),
        "cfar_confirmed_count": sum(bool(item["cfar_confirmed"]) for item in records),
        "evidence_records_with_ids": sum(bool(item.get("evidence_id")) for item in records),
        "sample_detection_and_evidence_checks": samples,
        "limitations": ["Isolated local backend only; no production or external endpoint was contacted.",
                        "AIS records and coverage were intentionally unavailable; no AIS correlation was performed."]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output.resolve()), "unique_detections": len(records),
                      "ais_records_loaded": ais["ais_records_loaded"], "coverage_declared": ais["coverage_declared"],
                      "evidence_records_with_ids": result["evidence_records_with_ids"],
                      "submissions": submission}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
