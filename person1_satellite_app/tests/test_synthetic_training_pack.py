from __future__ import annotations

import json
import xml.etree.ElementTree as ET

import rasterio

from scripts.create_synthetic_training_pack import create_pack


def test_synthetic_pack_contains_two_band_rasters_and_labels(tmp_path):
    manifest = create_pack(tmp_path / "pack", scenes=3, size=128, seed=42)

    assert manifest["data_provenance"] == "SYNTHETIC"
    assert manifest["scene_count"] == 3
    assert manifest["target_annotation_count"] >= 9
    assert set(manifest["split_counts"]) == {"train", "val", "test"}

    index = json.loads((tmp_path / "pack" / "scene_index.json").read_text(encoding="utf-8"))
    first = index[0]
    raster_path = tmp_path / "pack" / first["raster_file"]
    with rasterio.open(raster_path) as dataset:
        assert dataset.count == 2
        assert dataset.crs.to_epsg() == 32644
        assert dataset.tags()["SYNTHETIC_ONLY"] == "YES"
        assert dataset.descriptions == (
            "Sigma0_VV_SYNTHETIC",
            "Sigma0_VH_SYNTHETIC",
        )

    voc_path = tmp_path / "pack" / first["voc_annotation"]
    annotation = ET.parse(voc_path).getroot()
    assert len(annotation.findall("object")) == first["target_count"]

    yolo_path = tmp_path / "pack" / first["yolo_annotation"]
    labels = yolo_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(labels) == first["target_count"]
    assert all(line.startswith("0 ") for line in labels)

    coco = json.loads(
        (tmp_path / "pack" / "annotations" / "coco" / "instances.json").read_text(encoding="utf-8")
    )
    assert len(coco["annotations"]) == manifest["target_annotation_count"]
