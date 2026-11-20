import hashlib
import json
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.config import REVIEW_THRESHOLD
from app.db import get_db
from app.errors import ApiError
from app.models import Batch, Detection
from app.schemas import (
    BulkResponse,
    DetectionBatch,
    DetectionListResponse,
    DetectionOut,
    MetricsSummary,
)
from app.services.ais_matcher import AIS_STATUSES, match_detection
from app.services.ais_store import AisStore, get_ais_store
from app.services.risk_scoring import REVIEW_REQUIRED, score_detection

router = APIRouter(prefix="/api/v1", tags=["detections"])


def _payload_hash(payload: DetectionBatch) -> str:
    canonical = json.dumps(payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc)  # DB stores naive UTC


def _naive_utc(dt: Optional[datetime]) -> Optional[datetime]:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt else None


def _to_out(batch: Batch, d: Detection) -> DetectionOut:
    return DetectionOut(
        detection_id=d.detection_id,
        batch_id=batch.batch_id,
        scene_id=batch.scene_id,
        acquisition_time_utc=_utc(batch.acquisition_time_utc),
        scene_data_provenance=batch.data_provenance,
        latitude=d.latitude,
        longitude=d.longitude,
        confidence=d.confidence,
        detector=batch.detector_name,
        estimated_length_m=d.estimated_length_m,
        evidence_id=d.evidence_id,
        cfar_confirmed=d.cfar_confirmed,
        repeat_count=d.repeat_count,
        geolocation_quality=d.geolocation_quality,
        bbox_pixels=d.bbox_pixels,
        ais_status=d.ais_status,
        ais_source=d.ais_source,
        ais_data_provenance=d.ais_data_provenance,
        nearest_ais_distance_km=d.nearest_ais_distance_km,
        nearest_ais_timestamp_utc=(
            _utc(d.nearest_ais_timestamp_utc) if d.nearest_ais_timestamp_utc else None
        ),
        risk_score=d.risk_score,
        risk_reasons=d.risk_reasons or [],
        review_label=d.review_label,
        risk_breakdown=d.risk_breakdown,
    )


def _build_response(batch: Batch, replay: bool) -> BulkResponse:
    return BulkResponse(
        batch_id=batch.batch_id,
        scene_id=batch.scene_id,
        scene_data_provenance=batch.data_provenance,
        idempotent_replay=replay,
        detection_count=len(batch.detections),
        detections=[_to_out(batch, d) for d in batch.detections],
    )


def _conflict(batch_id: str) -> ApiError:
    return ApiError(
        409,
        "BATCH_CONFLICT",
        f"batch_id '{batch_id}' already exists with different content; use a new batch_id",
    )


