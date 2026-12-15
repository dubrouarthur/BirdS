"""The routing seam (birds/envs/route.py): today's runner by default, byte for byte; Atelier only through the
registry; identities keyed by the server (env-DECISION.md § 0.2, WP-E1)."""

from __future__ import annotations

import httpx
import pytest

from birds.envs import model, route
from birds.harness import runner


class Cfg:
    runner_url = "https://runner.example.test"
    runner_token = "tok-shared"
    cache_salt = "conv-1"
    other = 7


def test_by_default_every_call_goes_to_todays_runner():
    t = route.runner_for(Cfg)
    assert (t.env, t.url, t.token, t.fallback, t.net) == ("calcul", Cfg.runner_url, Cfg.runner_token, "", "none")
    assert "tok-shared" not in repr(t)
    r = route.routed(Cfg)
    assert (r.runner_url, r.runner_token, r.other) == (Cfg.runner_url, Cfg.runner_token, 7)
    assert runner.configured(r) and "tok-shared" not in repr(r)
    # same folder as before: the session is derived from the original config
    assert route.legacy_session(r) == runner.session_of(Cfg) == route.legacy_session(Cfg)


def test_the_runner_client_takes_a_routed_config_unchanged():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers.get("authorization")))
        return httpx.Response(200, json={"ok": True, "version": 10, "network": "isolated"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        assert runner.health(route.routed(Cfg), c)["version"] == 10
    assert seen[0][0] == "https://runner.example.test/healthz"


def test_no_runner_configured_is_said_not_invented():
    class Bare:
        runner_url = None
        runner_token = None

    t = route.runner_for(Bare)
    assert not t.configured and t.env == "calcul"
    assert not runner.configured(route.routed(Bare))


class Registry:
    def __init__(self, got):
        self.got, self.asked = got, []

    def target(self, owner, project_key):
        self.asked.append((owner, project_key))
        return self.got


def test_atelier_goes_to_its_own_runner_or_falls_back_without_network():
    env = model.apply(model.BUILTINS["atelier"], {"network": {"level": "packages"}})
    reg = Registry(("https://ws-1.example.test", "tok-ws"))
    t = route.runner_for(Cfg, env, owner="user:a", project_key="pk", workspaces=reg)
    assert (t.env, t.url, t.token, t.net, t.fallback) == ("atelier", "https://ws-1.example.test", "tok-ws", "packages", "")
    assert reg.asked == [("user:a", "pk")]
    # no workspace right now (cap, incident): the shared runner, and never its packages
    t = route.runner_for(Cfg, env, owner="user:a", project_key="pk", workspaces=Registry(None))
    assert (t.env, t.url, t.net, t.fallback, t.asked) == ("calcul", Cfg.runner_url, "none", "atelier_unavailable", "atelier")
    # no registry at all (today): the same, said as « off »
    t = route.runner_for(Cfg, env, owner="user:a", project_key="pk")
    assert (t.env, t.net, t.fallback) == ("calcul", "none", "atelier_off")
    # without an owner or a project nothing is looked up
    reg = Registry(("https://ws-1.example.test", "tok-ws"))
    assert route.runner_for(Cfg, env, workspaces=reg).env == "calcul" and reg.asked == []


def test_terminal_route_uses_the_effective_target_over_the_default():
    cfg = Cfg()
    cfg.runner_kind = "shared"
    env = model.BUILTINS["atelier"]
    private = route.routed(cfg, env, owner="user:a", project_key="pk", workspaces=Registry(("vm", "tok")))
    assert runner.kind_of(private) == "private"
    assert runner.kind_of(route.routed(cfg, env)) == "shared"
    assert runner.kind_of(route.routed(cfg, model.BUILTINS["secure"])) is None


def test_secure_mode_runs_nothing():
    t = route.runner_for(Cfg, model.BUILTINS["secure"])
    assert not t.configured and t.url is None and t.env == "secure"


def test_sessions_are_keyed_by_the_server():
    key = b"d" * 32
    a = route.session_for(key, "user:a", "pk")
    assert a == route.session_for(key, "user:a", "pk") and len(a) == 40
    assert a != route.session_for(key, "user:b", "pk")  # two accounts never share a folder
    assert a != route.session_for(key, "user:a", "pk2")
    assert a != route.session_for(b"e" * 32, "user:a", "pk")  # an id the browser knows derives nothing alone
    assert route.session_for(key, "user:a\x00x", "pk") != route.session_for(key, "user:a", "x\x00pk")
    for owner, pk in (("", "pk"), ("user:a", "")):
        with pytest.raises(ValueError):
            route.session_for(key, owner, pk)
    with pytest.raises(ValueError):
        route.session_for(b"", "user:a", "pk")


def test_switches():
    assert route.switch("BIRD_SESSION_PANEL", {}) == "1"
    assert route.switch("BIRD_ENVIRONMENTS", {}) == "0" and route.switch("BIRD_ATELIER", {}) == "0"
    assert route.switch("BIRD_ATELIER", {"BIRD_ATELIER": " Owner "}) == "owner"
    assert route.switch("BIRD_SESSION_PANEL", {"BIRD_SESSION_PANEL": "off"}) == "0"
    assert route.switch("BIRD_SESSION_PANEL", {"BIRD_SESSION_PANEL": "n'importe"}) == "1"
    assert route.allowed("BIRD_ATELIER", owner=True, env={"BIRD_ATELIER": "owner"})
    assert not route.allowed("BIRD_ATELIER", owner=False, env={"BIRD_ATELIER": "owner"})
    assert not route.allowed("BIRD_ATELIER", owner=True, env={})
