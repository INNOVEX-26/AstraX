from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling


def inspect_raster(path: str | Path, sample_size: int = 1024) -> dict[str, Any]:
    """Return metadata and sampled per-band statistics for a raster dataset."""
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Raster file does not exist: {source}")
    if sample_size < 32:
        raise ValueError("sample_size must be at least 32")

    with rasterio.open(source) as dataset:
        out_height = min(dataset.height, sample_size)
        out_width = min(dataset.width, sample_size)
        bands: list[dict[str, Any]] = []
        for index in range(1, dataset.count + 1):
            sample = dataset.read(
                index,
                out_shape=(out_height, out_width),
                resampling=Resampling.nearest,
                masked=True,
            )
            values = np.asarray(sample.compressed(), dtype=np.float64)
            finite = values[np.isfinite(values)]
            if finite.size:
                stats: dict[str, Any] = {
                    "valid_sample_count": int(finite.size),
                    "min": float(np.min(finite)),
                    "max": float(np.max(finite)),
                    "mean": float(np.mean(finite)),
                    "p02": float(np.percentile(finite, 2)),
                    "p50": float(np.percentile(finite, 50)),
                    "p98": float(np.percentile(finite, 98)),
                }
            else:
                stats = {"valid_sample_count": 0, "min": None, "max": None, "mean": None, "p02": None, "p50": None, "p98": None}
            bands.append({"band": index, "dtype": dataset.dtypes[index - 1], "nodata": dataset.nodatavals[index - 1], **stats})

        crs = dataset.crs
        bounds = dataset.bounds
        transform = dataset.transform
        return {
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "path": str(source),
            "driver": dataset.driver,
            "width": dataset.width,
            "height": dataset.height,
            "band_count": dataset.count,
            "dtypes": list(dataset.dtypes),
            "crs": crs.to_string() if crs else None,
            "crs_wkt": crs.to_wkt() if crs else None,
            "epsg": crs.to_epsg() if crs else None,
            "transform": list(transform)[:6],
            "bounds": {"left": bounds.left, "bottom": bounds.bottom, "right": bounds.right, "top": bounds.top},
            "resolution": {"x": abs(transform.a), "y": abs(transform.e)},
            "nodata_values": list(dataset.nodatavals),
            "is_georeferenced": crs is not None and transform is not None,
            "band_statistics_sampled": bands,
            "sample_dimensions": {"width": out_width, "height": out_height},
            "caution": "Raster metadata alone does not establish whether Sentinel-1 orbit, noise, calibration or terrain-correction steps have been applied.",
        }


def save_raster_report(info: dict[str, Any], output_path: str | Path) -> Path:
    destination = Path(output_path).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return destination


def create_preview(
    source_path: str | Path,
    output_path: str | Path,
    band: int = 1,
    max_side: int = 1800,
    lower_percentile: float = 2.0,
    upper_percentile: float = 98.0,
) -> dict[str, Any]:
    """Create a non-destructive, percentile-stretched grayscale preview PNG."""
    source = Path(source_path).expanduser().resolve()
    destination = Path(output_path).expanduser().resolve()
    if max_side < 64:
        raise ValueError("max_side must be at least 64")
    if not (0 <= lower_percentile < upper_percentile <= 100):
        raise ValueError("Percentiles must satisfy 0 <= lower < upper <= 100")

    with rasterio.open(source) as dataset:
        if band < 1 or band > dataset.count:
            raise ValueError(f"Band must be between 1 and {dataset.count}; received {band}")
        scale = min(1.0, max_side / max(dataset.width, dataset.height))
        out_width = max(1, int(round(dataset.width * scale)))
        out_height = max(1, int(round(dataset.height * scale)))
        sample = dataset.read(
            band,
            out_shape=(out_height, out_width),
            resampling=Resampling.average,
            masked=True,
        )
        data = np.asarray(sample.astype(np.float32).filled(np.nan), dtype=np.float32)
        valid = np.isfinite(data)
        if not np.any(valid):
            raise ValueError(f"Band {band} contains no valid pixels for preview")
        low, high = np.percentile(data[valid], [lower_percentile, upper_percentile])
        if not np.isfinite(low) or not np.isfinite(high) or high <= low:
            low = float(np.nanmin(data[valid]))
            high = float(np.nanmax(data[valid]))
        if high <= low:
            scaled = np.zeros(data.shape, dtype=np.uint8)
        else:
            normalized = np.clip((data - low) / (high - low), 0.0, 1.0)
            normalized[~valid] = 0.0
            scaled = np.rint(normalized * 255.0).astype(np.uint8)

    destination.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(scaled, mode="L").save(destination)
    return {
        "source": str(source),
        "preview": str(destination),
        "band": band,
        "width": int(scaled.shape[1]),
        "height": int(scaled.shape[0]),
        "stretch_percentiles": [lower_percentile, upper_percentile],
        "stretch_values": [float(low), float(high)],
        "original_unchanged": True,
    }
