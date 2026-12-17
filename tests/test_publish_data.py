"""« Garder les données » (birds/web/publish_data.py, publish_supabase.py, publish_data_web.py) against a fake of
Supabase's Management API (tests/publish_fakes.py): the data plan read with a strict schema, the SQL written from it
(hostile identifiers never reach it), the OAuth connection with PKCE and its refusals, a token renewed, the project
list and creation, the signed card, the data step before anything goes online, what is said when it fails, no secret
in any answer or event, and nothing at all without the settings or without a valid plan."""

from __future__ import annotations

import json
import random
import re
import string
from urllib.parse import parse_qs, urlsplit

import pytest

from birds.web import publish_data as pdata
from birds.web import publish_data_web, publish_web, tokens
from birds.web import publish_supabase as ps
from birds.web.studio import seal
from tests import publish_fakes as fk
from tests import test_codegit_web as web
from tests import test_publish_web as base
from tests.test_publish_web import ADA, API, site  # noqa: F401 - the shared fixture (a fake Vercel, GitHub, Supabase)

PLAN = {"version": 1, "tables": [
    {"name": "guests", "access": "public-read",
     "columns": [{"name": "name", "type": "text", "required": True}, {"name": "plus_one", "type": "boolean"}]},
    {"name": "notes", "access": "owner-only", "columns": [{"name": "body", "type": "text"}]}]}
REF = "abcdefghijklmnopqrst"
FILES = [{"path": "index.html", "text": base.PAGE}, {"path": "app.js", "text": "window.App = {};\n"},
         {"path": "bird.data.json", "text": json.dumps(PLAN)}]


def raw(doc) -> bytes:
    return json.dumps(doc).encode()


# ---------------------------------------------------------------- the plan: a strict schema, or nothing


def test_a_valid_plan_is_read_and_summarised():
    plan = pdata.parse(raw(PLAN))
    assert [t["name"] for t in plan["tables"]] == ["guests", "notes"]
    assert plan["tables"][0]["columns"][1] == {"name": "plus_one", "type": "boolean", "required": False}
    assert pdata.plan_of({"bird.data.json": raw(PLAN), "index.html": b"x"}) == plan
    assert pdata.plan_of({"index.html": b"x"}) is None and pdata.plan_of({"data/bird.data.json": raw(PLAN)}) is None
    assert pdata.summary(plan)[1] == {"name": "notes", "access": "owner-only", "columns": [{"name": "body", "type": "text", "required": False}]}


@pytest.mark.parametrize("doc", [
    None, [], "x", {}, {"version": 1}, {"version": 2, "tables": PLAN["tables"]}, {"version": True, "tables": PLAN["tables"]},
    {"version": 1, "tables": []}, {"version": 1, "tables": PLAN["tables"], "sql": "drop table users"},
    {"version": 1, "tables": [{"name": "a", "access": "public-write", "columns": [{"name": "b", "type": "text"}]}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": []}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": [{"name": "b", "type": "text"}], "policy": "using (true)"}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": [{"name": "b", "type": "text; drop table x"}]}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": [{"name": "b", "type": "text", "default": "now()"}]}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": [{"name": "b", "type": "text", "required": "yes"}]}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": [{"name": "id", "type": "text"}]}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": [{"name": "user_id", "type": "text"}]}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": [{"name": "b", "type": "text"}, {"name": "b", "type": "text"}]}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": [{"name": "b", "type": "text"}]}] * 2},
    {"version": 1, "tables": [{"name": "pg_class", "access": "owner-only", "columns": [{"name": "b", "type": "text"}]}]},
    {"version": 1, "tables": [{"name": "a", "access": "owner-only", "columns": [{"name": "b", "type": "text"}]}] * 13},
])  # fmt: skip
def test_anything_outside_the_schema_is_no_plan_at_all(doc):
    assert pdata.parse(raw(doc)) is None


def test_bytes_that_are_not_a_plan_are_no_plan():
    for junk in (b"", b"{", b"\xff\xfe", b'{"version":1,"version":1,"tables":[]}', b"[" * 5000, b"x" * (pdata.MAX_BYTES + 1), "texte"):
        assert pdata.parse(junk) is None
    twice = b'{"version":1,"tables":[{"name":"a","name":"b","access":"owner-only","columns":[{"name":"c","type":"text"}]}]}'
    assert pdata.parse(twice) is None  # a duplicate key: two readers could disagree


HOSTILE = ['a"; drop table users; --', "a'; select pg_sleep(9); --", "Users", "a b", "a-b", "é", "a.b", "public.a", "", "1a",
           "a" * 41, "a\nb", "a\x00", "$bird$", "a$$", "a;b", 'a"b', "a'b", "a\\b", "ａ", "pg_catalog", "a/*", "a--b", "A", "_a"]


@pytest.mark.parametrize("name", HOSTILE)
def test_a_hostile_identifier_never_makes_a_plan(name):
    for doc in ({"version": 1, "tables": [{"name": name, "access": "owner-only", "columns": [{"name": "c", "type": "text"}]}]},
                {"version": 1, "tables": [{"name": "t", "access": "owner-only", "columns": [{"name": name, "type": "text"}]}]}):
        assert pdata.parse(raw(doc)) is None
    with pytest.raises(ValueError):  # and the generator refuses it even if a caller skipped the schema
        pdata.table_sql({"name": name, "access": "owner-only", "columns": [{"name": "c", "type": "text"}]})
    with pytest.raises(ValueError):
        pdata.table_sql({"name": "t", "access": "owner-only", "columns": [{"name": "c", "type": name}]})


DESTRUCTIVE = re.compile(r"\bdrop\b|\btruncate\b|\bdelete\s+from\b|\balter\s+column\b|\brename\b|\bdisable\b|\bset\s+data\s+type\b|"
                         r"\brevoke\b|\bcreate\s+or\s+replace\b|\binsert\s+into\b|\bupdate\s+public\b", re.I)


