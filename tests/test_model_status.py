"""Public model health, without a model key, inference or external HTTP."""
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from birds.harness import models
from birds.harness.llm import EndpointError, FakeClient
from birds.web import endpoint, models_web, server
from birds.web.settings import Settings
from tests.test_models import _backend

FAST, BIG, FOUR = models.BIRD_35B_FAST.key, models.BIRD_35B.key, models.DEFAULT


@pytest.fixture(autouse=True)
def isolate_default_status(monkeypatch):
    monkeypatch.setattr(endpoint, "_STATE", dict(endpoint._STATE, at=-1e18, value=None, running=False, since=None))


def _app(monkeypatch, states, **options):
    probes = []

    def backend(key):
        llm = FakeClient([])
        llm.status = lambda: probes.append(key) or states[key]
        return _backend(llm, key)

    monkeypatch.setattr(server, "build_server_backend", lambda _: backend(FOUR))
    monkeypatch.setattr(models_web, "build_extra", lambda *_: {k: backend(k) for k in states if k != FOUR})
    return server.create_app(Settings(rate_limit=0, **options)), probes


def test_health_names_the_only_enabled_model_even_when_paused(monkeypatch):
    app, probes = _app(monkeypatch, {FOUR: "ready", BIG: "ready", FAST: "down"}, models_enabled=FAST)
    with TestClient(app) as c:
        body = c.get("/api/health").json()
    assert probes == [FAST] and body["model_state"] == "down"
    selected, = [m for m in body["models"] if m["default"]]
    assert selected["id"] == FAST and selected["reason"] == "down"
    assert body["model_label"] == selected["label"] == models.BIRD_35B_FAST.label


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
@pytest.mark.parametrize(("probed", "observed"), [("down", "ready"), ("ready", "waking")])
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
