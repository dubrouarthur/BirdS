"""Private partner programs through the existing admin and learner sessions, with no external accounts."""

from __future__ import annotations

import base64
import io
import json
import re
import time
from uuid import uuid4

import httpx
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("PIL")

from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from birds.web import academy_cert as cert
from birds.web import academy_programs as programs
from birds.web.academy_content import content
from birds.web.academy_programs import ADMIN, PUBLIC
from tests.test_academy_cert import pass_quiz, payload, right_answers
from tests.test_academy_programs_sql import LOGO, PG, query, rpc
from tests.test_academy_progress import PATH, AcademyDB
from tests.test_accounts import KEY, make, sign_in
from tests.test_admin import CODE, WRITE, signed

FIXTURE = {"partner": "Atelier fictif", "title": "Parcours test", "logo": LOGO, "courses": ["usage", "decouvrir"]}


class ProgramDB(AcademyDB):
    """The mock deliberately sends extra columns. Neither console nor learner should see them."""

    def __init__(self):
        super().__init__()
        self.program = {
            **FIXTURE,
            "id": str(uuid4()),
            "active": True,
            "enrolled": 12,
            "has_code": True,
            "created_at": "2026-01-01T10:00:00Z",
            "code_hash": "hidden",
            "email": "hidden",
        }
        self.ops = []

    def rpc(self, name, a):
        if name != "bird_academy_programs":
            return super().rpc(name, a)
        self.ops.append(a)
        if self.failure:
            return self.failure
        if a["p_op"] == "list":
            return httpx.Response(200, json={"programs": [self.program], "total": 1})
        return httpx.Response(200, json={"program": self.program} if a["p_op"] != "leave" else {"program": None})


def image_uri(fmt, size=(650, 200), **kwargs):
    output = io.BytesIO()
    image = Image.new("RGB", size, "#006f69")
    image.save(output, format=fmt, **kwargs)
    return "data:image/" + fmt.lower() + ";base64," + base64.b64encode(output.getvalue()).decode()


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_logo_rebuilt_as_small_still_png_without_metadata(fmt):
    info = PngImagePlugin.PngInfo()
    info.add_text("author", "not for publication")
    result = programs._logo(image_uri(fmt, pnginfo=info))
    assert result.startswith(programs.PNG_PREFIX)
    raw = base64.b64decode(result.split(",")[1])
    assert len(raw) <= programs.MAX_PNG
    with Image.open(io.BytesIO(raw)) as im:
        assert im.format == "PNG" and max(im.size) == 288 and not im.info


def test_admin_gate_origin_public_fields_rotation_and_no_secret_in_storage_or_audit(capsys):
    app, db = make(ProgramDB(), admin_code=CODE)
    with TestClient(app) as c:
        assert c.get(ADMIN).status_code == 401
        assert sign_in(c).status_code == 200
        assert c.post(ADMIN, headers=WRITE, json=FIXTURE).status_code == 401
        signed(c)
        assert c.post(ADMIN, json=FIXTURE).status_code == 403
        assert c.post(ADMIN, headers={**WRITE, "Origin": "https://external.invalid"}, json=FIXTURE).status_code == 403
        assert not db.ops
        row = c.post(ADMIN, headers=WRITE, json=FIXTURE)
        assert row.status_code == 200 and "no-store" in row.headers["cache-control"]
        code = row.json()["code"]
        assert re.fullmatch(r"[A-Z0-9]{4}(-[A-Z0-9]{4}){3}", code)
        args = db.ops[-1]["p_args"]
        assert args["hash"] == programs._digest(KEY, code) and "code" not in args
        assert args["courses"] == FIXTURE["courses"] and "hidden" not in row.text
        pid = row.json()["program"]["id"]
        assert c.post(f"{ADMIN}/{pid}/rotate").status_code == 403
        new = c.post(f"{ADMIN}/{pid}/rotate", headers=WRITE, json={}).json()["code"]
        assert new != code
        for action in ("revoke", "pause", "resume"):
            result = c.post(f"{ADMIN}/{pid}/{action}", headers=WRITE, json={})
            assert result.status_code == 200 and "code" not in result.json()
        assert c.post(f"{ADMIN}/{pid}/modify", headers=WRITE, json={}).status_code == 404
        listing = c.get(ADMIN + "?page=2")
        assert listing.json()["page"] == 2 and listing.json()["size"] == 20
        assert len(listing.json()["courses"]) == 8 and db.ops[-1]["p_args"]["offset"] == 20
        assert all(op["p_uid"] is None for op in db.ops)
        text = listing.text + json.dumps(db.ops) + capsys.readouterr().out
        assert all(s not in text for s in (code, new, "hidden", "camille@example.org"))


