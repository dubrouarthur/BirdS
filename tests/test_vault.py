"""« Réglages sécurisés » (birds/web/vault.py, docs/ADMIN.md): the owner pastes a setting's value in the console, the
server seals it (AES-256-GCM, BIRD_DATA_KEY) and keeps it in Supabase (tests/fake_supabase.py), never gives it back
to a browser nor writes it in a log; the environment keeps precedence; GitHub's sign-in picks the sealed value up."""

from __future__ import annotations

import asyncio
import base64
import json
import threading
import time

import pytest

pytest.importorskip("fastapi")

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.web import admin, codegit_web, vault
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
    assert all(set(x) <= {"event", "action", "via", "ok", "setting", "public"} for x in lines)
    assert lines[0]["setting"] == "BIRD_GITHUB_CLIENT_SECRET"
    # a secret's line never carries a value; the client id's (public by nature) says old -> new, for an alert
    assert all("public" not in x for x in lines if x["setting"] == "BIRD_GITHUB_CLIENT_SECRET")
    assert lines[1]["public"] == {"from": None, "to": CID}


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
    # a secret from the environment: not even its last characters reach the console
    monkeypatch.setenv("BIRD_GITHUB_CLIENT_SECRET", SEC)
    r = row(c, "BIRD_GITHUB_CLIENT_SECRET")
    assert r["source"] == "env" and r["hint"] == "••••" and SEC[-2:] not in json.dumps(r)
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
    # due: served from the cache at once while ONE background thread reads the database (stale-while-revalidate)
    gate, inner = threading.Event(), v.rpc
    v.rpc = lambda n, a: (gate.wait(5), inner(n, a))[1]
    assert v.get("BIRD_GITHUB_CLIENT_ID") == CID
    assert v.get("BIRD_GITHUB_CLIENT_ID") == CID  # no second reader, nobody waits
    gate.set()
    v.join(5)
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


def test_google_brief_vault_check_is_local_and_the_runtime_can_read_the_sealed_pair(monkeypatch, capsys):
    from birds.web.studio import personal, personal_google

    def no_google(*args, **kwargs):
        pytest.fail("the administrator's local check must never contact Google")

    monkeypatch.setattr(personal_google, "HTTP_FACTORY", no_google)
    monkeypatch.setenv("BIRD_PUBLIC_URL", "https://www.askbird.io/")
    app, fake = make()
    c = signed(app)
    user = "123456789-testonly.apps.googleusercontent.com"
    secret = "synthetic-web-client-value"
    ident = "BIRD_GOOGLE_CLIENT_ID"
    key = "BIRD_GOOGLE_CLIENT_SECRET"
    callback = "https://www.askbird.io/api/personal/google/callback"
    route = "/api/admin/vault/test/google"
    data = c.get("/api/admin/vault").json()
    group = next(g for g in data["groups"] if g["id"] == "google")
    assert group["test"] and set(group["label"]) == {"fr", "en"}
    assert {r["name"]: r["secret"] for r in data["settings"] if r["group"] == "google"} == {
        ident: False, key: True, "BIRD_GOOGLE_BRIEF": False}
    assert c.post(route).status_code == 403
    before = c.post(route, headers=WRITE).json()
    assert before["ok"] is False and before["callback"] == callback and before["local_only"]
    assert personal._provider() is None
    for spec, raw in ((ident, "user@example.test"), (ident, secret), (key, "short"), (key, "a phrase with spaces")):
        rejected = put(c, spec, raw)
        assert rejected.status_code == 422 and raw not in rejected.text
    assert put(c, ident, user).status_code == 200 and personal._provider() is None
    saved = put(c, key, secret)
    assert saved.status_code == 200
    assert secret not in saved.text and secret not in json.dumps(fake.vault)
    assert row(c, key)["hint"] == "•••• ue"
    assert personal._provider() is None
    assert codegit_web._oauth_cfg() is None
    result = c.post(route, headers=WRITE).json()
    assert result["ok"] and result["local_only"] and result["callback"] == callback
    assert vault.setting("BIRD_GOOGLE_BRIEF") is None
    assert {a["id"]: a["ok"] for a in result["checks"]} == {
        "google_id": True, "google_secret": True, "google_callback": True}
    assert "authorize" not in result and secret not in json.dumps(result)
    assert put(c, "BIRD_GOOGLE_BRIEF", "both").status_code == 200
    active = personal._provider()
    assert (active.client, active.secret, active.redirect) == (user, secret, callback)
    assert set(active.sources) == {"gmail", "calendar"}
    assert c.post(f"/api/admin/vault/{key}/delete", headers=WRITE).status_code == 200
    assert personal._provider() is None and not c.post(route, headers=WRITE).json()["ok"]
    assert secret not in capsys.readouterr().out


