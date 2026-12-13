"""Authenticated Academy sync through the actual chat sign-in and a mock Supabase transport."""

from __future__ import annotations

import time

import httpx
import pytest

pytest.importorskip("fastapi")

from fake_supabase import FakeSupabase
from fastapi.testclient import TestClient

from birds.web import academy_cert as cert
from birds.web.academy_content import content
from tests.test_academy_cert import pass_quiz
from tests.test_accounts import EMAIL, KEY, make, sign_in

PATH = "/api/academy/progress"
EMPTY = {"v": 1, "seen": {}, "done": [], "receipts": {}, "exam": ""}
A, B = "decouvrir.une-idee", "langage.jetons"


class AcademyDB(FakeSupabase):
    def __init__(self):
        super().__init__(fixed_code="123456")
        self.rows = {}
        self.calls = []
        self.failure = None

    def rpc(self, name, a):
        if name != "bird_academy_progress":
            return super().rpc(name, a)
        self.calls.append(a)
        if self.failure is not None:
            return self.failure
        owner = a["p_uid"]
        assert owner in self.users
        rev, epoch, progress = self.rows.get(owner, (0, 0, None))
        conflict = False
        if a["p_op"] != "get":
            if (a["p_rev"], a["p_epoch"]) != (rev, epoch):
                conflict = True
            else:
                rev += 1
                epoch += int(a["p_op"] == "delete")
                progress = a["p_progress"]
                self.rows[owner] = rev, epoch, progress
        return httpx.Response(200, json=dict(rev=rev, epoch=epoch, progress=progress, conflict=conflict))


def guard(snapshot):
    return {k: snapshot[k] for k in ("account", "rev", "epoch")}


def test_guest_discovers_only_available_methods_and_cannot_write():
    for options, enabled, providers, email in (
        ({"accounts": False}, False, [], False),
        ({"sso_providers": ("google", "azure")}, True, ["google", "azure"], False),
        ({}, True, [], True),
    ):
        app, db = make(AcademyDB(), **options)
        with TestClient(app) as c:
            r = c.get(PATH)
            assert "no-store" in r.headers["cache-control"]
            assert r.json() == {"signed_in": False, "enabled": enabled, "providers": providers, "email_code": email}
            for method in ("PUT", "DELETE"):
                assert c.request(method, PATH, json={}).status_code == 401
            assert not db.calls


def test_two_chat_sessions_resume_and_merge_without_resurrecting_reset_progress():
    app, db = make(AcademyDB())
    with TestClient(app) as first, TestClient(app) as second:
        for c in (first, second):
            assert sign_in(c).status_code == 200
            assert c.get("/api/auth/me").json()["account"]["email"] == EMAIL
        r = first.get(PATH)
        assert "no-store" in r.headers["cache-control"]
        begin = r.json()
        assert begin["signed_in"] and begin["rev"] == begin["epoch"] == 0
        assert begin["progress"] == EMPTY and second.get(PATH).json() == begin
        assert EMAIL not in r.text and next(iter(db.users)) not in r.text
        assert not db.rows
        one = {**EMPTY, "seen": {A: 120}, "done": [A]}
        first_save = first.put(PATH, json={**guard(begin), "progress": one}).json()
        assert first_save == {**begin, "rev": 1, "progress": one}
        assert second.get(PATH).json() == first_save
        stale = second.put(PATH, json={**guard(begin), "progress": {**EMPTY, "seen": {B: 140}}})
        assert stale.status_code == 409 and stale.json() == first_save
        both = {**one, "seen": {A: 120, B: 140}}
        merged = second.put(PATH, json={**guard(stale.json()), "progress": both}).json()
        assert merged["rev"] == 2 and first.get(PATH).json()["progress"] == both
        old_reset = first.request("DELETE", PATH, json=guard(first_save))
        assert old_reset.status_code == 409 and old_reset.json() == merged
        reset = first.request("DELETE", PATH, json=guard(merged)).json()
        assert reset == {**begin, "rev": 3, "epoch": 1}
        stale = second.put(PATH, json={**guard(merged), "progress": both})
        assert stale.status_code == 409 and stale.json() == reset
        assert second.get(PATH).json() == reset
        assert db.rows[next(iter(db.users))] == (3, 1, None)