def random_plan(rng: random.Random) -> dict:
    name = lambda: rng.choice(string.ascii_lowercase) + "".join(rng.choice(string.ascii_lowercase + string.digits + "_") for _ in range(rng.randint(0, 39)))  # noqa: E731
    tables, used = [], set()
    for _ in range(rng.randint(1, pdata.MAX_TABLES)):
        t = name()
        if t in used or t.startswith("pg_"):
            continue
        used.add(t)
        cols = {name() for _ in range(rng.randint(1, 8))} - set(pdata.OWN)
        cols = {c for c in cols if not c.startswith("pg_")} or {"c"}
        tables.append({"name": t, "access": rng.choice(pdata.ACCESS),
                       "columns": [{"name": c, "type": rng.choice(list(pdata.TYPES)), "required": rng.random() < 0.3} for c in sorted(cols)]})
    return {"version": 1, "tables": tables or [{"name": "t", "access": "owner-only", "columns": [{"name": "c", "type": "text"}]}]}


def test_the_sql_of_any_valid_plan_is_whitelisted_quoted_secured_and_never_destructive():
    rng = random.Random(20261217)
    for _ in range(300):
        plan = pdata.parse(raw(random_plan(rng)))
        assert plan is not None
        for t in plan["tables"]:
            sql = pdata.table_sql(t)
            assert sql.startswith("do $bird$\nbegin\n") and sql.endswith("end\n$bird$;") and sql.count("$bird$") == 2
            assert not DESTRUCTIVE.search(sql), sql
            # every character is of a small alphabet: nothing a name could smuggle (no backslash, no other dollar)
            assert re.fullmatch(r"[a-z0-9_ \n\"'().,;:=$]+", sql), sql
            # every identifier is quoted, and is one of the plan's or one of Bird's own
            allowed = {t["name"], *(c["name"] for c in t["columns"]), *pdata.OWN, "bird_read", "bird_insert", "bird_update", "bird_delete"}
            assert set(re.findall(r'"([^"]*)"', sql)) <= allowed
            assert set(re.findall(r"'([^']*)'", sql)) <= {"public", t["name"], pdata.MARK, "bird_read", "bird_insert", "bird_update", "bird_delete"}
            assert f'alter table public."{t["name"]}" enable row level security;' in sql
            assert sql.count("create policy") == 4 and "create table if not exists" in sql
            assert "add column if not exists" in sql and not re.search(r"add column if not exists \"[a-z0-9_]+\" [a-z ]+ not null", sql)
            # the one policy set back in place: Bird's read policy, to the plan's access (never another one)
            assert sql.count("alter policy") == 1 and f'alter policy "bird_read" on public."{t["name"]}" to ' in sql
            if t["access"] == "owner-only":
                assert "to anon" not in sql and "using (true)" not in sql  # nobody reads someone else's rows
            else:
                assert sql.count("to anon") == 3 and "for select to anon, authenticated using (true)" in sql
                assert f'alter policy "bird_read" on public."{t["name"]}" to anon, authenticated using (true);' in sql
            for write in ("insert", "update", "delete"):  # writing is always the signed-in owner's
                assert re.search(rf'for {write} to authenticated (using|with check) \(\(select auth\.uid\(\)\) = "user_id"\)', sql)
        assert "'" + plan["tables"][0]["name"] + "'" in pdata.look_sql(plan) and not DESTRUCTIVE.search(pdata.look_sql(plan))


def test_what_exists_decides_what_is_done_and_a_table_bird_did_not_make_is_never_touched():
    plan = pdata.parse(raw(PLAN))
    assert [a["action"] for a in pdata.actions(plan, {})] == ["create", "create"]
    rows = [{"name": "guests", "note": "bird:1", "rls": True, "columns": ["id", "created_at", "user_id", "name"]},
            {"name": "notes", "note": "", "rls": False, "columns": '["id","body"]'}, {"name": 'x"; drop', "note": "bird:1"}, "junk"]
    have = pdata.seen(rows)
    assert set(have) == {"guests", "notes"} and have["notes"]["ours"] is False
    assert pdata.actions(plan, have) == [{"name": "guests", "action": "extend", "add": ["plus_one"]},
                                         {"name": "notes", "action": "conflict", "add": []}]
    assert pdata.digest(REF, plan, pdata.actions(plan, {})) != pdata.digest(REF, plan, pdata.actions(plan, have))


def test_only_a_key_a_browser_may_hold_is_ever_picked():
    anon, service = fk._jwt({"role": "anon"}), fk._jwt({"role": "service_role"})
    keys = [{"name": "service_role", "type": "legacy", "api_key": service}, {"name": "default", "type": "secret", "api_key": fk.SB_SECRET_KEY},
            {"name": "anon", "type": "legacy", "api_key": anon}, {"name": "default", "type": "publishable", "api_key": "sb_publishable_abcdefghij"}]
    assert pdata.public_key(keys) == "sb_publishable_abcdefghij"
    assert pdata.public_key(keys[:3]) == anon
    assert pdata.public_key(keys[:2]) is None
    assert pdata.public_key([{"name": "anon", "type": "legacy", "api_key": service}]) is None  # named anon, signed service_role
    assert pdata.public_key([{"name": "default", "type": "publishable", "api_key": fk.SB_SECRET_KEY}]) is None
    assert pdata.public_key(None) is None and pdata.public_key([None, "x", {}]) is None
    file = json.loads(pdata.config_file(REF, anon, pdata.parse(raw(PLAN))))
    assert file == {"url": f"https://{REF}.supabase.co", "publishableKey": anon, "tables": ["guests", "notes"]}
    with pytest.raises(ValueError):
        pdata.api_url("evil.example/x")


# ---------------------------------------------------------------- the routes


@pytest.fixture
def dsite(site, monkeypatch):  # noqa: F811
    monkeypatch.setenv("BIRD_SUPABASE_OAUTH_CLIENT_ID", fk.SB_CLIENT_ID)
    monkeypatch.setenv("BIRD_SUPABASE_OAUTH_CLIENT_SECRET", fk.SB_CLIENT_SECRET)
    monkeypatch.setattr(ps, "_pause", lambda s: None)
    fk.SB_DB_PASSWORDS.clear()
    return site


