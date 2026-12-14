"""The agent system of each model (birds/harness/agentsystem.py, birds/web/agent_choice.py, docs/MODELS.md § 3 bis):
the named systems and the switches each one sets, the resolver's precedence (console > environment variable > code
default), a system a model cannot run refused everywhere, the console's routes behind the admin session, the
« état actuel » line, and Bird S 4B built exactly as before when nothing is chosen."""

from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.harness import Config, agentsystem, models
from birds.web import agent_choice
from birds.web.server import create_app, harness_config
from birds.web.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
KEY = b"a" * 32
CODE = "owner-console-code-2026"
WRITE = {"X-Bird-Admin": "1"}
FOUR, BIG, FAST = models.BIRD_S_4B, models.BIRD_35B, models.BIRD_35B_FAST


@pytest.fixture(autouse=True)
def _no_stored_choice(monkeypatch):
    """No console choice and no variable leaks from one test (or the developer's shell) into another."""
    for name in ("BIRD_AGENT_SYSTEM", "BIRD_MODEL_35B_AGENT_SYSTEM", "BIRD_MODEL_35B_FAST_AGENT_SYSTEM",
                 "BIRD_AGENT_FIRST", "BIRD_WORK_LOOP"):  # fmt: skip
        monkeypatch.delenv(name, raising=False)
    agentsystem.install(None)
    yield
    agentsystem.install(None)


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


# ---------------------------------------------------------------- the systems and their switches


def test_three_systems_and_exactly_the_switches_each_sets():
    assert agentsystem.ORDER == ("guided", "agent", "agent_loop")
    sw = {k: dict(s.switches) for k, s in agentsystem.SYSTEMS.items()}
    assert sw == {"guided": {"agent_first": False, "work_loop": False},
                  "agent": {"agent_first": True, "work_loop": False},
                  "agent_loop": {"agent_first": True, "work_loop": True}}  # fmt: skip
    names = {f.name for f in fields(models.Autonomy)}
    for s in agentsystem.SYSTEMS.values():
        assert set(s.switches) <= names and set(s.switches) <= {f.name for f in fields(Config)}
        for words in (s.label, s.description, s.needs):
            assert words["fr"].strip() and words["en"].strip()
    assert not agentsystem.SYSTEMS["guided"].tool_loop and agentsystem.SYSTEMS["agent"].tool_loop
    assert agentsystem.SYSTEMS["agent_loop"].min_context == agentsystem.LOOP_CONTEXT == 32_768


def test_code_defaults_today():
    assert agentsystem.default_of(FOUR) == "guided"
    assert agentsystem.default_of(BIG) == agentsystem.default_of(FAST) == "agent_loop"
    assert (FOUR.env_system, BIG.env_system, FAST.env_system) == (
        "BIRD_AGENT_SYSTEM", "BIRD_MODEL_35B_AGENT_SYSTEM", "BIRD_MODEL_35B_FAST_AGENT_SYSTEM")  # fmt: skip
    assert FOUR.tool_loop is False and BIG.tool_loop is True and FAST.tool_loop is True


def test_a_system_only_changes_its_own_switches():
    for system in agentsystem.ORDER:
        agentsystem.install(lambda s=system: {"bird-35b": s})
        a = agentsystem.autonomy(BIG)
        for f in fields(a):
            want = agentsystem.SYSTEMS[system].switches.get(f.name, getattr(models.LOOSE, f.name))
            assert getattr(a, f.name) == want, (system, f.name)


def test_incompatible_systems_and_their_reasons():
    assert agentsystem.refusal(FOUR, "guided") is None
    assert agentsystem.refusal(FOUR, "agent") == agentsystem.refusal(FOUR, "agent_loop") == "tool_loop"
    assert all(agentsystem.refusal(BIG, s) is None for s in agentsystem.ORDER)
    assert agentsystem.refusal(BIG, "kimi") == "unknown"
    from dataclasses import replace

    small = replace(BIG, context_tokens=8192)
    assert agentsystem.refusal(small, "agent") == "context" and agentsystem.refusal(small, "guided") is None
    rows = {r["id"]: r for r in agentsystem.public(FOUR)}
    assert rows["guided"]["allowed"] and rows["guided"]["default"]
    assert not rows["agent"]["allowed"] and rows["agent"]["reason_text"]["fr"] and rows["agent"]["reason_text"]["en"]


# ---------------------------------------------------------------- the resolver