def test_google_publication_requires_explicit_choice_and_respects_override(monkeypatch):
    from birds.web.studio import personal

    app, _ = make()
    c = signed(app)
    name = "BIRD_GOOGLE_BRIEF"
    assert row(c, name)["source"] == "none"
    assert c.post(f"/api/admin/vault/{name}", json={"value": "both"}).status_code == 403
    assert put(c, name, "all").status_code == 422
    assert vault.setting(name) is None
    monkeypatch.setenv("BIRD_PUBLIC_URL", "https://bird.example")
    monkeypatch.setenv("BIRD_GOOGLE_CLIENT_ID", "123456789-testonly.apps.googleusercontent.com")
    monkeypatch.setenv("BIRD_GOOGLE_CLIENT_SECRET", "synthetic-web-client-value")
    for mode in ("calendar", "gmail", "both", "off"):
        assert put(c, name, mode).status_code == 200
        assert vault.setting(name) == mode == row(c, name)["hint"]
        assert c.post("/api/admin/vault/test/google", headers=WRITE).json()["ok"]
        provider = personal._provider()
        if mode == "off":
            assert provider is None
        else:
            assert set(provider.sources) == ({"gmail", "calendar"} if mode == "both" else {mode})
    monkeypatch.setenv(name, "gmail")
    assert put(c, name, "calendar").status_code == 200
    assert row(c, name)["source"] == "env" and vault.setting(name) == "gmail"
    monkeypatch.delenv(name)
    assert vault.setting(name) == "calendar"
    assert c.post(f"/api/admin/vault/{name}/delete", headers=WRITE).status_code == 200
    assert vault.setting(name) is None


@pytest.mark.parametrize("origin", [
    "", "http://bird.example", "https://bird.example/wrong", "https://bird.example:70000",
    "https://bird.example?query=private", "https://bird.example#private", "https://user:private@bird.example",
])
def test_google_check_requires_a_public_https_origin_and_never_uses_the_request_host(monkeypatch, origin):
    monkeypatch.setenv("BIRD_PUBLIC_URL", origin)
    monkeypatch.setenv("BIRD_GOOGLE_CLIENT_ID", "123456789-testonly.apps.googleusercontent.com")
    monkeypatch.setenv("BIRD_GOOGLE_CLIENT_SECRET", "synthetic-web-client-value")
    got = vault.check_group("google", "https://request.example")
    assert not got["ok"] and got["callback"] is None
    assert "private" not in json.dumps(got) and "synthetic-web-client-value" not in json.dumps(got)
    assert {a["id"]: a["ok"] for a in got["checks"]} == {
        "google_id": True, "google_secret": True, "google_callback": False}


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


# ---------------------------------------------------------------- hardening (security review of the vault)


def _ring(raw=DATA_KEY):
    return crypto.Keyring.parse(raw)