def start(st):
    r = st.client.get(API + "supabase/oauth/start", follow_redirects=False)
    assert r.status_code == 302, r.text
    url = urlsplit(r.headers["location"])
    assert url.netloc == "api.supabase.com" and url.path == "/v1/oauth/authorize"
    return parse_qs(url.query), r


def connect_supabase(st):
    q, _ = start(st)
    code = st.supabase.authorize(q)
    page = st.client.get(API + "supabase/oauth/callback", params={"code": code, "state": q["state"][0]})
    assert page.status_code == 200 and 'content="supabase"' in page.text and 'data-error=""' in page.text, page.text
    return page


def both(st, files=None):
    base.connect(st)
    connect_supabase(st)
    return base.project(st, files or FILES)


def prepare(st, pid, **extra):
    return st.client.post(API + "prepare", json={"project": pid, **extra})


def publish(st, pid, **extra):
    card = prepare(st, pid, **extra)
    assert card.status_code == 200, card.text
    r, events = base.run(st, {"project": pid, **extra, "confirm": card.json()["confirm"]})
    assert r.status_code == 200, r.text
    return card.json(), events


def sealed_supabase(st) -> dict:
    store = st.client.app.state.connectors_store
    sealed = store.call("secrets", ADA.user_id, {"ids": [ps.RECORD_ID]})["secrets"][ps.RECORD_ID]
    return ps.unpack(seal.open_sealed(st.cfg.key, sealed, owner=ADA.owner, url=ps.RECORD_URL))


def no_secret(st, *texts):
    """Nothing a page receives holds a token, the OAuth secret, a secret key or a database password."""
    blob = "\n".join(texts)
    for bad in [fk.SB_CLIENT_SECRET, fk.SB_SECRET_KEY, "sbp_oauth_", "sbr_", "service_role", "c2VydmljZV9yb2xl", *fk.SB_DB_PASSWORDS,
                *st.supabase.access, *st.supabase.refresh_tokens]:
        assert bad not in blob, bad


def test_without_the_supabase_settings_nothing_mentions_data_and_every_route_is_absent(site):  # noqa: F811
    c = site.client
    base.connect(site)
    pid = base.project(site, FILES)
    assert publish_data_web.ps.enabled() is False
    for method, path, body in [("get", "supabase/oauth/start", None), ("get", "supabase/oauth/callback", None),
                               ("post", "supabase/disconnect", {"confirm": True}), ("post", "supabase/projects", {}),
                               ("post", "supabase/regions", {"org": "ines-org"})]:
        r = getattr(c, method)(API + path, **({"json": body} if body is not None else {}), **({"follow_redirects": False} if method == "get" else {}))
        assert r.status_code == 404 and r.json()["detail"]["code"] == "publish_off", path
    assert "supabase" not in c.get(API + "config").json()
    status = c.post(API + "status", json={"project": pid}).json()
    assert "data" not in status and "supabase" not in status
    card, events = base.publish(site, pid)  # the app is published exactly as before, plan or not
    assert "data" not in card and card["steps"] == ["project", "upload", "deploy", "verify"] and events[-1]["done"] is True
    assert fk.SB_HOST not in site.hosts and "bird.supabase.json" not in site.fake.sites["ma-page.vercel.app"]


def test_the_vercel_settings_alone_gate_everything(dsite, monkeypatch):
    monkeypatch.delenv("BIRD_VERCEL_CLIENT_SECRET")
    r = dsite.client.get(API + "supabase/oauth/start", follow_redirects=False)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "publish_off"


def test_connecting_goes_through_pkce_seals_the_tokens_and_shows_none(dsite):
    c = dsite.client
    q, r = start(dsite)
    cookies = r.headers.get_list("set-cookie")
    assert len(cookies) == 2 and all("HttpOnly" in x and "Path=/api/publish/supabase/oauth" in x and "SameSite=lax" in x for x in cookies)
    verifier = c.cookies.get("bird_sb_pkce")
    assert ps.challenge_of(verifier) == q["code_challenge"][0] and verifier not in r.headers["location"]
    assert q["redirect_uri"] == ["https://bird.example/api/publish/supabase/oauth/callback"] and "scope" not in q
    state = tokens.verify(q["state"][0], web.SECRET)
    assert ADA.user_id not in str(state) and verifier not in str(state)
    page = c.get(API + "supabase/oauth/callback", params={"code": dsite.supabase.authorize(q), "state": q["state"][0]})
    assert 'data-error=""' in page.text and 'data-team="Inès Martin"' in page.text
    assert all("Max-Age=0" in x for x in page.headers.get_list("set-cookie"))  # both cookies are removed
    cfg = c.get(API + "config").json()
    assert cfg["supabase"] == {"offered": True, "connected": True, "org": "Inès Martin"}
    cred = sealed_supabase(dsite)
    assert cred["a"].startswith("sbp_oauth_") and cred["r"].startswith("sbr_") and cred["e"] > 0
    no_secret(dsite, page.text, json.dumps(cfg))
    assert set(dsite.hosts) == {fk.SB_HOST}
    # the record is not one of the chat's connectors
    assert c.get("/api/connectors").json()["connectors"] == []


def test_the_callback_refuses_what_is_not_this_persons_request(dsite, monkeypatch):
    c = dsite.client

    def back(q, **over):
        params = {"code": dsite.supabase.authorize(q), "state": q["state"][0], **over}
        return c.get(API + "supabase/oauth/callback", params={k: v for k, v in params.items() if v is not None}).text

    q, _ = start(dsite)
    assert 'data-error="declined"' in back(q, code=None, error="access_denied")
    q, _ = start(dsite)
    assert 'data-error="state"' in back(q, state=None)  # no state at all: never accepted on the cookie alone
    q, _ = start(dsite)
    assert 'data-error="state"' in back(q, state=q["state"][0][:-3] + "abc")
    q1, _ = start(dsite)
    q2, _ = start(dsite)  # a second request replaced the cookies: the first state no longer matches them
    assert 'data-error="state"' in back(q1)
    q, _ = start(dsite)
    c.cookies.set("bird_sb_pkce", "v" * 50, path="/api/publish/supabase/oauth")  # another verifier than the one sent
    assert 'data-error="state"' in back(q)
    q, _ = start(dsite)
    c.cookies.delete("bird_sb_pkce")
    assert 'data-error="state"' in back(q)
    q, _ = start(dsite)
    monkeypatch.setattr(base.identity, "current", lambda _: base.BOB)  # another account came back
    assert 'data-error="state"' in back(q)
    monkeypatch.setattr(base.identity, "current", lambda _: ADA)
    q, _ = start(dsite)
    assert 'data-error="code"' in back(q, code="x y")
    q, _ = start(dsite)
    assert 'data-error="exchange"' in back(q, code="sbcode_9999_unknownxx")  # Supabase does not know this code
    assert c.get(API + "config").json()["supabase"] == {"offered": True, "connected": False}
    assert [p for m, p in dsite.supabase.calls if p == "/v1/oauth/token"] == ["/v1/oauth/token"]  # only the last one left Bird


