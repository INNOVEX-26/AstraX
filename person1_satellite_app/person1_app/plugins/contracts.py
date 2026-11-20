from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

PLUGIN_INTERFACE_VERSION = "1.0"
DETECTION_SCHEMA_VERSION = "1.0"
SUPPORTED_PROVENANCE = {"REAL", "SYNTHETIC", "UNKNOWN"}


class PluginRuntimeError(RuntimeError):
    def __init__(self, plugin_name: str, operation: str, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.plugin_name = plugin_name
        self.operation = operation
        self.code = code
        self.retryable = retryable


def _validate_provenance(value: str) -> None:
    if value not in SUPPORTED_PROVENANCE:
        raise ValueError(f"unsupported data provenance: {value}")


@dataclass(frozen=True)
class PluginMetadata:
    name: str
    version: str
    interface_version: str
    description: str
    capabilities: tuple[str, ...]

    def validate(self) -> None:
        if not self.name.strip() or not self.version.strip() or not self.description.strip():
            raise ValueError("plugin name, version, and description are required")
        if self.interface_version != PLUGIN_INTERFACE_VERSION:
            raise ValueError(f"unsupported plugin interface version: {self.interface_version}")
        if not self.capabilities or any(not item.strip() for item in self.capabilities):
            raise ValueError("at least one non-empty plugin capability is required")


@dataclass(frozen=True)
class SatelliteProduct:
    provider: str
    product_id: str
    source: str
    platform: str | None
    product_type: str | None
    acquisition_time_utc: datetime | None
    data_provenance: str
    footprint_bbox: Mapping[str, float] | None = None
    metadata: Mapping[str, Any] | None = None

    def __post_init__(self):
        _validate_provenance(self.data_provenance)


@dataclass(frozen=True)
class PreprocessedRaster:
    scene_id: str
    path: str
    bands: tuple[str, ...]
    crs: str | None
    pixel_spacing_m: float | None
    footprint_bbox: Mapping[str, float] | None
    acquisition_time_utc: datetime | None
    data_provenance: str
    receipt: Mapping[str, Any] | None = None

    def __post_init__(self):
        _validate_provenance(self.data_provenance)


@dataclass(frozen=True)
class RasterAsset:
    scene_id: str
    data: Any
    crs: str | None
    transform: Any
    nodata: float | None = None
    acquisition_time_utc: datetime | None = None
    data_provenance: str = "UNKNOWN"

    def __post_init__(self):
        _validate_provenance(self.data_provenance)


@dataclass(frozen=True)
class DetectionCandidate:
    detection_id: str
    source_detection_id: str
    latitude: float
    longitude: float
    confidence: float
    bbox_pixels: tuple[float, float, float, float] | None = None
    estimated_length_m: float | None = None
    geolocation_quality: str = "UNKNOWN"
    evidence_id: str | None = None
    schema_version: str = DETECTION_SCHEMA_VERSION

    def validate(self) -> None:
        if not self.detection_id.strip() or not self.source_detection_id.strip():
            raise ValueError("detection identifiers are required")
        if not isfinite(self.latitude) or not -90 <= self.latitude <= 90:
            raise ValueError("latitude must be finite and within [-90, 90]")
        if not isfinite(self.longitude) or not -180 <= self.longitude <= 180:
            raise ValueError("longitude must be finite and within [-180, 180]")
        if not isfinite(self.confidence) or not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be finite and within [0, 1]")
        if self.schema_version != DETECTION_SCHEMA_VERSION:
            raise ValueError("unsupported detection schema version")
        if self.geolocation_quality not in {"GOOD", "MODERATE", "POOR", "UNKNOWN"}:
            raise ValueError("unsupported geolocation quality")
        if self.bbox_pixels is not None:
            if len(self.bbox_pixels) != 4 or any(not isfinite(v) for v in self.bbox_pixels):
                raise ValueError("bbox_pixels must contain four finite coordinates")
            x0, y0, x1, y1 = self.bbox_pixels
            if x1 <= x0 or y1 <= y0:
                raise ValueError("bbox_pixels must have positive width and height")
        if self.estimated_length_m is not None and (
            not isfinite(self.estimated_length_m) or self.estimated_length_m < 0
        ):
            raise ValueError("estimated_length_m must be a finite non-negative value")

    def to_api_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "detection_id": self.detection_id,
            "source_detection_id": self.source_detection_id,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "confidence": self.confidence,
            "bbox_pixels": list(self.bbox_pixels) if self.bbox_pixels is not None else None,
            "estimated_length_m": self.estimated_length_m,
            "geolocation_quality": self.geolocation_quality,
            "evidence_id": self.evidence_id,
        }


@dataclass(frozen=True)
class AISObservation:
    mmsi: str
    timestamp_utc: datetime
    latitude: float
    longitude: float
    source: str
    data_provenance: str
    sog_knots: float | None = None
    cog_deg: float | None = None

    def __post_init__(self):
        _validate_provenance(self.data_provenance)
        if self.timestamp_utc.tzinfo is None or self.timestamp_utc.utcoffset() is None:
            raise ValueError("AIS observations require a timezone-aware timestamp")
        if (not isfinite(self.latitude) or not -90 <= self.latitude <= 90
                or not isfinite(self.longitude) or not -180 <= self.longitude <= 180):
            raise ValueError("AIS observation coordinates must be finite WGS84 values")


@dataclass(frozen=True)
class AISDataset:
    provider: str
    data_provenance: str
    observations: Sequence[AISObservation]
    coverage: Mapping[str, Any] | None
    warnings: tuple[str, ...] = ()

    def __post_init__(self):
        _validate_provenance(self.data_provenance)


@dataclass(frozen=True)
class ReviewAssessment:
    review_priority_score: int
    breakdown: Mapping[str, float]
    reasons: tuple[str, ...]


@runtime_checkable
class Plugin(Protocol):
    metadata: PluginMetadata

    def validate_config(self, config: Mapping[str, Any]) -> None: ...


@runtime_checkable
class SatelliteProvider(Plugin, Protocol):
    def identify(self, source: str) -> SatelliteProduct: ...


@runtime_checkable
class Preprocessor(Plugin, Protocol):
    def process(self, product: SatelliteProduct, config: Mapping[str, Any]) -> PreprocessedRaster: ...


@runtime_checkable
class DetectorPlugin(Plugin, Protocol):
    def detect(self, raster: RasterAsset, config: Mapping[str, Any]) -> Sequence[DetectionCandidate]: ...


@runtime_checkable
class AISProvider(Plugin, Protocol):
    def observations(self, query: Mapping[str, Any]) -> AISDataset: ...


@runtime_checkable
class ReviewStrategy(Plugin, Protocol):
    def assess(self, candidate: Mapping[str, Any], context: Mapping[str, Any]) -> ReviewAssessment: ...
