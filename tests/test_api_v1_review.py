"""Regressions of the Bird API review (billing bypasses, hostile schemas, parsing on the event loop, streaming slots,
daily cap, grounding of values and answers, ids, page ranges, short PDF pages). No network, no live model."""

from __future__ import annotations

import asyncio
import io
import json
import threading
import time

import pytest

pytest.importorskip("fastapi")

from api_helpers import (
    INVOICE,
    OWNER,
    Scripted,
    answer,
    auth,
    b64,
    make_app,
    sse,
    text_pdf,
    usage,
)
from fastapi.testclient import TestClient

from birds.harness.llm import FakeClient
from birds.web import api_docs, api_v1
from birds.web.api_keys import KeyChecker, MemoryKeyStore, key_hash, new_key
from birds.web.backends import HarnessBackend

RUN = {"messages": [{"role": "user", "content": "bonjour"}], "reasoning": "colibri"}


# ------------------------------------------------------------------ billing


def test_idempotency_retry_after_a_failure_is_charged():
    """A failed attempt is refunded; the retry with the same Idempotency-Key holds and pays like any call."""
    be = Scripted([], [answer("ok"), usage(5000, 5000)])  # 1st: no answer (504) ; 2nd: answers
    app, key = make_app(be, balance=1000)
    h = auth(key, **{"Idempotency-Key": "retry-key-1"})
    with TestClient(app) as c:
        r1 = c.post("/api/v1/run", json=RUN, headers=h)
        r2 = c.post("/api/v1/run", json=RUN, headers=h)
    assert r1.status_code == 504 and r2.status_code == 200
    charged = r2.json()["credits"]["charged"]
    assert charged >= 7 and app.state.api.wallet.balances[OWNER] == 1000 - charged
    assert len({x["ref"] for x in app.state.api.wallet.ledger}) == 2  # one ref per attempt


def test_idempotency_key_reused_after_the_purge_is_never_free():
    be = Scripted([answer("ok"), usage(1000, 1000)], [answer("ok2"), usage(9000, 9000)])
    app, key = make_app(be, balance=1000)
    h = auth(key, **{"Idempotency-Key": "reuse-key-1"})
    with TestClient(app) as c:
        assert c.post("/api/v1/run", json=RUN, headers=h).status_code == 200
        w = app.state.api.wallet
        w.balances[OWNER] = 0
        w.idem.clear()  # the 24 h purge of bird.api_idempotency (the ledger stays)
        r = c.post("/api/v1/run", json={**RUN, "messages": [{"role": "user", "content": "autre"}]}, headers=h)
    assert r.status_code == 402 and r.json()["error"]["code"] == "insufficient_credits"
    assert len(be.requests) == 1  # the model never ran for free


def test_daily_cap_is_cumulative_across_calls():
    turns = [[answer("ok"), usage(1000, 1000)] for _ in range(5)]
    app, key = make_app(Scripted(*turns), balance=100_000)
    api = app.state.api
    est = api_v1.Api.estimate(api, api_v1.Job(task="run", messages=[], attachments=[], images=[],
                                              reasoning="colibri", lang="fr", api={}, max_output_tokens=64))  # fmt: skip
    for row in api.key_store.keys.values():
        row["daily_cap"] = 2 * est + 1
    api.checker = KeyChecker(api.key_store, "pepper-for-tests")
    codes = []
    with TestClient(app) as c:
        for _ in range(5):
            r = c.post("/api/v1/run", json={**RUN, "max_output_tokens": 64}, headers=auth(key))
            codes.append(r.status_code if r.status_code == 200 else r.json()["error"]["code"])
    spent = 100_000 - api.wallet.balances[OWNER]
    assert "daily_cap" in codes and spent <= 2 * est + 1 + est  # never far beyond the cap


def test_real_cost_above_the_estimate_is_debited_up_to_the_balance():
    app, key = make_app(Scripted([answer("ok"), usage(400_000, 1000)]), balance=1000)
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json={**RUN, "max_output_tokens": 64}, headers=auth(key))
    cr = r.json()["credits"]
    assert r.status_code == 200 and cr["charged"] >= 100 and cr["balance"] == 1000 - cr["charged"]