def test_supabase_itself_checks_the_verifier(dsite):
    """The fake refuses a code presented with another verifier, as PKCE asks: Bird's exchange carries the right one."""
    q, _ = start(dsite)
    code = dsite.supabase.authorize(q)
    import httpx

    http = httpx.Client(transport=httpx.MockTransport(dsite.supabase))
    with pytest.raises(ps.SupabaseError):
        ps.exchange(ps.settings(), code, "w" * 64, q["redirect_uri"][0], http, web.Cfg())


def test_start_is_only_for_a_signed_in_person_on_birds_own_page(dsite, monkeypatch):
    c = dsite.client
    r = c.get(API + "supabase/oauth/start", headers={"sec-fetch-site": "cross-site"}, follow_redirects=False)
    assert r.status_code == 200 and 'data-error="origin"' in r.text and "set-cookie" not in {k.lower() for k in r.headers if "Max-Age=600" in r.headers[k]}
    monkeypatch.setattr(base.identity, "current", lambda _: base.identity.Identity(None))
    r = c.get(API + "supabase/oauth/start", follow_redirects=False)
    assert r.status_code == 200 and 'data-error="account"' in r.text
    assert c.post(API + "supabase/projects", json={}).status_code == 401
    dsite.same_origin = False
    assert c.post(API + "supabase/disconnect", json={"confirm": True}).status_code == 403


def test_the_projects_and_regions_are_listed_without_any_key(dsite):
    c = dsite.client
    assert c.post(API + "supabase/projects", json={}).json()["detail"]["code"] == "supabase_required"
    connect_supabase(dsite)
    dsite.supabase.add_project("En pause", status="INACTIVE")
    got = c.post(API + "supabase/projects", json={})
    assert got.status_code == 200
    assert got.json()["orgs"] == [{"slug": "ines-org", "name": "Inès Martin"}]
    assert [(p["name"], p["usable"], p["org"]) for p in got.json()["projects"]] == [("Fête", True, "Inès Martin"), ("En pause", False, "Inès Martin")]
    regions = c.post(API + "supabase/regions", json={"org": "ines-org"}).json()
    assert regions["suggested"] == "emea" and [r["code"] for r in regions["regions"]] == ["emea", "americas", "apac"]
    assert c.post(API + "supabase/regions", json={"org": "a b"}).status_code == 422
    no_secret(dsite, got.text, json.dumps(regions))


def test_an_expired_token_is_renewed_and_the_new_pair_is_sealed(dsite, monkeypatch):
    c = dsite.client
    connect_supabase(dsite)
    before = sealed_supabase(dsite)
    dsite.supabase.expire()
    monkeypatch.setattr(ps, "stale", lambda rec, now=None: rec["a"] == before["a"])  # its hour has passed
    assert c.post(API + "supabase/projects", json={}).status_code == 200
    after = sealed_supabase(dsite)
    assert after["a"] != before["a"] and after["r"] != before["r"]  # the rotated refresh token is the one kept
    assert c.post(API + "supabase/projects", json={}).status_code == 200  # and it serves again without a renewal
    assert [p for _, p in dsite.supabase.calls].count("/v1/oauth/token") == 2  # the code, then one refresh
    # a refresh token Supabase no longer knows: the person connects again, said as such
    dsite.supabase.expire()
    dsite.supabase.refresh_tokens.clear()
    monkeypatch.setattr(ps, "stale", lambda rec, now=None: True)
    lost = c.post(API + "supabase/projects", json={})
    assert lost.status_code == 401 and lost.json()["detail"]["code"] == "supabase_lost"
    dsite.supabase.fail.add("down")
    assert c.post(API + "supabase/projects", json={}).json()["detail"]["code"] == "supabase_unreachable"


def test_a_token_supabase_refuses_reads_as_a_lost_connection(dsite):
    connect_supabase(dsite)
    dsite.supabase.expire()  # refused by the API although Bird believes it valid
    r = dsite.client.post(API + "supabase/projects", json={})
    assert r.status_code == 401 and r.json()["detail"]["code"] == "supabase_lost" and "sbp_" not in r.text


def test_disconnect_revokes_at_supabase_and_deletes_the_record(dsite):
    c = dsite.client
    connect_supabase(dsite)
    kept = sealed_supabase(dsite)["r"]
    assert c.post(API + "supabase/disconnect", json={}).status_code == 422  # a confirmation first
    got = c.post(API + "supabase/disconnect", json={"confirm": True})
    assert got.json() == {"ok": True, "revoked": True} and dsite.supabase.revoked == [kept]
    assert c.get(API + "config").json()["supabase"] == {"offered": True, "connected": False}
    assert c.get(API + "config").json()["vercel"] == {"connected": False}  # the two connections are independent
    # Supabase away: the record goes all the same
    connect_supabase(dsite)
    dsite.supabase.fail.add("down")
    assert c.post(API + "supabase/disconnect", json={"confirm": True}).json() == {"ok": True, "revoked": False}
    assert c.get(API + "config").json()["supabase"]["connected"] is False


