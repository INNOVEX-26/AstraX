from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.init_person1_workspace import DIRECTORIES, initialize_workspace
from scripts.validate_person1_assets import build_report


class WorkspaceInitializerTests(unittest.TestCase):
    def test_creates_all_required_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "MARITIME-AI"
            created = initialize_workspace(root)
            self.assertEqual(len(created), len(DIRECTORIES))
            self.assertTrue(all((root / relative).is_dir() for relative in DIRECTORIES))

    def test_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = initialize_workspace(root)
            second = initialize_workspace(root)
            self.assertEqual(len(first), len(DIRECTORIES))
            self.assertEqual(second, [])

    def test_does_not_overwrite_existing_user_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "data/satellite/raw/keep-me.txt"
            target.parent.mkdir(parents=True)
            target.write_text("user data", encoding="utf-8")
            initialize_workspace(root)
            self.assertEqual(target.read_text(encoding="utf-8"), "user data")


class AssetValidatorTests(unittest.TestCase):
    def test_reports_missing_assets_as_warnings_not_fake_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize_workspace(root)
            report = build_report(root)
            self.assertEqual(report["status"], "WORKSPACE_READY")
            self.assertEqual(report["asset_counts"]["sentinel1_geotiff_files_raw_and_processed"], 0)
            self.assertTrue(any("No Sentinel-1" in warning for warning in report["warnings"]))

    def test_counts_files_by_extension(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize_workspace(root)
            (root / "data/satellite/raw/scene.tif").write_bytes(b"placeholder")
            (root / "data/dataset/LS-SSDD/ship.jpg").write_bytes(b"placeholder")
            (root / "data/dataset/LS-SSDD/ship.xml").write_text("<annotation />", encoding="utf-8")
            (root / "ml/weights/test.pt").write_bytes(b"placeholder")
            report = build_report(root)
            counts = report["asset_counts"]
            self.assertEqual(counts["sentinel1_geotiff_files_raw_and_processed"], 1)
            self.assertEqual(counts["ls_ssdd_image_files"], 1)
            self.assertEqual(counts["ls_ssdd_xml_annotations"], 1)
            self.assertEqual(counts["model_checkpoints"], 1)

    def test_detects_safe_product_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize_workspace(root)
            safe_folder = root / "data/satellite/raw/S1_TEST.SAFE"
            safe_folder.mkdir()
            (safe_folder / "manifest.safe").write_text("test metadata", encoding="utf-8")
            report = build_report(root)
            self.assertEqual(report["asset_counts"]["sentinel1_archives_or_safe_folders_in_raw"], 1)

    def test_missing_workspace_folder_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize_workspace(root)
            (root / "ml/weights").rmdir()
            report = build_report(root)
            self.assertEqual(report["status"], "WORKSPACE_INCOMPLETE")
            self.assertFalse(report["workspace_directories"]["ml/weights"])


if __name__ == "__main__":
    unittest.main()
