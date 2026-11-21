from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.ais import router as ais_router
from app.api.detections import router as detections_router
from app.config import API_VERSION, CORS_ORIGINS, MAX_REQUEST_BYTES, SERVICE_NAME
from app.db import init_db
from app.errors import register_error_handlers
from app.middleware import BodySizeLimitMiddleware
from app.services.ais_store import init_ais_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # creates the SQLite tables on startup if missing
    init_ais_store()  # loads AIS CSV + coverage once
    yield


app = FastAPI(
    title="Maritime Surveillance Backend",
    version="1.0",
    description="Prototype API. Demo data is SYNTHETIC unless stated otherwise.",
    lifespan=lifespan,
)

# Middleware added LAST is the OUTERMOST. CORS must be outermost so that even
# a 413 response carries CORS headers and a browser client can read it.
app.add_middleware(BodySizeLimitMiddleware, max_bytes=MAX_REQUEST_BYTES)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

register_error_handlers(app)
app.include_router(detections_router)
app.include_router(ais_router)


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME, "api_version": API_VERSION}