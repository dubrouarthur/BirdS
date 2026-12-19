"""One public resource explicitly requested by the signed-in canvas owner.

The parent UI selects a static URL and asks for consent before POSTing it. No network bridge from
the sandbox, no project secret lookup, no upstream headers, cookies, code or redirects.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, unquote, urlsplit

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from birds.envs import public_web
from birds.harness import Config, guard
from birds.workshop.policy import secret_looking

from .studio import identity

_JSON = ("application/json", "application/geo+json")
_IMAGE = ("image/png", "image/jpeg", "image/webp")
_JSON_LIMIT = 250_000
_IMAGE_LIMIT = 2_000_000
_PER_MINUTE = 16


class Resource(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)
    kind: Literal["json", "image"]
    url: str = Field(min_length=1, max_length=1024, repr=False)


# Static endpoint families, not a user-provided host or a proxy for arbitrary routes.
_GEO = r"/(?:communes(?:/[0-9AB]{5})?|departements(?:/[0-9AB]{2,3}(?:/communes)?)?|regions(?:/[0-9]{2}(?:/departements|/communes)?)?)/?"
_DATA = r"/api/1/(?:datasets|organizations)(?:/[a-z0-9][a-z0-9-]{0,80})?/?"
_PATHS = {
    "json": {
        "geo.api.gouv.fr": _GEO,
        "api.open-meteo.com": r"/v1/forecast",
        "data.gouv.fr": _DATA,
        "www.data.gouv.fr": _DATA,
    },
    "image": {
        "upload.wikimedia.org": r"/wikipedia/(?:commons|fr|en)/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/"
                                r"[\w.,'() -]{1,160}\.(?:jpe?g|png|webp)(?:/[0-9]{2,4}px-[\w.,'() -]{1,160}\.(?:jpe?g|png|webp))?",
        "images.unsplash.com": r"/photo-[0-9]{10,16}-[a-f0-9]{8,20}",
        "images.pexels.com": r"/photos/[0-9]{1,12}/[a-z0-9-]{1,100}\.jpe?g",
    },
}

_NAME = r"[^\W\d_][^\W\d_ '’\-]*(?:[ '’\-][^\W\d_]+){0,8}"
_COORD = r"-?[0-9]{1,3}(?:\.[0-9]{1,6})?"
_VARIABLES = r"[a-z][a-z0-9_]{0,39}(?:,[a-z][a-z0-9_]{0,39}){0,14}"
_DATA_QUERY = {"q": _NAME, "page": r"[1-9][0-9]?", "page_size": r"[1-9]|[12][0-9]|30"}
_PHOTO = {"w": r"[1-9][0-9]{1,3}", "h": r"[1-9][0-9]{1,3}", "q": r"[1-9][0-9]?|100",
          "fit": r"crop|clip|fill|max|min|scale", "crop": r"center|faces|entropy|top|bottom|left|right",
          "dpr": r"[1-3]", "auto": r"format|compress", "fm": r"jpg|jpeg|png|webp"}
_QUERIES = {
    "geo.api.gouv.fr": {
        "nom": _NAME, "code": r"[0-9AB]{2,5}", "codePostal": r"[0-9]{5}", "codeDepartement": r"[0-9AB]{2,3}",
        "codeRegion": r"[0-9]{2}", "fields": r"[A-Za-z]{1,28}(?:,[A-Za-z]{1,28}){0,15}",
        "format": r"json|geojson", "geometry": r"centre|contour|mairie|bbox", "boost": "population",
        "limit": r"[1-9][0-9]?|100", "lat": _COORD, "lon": _COORD,
    },
    "api.open-meteo.com": {
        "latitude": _COORD, "longitude": _COORD, "current_weather": r"true|false", "current": _VARIABLES,
        "hourly": _VARIABLES, "daily": _VARIABLES, "temperature_unit": r"celsius|fahrenheit",
        "wind_speed_unit": r"kmh|ms|mph|kn", "precipitation_unit": r"mm|inch", "forecast_days": r"[1-9]|1[0-6]",
        "timezone": r"auto|GMT|UTC|[A-Za-z_]{1,24}/[A-Za-z_]{1,24}",
    },
    "www.data.gouv.fr": _DATA_QUERY,
    "data.gouv.fr": _DATA_QUERY,
    "images.unsplash.com": _PHOTO,
    "images.pexels.com": {**_PHOTO, "cs": "tinysrgb"},
    "upload.wikimedia.org": {},
}


def allowed(url: str, kind: str) -> bool:
    if (not url.startswith("https://") or not public_web.publishable_source(url) or "#" in url
            or re.search(r"%(?![0-9a-fA-F]{2})", url)):
        return False
    try:
        parts = urlsplit(url)
        host = parts.netloc.lower()
        pattern = _PATHS.get(kind, {}).get(host)
        if not pattern or re.search(r"%(?:2f|5c|25)", parts.path, re.I):
            return False
        path = unquote(parts.path, errors="strict")
        if not re.fullmatch(pattern, path, re.I if kind == "image" else 0) or ".." in path or secret_looking(path):
            return False
        params = parse_qsl(parts.query, strict_parsing=True, errors="strict", max_num_fields=16)
        query = dict(params)
        if len(params) != len(query):
            return False
        for key, value in params:
            rule = _QUERIES[host].get(key)
            if (not rule or not re.fullmatch(rule, value) or secret_looking(value)
                    or (key in {"q", "nom"} and len(value) > 64)):
                return False
            if key in {"latitude", "longitude", "lat", "lon"} and abs(float(value)) > (90 if key.startswith("lat") else 180):
                return False
        return host != "api.open-meteo.com" or {"latitude", "longitude"} <= query.keys()
    except ValueError:
        return False


def _error(status, code):
    return HTTPException(status, {"code": code}, headers={"Cache-Control": "no-store"})


def _json_text(raw: bytes) -> str:
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, (dict, list)):
        raise ValueError
    pending = [(data, 1)]
    while pending:
        item, depth = pending.pop()
        if depth > 48:
            raise ValueError
        children = item.values() if isinstance(item, dict) else item
        pending.extend((child, depth + 1) for child in children if isinstance(child, (dict, list)))
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")


def _read(body, settings, image_client):
    from .server import ApiError, reencode_image

    image = body.kind == "image"
    types = _IMAGE if image else _JSON
    limit = _IMAGE_LIMIT if image else _JSON_LIMIT
    cfg = Config(workspace=Path("."), audit_file=None, allowed_ports=(443,), pin_dns=True)
    try:
        with image_client(settings) as client:
            status, mime, raw, _ = guard.fetch_bytes(
                client, cfg, body.url, accept=", ".join(types), types=types, max_bytes=limit,
                headers={"Accept-Encoding": "identity"}, timeout=4.0, max_redirects=0,
            )
    except guard.Blocked as exc:
        if str(exc) == "response too large":
            raise _error(413, "too_large") from None
        if str(exc).startswith("content type"):
            raise _error(415, "invalid_type") from None
        raise _error(403, "blocked") from None
    except (guard.ToolError, ValueError, OSError):
        raise _error(502, "unavailable") from None
    if status != 200 or mime not in types:
        raise _error(415, "invalid_type")
    if image:
        try:
            webp = reencode_image(mime, raw)
        except ApiError:
            raise _error(415, "invalid_image") from None
        return {"kind": "image", "src": "data:image/webp;base64," + base64.b64encode(webp).decode("ascii")}
    try:
        text = _json_text(raw)
        if len(text.encode("utf-8")) > limit:
            raise _error(413, "too_large")
    except (ValueError, RecursionError):
        raise _error(415, "invalid_json") from None
    return {"kind": "json", "text": text}


def install(router, s, guard_request, check_access, image_client):
    from .server import RateLimiter

    limiter = RateLimiter(_PER_MINUTE)

    @router.post("/api/canvas/resource")
    def resource(body: Resource, request: Request, response: Response):
        guard_request(request)
        check_access(request)
        caller = identity.current(request)
        if not caller.user_id:
            raise _error(401, "sign_in_required")
        if (not public_web.enabled() or not s.pin_dns or getattr(request.state, "bird_local_cross", False)
                or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
                or request.headers.get("origin") == "null"):
            raise _error(403, "blocked")
        if not limiter.allow(caller.user_id):
            raise _error(429, "rate_limited")
        if not allowed(body.url, body.kind):
            raise _error(403, "blocked")
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return _read(body, s, image_client)