def _memory_db():
    """The three functions of 0018_vault.sql over a dict, without HTTP (a direct ``rpc``)."""
    fake = FakeSupabase(fixed_code="123456")
    client = fake.client()

    def rpc(name, args):
        r = client.post(f"{URL}/rest/v1/rpc/{name}", json=args, headers={"apikey": SECRET, "Authorization": f"Bearer {SECRET}"})
        if r.status_code != 200:
            raise RuntimeError("unavailable")
        return r.json()

    return fake, rpc


def test_a_slow_database_never_blocks_the_event_loop_nor_a_reader():
    fake, rpc = _memory_db()
    v = vault.Vault(rpc, _ring())
    v.put("BIRD_GITHUB_CLIENT_ID", CID)
    gate = threading.Event()
    v.rpc = lambda n, a: (gate.wait(5), rpc(n, a))[1]
    v._loaded -= vault.TTL_S + 1  # due

    async def on_the_loop():
        t0 = time.monotonic()
        got = v.get("BIRD_GITHUB_CLIENT_ID")
        return got, time.monotonic() - t0

    got, took = asyncio.run(on_the_loop())
    assert got == CID and took < 0.5  # the cached value, at once; the read goes on in the background
    # another thread meanwhile (a worker of /api/code/github/config): never waits on the reader's lock
    t0 = time.monotonic()
    assert v.get("BIRD_GITHUB_CLIENT_ID") == CID and time.monotonic() - t0 < 0.5
    gate.set()
    v.join(5)


def test_the_first_read_never_runs_on_the_event_loop():
    fake, rpc = _memory_db()
    vault.Vault(rpc, _ring()).put("BIRD_GITHUB_CLIENT_ID", CID)
    gate = threading.Event()
    v = vault.Vault(lambda n, a: (gate.wait(5), rpc(n, a))[1], _ring())

    async def on_the_loop():
        t0 = time.monotonic()
        return v.get("BIRD_GITHUB_CLIENT_ID"), time.monotonic() - t0

    got, took = asyncio.run(on_the_loop())
    assert got is None and took < 0.5  # nothing cached yet: none, without waiting (fails closed)
    gate.set()
    v.join(5)
    assert v.get("BIRD_GITHUB_CLIENT_ID") == CID


def test_the_github_callback_reads_the_settings_off_the_event_loop(monkeypatch):
    seen = []

    def spy():
        try:
            asyncio.get_running_loop()
            seen.append("loop")
        except RuntimeError:
            seen.append("thread")
        return None

    monkeypatch.setattr(codegit_web, "_oauth_cfg", spy)
    app, _ = make()
    r = TestClient(app).get("/api/code/github/oauth/callback?code=abcdefgh12&state=x")
    assert r.status_code == 404 and seen == ["thread"]


def test_values_are_dropped_when_the_database_stays_away_too_long():
    fake, rpc = _memory_db()
    now = [1000.0]
    v = vault.Vault(rpc, _ring(), clock=lambda: now[0])
    v.put("BIRD_GITHUB_CLIENT_SECRET", SEC)
    fake.down = True
    now[0] += vault.TTL_S + 1
    assert v.get("BIRD_GITHUB_CLIENT_SECRET") == SEC  # within the limit: the last value stays
    v.join(5)
    assert v.last_error == "unavailable"
    now[0] = 1000.0 + vault.MAX_STALE_S + 1
    assert v.get("BIRD_GITHUB_CLIENT_SECRET") is None  # past it: fail closed (a deleted secret does not live on)
    v.join(5)
    assert v.entries() == {}
    fake.down = False
    now[0] += vault.RETRY_S + 1
    v.refresh(force=True)
    assert v.get("BIRD_GITHUB_CLIENT_SECRET") == SEC