def test_the_status_shows_the_data_line_only_for_a_valid_plan(dsite):
    c = dsite.client
    base.connect(dsite)
    with_plan = base.project(dsite, FILES)
    status = c.post(API + "status", json={"project": with_plan}).json()
    assert [t["name"] for t in status["data"]["tables"]] == ["guests", "notes"] and status["supabase"] == {"offered": True, "connected": False}
    plain = base.project(dsite)
    bad = base.project(dsite, [*FILES[:2], {"path": "bird.data.json", "text": '{"version": 1, "tables": [{"name": "a b"}]}'}])
    prose = base.project(dsite, [*FILES[:2], {"path": "README.md", "text": "Cette app garde ses données dans Supabase."}])
    for pid in (plain, bad, prose):
        status = c.post(API + "status", json={"project": pid}).json()
        assert "data" not in status and "supabase" not in status
        card = prepare(dsite, pid).json()
        assert "data" not in card and card["steps"] == ["project", "upload", "deploy", "verify"] and card["confirm"]
    assert fk.SB_HOST not in dsite.hosts


def test_a_plan_asks_for_a_connected_project_before_any_card(dsite):
    base.connect(dsite)
    pid = base.project(dsite, FILES)
    r = prepare(dsite, pid)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "supabase_required"
    connect_supabase(dsite)
    assert prepare(dsite, pid).json()["detail"]["code"] == "supabase_required"  # connected, nothing chosen yet
    for target in ({"ref": "short"}, {"ref": "ABCDEFGHIJKLMNOPQRST"}, {"org": "a b", "region": "emea"}, {"org": "ines-org", "region": "E U"}, {"org": "ines-org"}):
        assert prepare(dsite, pid, data=target).json()["detail"]["code"] == "supabase_bad_target", target
    assert prepare(dsite, pid, data={"ref": "zzzzzzzzzzzzzzzzzzzz"}).json()["detail"]["code"] == "supabase_gone"
    assert prepare(dsite, pid, data={"org": "someone-else", "region": "emea"}).json()["detail"]["code"] == "supabase_bad_target"
    assert prepare(dsite, pid, data={"org": "ines-org", "region": "mars"}).json()["detail"]["code"] == "supabase_bad_target"
    paused = dsite.supabase.add_project("En pause", status="INACTIVE")
    assert prepare(dsite, pid, data={"ref": paused}).json()["detail"]["code"] == "supabase_paused"
    assert dsite.supabase.sql == [] and dsite.fake.projects == {}  # nothing was written anywhere


def test_the_card_lists_exactly_the_tables_and_publishing_makes_them_first(dsite):
    pid = both(dsite)
    card, events = publish(dsite, pid, data={"ref": REF})
    assert card["steps"] == ["data", "project", "upload", "deploy", "verify"]
    d = card["data"]
    assert d["mode"] == "existing" and d["project"] == {"name": "Fête", "ref": REF, "region": "eu-west-3"} and d["file"] == "bird.supabase.json"
    assert [(t["name"], t["access"], t["action"], [c["name"] for c in t["columns"]]) for t in d["tables"]] == [
        ("guests", "public-read", "create", ["name", "plus_one"]), ("notes", "owner-only", "create", ["body"])]
    steps = [(e["step"], e["state"]) for e in events if "step" in e]
    assert steps[0] == ("data", "run") and steps.index(("data", "done")) < steps.index(("project", "run"))
    assert [e.get("done") for e in events if e.get("step") == "data"] == [0, 1, 2, 2]
    assert events[-1]["done"] is True
    # the database: both tables, Bird's mark, row level security, the four policies; only generated statements ran
    tables = dsite.supabase.projects[REF]["tables"]
    assert set(tables) == {"guests", "notes"}
    for t in tables.values():
        assert t["note"] == "bird:1" and t["rls"] is True and t["policies"] == ["bird_read", "bird_insert", "bird_update", "bird_delete"]
    assert tables["guests"]["columns"] == ["id", "created_at", "user_id", "name", "plus_one"]
    plan = pdata.parse(raw(PLAN))
    writes = [q for _, q, ro in dsite.supabase.sql if not ro]
    assert writes == [pdata.table_sql(t) for t in plan["tables"]]
    assert {q for _, q, ro in dsite.supabase.sql if ro} == {pdata.look_sql(plan)}
    # the published app got its address and its publishable key, and nothing else of the project
    site_files = dsite.fake.sites["ma-page.vercel.app"]
    conf = json.loads(site_files["bird.supabase.json"])
    assert conf == {"url": f"https://{REF}.supabase.co", "publishableKey": "sb_publishable_abcdefghij0123456789", "tables": ["guests", "notes"]}
    assert site_files["index.html"] == base.PAGE.encode()
    pub = events[-1]["publication"]
    assert pub["data"] == {"provider": "supabase", "name": "Fête", "ref": REF, "region": "eu-west-3", "state": "ready",
                           "tables": ["guests", "notes"], "used": True}
    # Bird talked to the Management API and to Vercel; never to the person's project itself
    assert set(dsite.hosts) == {fk.SB_HOST, "api.vercel.com", "ma-page.vercel.app"}
    no_secret(dsite, json.dumps(card), json.dumps(events), dsite.client.post(API + "status", json={"project": pid}).text,
              *(b.decode() for b in site_files.values()))
    # the keys were read without ``reveal``: the secret key's value never even reached Bird
    assert dsite.supabase.key_reads == [False] and not any(fk.SB_SECRET_KEY.encode() in b for b in dsite.supabase.bodies)


def test_reveal_is_asked_only_when_the_publishable_value_is_hidden_and_the_secret_key_is_still_never_kept(dsite):
    dsite.supabase.mask_all = True  # the stricter reading of the documentation: no value at all without reveal=true
    pid = both(dsite)
    card, events = publish(dsite, pid, data={"ref": REF})
    assert events[-1]["done"] is True and dsite.supabase.key_reads == [False, True]
    conf = json.loads(dsite.fake.sites["ma-page.vercel.app"]["bird.supabase.json"])
    assert conf["publishableKey"] == "sb_publishable_abcdefghij0123456789"
    assert any(fk.SB_SECRET_KEY.encode() in b for b in dsite.supabase.bodies)  # it was there to leak
    no_secret(dsite, json.dumps(card), json.dumps(events), *(b.decode() for b in dsite.fake.sites["ma-page.vercel.app"].values()))


