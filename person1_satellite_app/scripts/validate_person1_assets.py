from __future__ import annotations

import argparse
import importlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REQUIRED_DIRS = (
    "data/satellite/raw",
    "data/satellite/processed",
    "data/dataset/LS-SSDD",
    "data/ais",
    "config",
    "ml/weights",
    "outputs/detections",
    "outputs/evidence",
    "reports",
)
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}


def _count_files(folder: Path, suffixes: set[str]) -> int:
    if not folder.exists():
        return 0
    return sum(1 for path in folder.rglob("*") if path.is_file() and path.suffix.lower() in suffixes)


def _count_safe_directories(folder: Path) -> int:
    if not folder.exists():
        return 0
    return sum(1 for path in folder.rglob("*") if path.is_dir() and path.name.lower().endswith(".safe"))


def _safe_import_version(module_name: str) -> str:
    try:
        module = importlib.import_module(module_name)
        return str(getattr(module, "__version__", "installed"))
    except Exception as exc:  # report a broken optional install without crashing validation
        return f"NOT_AVAILABLE: {type(exc).__name__}: {exc}"


def build_report(project_root: Path) -> dict[str, Any]:
    root = project_root.expanduser().resolve()
    dirs = {relative: (root / relative).is_dir() for relative in REQUIRED_DIRS}

    raw_root = root / "data/satellite/raw"
    processed_root = root / "data/satellite/processed"
    dataset_root = root / "data/dataset/LS-SSDD"
    weights_root = root / "ml/weights"
    manifest_path = root / "config/person1_asset_manifest.json"

    raster_count = _count_files(raw_root, {".tif", ".tiff"}) + _count_files(processed_root, {".tif", ".tiff"})
    archive_count = _count_files(raw_root, {".zip"}) + _count_safe_directories(raw_root)
    dataset_image_count = _count_files(dataset_root, IMAGE_EXTENSIONS)
    xml_count = _count_files(dataset_root, {".xml"})
    checkpoint_count = _count_files(weights_root, {".pt", ".pth", ".onnx", ".engine"})

    dependencies = {
        "numpy": _safe_import_version("numpy"),
        "rasterio": _safe_import_version("rasterio"),
        "pyproj": _safe_import_version("pyproj"),
        "cv2": _safe_import_version("cv2"),
        "torch": _safe_import_version("torch"),
        "ultralytics": _safe_import_version("ultralytics"),
    }

    status = "WORKSPACE_READY"
    warnings: list[str] = []
    missing_dirs = [name for name, exists in dirs.items() if not exists]
    if missing_dirs:
        status = "WORKSPACE_INCOMPLETE"
        warnings.append("Missing directories: " + ", ".join(missing_dirs))
    if raster_count == 0 and archive_count == 0:
        warnings.append("No Sentinel-1 archive, SAFE-like folder, or GeoTIFF found yet.")
    if dataset_image_count == 0:
        warnings.append("No LS-SSDD image files found yet.")
    if xml_count == 0:
        warnings.append("No LS-SSDD XML annotations found yet.")
    if checkpoint_count == 0:
        warnings.append("No model checkpoint found. This is acceptable until a SAR checkpoint is independently verified.")
    if not manifest_path.is_file():
        warnings.append("Person 1 asset manifest is missing: config/person1_asset_manifest.json")
    if dependencies["rasterio"].startswith("NOT_AVAILABLE"):
        warnings.append("Rasterio is not importable; GeoTIFF inspection will not be possible until fixed.")

    return {
        "report_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "project_root": str(root),
        "python": sys.version.replace("\n", " "),
        "platform": platform.platform(),
        "workspace_directories": dirs,
        "asset_manifest_found": manifest_path.is_file(),
        "asset_counts": {
            "sentinel1_geotiff_files_raw_and_processed": raster_count,
            "sentinel1_archives_or_safe_folders_in_raw": archive_count,
            "ls_ssdd_image_files": dataset_image_count,
            "ls_ssdd_xml_annotations": xml_count,
            "model_checkpoints": checkpoint_count,
        },
        "dependency_imports": dependencies,
        "status": status,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Person 1 workspace and available assets")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.project_root.expanduser().resolve()
    report = build_report(root)
    report_dir = root / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    output = report_dir / "person1_asset_validation.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"Project root: {root}")
    print(f"Status: {report['status']}")
    for key, value in report["asset_counts"].items():
        print(f"{key}: {value}")
    for warning in report["warnings"]:
        print(f"WARNING: {warning}")
    print(f"Report saved: {output}")
    # Missing downloaded assets are warnings; only a malformed workspace is a failure.
    return 1 if report["status"] == "WORKSPACE_INCOMPLETE" else 0


if __name__ == "__main__":
    raise SystemExit(main())
