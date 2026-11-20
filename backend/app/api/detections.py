import hashlib
import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import ApiError
from app.models import Batch, Detection
from app.schemas import BulkResponse, DetectionBatch, DetectionOut
from app.services.ais_matcher import match_detection
from app.services.ais_store import AisStore, get_ais_store

from app.services.risk_scoring import score_detection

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