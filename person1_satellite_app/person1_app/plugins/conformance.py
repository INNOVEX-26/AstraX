from __future__ import annotations

from typing import Any, Mapping

from .contracts import DetectionCandidate, DetectorPlugin, RasterAsset
from .registry import validate_plugin


def run_detector_conformance(
    plugin: DetectorPlugin,
    raster: RasterAsset,
    config: Mapping[str, Any],
) -> list[DetectionCandidate]:
    """Validate detector metadata, config, IDs, and shared output records."""
    validate_plugin(plugin)
    if "detector" not in plugin.metadata.capabilities:
        raise ValueError("plugin does not declare the detector capability")
    plugin.validate_config(config)
    candidates = list(plugin.detect(raster, config))
    seen = set()
    for candidate in candidates:
        if not isinstance(candidate, DetectionCandidate):
            raise TypeError("detectors must return DetectionCandidate records")
        candidate.validate()
        if candidate.detection_id in seen:
            raise ValueError(f"duplicate detector output ID: {candidate.detection_id}")
        seen.add(candidate.detection_id)
    return candidates
