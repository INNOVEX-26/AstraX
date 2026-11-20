from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Batch(Base):
    __tablename__ = "batches"

    batch_id: Mapped[str] = mapped_column(String, primary_key=True)
    schema_version: Mapped[str] = mapped_column(String)
    scene_id: Mapped[str] = mapped_column(String)
    platform: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    product_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    acquisition_time_utc: Mapped[datetime] = mapped_column(DateTime)  # stored as naive UTC
    data_provenance: Mapped[str] = mapped_column(String)
    crs: Mapped[str] = mapped_column(String)
    footprint_bbox: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    detector_name: Mapped[str] = mapped_column(String)
    detector_version: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    detector_model_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    payload_hash: Mapped[str] = mapped_column(String)
    received_at: Mapped[datetime] = mapped_column(DateTime)

    detections: Mapped[list["Detection"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan", order_by="Detection.id"
    )


class Detection(Base):
    __tablename__ = "detections"
    __table_args__ = (UniqueConstraint("batch_id", "detection_id", name="uq_batch_detection"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.batch_id"))
    detection_id: Mapped[str] = mapped_column(String)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float)
    bbox_pixels: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    estimated_length_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cfar_confirmed: Mapped[bool] = mapped_column(Boolean)
    repeat_count: Mapped[int] = mapped_column(Integer)
    geolocation_quality: Mapped[str] = mapped_column(String)
    evidence_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    # --- filled in by the backend (never accepted from clients) ---
    ais_status: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    ais_source: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    ais_data_provenance: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    nearest_ais_distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    nearest_ais_timestamp_utc: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    risk_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # Step 5
    risk_reasons: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)  # Step 5
    review_label: Mapped[Optional[str]] = mapped_column(String, nullable=True)  # Step 5
    risk_breakdown: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # factor-by-factor points

    batch: Mapped["Batch"] = relationship(back_populates="detections")