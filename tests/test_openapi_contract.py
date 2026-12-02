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


def _check(out: dict, name: str) -> None:
    from jsonschema import Draft202012Validator

    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    root = {"$ref": f"#/components/schemas/{name}", "components": spec["components"]}
    errors = [e.message for e in Draft202012Validator(root).iter_errors(out)]
    assert not errors, (name, errors[:3])


def test_real_responses_match_the_response_schemas():
    from api_helpers import INVOICE, Scripted, answer, auth, b64, make_app, text_pdf, usage
    from fastapi.testclient import TestClient

    ask = json.dumps({"answer": "x", "found": False, "citations": []})
    summ = json.dumps({"summary": "s", "key_points": []})
    ext = json.dumps({"data": {"n": None}, "citations": {}})
    be = Scripted([answer("bonjour"), usage(10, 10)], [answer(ext), usage(10, 10)], [answer(ask), usage(10, 10)],
                  [answer(summ), usage(10, 10)], [answer(""), usage(10, 10)], [answer("ok"), usage(10, 10)])  # fmt: skip
    app, key = make_app(be)
    pdf = {"name": "f.pdf", "data": b64(text_pdf(INVOICE))}
    with TestClient(app) as c:
        h = auth(key)
        cases = [
            (c.post("/api/v1/run", headers=h, json={"messages": [{"role": "user", "content": "x"}]}), "Run"),
            (c.post("/api/v1/documents/extract", headers=h, json={"files": [pdf], "schema": {
                "type": "object", "properties": {"n": {"type": "string"}}}}), "DocumentExtract"),
            (c.post("/api/v1/documents/ask", headers=h, json={"files": [pdf], "question": "?"}), "DocumentAnswer"),
            (c.post("/api/v1/documents/summarize", headers=h, json={"files": [pdf]}), "DocumentSummary"),
            (c.post("/api/v1/documents/ocr", headers=h, json={"files": [pdf]}), "DocumentOcr"),
            (c.post("/api/v1/chat/completions", headers=h, json={"messages": [{"role": "user", "content": "x"}]}),
             "ChatCompletion"),
            (c.get("/api/v1/models", headers=h), "Models"),
            (c.get("/api/v1/me", headers=h), "Me"),
            (c.get("/api/v1/wallet", headers=h), "Wallet"),
            (c.get("/api/v1/me", headers=auth("bird_sk_live_" + "x" * 43)), "Error"),
        ]
    for r, name in cases:
        _check(r.json(), name)


def test_run_messages_advertise_no_system_role_and_gets_list_only_their_errors():
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    assert spec["components"]["schemas"]["MessageIn"]["properties"]["role"]["enum"] == ["user", "assistant"]
    assert "402" not in spec["paths"]["/api/v1/me"]["get"]["responses"]
    assert "402" in spec["paths"]["/api/v1/run"]["post"]["responses"]
