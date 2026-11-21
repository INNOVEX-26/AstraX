import math
from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.config import MAX_DETECTIONS_PER_BATCH

# A non-blank identifier (whitespace is trimmed).
Id = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class BBox(BaseModel):
    min_longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    min_latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    max_longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    max_latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)

    @model_validator(mode="after")
    def check_order(self):
        if self.min_longitude > self.max_longitude:
            raise ValueError("min_longitude must not exceed max_longitude")
        if self.min_latitude > self.max_latitude:
            raise ValueError("min_latitude must not exceed max_latitude")
        return self


class Scene(BaseModel):
    scene_id: Id
    platform: Optional[str] = Field(default=None, max_length=100)
    product_type: Optional[str] = Field(default=None, max_length=100)
    acquisition_time_utc: Optional[AwareDatetime] = None  # absent means unknown; never inferred
    data_provenance: Literal["SYNTHETIC", "REAL", "UNKNOWN"]
    crs: Optional[str] = None
    footprint_bbox: Optional[BBox] = None

    @field_validator("acquisition_time_utc")
    @classmethod
    def to_utc(cls, v: Optional[datetime]) -> Optional[datetime]:
        return v.astimezone(timezone.utc) if v is not None else None


class Detector(BaseModel):
    name: Id
    version: Optional[str] = Field(default=None, max_length=100)
    model_name: Optional[str] = Field(default=None, max_length=200)


class DetectionIn(BaseModel):
    # Unknown fields (e.g. a client-sent ais_status / risk_score) are ignored
    # and never stored: the backend is the only authority for those.
    detection_id: Id
    source_detection_id: Optional[Id] = None
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    bbox_pixels: Optional[list[float]] = Field(default=None, min_length=4, max_length=4)
    estimated_length_m: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    # Kept for compatibility only; the backend does not trust it for scoring.
    cfar_confirmed: bool = False
    repeat_count: int = Field(default=1, ge=1)
    geolocation_quality: Literal["GOOD", "MODERATE", "POOR", "UNKNOWN"] = "UNKNOWN"
    # An id only, never a file path.
    evidence_id: Optional[str] = Field(
        default=None, max_length=200, pattern=r"^[A-Za-z0-9_.-]+$"
    )
    polarization: Optional[Literal["VV", "VH"]] = None
    coastal_classification: Optional[Literal["LAND", "SHORELINE_ZONE", "OPEN_WATER", "UNCLASSIFIED", "OUTSIDE_RASTER"]] = None
    shoreline_distance_m: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    review_priority_score: Optional[float] = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    review_priority: Optional[Literal["HIGH", "MEDIUM", "LOW"]] = None
    review_priority_breakdown: Optional[dict] = None
    review_reasons: list[str] = Field(default_factory=list)
    # This candidate-ingestion endpoint intentionally accepts no analyst-confirmed state.
    review_state: Literal["PENDING_REVIEW"] = "PENDING_REVIEW"

    @field_validator("evidence_id")
    @classmethod
    def no_dot_segments(cls, v):
        if v is not None and (v.startswith(".") or ".." in v):
            raise ValueError("evidence_id must be an identifier, not a path")
        return v

    @field_validator("bbox_pixels")
    @classmethod
    def finite_bbox(cls, value):
        if value is not None and any(not math.isfinite(float(v)) for v in value):
            raise ValueError("bbox_pixels values must be finite")
        return value

    @model_validator(mode="after")
    def positive_bbox_dimensions(self):
        if self.bbox_pixels is not None:
            x0, y0, x1, y1 = self.bbox_pixels
            if x1 <= x0 or y1 <= y0:
                raise ValueError("bbox_pixels must be [x_min, y_min, x_max, y_max] with positive dimensions")
        return self


class DetectionBatch(BaseModel):
    schema_version: Literal["1.0"]
    batch_id: Id
    scene: Scene
    detector: Detector
    detections: list[DetectionIn] = Field(max_length=MAX_DETECTIONS_PER_BATCH)

    @model_validator(mode="after")
    def unique_detection_ids(self):
        seen, dups = set(), set()
        for d in self.detections:
            if d.detection_id in seen:
                dups.add(d.detection_id)
            seen.add(d.detection_id)
        if dups:
            raise ValueError(f"duplicate detection_id values in batch: {sorted(dups)}")
        return self


# ---------- responses ----------
class DetectionOut(BaseModel):
    detection_id: str
    source_detection_id: Optional[str] = None
    batch_id: str
    scene_id: str
    acquisition_time_utc: Optional[datetime] = None
    scene_data_provenance: str
    latitude: float
    longitude: float
    confidence: float
    detector: str
    detector_version: Optional[str] = None
    detector_model_name: Optional[str] = None
    estimated_length_m: Optional[float] = None
    evidence_id: Optional[str] = None
    cfar_confirmed: bool
    repeat_count: int
    geolocation_quality: str
    bbox_pixels: Optional[list[float]] = None
    polarization: Optional[str] = None
    coastal_classification: Optional[str] = None
    shoreline_distance_m: Optional[float] = None
    candidate_review_priority_score: Optional[float] = None
    candidate_review_priority: Optional[str] = None
    candidate_review_breakdown: Optional[dict] = None
    candidate_review_reasons: list[str] = Field(default_factory=list)
    review_state: str = "PENDING_REVIEW"
    # Filled in by later steps (Step 4 = AIS, Step 5 = score). None until then.
    ais_status: Optional[str] = None
    ais_status_reason: Optional[str] = None
    ais_source: Optional[str] = None
    ais_data_provenance: Optional[str] = None
    ais_candidate_count: Optional[int] = None
    nearest_ais_mmsi: Optional[str] = None
    ais_interpolation_applied: bool = False
    ais_interpolation_uncertainty_km: Optional[float] = None
    nearest_ais_distance_km: Optional[float] = None
    nearest_ais_timestamp_utc: Optional[datetime] = None
    risk_score: Optional[int] = None
    review_priority_score: Optional[int] = None
    risk_reasons: list[str] = []
    review_label: Optional[str] = None
    risk_breakdown: Optional[dict] = None
    review_priority_breakdown: Optional[dict] = None


class DetectionCollection(BaseModel):
    detections: list[DetectionOut]
    count: int
    limit: int
    truncated: bool


class SummaryOut(BaseModel):
    total_detections: int
    ais_matched_count: int
    unmatched_candidate_count: int
    ais_unavailable_count: int
    review_required_count: int
    pending_review_count: int = 0
    average_detector_confidence: Optional[float]
    average_review_priority_score: Optional[float] = None
    average_candidate_review_priority_score: Optional[float] = None
    review_priority_distribution: dict[str, int]
    candidate_review_priority_distribution: dict[str, int] = Field(default_factory=dict)
    observations_by_provenance: dict[str, int]


class BulkResponse(BaseModel):
    batch_id: str
    scene_id: str
    scene_data_provenance: str
    idempotent_replay: bool
    detection_count: int
    detections: list[DetectionOut]