def test_precedence_console_then_environment_then_code_default():
    env = {"BIRD_MODEL_35B_AGENT_SYSTEM": "agent"}
    assert agentsystem.resolve(BIG, {}) == agentsystem.Resolved("agent_loop", "default")
    assert agentsystem.resolve(BIG, env) == agentsystem.Resolved("agent", "env")
    agentsystem.install(lambda: {"bird-35b": "guided"})
    assert agentsystem.resolve(BIG, env) == agentsystem.Resolved("guided", "admin")
    assert agentsystem.resolve(BIG, env, live=False) == agentsystem.Resolved("agent", "env")  # a backend being built
    assert agentsystem.resolve(FAST, env) == agentsystem.Resolved("agent_loop", "default")  # one variable per model
    agentsystem.install(lambda: {})
    assert agentsystem.resolve(BIG, env).source == "env"
    assert agentsystem.resolve(BIG, {"BIRD_MODEL_35B_AGENT_SYSTEM": " Agent-Loop "}).system == "agent_loop"


def test_a_choice_the_model_cannot_run_is_skipped_and_the_next_source_decides():
    agentsystem.install(lambda: {"bird-s-4b": "agent_loop", "bird-35b": "nonsense"})
    r = agentsystem.resolve(FOUR, {"BIRD_AGENT_SYSTEM": "agent"})
    assert (r.system, r.source) == ("guided", "default")
    assert r.skipped == (("admin", "agent_loop", "tool_loop"), ("env", "agent", "tool_loop"))
    r = agentsystem.resolve(BIG, {"BIRD_MODEL_35B_AGENT_SYSTEM": "guided"})
    assert (r.system, r.source) == ("guided", "env") and r.skipped == (("admin", "", "unknown"),)


def test_a_store_that_fails_never_breaks_a_turn():
    def boom():
        raise RuntimeError("database away")

    agentsystem.install(boom)
    assert agentsystem.resolve(BIG, {}) == agentsystem.Resolved("agent_loop", "default")


def test_4b_is_built_exactly_as_before_when_nothing_is_chosen(monkeypatch):
    before = {f.name: getattr(models.Autonomy(), f.name) for f in fields(models.Autonomy)}
    assert agentsystem.autonomy(FOUR) is FOUR.autonomy and agentsystem.autonomy(BIG) is models.LOOSE
    cfg = FOUR.config()
    assert {k: cfg[k] for k in before} == before
    assert (cfg["max_tokens"], cfg["context_tokens"]) == (1536, 8192) and set(cfg) == {*before, "max_tokens", "context_tokens"}
    # … and whatever anyone asks for it: the 4B only runs the guided harness
    monkeypatch.setenv("BIRD_AGENT_SYSTEM", "agent_loop")
    agentsystem.install(lambda: {"bird-s-4b": "agent"})
    assert FOUR.config() == cfg and agentsystem.autonomy(FOUR) is FOUR.autonomy
    c = Config(workspace=".", **harness_config(Settings(rate_limit=0)))
    same = Config(workspace=".", **harness_config(Settings(rate_limit=0)))
    assert agentsystem.apply(c, "bird-s-4b") is c and c == same


def test_the_registry_builds_a_model_with_its_variable_and_a_turn_follows_the_console(monkeypatch):
    assert (BIG.config()["agent_first"], BIG.config()["work_loop"]) == (True, True)
    monkeypatch.setenv("BIRD_MODEL_35B_AGENT_SYSTEM", "agent")
    built = BIG.config()
    assert (built["agent_first"], built["work_loop"]) == (True, False) and built["max_steps"] == models.LOOSE.max_steps
    assert FAST.config()["work_loop"] is True  # the fast build has its own variable
    # the console's choice is applied per turn (no restart), over what the backend was built with
    agentsystem.install(lambda: {"bird-35b": "guided"})
    cfg = agentsystem.apply(Config(workspace=".", **built), "bird-35b")
    assert (cfg.agent_first, cfg.work_loop, cfg.router) == (False, False, "model")
    # taken back: the variable again; nothing chosen at all: the config is left as built (a test's own, an API's)
    agentsystem.install(lambda: {})
    cfg = agentsystem.apply(Config(workspace=".", agent_first=False, work_loop=True), "bird-35b")
    assert (cfg.agent_first, cfg.work_loop) == (True, False)
    monkeypatch.delenv("BIRD_MODEL_35B_AGENT_SYSTEM")
    cfg = agentsystem.apply(Config(workspace=".", agent_first=False, work_loop=True), "bird-35b")
    assert (cfg.agent_first, cfg.work_loop) == (False, True)
    assert agentsystem.apply(Config(workspace="."), None).agent_first is False


