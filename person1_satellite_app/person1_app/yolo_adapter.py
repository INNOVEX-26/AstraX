from __future__ import annotations

from pathlib import Path

import numpy as np


def prepare_yolo_image(image: np.ndarray) -> np.ndarray:
    """Convert a 2D SAR tile to uint8 3-channel input without changing dimensions."""
    if image.ndim != 2:
        raise ValueError("Expected single-band 2D image")
    arr = np.asarray(image, dtype=np.float32)
    finite = np.isfinite(arr)
    if not finite.any():
        raise ValueError("Image contains no finite values")
    low, high = np.percentile(arr[finite], [1, 99])
    if high <= low:
        out = np.zeros(arr.shape, dtype=np.uint8)
    else:
        scaled = np.clip((arr - low) / (high - low), 0, 1)
        scaled[~finite] = 0
        out = (scaled * 255).astype(np.uint8)
    return np.repeat(out[:, :, None], 3, axis=2)


class YoloDetector:
    """Optional Ultralytics adapter. Ultralytics is imported only when instantiated."""
    def __init__(self, weights: str | Path, device: str = "auto", confidence: float = 0.25, iou: float = 0.45):
        path = Path(weights)
        if not path.exists():
            raise FileNotFoundError(f"YOLO weights not found: {path}")
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError("Ultralytics is not installed. Install it in the Person 1 environment first.") from exc
        self.model = YOLO(str(path))
        self.device = self._resolve_device(device)
        self.confidence = confidence
        self.iou = iou

    @staticmethod
    def _resolve_device(device: str) -> str:
        if device != "auto":
            return device
        try:
            import torch
            return "0" if torch.cuda.is_available() else "cpu"
        except ImportError:
            return "cpu"

    def detect(self, image: np.ndarray) -> list[dict]:
        prepared = prepare_yolo_image(image)
        results = self.model.predict(prepared, device=self.device, conf=self.confidence, iou=self.iou, verbose=False)
        detections = []
        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            xyxy = boxes.xyxy.detach().cpu().numpy() if hasattr(boxes.xyxy, "detach") else np.asarray(boxes.xyxy)
            confs = boxes.conf.detach().cpu().numpy() if hasattr(boxes.conf, "detach") else np.asarray(boxes.conf)
            classes = boxes.cls.detach().cpu().numpy() if hasattr(boxes.cls, "detach") else np.asarray(boxes.cls)
            names = getattr(result, "names", getattr(self.model, "names", {}))
            for box, conf, cls_id in zip(xyxy, confs, classes):
                class_id = int(cls_id)
                class_name = names.get(class_id, str(class_id)) if isinstance(names, dict) else str(class_id)
                detections.append({
                    "bbox_px": [int(round(v)) for v in box.tolist()],
                    "confidence": float(conf),
                    "class_id": class_id,
                    "class_name": class_name,
                    "detector": "YOLO",
                })
        return detections
