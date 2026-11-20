from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.detections import router as detections_router
from app.config import API_VERSION, CORS_ORIGINS, SERVICE_NAME
from app.db import init_db
from app.errors import register_error_handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # creates the SQLite tables on startup if missing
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


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME, "api_version": API_VERSION}