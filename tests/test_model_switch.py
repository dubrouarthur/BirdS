"""The hosted models switched on by the owner (birds/web/model_switch.py, /admin « Modèles », docs/MODELS.md
« Activer les modèles »): a model switched off is never chosen, never probed, never a fallback, listed « En réserve »;
every model off: health says so, a turn is refused with ``models_disabled``; the choice lives in Bird's database
(0016_models_enabled.sql) so every serverless instance follows it, else BIRD_MODELS_ENABLED."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.harness import models
from birds.harness.llm import EndpointError, FakeClient
from birds.web import model_switch, models_web
from birds.web.server import create_app
from birds.web.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
KEY = b"a" * 32
CODE = "owner-console-code-2026"
WRITE = {"X-Bird-Admin": "1"}


def _hosted(states: dict, on=None):
    """4B + 35B + 35B fast with fixed states; ``asked`` lists every probe (a probe wakes a paused machine)."""
    four = SimpleNamespace(llm=FakeClient([]))
    big, fast = SimpleNamespace(llm=FakeClient([])), SimpleNamespace(llm=FakeClient([]))
    sw = model_switch.ModelSwitch(frozenset(on) if on is not None else None)
    h = models_web.Hosted(four, {"bird-35b": big, "bird-35b-fast": fast}, switch=sw)
    asked = []
    for key, st in states.items():
        h.status[key].value = st

        def get(k=key, v=st):
            asked.append(k)
            return v

        h.status[key].get = get
    return h, asked


# ---------------------------------------------------------------- the switch itself


def test_env_list_none_and_unknown_keys():
    assert model_switch.from_env(None) is None and model_switch.from_env("  ") is None
    assert model_switch.from_env("none") == frozenset()
    assert model_switch.from_env("bird-35b, BIRD-S-4B ,nope,../x") == {"bird-35b", "bird-s-4b"}
    assert Settings.from_env({"BIRD_MODELS_ENABLED": "bird-35b"}).models_enabled == "bird-35b"
    assert Settings.from_env({}).models_enabled == ""


def test_switch_reads_the_database_once_per_ttl_and_keeps_the_last_value_when_it_fails():
    now = [0.0]
    calls = []
    answer = {"enabled": ["bird-35b"]}

    def rpc(name, args):
        calls.append((name, args))
        if answer is None:
            raise RuntimeError("down")
        return answer

    sw = model_switch.ModelSwitch(None, monotonic=lambda: now[0])
    sw.attach(rpc)
    assert sw.enabled() == {"bird-35b"} and sw.shared
    assert sw.enabled() == {"bird-35b"} and len(calls) == 1  # cached 30 s
    now[0] = 31.0
    answer = None  # the database is down: the last value seen stays (never « every model on » by surprise)
    assert sw.enabled() == {"bird-35b"} and len(calls) == 2
    now[0] = 62.0
    answer = {"enabled": None}  # never chosen: the deployment's own setting (none here: every model)
    assert sw.enabled() is None and sw.on("bird-s-4b")
    assert calls[0] == ("bird_models_enabled", {"op": "get", "keys": None})


def test_switch_write_failure_changes_nothing():
    sw = model_switch.ModelSwitch(frozenset({"bird-35b"}))

    def rpc(name, args):
        raise RuntimeError("down")

    sw.attach(rpc)
    with pytest.raises(model_switch.SwitchUnavailable):
        sw.set({"bird-s-4b"})


def test_expired_pause_is_not_evidence_after_refresh_failure():
    clock, answer = [0.0], {"enabled": []}
    sw = model_switch.ModelSwitch(monotonic=lambda: clock[0])
    sw.attach(lambda *_: answer)
    keys = [models.BIRD_35B_FACTORY.key]
    assert sw.selection(keys) == "off"
    clock[0] = sw.ttl
    answer["enabled"] = ["unknown-provider"]
    assert sw.selection(keys) == "down" and not sw.on(keys[0])
    clock[0] += model_switch.READ_RETRY_S
    answer["enabled"] = keys
    assert sw.selection(keys) == "ready" and sw.on(keys[0])


def test_delayed_failed_read_cannot_hide_newer_admin_selection():
    sw = model_switch.ModelSwitch()

    def rpc(name, args):
        if args["op"] == "set":
            return {"enabled": args["keys"]}
        sw.set([])
        raise RuntimeError("late failure")

    sw.attach(rpc)
    assert sw.selection(models.PRIORITY) == "off"


@pytest.mark.parametrize("env", [None, frozenset(models.PRIORITY)])
def test_factory_waits_for_confirmed_settings_on_cold_start(env):
    key = models.BIRD_35B_FACTORY.key
    sw = model_switch.ModelSwitch(env)
    seen = []
    answer = {}

    def rpc(name, args):
        seen.append(sw.on(key))  # another request while a read is pending
        return answer

    sw.attach(rpc)
    assert not sw.on(key) and seen == [False]
    assert sw.on("bird-35b")  # local inference unaffected
    assert sw.selection(["bird-35b", key]) == "ready"
    assert sw.selection([key]) == "down"
    with pytest.raises(model_switch.SwitchUnavailable):
        sw.enabled(fresh=True)
    answer = {"enabled": None}  # now confirmed that there is no explicit choice
    assert sw.enabled(fresh=True) == env and sw.on(key)
    answer = {"enabled": []}
    assert sw.enabled(fresh=True) == set() and not sw.on(key)
    answer = {}
    with pytest.raises(model_switch.SwitchUnavailable):
        sw.enabled(fresh=True)
    assert not sw.on(key)


def test_delayed_read_and_invalid_ack_do_not_reverse_a_pause():
    key = models.BIRD_35B_FACTORY.key
    sw = model_switch.ModelSwitch(frozenset(models.PRIORITY))
    ack = {"enabled": []}

    def rpc(name, args):
        if args["op"] == "get":
            sw.set([])  # a successful pause from the console while this chat read is still pending
            return {"enabled": [key]}
        return ack

    sw.attach(rpc)
    assert not sw.on(key)
    for rejected in ([], None, [*models.PRIORITY, "not-a-model"]):
        ack = {"enabled": rejected}
        with pytest.raises(model_switch.SwitchUnavailable):
            sw.set(models.PRIORITY)
        assert not sw.on(key)


def test_admin_rejects_a_read_superseded_during_the_stale_tab_check():
    key = models.BIRD_35B_FACTORY.key
    sw = model_switch.ModelSwitch()
    reads = []

    def rpc(name, args):
        reads.append(args["op"])
        if len(reads) == 1:
            assert sw.enabled(fresh=True) == set()
        return {"enabled": []}

    sw.attach(rpc)
    with pytest.raises(model_switch.SwitchUnavailable):
        sw.set([key], previous=[])
    assert reads == ["get", "get"] and not sw.on(key)


# ---------------------------------------------------------------- the priority system honours it


def test_the_4b_switched_off_is_never_a_fallback_nor_probed():
    h, asked = _hosted({"bird-35b-fast": "down", "bird-35b": "waking", "bird-s-4b": "ready"},
                       on={"bird-35b", "bird-35b-fast"})  # fmt: skip
    assert h.why_not("bird-s-4b") == "disabled"
    # the 35B waking is the model the conversation starts on: its own calm « se réveille », never the 4B
    assert h.choose(None) == ("bird-35b", None)
    assert h.alternative("bird-35b") is None
    assert h.next_after("bird-35b") is None
    assert h.lead_state() == "waking"
    turn = h.for_turn("bird-35b", None)
    assert isinstance(turn.llm, models.TurnClient) and turn.llm._f is None  # no fallback at all
    assert "bird-s-4b" not in asked
    row = {m["id"]: m for m in h.public()}["bird-s-4b"]
    assert row["available"] is False and row["reason"] == "disabled"
    assert row["reason_text"] == {"fr": "En réserve", "en": "On standby"}
    assert [m["id"] for m in h.public() if m["default"]] == ["bird-35b"]


def test_a_35b_switched_off_is_skipped_and_never_probed():
    h, asked = _hosted({"bird-35b-fast": "ready", "bird-35b": "ready", "bird-s-4b": "ready"},
                       on={"bird-35b", "bird-s-4b"})  # fmt: skip
    assert h.choose(None) == ("bird-35b", None)
    assert "bird-35b-fast" not in asked
    assert h.next_after("bird-35b") == "bird-s-4b"
    assert {m["id"]: m["reason"] for m in h.public()}["bird-35b-fast"] == "disabled"


def test_the_fallback_never_reaches_a_model_switched_off_in_a_live_turn():
    class Waking(FakeClient):
        def generate(self, *a, **kw):
            raise EndpointError("waking", "starting")

        chat = generate

    h, _ = _hosted({"bird-35b": "ready", "bird-s-4b": "ready"}, on={"bird-35b"})
    h.extra["bird-35b"].llm = Waking([])
    turn = h.for_turn("bird-35b", None)
    with pytest.raises(EndpointError) as e:
        turn.llm.generate("x", 4)
    assert e.value.kind == "waking" and not h.default.llm.prompts  # the 4B was never called


def test_a_confirmation_from_a_model_switched_off_finishes_on_the_current_one():
    from birds.web import tokens

    h, _ = _hosted({"bird-35b": "ready", "bird-s-4b": "ready"}, on={"bird-35b"})
    h.default.bind = "four"
    h.extra["bird-35b"].bind = "big"
    tok = tokens.sign({"bind": "four"}, KEY, 60)
    assert h.bound(tok, KEY, "bird-35b", lambda b: getattr(b, "bind", None)) == "bird-35b"


def test_all_off_and_bird_local_ignores_the_switch():
    h, _ = _hosted({"bird-35b": "ready", "bird-s-4b": "ready"}, on=set())
    assert h.all_off()
    assert all(m["reason"] == "disabled" for m in h.public())
    h.local = True
    assert not h.all_off() and h.why_not("bird-s-4b") is None


def test_a_model_switched_off_is_never_starting_current_nor_ready():
    h, asked = _hosted({"bird-35b-fast": "waking", "bird-35b": "ready", "bird-s-4b": "ready"},
                       on={"bird-35b", "bird-s-4b"})  # fmt: skip
    assert h.extra_starting() is None and h.extra_ready() == "bird-35b"
    assert h.current() is h.extra["bird-35b"]
    h, asked = _hosted({"bird-35b-fast": "ready", "bird-35b": "down", "bird-s-4b": "ready"}, on={"bird-35b"})
    assert h.extra_ready() is None and h.extra_starting() is None
    # the default switched off: the side features follow the model switched on, never the 4B's machine
    assert h.current() is h.extra["bird-35b"]
    assert "bird-35b-fast" not in asked and "bird-s-4b" not in asked


# ---------------------------------------------------------------- the app


class _Up:
    def __init__(self, value="ready"):
        self.value, self.since = value, None

    def get(self):
        return self.value

    def note(self, v):
        self.value = v


class _Tok:
    def apply_chat_template(self, messages, tools=None, **k):
        return json.dumps({"messages": messages})


def _backend(llm, key):
    from birds.web.backends import HarnessBackend
    from birds.web.server import harness_config

    b = HarnessBackend(llm, _Tok(), model=key, config=harness_config(Settings(rate_limit=0)))
    b.model_key = key
    return b


def _app(on, big_state="ready", **kw):
    from birds.web import endpoint as ep

    four, big = FakeClient(["Réponse du 4B."] * 6), FakeClient(["Réponse du 35B."] * 6)
    big.model_spec = models.BIRD_35B
    probes = four.probes = []
    four.status = lambda: probes.append("4b") or "ready"
    with ep._STATE_LOCK:
        ep._STATE.update(at=-1e18, running=False)  # never a cached reading from another test
    app = create_app(Settings(rate_limit=0, models_enabled=on, **kw), server_backend=_backend(four, "bird-s-4b"))
    app.state.hosted.extra["bird-35b"] = _backend(big, "bird-35b")
    app.state.hosted.status["bird-35b"] = _Up(big_state)
    return app, four, big


def test_health_and_chat_with_the_4b_switched_off_and_the_35b_waking():
    app, four, big = _app("bird-35b", big_state="waking")
    with TestClient(app) as c:
        h = c.get("/api/health").json()
        assert h["model_state"] == "waking" and h["models_off"] is False
        rows = {m["id"]: m for m in h["models"]}
        assert rows["bird-s-4b"]["reason"] == "disabled" and rows["bird-35b"]["default"] is True
        app.state.hosted.status["bird-35b"].value = "ready"
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}]})
    assert r.status_code == 200 and "Réponse du 35B" in r.text and not four.prompts and not four.probes


def test_every_model_off_refuses_the_turn_with_its_code_and_health_says_so():
    app, four, big = _app("none")
    with TestClient(app) as c:
        h = c.get("/api/health").json()
        assert h["models_off"] is True and h["model_state"] == "off" and h["models_paused"] is True
        assert all(not m["available"] for m in h["models"])
        assert {m["reason"] for m in h["models"] if m["id"] != "bird-35b-fast"} == {"disabled"}
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}]})
        assert r.status_code == 503 and r.json()["detail"]["code"] == "models_disabled"
        said = r.json()["detail"]["message"]
        assert said == "Bird’s models are paused."
        t = c.post("/api/endpoint/test", json={"lang": "fr"}).json()
        assert t["status"] == "models_disabled"
        assert t["message"] == "Les modèles de Bird sont en pause."
    assert not four.prompts and not big.prompts and not four.probes


def test_a_single_route_disabled_during_chat_is_not_a_global_shutdown(monkeypatch):
    app, four, big = _app("bird-35b")
    hosted = app.state.hosted
    choose = hosted.choose

    def change(asked):
        route = choose(asked)
        hosted.switch.set([models.DEFAULT])
        return route

    monkeypatch.setattr(hosted, "choose", change)
    with TestClient(app) as c:
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}]})
        assert r.status_code == 503 and r.json()["detail"]["code"] == "endpoint_down"
        assert not four.prompts and not big.prompts
        assert not c.get("/api/health").json()["models_off"]


def test_the_demo_still_answers_when_every_model_is_off():
    app, _, _ = _app("none")
    with TestClient(app) as c:
        r = c.post("/api/chat", headers={"x-bird-mode": "demo"},
                   json={"messages": [{"role": "user", "content": "Bonjour"}]})  # fmt: skip
    assert r.status_code == 200


# ---------------------------------------------------------------- the console


def _admin(fake=None, **kw):
    fake = fake or FakeSupabase(fixed_code="123456")
    opts = dict(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, supabase_url=URL,
                supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE, admin_code=CODE,
                accounts=False)  # fmt: skip
    opts.update(kw)
    app = create_app(Settings(**opts), server_backend=_backend(FakeClient(["Réponse du 4B."] * 4), "bird-s-4b"))
    if app.state.accounts.auth is not None:
        app.state.accounts.auth._client = fake.client()
    return app, fake


def _signed(c):
    assert c.post("/api/admin/session", json={"code": CODE}).status_code == 200


def test_console_models_need_the_session_the_header_and_the_origin():
    app, _ = _admin()
    c = TestClient(app)
    assert c.get("/api/admin/models").status_code == 401
    assert c.post("/api/admin/models", json={"enabled": []}, headers=WRITE).status_code == 401
    _signed(c)
    assert c.post("/api/admin/models", json={"enabled": []}).status_code == 403  # no X-Bird-Admin
    r = c.post("/api/admin/models", json={"enabled": []}, headers={**WRITE, "Origin": "https://evil.example"})
    assert r.status_code == 403
    assert c.post("/api/admin/models", json={"enabled": ["gpt-9"]}, headers=WRITE).status_code == 404
    assert c.post("/api/admin/models", json={"enabled": [], "x": 1}, headers=WRITE).status_code == 422


def test_console_switches_models_in_the_database_every_instance_follows_and_audits(capsys):
    fake = FakeSupabase(fixed_code="123456")
    app, _ = _admin(fake)
    other, _ = _admin(fake)  # a second serverless instance on the same database
    c = TestClient(app)
    _signed(c)
    got = c.get("/api/admin/models").json()
    assert got["shared"] is True and [m["id"] for m in got["models"]] == list(models.PRIORITY)
    assert all(m["enabled"] for m in got["models"])
    capsys.readouterr()
    r = c.post("/api/admin/models", json={"enabled": ["bird-35b"]}, headers=WRITE)
    assert r.status_code == 200 and r.json()["ok"] is True
    assert fake.models_enabled == ["bird-35b"]
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["event"] == "admin" and line["action"] == "models" and line["ok"] is True
    assert line["on"] == 1 and line["bird-35b"] is True and line["bird-s-4b"] is False
    assert other.state.hosted.switch.on("bird-s-4b") is False  # read from the database
    # every model off is allowed (Bird in beta): the chat refuses with its code
    r = c.post("/api/admin/models", json={"enabled": []}, headers=WRITE)
    assert r.status_code == 200 and r.json()["all_off"] is True and fake.models_enabled == []
    with TestClient(other) as o:
        other.state.hosted.switch._at = -1e18  # past its 30 s
        assert o.get("/api/health").json()["models_off"] is True
        rr = o.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}]})
        assert rr.status_code == 503 and rr.json()["detail"]["code"] == "models_disabled"


def test_console_says_when_the_database_did_not_take_the_choice(capsys):
    fake = FakeSupabase(fixed_code="123456")
    app, _ = _admin(fake)
    c = TestClient(app)
    _signed(c)
    fake.down = True
    r = c.post("/api/admin/models", json={"enabled": ["bird-s-4b"]}, headers=WRITE)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "unavailable"
    assert '"ok": false' in capsys.readouterr().out


def test_console_provider_choice_persists_without_resetting_other_models():
    key = models.BIRD_35B_FACTORY.key
    fake = FakeSupabase(fixed_code="123456")
    original = [k for k in models.PRIORITY if k != key]
    fake.models_enabled = original.copy()
    app, _ = _admin(fake)
    c = TestClient(app)
    _signed(c)
    rows = c.get("/api/admin/models").json()["models"]
    assert not any(row["fallback_only"] for row in rows)
    assert rows[-1]["id"] == key and not rows[-1]["configured"] and not rows[-1]["enabled"]
    assert [row["id"] for row in rows if row["enabled"]] == original

    def update(before, after):
        return c.post("/api/admin/models", json={"previous": before, "enabled": after}, headers=WRITE)

    wanted = [k for k in original if k != models.BIRD_35B.key] + [key]
    assert update(original, original + [key]).status_code == 422
    assert fake.models_enabled == original
    assert update(original, wanted).status_code == 200
    other, _ = _admin(fake)
    assert other.state.hosted.switch.on(key) and fake.models_enabled == sorted(wanted)
    assert update(wanted, original).status_code == 200
    assert other.state.hosted.switch.enabled(fresh=True) == set(original)
    assert not other.state.hosted.switch.on(key)
    stale = update(wanted, [key])
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "conflict"
    assert fake.models_enabled == sorted(original)
    fake.down = True
    assert c.get("/api/admin/models").status_code == 503
    assert update(original, wanted).status_code == 503
    assert fake.models_enabled == sorted(original)


def test_console_reads_legacy_pair_without_waking_or_migrating_then_saves_one_route():
    app, fake = _admin()
    endpoint, provider = models.BIRD_35B.key, models.BIRD_35B_FACTORY.key
    fake.models_enabled = [endpoint, provider]
    probes = []
    extra = {}
    for key in (endpoint, provider):
        llm = FakeClient([])
        llm.health_status = llm.status = lambda k=key: probes.append(k) or "ready"
        extra[key] = _backend(llm, key)
    original = app.state.hosted
    hosted = app.state.hosted = models_web.Hosted(original.default, extra, switch=original.switch)
    with TestClient(app) as c:
        _signed(c)
        view = c.get("/api/admin/models").json()
        previous = [m["id"] for m in view["models"] if m["enabled"]]
        assert previous == fake.models_enabled == [endpoint, provider]
        assert probes == []
        # Also refuse an old client trying to re-enable both routes without a revision.
        bad = c.post("/api/admin/models", headers=WRITE, json={"enabled": [provider, endpoint.upper()]})
        assert bad.status_code == 422 and fake.models_enabled == previous
        for selected, disabled in ((provider, endpoint), (endpoint, provider)):
            probes.clear()
            result = c.post("/api/admin/models", headers=WRITE,
                            json={"previous": previous, "enabled": [selected]})
            assert result.status_code == 200 and not probes
            previous = [m["id"] for m in result.json()["models"] if m["enabled"]]
            assert previous == fake.models_enabled == [selected]
            assert hosted.choose(None) == (selected, None)
            assert hosted.next_after(selected) is None and hosted.alternative(selected) is None
            hosted.status[selected].note("down")
            assert hosted.choose(None)[0] == selected and disabled not in probes
            hosted.status[selected].note("ready")


def test_console_without_a_database_keeps_the_choice_in_this_process():
    app, _ = _admin(supabase_url=None, supabase_secret_key=None, supabase_publishable_key=None)
    c = TestClient(app)
    _signed(c)
    r = c.post("/api/admin/models", json={"enabled": ["bird-35b"]}, headers=WRITE)
    assert r.status_code == 200 and r.json()["shared"] is False
    assert app.state.hosted.switch.on("bird-s-4b") is False


def test_the_migration_keeps_the_setting_private():
    sql = (ROOT / "deploy/supabase/migrations/0016_models_enabled.sql").read_text(encoding="utf-8")
    assert "alter table bird.app_settings enable row level security" in sql
    assert "revoke all on bird.app_settings from public, anon, authenticated" in sql
    assert "create policy" not in sql.lower()
    assert "revoke all on function public.bird_models_enabled(text, text[]) from public, anon, authenticated" in sql
    assert "grant execute on function public.bird_models_enabled(text, text[]) to service_role" in sql
    assert "security definer" in sql and "set search_path = ''" in sql
