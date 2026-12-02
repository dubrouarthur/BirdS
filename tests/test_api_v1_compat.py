"""POST /api/v1/chat/completions: an OpenAI-style body translates to the same engine; refused and ignored
parameters; the stream ends with [DONE]. Scripted backend."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from api_helpers import INVOICE, Scripted, answer, auth, b64, make_app, png, text_pdf, usage
from fastapi.testclient import TestClient


def _app():
    return make_app(Scripted(*[[{"type": "delta", "content": "Bon"}, {"type": "delta", "content": "jour"},
                                answer("Bonjour"), usage(120, 30)] for _ in range(5)]))  # fmt: skip


def test_openai_body_with_system_image_and_file():
    model = Scripted([answer("Total : 1 240 EUR"), usage(300, 20)])
    app, key = make_app(model)
    body = {
        "model": "bird-s-4b",
        "messages": [
            {"role": "system", "content": "Réponds en une ligne."},
            {"role": "user", "content": [
                {"type": "text", "text": "Quel est le total ?"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64(png())}},
                {"type": "file", "file": {"filename": "facture.pdf",
                                          "file_data": "data:application/pdf;base64," + b64(text_pdf(INVOICE))}},
            ]},
        ],
        "temperature": 0.2, "top_p": 1, "seed": 3, "user": "u", "parallel_tool_calls": False,
        "stream_options": {"include_usage": True}, "max_tokens": 400,
        "bird": {"reasoning": "faucon"},
    }  # fmt: skip
    with TestClient(app) as c:
        r = c.post("/api/v1/chat/completions", json=body, headers=auth(key))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["object"] == "chat.completion" and out["id"].startswith("chatcmpl-") and out["model"] == "bird-s-4b"
    assert out["choices"][0]["message"] == {"role": "assistant", "content": "Total : 1 240 EUR", "refusal": None}
    assert out["choices"][0]["finish_reason"] == "stop"
    assert out["usage"] == {"prompt_tokens": 300, "completion_tokens": 20, "total_tokens": 320}
    assert out["bird"]["credits"]["charged"] >= 1 and "documents" in out["bird"]
    (req,) = model.requests
    assert req.reflexion == "faucon" and req.images[0]["url"].startswith("data:image/png")
    assert req.attachments[0]["name"] == "facture.pdf" and req.attachments[0]["encoding"] == "base64"
    assert req.messages[-1]["content"].startswith("[Consignes de l'appelant")
    assert req.messages[-1]["content"].endswith("Quel est le total ?")
    assert req.api["config"]["max_tokens"] == 400


@pytest.mark.parametrize("extra", [{"tools": []}, {"tool_choice": "auto"}, {"functions": []}, {"n": 2},
                                   {"logprobs": True}, {"audio": {}}, {"frobnicate": 1}])  # fmt: skip
def test_refused_parameters(extra):
    app, key = _app()
    with TestClient(app) as c:
        r = c.post("/api/v1/chat/completions", json={"messages": [{"role": "user", "content": "x"}], **extra},
                   headers=auth(key))  # fmt: skip
    assert r.status_code == 400 and r.json()["error"]["code"] == "unsupported_parameter"


def test_remote_image_urls_are_refused():
    app, key = _app()
    msg = {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://example.org/a.png"}}]}
    with TestClient(app) as c:
        r = c.post("/api/v1/chat/completions", json={"messages": [msg]}, headers=auth(key))
    assert r.status_code == 400 and "data: URLs" in r.json()["error"]["message"]


def test_json_schema_response_format():
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
    app, key = make_app(Scripted([answer('{"ok": true}'), usage()]))
    body = {"messages": [{"role": "user", "content": "ok ?"}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "x", "schema": schema, "strict": True}}}  # fmt: skip
    with TestClient(app) as c:
        out = c.post("/api/v1/chat/completions", json=body, headers=auth(key)).json()
    assert json.loads(out["choices"][0]["message"]["content"]) == {"ok": True}
    assert out["bird"]["data_check"]["valid"] is True


def test_stream_chunks_then_usage_then_done():
    app, key = _app()
    with TestClient(app) as c:
        r = c.post("/api/v1/chat/completions", json={"messages": [{"role": "user", "content": "x"}], "stream": True},
                   headers=auth(key))  # fmt: skip
    lines = [x[6:] for x in r.text.split("\n") if x.startswith("data: ")]
    assert lines[-1] == "[DONE]"
    chunks = [json.loads(x) for x in lines[:-1]]
    assert all(ch["object"] == "chat.completion.chunk" for ch in chunks)
    text = "".join(ch["choices"][0]["delta"].get("content", "") for ch in chunks if ch["choices"])
    assert text == "Bonjour"
    assert [ch["choices"][0]["finish_reason"] for ch in chunks if ch["choices"]][-1] == "stop"
    assert chunks[-1]["choices"] == [] and chunks[-1]["usage"]["total_tokens"] == 150
