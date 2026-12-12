"""Company invitation links require neither creator accounts nor enrollment."""

from __future__ import annotations

import hmac
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("PIL")

from fastapi.testclient import TestClient

from birds.web import academy_cert as cert
from birds.web import academy_programs as programs
from birds.web.academy_content import content
from birds.web.academy_programs import ADMIN, PUBLIC
from tests.test_academy_cert import pass_quiz, payload
from tests.test_academy_programs import FIXTURE, PGDB, ProgramDB, image_uri
from tests.test_academy_programs_sql import PG, query, rpc
from tests.test_accounts import KEY, make, sign_in
from tests.test_admin import CODE, WRITE, signed

CONTACT = {"contact_first": "Camille", "contact_last": "Serra", "contact_email": "c.serra@example.org"}
FORM = {**FIXTURE, **CONTACT, "lang": "fr", "website": ""}
CREATE = PUBLIC + "/create"
PREVIEW = PUBLIC + "/preview"
CERT = PUBLIC + "/certificate"


class SelfServiceDB(ProgramDB):
    """Single published program with deliberately overbroad storage responses to test field filtering."""

    def __init__(self):
        super().__init__()
        self.program.update(self_service=True, **CONTACT)
        self.code = programs._code()
        self.program["code_hash"] = programs._digest(KEY, self.code)

    def rpc(self, name, a):
        if name == "bird_academy_programs":
            op, args = a["p_op"], a["p_args"]
            if op == "publish":
                self.program.update({k: v for k, v in args.items() if k != "hash"}, code_hash=args["hash"])
            if op in ("preview", "public_issue") and args["hash"] != self.program["code_hash"]:
                return httpx.Response(200, json={"error": "invalid_code"})
        return super().rpc(name, a)


def invite(response):
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    body = response.json()
    assert set(body) == {"url", "program"}
    assert body["program"]["self_service"]
    assert set(body["program"]) == set(programs.PROGRAM_FIELDS)
    assert not any(part in response.text for part in (*CONTACT.keys(), *CONTACT.values(), "code_hash", "enrolled"))
    path, code = body["url"].split("#programme=")
    assert re.fullmatch(r"[A-Z0-9]{4}(-[A-Z0-9]{4}){3}", code)
    return path, code, body["program"]


def test_publish_normalizes_private_contact_strips_logo_metadata_and_never_enrolls(capsys):
    app, db = make(SelfServiceDB(), admin_code=CODE)
    with TestClient(app) as c:
        _, code, preview = invite(
            c.post(CREATE, json={**FORM, "logo": image_uri("JPEG"), "contact_email": " C.Serra@Example.Org "})
        )
        assert preview["logo"].startswith(programs.PNG_PREFIX)
        assert preview["courses"] == FORM["courses"]
        assert not db.users and len(db.ops) == 1
        assert [call[1] for call in db.calls] == ["/rest/v1/rpc/bird_academy_programs"]
        args = db.ops[0]["p_args"]
        assert args["contact_email"] == CONTACT["contact_email"]
        assert args["hash"] == programs._digest(KEY, code) and code not in json.dumps(db.ops)
        assert db.ops[0]["p_uid"] is None
        response = c.post(PREVIEW, json={"code": code})
        assert response.json() == {"program": preview} and "no-store" in response.headers["cache-control"]
        assert c.get(ADMIN).status_code == 401
        assert c.get(PUBLIC).status_code == 401
        signed(c)
        program = c.get(ADMIN).json()["programs"][0]
        assert all(program[k] == v for k, v in CONTACT.items())
        assert not {"email", "code_hash"} & set(program)
        captured = capsys.readouterr()
        assert not any(text in captured.out + captured.err for text in (code, *CONTACT.values()))
        path, _, other = invite(c.post(CREATE, json={**FORM, "logo": "", "lang": "en"}))
        assert path == "/en/academy" and other["logo"] == ""


