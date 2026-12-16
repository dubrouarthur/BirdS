"""Chat attachment transfer on two ASGI instances, with a sealed, in-memory shared store."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import re

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from birds.engine.session import new_tid
from birds.engine.store import EngineStore, MemoryCalls, StoreError
from birds.web import chat_upload as up
from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.workspace.crypto import Keyring

URL = "/api/chat/upload"
SITE = "https://bird.test"
NAME = "brochure.pdf"
SAMPLE = b"%PDF-1.6 test data for the transport"
RING = Keyring([("k1", b"s" * 32)])


class ReceivingBackend:
    kind, model, tools = "completions", "fake", []

    def __init__(self):
        self.attachments = []

    def run(self, request, ctx):
        self.attachments.append(request.attachments)
        ctx.emit({"type": "answer", "content": "ok", "files": [], "sources": []})


def instance(raw=None, **options):
    backend = ReceivingBackend()
    app = create_app(Settings(signing_secret=b"test-upload-secret", rate_limit=0, demo_delay=0.0, **options),
                     server_backend=backend)
    app.state.engine["store"] = EngineStore(raw or MemoryCalls(), RING)
    return app, backend


def part(raw=SAMPLE, index=0, tid=None, **overrides):
    data = raw[index * up.PART_BYTES:(index + 1) * up.PART_BYTES]
    rec = dict(name=NAME, size=len(raw), part=index, sha256=hashlib.sha256(raw).hexdigest(),
               content=base64.b64encode(data).decode())
    if tid:
        rec["upload_id"] = tid
    return {**rec, **overrides}


def send(c, body):
    response = c.post(URL, json=body)
    assert response.status_code == 200, response.text[:200]
    assert response.headers["cache-control"] == "no-store"
    tid = response.json()["upload_id"]
    assert re.fullmatch(r"[a-z2-7]{26}", tid)
    return tid


def reference(tid, **extra):
    return {"name": NAME, "encoding": "base64", "content": "", "fresh": True, "upload_id": tid, **extra}


def chat(c, *items):
    return c.post("/api/chat", json={"messages": [{"role": "user", "content": "Résume le document."}],
                                    "attachments": list(items)})


def refused(r, status, code="attachment_invalid"):
    assert r.status_code == status, r.text[:200]
    assert r.json()["detail"]["code"] == code
    assert NAME not in r.text and part()["content"] not in r.text


def test_sealed_pdf_survives_worker_change_and_is_reusable_by_same_visitor():
    pdf = pytest.importorskip("pypdf")
    w = pdf.PdfWriter()
    w.add_blank_page(width=200, height=300)
    w.add_attachment("example.bin", b"v" * 5_300_000)
    buf = io.BytesIO()
    w.write(buf)
    raw = buf.getvalue()
    assert 5_000_000 < len(raw) < 3 * up.PART_BYTES
    shared = MemoryCalls()
    first, _ = instance(shared)
    second, backend = instance(shared)
    with TestClient(first, base_url=SITE) as a, TestClient(second, base_url=SITE) as b:
        result = a.post(URL, json=part(raw))
        assert result.status_code == 200
        assert all(v in result.headers["set-cookie"] for v in ("Secure", "HttpOnly", "SameSite=strict", "Path=/api/chat"))
        tid = result.json()["upload_id"]
        # The id, even from the exact same network address, grants no access.
        refused(b.post(URL, json=part(raw, 1, tid)), 410)
        refused(chat(b, reference(tid)), 410)
        b.cookies.update(a.cookies)
        assert send(b, part(raw, 1, tid)) == tid
        refused(chat(a, reference(tid)), 422)  # incomplete
        assert send(a, part(raw, 2, tid)) == tid
        assert send(b, part(raw, 2, tid)) == tid  # retransmission
        assert len(shared.calls) == 3 and all(row["key_id"] == "k1" for row in shared.calls.values())
        for _ in range(2):
            assert chat(b, reference(tid)).status_code == 200
        assert len(backend.attachments) == 2
        for collection in backend.attachments:
            got, = collection
            assert got["fresh"] and "upload_id" not in got
            original = base64.b64decode(got["content"], validate=True)
            assert original == raw and len(pdf.PdfReader(io.BytesIO(original)).pages) == 1


def test_signed_in_owner_only_across_tabs_and_after_logout():
    from tests.test_accounts import make, sign_in

    app, _ = make()
    app.state.engine["store"] = EngineStore(MemoryCalls(), RING)
    with TestClient(app, base_url=SITE) as user, TestClient(app, base_url=SITE) as other:
        assert sign_in(user).status_code == 200
        assert sign_in(other, email="other@example.org").status_code == 200
        tid = send(user, part())
        assert up.COOKIE not in user.cookies
        refused(chat(other, reference(tid)), 410)
        refused(other.post(URL, json=part(tid=tid)), 410)
        assert chat(user, reference(tid)).status_code == 200
        user.cookies.clear()
        refused(chat(user, reference(tid)), 410)
        assert sign_in(user).status_code == 200
        assert chat(user, reference(tid)).status_code == 200


def test_immutable_parts_checksum_and_metadata_must_match():
    app, backend = instance()
    raw = b"%PDF-1.6".ljust(up.PART_BYTES + 2, b"x")
    with TestClient(app) as c:
        tid = send(c, part(raw))
        for update in ({"size": len(raw) + 1}, {"sha256": "0"*64},
                       {"content": base64.b64encode(b"y" * up.PART_BYTES).decode()}):
            refused(c.post(URL, json=part(raw, 0, tid, **update)), 422)
        send(c, part(raw, 1, tid, content="YWI="))  # valid final length, wrong bytes
        refused(chat(c, reference(tid)), 422)
        refused(c.post(URL, json=part(raw, 1, tid)), 422)  # immutable first write
        refused(c.post(URL, json=part(raw, 0, tid, name="different.pdf")), 410)
        refused(chat(c, reference(tid, name="different.pdf")), 410)
        refused(chat(c, reference(tid, encoding="text")), 422)
        refused(chat(c, reference(tid, content="QUJD")), 422)
        assert not backend.attachments


@pytest.mark.parametrize("reason", ["expired", "revoked", "wrong_kind", "unknown", "changed_cookie"])
def test_foreign_sessions_and_expired_receipts_cannot_be_read_or_written(reason):
    app, backend = instance()
    store = app.state.engine["store"]
    with TestClient(app) as c:
        tid = send(c, part())
        if reason == "expired":
            store.update_session(tid, lambda row: dict(row, exp=0))
        elif reason == "revoked":
            store.revoke(tid)
        elif reason == "wrong_kind":
            store.update_session(tid, lambda row: dict(row, kind="chat_replay"))
        elif reason == "unknown":
            tid = new_tid()
        else:
            c.cookies.clear()
            c.cookies.set(up.COOKIE, "a" * 48 + "." + "b" * 64)
        refused(chat(c, reference(tid)), 410)
        refused(c.post(URL, json=part(tid=tid)), 410)
        assert not backend.attachments


def test_twenty_megabyte_boundary_counts_raw_bytes_including_inline():
    app, backend = instance()
    raw = b"%PDF-1.6".ljust(up.MAX_UPLOAD_BYTES - 1, b"x")
    with TestClient(app) as c:
        tid = None
        for i in range((len(raw) + up.PART_BYTES - 1) // up.PART_BYTES):
            tid = send(c, part(raw, i, tid))
        other = {"name": "extra.pdf", "encoding": "base64", "content": "YWI="}
        refused(chat(c, other, reference(tid)), 413, "attachment_too_long")
        refused(chat(c, dict(other, content="="), reference(tid)), 422)
        assert not backend.attachments
        other["content"] = "YQ=="
        assert chat(c, reference(tid), other).status_code == 200
        assert base64.b64decode(backend.attachments[0][0]["content"]) == raw


def test_shape_and_size_checks_before_any_storage():
    app, _ = instance()
    with TestClient(app) as c:
        denied = c.post(URL, json=part(), headers={"origin": "https://elsewhere.test"})
        refused(denied, 403, "cross_origin")
        for update in ({"size": 0}, {"size": True}, {"name": "../x.pdf"}, {"part": 1},
                       {"part": -1}, {"content": "invalid!"}, {"content": "eA=="},
                       {"sha256": "A"*64}, {"sha256": "0"*64}, {"upload_id": ""}):
            refused(c.post(URL, json=part(**update)), 422)
        refused(c.post(URL, json=part(name="evil.exe")), 415, "attachment_type")
        refused(c.post(URL, json=part(size=up.MAX_UPLOAD_BYTES+1)), 413, "attachment_too_long")
        refused(c.post(URL, content=iter([b" " * up.MAX_REQUEST, b"{}"]),
                       headers={"content-type": "application/json"}), 413, "attachment_too_long")
        assert not app.state.engine["store"].raw.sessions


def test_storage_failure_is_not_a_bad_chat_or_a_success(monkeypatch):
    app, backend = instance()
    with TestClient(app) as c:
        store = app.state.engine["store"]
        app.state.engine["store"] = None
        refused(c.post(URL, json=part()), 503, "server")
        app.state.engine["store"] = store
        tid = send(c, part())

        def unavailable(*args):
            raise StoreError("store_unreachable")

        monkeypatch.setattr(store.raw, "call", unavailable)
        refused(chat(c, reference(tid)), 503, "server")
        refused(c.post(URL, json=part()), 503, "server")
        assert not backend.attachments


def test_access_code_and_shared_limits_even_with_new_cookie(monkeypatch):
    monkeypatch.setattr(up, "STARTS_PER_MINUTE", 1)
    monkeypatch.setattr(up, "PARTS_PER_MINUTE", 2)
    raw = MemoryCalls()
    first, _ = instance(raw, access_code="test")
    second, _ = instance(raw)
    with TestClient(first) as a, TestClient(second) as b:
        refused(a.post(URL, json=part()), 401, "access_code")
        a.headers["x-bird-access"] = "test"
        tid = send(a, part())
        r = b.post(URL, json=part())
        refused(r, 429, "rate_limited")
        assert int(r.headers["retry-after"]) >= 1
        assert send(a, part(tid=tid)) == tid
        refused(a.post(URL, json=part(tid=tid)), 429, "rate_limited")


def test_interrupted_upload_never_starts_a_session_or_a_generation():
    app, backend = instance()
    sent = []

    async def interrupted():
        frames = iter([{"type": "http.request", "body": b'{"name":"unfinished', "more_body": True},
                       {"type": "http.disconnect"}])

        async def receive():
            return next(frames)

        async def send_frame(frame):
            sent.append(frame)

        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
                 "http_version": "1.1", "method": "POST", "scheme": "http", "path": URL,
                 "raw_path": URL.encode(), "query_string": b"", "headers": [(b"content-type", b"application/json")],
                 "client": ("127.0.0.1", 9876), "server": ("testserver", 80)}
        await app(scope, receive, send_frame)

    asyncio.run(interrupted())
    assert sent[0]["status"] == 422
    assert not app.state.engine["store"].raw.sessions and not backend.attachments


def test_revoke_during_read_rechecked_before_exposing_any_bytes(monkeypatch):
    app, backend = instance()
    store = app.state.engine["store"]
    with TestClient(app) as c:
        tid = send(c, part())
        read = store.get_call

        def revoke(*args):
            data = read(*args)
            store.revoke(tid)
            return data

        monkeypatch.setattr(store, "get_call", revoke)
        refused(chat(c, reference(tid)), 410)
        assert not backend.attachments


def test_office_and_runner_types_are_allowed_only_when_available():
    app, _ = instance(runner_url="https://runner.invalid", runner_token="test")
    with TestClient(app) as c:
        for name in ("notes.docx", "sales.xlsx", "rapport.pptx", "registre.xlsm", "extrait.xls", "sources.zip"):
            assert send(c, part(name=name))
    without, _ = instance()
    with TestClient(without) as c:
        refused(c.post(URL, json=part(name="sources.zip")), 415, "attachment_type")