def test_user_switch_origin_and_private_fields_do_not_reach_store():
    app, db = make(AcademyDB())
    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        prev = guard(c.get(PATH).json())
        assert c.post("/api/auth/logout").status_code == 200
        assert c.put(PATH, json={**prev, "progress": EMPTY}).status_code == 401
        assert sign_in(c, "other@example.org").status_code == 200
        now = guard(c.get(PATH).json())
        assert now["account"] != prev["account"]
        reads = len(db.calls)
        for method in ("PUT", "DELETE"):
            assert c.request(method, PATH, json=prev).status_code == 403
            assert c.request(method, PATH, json=now, headers={"Origin": "https://other.invalid"}).status_code == 403
        assert c.put(PATH, content=b" " * 16385).status_code == 413
        for extra in (
            {"name": "Private Name"},
            {"check": {A: [0]}},
            {"pledges": []},
            {"cert": "secret"},
            {"seen": {A: True}},
            {"done": [[1]]},
            {"v": True},
            {"answers": [1]},
        ):
            assert c.put(PATH, json={**now, "progress": {**EMPTY, **extra}}).status_code == 400
        for extra in ({"p_uid": next(iter(db.users))}, {"epoch": False}, {"rev": 1 << 53}):
            assert c.put(PATH, json={**now, "progress": EMPTY, **extra}).status_code == 400
        assert len(db.calls) == reads and not db.rows


def test_only_published_marks_and_signed_unexpired_passes_can_sync():
    app, db = make(AcademyDB())
    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        begin = guard(c.get(PATH).json())
        course = pass_quiz(c, content(), "decouvrir")
        # Legacy devices can still sync an existing exam receipt. New devices may omit it.
        exam = cert.sign({"k": "exam", "s": 25, "n": 30, "iat": int(time.time())}, cert.derive_key(KEY))
        old = cert.sign(
            {"k": "course", "c": "usage", "s": 10, "n": 10, "iat": int(time.time()) - cert.RECEIPT_TTL - 60},
            cert.derive_key(KEY),
        )
        data = {
            "v": 1,
            "seen": {A: 220, "unknown.ignored": 321},
            "done": [A, A, "unknown.ignored"],
            "receipts": {"decouvrir": course, "usage": old, "langage": course, "limites": exam, "travail": "fake"},
            "exam": exam,
        }
        expected = {**EMPTY, "seen": {A: 220}, "done": [A], "receipts": {"decouvrir": course}, "exam": exam}
        assert c.put(PATH, json={**begin, "progress": data}).json()["progress"] == expected
        assert db.calls[-1]["p_progress"] == expected
        assert c.get(PATH).json()["progress"] == expected
        # A stored pass can expire between visits. Recheck even on read.
        db.rows[next(iter(db.users))] = (2, 0, {**data, "exam": course})
        read = c.get(PATH).json()
        assert read["progress"] == {**expected, "exam": ""}
        no_exam = {field: value for field, value in data.items() if field != "exam"}
        written = c.put(PATH, json={**guard(read), "progress": no_exam})
        assert written.status_code == 200 and written.json()["progress"] == {**expected, "exam": ""}


def test_write_needs_the_requested_progress_and_new_counters_before_acknowledgement():
    app, db = make(AcademyDB())
    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        begin = guard(c.get(PATH).json())
        edited = {**EMPTY, "seen": {A: 120}, "done": [A]}
        # A stale snapshot can be perfectly readable and still not acknowledge this write.
        for method, rev, epoch, snapshot in (
            ("PUT", 0, 0, edited),
            ("PUT", 1, 1, edited),
            ("PUT", 1, 0, EMPTY),
            ("PUT", 1, 0, None),
            ("DELETE", 1, 0, None),
            ("DELETE", 1, 1, edited),
        ):
            db.failure = httpx.Response(200, json={"rev": rev, "epoch": epoch, "conflict": False, "progress": snapshot})
            data = {**begin, "progress": edited} if method == "PUT" else begin
            reply = c.request(method, PATH, json=data)
            assert reply.status_code == 503 and reply.json()["detail"]["code"] == "progress_unavailable"
        db.failure = None
        written = c.put(PATH, json={**begin, "progress": edited})
        assert written.status_code == 200 and written.json()["progress"] == edited
        cleared = c.request("DELETE", PATH, json=guard(written.json()))
        assert cleared.status_code == 200 and cleared.json()["progress"] == EMPTY


def test_storage_failure_is_not_an_empty_snapshot_or_a_guest():
    app, db = make(AcademyDB())
    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        begin = guard(c.get(PATH).json())
        for failure in (
            httpx.Response(404, json={"message": "missing RPC"}),
            httpx.Response(200, json={"rev": 0, "epoch": 0, "conflict": False}),
            httpx.Response(200, json={"rev": 1, "epoch": 0, "conflict": False, "progress": {"v": 2}}),
        ):
            db.failure = failure
            assert c.get(PATH).status_code == 503
            assert c.put(PATH, json={**begin, "progress": EMPTY}).status_code == 503
            assert c.request("DELETE", PATH, json=begin).status_code == 503
