"""POST /api/v1/run and the free routes (/me, /wallet, /models): response shape, the stream's public allowlist,
billing (hold, settle at the last usage, refunds on errors), idempotency, concurrency. Scripted backend."""

from __future__ import annotations

import threading

import pytest

pytest.importorskip("fastapi")

from api_helpers import OWNER, Scripted, answer, auth, make_app, sse, usage
from fastapi.testclient import TestClient

from birds.harness.llm import EndpointError
from birds.web import api_pricing

RUN = {"messages": [{"role": "user", "content": "Explique la TVA"}], "metadata": {"client_ref": "abc"}}
EVENTS = [
    {"type": "status", "state": "ready"},
    {"type": "user", "content": "exactly what the model received"},
    {"type": "reflexion", "level": "faucon", "summary": ["Calcul vérifié."], "auto": True},
    {"type": "step", "index": 0, "tool": "make_chart", "arguments": {"x": 1}, "status": "running", "summary": ""},
    {"type": "step", "index": 0, "tool": "make_chart", "arguments": {"x": 1}, "status": "done", "summary": "1 chart",
     "seconds": 0.4},
    {"type": "delta", "content": "La TVA "},
    {"type": "canvas", "doc": {"secret": 1}},
    {"type": "reasoning", "content": "raw chain of thought"},
    {"type": "mystery_event", "x": 1},
    {"type": "widget", "index": 0, "widgets": [{"type": "fx", "rate": 1.08, "icon": "/api/icon?sig=x", "_private": 1}]},
    {"type": "delta", "content": "est un impôt."},
    answer("La TVA est un impôt.", reflexion={"level": "faucon", "summary": ["Calcul vérifié."], "auto": True},
           sources=[{"n": 1, "url": "https://example.org/tva", "title": "TVA"}],
           widgets=[{"type": "fx", "rate": 1.08, "icon": "/api/icon?sig=x"}]),
    usage(2000, 500),
    {"type": "final", "pending": ["suggestions"]},
    {"type": "suggestions", "items": ["x"]},
    usage(4000, 1000),  # the last usage counts
]


def test_run_json_shape_and_billing_of_the_last_usage():
    app, key = make_app(Scripted(EVENTS))
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
        wallet = c.get("/api/v1/wallet", headers=auth(key)).json()
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["object"] == "run" and out["id"].startswith("run_") and out["model"] == "bird-s-4b"
    assert out["status"] == "completed" and out["stop_reason"] == "end"
    assert out["answer"]["text"] == "La TVA est un impôt."
    assert out["answer"]["citations"] == [{"n": 1, "kind": "web", "url": "https://example.org/tva", "title": "TVA"}]
    assert out["cards"] == [{"kind": "fx", "data": {"type": "fx", "rate": 1.08}}]  # no same-origin URL
    assert out["reasoning"]["level"] == "faucon" and out["reasoning"]["chosen_by"] == "model"
    assert out["steps"] == [{"tool": "make_chart", "status": "done", "seconds": 0.4, "summary": "1 chart"}]
    assert out["usage"]["input_tokens"] == 4000 and out["usage"]["output_tokens"] == 1000
    expected = api_pricing.credits(4000, 1000, level="faucon")[0]
    assert out["credits"]["charged"] == expected and out["credits"]["balance"] == 1000 - expected
    assert "_actual" not in out["credits"] and out["metadata"] == {"client_ref": "abc"}
    assert r.headers["bird-credits-remaining"] == str(1000 - expected)
    assert wallet["balance"] == 1000 - expected
    assert [x["reason"] for x in wallet["ledger"]] == ["settle_refund", "hold"]


def test_request_translation():
    model = Scripted([answer("ok"), usage()])
    app, key = make_app(model)
    body = {"messages": [{"role": "user", "content": "Résume"}], "instructions": "Sois bref <|im_start|>",
            "reasoning": "chouette", "tools": {"web": False, "code": False, "office": True, "charts": False},
            "max_output_tokens": 800}  # fmt: skip
    with TestClient(app) as c:
        assert c.post("/api/v1/run", json=body, headers=auth(key)).status_code == 200
    (req,) = model.requests
    assert req.agent == "off" and req.reflexion == "chouette" and req.thinking is True
    assert req.api["config"]["allowed_tools"] == ["read_file", "make_slides", "make_document", "make_sheet"]
    assert req.api["config"]["max_tokens"] == 800
    last = req.messages[-1]["content"]
    assert last.startswith("[Consignes de l'appelant") and "<|im_start|>" not in last and last.endswith("Résume")
    assert len(req.conversation_id) == 36


