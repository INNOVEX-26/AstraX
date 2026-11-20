import os

API_VERSION = "v1"
SERVICE_NAME = "maritime-backend"

# Browser origins allowed to call this API (the Vite dev server).
_default_origins = ["http://127.0.0.1:5173", "http://localhost:5173"]
_extra = os.getenv("FRONTEND_ORIGIN")
CORS_ORIGINS = list(dict.fromkeys(_default_origins + ([_extra] if _extra else [])))

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./maritime.db")
MAX_DETECTIONS_PER_BATCH = int(os.getenv("MAX_DETECTIONS_PER_BATCH", "5000"))