def test_a_turn_config_of_the_backend_carries_the_chosen_system(tmp_path):
    from types import SimpleNamespace

    from birds.web.backends import HarnessBackend

    class _Llm:
        url = "http://scripted.invalid/v1/completions"

        def generate(self, prompt, max_tokens, stop, **kw):
            return {"text": "ok", "prompt_tokens": 1, "completion_tokens": 1}

    def turn(b):
        ctx = SimpleNamespace(seconds_left=lambda: 60.0, max_inline_file_bytes=1000)
        cfg = b._config(tmp_path, SimpleNamespace(conversation_id=None), ctx)
        return cfg.agent_first, cfg.work_loop

    base = harness_config(Settings(rate_limit=0))
    big = HarnessBackend(_Llm(), None, model="bird-35b", config={**base, **BIG.config()})
    big.model_key = "bird-35b"
    four = HarnessBackend(_Llm(), None, model="bird-s-4b", config=base)
    four.model_key = "bird-s-4b"
    assert turn(big) == (True, True) and turn(four) == (False, False)
    agentsystem.install(lambda: {"bird-35b": "agent", "bird-s-4b": "agent_loop"})
    assert turn(big) == (True, False)  # from the next turn, without a restart
    assert turn(four) == (False, False)  # never: the 4B cannot run it
    agentsystem.install(lambda: {"bird-35b": "guided"})
    assert turn(big) == (False, False)
    agentsystem.install(lambda: {})
    assert turn(big) == (True, True)  # the choice taken back leaves nothing behind


def test_in_force_reports_the_test_switches(monkeypatch):
    st = agentsystem.in_force(BIG, {})
    assert (st["system"], st["source"], st["agent_loop"], st["work_loop"], st["forced"], st["router"]) == (
        "agent_loop", "default", True, True, [], "model")  # fmt: skip
    st = agentsystem.in_force(BIG, {"BIRD_AGENT_FIRST": "0", "BIRD_WORK_LOOP": "0"})
    assert (st["agent_loop"], st["work_loop"], st["forced"]) == (False, False, ["BIRD_AGENT_FIRST", "BIRD_WORK_LOOP"])
    st = agentsystem.in_force(FOUR, {"BIRD_WORK_LOOP": "1"}, built=harness_config(Settings(rate_limit=0)))
    assert (st["system"], st["agent_loop"], st["work_loop"], st["forced"], st["router"]) == (
        "guided", False, True, ["BIRD_WORK_LOOP"], "auto")  # fmt: skip
    assert agentsystem.in_force(FOUR, {"BIRD_WORK_LOOP": "0"})["forced"] == []  # it changed nothing


# ---------------------------------------------------------------- the store


def test_store_reads_once_per_ttl_keeps_the_last_value_and_writes_one_model():
    calls, now, db = [], [0.0], {"systems": None}

    def rpc(name, args):
        calls.append((name, dict(args)))
        if db.get("down"):
            raise RuntimeError("away")
        if args["op"] == "set":
            cur = dict(db["systems"] or {})
            cur.pop(args["model_key"], None)
            if args["choice"]:
                cur[args["model_key"]] = args["choice"]
            db["systems"] = cur
        return {"systems": db["systems"], "updated_at": None}

    st = agent_choice.Choices(monotonic=lambda: now[0])
    assert st.shared is False and st.get() == {}
    st.attach(rpc)
    assert st.shared and st.get() == {} and st.get() == {} and len(calls) == 1
    assert calls[0] == ("bird_agent_systems", {"op": "get", "model_key": None, "choice": None})
    assert st.set("bird-35b", "guided") == {"bird-35b": "guided"}
    assert calls[-1] == ("bird_agent_systems", {"op": "set", "model_key": "bird-35b", "choice": "guided"})
    db["systems"] = {"bird-35b": "agent", "someone@example.org": "agent", "bird-35b-fast": "root"}
    assert st.get() == {"bird-35b": "guided"}  # within the TTL
    now[0] += agent_choice.TTL_S + 1
    assert st.get() == {"bird-35b": "agent"}  # registry keys and system names only
    db["down"] = True
    now[0] += agent_choice.TTL_S + 1
    assert st.get() == {"bird-35b": "agent"}  # the last value seen
    with pytest.raises(agent_choice.ChoiceUnavailable):
        st.set("bird-35b", None)
    with pytest.raises(ValueError):
        st.set("bird-35b", "root")
    assert st.get() == {"bird-35b": "agent"}


