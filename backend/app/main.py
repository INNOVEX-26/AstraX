from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import API_VERSION, CORS_ORIGINS, SERVICE_NAME

app = FastAPI(
    title="Maritime Surveillance Backend",
    version="1.0",
    description="Prototype API. Demo data is SYNTHETIC unless stated otherwise.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME, "api_version": API_VERSION}