def test_admin_rejects_bad_uploads_invalid_courses_and_client_controlled_fields():
    app, db = make(ProgramDB(), admin_code=CODE)
    with TestClient(app) as c:
        signed(c)
        for logo in (
            "https://external.invalid/a.jpg",
            "data:image/svg+xml;base64,PHN2Zy8+",
            "data:image/png;base64,%",
            LOGO.replace("/png", "/jpeg"),
            image_uri("PNG", (4097, 1)),
            image_uri("PNG", save_all=True, append_images=[Image.new("RGB", (650, 200), "#ed2d3e")]),
        ):
            r = c.post(ADMIN, headers=WRITE, json={**FIXTURE, "logo": logo})
            assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_logo"
        oversized = programs.PNG_PREFIX + base64.b64encode(b"a" * (programs.MAX_UPLOAD + 1)).decode()
        assert c.post(ADMIN, headers=WRITE, json={**FIXTURE, "logo": oversized}).status_code == 413
        for fields in (
            {"courses": []},
            {"courses": ["usage", "usage"]},
            {"courses": ["unknown"]},
            {"partner": "<img>"},
            {"title": "\u202eXy"},
            {"code": "preset"},
            {"active": False},
        ):
            assert c.post(ADMIN, headers=WRITE, json={**FIXTURE, **fields}).status_code == 400
        assert not db.ops


def test_membership_guard_uses_chat_session_and_hides_admin_fields():
    app, db = make(ProgramDB(), admin_code=CODE)
    with TestClient(app) as c:
        signed(c)
        assert c.get(PUBLIC).status_code == 401
        assert c.post(PUBLIC + "/join", json={}).status_code == 401
        sign_in(c)
        tag = c.get(PATH).json()["account"]
        for method, suffix in (("POST", "/join"), ("POST", "/certificate"), ("DELETE", "")):
            assert c.request(method, PUBLIC + suffix, json={"account": "other"}).status_code == 403
            assert c.request(method, PUBLIC + suffix, headers={"Origin": "https://external.invalid"}).status_code == 403
        assert c.post(PUBLIC + "/join", json={"account": tag, "code": "oops"}).status_code == 400
        assert not db.ops
        code = programs._code()
        joined = c.post(PUBLIC + "/join", json={"account": tag, "code": code.lower().replace("-", " ")})
        assert joined.status_code == 200 and joined.json()["account"] == tag
        assert set(joined.json()["program"]) == set(programs.PROGRAM_FIELDS)
        assert db.ops[-1] == {
            "p_op": "join",
            "p_uid": next(iter(db.users)),
            "p_args": {"hash": programs._digest(KEY, code)},
        }
        assert c.get(PUBLIC).json() == joined.json()
        assert c.request("DELETE", PUBLIC, json={"account": tag, "id": db.program["id"]}).json()["program"] is None
        db.failure = httpx.Response(404, json={"message": "missing RPC"})
        assert c.get(PUBLIC).status_code == 503