def test_the_next_version_reuses_the_project_and_only_adds_what_is_new(dsite):
    c = dsite.client
    pid = both(dsite)
    publish(dsite, pid, data={"ref": REF})
    plan2 = json.loads(json.dumps(PLAN))
    plan2["tables"][0]["columns"].append({"name": "diet", "type": "text", "required": True})
    plan2["tables"].append({"name": "gifts", "access": "public-read", "columns": [{"name": "label", "type": "text"}]})
    head = c.post("/api/code/project/state", json={"project": pid}).json()["head"]
    r = c.post("/api/code/project/commit", json={"project": pid, "expect": head, "words": "régime",
                                                 "files": [{"path": "bird.data.json", "text": json.dumps(plan2)}]})
    assert r.status_code == 200, r.text
    card, events = publish(dsite, pid)  # no target given: the project this app already uses
    assert card["mode"] == "update" and card["data"]["project"]["ref"] == REF
    assert [(t["name"], t["action"], t["add"]) for t in card["data"]["tables"]] == [
        ("guests", "extend", ["diet"]), ("notes", "keep", []), ("gifts", "create", [])]
    assert events[-1]["done"] is True and events[-1]["publication"]["data"]["tables"] == ["guests", "notes", "gifts"]
    assert dsite.supabase.projects[REF]["tables"]["guests"]["columns"][-1] == "diet"
    assert not any(DESTRUCTIVE.search(q) for _, q, _ in dsite.supabase.sql)


def test_a_table_the_person_made_blocks_the_card_and_is_left_alone(dsite):
    pid = both(dsite)
    dsite.supabase.foreign_table(REF, "notes")
    card = prepare(dsite, pid, data={"ref": REF}).json()
    assert "confirm" not in card and card["data"]["blocked"] == ["notes"] and "Bird n'y touche pas" in card["data"]["message"]
    assert [t["action"] for t in card["data"]["tables"]] == ["create", "conflict"]
    assert all(ro for _, _, ro in dsite.supabase.sql)
    # it appears between the card and the click: the step stops before writing anything, and says so
    other = dsite.supabase.add_project("Autre")
    good = prepare(dsite, pid, data={"ref": other}).json()
    dsite.supabase.foreign_table(other, "guests")
    r, events = base.run(dsite, {"project": pid, "data": {"ref": other}, "confirm": good["confirm"]})
    err = events[-1]["error"]
    assert err["code"] == "supabase_conflict" and err["step"] == "data" and err["data"] == {"made": [], "missing": ["guests", "notes"], "project_created": False}
    assert "Aucune table n'a été créée." in err["message"] and "L'app n'a pas été mise en ligne." in err["message"]
    assert dsite.supabase.projects[other]["tables"]["guests"]["note"] == "" and dsite.fake.projects == {}


def test_a_new_project_is_created_in_the_persons_account_with_a_password_nobody_sees(dsite):
    pid = both(dsite)
    target = {"org": "ines-org", "region": "emea"}
    card, events = publish(dsite, pid, data=target)
    d = card["data"]
    assert d["mode"] == "new" and d["project"] == {"name": "ma-page", "ref": "", "region": "Europe", "org": "Inès Martin"}  # Supabase's own name of the region
    assert all(t["action"] == "create" for t in d["tables"])
    assert events[-1]["done"] is True
    ref = next(r for r, p in dsite.supabase.projects.items() if p["name"] == "ma-page")
    assert len(fk.SB_DB_PASSWORDS) == 1 and len(fk.SB_DB_PASSWORDS[0]) >= 32
    assert set(dsite.supabase.projects[ref]["tables"]) == {"guests", "notes"}
    assert json.loads(dsite.fake.sites["ma-page.vercel.app"]["bird.supabase.json"])["url"] == f"https://{ref}.supabase.co"
    meta = dsite.store.meta(pid)["publish"]["data"]
    assert meta["ref"] == ref and meta["state"] == "ready" and fk.SB_DB_PASSWORDS[0] not in json.dumps(dsite.store.meta(pid))
    no_secret(dsite, json.dumps(card), json.dumps(events))
    # the next card goes to that project: never a second one
    again = prepare(dsite, pid).json()
    assert again["data"]["mode"] == "existing" and again["data"]["project"]["ref"] == ref
    assert [p for m, p in dsite.supabase.calls if (m, p) == ("POST", "/v1/projects")] == ["/v1/projects"]


def test_a_creation_that_fails_midway_says_what_exists_and_the_retry_reuses_the_project(dsite):
    pid = both(dsite)
    target = {"org": "ines-org", "region": "emea"}
    card = prepare(dsite, pid, data=target).json()
    dsite.supabase.fail.add("sql:notes")
    r, events = base.run(dsite, {"project": pid, "data": target, "confirm": card["confirm"]})
    err = events[-1]["error"]
    assert err["code"] == "supabase_sql" and err["data"] == {"made": ["guests"], "missing": ["notes"], "project_created": True}
    for part in ("Le projet Supabase « ma-page » a été créé dans votre compte.", "Tables prêtes : guests.", "Non créées : notes.",
                 "L'app n'a pas été mise en ligne."):
        assert part in err["message"], err["message"]
    assert [e for e in events if e.get("step") == "data"][-1]["state"] == "failed"
    assert dsite.fake.projects == {} and not any(h.endswith("vercel.app") for h in dsite.hosts)  # nothing is online
    assert "permission denied" not in json.dumps(events)  # the database's own words stay on the server
    assert dsite.client.post(API + "status", json={"project": pid}).json()["publication"] is None
    dsite.supabase.fail.clear()
    # the same choice again: the project Bird created is reused, the table that was missing is made
    card2, events2 = publish(dsite, pid, data=target)
    d2 = card2["data"]  # the card says so: that project, the table already made, the one still to make
    assert d2["mode"] == "existing" and d2["project"]["name"] == "ma-page" and pdata.valid_ref(d2["project"]["ref"])
    assert [(t["name"], t["action"]) for t in d2["tables"]] == [("guests", "keep"), ("notes", "create")]
    assert events2[-1]["done"] is True
    assert [p for m, p in dsite.supabase.calls if (m, p) == ("POST", "/v1/projects")] == ["/v1/projects"]
    assert len([p for p in dsite.supabase.projects.values() if p["name"] == "ma-page"]) == 1
    no_secret(dsite, json.dumps(events), json.dumps(events2), json.dumps(card2))
    en = publish_data_web.DONE_TEXT
    assert all(set(v) == {"fr", "en"} for v in en.values())


