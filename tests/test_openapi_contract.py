"""The static OpenAPI file of the Bird API matches the mounted routes and the request models (docs/API.md)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from birds.web import api_openapi
from birds.web.server import create_app
from birds.web.settings import Settings

SPEC = Path(__file__).resolve().parents[1] / "site/assets/bird-api-openapi.json"


def test_static_spec_is_up_to_date():
    assert SPEC.read_text(encoding="utf-8") == api_openapi.dumps(), (
        "regenerate: .venv/bin/python -m birds.web.api_openapi > site/assets/bird-api-openapi.json"
    )


def test_spec_paths_are_the_mounted_routes():
    app = create_app(Settings(rate_limit=0))
    mounted = {(m.lower(), r.path) for r in app.routes if getattr(r, "path", "").startswith("/api/v1/")
               and "{" not in r.path for m in getattr(r, "methods", ())}  # fmt: skip
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    documented = {(m, p) for p, ops in spec["paths"].items() for m in ops}
    assert documented == mounted
    assert spec["openapi"] == "3.1.0" and spec["info"]["version"] == "v1"


def test_spec_bodies_carry_the_documented_fields():
    s = json.loads(SPEC.read_text(encoding="utf-8"))["components"]["schemas"]
    assert {"messages", "files", "images", "reasoning", "tools", "response_format", "stream"} <= set(s["RunBody"]["properties"])
    assert {"files", "schema", "strict", "pages"} <= set(s["ExtractBody"]["properties"])
    assert "question" in s["AskBody"]["required"] and "schema" in s["ExtractBody"]["required"]
    text = json.dumps(s).lower()
    for word in ("gpu", "qwen", "vercel", "hugging"):
        assert word not in text
