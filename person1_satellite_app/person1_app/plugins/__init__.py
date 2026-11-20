"""Stable interfaces for replaceable AstraX components."""

from .contracts import (
    AISDataset,
    AISObservation,
    DetectionCandidate,
    PluginMetadata,
    PluginRuntimeError,
    PreprocessedRaster,
    RasterAsset,
    ReviewAssessment,
    SatelliteProduct,
)

__all__ = [
    "AISDataset", "AISObservation", "DetectionCandidate", "PluginMetadata", "PluginRuntimeError",
    "PreprocessedRaster", "RasterAsset", "ReviewAssessment", "SatelliteProduct",
]
