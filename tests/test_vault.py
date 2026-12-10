"""« Réglages sécurisés » (birds/web/vault.py, docs/ADMIN.md): the owner pastes a setting's value in the console, the
server seals it (AES-256-GCM, BIRD_DATA_KEY) and keeps it in Supabase (tests/fake_supabase.py), never gives it back
to a browser nor writes it in a log; the environment keeps precedence; GitHub's sign-in picks the sealed value up."""

from __future__ import annotations

import base64
import json

import pytest

pytest.importorskip("fastapi")

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.web import codegit_web, vault
from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.workspace import crypto

KEY = b"v" * 32
CODE = "owner-console-code-2026"
WRITE = {"X-Bird-Admin": "1"}
DATA_KEY = "k1:" + base64.urlsafe_b64encode(b"\x11" * 32).decode().rstrip("=")
OTHER_KEY = "k1:" + base64.urlsafe_b64encode(b"\x22" * 32).decode().rstrip("=")
CID = "Ov23liAbCdEfGh123456"
SEC = "0123456789abcdef0123456789abcdef0123zz9q"  # 40 characters, ends in « 9q »


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (*vault.NAMES, "BIRD_PUBLIC_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BIRD_DATA_KEY", DATA_KEY)
    yield
    vault.install(None)  # never a vault of this file in another test


def make(fake: FakeSupabase | None = None, **kw):
    fake = fake or FakeSupabase(fixed_code="123456")
    opts = dict(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, supabase_url=URL,
                supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE, admin_code=CODE,
                accounts=False)  # fmt: skip
    opts.update(kw)
    app = create_app(Settings(**opts))
    if app.state.accounts.auth is not None:
        app.state.accounts.auth._client = fake.client()
    return app, fake


def signed(app) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/admin/session", json={"code": CODE}).status_code == 200
    return c


def put(c, name, value, **headers):
    return c.post(f"/api/admin/vault/{name}", json={"value": value}, headers={**WRITE, **headers})


def row(c, name):
    return next(r for r in c.get("/api/admin/vault").json()["settings"] if r["name"] == name)


# ---------------------------------------------------------------- sealing


def test_sealing_round_trip_and_a_wrong_key_refuses():
    ring = crypto.Keyring.parse(DATA_KEY)
    kid, blob = crypto.seal(ring, {"v": SEC}, uid=vault.UID, kind="setting", rid="BIRD_GITHUB_CLIENT_SECRET")
    assert SEC.encode() not in blob
    got = crypto.open_(ring, kid, blob, uid=vault.UID, kind="setting", rid="BIRD_GITHUB_CLIENT_SECRET")
    assert got == {"v": SEC}
    with pytest.raises(crypto.SealError):  # another key
        crypto.open_(crypto.Keyring.parse(OTHER_KEY), kid, blob, uid=vault.UID, kind="setting",
                     rid="BIRD_GITHUB_CLIENT_SECRET")  # fmt: skip
    with pytest.raises(crypto.SealError):  # the same bytes moved under another setting's name
        crypto.open_(ring, kid, blob, uid=vault.UID, kind="setting", rid="BIRD_GITHUB_CLIENT_ID")


def test_a_value_sealed_with_another_key_is_unreadable_and_never_used():
    app, fake = make()
    c = signed(app)
    assert put(c, "BIRD_GITHUB_CLIENT_SECRET", SEC).status_code == 200
    stored = fake.vault["BIRD_GITHUB_CLIENT_SECRET"]
    assert SEC not in json.dumps(stored)  # the database holds sealed bytes only
    # the deployment's key changed: the row no longer opens, and nothing falls back to it
    vault.current().ring = crypto.Keyring.parse(OTHER_KEY)
    vault.current().refresh(force=True)
    assert vault.setting("BIRD_GITHUB_CLIENT_SECRET") is None
    r = row(c, "BIRD_GITHUB_CLIENT_SECRET")
    assert r["unreadable"] is True and r["source"] == "none" and r["hint"] is None


def test_without_a_data_key_nothing_is_stored(monkeypatch):
    monkeypatch.delenv("BIRD_DATA_KEY")
    app, fake = make()
    c = signed(app)
    view = c.get("/api/admin/vault").json()
    assert view["available"] is False and view["reason"] == "no_data_key"
    r = put(c, "BIRD_GITHUB_CLIENT_SECRET", SEC)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "no_data_key" and fake.vault == {}


# ---------------------------------------------------------------- the console's routes


