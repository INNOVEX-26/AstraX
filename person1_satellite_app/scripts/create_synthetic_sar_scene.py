from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin


def create_scene(output: Path, width: int = 256, height: int = 256, seed: int = 42) -> Path:
    """Create a synthetic, georeferenced SAR-like raster for software testing only."""
    if width < 64 or height < 64:
        raise ValueError("Synthetic scene dimensions must be at least 64x64")
    rng = np.random.default_rng(seed)
    # Exponential speckle-like background in linear power.
    image = rng.exponential(scale=0.08, size=(height, width)).astype(np.float32)
    # A few artificial bright targets, not real vessels or satellite observations.
    targets = [
        (height // 3, width // 3, 4, 5, 8.0),
        (height // 2, width // 2, 5, 6, 10.0),
        (height * 2 // 3, width * 3 // 4, 3, 4, 7.0),
    ]
    for y, x, hh, ww, value in targets:
        image[max(0, y-hh//2):y+hh//2, max(0, x-ww//2):x+ww//2] = value
    output.parent.mkdir(parents=True, exist_ok=True)
    transform = from_origin(80.0, 14.0, 0.002, 0.002)
    with rasterio.open(output, "w", driver="GTiff", width=width, height=height, count=1,
                       dtype="float32", crs="EPSG:4326", transform=transform,
                       nodata=np.nan) as ds:
        ds.write(image, 1)
        ds.update_tags(TEST_DATA="SYNTHETIC ONLY", DESCRIPTION="Artificial speckle-like background and bright targets; not real Sentinel-1 data")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/satellite/processed/synthetic_test_scene.tif"))
    parser.add_argument("--width", type=int, default=256)
    parser.add_argument("--height", type=int, default=256)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    path = create_scene(args.output, args.width, args.height, args.seed)
    print(f"Synthetic-only test raster created: {path.resolve()}")
    print("WARNING: This is artificial test data, not satellite imagery or real vessel observations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