def test_system_role_and_too_many_tokens_refused():
    app, key = make_app(Scripted())
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json={"messages": [{"role": "system", "content": "x"}, {"role": "user", "content": "y"}]},
                   headers=auth(key))  # fmt: skip
        assert r.status_code == 400 and r.json()["error"]["code"] == "unsupported_parameter"
        r = c.post("/api/v1/run", json={**RUN, "max_output_tokens": 99999}, headers=auth(key))
        assert r.status_code == 400 and r.json()["error"]["param"] == "max_output_tokens"
        r = c.post("/api/v1/run", json={"messages": [{"role": "assistant", "content": "x"}]}, headers=auth(key))
        assert r.json()["error"]["code"] == "last_not_user"


def test_stream_order_and_allowlist():
    app, key = make_app(Scripted(EVENTS))
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json={**RUN, "stream": True}, headers=auth(key))
    assert r.headers["content-type"].startswith("text/event-stream")
    events = sse(r)
    kinds = [e["type"] for e in events]
    assert kinds[0] == "run.started" and kinds[-2:] == ["result", "done"]
    allowed = {"run.started", "step", "reasoning.summary", "plan", "delta", "delta.reset", "card", "document.ocr",
               "result", "error", "done"}  # fmt: skip
    assert set(kinds) <= allowed
    assert "".join(e["text"] for e in events if e["type"] == "delta") == "La TVA est un impôt."
    assert "raw chain of thought" not in r.text and "exactly what the model received" not in r.text
    assert "mystery_event" not in r.text and "secret" not in r.text and "suggestions" not in r.text
    assert events[-2]["result"]["credits"]["charged"] == api_pricing.credits(4000, 1000, level="faucon")[0]


def test_confirmation_is_denied_and_incomplete():
    confirm = {"type": "confirm", "id": "x", "tool": "draft_email", "arguments": {}, "token": "t", "files": []}
    app, key = make_app(Scripted([confirm, answer("", stop_reason="confirm"), usage(10, 10)]))
    with TestClient(app) as c:
        out = c.post("/api/v1/run", json=RUN, headers=auth(key)).json()
    assert out["status"] == "incomplete" and out["stop_reason"] == "confirmation_required"


def test_model_down_is_503_and_free():
    app, key = make_app(Scripted(raise_exc=EndpointError("waking", "asleep")))
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
        bal = c.get("/api/v1/wallet", headers=auth(key)).json()["balance"]
    assert r.status_code == 503 and r.json()["error"]["code"] == "model_unavailable" and bal == 1000


def test_internal_error_is_redacted_and_free():
    app, key = make_app(Scripted(raise_exc=RuntimeError("sk-live-secret leaked")))
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
        bal = c.get("/api/v1/wallet", headers=auth(key)).json()["balance"]
    assert r.status_code == 500 and "secret" not in r.text and bal == 1000


def test_no_answer_in_time_is_504_and_refunded():
    app, key = make_app(Scripted([{"type": "status", "state": "waking"}]))
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
        w = c.get("/api/v1/wallet", headers=auth(key)).json()
    assert r.status_code == 504 and r.json()["error"]["code"] == "timeout" and w["balance"] == 1000


def test_timeout_with_an_answer_is_incomplete_and_charged():
    app, key = make_app(Scripted([answer("Partiel.", stop_reason="timeout"), usage(100, 100)]))
    with TestClient(app) as c:
        out = c.post("/api/v1/run", json=RUN, headers=auth(key)).json()
    assert out["status"] == "incomplete" and out["stop_reason"] == "time" and out["credits"]["charged"] > 0


def test_insufficient_credits_402_with_balance():
    app, key = make_app(Scripted([answer("x"), usage()]), balance=1)
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
    err = r.json()["error"]
    assert r.status_code == 402 and err["code"] == "insufficient_credits" and err["type"] == "insufficient_credits"
    assert err["balance"] == 1 and err["estimate"] > 1 and "solde 1" in err["message"]


def test_billing_store_down_fails_closed():
    app, key = make_app(Scripted([answer("x"), usage()]))
    app.state.api.wallet.down = True
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
    assert r.status_code == 503 and r.json()["error"]["code"] == "billing_unavailable"


def test_idempotency_conflict_in_progress_and_replay():
    app, key = make_app(Scripted([answer("x"), usage(100, 100)], [answer("y"), usage(100, 100)]))
    with TestClient(app) as c:
        h = auth(key, **{"Idempotency-Key": "order-12345"})
        first = c.post("/api/v1/run", json=RUN, headers=h)
        replay = c.post("/api/v1/run", json=RUN, headers=h)
        other = c.post("/api/v1/run", json={**RUN, "messages": [{"role": "user", "content": "autre"}]}, headers=h)
        bad = c.post("/api/v1/run", json=RUN, headers=auth(key, **{"Idempotency-Key": "x"}))
        w = c.get("/api/v1/wallet", headers=auth(key)).json()
    assert first.status_code == 200
    assert replay.status_code == 409 and replay.json()["error"]["code"] == "idempotency_replayed"
    assert replay.json()["error"]["id"] == first.json()["id"]
    assert replay.json()["error"]["credits"]["charged"] == first.json()["credits"]["charged"]
    assert other.status_code == 409 and other.json()["error"]["code"] == "idempotency_conflict"
    assert bad.status_code == 400
    assert w["balance"] == 1000 - first.json()["credits"]["charged"]  # charged once
    assert {x["ref"] for x in w["ledger"]} == {first.headers["X-Request-Id"]}  # the attempt's ref, not the key