@pytest.mark.parametrize("fail, code", [("plan", "supabase_plan"), ("init", "supabase_paused"), ("keys", "supabase_key"),
                                        ("down", "supabase_unreachable")])
def test_every_failure_of_the_data_step_stops_before_anything_is_online(dsite, fail, code):
    pid = both(dsite)
    target = {"org": "ines-org", "region": "emea"}
    card = prepare(dsite, pid, data=target).json()
    dsite.supabase.fail.add(fail)
    r, events = base.run(dsite, {"project": pid, "data": target, "confirm": card["confirm"]})
    assert r.status_code == 200
    err = events[-1]["error"]
    assert err["code"] == code and err["step"] == "data" and "L'app n'a pas été mise en ligne." in err["message"]
    assert dsite.fake.projects == {} and "bird.supabase.json" not in json.dumps(events)
    if fail == "keys":  # the tables are there; a secret key was all Supabase offered: it is never published
        assert err["data"]["made"] == ["guests", "notes"]
    no_secret(dsite, json.dumps(events))


def test_a_failure_after_the_data_step_says_the_tables_are_ready_and_the_app_is_not_online(dsite):
    pid = both(dsite)
    card = prepare(dsite, pid, data={"ref": REF}).json()
    dsite.fake.fail.add("deploy")
    r, events = base.run(dsite, {"project": pid, "data": {"ref": REF}, "confirm": card["confirm"]})
    note = next(e["note"] for e in events if "note" in e)
    assert note["code"] == "data_kept" and "« Fête »" in note["message"] and "n'a pas été mise en ligne" in note["message"]
    assert events[-1]["error"]["code"] == "vercel_refused" and events[-1]["error"]["step"] == "deploy"
    en = publish_web.msg("data_kept", "en", name="Fête")
    assert "Fête" in en and "not put online" in en