def test_settle_failure_reports_the_hold_not_a_smaller_figure(monkeypatch):
    app, key = make_app(Scripted([answer("ok"), usage(10, 10)]), balance=1000)
    w = app.state.api.wallet

    def down(*a, **k):
        from birds.web.wallet import BillingUnavailable

        raise BillingUnavailable("down")

    monkeypatch.setattr(w, "settle", down)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
    held = -w.ledger[0]["delta"]
    assert r.json()["credits"]["charged"] == held and r.json()["credits"]["balance"] is None


# ------------------------------------------------------------------ hostile schemas


def test_a_reference_cycle_is_refused_before_the_model_runs():
    be = Scripted([answer('{"x": 1}'), usage(20000, 1500)])
    app, key = make_app(be)
    schema = {"type": "object", "$defs": {"a": {"$ref": "#/$defs/a"}}, "properties": {"x": {"$ref": "#/$defs/a"}}}
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json={**RUN, "response_format": {"type": "json_schema", "schema": schema}},
                   headers=auth(key))  # fmt: skip
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_schema" and not be.requests
    for bad in ({"type": "object", "$defs": {"a": {"properties": {"b": {"$ref": "#/$defs/b"}}},
                                             "b": {"items": {"$ref": "#/$defs/a"}}}},
                {"type": "object", "properties": {"x": {"$ref": "#/$defs/missing"}}}):  # fmt: skip
        with pytest.raises(api_docs.SchemaRefused):
            api_docs.check_schema(bad)


def test_validate_never_raises():
    assert api_docs.validate({"x": 1}, {"$defs": {"a": {"$ref": "#/$defs/a"}}, "properties": {"x": {"$ref": "#/$defs/a"}}})


def test_impossible_schema_errors_never_quote_the_output_and_the_run_is_paid():
    out = '{"data": {"a": "MODEL OUTPUT SENTENCE ONE", "b": "MODEL OUTPUT SENTENCE TWO"}, "citations": {}}'
    be = Scripted([answer(out), usage(20000, 1500)], [answer(out), usage(20000, 1500)])
    app, key = make_app(be, balance=1000)
    schema = {"type": "object", "properties": {"a": {"type": "string", "maxLength": 0},
                                               "b": {"type": "string", "maxLength": 0}}}  # fmt: skip
    with TestClient(app) as c:
        r = c.post("/api/v1/documents/extract", headers=auth(key), json={
            "files": [{"name": "a.pdf", "data": b64(text_pdf(INVOICE))}], "schema": schema, "strict": False})
    assert r.status_code == 422 and "MODEL OUTPUT" not in r.text
    err = r.json()["error"]
    assert err["code"] == "output_invalid_charged" and err["credits"]["charged"] > 0
    assert app.state.api.wallet.balances[OWNER] == 1000 - err["credits"]["charged"]
    assert all(set(e) <= {"path", "keyword", "message"} for e in err["errors"])


@pytest.mark.parametrize("pat", ["^(a+)+$", "(a|aa)*b", r"(\w)\1", "(?P<x>a)(?P=x)", "a*b*c*d", ".+.+.+x",
                                 "a{1,1000}b{2,}c*"])  # fmt: skip
def test_catastrophic_patterns_are_refused(pat):
    with pytest.raises(api_docs.SchemaRefused):
        api_docs.check_schema({"type": "object", "properties": {"x": {"type": "string", "pattern": pat}}})


def test_useful_patterns_pass_and_long_strings_are_not_matched():
    s = api_docs.check_schema({"type": "object", "properties": {
        "iban": {"type": "string", "pattern": r"^FR\d{2}[ 0-9A-Z]{10,40}$"},
        "date": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}}})  # fmt: skip
    assert api_docs.validate({"iban": "FR76 3000 6000 0112", "date": "2026-11-03"}, s) == []
    t0 = time.monotonic()
    errs = api_docs.validate({"date": "1" * 50_000}, s)
    assert errs and errs[0]["keyword"] == "pattern" and time.monotonic() - t0 < 1


# ------------------------------------------------------------------ files, parsing, pages