def test_console_read_is_fresh_and_a_late_read_never_undoes_a_write():
    """Several instances: the console reads the database at each view (never an instance's older copy), a chat turn
    keeps the TTL, and a read that started before a write of this instance does not put the older value back."""
    now, db, calls, hook = [0.0], {"systems": {}}, [], [None]

    def rpc(name, args):
        calls.append(args["op"])
        if db.get("down"):
            raise RuntimeError("away")
        if args["op"] == "set":
            db["systems"] = {**db["systems"], args["model_key"]: args["choice"]}
            return {"systems": dict(db["systems"])}
        seen = {"systems": dict(db["systems"])}
        if hook[0]:
            hook[0]()
        return seen

    st = agent_choice.Choices(monotonic=lambda: now[0])
    st.attach(rpc)
    assert st.get() == {} and st.reachable
    db["systems"] = {"bird-35b": "guided"}  # saved through another instance
    assert st.get() == {}  # a chat turn: within the TTL
    assert st.get(fresh=True) == {"bird-35b": "guided"} and st.get() == {"bird-35b": "guided"}
    # a read in flight while this instance writes: the write's answer stays
    hook[0] = lambda: (hook.__setitem__(0, None), st.set("bird-35b", "agent"))
    assert st.get(fresh=True) == {"bird-35b": "agent"} and st.get() == {"bird-35b": "agent"}
    db["down"] = True
    assert st.get(fresh=True) == {"bird-35b": "agent"} and st.reachable is False
    db["down"] = False
    assert st.get(fresh=True) == {"bird-35b": "agent"} and st.reachable is True


def test_console_says_when_the_database_does_not_answer():
    app, _fake = make()
    c = signed(app)
    assert c.get("/api/admin/agent-systems").json()["reachable"] is True
    app.state.agent_choice.attach(lambda n, a: (_ for _ in ()).throw(RuntimeError("away")))
    got = c.get("/api/admin/agent-systems").json()
    assert got["shared"] is True and got["reachable"] is False
    js = (ROOT / "birds/web/admin/admin.js").read_text(encoding="utf-8")
    i18n = (ROOT / "birds/web/admin/admin-i18n.js").read_text(encoding="utf-8")
    assert "agents.unreachable" in js and i18n.count('"agents.unreachable"') == 2  # FR and EN


# ---------------------------------------------------------------- the console


def test_routes_are_for_the_admin_session_only():
    for kw in ({"admin_code": None}, {"admin_code": "short-code"}):  # the console closed: 404, nothing to find
        c = TestClient(make(**kw)[0])
        assert c.get("/api/admin/agent-systems").status_code == 404
        assert c.post("/api/admin/agent-systems", json={"model": "bird-35b", "system": "guided"},
                      headers=WRITE).status_code == 404  # fmt: skip
    app, fake = make()
    anon = TestClient(app)
    assert anon.get("/api/admin/agent-systems").status_code == 401
    r = anon.post("/api/admin/agent-systems", json={"model": "bird-35b", "system": "guided"}, headers=WRITE)
    assert r.status_code == 401 and fake.agent_systems is None
    c = signed(app)
    body = {"model": "bird-35b", "system": "guided"}
    assert c.post("/api/admin/agent-systems", json=body).status_code == 403  # no console header
    r = c.post("/api/admin/agent-systems", json=body, headers={**WRITE, "Origin": "https://evil.example"})
    assert r.status_code == 403 and fake.agent_systems is None
    assert c.post("/api/admin/agent-systems", json={**body, "extra": 1}, headers=WRITE).status_code == 422
    # an account that is not the owner's never gets a session (accounts on, no admin address)
    app, _ = make(admin_code=None, accounts=True, admin_emails=("owner@example.org",))
    assert TestClient(app).get("/api/admin/agent-systems").status_code == 401