def test_attestation_requires_all_current_account_passes_and_is_distinct_from_public_exam(monkeypatch):
    app, db = make(ProgramDB())
    with TestClient(app) as c, TestClient(app) as other, TestClient(app) as guest:
        sign_in(c)
        sign_in(other, "another@example.org")
        tag = c.get(PATH).json()["account"]
        data = {"account": tag, "program_id": db.program["id"], "name": "Anne Exemple", "lang": "fr"}
        one = pass_quiz(c, content(), "usage")
        two = pass_quiz(c, content(), "decouvrir")
        assert payload(one)["u"] == payload(two)["u"] == tag
        ticket = c.get("/api/academy/quiz/decouvrir").json()
        switched = other.post(
            "/api/academy/quiz/decouvrir",
            json={"ticket": ticket["ticket"], "answers": right_answers(content(), ticket)},
        ).json()["receipt"]
        assert "u" not in payload(switched)
        key = cert.derive_key(KEY)
        expired = cert.sign({**payload(two), "iat": int(time.time()) - cert.RECEIPT_TTL - 60}, key)
        insufficient = cert.sign({**payload(two), "s": 6}, key)
        for bad in (
            switched,
            one,
            expired,
            insufficient,
            pass_quiz(guest, content(), "decouvrir"),
            pass_quiz(other, content(), "decouvrir"),
            "fake",
        ):
            refused = c.post(PUBLIC + "/certificate", json={**data, "receipts": [one, bad]})
            assert refused.status_code == 400 and refused.json()["detail"]["missing"] == ["decouvrir"]
        award = c.post(PUBLIC + "/certificate", json={**data, "receipts": [one, two]})
        assert award.status_code == 200 and "no-store" in award.headers["cache-control"]
        issued = award.json()
        assert "Anne Exemple" not in str(db.ops) and one not in str(db.ops)
        token = issued["token"]
        assert issued["url"] == "/academie/attestation/" + token
        assert payload(token)["k"] == "partner" and tag not in str(payload(token))
        assert not guest.get("/api/academy/certificate/" + token).json()["valid"]
        for home in ("/academie", "/en/academy"):
            page = guest.get(home + "/attestation/" + token)
            assert page.status_code == 200 and "noindex, nofollow" in page.text
        wrong = "A" if token[0] != "A" else "B"
        assert not guest.get(PUBLIC + "/verify/" + wrong + token[1:]).json()["valid"]
        db.program["active"] = False
        url = PUBLIC + "/verify/" + token
        checked = guest.get(url).json()
        assert checked["valid"] and checked["name"] == data["name"] and checked["id"] == issued["id"]
        assert checked["logo"] == LOGO and [r["id"] for r in checked["courses"]] == FIXTURE["courses"]
        assert not {"enrolled", "has_code", "active", "score", "total", "email"} & set(checked)
        db.program["title"] = "Different program"
        assert guest.get(url).json()["reason"] == "program_changed"
        monkeypatch.setenv("BIRD_ACADEMY_REVOKED", issued["id"])
        assert guest.get(url).json()["reason"] == "revoked"


class PGDB(AcademyDB):
    """Use a throwaway PostgreSQL for programs with the mock chat authentication transport."""

    def __init__(self):
        if not PG:
            raise RuntimeError("requires BIRD_TEST_PG")
        super().__init__()

    def rpc(self, name, a):
        if name != "bird_academy_programs":
            return super().rpc(name, a)
        uid = a["p_uid"]
        if uid:
            assert uid in self.users
            query("insert into auth.users(id) values (:'uid') on conflict do nothing", uid=uid)
        return httpx.Response(200, json=rpc(a["p_op"], uid, **a["p_args"]))


@pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
def test_full_session_admin_to_signed_attestation_with_postgres():
    app, db = make(PGDB(), admin_code=CODE)
    pid = None
    try:
        with TestClient(app) as admin, TestClient(app) as c, TestClient(app) as guest:
            signed(admin)
            sign_in(c)
            row = admin.post(ADMIN, headers=WRITE, json=FIXTURE).json()
            pid = row["program"]["id"]
            action = f"{ADMIN}/{pid}/"
            code = row["code"]
            tag = c.get(PUBLIC).json()["account"]
            new = admin.post(action + "rotate", headers=WRITE, json={}).json()["code"]
            assert c.post(PUBLIC + "/join", json={"account": tag, "code": code}).status_code == 400
            assert c.post(PUBLIC + "/join", json={"account": tag, "code": new}).status_code == 200
            receipts = [pass_quiz(c, content(), cid) for cid in FIXTURE["courses"]]
            data = {"account": tag, "program_id": pid, "name": "Anne Exemple", "lang": "en", "receipts": receipts}
            assert admin.post(action + "pause", headers=WRITE).json()["program"]["enrolled"] == 1
            assert c.post(PUBLIC + "/certificate", json=data).status_code == 409
            assert admin.post(action + "resume", headers=WRITE).status_code == 200
            assert admin.post(action + "revoke", headers=WRITE).status_code == 200
            attestation = c.post(PUBLIC + "/certificate", json=data).json()
            assert attestation["url"].startswith("/en/academy/attestation/")
            assert c.request("DELETE", PUBLIC, json={"account": tag, "id": pid}).status_code == 200
            assert c.post(PUBLIC + "/certificate", json=data).status_code == 403
            assert c.post(PUBLIC + "/join", json={"account": tag, "code": new}).status_code == 400
            assert guest.get(PUBLIC + "/verify/" + attestation["token"]).json()["valid"]
    finally:
        for uid in db.users:
            query("delete from auth.users where id=:'uid'", uid=uid)
        if pid:
            query("delete from bird.academy_programs where id=:'pid'", pid=pid)
