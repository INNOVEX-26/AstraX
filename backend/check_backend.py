#!/usr/bin/env python3
"""
Pre-flight check for the maritime backend (standard library only).

  python check_backend.py                          # health, docs, AIS data, CORS
  python check_backend.py --post batch.json        # ...and POST a batch, show results
  python check_backend.py --url http://192.168.1.20:8000
  python check_backend.py --origin http://localhost:5174   # also test this frontend origin

Exit code 0 = all checks passed, 1 = something failed.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_URL = os.environ.get("MARITIME_BACKEND_URL", "http://127.0.0.1:8000")
FRONTEND_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]
REQUIRED_PATHS = [
    "/api/v1/health",
    "/api/v1/detections/bulk",
    "/api/v1/detections",
    "/api/v1/detections/{detection_id}",
    "/api/v1/metrics/summary",
]


def call(method, url, body=None, headers=None, timeout=10.0):
    """Returns (status, response_headers, parsed_json_or_None, raw_text)."""
    hdrs = {"Accept": "application/json"}
    hdrs.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status, resp_headers, raw = resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as exc:
        status, resp_headers, raw = exc.code, exc.headers, exc.read()
    text = raw.decode("utf-8", "replace")
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = None
    return status, resp_headers, parsed, text


class Report:
    def __init__(self):
        self.failures = 0

    def ok(self, msg):
        print(f"  PASS  {msg}")

    def warn(self, msg):
        print(f"  WARN  {msg}")

    def fail(self, msg):
        self.failures += 1
        print(f"  FAIL  {msg}")


def check_health(base, r):
    status, _, body, text = call("GET", base + "/api/v1/health")
    expected = {"status": "ok", "service": "maritime-backend", "api_version": "v1"}
    if status == 200 and body == expected:
        r.ok("health: " + json.dumps(body))
    else:
        r.fail(f"health: HTTP {status}, body {text[:200]!r}")


def check_docs(base, r):
    status, _, _, _ = call("GET", base + "/docs")
    if status == 200:
        r.ok("/docs is reachable")
    else:
        r.fail(f"/docs: HTTP {status}")
    status, _, spec, _ = call("GET", base + "/openapi.json")
    paths = (spec or {}).get("paths", {}) if status == 200 else {}
    missing = [p for p in REQUIRED_PATHS if p not in paths]
    if status == 200 and not missing:
        r.ok("/openapi.json lists all required routes")
    else:
        r.fail(f"/openapi.json: HTTP {status}, missing routes: {missing}")


def check_ais(base, r):
    status, _, body, _ = call("GET", base + "/api/v1/ais/status")
    if status == 404:
        r.warn("ais/status route not available on this backend version")
        return
    if status != 200 or not isinstance(body, dict):
        r.fail(f"ais/status: HTTP {status}")
        return
    n = body.get("ais_records_loaded", 0)
    if n > 0 and body.get("coverage_declared"):
        r.ok(
            f"AIS data loaded: {n} records, provenance={body.get('data_provenance')}, "
            f"source={body.get('source_name')}, skipped rows={body.get('csv_rows_skipped')}"
        )
    else:
        r.warn("no usable AIS data or no declared coverage: every detection will be AIS_DATA_UNAVAILABLE")
    for w in body.get("warnings", []):
        r.warn(w)


def check_cors(base, origins, r):
    for origin in origins:
        status, headers, _, _ = call("GET", base + "/api/v1/health", headers={"Origin": origin})
        allowed = headers.get("Access-Control-Allow-Origin")
        if status == 200 and allowed == origin:
            r.ok(f"CORS allows {origin}")
        else:
            r.fail(
                f"CORS does NOT allow {origin} (got {allowed!r}). "
                f"Start the backend with FRONTEND_ORIGIN={origin}"
            )


def post_batch(base, path, r):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            payload = json.load(fh)
    except (OSError, ValueError) as exc:
        r.fail(f"cannot read {path}: {exc}")
        return
    status, _, body, text = call("POST", base + "/api/v1/detections/bulk", body=payload, timeout=60)
    if status not in (200, 201) or not isinstance(body, dict):
        r.fail(f"POST bulk: HTTP {status}: {text[:300]}")
        return
    kind = "replay of an existing batch" if body.get("idempotent_replay") else "new batch stored"
    r.ok(
        f"POST bulk: HTTP {status} ({kind}), batch_id={body.get('batch_id')}, "
        f"{body.get('detection_count')} detections"
    )
    for d in body.get("detections", []):
        print(
            f"          {str(d.get('detection_id')):<24} {str(d.get('ais_status')):<22} "
            f"risk={d.get('risk_score')} {d.get('review_label')}"
        )


def main(argv=None):
    p = argparse.ArgumentParser(description="Pre-flight check for the maritime backend.")
    p.add_argument("--url", default=DEFAULT_URL, help="backend base URL")
    p.add_argument("--origin", action="append", default=[], help="extra frontend origin to test CORS for")
    p.add_argument("--post", metavar="FILE", help="also POST this batch JSON file (it is stored!)")
    args = p.parse_args(argv)

    base = args.url.rstrip("/")
    print(f"Checking {base}")
    report = Report()
    try:
        check_health(base, report)
        check_docs(base, report)
        check_ais(base, report)
        check_cors(base, FRONTEND_ORIGINS + args.origin, report)
        if args.post:
            post_batch(base, args.post, report)
    except (urllib.error.URLError, OSError) as exc:
        print(f"  FAIL  cannot reach {base}: {exc}")
        print("        Is the backend running?  uvicorn app.main:app --host 127.0.0.1 --port 8000")
        return 1

    print()
    if report.failures:
        print(f"{report.failures} CHECK(S) FAILED")
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())