def test_console_lists_every_model_with_its_choices_and_its_state():
    app, _ = make()
    got = signed(app).get("/api/admin/agent-systems").json()
    assert [m["id"] for m in got["models"]] == list(models.PRIORITY) and got["shared"] is True and got["check_s"] == 30
    rows = {m["id"]: m for m in got["models"]}
    four, big = rows["bird-s-4b"], rows["bird-35b"]
    assert (four["label"], four["default"], four["chosen"]) == ("Bird S 4B", "guided", None)
    assert [(s["id"], s["allowed"], s["default"]) for s in four["systems"]] == [
        ("guided", True, True), ("agent", False, False), ("agent_loop", False, False)]  # fmt: skip
    assert four["systems"][1]["reason"] == "tool_loop" and four["systems"][1]["reason_text"]["fr"]
    assert four["env"] == {"name": "BIRD_AGENT_SYSTEM", "value": None}
    assert big["configured"] is False and big["default"] == "agent_loop"
    assert all(s["allowed"] for s in big["systems"]) and [s["default"] for s in big["systems"]] == [False, False, True]
    st = big["state"]
    assert (st["system"], st["source"], st["route"], st["agent_loop"], st["work_loop"], st["router"]) == (
        "agent_loop", "default", "chat", True, True, "model")  # fmt: skip
    assert (st["context_tokens"], st["context_source"]) == (models.BIRD_35B.context_tokens, "profile")
    st = four["state"]
    assert (st["system"], st["route"], st["agent_loop"], st["work_loop"], st["context_tokens"]) == (
        "guided", "raw", False, False, 8192)  # fmt: skip
    text = json.dumps(got).lower()
    for word in ("gpu", "vllm", "llama", "qwen", "base_url", "api_key", "http"):  # never hardware, a base model, a host
        assert word not in text, word


def test_state_says_the_served_context_and_the_route_of_a_configured_endpoint():
    app, _ = make(base_url="http://127.0.0.1:9/v1", model_endpoints={
        "bird-35b-fast": models.Endpoint("http://127.0.0.1:9/v1", "bird-35b-fast", None, "raw", 32768)})
    rows = {m["id"]: m for m in signed(app).get("/api/admin/agent-systems").json()["models"]}
    fast = rows["bird-35b-fast"]
    assert fast["configured"] is True
    assert (fast["state"]["route"], fast["state"]["context_tokens"], fast["state"]["context_source"]) == ("raw", 32768, "served")
    assert rows["bird-s-4b"]["configured"] is True and rows["bird-35b"]["configured"] is False


def test_console_distinguishes_provider_windows_from_both_bird35_request_limits():
    dedicated, hf = models.BIRD_35B, models.BIRD_35B_FACTORY
    app, _ = make(base_url="http://127.0.0.1:9/v1", model_endpoints={
        dedicated.key: models.Endpoint("http://127.0.0.1:9/v1", dedicated.served, None, "chat", 65_536),
        hf.key: models.endpoint(hf, {"HF": "synthetic-token"}),
    })
    client = signed(app)

    def states():
        response = client.get("/api/admin/agent-systems")
        assert "synthetic-token" not in response.text and hf.served not in response.text
        return {row["id"]: row["state"] for row in response.json()["models"]}

    current = states()
    assert current[hf.key]["provider_context_max"] == 1_048_576
    assert current[hf.key]["context_source"] == "service"
    assert current[hf.key]["context_tokens"] == app.state.hosted.backend(hf.key).llm.context_limit == 32_768
    assert "provider_context_max" not in current[dedicated.key]
    assert current[dedicated.key]["endpoint_context_tokens"] == current[dedicated.key]["context_tokens"] == 65_536
    # A refused request can reveal a smaller window than the deployment declared.
    app.state.hosted.backend(dedicated.key).llm.context_limit = 16_384
    updated = states()[dedicated.key]
    assert updated["endpoint_context_tokens"] == 65_536 and updated["context_tokens"] == 16_384
    assert agent_choice.state_of(dedicated, None)["endpoint_context_tokens"] is None


def test_console_saves_a_choice_audits_it_and_takes_it_back(capsys):
    app, fake = make()
    c = signed(app)
    capsys.readouterr()
    r = c.post("/api/admin/agent-systems", json={"model": "bird-35b", "system": "guided"}, headers=WRITE)
    assert r.status_code == 200 and fake.agent_systems == {"bird-35b": "guided"}
    big = {m["id"]: m for m in r.json()["models"]}["bird-35b"]
    assert big["chosen"] == "guided" and (big["state"]["system"], big["state"]["source"]) == ("guided", "admin")
    assert (big["state"]["agent_loop"], big["state"]["work_loop"]) == (False, False)
    line = [json.loads(x) for x in capsys.readouterr().out.splitlines() if '"agent_system"' in x][-1]
    assert line == {"event": "admin", "action": "agent_system", "via": "code", "ok": True, "model": "bird-35b",
                    "system": "guided"}  # fmt: skip
    # the resolver of this process follows: a turn of the 35B is guided, the fast build is untouched
    assert agentsystem.resolve(models.BIRD_35B, {}) == agentsystem.Resolved("guided", "admin")
    assert agentsystem.resolve(models.BIRD_35B_FAST, {}).source == "default"
    r = c.post("/api/admin/agent-systems", json={"model": "bird-35b", "system": None}, headers=WRITE)
    assert r.status_code == 200 and fake.agent_systems == {}
    assert {m["id"]: m for m in r.json()["models"]}["bird-35b"]["state"]["source"] == "default"
    line = [json.loads(x) for x in capsys.readouterr().out.splitlines() if '"agent_system"' in x][-1]
    assert line["system"] == "default" and line["ok"] is True