def test_the_card_stands_for_one_project_one_plan_and_one_state_of_the_tables(dsite):
    c = dsite.client
    pid = both(dsite)
    card = prepare(dsite, pid, data={"ref": REF}).json()
    signed = tokens.verify(card["confirm"], web.SECRET)
    assert signed["data"]["ref"] == REF and signed["data"]["m"] == "existing" and "sbp_" not in json.dumps(signed)
    # a table appears in the project meanwhile (made by Bird for another app): the card no longer describes it
    dsite.supabase.projects[REF]["tables"]["notes"] = {"note": "bird:1", "rls": True, "columns": ["id", "created_at", "user_id", "body"], "policies": []}
    r, events = base.run(dsite, {"project": pid, "data": {"ref": REF}, "confirm": card["confirm"]})
    assert events[-1]["error"]["code"] == "confirm_stale" and dsite.fake.projects == {}
    assert all(ro for _, _, ro in dsite.supabase.sql)
    # the plan changes: the files' digest already refuses the card
    card = prepare(dsite, pid, data={"ref": REF}).json()
    head = c.post("/api/code/project/state", json={"project": pid}).json()["head"]
    c.post("/api/code/project/commit", json={"project": pid, "expect": head, "words": "x", "files": [{"path": "bird.data.json", "text": "{}"}]})
    r, _ = base.run(dsite, {"project": pid, "data": {"ref": REF}, "confirm": card["confirm"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_stale"


def test_a_card_made_without_the_data_step_cannot_publish_an_app_that_needs_it(dsite, monkeypatch):
    base.connect(dsite)
    connect_supabase(dsite)
    pid = base.project(dsite, FILES)
    monkeypatch.delenv("BIRD_SUPABASE_OAUTH_CLIENT_ID")
    card = prepare(dsite, pid).json()  # the data step did not exist when this card was signed
    assert "data" not in card
    monkeypatch.setenv("BIRD_SUPABASE_OAUTH_CLIENT_ID", fk.SB_CLIENT_ID)
    r, _ = base.run(dsite, {"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_stale"


def test_with_a_linked_repository_the_version_is_saved_there_and_the_files_are_sent(dsite):
    """The generated configuration file is not in the repository: Vercel never deploys from it for an app with
    data. The version is still pushed, and the card says why the route is a direct upload."""
    from tests import test_publish_git as tg

    pid = both(dsite)
    tg.github_connect(dsite)
    tg.link(dsite, pid)
    tg.commit(dsite, pid, base.PAGE + "<p>v2</p>")
    card, events = publish(dsite, pid, data={"ref": REF})
    assert card["route"]["kind"] == "push" and card["route"]["why"] == "git_data" and "ines/invites" in card["route"]["message"]
    assert card["steps"] == ["data", "github", "project", "upload", "deploy", "verify"]
    assert events[-1]["done"] is True and events[-1]["route"] == "direct" and dsite.fake.git_deploys == []
    assert len(dsite.github.pushes()) == 1 and "bird.supabase.json" in dsite.fake.sites["ma-page.vercel.app"]


def test_the_sentences_are_bilingual_and_name_no_hardware():
    for code, pair in {**publish_data_web.MESSAGES, **publish_data_web.DONE_TEXT}.items():
        assert set(pair) == {"fr", "en"} and pair["fr"] != pair["en"], code
        assert not re.search(r"GPU|serveur|server|datacenter", pair["fr"] + pair["en"], re.I), code
    assert publish_web.steps_of("direct", True) == ["data", "project", "upload", "deploy", "verify"]
    assert publish_web.steps_of("push", True)[:2] == ["data", "github"]


# ---------------------------------------------------------------- review


def new_version(st, pid, files: dict, remove=()):
    head = st.client.post("/api/code/project/state", json={"project": pid}).json()["head"]
    r = st.client.post("/api/code/project/commit", json={"project": pid, "expect": head, "words": "v",
                                                         "files": [{"path": k, "text": v} for k, v in files.items()],
                                                         "remove": list(remove)})  # fmt: skip
    assert r.status_code == 200, r.text
    return st.client.post("/api/code/project/state", json={"project": pid}).json()["head"]


def test_a_table_that_becomes_owner_only_is_no_longer_readable_by_anyone(dsite):
    """The read policy follows the plan: from public-read to owner-only, Bird sets its own « bird_read » back
    (alter policy, never a drop), the card says so, and Bird's check after the step reads who may read."""
    pid = both(dsite)
    publish(dsite, pid, data={"ref": REF})
    guests = dsite.supabase.projects[REF]["tables"]["guests"]
    assert guests["reader"] == {"roles": ["anon", "authenticated"], "qual": "true"}
    plan2 = json.loads(json.dumps(PLAN))
    plan2["tables"][0]["access"] = "owner-only"
    new_version(dsite, pid, {"bird.data.json": json.dumps(plan2)})
    card = prepare(dsite, pid).json()
    assert [(t["name"], t["action"], t["access"]) for t in card["data"]["tables"]] == [
        ("guests", "access", "owner-only"), ("notes", "keep", "owner-only")]
    r, events = base.run(dsite, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["done"] is True
    assert dsite.supabase.projects[REF]["tables"]["guests"]["reader"]["roles"] == ["authenticated"]
    assert "auth.uid()" in dsite.supabase.projects[REF]["tables"]["guests"]["reader"]["qual"]
    assert not any(DESTRUCTIVE.search(q) for _, q, _ in dsite.supabase.sql)
    # a change of readers that does not hold is caught by Bird's own check: nothing goes online
    plan2["tables"][1]["access"] = "public-read"
    new_version(dsite, pid, {"bird.data.json": json.dumps(plan2)})
    card = prepare(dsite, pid).json()
    assert [t["action"] for t in card["data"]["tables"]] == ["keep", "access"]
    dsite.supabase.fail.add("noalter")
    r, events = base.run(dsite, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["error"]["code"] == "supabase_verify"
    # with new columns too: « extend », and the change of readers is marked, on the card as well
    dsite.supabase.fail.discard("noalter")
    plan2["tables"][1]["columns"].append({"name": "seen", "type": "boolean"})
    new_version(dsite, pid, {"bird.data.json": json.dumps(plan2)})
    card = prepare(dsite, pid).json()
    assert [(t["action"], t["add"], t.get("reaccess")) for t in card["data"]["tables"]] == [("keep", [], None), ("extend", ["seen"], True)]
    have = {"guests": {"ours": True, "rls": True, "columns": ["id"], "reader": "public-read"}}
    one = {"version": 1, "tables": [{"name": "guests", "access": "owner-only", "columns": [{"name": "x", "type": "text", "required": False}]}]}
    assert pdata.actions(one, have) == [{"name": "guests", "action": "extend", "add": ["x"], "reaccess": True}]
    assert pdata.seen([{"name": "guests", "note": "bird:1", "reader": '{"roles": ["authenticated"], "qual": "true"}'}])["guests"]["reader"] == "other"


def test_going_back_to_a_version_with_data_reads_that_version_in_the_status(dsite):
    """The dialog decides the « Données » line from the version it is about, as the card does (no loop between a
    status without data and a card that asks for it)."""
    c = dsite.client
    base.connect(dsite)
    pid = base.project(dsite, FILES)
    v1 = c.post("/api/code/project/state", json={"project": pid}).json()["head"]
    new_version(dsite, pid, {"index.html": base.PAGE + "2"}, remove=["bird.data.json"])
    assert "data" not in c.post(API + "status", json={"project": pid}).json()
    status = c.post(API + "status", json={"project": pid, "head": v1}).json()
    assert [t["name"] for t in status["data"]["tables"]] == ["guests", "notes"] and status["supabase"]["offered"] is True
    assert "data" not in c.post(API + "status", json={"project": pid, "head": "0" * 40}).json()  # not a version: the tip


def test_the_data_messages_say_what_is_online(dsite):
    # a first publication that never went online (state « pending »): a data failure never says a version stays
    pid = both(dsite)
    card = prepare(dsite, pid, data={"ref": REF}).json()
    dsite.fake.fail.add("deploy")
    base.run(dsite, {"project": pid, "data": {"ref": REF}, "confirm": card["confirm"]})
    assert dsite.store.meta(pid)["publish"]["state"] == "pending"
    dsite.fake.fail.clear()
    card = prepare(dsite, pid, data={"ref": REF}).json()
    assert card["mode"] == "update"
    dsite.supabase.fail.add("down")
    r, events = base.run(dsite, {"project": pid, "data": {"ref": REF}, "confirm": card["confirm"]})
    err = events[-1]["error"]["message"]
    assert "L'app n'a pas été mise en ligne." in err and "reste en ligne" not in err
    # a live app whose update fails at Vercel after the data step: « this version », never « the app was not put online »
    dsite.supabase.fail.clear()
    publish(dsite, pid, data={"ref": REF})
    new_version(dsite, pid, {"index.html": base.PAGE + "2"})
    card = prepare(dsite, pid).json()
    dsite.fake.fail.add("deploy")
    r, events = base.run(dsite, {"project": pid, "confirm": card["confirm"]})
    note = next(e["note"] for e in events if "note" in e)
    assert note["code"] == "data_kept_live" and "Cette version de l'app" in note["message"]
    assert "L'app, elle, n'a pas été mise en ligne" not in json.dumps(events, ensure_ascii=False)


def test_the_data_of_a_publication_is_said_only_when_the_version_online_uses_it(dsite):
    pid = both(dsite)
    _, events = publish(dsite, pid, data={"ref": REF})
    assert events[-1]["publication"]["data"]["used"] is True
    new_version(dsite, pid, {"index.html": base.PAGE + "2"}, remove=["bird.data.json"])
    card, events = publish(dsite, pid)
    assert "data" not in card and "bird.supabase.json" not in dsite.fake.sites["ma-page.vercel.app"]
    pub = events[-1]["publication"]
    assert pub["data"]["used"] is False and pub["data"]["ref"] == REF  # the project stays known for line 2