def test_set_replace_delete_never_return_or_log_a_secret(capsys):
    app, fake = make()
    c = signed(app)
    view = c.get("/api/admin/vault")
    assert view.status_code == 200 and view.headers["cache-control"] == "no-store"
    assert {r["name"] for r in view.json()["settings"]} == set(vault.NAMES)
    assert all(r["source"] == "none" and r["hint"] is None for r in view.json()["settings"])

    r = put(c, "BIRD_GITHUB_CLIENT_SECRET", "  " + SEC + "\n")  # pasted with blanks: trimmed
    assert r.status_code == 200 and SEC not in r.text and SEC[:-2] not in r.text
    got = r.json()["setting"]
    assert got["source"] == "vault" and got["hint"] == "•••• 9q" and got["set_at"]
    r = put(c, "BIRD_GITHUB_CLIENT_ID", CID)
    assert r.json()["setting"]["hint"] == CID  # not a secret: shown whole
    assert vault.setting("BIRD_GITHUB_CLIENT_SECRET") == SEC

    new = SEC[:-2] + "x7"
    assert put(c, "BIRD_GITHUB_CLIENT_SECRET", new).json()["setting"]["hint"] == "•••• x7"
    assert vault.setting("BIRD_GITHUB_CLIENT_SECRET") == new  # refreshed at once after a write
    listing = c.get("/api/admin/vault").text
    assert SEC not in listing and new not in listing and new[:-2] not in listing

    d = c.post("/api/admin/vault/BIRD_GITHUB_CLIENT_SECRET/delete", headers=WRITE)
    assert d.status_code == 200 and d.json()["setting"]["source"] == "none"
    assert vault.setting("BIRD_GITHUB_CLIENT_SECRET") is None and "BIRD_GITHUB_CLIENT_SECRET" not in fake.vault
    assert c.post("/api/admin/vault/BIRD_GITHUB_CLIENT_SECRET/delete", headers=WRITE).status_code == 404

    out = capsys.readouterr().out + capsys.readouterr().err
    assert SEC not in out and new not in out and SEC[-8:] not in out
    lines = [json.loads(x) for x in out.splitlines() if x.startswith("{") and '"vault_' in x]
    assert [x["action"] for x in lines] == ["vault_set", "vault_set", "vault_replace", "vault_delete", "vault_delete"]
    assert all(set(x) <= {"event", "action", "via", "ok", "setting"} for x in lines)
    assert lines[0]["setting"] == "BIRD_GITHUB_CLIENT_SECRET"


def test_values_are_validated_without_being_repeated():
    app, fake = make()
    c = signed(app)
    for bad in ("short", "has space inside the secret value!!", "a" * 129, "é" * 30, "tab\tinside-0123456789abcdef"):
        r = put(c, "BIRD_GITHUB_CLIENT_SECRET", bad)
        assert r.status_code == 422 and bad not in r.text
    huge = "Z" * 5000
    r = put(c, "BIRD_GITHUB_CLIENT_SECRET", huge)
    assert r.status_code == 422 and huge not in r.text
    assert c.post("/api/admin/vault/BIRD_GITHUB_CLIENT_SECRET", json={"value": SEC, "x": 1}, headers=WRITE).status_code == 422
    # only the catalog's names
    assert put(c, "BIRD_SUPABASE_SECRET_KEY", "x" * 40).status_code == 404
    assert put(c, "PATH", "/tmp").status_code == 404
    assert fake.vault == {}


def test_auth_is_required_for_every_call():
    app, fake = make()
    c = TestClient(app)
    assert c.get("/api/admin/vault").status_code == 401
    assert put(c, "BIRD_GITHUB_CLIENT_SECRET", SEC).status_code == 401
    assert c.post("/api/admin/vault/BIRD_GITHUB_CLIENT_SECRET/delete", headers=WRITE).status_code == 401
    assert c.post("/api/admin/vault/test/github", headers=WRITE).status_code == 401
    assert fake.vault == {}
    # no door at all: the routes do not exist
    app2, _ = make(admin_code=None)
    assert TestClient(app2).get("/api/admin/vault").status_code == 404