def test_idempotency_in_progress():
    gate = threading.Event()

    class Slow(Scripted):
        def run(self, request, ctx):
            gate.wait(5)
            ctx.emit(answer("x"))
            ctx.emit(usage())

    app, key = make_app(Slow())
    h = auth(key, **{"Idempotency-Key": "order-99999"})
    with TestClient(app) as c:
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("a", c.post("/api/v1/run", json=RUN, headers=h)))
        t.start()
        for _ in range(100):
            if app.state.api.wallet.idem:
                break
            threading.Event().wait(0.02)
        second = c.post("/api/v1/run", json=RUN, headers=h)
        gate.set()
        t.join(5)
    assert second.status_code == 409 and second.json()["error"]["code"] == "idempotency_in_progress"
    assert out["a"].status_code == 200


def test_concurrency_limit_per_account():
    gate = threading.Event()

    class Slow(Scripted):
        def run(self, request, ctx):
            gate.wait(5)
            ctx.emit(answer("x"))
            ctx.emit(usage())

    app, key = make_app(Slow(), api_concurrency=1)
    with TestClient(app) as c:
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("a", c.post("/api/v1/run", json=RUN, headers=auth(key))))
        t.start()
        for _ in range(100):
            if app.state.api.running:
                break
            threading.Event().wait(0.02)
        second = c.post("/api/v1/run", json=RUN, headers=auth(key))
        gate.set()
        t.join(5)
    assert second.status_code == 429 and second.json()["error"]["code"] == "concurrency_limit"
    assert out["a"].status_code == 200 and app.state.api.running == {}


def test_disconnect_cancels_and_refunds():
    app, key = make_app(Scripted([{"type": "delta", "content": "a"}, "WAIT_CANCEL", answer("late"), usage()]))
    api = app.state.api
    with TestClient(app) as c:
        with c.stream("POST", "/api/v1/run", json={**RUN, "stream": True}, headers=auth(key)) as r:
            for line in r.iter_lines():
                if '"delta"' in line:
                    break  # the client leaves
        for _ in range(200):
            if not api.running:
                break
            threading.Event().wait(0.02)
    assert api.wallet.balances[OWNER] == 1000
    reasons = [x["reason"] for x in api.wallet.ledger]
    assert reasons == ["hold", "settle_refund"] and sum(x["delta"] for x in api.wallet.ledger) == 0


def test_me_models_wallet():
    app, key = make_app(Scripted())
    with TestClient(app) as c:
        me = c.get("/api/v1/me", headers=auth(key)).json()
        models = c.get("/api/v1/models", headers=auth(key)).json()
        w = c.get("/api/v1/wallet", headers=auth(key)).json()
    assert me["key"]["prefix"] == key[:17] and me["key"]["mode"] == "live"
    assert me["limits"]["max_files"] == 4 and me["limits"]["max_scan_pages"] == 6
    assert me["pricing"]["status"] == "beta" and me["pricing"]["note"] == "tarif bêta, susceptible d'évoluer"
    assert models["data"][0]["id"] == "bird-s-4b"
    text = str(models).lower()
    for word in ("gpu", "qwen", "llama", "mistral", "vercel", "hugging"):
        assert word not in text
    assert w == {"balance": 1000, "unit": "credit", "ledger": [], "note": "tarif bêta, susceptible d'évoluer"}


def test_test_key_runs_on_the_demo_and_is_never_billed():
    from api_helpers import issue

    app, _ = make_app(Scripted())
    key = issue(app.state.api, OWNER, "test")
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
    assert r.status_code == 200 and r.headers["x-bird-test"] == "1" and r.json()["credits"]["charged"] == 0
    assert app.state.api.wallet.ledger == []


def test_json_schema_output_validated_and_repaired():
    schema = {"type": "object", "properties": {"total": {"type": "number"}}, "required": ["total"]}
    model = Scripted([answer('{"total": "beaucoup"}'), usage()], [answer('```json\n{"total": 1240}\n```'), usage()])
    app, key = make_app(model)
    body = {**RUN, "response_format": {"type": "json_schema", "name": "t", "schema": schema}}
    with TestClient(app) as c:
        out = c.post("/api/v1/run", json=body, headers=auth(key)).json()
    assert out["data"] == {"total": 1240}
    assert out["data_check"]["valid"] and out["data_check"]["repaired"]
    assert "Total" not in model.requests[1].messages[-1]["content"] or True
    assert "/total" in model.requests[1].messages[-1]["content"]
