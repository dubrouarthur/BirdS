"""Public model health, without a model key, inference or external HTTP."""
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import models
from birds.harness.llm import CompletionsClient, EndpointError, FakeClient, _http_error
from birds.web import endpoint, models_web, server
from birds.web.settings import Settings
from tests.test_models import _backend

FAST, BIG, FOUR = models.BIRD_35B_FAST.key, models.BIRD_35B.key, models.DEFAULT


@pytest.fixture(autouse=True)
def isolate_default_status(monkeypatch):
    monkeypatch.setattr(endpoint, "_STATE", dict(endpoint._STATE, at=-1e18, value=None, running=False, since=None,
                                                 paused=False))


def _app(monkeypatch, states, **options):
    probes = []

    def backend(key):
        llm = FakeClient([])
        llm.status = lambda: probes.append(key) or states[key]
        return _backend(llm, key)

    monkeypatch.setattr(server, "build_server_backend", lambda _: backend(FOUR))
    monkeypatch.setattr(models_web, "build_extra", lambda *_: {k: backend(k) for k in states if k != FOUR})
    return server.create_app(Settings(rate_limit=0, **options)), probes


@pytest.mark.parametrize("choice", [True, False])
def test_single_hosted_backend_shares_health_state_without_another_probe(monkeypatch, choice):
    app, probes = _app(monkeypatch, {FOUR: "down"}, model_choice=choice)
    with TestClient(app) as c:
        body = c.get("/api/health").json()
        selected, = [m for m in body["models"] if m["default"]]
        assert body["model_state"] == "down" and body["models_off"] is False
        assert body["models_paused"] is False
        assert selected["id"] == FOUR and not selected["available"] and selected["reason"] == "down"
        assert selected["reason_text"] == models.REASONS["down"]
        assert all(m["reason"] == "not_configured" for m in body["models"] if m["id"] != FOUR)
        for state in ("waking", "ready"):
            endpoint.note_model_state(state)
            body = c.get("/api/health").json()
            selected, = [m for m in body["models"] if m["default"]]
            assert body["model_state"] == state and selected["available"] and selected["reason"] is None
            assert (body["waking_since"] is not None) is (state == "waking")
    assert probes == [FOUR]


@pytest.mark.parametrize(("enabled", "expected"), [("none", "off"), ("", "probing")])
def test_single_hosted_backend_disabled_and_unknown_are_not_down(monkeypatch, enabled, expected):
    app, probes = _app(monkeypatch, {FOUR: None}, models_enabled=enabled)
    with TestClient(app) as c:
        body = c.get("/api/health").json()
    selected, = [m for m in body["models"] if m["default"]]
    assert body["model_state"] == expected
    assert body["models_paused"] is (expected == "off")
    assert selected["reason"] == ("disabled" if expected == "off" else None)
    assert probes == ([] if expected == "off" else [FOUR])


def test_health_names_the_only_enabled_model_even_when_paused(monkeypatch):
    app, probes = _app(monkeypatch, {FOUR: "ready", BIG: "ready", FAST: "paused"}, models_enabled=FAST)
    with TestClient(app) as c:
        body = c.get("/api/health").json()
    assert probes == [FAST] and body["model_state"] == "down"
    assert body["models_paused"] is True and body["models_off"] is False
    selected, = [m for m in body["models"] if m["default"]]
    assert selected["id"] == FAST and selected["reason"] == "down"
    assert body["model_label"] == selected["label"] == models.BIRD_35B_FAST.label


@pytest.mark.parametrize(("status", "text", "paused"), [
    (400, "The endpoint is paused, ask a maintainer to restart it", True),
    (400, '{"error":"Bad Request: Your endpoint is paused"}', True),
    (400, "Your endpoint is in error, check its status", False),
    (400, "Check if the endpoint is paused", False),
    (401, "The endpoint is paused", False),
    (500, "Internal error", False),
])
def test_explicit_pause_distinguished_in_the_existing_probe(monkeypatch, status, text, paused):
    calls = []

    def handle(req):
        calls.append((req.method, req.url.path))
        return httpx.Response(status, text=text)

    llm = CompletionsClient("https://x.example/v1", "m", transport=httpx.MockTransport(handle))
    monkeypatch.setattr(server, "build_server_backend", lambda _: _backend(llm, FOUR))
    with TestClient(server.create_app(Settings(rate_limit=0))) as c:
        for _ in range(2):
            body = c.get("/api/health").json()
            assert body["model_state"] == "down" and body["models_off"] is False
            assert body["models_paused"] is paused and text not in str(body)
        endpoint.note_model_state("ready")
        assert c.get("/api/health").json()["models_paused"] is False
    assert calls == [("GET", "/v1/models")]


@pytest.mark.parametrize(("fallback", "expected"), [
    ("paused", True), ("down", False), ("waking", False), ("ready", False), (None, False)
])
def test_all_enabled_models_must_confirm_a_pause(monkeypatch, fallback, expected):
    app, probes = _app(monkeypatch, {FOUR: fallback, FAST: "paused"})
    with TestClient(app) as c:
        body = c.get("/api/health").json()
        assert body["models_paused"] is expected
        assert body["models_off"] is False
    assert probes == [FAST, FOUR]