def test_writes_want_the_same_origin_and_the_console_header():
    app, fake = make()
    c = signed(app)
    assert c.post("/api/admin/vault/BIRD_GITHUB_CLIENT_SECRET", json={"value": SEC}).status_code == 403
    assert put(c, "BIRD_GITHUB_CLIENT_SECRET", SEC, Origin="https://evil.example").status_code == 403
    assert put(c, "BIRD_GITHUB_CLIENT_SECRET", SEC, **{"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.post("/api/admin/vault/BIRD_GITHUB_CLIENT_SECRET/delete").status_code == 403
    assert fake.vault == {}


def test_writes_are_rate_limited():
    app, _ = make()
    c = signed(app)
    codes = [put(c, "BIRD_GITHUB_CLIENT_ID", CID).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


def test_a_database_away_is_said_without_the_value(capsys):
    app, fake = make()
    c = signed(app)
    fake.down = True
    r = put(c, "BIRD_GITHUB_CLIENT_SECRET", SEC)
    assert r.status_code == 503 and SEC not in r.text
    assert SEC not in capsys.readouterr().out


# ---------------------------------------------------------------- runtime: precedence, cache, GitHub's sign-in


def test_environment_wins_over_the_sealed_value(monkeypatch):
    app, _ = make()
    c = signed(app)
    put(c, "BIRD_GITHUB_CLIENT_ID", CID)
    assert vault.setting("BIRD_GITHUB_CLIENT_ID") == CID and vault.source("BIRD_GITHUB_CLIENT_ID") == "vault"
    monkeypatch.setenv("BIRD_GITHUB_CLIENT_ID", "Iv1.0123456789abcdef")
    assert vault.setting("BIRD_GITHUB_CLIENT_ID") == "Iv1.0123456789abcdef"
    r = row(c, "BIRD_GITHUB_CLIENT_ID")
    assert r["source"] == "env" and r["stored"] is True and r["hint"] == "Iv1.0123456789abcdef"
    # a name outside the catalog is never looked up in the vault
    assert vault.setting("BIRD_SOMETHING_ELSE") is None


def test_the_cache_reads_the_database_again_after_its_ttl():
    app, fake = make()
    c = signed(app)
    put(c, "BIRD_GITHUB_CLIENT_ID", CID)
    v = vault.current()
    now = [1000.0]
    v.clock = lambda: now[0]
    v.refresh(force=True)
    fake.vault.clear()  # another instance deleted it
    assert v.get("BIRD_GITHUB_CLIENT_ID") == CID  # still cached
    now[0] += vault.TTL_S + 1
    assert v.get("BIRD_GITHUB_CLIENT_ID") is None


def test_github_sign_in_picks_up_the_sealed_values():
    app, fake = make()
    c = signed(app)
    assert codegit_web._oauth_cfg() is None
    assert c.get("/api/code/github/config").json() == {"oauth": False}
    put(c, "BIRD_GITHUB_CLIENT_ID", CID)
    put(c, "BIRD_GITHUB_CLIENT_SECRET", SEC)
    assert codegit_web._oauth_cfg() == (CID, SEC)
    assert c.get("/api/code/github/config").json() == {"oauth": True}
    r = c.get("/api/code/github/oauth/start", follow_redirects=False)
    assert r.status_code == 302 and f"client_id={CID}" in r.headers["location"] and SEC not in r.headers["location"]


def test_the_github_check_builds_the_url_and_sends_nothing(monkeypatch):
    from birds.harness import guard

    def no_egress(*a, **k):
        raise AssertionError("the check must not call out")

    monkeypatch.setattr(guard, "check_url", no_egress)
    monkeypatch.setattr(guard, "pinned_stream", no_egress)
    app, fake = make()
    c = signed(app)
    got = c.post("/api/admin/vault/test/github", headers=WRITE).json()
    assert got["ok"] is False and {x["id"]: x["ok"] for x in got["checks"]}["id_set"] is False
    fake_calls = len(fake.calls)
    monkeypatch.setenv("BIRD_GITHUB_CLIENT_ID", CID)
    monkeypatch.setenv("BIRD_GITHUB_CLIENT_SECRET", SEC)
    monkeypatch.setenv("BIRD_PUBLIC_URL", "https://www.askbird.io")
    got = c.post("/api/admin/vault/test/github", headers=WRITE).json()
    assert got["ok"] is True and all(x["ok"] for x in got["checks"])
    assert got["callback"] == "https://www.askbird.io/api/code/github/oauth/callback"
    assert got["authorize"].startswith("https://github.com/login/oauth/authorize?client_id=" + CID)
    assert SEC not in json.dumps(got)
    monkeypatch.setenv("BIRD_GITHUB_CLIENT_ID", "not-a-github-id")
    got = c.post("/api/admin/vault/test/github", headers=WRITE).json()
    assert {x["id"]: x["ok"] for x in got["checks"]}["id_format"] is False
    assert len(fake.calls) == fake_calls  # with the values in the environment, not even the database is asked
    assert c.post("/api/admin/vault/test/nope", headers=WRITE).status_code == 404


def test_hints_never_show_more_than_two_characters_of_a_secret():
    spec = vault.SPECS["BIRD_GITHUB_CLIENT_SECRET"]
    assert vault.hint(spec, SEC) == "•••• 9q"
    assert vault.hint(spec, "short-secret") == "•••• et"
    assert vault.hint(spec, "tiny") == "••••"
    assert vault.hint(vault.SPECS["BIRD_GITHUB_CLIENT_ID"], CID) == CID
    assert "secret" not in repr(vault.current() or vault.Vault(None, None))


def test_the_catalog_is_complete():
    for spec in vault.CATALOG:
        assert spec.name.startswith("BIRD_") and spec.group in {g.id for g in vault.GROUPS}
        for field in (spec.label, spec.help, spec.where):
            assert set(field) == {"fr", "en"} and all(v.strip() for v in field.values())
        assert spec.max_len <= vault.VALUE_MAX