def _bomb_pdf(n: int) -> bytes:
    """A small PDF whose page tree points n times to one page (the reviewer's file)."""
    stream = "BT /F1 9 Tf 20 800 Td (Lorem ipsum dolor sit amet) Tj ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [" + " ".join(["5 0 R"] * n) + f"] /Count {n} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 3 0 R >> >> >>"]  # fmt: skip
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode())
    x = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for o in offs:
        out.write(f"{o:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode())
    return out.getvalue()


def test_a_pdf_with_too_many_pages_is_refused_fast_and_free():
    be = Scripted([answer("x"), usage()])
    app, key = make_app(be, balance=0)
    t0 = time.monotonic()
    with TestClient(app) as c:
        r = c.post("/api/v1/documents/ask", headers=auth(key),
                   json={"files": [{"name": "b.pdf", "data": b64(_bomb_pdf(5000))}], "question": "?"})  # fmt: skip
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_many_pages"
    assert time.monotonic() - t0 < 5 and not be.requests and app.state.api.running == {}


def test_files_are_parsed_off_the_event_loop_after_the_slot():
    """While one call parses its files, the event loop still answers (a /me call returns at once)."""
    gate, entered = threading.Event(), threading.Event()
    real = api_v1._files

    def slow(*a, **k):
        entered.set()
        gate.wait(5)
        return real(*a, **k)

    app, key = make_app(Scripted([answer("x"), usage()]))
    api_v1_files = api_v1._files
    api_v1._files = slow
    try:
        with TestClient(app) as c:
            t = threading.Thread(target=lambda: c.post("/api/v1/run", headers=auth(key), json={
                **RUN, "files": [{"name": "a.pdf", "data": b64(text_pdf(INVOICE))}]}))
            t.start()
            assert entered.wait(5)
            assert app.state.api.running == {OWNER: 1}  # the slot is taken before the parsing
            t0 = time.monotonic()
            assert c.get("/api/v1/me", headers=auth(key)).status_code == 200
            assert time.monotonic() - t0 < 2
            gate.set()
            t.join(10)
    finally:
        api_v1._files = api_v1_files
        gate.set()
    assert app.state.api.running == {}


def test_pages_beyond_the_document_are_refused():
    app, key = make_app(Scripted())
    pdf = {"name": "f.pdf", "data": b64(text_pdf(INVOICE))}
    with TestClient(app) as c:
        r = c.post("/api/v1/documents/ask", headers=auth(key), json={"files": [pdf], "question": "?", "pages": "9-12"})
        r2 = c.post("/api/v1/documents/ask", headers=auth(key),
                    json={"files": [{**pdf, "pages": "2-4"}], "question": "?"})  # fmt: skip
    assert r.status_code == 400 and r.json()["error"]["param"] == "pages"
    assert r2.status_code == 400 and r2.json()["error"]["param"] == "files[0].pages"


SHORT = ["FACTURE F-2026-042 Client Dupont", "Total TTC 1 240,00 EUR", "IBAN FR76 9999 0000"]


def test_short_pdf_pages_with_a_text_layer_are_read_not_scanned(tmp_path):
    from birds.harness.tools.files import _pdf, pdf_pages, pdf_scanned

    p = tmp_path / "f.pdf"
    p.write_bytes(text_pdf(SHORT))
    assert pdf_scanned(pdf_pages(p)) == []
    text = _pdf(p)
    assert "[page 2]\nTotal TTC 1 240,00 EUR" in text and "could not be read" not in text


# ------------------------------------------------------------------ streaming


def _endpoint(app, path):
    return next(r for r in app.routes if getattr(r, "path", "") == path).endpoint


def _request(app, key, body: dict):
    from starlette.requests import Request

    raw = json.dumps(body).encode()
    scope = {"type": "http", "method": "POST", "path": "/api/v1/run", "query_string": b"", "app": app,
             "client": ("127.0.0.1", 1), "headers": [(b"authorization", f"Bearer {key}".encode()),
                                                     (b"content-type", b"application/json")]}  # fmt: skip

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    return Request(scope, receive)


def _wait(cond, seconds=5.0):
    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < seconds:
        time.sleep(0.02)
    return cond()


def test_a_stream_dropped_before_its_body_releases_the_slot_and_settles():
    """Starlette never iterates the body when the client left before the first byte: the run must still end."""
    app, key = make_app(Scripted([answer("ok"), usage(10, 10)]), balance=1000)
    api = app.state.api

    async def go():
        resp = await _endpoint(app, "/api/v1/run")(_request(app, key, {**RUN, "stream": True}))
        assert isinstance(resp, api_v1.GuardedStream)
        await asyncio.to_thread(_wait, lambda: not api.running)

    asyncio.run(go())
    assert api.running == {}
    assert [x["reason"] for x in api.wallet.ledger] == ["hold", "settle_refund"]


def test_a_stream_whose_first_send_fails_cancels_and_refunds():
    app, key = make_app(Scripted(["WAIT_CANCEL", answer("never"), usage(10, 10)]), balance=1000)
    api = app.state.api

    async def go():
        resp = await _endpoint(app, "/api/v1/run")(_request(app, key, {**RUN, "stream": True}))

        async def send(_msg):
            raise OSError("client gone")

        async def receive():
            await asyncio.sleep(10)

        from starlette.requests import ClientDisconnect

        with pytest.raises((OSError, ClientDisconnect)):
            await resp({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send)
        await asyncio.to_thread(_wait, lambda: not api.running)

    asyncio.run(go())
    assert api.running == {} and api.wallet.balances[OWNER] == 1000  # cancelled before an answer: refunded


def test_run_started_and_result_share_one_id():
    app, key = make_app(Scripted([answer("ok"), usage(10, 10)], [answer("ok"), usage(10, 10)]))
    with TestClient(app) as c:
        evs = sse(c.post("/api/v1/run", json={**RUN, "stream": True}, headers=auth(key)))
        chunks = sse(c.post("/api/v1/chat/completions", headers=auth(key),
                            json={"messages": [{"role": "user", "content": "x"}], "stream": True}))  # fmt: skip
    started = next(e for e in evs if e.get("type") == "run.started")
    result = next(e for e in evs if e.get("type") == "result")["result"]
    assert started["id"] == result["id"]
    ids = {ch["id"] for ch in chunks}
    assert len(ids) == 1 and next(iter(ids)).startswith("chatcmpl-")
    assert next(iter(ids)) == "chatcmpl-" + chunks[-1]["bird"]["id"].split("_", 1)[1]


# ------------------------------------------------------------------ admission


def test_any_x_bird_header_is_refused_and_the_french_message_reads_well():
    app, key = make_app(Scripted())
    with TestClient(app) as c:
        r = c.get("/api/v1/me", headers=auth(key, **{"x-bird-foo": "1"}))
        b = c.get("/api/v1/me", headers=auth(key, Origin="https://evil.example"))
    assert r.status_code == 400 and r.json()["error"]["code"] == "unsupported_header"
    assert "L'API s'appelle de serveur à serveur" in b.json()["error"]["message"]


def test_shared_minute_counter_fails_closed_for_live_keys():
    app, key = make_app(Scripted())

    class Down:
        def pipeline(self, *_):
            raise ConnectionError("down")

    app.state.api.minute_store = Down()
    with TestClient(app) as c:
        r = c.get("/api/v1/me", headers=auth(key))
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"


def test_address_limit_comes_before_any_key_lookup():
    from birds.web.server import RateLimiter

    app, _ = make_app(Scripted())
    api = app.state.api
    api.ip_window = RateLimiter(3)
    calls = []
    real = api.key_store.check
    api.key_store.check = lambda h: calls.append(h) or real(h)
    with TestClient(app) as c:
        codes = [c.get("/api/v1/me", headers=auth(new_key())).status_code for _ in range(6)]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429, 429] and len(calls) == 3


def test_unknown_keys_never_evict_the_keys_in_use():
    store = MemoryKeyStore(beta={OWNER})
    key = new_key()
    store.issue(OWNER, key_hash("p", key), key[:17], "t", "live", None)
    checker = KeyChecker(store, "p")
    assert checker.check(key).known
    seen = []
    real = store.check
    store.check = lambda h: seen.append(h) or real(h)
    for _ in range(3000):
        checker.check(new_key())
    seen.clear()
    assert checker.check(key).known and seen == []  # still cached
    assert len(checker._misses) <= 2000


def test_compat_max_tokens_error_names_the_callers_field():
    app, key = make_app(Scripted())
    with TestClient(app) as c:
        r = c.post("/api/v1/chat/completions", headers=auth(key),
                   json={"messages": [{"role": "user", "content": "x"}], "max_tokens": 10**6})  # fmt: skip
    assert r.status_code == 400 and r.json()["error"]["param"] == "max_tokens"


# ------------------------------------------------------------------ grounding (the real harness)


class _Tok:
    def apply_chat_template(self, messages, tools=None, **_):
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages})