def test_public_form_bounds_fields_origin_and_dedicated_rate_limits():
    app, db = make(SelfServiceDB())
    with TestClient(app) as c:
        for route in (CREATE, PREVIEW, CERT):
            assert c.post(route, json=FORM, headers={"Origin": "https://outside.invalid"}).status_code == 403
        for changes, error in [
            ({"website": "filled"}, "bad_program"),
            ({"contact_first": ""}, "bad_contact_first"),
            ({"contact_last": "x" * 81}, "bad_contact_last"),
            ({"contact_email": []}, "bad_contact_email"),
            ({"contact_email": "a@bad"}, "bad_contact_email"),
            ({"contact_email": "a@ok.org\n"}, "bad_contact_email"),
            ({"contact_email": "..@ok.org"}, "bad_contact_email"),
            ({"logo": "https://example.org/a.png"}, "bad_logo"),
            ({"logo": "data:image/svg+xml;base64,QQ=="}, "bad_logo"),
            ({"courses": ["usage", "usage"]}, "bad_courses"),
            ({"courses": ["not-published"]}, "bad_courses"),
            ({"partner": "<html>"}, "bad_partner"),
            ({"self_service": False}, "bad_program"),
            ({"id": str(uuid4())}, "bad_program"),
        ]:
            r = c.post(CREATE, json={**FORM, **changes})
            assert r.status_code == 400 and r.json()["detail"]["code"] == error
        assert c.post(CREATE, json={**FORM, "logo": "x" * programs.MAX_CREATE}).status_code == 413
        assert c.post(CREATE, json=FORM).status_code == 429
        assert not db.ops
    app, db = make(SelfServiceDB())
    with TestClient(app) as c:
        form = {k: v for k, v in FORM.items() if k != "logo"}
        for _ in range(5):
            _, code, p = invite(c.post(CREATE, json=form))
            assert p["logo"] == ""
        assert c.post(CREATE, json=form).status_code == 429
        assert c.post(PREVIEW, json={"code": code}).status_code == 200
        assert c.post(PREVIEW, json={"code": "invalid"}).status_code == 400
        assert c.post(PREVIEW, json={"code": code, "admin": True}).status_code == 400


def test_guest_proofs_do_not_authorize_a_historical_partner_or_another_account():
    app, db = make(SelfServiceDB())
    with TestClient(app) as guest, TestClient(app) as member, TestClient(app) as other:
        sign_in(member)
        sign_in(other, "another@example.org")
        first = pass_quiz(guest, content(), "usage")
        second = pass_quiz(member, content(), "decouvrir")
        data = {"program_id": db.program["id"], "name": "Anne Exemple", "lang": "fr", "code": db.code}

        def attempt(client, proof):
            return client.post(CERT, json={**data, "receipts": [first, proof]})

        for client in (guest, other):
            refused = attempt(client, second)
            assert refused.status_code == 400 and refused.json()["detail"]["missing"] == ["decouvrir"]
        expired = cert.sign({**payload(second), "iat": int(time.time()) - cert.RECEIPT_TTL - 60}, cert.derive_key(KEY))
        for bad in (first, "fake", expired, pass_quiz(other, content(), "decouvrir")):
            assert attempt(member, bad).status_code == 400
        result = attempt(member, second)
        assert result.status_code == 200
        token = result.json()["token"]
        assert payload(token)["self_service"] is True
        partner_key = hmac.digest(KEY, b"bird-academy-partner-v1", "sha256")
        with pytest.raises(cert.BadToken):
            cert.verify(token, partner_key, kind="partner")
        checked = guest.get(PUBLIC + "/verify/" + token).json()
        assert checked["valid"] and checked["self_service"]
        assert not any(x in json.dumps(checked) for x in (*CONTACT, *CONTACT.values()))
        assert not guest.get("/api/academy/certificate/" + token).json()["valid"]
        assert not any(x in str(db.ops) for x in (first, second, data["name"]))
        assert not any(op["p_uid"] for op in db.ops)
        data["program_id"] = str(uuid4())
        assert attempt(member, second).status_code == 400
        data["program_id"] = db.program["id"]
        enrolled = {**data, "receipts": [first, second], "account": payload(second)["u"]}
        del enrolled["code"]
        assert member.post(CERT, json=enrolled).status_code == 200
        db.program["self_service"] = False
        assert member.post(CERT, json=enrolled).json()["detail"]["missing"] == ["usage"]
        assert attempt(member, second).status_code == 400
        assert guest.post(PREVIEW, json={"code": db.code}).status_code == 400
        assert not guest.get(PUBLIC + "/verify/" + token).json()["valid"]


