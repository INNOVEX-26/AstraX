from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from person1_app import catalogue


class FakeResponse:
    def __init__(self, body: bytes, headers: dict[str, str] | None = None):
        self._stream = io.BytesIO(body)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._stream.close()

    def read(self, size: int = -1):
        return self._stream.read(size)


def make_product(product_id: str = "11111111-1111-4111-8111-111111111111") -> dict:
    return {
        "Id": product_id,
        "Name": "S1A_IW_GRDH_1SDV_20261101T001122_20261101T001147_000000_000000_0000.SAFE",
        "ContentLength": 123456,
        "Online": True,
        "ContentDate": {"Start": "2026-11-01T00:11:22.000Z", "End": "2026-11-01T00:11:47.000Z"},
        "GeoFootprint": {"type": "Polygon", "coordinates": [[[80, 13], [81, 13], [81, 14], [80, 14], [80, 13]]]},
        "Attributes": [
            {"Name": "productType", "Value": "IW_GRDH_1S"},
            {"Name": "polarisation", "Value": "DV"},
        ],
    }


def zip_with_manifest() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("S1A_TEST.SAFE/manifest.safe", "<xfdu/>\n")
        archive.writestr("S1A_TEST.SAFE/annotation/test.xml", "<annotation/>\n")
    return buffer.getvalue()


def test_search_scenes_builds_expected_filter_and_normalizes_product():
    captured = {}

    def fake_open(request, timeout=0):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        return FakeResponse(json.dumps({"value": [make_product()]}).encode())

    report = catalogue.search_scenes(
        (80.0, 13.488, 80.512, 14.0), "2026-11-01", "2026-11-20",
        limit=10, opener=fake_open,
    )
    query = parse_qs(urlparse(captured["url"]).query)
    filter_text = query["$filter"][0]
    assert "Collection/Name eq 'SENTINEL-1'" in filter_text
    assert "productType" in filter_text and "IW_GRDH_1S" in filter_text
    assert "POLYGON((80.0 13.488,80.512 13.488,80.512 14.0,80.0 14.0,80.0 13.488))" in filter_text
    assert "ContentDate/Start ge 2026-11-01T00:00:00.000Z" in filter_text
    assert "ContentDate/Start lt 2026-11-20T00:00:00.000Z" in filter_text
    assert report["result_count"] == 1
    assert report["products"][0]["product_type"] == "IW_GRDH_1S"
    assert report["products"][0]["polarisation"] == "DV"
    assert report["products"][0]["acquisition_start"].startswith("2026-11-01")


def test_search_scenes_follows_pagination_until_limit():
    calls = []
    product_a = make_product("11111111-1111-4111-8111-111111111111")
    product_b = make_product("22222222-2222-4222-8222-222222222222")

    def fake_open(request, timeout=0):
        calls.append(request.full_url)
        if len(calls) == 1:
            body = {"value": [product_a], "@OData.nextLink": "https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$skip=1"}
        else:
            body = {"value": [product_b]}
        return FakeResponse(json.dumps(body).encode())

    report = catalogue.search_scenes((80, 13, 81, 14), "2026-11-01", "2026-11-02", limit=2, opener=fake_open)
    assert len(calls) == 2
    assert report["pages_read"] == 2
    assert [item["id"] for item in report["products"]] == [product_a["Id"], product_b["Id"]]


def test_search_single_page_and_empty_page_with_next_link():
    product = {"Id": "one", "Name": "one"}
    calls = []
    def opener(request, timeout):
        calls.append(request.full_url)
        body = {"value": [product]} if len(calls) == 1 else {"value": [], "@odata.nextLink": "?page=3"}
        return _JsonResponse(body)
    report = catalogue.search_scenes((80,13,81,14), "2026-11-01", "2026-11-02", limit=1, opener=opener)
    assert report["result_count"] == report["pages_read"] == 1


class _JsonResponse:
    def __init__(self, body): self.body = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self): return self.body


@pytest.mark.parametrize("link", [
    "https://evil.example/odata/v1/Products", "http://catalogue.dataspace.copernicus.eu/odata/v1/Products",
])
def test_search_rejects_unsafe_next_link(link):
    def opener(request, timeout): return _JsonResponse({"value": [], "@OData.nextLink": link})
    with pytest.raises(RuntimeError, match="unexpected scheme or host"):
        catalogue.search_scenes((80,13,81,14), "2026-11-01", "2026-11-02", opener=opener)


