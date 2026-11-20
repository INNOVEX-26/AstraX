import hashlib
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import EVIDENCE_DIR, MAX_EVIDENCE_BYTES
from app.db import get_db
from app.errors import ApiError
from app.models import Evidence

router = APIRouter(prefix="/api/v1/evidence", tags=["evidence"])
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ID_RE = re.compile(r"^[a-f0-9]{32}$")


def _get_evidence(db: Session, evidence_id: str) -> Evidence:
    if not ID_RE.fullmatch(evidence_id):
        raise ApiError(404, "NOT_FOUND", "evidence was not found")
    item = db.get(Evidence, evidence_id)
    if item is None:
        raise ApiError(404, "NOT_FOUND", "evidence was not found")
    if Path(item.storage_name).name != item.storage_name or not re.fullmatch(r"[a-f0-9]{32}\.png", item.storage_name):
        raise ApiError(500, "EVIDENCE_STORAGE_ERROR", "stored evidence reference is invalid")
    return item


def _metadata(item: Evidence) -> dict:
    return {
        "evidence_id": item.evidence_id,
        "detection_id": item.detection_id,
        "source_scene_id": item.source_scene_id,
        "data_provenance": item.data_provenance,
        "content_type": item.content_type,
        "byte_size": item.byte_size,
        "sha256": item.sha256,
        "created_at_utc": item.created_at_utc.replace(tzinfo=timezone.utc),
        "content_url": f"/api/v1/evidence/{item.evidence_id}/content",
    }


@router.post("")
async def upload_evidence(
    detection_id: str = Form(min_length=1, max_length=200),
    source_scene_id: str = Form(min_length=1, max_length=200),
    data_provenance: str = Form(pattern="^(REAL|SYNTHETIC|UNKNOWN)$"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    if file.content_type != "image/png":
        raise ApiError(415, "UNSUPPORTED_EVIDENCE_TYPE", "only PNG evidence images are supported")
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence_id = uuid4().hex
    storage_name = f"{evidence_id}.png"
    destination = EVIDENCE_DIR / storage_name
    temp_path = None
    digest = hashlib.sha256()
    size = 0
    try:
        with tempfile.NamedTemporaryFile(prefix=".upload-", suffix=".tmp", dir=EVIDENCE_DIR, delete=False) as output:
            temp_path = Path(output.name)
            first = True
            while chunk := await file.read(64 * 1024):
                size += len(chunk)
                if size > MAX_EVIDENCE_BYTES:
                    raise ApiError(413, "EVIDENCE_TOO_LARGE", f"evidence exceeds the {MAX_EVIDENCE_BYTES}-byte limit")
                if first:
                    first = False
                    if not chunk.startswith(PNG_SIGNATURE):
                        raise ApiError(415, "INVALID_EVIDENCE_FILE", "file signature does not match PNG")
                digest.update(chunk)
                output.write(chunk)
        if size == 0:
            raise ApiError(415, "INVALID_EVIDENCE_FILE", "evidence file is empty")
        checksum = digest.hexdigest()
        prior = db.scalar(select(Evidence).where(
            Evidence.detection_id == detection_id,
            Evidence.source_scene_id == source_scene_id,
            Evidence.data_provenance == data_provenance,
            Evidence.sha256 == checksum,
        ))
        if prior is not None:
            return _metadata(prior)
        os.replace(temp_path, destination)
        item = Evidence(
            evidence_id=evidence_id,
            detection_id=detection_id,
            source_scene_id=source_scene_id,
            data_provenance=data_provenance,
            storage_name=storage_name,
            content_type="image/png",
            byte_size=size,
            sha256=checksum,
            created_at_utc=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(item)
        db.commit()
        return _metadata(item)
    except Exception:
        db.rollback()
        destination.unlink(missing_ok=True)
        raise
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        await file.close()


@router.get("/{evidence_id}")
def get_evidence(evidence_id: str, db: Session = Depends(get_db)):
    return _metadata(_get_evidence(db, evidence_id))


@router.get("/{evidence_id}/content")
def get_evidence_content(evidence_id: str, db: Session = Depends(get_db)):
    item = _get_evidence(db, evidence_id)
    path = EVIDENCE_DIR / item.storage_name
    if not path.is_file():
        raise ApiError(404, "EVIDENCE_CONTENT_NOT_FOUND", "evidence content is unavailable")
    return FileResponse(
        path,
        media_type="image/png",
        filename=f"{evidence_id}.png",
        headers={"X-Evidence-ID": item.evidence_id, "X-Data-Provenance": item.data_provenance, "Cache-Control": "no-store"},
    )
