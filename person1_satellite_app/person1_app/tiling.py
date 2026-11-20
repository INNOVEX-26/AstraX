from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

import numpy as np


@dataclass(frozen=True)
class Tile:
    row: int
    col: int
    y0: int
    x0: int
    y1: int
    x1: int
    image: np.ndarray

    @property
    def height(self) -> int:
        return self.y1 - self.y0

    @property
    def width(self) -> int:
        return self.x1 - self.x0


def iter_tiles(image: np.ndarray, tile_size: int = 1024, overlap: int = 128) -> Iterator[Tile]:
    """Yield deterministic, edge-covering tiles. overlap is shared pixels between adjacent tiles."""
    if image.ndim != 2:
        raise ValueError("Tiling expects a single-band 2D image")
    if tile_size <= 0:
        raise ValueError("tile_size must be positive")
    if overlap < 0 or overlap >= tile_size:
        raise ValueError("overlap must be >= 0 and less than tile_size")
    height, width = image.shape
    stride = tile_size - overlap
    rows = list(range(0, max(height - tile_size, 0) + 1, stride))
    cols = list(range(0, max(width - tile_size, 0) + 1, stride))
    if not rows or rows[-1] != max(height - tile_size, 0):
        rows.append(max(height - tile_size, 0))
    if not cols or cols[-1] != max(width - tile_size, 0):
        cols.append(max(width - tile_size, 0))
    # Deduplicate the final edge position when the image is smaller than the tile.
    rows = sorted(set(rows))
    cols = sorted(set(cols))
    for ri, y0 in enumerate(rows):
        for ci, x0 in enumerate(cols):
            y1 = min(y0 + tile_size, height)
            x1 = min(x0 + tile_size, width)
            yield Tile(ri, ci, y0, x0, y1, x1, image[y0:y1, x0:x1])