def test_paused_live_turn_on_both_models_then_technical_failure(monkeypatch):
    app, probes = _app(monkeypatch, {FOUR: "ready", FAST: "ready"})
    hosted = app.state.hosted

    def fail(*args, **kwargs):
        raise _http_error(400, "The endpoint is paused")

    hosted.extra[FAST].llm.generate = hosted.default.llm.generate = fail
    with TestClient(app) as c:
        response = c.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}]})
        assert response.status_code == 200 and "endpoint_down" in response.text
        assert c.get("/api/health").json()["models_paused"] is True
        hosted.status[FOUR].note("down")
        assert c.get("/api/health").json()["models_paused"] is False
    assert probes == [FAST]


def test_pause_expires_even_if_refresh_fails(monkeypatch):
    clock = [0]
    state = models.Status(SimpleNamespace(status=lambda: "down"), clock=lambda: clock[0])
    state.note("paused")
    endpoint.note_model_state("paused")
    assert state.paused and endpoint.model_paused()
    clock[0] += state.ttl
    monkeypatch.setitem(endpoint._STATE, "at", -1e18)
    assert not state.paused and not endpoint.model_paused()
    assert endpoint.model_state(SimpleNamespace(status=lambda: None)) == "down"
    assert not endpoint.model_paused()


@pytest.mark.parametrize("choice", [True, False])
def test_public_list_does_not_wake_unused_backups_when_the_picker_is_hidden(monkeypatch, choice):
    app, probes = _app(monkeypatch, {FOUR: "ready", BIG: "down", FAST: "ready"}, model_choice=choice)
    with TestClient(app) as c:
        body = c.get("/api/health").json()
        assert c.get("/api/health").json()["model_state"] == "ready"
    assert body["model_label"] == models.BIRD_35B_FAST.label
    assert probes == ([FAST, BIG] if choice else [FAST])
    if choice:
        assert next(m for m in body["models"] if m["id"] == BIG)["reason"] == "down"


def test_health_and_selector_share_one_fallback_probe(monkeypatch):
    app, probes = _app(monkeypatch, {FOUR: "waking", FAST: "down"})
    with TestClient(app) as c:
        body = c.get("/api/health").json()
        assert body["model_state"] == "waking" and isinstance(body["waking_since"], int)
        assert app.state.hosted.choose(None)[0] == FOUR
    assert probes == [FAST, FOUR]


def test_health_names_the_starting_model_and_dates_its_own_probe(monkeypatch):
    app, probes = _app(monkeypatch, {FOUR: "ready", FAST: "waking"})
    with TestClient(app) as c:
        body = c.get("/api/health").json()
    assert probes == [FAST] and body["model_state"] == "waking"
    assert body["waking_since"] == int(app.state.hosted.status[FAST].since)
    assert body["model_label"] == models.BIRD_35B_FAST.label


def test_live_fallback_reports_its_own_state_without_reviving_the_failed_primary(monkeypatch):
    app, probes = _app(monkeypatch, {FOUR: "ready", FAST: "ready"})
    hosted = app.state.hosted

    def fail(kind):
        def generate(*args, **kwargs):
            raise EndpointError(kind, "test")

        return generate

    hosted.extra[FAST].llm.generate = fail("endpoint_down")
    hosted.default.llm.generate = fail("waking")
    with TestClient(app) as c:
        response = c.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}]})
        assert response.status_code == 200 and "waking" in response.text
        assert hosted.status[FAST].value == "down" and hosted.status[FOUR].value == "waking"
        assert c.get("/api/health").json()["model_state"] == "waking"
    assert probes == [FAST]


@pytest.mark.parametrize("cache", ["hosted", "default"])
@pytest.mark.parametrize(("probed", "observed"), [("down", "ready"), ("ready", "waking"), ("paused", "ready")])
def test_slow_probe_cannot_overwrite_a_live_turn(cache, probed, observed):
    entered, finish = threading.Event(), threading.Event()
    calls = []

    def probe():
        calls.append(True)
        entered.set()
        finish.wait(3)
        return probed

    llm = SimpleNamespace(status=probe)
    state = models.Status(llm, clock=lambda: 0.0)
    read = state.get if cache == "hosted" else lambda: endpoint.model_state(llm)
    note = state.note if cache == "hosted" else endpoint.note_model_state
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(read)
        try:
            assert entered.wait(1)
            note(observed)
            assert read() == observed
        finally:
            finish.set()
        assert first.result(timeout=3) == observed
    assert read() == observed and len(calls) == 1
    assert not (state.paused if cache == "hosted" else endpoint.model_paused())
    since = state.since if cache == "hosted" else endpoint.waking_since()
    assert (since is not None) == (observed == "waking")


def test_fast_waking_refreshes_early_then_ready_stays_cached():
    clock, calls = [0], []
    llm = SimpleNamespace(status=lambda: calls.append(clock[0]) or ("waking" if len(calls) == 1 else "ready"))
    state = models.Status(llm, clock=lambda: clock[0])
    assert state.get() == "waking"
    clock[0] = 7
    assert state.get() == "waking"
    clock[0] = 8
    assert state.get() == "ready"
    clock[0] = 55
    assert state.get() == "ready" and calls == [0, 8]
