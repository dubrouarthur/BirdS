"""« Nous écrire » and one-time reminders (birds/web/contact.py, docs/ADMIN.md « Messages »).
Validation and cleaning, honeypot, same origin and rate limit, the message stored in Supabase (tests/fake_supabase.py)
and shown in the console, the e-mail to the owner through Resend (mocked, never the network) with the visitor's
address in reply_to, never lost when one side fails, and the owner's address never in a page or an answer."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

pytest.importorskip("fastapi")

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.harness import guard, outbound
from birds.web import contact as C
from birds.web.server import create_app
from birds.web.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
OWNER = "owner@example.org"
CODE = "owner-console-code-2026"
WRITE = {"X-Bird-Admin": "1"}
REMINDER = {"kind": "reminder", "email": " Claire+bird@Exemple.fr ", "lang": "fr", "newsletter": False}
OK = {"message": "Bonjour Bird,\r\n\r\n\r\n\r\nune idée‮ pour vous\x07 !  ", "email": " Claire@Exemple.FR ",
      "name": " Claire\n  Martin ", "lang": "fr"}  # fmt: skip


class Resend:
    """api.resend.com in memory: what Bird sent, and the status it answers."""

    def __init__(self, status: int = 200):
        self.sent: list[tuple[dict, dict]] = []
        self.status = status

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.resend.com" and request.url.scheme == "https"
        self.sent.append((json.loads(request.content), dict(request.headers)))
        return httpx.Response(self.status, json={"id": "re_1"})

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handle))


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["3.3.3.3"])  # the egress guard, without the network


def make(*, store=True, mail: Resend | None = None, fake: FakeSupabase | None = None, **kw):
    fake = fake or FakeSupabase()
    opts = dict(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"k" * 32, accounts=False,
                admin_code=CODE, admin_emails=(OWNER,))  # fmt: skip
    if store:
        opts.update(supabase_url=URL, supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE)
    if mail is not None:
        opts.update(resend_api_key="re_secret_key")
    opts.update(kw)
    app = create_app(Settings(**opts))
    if app.state.contact_store is not None:
        app.state.contact_store._client = fake.client()
    if app.state.accounts.auth is not None:
        app.state.accounts.auth._client = fake.client()
    if mail is not None and app.state.contact_mailer is not None:
        app.state.contact_mailer._client = mail.client()
    return app, fake


def test_closed_without_a_store_nor_a_mailer():
    app, _ = make(store=False)
    with TestClient(app) as c:
        assert c.get("/api/contact").json() == {"open": False}
        r = c.post("/api/contact", json=OK)
        assert r.status_code == 503 and r.json()["detail"]["code"] == "closed"


def test_a_message_is_stored_cleaned_and_mailed_to_the_owner_with_reply_to():
    mail = Resend()
    app, fake = make(mail=mail)
    with TestClient(app) as c:
        assert c.get("/api/contact").json() == {"open": True}  # never where it goes
        r = c.post("/api/contact", json=OK)
        assert r.status_code == 200 and r.json() == {"ok": True}
    row = fake.contact[0]
    assert row["message"] == "Bonjour Bird,\n\nune idée pour vous !"
    assert row["email"] == "claire@exemple.fr" and row["name"] == "Claire Martin" and row["lang"] == "fr"
    assert row["mailed_at"]  # marked « reçu aussi par e-mail »
    body, headers = mail.sent[0]
    assert body["to"] == [OWNER] and body["reply_to"] == "claire@exemple.fr"
    assert body["from"] == C.DEFAULT_FROM and "html" not in body
    assert "Claire Martin" in body["subject"] and row["message"] in body["text"]
    assert headers["authorization"] == "Bearer re_secret_key"
    assert headers["idempotency-key"] == f"bird-contact-{row['id']}"


def test_contact_to_and_from_override_and_no_reply_to_without_an_address():
    mail = Resend()
    app, _ = make(mail=mail, contact_to="Inbox@Example.org", contact_from="Bird <contact@askbird.io>")
    with TestClient(app) as c:
        r = c.post("/api/contact", json={"message": "Un message sans adresse.", "lang": "en"})
        assert r.status_code == 200
    body, _ = mail.sent[0]
    assert body["to"] == ["inbox@example.org"] and body["from"] == "Bird <contact@askbird.io>"
    assert "reply_to" not in body and "a visitor" in body["subject"]


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({"message": "trop court"[:9]}, "message_short"),
        ({"message": "   ​​​  abc  \x00\x01\x02\x03\x04\x05  "}, "message_short"),
        ({"message": "x" * 4001}, "message_long"),
        ({"message": "Un message assez long.", "email": "pas-une-adresse"}, "bad_email"),
        ({"message": "Un message assez long.", "email": "a@b"}, "bad_email"),
    ],
)
def test_validation(payload, code):
    app, fake = make()
    with TestClient(app) as c:
        r = c.post("/api/contact", json=payload)
    assert r.status_code == 422 and r.json()["detail"]["code"] == code
    assert not fake.contact


def test_size_limits_and_unknown_fields_are_refused_before_anything():
    app, fake = make()
    with TestClient(app) as c:
        assert c.post("/api/contact", json={"message": "x" * 9000}).status_code == 422
        assert c.post("/api/contact", json={"message": "Un message correct.", "html": "<b>"}).status_code == 422
        assert c.post("/api/contact", json={"message": "Un message correct.", "lang": "de"}).status_code == 422
    assert not fake.contact


def test_the_honeypot_gets_a_success_and_nothing_is_kept_or_sent():
    mail = Resend()
    app, fake = make(mail=mail)
    with TestClient(app) as c:
        r = c.post("/api/contact", json={**OK, "website": "https://spam.example"})
        assert r.status_code == 200 and r.json() == {"ok": True}
    assert not fake.contact and not mail.sent


def test_html_stays_plain_text():
    mail = Resend()
    app, fake = make(mail=mail)
    with TestClient(app) as c:
        c.post("/api/contact", json={"message": "<script>alert(1)</script> bonjour"})
    assert fake.contact[0]["message"] == "<script>alert(1)</script> bonjour"  # kept as typed, shown as text only
    assert "html" not in mail.sent[0][0]


def test_same_origin_only_and_rate_limited_per_address():
    app, fake = make()
    with TestClient(app) as c:
        r = c.post("/api/contact", json=OK, headers={"Origin": "https://evil.example"})
        assert r.status_code == 403
        r = c.post("/api/contact", json=OK, headers={"Sec-Fetch-Site": "cross-site"})
        assert r.status_code == 403
        codes = [c.post("/api/contact", json=OK).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert len(fake.contact) == 3


def test_never_lost_stored_without_a_key_mailed_when_the_store_fails():
    app, fake = make()  # no Resend key: stored only, still a success
    assert app.state.contact_mailer is None
    with TestClient(app) as c:
        assert c.post("/api/contact", json=OK).status_code == 200
    assert len(fake.contact) == 1 and fake.contact[0]["mailed_at"] is None

    mail = Resend()
    app, fake = make(mail=mail)
    fake.down = True  # the database away: the e-mail carries it
    with TestClient(app) as c:
        assert c.post("/api/contact", json=OK).status_code == 200
    assert len(mail.sent) == 1


def test_both_down_is_said_and_the_key_is_never_in_the_answer():
    mail = Resend(status=500)
    app, fake = make(mail=mail)
    fake.down = True
    with TestClient(app) as c:
        r = c.post("/api/contact", json=OK)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "unavailable"
    assert "re_secret" not in r.text and SECRET not in r.text and OWNER not in r.text


def test_mail_failure_keeps_the_message_in_the_console():
    mail = Resend(status=422)
    app, fake = make(mail=mail)
    with TestClient(app) as c:
        assert c.post("/api/contact", json=OK).status_code == 200
    assert len(fake.contact) == 1 and fake.contact[0]["mailed_at"] is None


def test_the_egress_guard_blocks_a_private_address(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["10.0.0.7"])
    mail = Resend()
    app, fake = make(mail=mail)
    with TestClient(app) as c:
        assert c.post("/api/contact", json=OK).status_code == 200  # stored all the same
    assert not mail.sent and len(fake.contact) == 1


def test_mailer_hourly_cap_and_no_secret_in_repr():
    mail = Resend()
    now = [0.0]
    m = C.ResendMailer("re_secret_key", OWNER, client=mail.client(), per_hour=2, clock=lambda: now[0])
    msg = {"message": "Un message correct.", "email": None, "name": None, "lang": "fr"}
    assert [m.send(msg) for _ in range(3)] == [True, True, False]
    now[0] = 3601.0
    assert m.send(msg) is True
    assert "re_secret" not in repr(m) and OWNER not in repr(m)
    assert "re_secret" not in repr(Settings(resend_api_key="re_secret_key", contact_to=OWNER))
    assert OWNER not in repr(Settings(contact_to=OWNER))


def test_settings_from_env():
    s = Settings.from_env({"BIRD_RESEND_API_KEY": "re_x", "BIRD_CONTACT_TO": " Me@Example.org ",
                           "BIRD_CONTACT_FROM": "Bird <c@askbird.io>", "BIRD_ADMIN_EMAILS": "a@b.org"})  # fmt: skip
    assert s.resend_api_key == "re_x" and s.contact_to == "me@example.org" and s.contact_from == "Bird <c@askbird.io>"
    assert C.mailer_from(s)._to == "me@example.org"
    assert (
        C.mailer_from(Settings.from_env({"BIRD_RESEND_API_KEY": "re_x", "BIRD_ADMIN_EMAILS": "a@b.org,c@d.org"}))._to
        == "a@b.org"
    )
    assert C.mailer_from(Settings.from_env({"BIRD_RESEND_API_KEY": "re_x"})) is None  # nobody to write to
    assert C.mailer_from(Settings.from_env({"BIRD_ADMIN_EMAILS": "a@b.org"})) is None  # no key


def test_resend_is_counted_as_its_own_service():
    assert outbound.classify("api.resend.com") == "resend" and outbound.SERVICES["resend"] == "paid"


def test_clean_message():
    assert C.clean_message("a\r\nb\rc\td") == "a\nb\nc d"
    assert C.clean_message("x\n\n\n\n\ny") == "x\n\ny"
    assert C.clean_message("‮abc⁦﻿\x1b[31m") == "abc[31m"
    assert C.clean_message("  ligne  \n  suite  ") == "ligne\n  suite"


# --- reminders only use the database


def test_reminders_are_saved_without_mail_or_public_receipt(monkeypatch, capsys):
    mail = Resend()
    app, fake = make(mail=mail)
    calls = []
    rpc = fake.contact_rpc

    def record(op, args):
        calls.append((op, args))
        return rpc(op, args)

    monkeypatch.setattr(fake, "contact_rpc", record)
    with TestClient(app) as c:
        for lang, newsletter in [("fr", False), ("en", True)]:
            data = {**REMINDER, "email": f" Claire+{lang}@Exemple.fr ", "lang": lang, "newsletter": newsletter}
            response = c.post("/api/contact", json=data)
            assert response.status_code == 200 and response.json() == {"ok": True}
            assert calls[-1] == ("reminder", {"email": f"claire+{lang}@exemple.fr", "lang": lang,
                                               "newsletter": newsletter})
            row = fake.contact[-1]
            assert row["kind"] == "reminder" and bool(row["newsletter_at"]) is newsletter
            assert row["contacted_at"] is None and row["mailed_at"] is None and row["name"] is None
    assert len(calls) == 2 and not mail.sent
    assert "claire" not in capsys.readouterr().out.lower()


def test_reminder_requires_explicit_boolean_and_strict_shape(monkeypatch):
    mail = Resend()
    app, fake = make(mail=mail)
    monkeypatch.setattr(app.state.contact_limiter, "allow", lambda _: True)
    with TestClient(app) as c:
        bad = [{k: v for k, v in REMINDER.items() if k != field} for field in REMINDER]
        bad.extend({**REMINDER, "newsletter": value} for value in (1, 0, "true", "false", None))
        bad.extend({**REMINDER, **extra} for extra in (
            {"lang": "de"}, {"kind": "newsletter"}, {"contacted": True}, {"name": None}, {"message": "Write to us"},
            {"website": "filled"}, {"email": ""}, {"email": "x@y"}, {"email": "x\r\n@example.org"},
            {"email": "x\u200b@example.org"}, {"email": "x@@example.org"}, {"email": "x@-example.org"},
            {"email": "x,y@example.org"}, {"email": "x..y@example.org"}, {"email": "x.@example.org"},
            {"email": "a" * 65 + "@example.org"},
        ))
        bad.append({**OK, "kind": "reminder", "newsletter": True})
        for payload in bad:
            result = c.post("/api/contact", json=payload)
            assert result.status_code == 422 and "claire" not in result.text.lower()
    assert not fake.contact and not mail.sent


def test_reminder_requires_a_confirmed_database_receipt_even_with_mail(monkeypatch):
    mail = Resend()
    app, _ = make(store=False, mail=mail)
    with TestClient(app) as c:
        response = c.post("/api/contact", json=REMINDER)
        assert response.status_code == 503 and response.json()["detail"]["code"] == "closed"
    app, fake = make(mail=mail)
    with TestClient(app) as c:
        fake.down = True
        response = c.post("/api/contact", json=REMINDER)
        assert response.status_code == 503 and response.json()["detail"]["code"] == "unavailable"
        assert SECRET not in response.text and OWNER not in response.text
        fake.down = False
        for result in ({"ok": True}, {"ok": True, "id": "bad-id"}):
            monkeypatch.setattr(fake, "contact_rpc", lambda *_, result=result: httpx.Response(200, json=result))
            response = c.post("/api/contact", json=REMINDER)
            assert response.status_code == 503 and "bad-id" not in response.text
    assert not fake.contact and not mail.sent


def test_reminder_and_classic_form_share_origin_and_rate_limit():
    app, fake = make()
    with TestClient(app) as c:
        assert c.post("/api/contact", json=REMINDER, headers={"Origin": "https://evil.example"}).status_code == 403
        assert [c.post("/api/contact", json=p).status_code for p in (OK, REMINDER, OK, REMINDER)] == [200, 200, 200, 429]
    assert len(fake.contact) == 3


# --- the console


def signed(c):
    assert c.post("/api/admin/session", json={"code": CODE}).status_code == 200


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_contact_and_newsletter_share_one_message_without_a_reminder(lang, capsys):
    mail = Resend()
    app, fake = make(mail=mail)
    payload = {"message": "Question about my account.", "lang": lang, "email": " Ana@Example.org ", "newsletter": True}
    with TestClient(app) as c:
        assert c.post("/api/contact", json=payload).json() == {"ok": True}
        row, = fake.contact
        assert row["kind"] == "message" and row["newsletter_at"] and row["contacted_at"] is None
        assert row["message"] == payload["message"] and row["lang"] == lang and row["email"] == "ana@example.org"
        assert len(mail.sent) == 1 and mail.sent[0][0]["reply_to"] == row["email"] and row["mailed_at"]
        signed(c)
        base = "/api/admin/messages"
        assert c.get(base + "?kind=reminder").json()["total"] == 0
        for kind in ("all", "message", "newsletter"):
            saved, = c.get(base + "?kind=" + kind).json()["rows"]
            assert saved == row
        url = f"{base}/{row['id']}"
        assert c.post(url + "/contacted", json={"contacted": True}, headers=WRITE).status_code == 404
        assert c.post(url + "/unsubscribe", json={}).status_code == 403
        assert c.post(url + "/unsubscribe", json={}, headers=WRITE).json() == {"ok": True}
        assert c.get(base + "?kind=newsletter").json()["total"] == 0
        kept, = c.get(base).json()["rows"]
        assert kept["message"] == payload["message"] and not kept["newsletter_at"]
    assert "ana@example.org" not in capsys.readouterr().out.lower()


def test_contact_preferences_are_strict_and_require_a_valid_email_for_signup(monkeypatch):
    mail = Resend()
    app, fake = make(mail=mail)
    monkeypatch.setattr(app.state.contact_limiter, "allow", lambda _: True)
    with TestClient(app) as c:
        for value in (None, 1, 0, "true", "false", [], {}):
            response = c.post("/api/contact", json={**OK, "newsletter": value})
            assert response.status_code == 422 and "claire" not in response.text.lower()
        for email in (None, "", "  ", "a..b@example.org", "a\r\n@example.org", "u\u200b@example.org"):
            response = c.post("/api/contact", json={**OK, "email": email, "newsletter": True})
            assert response.status_code == 422 and response.json()["detail"]["code"] == "bad_email"
        c.post("/api/contact", json={**OK, "website": "trap", "newsletter": True})
        assert not fake.contact and not mail.sent
        response = c.post("/api/contact", json={"message": "Message anonyme", "newsletter": False})
        assert response.json() == {"ok": True}
        row, = fake.contact
        assert not row["newsletter_at"] and not row["email"]


def test_unconfirmed_opt_in_never_falls_back_to_mail_or_silently_loses_consent(monkeypatch):
    mail = Resend()
    payload = {**OK, "newsletter": True}
    app, _ = make(store=False, mail=mail)
    with TestClient(app) as c:
        assert c.post("/api/contact", json=payload).status_code == 503
    app, fake = make(mail=mail)
    monkeypatch.setattr(app.state.contact_limiter, "allow", lambda _: True)
    original = fake.contact_rpc
    with TestClient(app) as c:
        for reply in (httpx.Response(400), httpx.Response(200, json={"ok": True, "newsletter": True, "id": "oops"}),
                      httpx.Response(200, json={"ok": True, "id": "00000000-0000-4000-8000-000000000000"})):
            monkeypatch.setattr(fake, "contact_rpc", lambda op, a, reply=reply:
                                reply if op == "message_newsletter" else original(op, a))
            response = c.post("/api/contact", json=payload)
            assert response.status_code == 503 and response.json()["detail"]["code"] == "unavailable"
            assert "claire" not in response.text.lower() and SECRET not in response.text
        assert not fake.contact and not mail.sent
        assert c.post("/api/contact", json={**OK, "newsletter": False}).json() == {"ok": True}
        assert len(fake.contact) == len(mail.sent) == 1 and not fake.contact[0]["newsletter_at"]


@pytest.mark.parametrize("existing", ["reminder", "message"])
def test_renewal_keeps_one_subscriber_per_address_and_unchecked_messages_do_not_revoke(existing):
    app, fake = make()
    message = {**OK, "newsletter": True}
    reminder = {**REMINDER, "email": "claire@exemple.fr", "newsletter": True}
    with TestClient(app) as c:
        first, second = (reminder, message) if existing == "reminder" else (message, reminder)
        for payload in (first, second, {**OK, "newsletter": False}):
            assert c.post("/api/contact", json=payload).json() == {"ok": True}
        assert len(fake.contact) == 3
        signed(c)
        row, = c.get("/api/admin/messages?kind=newsletter").json()["rows"]
        assert row["kind"] != existing and row["email"] == "claire@exemple.fr"
        assert c.get("/api/admin/messages?kind=reminder").json()["total"] == 1


def test_admin_filters_follow_up_and_opt_out_are_independent(monkeypatch, capsys):
    app, fake = make()
    calls = []
    rpc = fake.contact_rpc

    def record(op, args):
        calls.append((op, args))
        return rpc(op, args)

    monkeypatch.setattr(fake, "contact_rpc", record)
    with TestClient(app) as c:
        newsletter = {**REMINDER, "email": "opt-in@example.org", "newsletter": True}
        for data in (OK, REMINDER, newsletter):
            assert c.post("/api/contact", json=data).json() == {"ok": True}
        base = "/api/admin/messages"
        signed(c)
        assert c.get(base).json()["total"] == 3
        assert calls[-1] == ("list", {"lim": 50, "off": 0, "kind": "all", "unread": False})
        assert c.get(base + "?kind=reminder&page=2&unread=1").json()["rows"] == []
        assert calls[-1] == ("list", {"lim": 50, "off": 50, "kind": "reminder", "unread": True})
        for kind, count in (("message", 1), ("reminder", 2), ("newsletter", 1)):
            result = c.get(base + "?kind=" + kind).json()
            assert result["total"] == count == len(result["rows"])
        row, = result["rows"]
        assert row["kind"] == "reminder" and row["email"] == newsletter["email"]
        assert row["contacted_at"] is None and row["newsletter_at"]
        mid = row["id"]
        for contacted in (True, False):
            r = c.post(f"{base}/{mid}/contacted", json={"contacted": contacted}, headers=WRITE)
            assert r.status_code == 200 and r.json() == {"ok": True}
            assert calls[-1] == ("contacted", {"id": mid, "contacted": contacted})
            saved, = c.get(base + "?kind=newsletter").json()["rows"]
            assert bool(saved["contacted_at"]) is contacted and saved["read_at"]
            assert saved["newsletter_at"] == row["newsletter_at"]
        assert c.post(f"{base}/{mid}/unsubscribe", json={}, headers=WRITE).json() == {"ok": True}
        assert calls[-1] == ("unsubscribe", {"id": mid})
        assert c.get(base + "?kind=newsletter").json()["total"] == 0
        assert c.get(base + "?kind=reminder").json()["total"] == 2
        assert all(m["newsletter_at"] is None for m in c.get(base).json()["rows"])
    out = capsys.readouterr().out
    assert "message_unsubscribe" in out and "message_contacted" in out
    assert mid not in out and "opt-in@example.org" not in out and "claire" not in out.lower()


def test_repeated_reminder_has_one_receipt_and_does_not_infer_marketing_consent():
    app, fake = make()
    with TestClient(app) as c:
        signed(c)
        for newsletter in (False, True, False):
            response = c.post("/api/contact", json={**REMINDER, "newsletter": newsletter})
            assert response.json() == {"ok": True}
            row, = fake.contact
            if not row["newsletter_at"]:
                mid = row["id"]
                assert c.post(f"/api/admin/messages/{mid}/contacted", json={"contacted": True}, headers=WRITE).is_success
        assert row["id"] == mid and row["contacted_at"] is None and row["read_at"] is None
        assert row["newsletter_at"]  # a reminder alone does not revoke a previous opt-in


def test_admin_reminder_writes_require_session_origin_header_and_strict_body():
    app, fake = make()
    with TestClient(app) as c:
        assert c.post("/api/contact", json=OK).is_success
        assert c.post("/api/contact", json={**REMINDER, "newsletter": True}).is_success
        original, reminder = fake.contact
        url = "/api/admin/messages/" + reminder["id"]
        actions = {"contacted": {"contacted": True}, "unsubscribe": {}}
        for op, body in actions.items():
            assert c.post(url + "/" + op, json=body, headers=WRITE).status_code == 401
        signed(c)
        for op, body in actions.items():
            path = url + "/" + op
            assert c.post(path, json=body).status_code == 403
            cross = {**WRITE, "Origin": "https://evil.example"}
            assert c.post(path, json=body, headers=cross).status_code == 403
            assert c.post(path, json={**body, "email": "wrong@example.org"}, headers=WRITE).status_code == 422
            for mid in ("not-a-uuid", "00000000-0000-4000-8000-000000000000", original["id"]):
                assert c.post(f"/api/admin/messages/{mid}/{op}", json=body, headers=WRITE).status_code == 404
        for data in ({}, {"contacted": 1}, {"contacted": "false"}):
            assert c.post(url + "/contacted", json=data, headers=WRITE).status_code == 422
        for bad in ("marketing", "newsletter&kind=all", ""):
            assert c.get("/api/admin/messages?kind=" + bad).status_code == 422
        assert reminder["newsletter_at"] and not reminder["contacted_at"]
        fake.down = True
        assert c.post(url + "/unsubscribe", json={}, headers=WRITE).status_code == 503


def test_old_store_never_promotes_free_text_to_newsletter(monkeypatch):
    app, fake = make()
    legacy = {"message": "Me prévenir au retour de Bird.", "email": "old@example.org", "private": "do not show"}
    monkeypatch.setattr(fake, "contact_rpc", lambda *_: httpx.Response(200, json={"rows": [legacy], "total": 1}))
    with TestClient(app) as c:
        signed(c)
        row, = c.get("/api/admin/messages").json()["rows"]
        assert row["kind"] == "message" and row["newsletter_at"] is None and "private" not in row
        subscribers = c.get("/api/admin/messages?kind=newsletter").json()
        assert subscribers["rows"] == [] and subscribers["total"] == 0 and not subscribers["available"]
        assert c.get("/api/admin/messages?kind=reminder").json()["rows"] == []


def test_console_lists_marks_read_and_counts_unread(capsys):
    app, fake = make()
    with TestClient(app) as c:
        for i in range(3):
            c.post("/api/contact", json={**OK, "message": f"Message numéro {i} pour Bird."})
        signed(c)
        assert c.get("/api/admin/overview").json()["counts"]["messages_unread"] == 3
        got = c.get("/api/admin/messages").json()
        assert got["available"] is True and got["total"] == 3 and got["unread"] == 3
        assert got["rows"][0]["message"] == "Message numéro 2 pour Bird."  # newest first
        assert set(got["rows"][0]) == {"id", "created_at", "lang", "name", "email", "message", "read_at", "mailed_at",
                                      "kind", "newsletter_at", "contacted_at"}
        assert all(m["kind"] == "message" and not m["newsletter_at"] and not m["contacted_at"] for m in got["rows"])
        mid = got["rows"][0]["id"]
        assert c.post(f"/api/admin/messages/{mid}/read", json={"read": True}).status_code == 403  # no header
        r = c.post(f"/api/admin/messages/{mid}/read", json={"read": True}, headers=WRITE)
        assert r.status_code == 200 and r.json() == {"ok": True, "read": True}
        assert c.get("/api/admin/overview").json()["counts"]["messages_unread"] == 2
        assert c.get("/api/admin/messages?unread=1").json()["total"] == 2
        assert c.post(f"/api/admin/messages/{mid}/read", json={"read": False}, headers=WRITE).json()["read"] is False
        assert c.get("/api/admin/messages").json()["unread"] == 3
        missing = "00000000-0000-4000-8000-000000000000"
        assert c.post(f"/api/admin/messages/{missing}/read", json={}, headers=WRITE).status_code == 404
        assert c.post("/api/admin/messages/not-a-uuid/read", json={}, headers=WRITE).status_code == 404
    out = capsys.readouterr().out
    assert "claire@exemple.fr" not in out and "Message numéro" not in out  # nothing personal logged


def test_console_needs_a_session_and_says_when_inbox_is_missing():
    app, fake = make()
    with TestClient(app) as c:
        assert c.get("/api/admin/messages").status_code == 401
        signed(c)
        fake.rpc_orig = fake.rpc
        fake.rpc = lambda name, a: (httpx.Response(404, json={"message": "no function"}) if name == "bird_contact_inbox"
                                    else fake.rpc_orig(name, a))  # fmt: skip
        got = c.get("/api/admin/messages").json()
        assert got["available"] is False and got["rows"] == []
        assert c.get("/api/admin/overview").json()["counts"]["messages_unread"] == 0


# --- the page: never the owner's address


def test_the_owners_address_is_in_no_page_or_answer():
    app, _ = make(mail=Resend(), contact_to="hidden-owner@example.org")
    with TestClient(app) as c:
        pages = [c.get(p).text for p in ("/", "/api/health", "/api/contact", "/static/beta-pause.js",
                                          "/static/beta-pause-data.js", "/static/i18n.js")]  # fmt: skip
    for text in pages:
        assert "hidden-owner@example.org" not in text and OWNER not in text
    static = ROOT / "birds/web/static"
    for name in ("beta-pause.js", "beta-pause-data.js", "beta-pause.css", "i18n.js", "app.js"):
        assert "dubrou.arthur@" not in (static / name).read_text(encoding="utf-8"), name
    assert "dubrou.arthur@" not in (ROOT / "birds/web/endpoint.py").read_text(encoding="utf-8")


def test_migration_conventions():
    sql = (ROOT / "deploy/supabase/migrations/0017_contact_messages.sql").read_text(encoding="utf-8")
    assert "create schema if not exists bird" in sql
    assert "alter table bird.contact_messages enable row level security" in sql
    assert "revoke all on bird.contact_messages from public, anon, authenticated" in sql
    assert "create policy" not in sql.lower()
    assert "revoke all on function public.bird_contact(text, jsonb) from public, anon, authenticated" in sql
    assert "grant execute on function public.bird_contact(text, jsonb) to service_role" in sql
    assert sql.count("security definer") == 1 and "set search_path = ''" in sql
    assert "interval '1 year'" in sql and "char_length(message) between 10 and 4000" in sql