def test_search_rejects_repeated_next_link():
    link = catalogue.CATALOGUE_PRODUCTS_URL + "?page=2"
    def opener(request, timeout): return _JsonResponse({"value": [], "@OData.nextLink": link})
    with pytest.raises(RuntimeError, match="repeated"):
        catalogue.search_scenes((80,13,81,14), "2026-11-01", "2026-11-02", opener=opener)


def test_search_enforces_maximum_pages(monkeypatch):
    monkeypatch.setattr(catalogue, "MAX_CATALOGUE_PAGES", 2)
    count = 0
    def opener(request, timeout):
        nonlocal count
        count += 1
        return _JsonResponse({"value": [], "@OData.nextLink": f"?page={count + 1}"})
    with pytest.raises(RuntimeError, match="page safety limit"):
        catalogue.search_scenes((80,13,81,14), "2026-11-01", "2026-11-02", opener=opener)


@pytest.mark.parametrize(
    "bbox,start,end",
    [
        ((181, 0, 182, 1), "2026-11-01", "2026-11-02"),
        ((80, 14, 81, 13), "2026-11-01", "2026-11-02"),
        ((80, 13, 81, 14), "2026/11/01", "2026-11-02"),
        ((80, 13, 81, 14), "2026-11-02", "2026-11-02"),
    ],
)
def test_search_rejects_invalid_aoi_or_dates(bbox, start, end):
    with pytest.raises(ValueError):
        catalogue.search_scenes(bbox, start, end, opener=lambda *a, **k: pytest.fail("network should not be called"))


def test_authenticate_cdse_posts_form_and_returns_token():
    captured = {}

    def fake_open(request, timeout=0):
        captured["data"] = request.data.decode()
        captured["url"] = request.full_url
        return FakeResponse(b'{"access_token":"token-value","expires_in":600}')

    token = catalogue.authenticate_cdse("person@example.com", "secret-pass", opener=fake_open)
    assert token == "token-value"
    assert "grant_type=password" in captured["data"]
    assert "username=person%40example.com" in captured["data"]
    assert "password=secret-pass" in captured["data"]
    assert "client_id=cdse-public" in captured["data"]
    assert captured["url"] == catalogue.TOKEN_URL


def test_download_scene_streams_and_verifies_zip(tmp_path: Path):
    payload = zip_with_manifest()
    captured = {}

    def fake_open(request, timeout=0):
        captured["url"] = request.full_url
        captured["auth"] = request.get_header("Authorization")
        return FakeResponse(payload)

    output = tmp_path / "scene.zip"
    result = catalogue.download_scene(
        "11111111-1111-4111-8111-111111111111", output,
        access_token="bearer-token", opener=fake_open, chunk_size=1024,
    )
    assert output.is_file()
    assert zipfile.is_zipfile(output)
    assert captured["auth"] == "Bearer bearer-token"
    assert result["zip_integrity"] == "PASS"
    assert result["manifest_safe_found"] is True
    assert result["bytes_written"] == len(payload)
    assert len(result["sha256"]) == 64
    assert not (tmp_path / "scene.zip.part").exists()


def test_download_rejects_invalid_response_and_keeps_partial(tmp_path: Path):
    output = tmp_path / "bad.zip"
    with pytest.raises(RuntimeError, match="not a valid ZIP"):
        catalogue.download_scene(
            "11111111-1111-4111-8111-111111111111", output,
            access_token="token", opener=lambda *a, **k: FakeResponse(b"not a zip"), chunk_size=1024,
        )
    assert not output.exists()
    assert (tmp_path / "bad.zip.part").read_bytes() == b"not a zip"


def test_download_rejects_non_safe_zip(tmp_path: Path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("readme.txt", "not a Sentinel product")
    with pytest.raises(RuntimeError, match="no manifest.safe"):
        catalogue.download_scene(
            "11111111-1111-4111-8111-111111111111", tmp_path / "wrong.zip",
            access_token="token", opener=lambda *a, **k: FakeResponse(buf.getvalue()), chunk_size=1024,
        )
    assert (tmp_path / "wrong.zip.part").exists()


def test_download_refuses_overwrite_and_invalid_id(tmp_path: Path):
    existing = tmp_path / "existing.zip"
    existing.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        catalogue.download_scene("11111111-1111-4111-8111-111111111111", existing, access_token="t")
    with pytest.raises(ValueError, match="UUID"):
        catalogue.download_scene("not-a-uuid", tmp_path / "x.zip", access_token="t")
    assert existing.read_bytes() == b"keep"

