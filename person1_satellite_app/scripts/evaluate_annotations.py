"""Evaluate explicitly labelled samples without overstating candidate-only results."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from person1_app.evaluation import evaluate_annotations


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"refusing to overwrite existing evaluation output: {args.output}")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    result = evaluate_annotations(manifest)
    result["source_manifest"] = str(args.manifest.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output.resolve()), "total_records": result["total_records"],
                      "ground_truth_complete": result["ground_truth_complete"],
                      "assessable_labels": result["overall"]["assessable_count"],
                      "precision": result["overall"]["precision"],
                      "recall": result["overall"]["recall"], "f1": result["overall"]["f1"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
