"""« Nous écrire » (birds/web/contact.py, docs/ADMIN.md « Messages »): the form of the « Bird est en bêta » dialog.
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


# --- the console


def signed(c):
    assert c.post("/api/admin/session", json={"code": CODE}).status_code == 200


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
        assert set(got["rows"][0]) == {"id", "created_at", "lang", "name", "email", "message", "read_at", "mailed_at"}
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


def test_console_needs_a_session_and_says_when_0017_is_missing():
    app, fake = make()
    with TestClient(app) as c:
        assert c.get("/api/admin/messages").status_code == 401
        signed(c)
        fake.rpc_orig = fake.rpc
        fake.rpc = lambda name, a: (httpx.Response(404, json={"message": "no function"}) if name == "bird_contact"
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
