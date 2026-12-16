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
        # The shared window does not know when a place frees: it promises no wait it cannot keep.
        assert "retry-after" not in r.headers and "retry_after" not in r.json()["detail"]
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


def whole(c, raw, **headers):
    tid = None
    for i in range((len(raw) + up.PART_BYTES - 1) // up.PART_BYTES):
        tid = send(c, part(raw, i, tid))
    return tid


def uploads(raw):
    return [s for s in raw.sessions.values() if s["owner"].startswith(up.VAULT)]


def test_same_file_sent_again_joins_the_stored_copy_without_storing_or_counting_it(monkeypatch):
    monkeypatch.setattr(up, "STARTS_PER_MINUTE", 1)
    shared = MemoryCalls()
    first, backend = instance(shared)
    second, _ = instance(shared)
    raw = b"%PDF-1.6".ljust(2 * up.PART_BYTES + 5, b"x")
    with TestClient(first) as c, TestClient(second) as other_worker, TestClient(second) as stranger:
        tid = whole(c, raw)
        assert len(shared.calls) == 3 and len(uploads(shared)) == 1
        other_worker.cookies.update(c.cookies)
        for client in (c, other_worker, c):  # later turns after a reload, on any worker: one small request each
            again = client.post(URL, json=part(raw))
            assert again.status_code == 200, again.text[:200]
            got = again.json()
            assert got["upload_id"] == tid and got["complete"] is True
            assert up.TTL - 60 < got["expires_in"] <= up.TTL
        assert len(shared.calls) == 3 and len(uploads(shared)) == 1
        assert chat(c, reference(tid)).status_code == 200
        assert base64.b64decode(backend.attachments[0][0]["content"]) == raw
        # Other bytes under the same name and size are another file. It is a new start: counted.
        refused(c.post(URL, json=part(raw[:-1] + b"y")), 429, "rate_limited")
        # Nobody else joins it, whatever they claim: another visitor starts their own (and is counted).
        refused(stranger.post(URL, json=part(raw)), 429, "rate_limited")
        refused(stranger.post(URL, json=part(raw, 1, tid)), 410)


def test_unfinished_copy_is_continued_and_one_about_to_expire_or_damaged_is_not_joined():
    app, backend = instance()
    store = app.state.engine["store"]
    raw = b"%PDF-1.6".ljust(up.PART_BYTES + 5, b"x")
    with TestClient(app) as c:
        tid = send(c, part(raw))
        got = c.post(URL, json=part(raw)).json()  # the first part again, before the second one arrived
        assert got["upload_id"] == tid and "complete" not in got
        assert send(c, part(raw, 1, tid)) == tid
        assert c.post(URL, json=part(raw)).json()["complete"] is True
        # Four minutes left: a message sent now could lose it while the model reads. A new copy, with a full life.
        store.update_session(tid, lambda row: dict(row, exp=int(up.time.time()) + 240))
        fresh = c.post(URL, json=part(raw)).json()
        assert fresh["upload_id"] != tid and "complete" not in fresh and fresh["expires_in"] > up.TTL - 60
        assert chat(c, reference(tid)).status_code == 200  # the older reference works until its own end
        # A copy whose bytes do not match its checksum is refused and never joined again.
        other = b"%PDF-1.6".ljust(up.PART_BYTES + 9, b"z")
        bad = send(c, part(other))
        send(c, part(other, 1, bad, content=base64.b64encode(b"y" * 9).decode()))
        assert c.post(URL, json=part(other)).json()["upload_id"] == bad
        refused(chat(c, reference(bad)), 422)
        again = c.post(URL, json=part(other)).json()
        assert again["upload_id"] != bad and "complete" not in again
        assert send(c, part(other, 1, again["upload_id"])) == again["upload_id"]
        assert chat(c, reference(again["upload_id"])).status_code == 200
        assert base64.b64decode(backend.attachments[-1][0]["content"]) == other


def test_part_limit_is_per_account_not_per_shared_address(monkeypatch):
    from tests.test_accounts import make, sign_in

    monkeypatch.setattr(up, "PARTS_PER_MINUTE", 3)
    monkeypatch.setattr(up, "ADDRESS_PER_MINUTE", 8)
    app, _ = make()
    app.state.engine["store"] = EngineStore(MemoryCalls(), RING)
    raw = b"%PDF-1.6".ljust(2 * up.PART_BYTES + 5, b"x")
    with TestClient(app, base_url=SITE) as one, TestClient(app, base_url=SITE) as two, \
            TestClient(app, base_url=SITE) as guest:
        assert sign_in(one).status_code == 200
        assert sign_in(two, email="other@example.org").status_code == 200
        whole(one, raw)
        whole(two, raw)  # a colleague behind the same address is not slowed down by the first
        r = one.post(URL, json=part(raw))
        refused(r, 429, "rate_limited")
        assert 1 <= int(r.headers["retry-after"]) <= 60 and r.json()["detail"]["retry_after"] <= 60
        assert send(guest, part(raw))  # visitors keep their own window, by address
        r = guest.post(URL, json=part(raw))
        refused(r, 429, "rate_limited")  # the address's ceiling, accounts included, still bounds what is read


def test_visitor_over_the_address_limit_is_refused_before_the_body_is_read(monkeypatch):
    monkeypatch.setattr(up, "PARTS_PER_MINUTE", 3)
    app, _ = instance()
    seen = []
    real = up.Part.model_validate_json
    monkeypatch.setattr(up.Part, "model_validate_json", lambda raw: seen.append(len(raw)) or real(raw))
    with TestClient(app) as c:
        tid = send(c, part())
        for _ in range(2):
            send(c, part(tid=tid))
        assert len(seen) == 3
        r = c.post(URL, content=b"{" + b" " * 2_000_000, headers={"content-type": "application/json"})
        refused(r, 429, "rate_limited")
        assert 1 <= int(r.headers["retry-after"]) <= 60
        assert len(seen) == 3  # refused unread, as before: not parsed, not stored


def test_only_a_refused_stored_reference_is_marked_for_one_resend():
    app, _ = instance()
    raw = b"%PDF-1.6".ljust(up.PART_BYTES + 9, b"z")
    with TestClient(app) as c:
        tid = send(c, part(raw))
        r = chat(c, reference(tid))  # a part is missing
        refused(r, 422)
        assert r.json()["detail"]["upload"] is True
        send(c, part(raw, 1, tid))
        broken = {"name": "extra.pdf", "encoding": "base64", "content": "="}
        r = chat(c, broken, reference(tid))  # the file sent inline is the broken one
        refused(r, 422)
        assert "upload" not in r.json()["detail"]
        c.cookies.clear()
        r = chat(c, reference(tid))
        refused(r, 410)
        assert r.json()["detail"]["upload"] is True


def test_day_quota_is_said_at_the_first_part_before_the_document_travels():
    app, backend = instance(anon_daily_messages=1, signing="configured")
    raw = b"%PDF-1.6".ljust(2 * up.PART_BYTES + 5, b"x")
    with TestClient(app, base_url=SITE) as c:
        tid = whole(c, raw)
        assert chat(c, reference(tid)).status_code == 200
        stored = len(app.state.engine["store"].raw.calls)
        other = raw[:-1] + b"y"
        r = c.post(URL, json=part(other))
        assert r.status_code == 429 and r.json()["detail"]["code"] == "quota_reached", r.text[:200]
        assert r.json()["detail"]["quota"]["messages"]["remaining"] == 0 and int(r.headers["retry-after"]) > 0
        assert len(app.state.engine["store"].raw.calls) == stored and len(backend.attachments) == 1
        r = c.post(URL, json=part(raw))  # the file already stored is not a way around either
        assert r.status_code == 429 and r.json()["detail"]["code"] == "quota_reached"
        # The next part of a turn already counted (a long task's slice) may send its documents again.
        assert c.post(URL, json=part(other), headers={up.CONTINUES: "1"}).status_code == 200
        # The look ahead charges nothing and decides nothing: /api/chat still refuses the new message.
        r = chat(c, reference(tid))
        assert r.status_code == 429 and r.json()["detail"]["code"] == "quota_reached"


def test_expired_copy_leaves_the_store_at_its_expiry_not_a_day_later():
    from pathlib import Path

    now = [1_800_000_000.0]
    raw = MemoryCalls(clock=lambda: now[0])
    store = EngineStore(raw, RING)
    vault, turn = up.VAULT + "a" * 32, "u-" + "b" * 32
    store.create_session(dict(tid="a" * 26, owner=vault, kind=up.KIND, exp=int(now[0]) + up.TTL))
    store.put_call(vault, "a" * 26, "part-0", {"content": "YWI="})
    store.create_session(dict(tid="b" * 26, owner=turn, kind="turn", exp=int(now[0]) + 600))
    now[0] += up.TTL + 60
    store.create_session(dict(tid="c" * 26, owner=turn, kind="turn", exp=int(now[0]) + 600))
    assert "a" * 26 in raw.sessions  # a read that started in time may still be finishing
    now[0] += 120
    store.create_session(dict(tid="d" * 26, owner=turn, kind="turn", exp=int(now[0]) + 600))
    assert "a" * 26 not in raw.sessions and not raw.calls
    assert "b" * 26 in raw.sessions  # an engine turn keeps its 24 hours
    sql = (Path(__file__).resolve().parents[1]
           / "deploy/supabase/migrations/20261216120000_chat_upload_expiry.sql").read_text()
    assert f"x.owner like '{up.VAULT}%' and x.exp < now() - interval '2 minutes'" in sql
    assert "after insert on engine.sessions" in sql and "for each statement" in sql
    assert "security definer" in sql and "set search_path = ''" in sql
    assert "revoke all on function engine.drop_expired_uploads() from public, anon, authenticated" in sql
    assert "bird_engine_calls" not in sql.split("create index", 1)[1]  # the entry point is not redefined
    # The scheduled purge applies the same rule: the function of 0026 with that single difference.
    folder = Path(__file__).resolve().parents[1] / "deploy/supabase/migrations"
    old = (folder / "0026_engine_calls.sql").read_text()
    old = old[old.index("create or replace function public.bird_engine_calls"):]
    new = (folder / "20261216150000_engine_purge_expired_uploads.sql").read_text()
    new = new[new.index("create or replace function public.bird_engine_calls"):]
    rule = f"""
     where x.created_at < now() - interval '24 hours'
        or (x.owner like '{up.VAULT}%' and x.exp < now() - interval '2 minutes');"""
    assert rule in new and new.replace(rule, " where x.created_at < now() - interval '24 hours';") == old
    raw.sessions["a" * 26] = dict(raw.sessions["b" * 26], tid="a" * 26, owner=vault, exp=int(now[0]) - 121)
    assert store.purge() == 1 and "a" * 26 not in raw.sessions and "b" * 26 in raw.sessions


def test_account_day_quota_is_said_at_the_first_part_for_that_account_only():
    from tests.test_accounts import make, sign_in

    app, _ = make(user_daily_messages=1)
    app.state.engine["store"] = EngineStore(MemoryCalls(), RING)
    with TestClient(app, base_url=SITE) as one, TestClient(app, base_url=SITE) as two:
        assert sign_in(one).status_code == 200
        assert sign_in(two, email="other@example.org").status_code == 200
        tid = send(one, part())
        assert chat(one, reference(tid)).status_code == 200
        r = one.post(URL, json=part(b"%PDF-1.6 another document"))
        assert r.status_code == 429 and r.json()["detail"]["code"] == "quota_reached", r.text[:200]
        assert r.json()["detail"]["quota"]["tier"] == "free"
        assert send(two, part(b"%PDF-1.6 another document"))


def test_guest_cookie_is_renewed_by_every_part_and_a_damaged_reference_is_replaced_on_resend():
    app, backend = instance()
    raw = b"%PDF-1.6".ljust(2 * up.PART_BYTES + 5, b"x")
    with TestClient(app, base_url=SITE) as c:
        first = c.post(URL, json=part(raw))
        tid, cookie = first.json()["upload_id"], c.cookies[up.COOKIE]
        for i in (1, 2, 0):  # each later part, and a later message's first part, restarts the 30 minutes
            r = c.post(URL, json=part(raw, i, None if i == 0 else tid))
            assert r.status_code == 200
            assert f"{up.COOKIE}={cookie}" in r.headers["set-cookie"] and f"Max-Age={up.TTL}" in r.headers["set-cookie"]
        # /api/chat answers 422 for a stored copy that cannot be used; sending the file again gives a good one.
        other = b"%PDF-1.6".ljust(up.PART_BYTES + 9, b"z")
        bad = send(c, part(other))
        send(c, part(other, 1, bad, content=base64.b64encode(b"y" * 9).decode()))
        refused(chat(c, reference(bad)), 422)
        good = whole(c, other)
        assert good != bad and chat(c, reference(good)).status_code == 200
        assert base64.b64decode(backend.attachments[-1][0]["content"]) == other
