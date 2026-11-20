from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class CFARConfig:
    guard_radius: int = 2
    training_radius: int = 8
    probability_false_alarm: float = 1e-5
    min_pixels: int = 1
    max_pixels: int = 5000
    input_scale: str = "auto"  # auto, linear, db
    min_peak_to_background: float = 3.0
    min_valid_training_fraction: float = 0.5

    def validate(self) -> None:
        if self.guard_radius < 0:
            raise ValueError("guard_radius must be non-negative")
        if self.training_radius <= self.guard_radius:
            raise ValueError("training_radius must be greater than guard_radius")
        if not 0 < self.probability_false_alarm < 1:
            raise ValueError("probability_false_alarm must be between 0 and 1")
        if self.min_pixels < 1 or self.max_pixels < self.min_pixels:
            raise ValueError("pixel-size limits are invalid")
        if self.input_scale not in {"auto", "linear", "db"}:
            raise ValueError("input_scale must be auto, linear, or db")
        if self.min_peak_to_background <= 0:
            raise ValueError("min_peak_to_background must be positive")
        if not 0 < self.min_valid_training_fraction <= 1:
            raise ValueError("min_valid_training_fraction must be in (0, 1]")


def _box_sum(image: np.ndarray, radius: int) -> np.ndarray:
    """Fast clipped box sums using an integral image."""
    h, w = image.shape
    padded = np.pad(image, ((1, 0), (1, 0)), mode="constant")
    integral = padded.cumsum(axis=0).cumsum(axis=1)
    y0 = np.maximum(np.arange(h) - radius, 0)
    y1 = np.minimum(np.arange(h) + radius + 1, h)
    x0 = np.maximum(np.arange(w) - radius, 0)
    x1 = np.minimum(np.arange(w) + radius + 1, w)
    return integral[y1[:, None], x1[None, :]] - integral[y0[:, None], x1[None, :]] - integral[y1[:, None], x0[None, :]] + integral[y0[:, None], x0[None, :]]


def _connected_components(mask: np.ndarray) -> list[tuple[int, int, int, int, int]]:
    """Return components as (x0,y0,x1,y1,pixel_count), x1/y1 exclusive."""
    try:
        import cv2  # optional accelerated path
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
        return [
            (int(stats[i, cv2.CC_STAT_LEFT]), int(stats[i, cv2.CC_STAT_TOP]),
             int(stats[i, cv2.CC_STAT_LEFT] + stats[i, cv2.CC_STAT_WIDTH]),
             int(stats[i, cv2.CC_STAT_TOP] + stats[i, cv2.CC_STAT_HEIGHT]),
             int(stats[i, cv2.CC_STAT_AREA]))
            for i in range(1, count)
        ]
    except ImportError:
        ys, xs = np.where(mask)
        active = set(zip(ys.tolist(), xs.tolist()))
        components = []
        while active:
            seed = active.pop()
            q = deque([seed])
            pixels = [seed]
            while q:
                y, x = q.popleft()
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dy == 0 and dx == 0:
                            continue
                        p = (y + dy, x + dx)
                        if p in active:
                            active.remove(p)
                            q.append(p)
                            pixels.append(p)
            py = [p[0] for p in pixels]
            px = [p[1] for p in pixels]
            components.append((min(px), min(py), max(px) + 1, max(py) + 1, len(pixels)))
        return components


def _to_linear(image: np.ndarray, scale: str) -> tuple[np.ndarray, np.ndarray, str]:
    masked = np.ma.asarray(image, dtype=np.float64)
    arr = np.asarray(masked.data, dtype=np.float64).copy()
    valid = np.isfinite(arr) & ~np.ma.getmaskarray(masked)
    if not valid.any():
        raise ValueError("Image contains no finite pixels")
    chosen = scale
    if chosen == "auto":
        chosen = "db" if np.nanmedian(arr) < 0 else "linear"
    if chosen == "db":
        arr = np.power(10.0, np.clip(arr, -80.0, 30.0) / 10.0)
    else:
        arr = np.maximum(arr, 0.0)
    arr[~valid] = 0.0
    return arr, valid, chosen


def detect_cfar(image: np.ndarray, config: CFARConfig | None = None) -> list[dict]:
    """2D cell-averaging CFAR on intensity/power imagery. Returns pixel boxes."""
    cfg = config or CFARConfig()
    cfg.validate()
    if image.ndim != 2:
        raise ValueError("CFAR requires a 2D single-band image")
    h, w = image.shape
    if min(h, w) < (2 * cfg.training_radius + 1):
        raise ValueError("Image/tile is smaller than the CFAR training window")
    linear, source_valid, scale_used = _to_linear(image, cfg.input_scale)
    r = cfg.training_radius
    g = cfg.guard_radius
    outer = _box_sum(linear * source_valid, r)
    inner = _box_sum(linear * source_valid, g)
    valid_outer = _box_sum(source_valid.astype(np.float64), r)
    valid_inner = _box_sum(source_valid.astype(np.float64), g)
    outer_n = (2 * r + 1) ** 2
    inner_n = (2 * g + 1) ** 2
    training_n = outer_n - inner_n
    noise_sum = np.maximum(outer - inner, 0.0)
    valid_training = np.maximum(valid_outer - valid_inner, 0.0)
    minimum_samples = max(1, int(np.ceil(training_n * cfg.min_valid_training_fraction)))
    noise_mean = noise_sum / np.maximum(valid_training, 1.0)
    sample_count = np.maximum(valid_training, 1.0)
    alpha = sample_count * (cfg.probability_false_alarm ** (-1.0 / sample_count) - 1.0)
    threshold = noise_mean * alpha
    # Exclude image borders where the training ring is clipped.
    valid = np.zeros((h, w), dtype=bool)
    valid[r:h-r, r:w-r] = True
    candidates = valid & source_valid & (valid_training >= minimum_samples) & (linear > threshold)
    ratio = linear / np.maximum(noise_mean, np.finfo(float).eps)
    candidates &= ratio >= cfg.min_peak_to_background
    components = _connected_components(candidates)
    detections = []
    for x0, y0, x1, y1, count in components:
        if count < cfg.min_pixels or count > cfg.max_pixels:
            continue
        crop = linear[y0:y1, x0:x1]
        peak = float(np.max(crop))
        local_noise = float(np.mean(noise_mean[y0:y1, x0:x1]))
        peak_ratio = peak / max(local_noise, np.finfo(float).eps)
        detections.append({
            "bbox_px": [x0, y0, x1, y1],
            "pixel_count": count,
            "peak_intensity": peak,
            "background_mean": local_noise,
            "peak_to_background": peak_ratio,
            "detector": "CFAR-CA-2D",
            "confidence": float(min(0.999, max(0.0, 1.0 - np.exp(-max(peak_ratio - 1.0, 0.0) / 8.0)))),
            "input_scale_used": scale_used,
        })
    detections.sort(key=lambda d: d["peak_to_background"], reverse=True)
    return detections