def test_an_older_sealed_value_put_back_is_refused(capsys):
    fake, rpc = _memory_db()
    v = vault.Vault(rpc, _ring())
    v.put("BIRD_GITHUB_CLIENT_SECRET", SEC)
    old_row = dict(fake.vault["BIRD_GITHUB_CLIENT_SECRET"])
    new = SEC[:-2] + "x7"
    v.put("BIRD_GITHUB_CLIENT_SECRET", new)
    assert fake.vault["BIRD_GITHUB_CLIENT_SECRET"]["rev"] > old_row["rev"]
    # through the functions (the secret key's holder): an old revision is refused, even after a delete
    old_args = {"n": "BIRD_GITHUB_CLIENT_SECRET", "kid": old_row["key_id"], "b64": old_row["blob"], "r": old_row["rev"]}
    assert rpc("bird_vault_put", old_args) == {"ok": False, "reason": "stale"}
    v.delete("BIRD_GITHUB_CLIENT_SECRET")
    assert rpc("bird_vault_put", old_args) == {"ok": False, "reason": "stale"}
    v.put("BIRD_GITHUB_CLIENT_SECRET", new)
    # raw database access (a restored backup): row and revision rewound together; this process refuses it
    fake.vault["BIRD_GITHUB_CLIENT_SECRET"] = old_row
    v.refresh(force=True)
    assert v.get("BIRD_GITHUB_CLIENT_SECRET") is None
    assert v.entries()["BIRD_GITHUB_CLIENT_SECRET"]["rolled_back"] is True
    # the sealed revision must be the row's: an old blob under a new revision number does not open either
    fake.vault["BIRD_GITHUB_CLIENT_SECRET"] = {**old_row, "rev": old_row["rev"] + 10**9}
    v.refresh(force=True)
    assert v.get("BIRD_GITHUB_CLIENT_SECRET") is None
    out = capsys.readouterr().out
    assert SEC not in out and new not in out
    actions = [json.loads(x)["action"] for x in out.splitlines() if x.startswith("{")]
    assert "vault_rolled_back" in actions and "vault_mismatch" in actions


def test_rotation_flags_and_reseals_the_values_on_the_old_key():
    fake, rpc = _memory_db()
    old = "k1:" + base64.urlsafe_b64encode(b"\x11" * 32).decode().rstrip("=")
    new = "k2:" + base64.urlsafe_b64encode(b"\x33" * 32).decode().rstrip("=")
    vault.Vault(rpc, _ring(old)).put("BIRD_GITHUB_CLIENT_SECRET", SEC)
    vault.Vault(rpc, _ring(old)).put("BIRD_GITHUB_CLIENT_ID", CID)
    partners = {"BIRD_CATALOGUE_HF_TOKEN": "hf_synthetic_catalogue", "BIRD_CATALOGUE_OVH_TOKEN": "fictitious.ovh.key"}
    for name, value in partners.items():
        vault.Vault(rpc, _ring(old)).put(name, value)
    both = vault.Vault(rpc, _ring(new + "," + old))
    assert both.entries()["BIRD_GITHUB_CLIENT_SECRET"]["reseal"] is True
    vault.install(both)
    view = vault.public_view(both)
    assert {r["name"] for r in view["settings"] if r["reseal"]} == {
        "BIRD_GITHUB_CLIENT_ID", "BIRD_GITHUB_CLIENT_SECRET", *partners}
    assert all(v not in json.dumps(view) for v in partners.values())
    got = both.reseal_all()
    assert got == {"resealed": 4, "changed": 0, "left": 0}
    assert {r["key_id"] for r in fake.vault.values()} == {"k2"}
    assert both.reseal_all() == {"resealed": 0, "changed": 0, "left": 0}
    only_new = vault.Vault(rpc, _ring(new))  # the old key dropped: everything still opens
    assert only_new.get("BIRD_GITHUB_CLIENT_SECRET") == SEC and only_new.get("BIRD_GITHUB_CLIENT_ID") == CID
    assert all(only_new.get(k) == v for k, v in partners.items())


