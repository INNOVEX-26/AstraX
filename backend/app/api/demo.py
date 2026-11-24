from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.errors import ApiError

router = APIRouter(prefix="/api/v1/demo", tags=["demo"])
PREVIEW_DIR = Path(__file__).resolve().parents[2] / "data" / "generated_demo" / "previews"


@router.get("/scenes/{scene_id}/preview")
def get_synthetic_scene_preview(scene_id: str):
    """Serve only a named generated demo preview, never an arbitrary filesystem path."""
    if not scene_id.startswith("GN-SYNTH-") or any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for char in scene_id):
        raise ApiError(404, "NOT_FOUND", "synthetic scene preview was not found")
    preview = PREVIEW_DIR / f"{scene_id}.png"
    if not preview.is_file():
        raise ApiError(404, "NOT_FOUND", "synthetic scene preview is unavailable; run the demo seeder first")
    return FileResponse(
        preview,
        media_type="image/png",
        filename=f"{scene_id}.png",
        headers={"X-Data-Provenance": "SYNTHETIC", "Cache-Control": "no-store"},
    )
