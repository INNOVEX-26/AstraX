import asyncio
import copy
import json

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

import check_backend
from app.config import MAX_DETECTIONS_PER_BATCH, MAX_REQUEST_BYTES
from app.db import get_db
from app.errors import register_error_handlers
from app.main import app
from app.middleware import BodySizeLimitMiddleware

INGEST = "/api/v1/detections/bulk"
VITE_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]


def assert_error(r, status, code):
    assert r.status_code == status, r.text
    assert set(r.json()) == {"error"}
    assert r.json()["error"]["code"] == code
    return r.json()["error"]["message"]


# ---------------- body size limit ----------------
@pytest.fixture()
def mini():
    m = FastAPI()
    register_error_handlers(m)
    m.add_middleware(BodySizeLimitMiddleware, max_bytes=1000)

    @m.post("/echo")
    async def echo(request: Request):
        return {"bytes": len(await request.body())}

    return TestClient(m)


def test_small_body_passes(mini):
    assert mini.post("/echo", content=b"a" * 10).json() == {"bytes": 10}


def test_body_exactly_at_limit_passes(mini):
    assert mini.post("/echo", content=b"a" * 1000).json() == {"bytes": 1000}


def test_body_one_byte_over_limit_gets_413(mini):
    assert_error(mini.post("/echo", content=b"a" * 1001), 413, "PAYLOAD_TOO_LARGE")


def test_streamed_body_without_content_length_is_limited():
    async def inner(scope, receive, send):
        while True:
            message = await receive()
            if not message.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    wrapped = BodySizeLimitMiddleware(inner, max_bytes=10)
    chunks = [
        {"type": "http.request", "body": b"123456", "more_body": True},
        {"type": "http.request", "body": b"789012", "more_body": False},
    ]
    sent = []

    async def receive():
        return chunks.pop(0)

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": "/x", "headers": [], "extensions": {}}
    asyncio.run(wrapped(scope, receive, send))
    assert sent[0]["status"] == 413
    body = json.loads(b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body"))
    assert body["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_oversized_request_to_real_app_gets_413_with_cors_header(client):
    r = client.post(
        INGEST,
        content=b"x" * (MAX_REQUEST_BYTES + 1),
        headers={"content-type": "application/json", "origin": VITE_ORIGINS[0]},
    )
    assert_error(r, 413, "PAYLOAD_TOO_LARGE")
    assert r.headers["access-control-allow-origin"] == VITE_ORIGINS[0]


# ---------------- detection count limit ----------------
def many(batch, n):
    b = copy.deepcopy(batch)
    template = b["detections"][0]
    b["detections"] = [{**template, "detection_id": f"D-{i:05d}"} for i in range(n)]
    return b


def test_batch_over_detection_limit_is_rejected(client, batch):
    r = client.post(INGEST, json=many(batch, MAX_DETECTIONS_PER_BATCH + 1))
    assert "detections" in assert_error(r, 422, "VALIDATION_ERROR")


def test_batch_at_detection_limit_is_accepted(client, batch):
    r = client.post(INGEST, json=many(batch, MAX_DETECTIONS_PER_BATCH))
    assert r.status_code == 201
    assert r.json()["detection_count"] == MAX_DETECTIONS_PER_BATCH


# ---------------- evidence_id: nullable, never a path ----------------
def post_evidence(client, batch, value=..., omit=False):
    if omit:
        batch["detections"][0].pop("evidence_id", None)
    else:
        batch["detections"][0]["evidence_id"] = value
    return client.post(INGEST, json=batch)


def test_null_evidence_id_is_accepted_and_returned_as_null(client, batch):
    r = post_evidence(client, batch, None)
    assert r.status_code == 201
    assert r.json()["detections"][0]["evidence_id"] is None


def test_omitted_evidence_id_is_accepted(client, batch):
    r = post_evidence(client, batch, omit=True)
    assert r.status_code == 201
    assert r.json()["detections"][0]["evidence_id"] is None


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_evidence_id_becomes_null(client, batch, blank):
    r = post_evidence(client, batch, blank)
    assert r.status_code == 201
    assert r.json()["detections"][0]["evidence_id"] is None


def test_plain_evidence_id_is_kept(client, batch):
    r = post_evidence(client, batch, "crop_SYNTH-SHIP-001.png")
    assert r.status_code == 201
    assert r.json()["detections"][0]["evidence_id"] == "crop_SYNTH-SHIP-001.png"


@pytest.mark.parametrize(
    "bad",
    [
        "/etc/passwd", "C:\\temp\\crop.png", "..", "../crop.png", "a/b.png", "a\\b.png",
        "file:///x.png", "crop 1.png", "~root", "%2e%2e%2fx", ".hidden", "x" * 201,
    ],
)
def test_paths_and_odd_evidence_ids_are_rejected(client, batch, bad):
    assert_error(post_evidence(client, batch, bad), 422, "VALIDATION_ERROR")


def test_non_string_evidence_id_is_rejected(client, batch):
    assert_error(post_evidence(client, batch, 123), 422, "VALIDATION_ERROR")


def test_no_evidence_url_or_path_is_ever_returned(client, batch):
    d = post_evidence(client, batch, "crop_001.png").json()["detections"][0]
    assert "evidence_url" not in d
    assert "/" not in d["evidence_id"] and "\\" not in d["evidence_id"]


# ---------------- clean 500 ----------------
def test_unexpected_error_returns_clean_500_without_details():
    def broken():
        raise RuntimeError("secret internal detail /home/user/maritime.db")

    app.dependency_overrides[get_db] = broken
    try:
        r = TestClient(app, raise_server_exceptions=False).get("/api/v1/detections")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 500
    assert r.json() == {"error": {"code": "INTERNAL_ERROR", "message": "Internal server error"}}
    assert "secret" not in r.text and "Traceback" not in r.text


# ---------------- docs and CORS ----------------
def test_docs_and_openapi_list_all_required_routes(client):
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    for p in check_backend.REQUIRED_PATHS:
        assert p in paths


@pytest.mark.parametrize("origin", VITE_ORIGINS)
def test_cors_preflight_for_json_post_from_frontend(client, origin):
    r = client.options(
        INGEST,
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize("path", ["/api/v1/detections", "/api/v1/metrics/summary", "/api/v1/ais/status"])
def test_cors_header_on_read_routes(client, path):
    r = client.get(path, headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


# ---------------- check script ----------------
def test_check_script_reports_failure_when_server_is_down(capsys):
    assert check_backend.main(["--url", "http://127.0.0.1:9"]) == 1
    assert "cannot reach" in capsys.readouterr().out