def _call(path: str) -> str:
    return f"<tool_call>\n<function=read_file>\n<parameter=path>\n{path}\n</parameter>\n</function>\n</tool_call>"


def _run(outputs, path, body):
    app, key = make_app(HarnessBackend(FakeClient(list(outputs)), _Tok()))
    with TestClient(app) as c:
        return c.post(path, json={"reasoning": "colibri", **body}, headers=auth(key))


PDF = {"name": "facture.pdf", "data": b64(text_pdf(INVOICE))}
SCHEMA = {"type": "object", "properties": {"numero": {"type": "string"}, "total_ttc": {"type": "number"},
                                           "date": {"type": "string"}, "payee": {"type": "boolean"}}}  # fmt: skip


def test_a_wrong_value_citing_a_real_quote_is_not_verified():
    out = json.dumps({"data": {"numero": "F-9999-999", "total_ttc": 99999.0, "date": "2026-11-03", "payee": False},
                      "citations": {"/numero": [{"file": "facture.pdf", "page": 1, "quote": "FACTURE F-2026-042"}],
                                    "/total_ttc": [{"file": "facture.pdf", "page": 2, "quote": "Total TTC 1 240,00 EUR"}],
                                    "/date": [{"file": "facture.pdf", "page": 1, "quote": "du 3 novembre 2026"}],
                                    "/payee": [{"file": "facture.pdf", "page": 3,
                                                "quote": "Conditions : paiement a 30 jours"}]}})  # fmt: skip
    r = _run([_call("facture.pdf"), out], "/api/v1/documents/extract", {"files": [PDF], "schema": SCHEMA})
    got = r.json()
    assert r.status_code == 200, r.text
    assert got["data"] == {"numero": None, "total_ttc": None, "date": "2026-11-03", "payee": False}
    assert set(got["unverified"]) == {"/numero", "/total_ttc"} and "value_not_in_quote" in got["warnings"]
    assert got["citations"]["/total_ttc"][0] == {"file": "facture.pdf", "page": 2, "quote": "Total TTC 1 240,00 EUR",
                                                 "verified": False, "value_in_quote": False}  # fmt: skip
    assert got["citations"]["/date"][0]["value_in_quote"] is True
    assert got["citations"]["/payee"][0]["value_in_quote"] is None  # a boolean: not told by the words


def test_ask_with_a_figure_absent_from_its_pages_is_not_found():
    out = json.dumps({"answer": "Le total est 5 000 EUR", "found": True,
                      "citations": [{"file": "facture.pdf", "page": 1, "quote": "FACTURE F-2026-042"}]})  # fmt: skip
    r = _run([_call("facture.pdf"), out], "/api/v1/documents/ask", {"files": [PDF], "question": "Total ?"})
    got = r.json()
    assert got["found"] is False and "5 000" not in got["answer"] and "answer_unsupported" in got["warnings"]
    good = json.dumps({"answer": "1 240,00 EUR TTC", "found": True,
                       "citations": [{"file": "facture.pdf", "page": 2, "quote": "Total TTC 1 240,00 EUR"}]})  # fmt: skip
    r = _run([_call("facture.pdf"), good], "/api/v1/documents/ask", {"files": [PDF], "question": "Total ?"})
    assert r.json()["found"] is True and "answer_unsupported" not in r.json()["warnings"]
