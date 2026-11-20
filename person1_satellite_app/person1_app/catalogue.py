from __future__ import annotations

import getpass
import hashlib
import json
import os
import re
import shutil
import uuid
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import (HTTPRedirectHandler, Request, build_opener, urlopen)

CATALOGUE_PRODUCTS_URL = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
DOWNLOAD_PRODUCTS_URL = "https://download.dataspace.copernicus.eu/odata/v1/Products"
TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
CLIENT_ID = "cdse-public"
DEFAULT_PRODUCT_TYPE = "IW_GRDH_1S"
DEFAULT_USER_AGENT = "AstraX-Person1/0.6 (Sentinel-1 scene acquisition)"
MAX_CATALOGUE_PAGES = 100


class _SafeCDSERedirectHandler(HTTPRedirectHandler):
    """Forward bearer auth only to HTTPS hosts within dataspace.copernicus.eu."""

    @staticmethod
    def _is_cdse_https(url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        return parsed.scheme == "https" and (host == "dataspace.copernicus.eu" or host.endswith(".dataspace.copernicus.eu"))

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is None:
            return None
        if not self._is_cdse_https(newurl):
            redirected.remove_header("Authorization")
            redirected.remove_header("authorization")
        return redirected


def _safe_open(request: Request, timeout: float):
    return build_opener(_SafeCDSERedirectHandler()).open(request, timeout=timeout)


def _iso_date(value: str, label: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must use YYYY-MM-DD format") from exc


def _validate_bbox(bbox: tuple[float, float, float, float] | list[float]) -> tuple[float, float, float, float]:
    if len(bbox) != 4:
        raise ValueError("bbox must contain west,south,east,north")
    try:
        west, south, east, north = (float(value) for value in bbox)
    except (TypeError, ValueError) as exc:
        raise ValueError("bbox coordinates must be numeric") from exc
    if not all(map(lambda value: value == value and abs(value) != float("inf"), (west, south, east, north))):
        raise ValueError("bbox coordinates must be finite")
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("bbox must satisfy -180<=west<east<=180 and -90<=south<north<=90")
    return west, south, east, north


def _build_filter(
    bbox: tuple[float, float, float, float],
    start: date,
    end: date,
    product_type: str,
) -> str:
    west, south, east, north = bbox
    # OData geography uses longitude latitude order and a closed polygon ring.
    polygon = (
        f"POLYGON(({west} {south},{east} {south},{east} {north},"
        f"{west} {north},{west} {south}))"
    )
    start_text = f"{start.isoformat()}T00:00:00.000Z"
    end_text = f"{end.isoformat()}T00:00:00.000Z"
    safe_type = product_type.replace("'", "''")
    return " and ".join(
        [
            "Collection/Name eq 'SENTINEL-1'",
            "Attributes/OData.CSC.StringAttribute/any(att:att/Name eq 'productType' "
            f"and att/OData.CSC.StringAttribute/Value eq '{safe_type}')",
            f"OData.CSC.Intersects(area=geography'SRID=4326;{polygon}')",
            f"ContentDate/Start ge {start_text}",
            f"ContentDate/Start lt {end_text}",
        ]
    )


def _request_json(url: str, *, timeout: float, opener: Callable[..., Any] | None = None) -> dict[str, Any]:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": DEFAULT_USER_AGENT})
    open_request = opener or _safe_open
    try:
        response = open_request(request, timeout=timeout)
        with response:
            raw = response.read()
    except HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", errors="replace") if hasattr(exc, "read") else str(exc)
        raise RuntimeError(f"Copernicus request failed with HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Copernicus request failed: {exc}") from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Copernicus returned a response that was not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("Copernicus JSON response root was not an object")
    return parsed


def _attribute_map(attributes: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not isinstance(attributes, list):
        return result
    for item in attributes:
        if not isinstance(item, dict):
            continue
        name = item.get("Name")
        if not name:
            continue
        value = item.get("Value")
        if value is None:
            for key, candidate in item.items():
                if key.endswith(".StringAttribute") or key.endswith(".DoubleAttribute") or key.endswith(".IntegerAttribute"):
                    if isinstance(candidate, dict):
                        value = candidate.get("Value")
                        break
        if value is not None:
            result[str(name)] = value
    return result


def _normalize_product(item: dict[str, Any]) -> dict[str, Any]:
    content_date = item.get("ContentDate") if isinstance(item.get("ContentDate"), dict) else {}
    attrs = _attribute_map(item.get("Attributes"))
    return {
        "id": item.get("Id"),
        "name": item.get("Name"),
        "product_type": attrs.get("productType"),
        "polarisation": attrs.get("polarisation") or attrs.get("polarization"),
        "platform": attrs.get("platformShortName") or attrs.get("platform"),
        "content_length_bytes": item.get("ContentLength"),
        "online": item.get("Online"),
        "acquisition_start": content_date.get("Start"),
        "acquisition_end": content_date.get("End"),
        "geofootprint": item.get("GeoFootprint"),
        "s3_path": item.get("S3Path"),
        "attributes": attrs,
    }


def search_scenes(
    bbox: tuple[float, float, float, float] | list[float],
    start_date: str,
    end_date: str,
    *,
    product_type: str = DEFAULT_PRODUCT_TYPE,
    limit: int = 30,
    page_size: int = 100,
    timeout: float = 45.0,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Search the public CDSE OData catalogue for Sentinel-1 IW GRD products.

    Dates are ISO calendar dates. start_date is inclusive; end_date is exclusive.
    bbox order is west,south,east,north in EPSG:4326.
    """
    box = _validate_bbox(bbox)
    start = _iso_date(start_date, "start_date")
    end = _iso_date(end_date, "end_date")
    if start >= end:
        raise ValueError("end_date must be later than start_date (exclusive)")
    if not isinstance(product_type, str) or not re.fullmatch(r"[A-Za-z0-9_]{3,32}", product_type):
        raise ValueError("product_type must contain 3-32 letters, digits or underscores")
    if not 1 <= limit <= 10000:
        raise ValueError("limit must be between 1 and 10000")
    if not 1 <= page_size <= 1000:
        raise ValueError("page_size must be between 1 and 1000")
    if timeout <= 0:
        raise ValueError("timeout must be positive")

    filter_text = _build_filter(box, start, end, product_type)
    params = {
        "$filter": filter_text,
        "$orderby": "ContentDate/Start desc",
        "$top": str(min(page_size, limit)),
        "$expand": "Attributes",
    }
    next_url = f"{CATALOGUE_PRODUCTS_URL}?{urlencode(params)}"
    products: list[dict[str, Any]] = []
    pages = 0
    seen_urls: set[str] = set()
    while next_url and len(products) < limit:
        parsed_url = urlparse(next_url)
        expected = urlparse(CATALOGUE_PRODUCTS_URL)
        if parsed_url.scheme != expected.scheme or parsed_url.hostname != expected.hostname or parsed_url.port not in (None, 443):
            raise RuntimeError("Copernicus catalogue nextLink used an unexpected scheme or host")
        if parsed_url.username or parsed_url.password or parsed_url.path.rstrip('/') != expected.path:
            raise RuntimeError("Copernicus catalogue nextLink was not a valid products URL")
        if next_url in seen_urls:
            raise RuntimeError("Copernicus catalogue pagination repeated a nextLink")
        if pages >= MAX_CATALOGUE_PAGES:
            raise RuntimeError(f"Copernicus catalogue exceeded the {MAX_CATALOGUE_PAGES}-page safety limit")
        seen_urls.add(next_url)
        payload = _request_json(next_url, timeout=timeout, opener=opener)
        pages += 1
        values = payload.get("value", [])
        if not isinstance(values, list):
            raise RuntimeError("Copernicus catalogue response 'value' was not a list")
        for item in values:
            if isinstance(item, dict):
                products.append(_normalize_product(item))
                if len(products) >= limit:
                    break
        next_url = payload.get("@OData.nextLink") or payload.get("@odata.nextLink")
        if next_url and not isinstance(next_url, str):
            raise RuntimeError("Copernicus nextLink was not a URL string")
        if next_url:
            next_url = urljoin(CATALOGUE_PRODUCTS_URL, next_url)

    return {
        "status": "completed",
        "source": "Copernicus Data Space Ecosystem OData catalogue",
        "collection": "SENTINEL-1",
        "product_type_filter": product_type,
        "bbox_epsg4326": {"west": box[0], "south": box[1], "east": box[2], "north": box[3]},
        "start_date_inclusive": start.isoformat(),
        "end_date_exclusive": end.isoformat(),
        "pages_read": pages,
        "result_count": len(products),
        "products": products,
        "limitations": [
            "Catalogue intersection means the product footprint intersects the AOI; it does not mean the full scene is inside it.",
            "Polarisation and online-status values are shown only when returned by the catalogue.",
            "A catalogue result does not prove that a product is immediately downloadable or suitable for the selected SNAP graph.",
        ],
    }


def authenticate_cdse(
    username: str,
    password: str,
    *,
    timeout: float = 30.0,
    opener: Callable[..., Any] | None = None,
) -> str:
    """Exchange CDSE credentials for a short-lived access token; never persist it."""
    if not username.strip() or not password:
        raise ValueError("CDSE username and password are required")
    from urllib.parse import urlencode as _urlencode

    body = _urlencode({
        "grant_type": "password",
        "username": username,
        "password": password,
        "client_id": CLIENT_ID,
    }).encode("utf-8")
    request = Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json", "User-Agent": DEFAULT_USER_AGENT},
        method="POST",
    )
    open_request = opener or _safe_open
    try:
        response = open_request(request, timeout=timeout)
        with response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", errors="replace") if hasattr(exc, "read") else str(exc)
        raise RuntimeError(f"CDSE authentication failed with HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"CDSE authentication failed: {exc}") from exc
    token = payload.get("access_token") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise RuntimeError("CDSE authentication response did not contain an access_token")
    return token


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download_scene(
    product_id: str,
    output_path: str | Path,
    *,
    access_token: str,
    timeout: float = 180.0,
    chunk_size: int = 1024 * 1024,
    opener: Callable[..., Any] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Stream a CDSE product ZIP to disk and verify ZIP integrity + manifest.safe."""
    try:
        product_uuid = str(uuid.UUID(product_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("product_id must be a Copernicus catalogue UUID") from exc
    if not access_token or not access_token.strip():
        raise ValueError("A CDSE access token is required")
    if timeout <= 0 or chunk_size < 1024:
        raise ValueError("timeout must be positive and chunk_size must be at least 1024 bytes")

    output = Path(output_path).expanduser().resolve()
    if output.suffix.lower() != ".zip":
        raise ValueError("output_path must end in .zip because CDSE serves SAFE products as ZIP archives")
    if output.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite an existing file: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(output.name + ".part")
    if partial.exists():
        partial.unlink()

    url = f"{DOWNLOAD_PRODUCTS_URL}({product_uuid})/$value"
    request = Request(url, headers={"Authorization": f"Bearer {access_token}", "Accept": "application/octet-stream", "User-Agent": DEFAULT_USER_AGENT})
    open_request = opener or _safe_open
    bytes_written = 0
    try:
        response = open_request(request, timeout=timeout)
        with response, partial.open("wb") as target:
            while True:
                block = response.read(chunk_size)
                if not block:
                    break
                target.write(block)
                bytes_written += len(block)
            target.flush()
            os.fsync(target.fileno())
    except HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", errors="replace") if hasattr(exc, "read") else str(exc)
        raise RuntimeError(f"CDSE product download failed with HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"CDSE product download failed; partial data, if any, is at {partial}: {exc}") from exc

    if bytes_written == 0 or not zipfile.is_zipfile(partial):
        raise RuntimeError(f"Downloaded response is not a valid ZIP archive; retained for inspection at {partial}")
    try:
        with zipfile.ZipFile(partial) as archive:
            bad_member = archive.testzip()
            has_manifest = any(name.replace("\\", "/").lower().endswith("manifest.safe") for name in archive.namelist())
    except (zipfile.BadZipFile, OSError) as exc:
        raise RuntimeError(f"Downloaded ZIP could not be inspected; retained at {partial}: {exc}") from exc
    if bad_member:
        raise RuntimeError(f"Downloaded ZIP failed CRC verification at member {bad_member}; retained at {partial}")
    if not has_manifest:
        raise RuntimeError(f"ZIP passed structural checks but contains no manifest.safe; retained at {partial}")

    if output.exists() and overwrite:
        output.unlink()
    partial.replace(output)
    return {
        "status": "completed",
        "product_id": product_uuid,
        "output": str(output),
        "bytes_written": bytes_written,
        "sha256": _sha256(output),
        "zip_integrity": "PASS",
        "manifest_safe_found": True,
        "credentials_persisted": False,
    }


def interactive_download(product_id: str, output_path: str | Path, *, timeout: float = 180.0) -> dict[str, Any]:
    """CLI helper: use a process-local token or prompt for credentials without echoing password."""
    token = os.environ.get("CDSE_ACCESS_TOKEN")
    if not token:
        username = input("Copernicus Data Space username: ").strip()
        password = getpass.getpass("Copernicus Data Space password (hidden): ")
        token = authenticate_cdse(username, password, timeout=min(timeout, 45.0))
        # Do not persist access/refresh tokens or the supplied credentials.
        del password
    return download_scene(product_id, output_path, access_token=token, timeout=timeout)
