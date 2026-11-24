import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent  # the backend/ folder


def _path_from_env(name: str, default: str) -> Path:
    p = Path(os.getenv(name, default))
    return p if p.is_absolute() else BASE_DIR / p

API_VERSION = "v1"
SERVICE_NAME = "maritime-backend"
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()

# Browser origins allowed to call this API (the Vite dev server).
_default_origins = [] if APP_ENV == "production" else ["http://127.0.0.1:5173", "http://localhost:5173"]
_extra = os.getenv("FRONTEND_ORIGIN")
if APP_ENV == "production" and not _extra:
    raise RuntimeError("FRONTEND_ORIGIN must be set to the deployed frontend origin when APP_ENV=production")
CORS_ORIGINS = list(dict.fromkeys(_default_origins + ([_extra] if _extra else [])))

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./maritime.db")
MAX_DETECTIONS_PER_BATCH = int(os.getenv("MAX_DETECTIONS_PER_BATCH", "5000"))
AIS_CSV_PATH = _path_from_env("AIS_CSV_PATH", "data/sample_ais.csv")
AIS_COVERAGE_PATH = _path_from_env("AIS_COVERAGE_PATH", "data/sample_ais_coverage.json")
EVIDENCE_DIR = _path_from_env("ASTRAX_EVIDENCE_DIR", "var/evidence")
MAX_EVIDENCE_BYTES = int(os.getenv("MAX_EVIDENCE_BYTES", str(10 * 1024 * 1024)))
MAX_DETECTION_RESULTS = int(os.getenv("MAX_DETECTION_RESULTS", "5000"))

# Demo assumptions for AIS matching (documented in the README)
MATCH_RADIUS_KM = float(os.getenv("MATCH_RADIUS_KM", "5"))
MATCH_TIME_WINDOW_MIN = float(os.getenv("MATCH_TIME_WINDOW_MIN", "30"))
REVIEW_THRESHOLD = int(os.getenv("REVIEW_THRESHOLD", "50"))  # demo assumption
