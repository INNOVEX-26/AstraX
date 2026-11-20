import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from app.schemas import BBox


class AisCoverage(BaseModel):
    """Declared AIS data-availability envelope (not a guarantee of reception)."""

    source_name: str = Field(min_length=1, max_length=200)
    data_provenance: Literal["SYNTHETIC", "REAL"]
    coverage_declared: bool
    time_start_utc: AwareDatetime
    time_end_utc: AwareDatetime
    bbox: BBox
    coverage_notes: Optional[str] = None

    @field_validator("time_start_utc", "time_end_utc")
    @classmethod
    def to_utc(cls, v: datetime) -> datetime:
        return v.astimezone(timezone.utc)

    @model_validator(mode="after")
    def check_window(self):
        if self.time_start_utc > self.time_end_utc:
            raise ValueError("time_start_utc must not be after time_end_utc")
        return self

    def covers(self, latitude: float, longitude: float, when: datetime) -> bool:
        """True only if coverage is declared AND the point and time are inside (edges inclusive)."""
        if not self.coverage_declared:
            return False
        if when.tzinfo is None:  # never guess a timezone
            return False
        when = when.astimezone(timezone.utc)
        if not (self.time_start_utc <= when <= self.time_end_utc):
            return False
        b = self.bbox
        return (
            b.min_latitude <= latitude <= b.max_latitude
            and b.min_longitude <= longitude <= b.max_longitude
        )


@dataclass
class CoverageLoadResult:
    coverage: Optional[AisCoverage]
    error: Optional[str]


def _summarise(exc: ValidationError) -> str:
    parts = []
    for e in exc.errors()[:3]:
        loc = ".".join(str(p) for p in e["loc"])
        msg = str(e["msg"]).removeprefix("Value error, ")
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


def load_coverage(path) -> CoverageLoadResult:
    """Never raises: a missing or invalid file simply means 'no coverage'."""
    path = Path(path)
    if not path.is_file():
        return CoverageLoadResult(None, f"coverage file not found: {path.name}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return CoverageLoadResult(None, f"coverage file is not valid JSON: {path.name}")
    try:
        return CoverageLoadResult(AisCoverage.model_validate(raw), None)
    except ValidationError as exc:
        return CoverageLoadResult(None, f"coverage file invalid: {_summarise(exc)}")