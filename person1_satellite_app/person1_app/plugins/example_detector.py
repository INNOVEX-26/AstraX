from __future__ import annotations

from math import isfinite
from typing import Any, Mapping

import numpy as np
from rasterio.warp import transform as warp_transform

from .contracts import DetectionCandidate, PluginMetadata, RasterAsset


class ExamplePeakDetector:
    """Small replacement detector example for synthetic extension tests only."""

    metadata = PluginMetadata(
        name="astrax-example-peak",
        version="1.0.0",
        interface_version="1.0",
        description="Returns the strongest finite raster pixel above a configured test threshold.",
        capabilities=("detector", "synthetic-example"),
    )

    def validate_config(self, config: Mapping[str, Any]) -> None:
        threshold = config.get("threshold", 1.0)
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not isfinite(threshold):
            raise ValueError("threshold must be a finite number")

    def detect(self, raster: RasterAsset, config: Mapping[str, Any]) -> list[DetectionCandidate]:
        self.validate_config(config)
        values = np.ma.asarray(raster.data, dtype=np.float64)
        if values.ndim != 2:
            raise ValueError("example detector requires a single-band 2D raster")
        valid = np.isfinite(values.filled(np.nan))
        if raster.nodata is not None:
            valid &= values.filled(np.nan) != raster.nodata
        if not valid.any():
            return []
        work = values.filled(-np.inf)
        row, col = np.unravel_index(int(np.argmax(work)), work.shape)
        peak = float(work[row, col])
        if peak < float(config.get("threshold", 1.0)):
            return []
        if raster.crs is None:
            return []
        x, y = raster.transform * (col + 0.5, row + 0.5)
        longitude, latitude = warp_transform(raster.crs, "EPSG:4326", [x], [y])
        candidate = DetectionCandidate(
            detection_id=f"{raster.scene_id}:EXAMPLE-000001",
            source_detection_id="EXAMPLE-000001",
            latitude=float(latitude[0]), longitude=float(longitude[0]),
            confidence=1.0 / (1.0 + np.exp(-peak)),
            bbox_pixels=(float(col), float(row), float(col + 1), float(row + 1)),
            geolocation_quality="UNKNOWN",
        )
        candidate.validate()
        return [candidate]