def test_the_rekey_script_reseals_the_vault_and_refuses_to_finish_with_rows_left(capsys):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("rekey_vault", Path(__file__).parents[1] / "scripts/rekey_workspace.py")
    rekey = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rekey)
    fake, rpc = _memory_db()
    old = "k1:" + base64.urlsafe_b64encode(b"\x11" * 32).decode().rstrip("=")
    new = "k2:" + base64.urlsafe_b64encode(b"\x33" * 32).decode().rstrip("=")
    gone = "k0:" + base64.urlsafe_b64encode(b"\x44" * 32).decode().rstrip("=")
    vault.Vault(rpc, _ring(old)).put("BIRD_GITHUB_CLIENT_SECRET", SEC)
    vault.Vault(rpc, _ring(gone)).put("BIRD_GITHUB_CLIENT_ID", CID)  # its key is already gone: cannot be re-sealed
    assert rekey.reseal_vault(rpc, _ring(new + "," + old)) == 1
    out = capsys.readouterr().out
    assert SEC not in out and CID not in out and '"resealed": 1' in out
    assert fake.vault["BIRD_GITHUB_CLIENT_SECRET"]["key_id"] == "k2"


def test_a_code_session_changes_a_sealed_setting_only_with_the_code_just_typed(monkeypatch):
    app, fake = make()
    c = signed(app)
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + vault.STEP_UP_S + 60)  # signed in 6 minutes ago
    r = put(c, "BIRD_GITHUB_CLIENT_ID", CID)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "reauth" and fake.vault == {}
    d = c.post("/api/admin/vault/BIRD_GITHUB_CLIENT_ID/delete", headers=WRITE)
    assert d.status_code == 403 and d.json()["detail"]["code"] == "reauth"
    # reading and « Tester » stay open; the code typed again opens the writes for 5 minutes
    assert c.get("/api/admin/vault").status_code == 200
    assert c.post("/api/admin/vault/test/github", headers=WRITE).status_code == 200
    assert c.post("/api/admin/session", json={"code": CODE}).status_code == 200
    assert put(c, "BIRD_GITHUB_CLIENT_ID", CID).status_code == 200


def test_with_the_account_door_open_the_shared_code_cannot_change_a_sealed_setting(monkeypatch):
    app, fake = make()
    c = signed(app)
    monkeypatch.setattr(admin.Admin, "by_account", property(lambda self: True))
    r = put(c, "BIRD_GITHUB_CLIENT_ID", CID)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "account_door" and fake.vault == {}


def test_the_github_check_warns_about_an_http_callback(monkeypatch):
    app, _ = make()
    c = signed(app)
    monkeypatch.setenv("BIRD_GITHUB_CLIENT_ID", CID)
    monkeypatch.setenv("BIRD_GITHUB_CLIENT_SECRET", SEC)
    got = c.post("/api/admin/vault/test/github", headers=WRITE).json()  # TestClient: http://testserver
    checks = {x["id"]: x["ok"] for x in got["checks"]}
    assert checks["callback_https"] is False and got["ok"] is True  # advice, not a failure
    monkeypatch.setenv("BIRD_PUBLIC_URL", "https://www.askbird.io")
    got = c.post("/api/admin/vault/test/github", headers=WRITE).json()
    assert {x["id"]: x["ok"] for x in got["checks"]}["callback_https"] is True


def test_the_migration_keeps_a_revision_high_water_mark():
    from pathlib import Path

    sql = (Path(__file__).parents[1] / "deploy/supabase/migrations/0018_vault.sql").read_text()
    for part in ("create table if not exists bird.vault_rev", "r <= v_high", "'stale'", "'changed'",
                 "greatest(bird.vault_rev.rev, excluded.rev)", "revoke all on bird.vault_rev from public, anon, authenticated",
                 "grant execute on function public.bird_vault_put(text, text, text, bigint, bigint) to service_role"):  # fmt: skip
        assert part in sql, part
    # the delete keeps the high-water mark: only bird.vault loses the row
    delete = sql[sql.index("function public.bird_vault_delete"):]
    assert "vault_rev" not in delete.split("$$")[1]