def test_programs_require_configured_signatures_and_database():
    for settings in ({"signing": "ephemeral"}, {"supabase_url": "", "supabase_secret_key": ""}):
        app, db = make(SelfServiceDB(), **settings)
        with TestClient(app) as c:
            response = c.post(CREATE, json=FORM)
            assert response.status_code == 503 and response.json()["detail"]["code"] == "programs_unavailable"
            assert c.post(PREVIEW, json={"code": db.code}).status_code == 503
            assert not db.ops


@pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
def test_private_storage_and_concurrent_publication_limit():
    table = "bird.academy_program_contacts"
    assert query(f"select relrowsecurity from pg_class where oid='{table}'::regclass") == "t"
    for role in ("anon", "authenticated"):
        assert query(f"select has_table_privilege('{role}','{table}','select,insert,update,delete')") == "f"
    assert query(f"select has_table_privilege('service_role','{table}','update,delete')") == "f"
    assert query("select has_column_privilege('service_role','bird.academy_programs','self_service','update')") == "f"
    email = uuid4().hex + "@example.org"

    def publish(_):
        args = {**FIXTURE, **CONTACT, "contact_email": email, "hash": uuid4().hex * 2}
        return rpc("publish", **args)

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            rows = list(pool.map(publish, range(6)))
        assert sum("program" in r for r in rows) == 3
        assert sum(r == {"error": "rate_limited"} for r in rows) == 3
        assert email not in json.dumps(rows)
    finally:
        query(
            f"delete from bird.academy_programs where id in (select program_id from {table} where contact_email=:'mail')",
            mail=email,
        )


@pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
def test_real_guest_journey_rotation_pause_revoke_old_partners_and_privacy():
    app, db = make(PGDB(), admin_code=CODE)
    pids = []
    try:
        with TestClient(app) as admin, TestClient(app) as guest:
            signed(admin)
            path, code, program = invite(guest.post(CREATE, json={**FORM, "logo": ""}))
            assert path == "/academie" and program["logo"] == ""
            pid = program["id"]
            pids.append(pid)
            old = admin.post(ADMIN, headers=WRITE, json=FIXTURE).json()
            pids.append(old["program"]["id"])
            action = f"{ADMIN}/{pid}/"
            assert guest.post(PREVIEW, json={"code": code}).json() == {"program": program}
            assert guest.post(PREVIEW, json={"code": old["code"]}).status_code == 400
            listing = admin.get(ADMIN).json()["programs"]
            row = next(p for p in listing if p["id"] == pid)
            assert row["contact_email"] == CONTACT["contact_email"] and row["enrolled"] == 0
            receipts = [pass_quiz(guest, content(), cid) for cid in program["courses"]]
            data = {"program_id": pid, "name": "Anne Exemple", "lang": "en", "receipts": receipts, "code": code}
            assert guest.post(CERT, json={**data, "program_id": old["program"]["id"]}).status_code == 400
            assert (
                guest.post(CERT, json={**data, "program_id": old["program"]["id"], "code": old["code"]}).status_code
                == 400
            )
            assert guest.post(CERT, json={**data, "receipts": receipts[:1]}).status_code == 400
            issued = guest.post(CERT, json=data).json()
            assert issued["url"] == "/en/academy/attestation/" + issued["token"]
            assert admin.post(action + "pause", headers=WRITE).status_code == 200
            assert guest.post(CERT, json=data).status_code == 400
            assert guest.post(PREVIEW, json={"code": code}).status_code == 400
            assert admin.post(action + "resume", headers=WRITE).status_code == 200
            rotated = admin.post(action + "rotate", headers=WRITE).json()["code"]
            assert guest.post(CERT, json=data).status_code == 400
            data["code"] = rotated
            assert guest.post(CERT, json=data).status_code == 200
            assert admin.post(action + "revoke", headers=WRITE).status_code == 200
            assert guest.post(CERT, json=data).status_code == 400
            assert guest.post(PREVIEW, json={"code": rotated}).status_code == 400
            query("delete from bird.academy_program_contacts where program_id=:'pid'", pid=pid)
            checked = guest.get(PUBLIC + "/verify/" + issued["token"]).json()
            assert checked["valid"] and checked["self_service"] and not db.users
            assert query("select count(*) from bird.academy_enrollments where program_id=:'pid'", pid=pid) == "0"
    finally:
        for pid in pids:
            query("delete from bird.academy_programs where id=:'pid'", pid=pid)
