import hashlib
import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.config import MAX_DETECTIONS_PER_BATCH, MAX_DETECTION_RESULTS, REVIEW_THRESHOLD
from app.db import get_db
from app.errors import ApiError
from app.models import Batch, Detection, Evidence
from app.schemas import BulkResponse, DetectionBatch, DetectionCollection, DetectionOut, SummaryOut
from app.services.ais_matcher import AIS_DATA_UNAVAILABLE, match_detection
from app.services.ais_store import AisStore, get_ais_store
from app.services.risk_scoring import REVIEW_REQUIRED, score_detection

router = APIRouter(prefix="/api/v1", tags=["detections"])


def _payload_hash(payload: DetectionBatch) -> str:
    canonical = json.dumps(payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    return dt.replace(tzinfo=timezone.utc) if dt else None  # DB stores naive UTC


def _naive_utc(dt: Optional[datetime]) -> Optional[datetime]:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt else None


def _evidence_metadata(db: Session, evidence_id: Optional[str]):
    if not evidence_id:
        return None
    evidence = db.get(Evidence, evidence_id)
    if evidence is None:
        return None
    return {
        "evidence_id": evidence.evidence_id,
        "content_type": evidence.content_type,
        "byte_size": evidence.byte_size,
        "created_at_utc": _utc(evidence.created_at_utc),
        "content_url": f"/api/v1/evidence/{evidence.evidence_id}/content",
        "data_provenance": evidence.data_provenance,
    }


def _to_out(batch: Batch, d: Detection) -> DetectionOut:
    return DetectionOut(
        detection_id=d.detection_id,
        source_detection_id=d.source_detection_id,
        batch_id=batch.batch_id,
        scene_id=batch.scene_id,
        acquisition_time_utc=_utc(batch.acquisition_time_utc),
        scene_data_provenance=batch.data_provenance,
        latitude=d.latitude,
        longitude=d.longitude,
        confidence=d.confidence,
        detector=batch.detector_name,
        detector_version=batch.detector_version,
        detector_model_name=batch.detector_model_name,
        estimated_length_m=d.estimated_length_m,
        evidence_id=d.evidence_id,
        cfar_confirmed=d.cfar_confirmed,
        repeat_count=d.repeat_count,
        geolocation_quality=d.geolocation_quality,
        bbox_pixels=d.bbox_pixels,
        polarization=d.polarization,
        coastal_classification=d.coastal_classification,
        shoreline_distance_m=d.shoreline_distance_m,
        candidate_review_priority_score=d.candidate_review_priority_score,
        candidate_review_priority=d.candidate_review_priority,
        candidate_review_breakdown=d.candidate_review_breakdown,
        candidate_review_reasons=d.candidate_review_reasons or [],
        review_state=d.review_state,
        ais_status=d.ais_status,
        ais_status_reason=d.ais_status_reason,
        ais_source=d.ais_source,
        ais_data_provenance=d.ais_data_provenance,
        ais_candidate_count=d.ais_candidate_count,
        nearest_ais_mmsi=d.nearest_ais_mmsi,
        ais_interpolation_applied=bool(d.ais_interpolation_applied),
        ais_interpolation_uncertainty_km=d.ais_interpolation_uncertainty_km,
        nearest_ais_distance_km=d.nearest_ais_distance_km,
        nearest_ais_timestamp_utc=_utc(d.nearest_ais_timestamp_utc),
        risk_score=d.risk_score,
        review_priority_score=d.risk_score,
        risk_reasons=d.risk_reasons or [],
        review_label=d.review_label,
        risk_breakdown=d.risk_breakdown,
        review_priority_breakdown=d.risk_breakdown,
    )


def _detection_detail(batch: Batch, d: Detection, db: Session) -> dict:
    out = _to_out(batch, d).model_dump(mode="json")
    out["scene"] = {
        "scene_id": batch.scene_id,
        "platform": batch.platform,
        "product_type": batch.product_type,
        "acquisition_time_utc": _utc(batch.acquisition_time_utc),
        "data_provenance": batch.data_provenance,
        "crs": batch.crs,
        "footprint_bbox": batch.footprint_bbox,
    }
    out["detector_info"] = {
        "name": batch.detector_name,
        "version": batch.detector_version,
        "model_name": batch.detector_model_name,
    }
    out["review_explanation"] = {
        "score": d.risk_score,
        "label": d.review_label,
        "components": d.risk_breakdown,
        "reasons": d.risk_reasons or [],
        "interpretation": "Review-priority heuristic; not a probability of illegal activity.",
    }
    out["candidate_review_explanation"] = {
        "score": d.candidate_review_priority_score,
        "priority": d.candidate_review_priority,
        "components": d.candidate_review_breakdown,
        "reasons": d.candidate_review_reasons or [],
        "state": d.review_state,
        "interpretation": "Imported candidate review aid; pending human assessment, not target identity.",
    }
    out["evidence"] = _evidence_metadata(db, d.evidence_id)
    return out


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
    return ApiError(409, "BATCH_CONFLICT", f"batch_id '{batch_id}' already exists with different content; use a new batch_id")


@router.post("/detections/bulk", response_model=BulkResponse)
def ingest_bulk(
    payload: DetectionBatch,
    response: Response,
    db: Session = Depends(get_db),
    ais_store: AisStore = Depends(get_ais_store),
):
    if len(payload.detections) > MAX_DETECTIONS_PER_BATCH:
        raise ApiError(413, "BATCH_TOO_LARGE", "detection batch exceeds the configured maximum")
    body_hash = _payload_hash(payload)
    existing = db.get(Batch, payload.batch_id)
    if existing is not None:
        if existing.payload_hash != body_hash:
            raise _conflict(payload.batch_id)
        return _build_response(existing, replay=True)

    if payload.detections:
        incoming_ids = [d.detection_id for d in payload.detections]
        existing_id = db.scalar(select(Detection.detection_id).where(Detection.detection_id.in_(incoming_ids)).limit(1))
        if existing_id:
            raise ApiError(409, "DETECTION_ID_CONFLICT", f"detection_id '{existing_id}' already exists; submit a globally unique ID")

    scene, det = payload.scene, payload.detector
    batch = Batch(
        batch_id=payload.batch_id,
        schema_version=payload.schema_version,
        scene_id=scene.scene_id,
        platform=scene.platform,
        product_type=scene.product_type,
        acquisition_time_utc=_naive_utc(scene.acquisition_time_utc),
        data_provenance=scene.data_provenance,
        crs=scene.crs,
        footprint_bbox=scene.footprint_bbox.model_dump() if scene.footprint_bbox else None,
        detector_name=det.name,
        detector_version=det.version,
        detector_model_name=det.model_name,
        payload_hash=body_hash,
        received_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    for item in payload.detections:
        evidence = db.get(Evidence, item.evidence_id) if item.evidence_id else None
        if item.evidence_id and (
            evidence is None
            or evidence.detection_id != item.detection_id
            or evidence.source_scene_id != scene.scene_id
            or evidence.data_provenance != scene.data_provenance
        ):
            raise ApiError(422, "EVIDENCE_NOT_FOUND", f"evidence_id for detection '{item.detection_id}' is missing or does not match this scene")
        match = match_detection(item.latitude, item.longitude, scene.acquisition_time_utc, ais_store)
        score = score_detection(
            ais_status=match.status,
            confidence=item.confidence,
            cfar_confirmed=False,
            independent_corroboration=False,
            repeat_count=item.repeat_count,
            geolocation_quality=item.geolocation_quality,
            nearest_ais_distance_km=match.nearest_ais_distance_km,
        )
        batch.detections.append(Detection(
            detection_id=item.detection_id,
            source_detection_id=item.source_detection_id,
            latitude=item.latitude,
            longitude=item.longitude,
            confidence=item.confidence,
            bbox_pixels=item.bbox_pixels,
            estimated_length_m=item.estimated_length_m,
            cfar_confirmed=False,
            repeat_count=item.repeat_count,
            geolocation_quality=item.geolocation_quality,
            evidence_id=item.evidence_id,
            ais_status=match.status,
            ais_status_reason=match.reason,
            ais_source=match.ais_source,
            ais_data_provenance=match.ais_data_provenance,
            ais_candidate_count=match.candidate_count,
            nearest_ais_mmsi=match.nearest_ais_mmsi,
            ais_interpolation_applied=match.interpolation_applied,
            ais_interpolation_uncertainty_km=match.interpolation_uncertainty_km,
            nearest_ais_distance_km=match.nearest_ais_distance_km,
            nearest_ais_timestamp_utc=_naive_utc(match.nearest_ais_timestamp_utc),
            risk_score=score.score,
            risk_reasons=score.reasons,
            review_label=score.review_label,
            risk_breakdown=score.breakdown,
            polarization=item.polarization,
            coastal_classification=item.coastal_classification,
            shoreline_distance_m=item.shoreline_distance_m,
            candidate_review_priority_score=item.review_priority_score,
            candidate_review_priority=item.review_priority,
            candidate_review_breakdown=item.review_priority_breakdown,
            candidate_review_reasons=item.review_reasons,
            review_state="PENDING_REVIEW",
        ))
    db.add(batch)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.get(Batch, payload.batch_id)
        if existing is not None and existing.payload_hash == body_hash:
            return _build_response(existing, replay=True)
        raise _conflict(payload.batch_id)
    response.status_code = 201
    return _build_response(batch, replay=False)


@router.get("/detections", response_model=DetectionCollection)
def list_detections(
    batch_id: Optional[str] = None,
    ais_status: Optional[str] = None,
    polarization: Optional[str] = Query(default=None, pattern="^(VV|VH)$"),
    coastal_classification: Optional[str] = Query(default=None, pattern="^(LAND|SHORELINE_ZONE|OPEN_WATER|UNCLASSIFIED|OUTSIDE_RASTER)$"),
    review_state: Optional[str] = Query(default=None, pattern="^PENDING_REVIEW$"),
    data_provenance: Optional[str] = Query(default=None, pattern="^(REAL|SYNTHETIC|UNKNOWN)$"),
    min_risk: Optional[int] = Query(default=None, ge=0, le=100, deprecated=True),
    min_review_priority_score: Optional[int] = Query(default=None, ge=0, le=100),
    limit: int = Query(default=100, ge=1, le=MAX_DETECTION_RESULTS),
    db: Session = Depends(get_db),
):
    if min_risk is not None and min_review_priority_score is not None:
        raise ApiError(422, "INVALID_FILTER", "use either min_risk or min_review_priority_score, not both")
    threshold = min_review_priority_score if min_review_priority_score is not None else min_risk
    stmt = select(Detection, Batch).join(Batch).order_by(Detection.id.desc())
    if batch_id:
        stmt = stmt.where(Detection.batch_id == batch_id)
    if ais_status:
        stmt = stmt.where(Detection.ais_status == ais_status)
    if polarization:
        stmt = stmt.where(Detection.polarization == polarization)
    if coastal_classification:
        stmt = stmt.where(Detection.coastal_classification == coastal_classification)
    if review_state:
        stmt = stmt.where(Detection.review_state == review_state)
    if data_provenance:
        stmt = stmt.where(Batch.data_provenance == data_provenance)
    if threshold is not None:
        stmt = stmt.where(Detection.risk_score >= threshold)
    rows = db.execute(stmt.limit(limit + 1)).all()
    truncated = len(rows) > limit
    rows = rows[:limit]
    return DetectionCollection(
        detections=[_to_out(batch, detection) for detection, batch in rows],
        count=len(rows), limit=limit, truncated=truncated,
    )


@router.get("/detections/{detection_id}")
def get_detection(detection_id: str, db: Session = Depends(get_db)):
    row = db.execute(
        select(Detection, Batch).join(Batch).where(Detection.detection_id == detection_id)
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", f"detection '{detection_id}' was not found")
    detection, batch = row
    return _detection_detail(batch, detection, db)


@router.get("/metrics/summary", response_model=SummaryOut)
def metrics_summary(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Detection)) or 0
    rows = db.execute(select(
        Detection.ais_status, Detection.review_label, Detection.risk_score, Detection.confidence,
        Detection.review_state, Detection.candidate_review_priority, Detection.candidate_review_priority_score,
    )).all()
    status_counts = {"AIS_MATCHED": 0, "UNMATCHED_CANDIDATE": 0, AIS_DATA_UNAVAILABLE: 0}
    review_required = 0
    distribution = {"0-24": 0, "25-49": 0, "50-74": 0, "75-100": 0, "unknown": 0}
    confidences = []
    review_scores = []
    candidate_review_scores = []
    candidate_priority_counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0}
    pending_review_count = 0
    for status, label, score, confidence, review_state, candidate_priority, candidate_score in rows:
        if status in status_counts:
            status_counts[status] += 1
        if label == REVIEW_REQUIRED:
            review_required += 1
        if score is None:
            distribution["unknown"] += 1
        elif score < 25:
            distribution["0-24"] += 1
        elif score < 50:
            distribution["25-49"] += 1
        elif score < 75:
            distribution["50-74"] += 1
        else:
            distribution["75-100"] += 1
        if confidence is not None:
            confidences.append(confidence)
        if score is not None:
            review_scores.append(score)
        if review_state == "PENDING_REVIEW":
            pending_review_count += 1
        candidate_priority_counts[candidate_priority if candidate_priority in {"HIGH", "MEDIUM", "LOW"} else "UNKNOWN"] += 1
        if candidate_score is not None:
            candidate_review_scores.append(candidate_score)
    provenance_rows = db.execute(
        select(Batch.data_provenance, func.count(Detection.id))
        .join(Detection, Detection.batch_id == Batch.batch_id).group_by(Batch.data_provenance)
    ).all()
    provenance_counts = {"REAL": 0, "SYNTHETIC": 0, "UNKNOWN": 0}
    for provenance, count in provenance_rows:
        provenance_counts[provenance if provenance in provenance_counts else "UNKNOWN"] += count
    return SummaryOut(
        total_detections=total,
        ais_matched_count=status_counts["AIS_MATCHED"],
        unmatched_candidate_count=status_counts["UNMATCHED_CANDIDATE"],
        ais_unavailable_count=status_counts[AIS_DATA_UNAVAILABLE],
        review_required_count=review_required,
        pending_review_count=pending_review_count,
        average_detector_confidence=(sum(confidences) / len(confidences) if confidences else None),
        average_review_priority_score=(sum(review_scores) / len(review_scores) if review_scores else None),
        average_candidate_review_priority_score=(sum(candidate_review_scores) / len(candidate_review_scores) if candidate_review_scores else None),
        review_priority_distribution=distribution,
        candidate_review_priority_distribution=candidate_priority_counts,
        observations_by_provenance=provenance_counts,
    )
