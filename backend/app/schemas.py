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
    acquisition_time_utc: AwareDatetime  # naive timestamps (no timezone) are rejected
    data_provenance: Literal["SYNTHETIC", "REAL"]
    crs: str = "EPSG:4326"
    footprint_bbox: Optional[BBox] = None

    @field_validator("acquisition_time_utc")
    @classmethod
    def to_utc(cls, v: datetime) -> datetime:
        return v.astimezone(timezone.utc)


class Detector(BaseModel):
    name: Id
    version: Optional[str] = Field(default=None, max_length=100)
    model_name: Optional[str] = Field(default=None, max_length=200)


class DetectionIn(BaseModel):
    # Unknown fields (e.g. a client-sent ais_status / risk_score) are ignored
    # and never stored: the backend is the only authority for those.
    detection_id: Id
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    bbox_pixels: Optional[list[float]] = Field(default=None, min_length=4, max_length=4)
    estimated_length_m: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    cfar_confirmed: bool = False
    repeat_count: int = Field(default=1, ge=1)
    geolocation_quality: Literal["GOOD", "MODERATE", "POOR", "UNKNOWN"] = "UNKNOWN"
    # An id only, never a file path.
    evidence_id: Optional[str] = Field(
        default=None, max_length=200, pattern=r"^[A-Za-z0-9_.-]+$"
    )


    @field_validator("evidence_id", mode="before")
    @classmethod
    def blank_means_none(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    @field_validator("evidence_id")
    @classmethod
    def no_dot_segments(cls, v):
        if v is not None and (v.startswith(".") or ".." in v):
            raise ValueError("evidence_id must be an identifier, not a path")
        return v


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
    batch_id: str
    scene_id: str
    acquisition_time_utc: datetime
    scene_data_provenance: str
    latitude: float
    longitude: float
    confidence: float
    detector: str
    estimated_length_m: Optional[float] = None
    evidence_id: Optional[str] = None
    cfar_confirmed: bool
    repeat_count: int
    geolocation_quality: str
    bbox_pixels: Optional[list[float]] = None
    # Filled in by later steps (Step 4 = AIS, Step 5 = score). None until then.
    ais_status: Optional[str] = None
    ais_source: Optional[str] = None
    ais_data_provenance: Optional[str] = None
    nearest_ais_distance_km: Optional[float] = None
    nearest_ais_timestamp_utc: Optional[datetime] = None
    risk_score: Optional[int] = None
    risk_reasons: list[str] = []
    review_label: Optional[str] = None
    risk_breakdown: Optional[dict] = None


class BulkResponse(BaseModel):
    batch_id: str
    scene_id: str
    scene_data_provenance: str
    idempotent_replay: bool
    detection_count: int
    detections: list[DetectionOut]

class DetectionListResponse(BaseModel):
    detections: list[DetectionOut]
    returned: int
    total_matching: int  # before limit/offset
    limit: int
    offset: int


class MetricsSummary(BaseModel):
    total_detections: int
    by_ais_status: dict[str, int]
    high_priority_count: int  # review_label == REVIEW_REQUIRED
    review_threshold: int
    batch_count: int
    scene_data_provenance: dict[str, int]
    batch_id: Optional[str] = None  # echoes the optional filter