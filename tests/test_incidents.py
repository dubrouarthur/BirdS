"""The record and the alert of a usage-policy incident (birds/web/incidents.py): the store's receipt is required, the
team's e-mail never carries the request's words and has its own hourly budget, nothing personal is logged, and the
migration follows the project's conventions."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import httpx
import pytest
from fake_supabase import SECRET, URL, FakeSupabase

from birds.harness import guard
from birds.web import contact as C
from birds.web import incidents as I
from birds.web.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
TEAM = "team@example.org"
EXCERPT = "Ceci est l'extrait scellé d'une demande grave, qui ne doit jamais partir par e-mail."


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


def store(fake: FakeSupabase | None = None) -> tuple[I.SupabaseIncidents, FakeSupabase]:
    fake = fake or FakeSupabase()
    return I.SupabaseIncidents(URL, SECRET, client=fake.client()), fake


def row(category="attack", **extra) -> dict:
    return {"id": str(uuid.uuid4()), "category": category, "surface": "chat", "mode": "server", "detector": "model",
            "lang": "fr", **extra}  # fmt: skip


def test_add_needs_a_receipt_and_dedupes_within_the_hour():
    s, fake = store()
    first = s.add(row(subject="a" * 32))
    assert uuid.UUID(first["id"]) and first == {"id": first["id"], "hits": 1, "new": True}
    again = s.add(row(subject="a" * 32))
    assert again == {"id": first["id"], "hits": 2, "new": False}
    assert len(fake.incidents) == 1


def test_an_unconfirmed_answer_is_never_a_receipt():
    class Odd(FakeSupabase):
        def incident_rpc(self, op, a):
            return httpx.Response(200, json={"ok": True, "id": "not-a-uuid"})

    s, _ = store(Odd())
    with pytest.raises(RuntimeError):
        s.add(row())
    down = FakeSupabase()
    down.incident_available = False  # the migration is not applied: 404
    s, _ = store(down)
    with pytest.raises(RuntimeError):
        s.add(row())


def test_an_attack_never_keeps_an_excerpt_and_a_grave_one_does():
    s, fake = store()
    s.add(row("attack", key_id="k1", excerpt="c2VhbGVk"))
    s.add(row("severe_weapons", key_id="k1", excerpt="c2VhbGVk"))
    attack, grave = fake.incidents
    assert attack["excerpt"] is None and attack["severity"] == "notice"
    assert grave["excerpt"] == "c2VhbGVk" and grave["severity"] == "grave"
    listed = s.list()
    assert "c2VhbGVk" not in json.dumps(listed) and listed["open_grave"] == 1
    assert s.excerpt(grave["id"])["excerpt"] == "c2VhbGVk"
    assert s.excerpt(attack["id"]) is None


def test_review_and_mailed():
    s, fake = store()
    got = s.add(row("child_exploitation"))
    s.mailed(got["id"])
    assert fake.incidents[0]["mailed_at"]
    assert s.review(got["id"], "actioned") is True and fake.incidents[0]["status"] == "actioned"
    with pytest.raises(ValueError):
        s.review(got["id"], "deleted")
    assert s.count() == {"open": 0, "open_grave": 0}


def test_retention_horizons_in_the_fake_mirror_the_sql():
    now = [1_800_000_000.0]
    fake = FakeSupabase(clock=lambda: now[0])
    s, _ = store(fake)
    old = s.add(row())
    mid = s.add(row("severe_weapons", key_id="k1", excerpt="eA==", visitor="ab" * 8))
    for r in fake.incidents:
        r["created_at"] -= 91 * 86400 if r["id"] == old["id"] else 31 * 86400
    got = s.call("purge", {})
    assert got == {"deleted": 1, "visitors": 1, "excerpts": 1}
    (kept,) = fake.incidents
    assert kept["id"] == mid["id"] and kept["excerpt"] is None and kept["visitor"] is None


def test_the_alert_never_carries_the_words_and_is_idempotent():
    mail = Resend()
    m = I.IncidentMailer("re_secret_key", TEAM, client=mail.client())
    incident = {"category": "child_exploitation", "severity": "grave", "surface": "chat", "mode": "server",
                "detector": "model", "excerpt": EXCERPT, "words": EXCERPT}  # fmt: skip
    assert m.alert(incident, "11111111-2222-3333-4444-555555555555") is True
    ((body, headers),) = mail.sent
    blob = json.dumps(body, ensure_ascii=False)
    assert EXCERPT not in blob and "extrait scellé" not in blob
    assert body["to"] == [TEAM] and "incident grave" in body["subject"]
    assert "/admin#incidents" in body["text"] and "jamais envoyé par e-mail" in body["text"]
    assert headers["idempotency-key"] == "bird-incident-11111111-2222-3333-4444-555555555555"
    assert "re_secret" not in repr(m) and TEAM not in repr(m)


def test_the_alert_has_its_own_hourly_budget():
    mail = Resend()
    now = [0.0]
    contact = C.ResendMailer("re_secret_key", TEAM, client=mail.client(), per_hour=2, clock=lambda: now[0])
    alerts = I.IncidentMailer("re_secret_key", TEAM, client=mail.client(), per_hour=2, clock=lambda: now[0])
    msg = {"message": "Un message correct.", "email": None, "name": None, "lang": "fr"}
    assert [contact.send(msg) for _ in range(3)] == [True, True, False]  # the contact budget is used up
    incident = {"category": "severe_weapons", "severity": "grave", "surface": "api", "mode": "server"}
    assert [alerts.alert(incident, None) for _ in range(3)] == [True, True, False]  # its own two
    now[0] = 3601.0
    assert alerts.alert(incident, None) is True


def test_a_blocked_or_failing_provider_is_false_never_raises(monkeypatch):
    mail = Resend(status=500)
    m = I.IncidentMailer("re_secret_key", TEAM, client=mail.client())
    assert m.alert({"category": "attack"}, None) is False
    monkeypatch.setattr(guard, "resolve", lambda host: ["10.0.0.7"])  # a private address: the egress guard says no
    ok = Resend()
    m = I.IncidentMailer("re_secret_key", TEAM, client=ok.client())
    assert m.alert({"category": "attack"}, None) is False and ok.sent == []


def test_settings_and_factories():
    s = Settings.from_env({"BIRD_RESEND_API_KEY": "re_x", "BIRD_INCIDENT_TO": " Team@Example.org ",
                           "BIRD_CONTACT_TO": "c@example.org", "BIRD_ADMIN_EMAILS": "a@b.org"})  # fmt: skip
    assert s.incident_to == "team@example.org" and TEAM not in repr(s)
    assert I.mailer_from(s)._to == "team@example.org"
    assert I.mailer_from(Settings.from_env({"BIRD_RESEND_API_KEY": "re_x", "BIRD_CONTACT_TO": "c@example.org"}))._to \
        == "c@example.org"
    assert I.mailer_from(Settings.from_env({"BIRD_RESEND_API_KEY": "re_x", "BIRD_ADMIN_EMAILS": "a@b.org"}))._to \
        == "a@b.org"
    assert I.mailer_from(Settings.from_env({"BIRD_RESEND_API_KEY": "re_x"})) is None  # nobody to write to
    assert I.mailer_from(Settings.from_env({"BIRD_INCIDENT_TO": TEAM})) is None  # no key
    assert I.store_from(Settings()) is None
    assert isinstance(I.store_from(Settings(supabase_url=URL, supabase_secret_key=SECRET)), I.SupabaseIncidents)
    assert "sb_secret" not in repr(I.SupabaseIncidents(URL, SECRET))
    with pytest.raises(ValueError):
        I.SupabaseIncidents("http://plain.example.org", SECRET)


def test_nothing_personal_is_logged(capsys):
    s, _ = store()
    s.add(row("severe_weapons", user_id=str(uuid.uuid4()), key_id="k1", excerpt="c2VhbGVk"))
    I.IncidentMailer("re_secret_key", TEAM, client=Resend().client()).alert({"category": "severe_weapons"}, None)
    out = capsys.readouterr()
    assert TEAM not in out.out + out.err and "c2VhbGVk" not in out.out + out.err


def test_migration_conventions():
    sql = (ROOT / "deploy/supabase/migrations/20261218090000_policy_incidents.sql").read_text(encoding="utf-8")
    assert "create schema if not exists bird" in sql
    assert "alter table bird.policy_incidents enable row level security" in sql
    assert "revoke all on bird.policy_incidents from public, anon, authenticated" in sql
    assert "create policy" not in sql.lower()
    assert "revoke all on function public.bird_incident(text, jsonb) from public, anon, authenticated" in sql
    assert "grant execute on function public.bird_incident(text, jsonb) to service_role" in sql
    assert sql.count("security definer") == 1 and "set search_path = ''" in sql
    for horizon in ("interval '90 days'", "interval '30 days'", "interval '48 hours'", "interval '1 hour'"):
        assert horizon in sql
    assert "references auth.users (id) on delete set null" in sql
    assert "raise exception 'bad op'" in sql and "pg_advisory_xact_lock" in sql
    smoke = ROOT / "deploy/supabase/smoke/20261218090000_policy_incidents_smoke.sql"
    assert smoke.read_text(encoding="utf-8").rstrip().endswith("rollback;")
    for doc in ("deploy/supabase/README.md", "docs/MIGRATIONS_PENDING.md"):
        assert "20261218090000_policy_incidents.sql" in (ROOT / doc).read_text(encoding="utf-8"), doc