@router.post("/detections/bulk", response_model=BulkResponse)
def ingest_bulk(
    payload: DetectionBatch,
    response: Response,
    db: Session = Depends(get_db),
    ais_store: AisStore = Depends(get_ais_store),
):
    body_hash = _payload_hash(payload)

    existing = db.get(Batch, payload.batch_id)
    if existing is not None:
        if existing.payload_hash != body_hash:
            raise _conflict(payload.batch_id)
        return _build_response(existing, replay=True)  # retry: 200, stored results, nothing duplicated


    scene, det = payload.scene, payload.detector
    batch = Batch(
        batch_id=payload.batch_id,
        schema_version=payload.schema_version,
        scene_id=scene.scene_id,
        platform=scene.platform,
        product_type=scene.product_type,
        acquisition_time_utc=scene.acquisition_time_utc.replace(tzinfo=None),
        data_provenance=scene.data_provenance,
        crs=scene.crs,
        footprint_bbox=scene.footprint_bbox.model_dump() if scene.footprint_bbox else None,
        detector_name=det.name,
        detector_version=det.version,
        detector_model_name=det.model_name,
        payload_hash=body_hash,
        received_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    for d in payload.detections:
        # The detection time is the scene acquisition time.
        m = match_detection(d.latitude, d.longitude, scene.acquisition_time_utc, ais_store)
        s = score_detection(
            ais_status=m.status,
            confidence=d.confidence,
            cfar_confirmed=d.cfar_confirmed,
            repeat_count=d.repeat_count,
            geolocation_quality=d.geolocation_quality,
            nearest_ais_distance_km=m.nearest_ais_distance_km,
        )
        batch.detections.append(
            Detection(
                detection_id=d.detection_id,
                latitude=d.latitude,
                longitude=d.longitude,
                confidence=d.confidence,
                bbox_pixels=d.bbox_pixels,
                estimated_length_m=d.estimated_length_m,
                cfar_confirmed=d.cfar_confirmed,
                repeat_count=d.repeat_count,
                geolocation_quality=d.geolocation_quality,
                evidence_id=d.evidence_id,
                ais_status=m.status,
                ais_source=m.ais_source,
                ais_data_provenance=m.ais_data_provenance,
                nearest_ais_distance_km=m.nearest_ais_distance_km,
                nearest_ais_timestamp_utc=_naive_utc(m.nearest_ais_timestamp_utc),
                risk_score=s.score,
                risk_reasons=s.reasons,
                review_label=s.review_label,
                risk_breakdown=s.breakdown,
            )
        )
    db.add(batch)
    try:
        db.commit()
    except IntegrityError:  # two identical requests at the same moment
        db.rollback()
        existing = db.get(Batch, payload.batch_id)
        if existing is not None and existing.payload_hash == body_hash:
            return _build_response(existing, replay=True)
        raise _conflict(payload.batch_id)

    response.status_code = 201
    return _build_response(batch, replay=False)

# ---------------------------------------------------------------------------
# Read endpoints
# ---------------------------------------------------------------------------
AisStatusFilter = Literal["AIS_MATCHED", "UNMATCHED_CANDIDATE", "AIS_DATA_UNAVAILABLE"]


def _apply(stmt, conditions):
    for condition in conditions:
        stmt = stmt.where(condition)
    return stmt


@router.get("/detections", response_model=DetectionListResponse)
def list_detections(
    batch_id: Optional[str] = None,
    ais_status: Optional[AisStatusFilter] = None,
    min_risk: Optional[int] = Query(default=None, ge=0, le=100),
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    conditions = []
    if batch_id is not None:
        conditions.append(Detection.batch_id == batch_id)
    if ais_status is not None:
        conditions.append(Detection.ais_status == ais_status)
    if min_risk is not None:
        conditions.append(Detection.risk_score >= min_risk)

    total = db.scalar(_apply(select(func.count()).select_from(Detection), conditions))
    stmt = (
        _apply(select(Detection).options(joinedload(Detection.batch)), conditions)
        .order_by(Detection.risk_score.desc(), Detection.id)
        .limit(limit)
        .offset(offset)
    )
    rows = db.scalars(stmt).all()
    return DetectionListResponse(
        detections=[_to_out(d.batch, d) for d in rows],
        returned=len(rows),
        total_matching=total or 0,
        limit=limit,
        offset=offset,
    )


@router.get("/detections/{detection_id}", response_model=DetectionOut)
def get_detection(
    detection_id: str,
    batch_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    stmt = (
        select(Detection)
        .options(joinedload(Detection.batch))
        .where(Detection.detection_id == detection_id)
    )
    if batch_id is not None:
        stmt = stmt.where(Detection.batch_id == batch_id)
    rows = db.scalars(stmt.order_by(Detection.id)).all()

    if not rows:
        raise ApiError(404, "DETECTION_NOT_FOUND", f"no detection with id '{detection_id}'")
    if len(rows) > 1:
        raise ApiError(
            409,
            "AMBIGUOUS_DETECTION_ID",
            f"detection_id '{detection_id}' exists in {len(rows)} batches; add ?batch_id=...",
        )
    return _to_out(rows[0].batch, rows[0])


@router.get("/metrics/summary", response_model=MetricsSummary, tags=["metrics"])
def metrics_summary(batch_id: Optional[str] = None, db: Session = Depends(get_db)):
    conditions = []
    if batch_id is not None:
        conditions.append(Detection.batch_id == batch_id)

    total = db.scalar(_apply(select(func.count()).select_from(Detection), conditions)) or 0

    by_status = {s: 0 for s in AIS_STATUSES}  # always report all three, even when 0
    status_rows = db.execute(
        _apply(select(Detection.ais_status, func.count()).group_by(Detection.ais_status), conditions)
    ).all()
    for status, n in status_rows:
        if status in by_status:
            by_status[status] = n

    high = db.scalar(
        _apply(
            select(func.count()).select_from(Detection).where(Detection.review_label == REVIEW_REQUIRED),
            conditions,
        )
    ) or 0

    provenance_rows = db.execute(
        _apply(
            select(Batch.data_provenance, func.count())
            .select_from(Detection)
            .join(Batch, Batch.batch_id == Detection.batch_id)
            .group_by(Batch.data_provenance),
            conditions,
        )
    ).all()

    batch_stmt = select(func.count()).select_from(Batch)
    if batch_id is not None:
        batch_stmt = batch_stmt.where(Batch.batch_id == batch_id)
    batch_count = db.scalar(batch_stmt) or 0

    return MetricsSummary(
        total_detections=total,
        by_ais_status=by_status,
        high_priority_count=high,
        review_threshold=REVIEW_THRESHOLD,
        batch_count=batch_count,
        scene_data_provenance={prov: n for prov, n in provenance_rows},
        batch_id=batch_id,
    )