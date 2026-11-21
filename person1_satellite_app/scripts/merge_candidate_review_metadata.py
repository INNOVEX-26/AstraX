"""Join coastal screening records with review-assessment rows by exact detection ID."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def digest(records: list[dict]) -> str:
    payload = json.dumps(records, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def merge(screened_path: Path, ranked_path: Path, output_path: Path) -> dict:
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing merged report: {output_path}")
    screened = json.loads(screened_path.read_text(encoding="utf-8"))
    ranked = json.loads(ranked_path.read_text(encoding="utf-8"))
    assessments = {
        str(item["detection_id"]): item["review_assessment"]
        for item in (ranked.get("review") or {}).get("detections", [])
        if item.get("detection_id") and item.get("review_assessment")
    }
    rows = screened.get("detections", [])
    ids = [str(row.get("detection_id")) for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Screened report contains duplicate detection IDs")
    if set(ids) != set(assessments):
        raise ValueError(f"Screened and ranked ID sets differ: screened={len(ids)}, ranked={len(assessments)}")
    merged = dict(screened)
    merged["detections"] = [{**row, "review_assessment": assessments[str(row["detection_id"])]} for row in rows]
    merged["review"] = ranked.get("review")
    merged["screening_review_merge"] = {
        "screened_source": str(screened_path.resolve()),
        "ranked_source": str(ranked_path.resolve()),
        "detections_joined": len(ids),
        "screened_detection_records_sha256": digest(rows),
        "screened_original_fields_preserved": True,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    return merged


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screened", type=Path, required=True)
    parser.add_argument("--ranked", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    merged = merge(args.screened, args.ranked, args.output)
    print(json.dumps({"output": str(args.output.resolve()), "detection_count": len(merged["detections"]),
                      "has_coastal_screening": all("coastal_screening" in d for d in merged["detections"]),
                      "has_review_assessment": all("review_assessment" in d for d in merged["detections"])}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