def test_console_refuses_what_a_model_cannot_run_and_unknown_names(capsys):
    app, fake = make()
    c = signed(app)
    capsys.readouterr()
    for system in ("agent", "agent_loop"):
        r = c.post("/api/admin/agent-systems", json={"model": "bird-s-4b", "system": system}, headers=WRITE)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "incompatible"
    line = [json.loads(x) for x in capsys.readouterr().out.splitlines() if '"agent_system"' in x][-1]
    assert line["ok"] is False and line["model"] == "bird-s-4b"
    r = c.post("/api/admin/agent-systems", json={"model": "bird-35b", "system": "root"}, headers=WRITE)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_system"
    r = c.post("/api/admin/agent-systems", json={"model": "gpt-9", "system": "guided"}, headers=WRITE)
    assert r.status_code == 404
    assert fake.agent_systems is None
    assert c.post("/api/admin/agent-systems", json={"model": "bird-s-4b", "system": "guided"}, headers=WRITE).status_code == 200


def test_a_database_that_does_not_answer_changes_nothing(capsys):
    app, fake = make()
    c = signed(app)
    app.state.agent_choice.attach(lambda n, a: (_ for _ in ()).throw(RuntimeError("away")))
    capsys.readouterr()
    r = c.post("/api/admin/agent-systems", json={"model": "bird-35b", "system": "agent"}, headers=WRITE)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "unavailable" and fake.agent_systems is None
    assert agentsystem.resolve(models.BIRD_35B, {}).source == "default"
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["ok"] is False


def test_without_a_database_the_choice_stays_in_this_process():
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, admin_code=CODE,
                              accounts=False))  # fmt: skip
    c = signed(app)
    assert c.get("/api/admin/agent-systems").json()["shared"] is False
    r = c.post("/api/admin/agent-systems", json={"model": "bird-35b-fast", "system": "agent"}, headers=WRITE)
    assert r.status_code == 200 and app.state.agent_choice.get() == {"bird-35b-fast": "agent"}


def test_environment_variable_shows_in_the_console(monkeypatch):
    monkeypatch.setenv("BIRD_MODEL_35B_AGENT_SYSTEM", "agent")
    monkeypatch.setenv("BIRD_AGENT_SYSTEM", "agent_loop")
    app, _ = make()
    rows = {m["id"]: m for m in signed(app).get("/api/admin/agent-systems").json()["models"]}
    big, four = rows["bird-35b"], rows["bird-s-4b"]
    assert big["env"] == {"name": "BIRD_MODEL_35B_AGENT_SYSTEM", "value": "agent"}
    assert (big["state"]["system"], big["state"]["source"], big["state"]["work_loop"]) == ("agent", "env", False)
    assert (four["state"]["system"], four["state"]["source"]) == ("guided", "default")
    assert four["state"]["skipped"] == [{"source": "env", "system": "agent_loop", "reason": "tool_loop"}]


# ---------------------------------------------------------------- the migration, the documents


def test_migration_is_private_and_for_the_service_role_only():
    sql = (ROOT / "deploy/supabase/migrations/0020_agent_systems.sql").read_text(encoding="utf-8")
    assert "alter table bird.app_settings enable row level security" in sql
    assert "security definer" in sql and "set search_path = ''" in sql
    assert "revoke all on function public.bird_agent_systems(text, text, text) from public, anon, authenticated" in sql
    assert "grant execute on function public.bird_agent_systems(text, text, text) to service_role" in sql


def test_documents_list_every_system_and_variable():
    for doc in ("docs/MODELS.md", "docs/ADMIN.md"):
        text = (ROOT / doc).read_text(encoding="utf-8")
        for s in agentsystem.SYSTEMS.values():
            assert f"`{s.key}`" in text and s.label["fr"] in text, (doc, s.key)
    text = (ROOT / "docs/MODELS.md").read_text(encoding="utf-8")
    for m in models.REGISTRY.values():
        assert m.env_system and m.env_system in text
