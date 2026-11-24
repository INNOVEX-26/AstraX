from contextlib import asynccontextmanager
from app.api.ais import router as ais_router
from app.services.ais_store import init_ais_store

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.detections import router as detections_router
from app.api.evidence import router as evidence_router
from app.api.demo import router as demo_router
from app.config import API_VERSION, CORS_ORIGINS, SERVICE_NAME
from app.db import init_db
from app.errors import register_error_handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # creates the SQLite tables on startup if missing
    init_ais_store()
    yield


app = FastAPI(
    title="Maritime Surveillance Backend",
    version="1.0",
    description="Prototype API. Demo data is SYNTHETIC unless stated otherwise.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

register_error_handlers(app)
app.include_router(detections_router)
app.include_router(evidence_router)
app.include_router(demo_router)
app.include_router(ais_router)


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME, "api_version": API_VERSION}
