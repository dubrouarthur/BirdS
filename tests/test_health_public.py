"""GET /api/health is public: it says what the page needs and never maps the infrastructure (SYS-01, 28/11/2026).
The operator's diagnostics are on /api/health/full, behind BIRD_ADMIN_CODE. The model state comes from a cheap
status call, cached, and from the outcome of the last live turn. No network."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness.llm import CompletionsClient
from birds.web import endpoint as ep
from birds.web.server import create_app
from birds.web.settings import Settings

FORBIDDEN = ("model", "backend", "endpoint_hosts", "search", "port", "local_bird_port")


def keys(obj) -> set[str]:
    """Every key, at any depth."""
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in keys(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in keys(v)}
    return set()


@pytest.fixture(autouse=True)
def fresh_state():
    ep._STATE.update(at=-1e9, value="ready", running=False, since=None)
    yield
    ep._STATE.update(at=-1e9, value="ready", running=False, since=None)


def test_public_health_holds_no_infrastructure_key():
    app = create_app(Settings(rate_limit=0, searxng_url="https://searx.example", admin_code="s3cret-admin"))
    h = TestClient(app).get("/api/health").json()
    found = keys(h) & set(FORBIDDEN)
    assert not found, found
    text = json.dumps(h)
    for leak in ("huggingface", "adubrou", "Bird-S-4B", "searx", "8765", "s3cret-admin"):
        assert leak not in text, leak
    # what the page needs is there
    assert {"model_label", "modes", "limits", "images", "site_url", "access_required", "model_state"} <= set(h)
    assert h["model_state"] == "ready" and h["local_bird"] == {"offered": True}


def test_full_health_needs_the_admin_code():
    app = create_app(Settings(rate_limit=0, admin_code="s3cret-admin"))
    c = TestClient(app)
    assert c.get("/api/health/full").status_code == 404
    assert c.get("/api/health/full", headers={"X-Bird-Admin": "wrong"}).status_code == 404
    full = c.get("/api/health/full", headers={"X-Bird-Admin": "s3cret-admin"}).json()
    assert full["model"] == "bird-demo" and full["backend"] == "demo" and full["local_bird_port"] == 8765
    # no admin code configured: the route does not exist
    assert TestClient(create_app(Settings(rate_limit=0))).get("/api/health/full").status_code == 404


def client_answering(status: int, text: str = "{}") -> CompletionsClient:
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(status, text=text)

    c = CompletionsClient("https://x.example/v1", "m", transport=httpx.MockTransport(handler))
    c.seen = seen
    return c


@pytest.mark.parametrize(
    ("status", "text", "state"),
    [
        (200, '{"data": []}', "ready"),
        (503, "Service Unavailable", "waking"),
        (400, "Your endpoint is in error, check its status", "down"),
        (500, "boom", "down"),
        (401, "Unauthorized", "down"),
        (502, "Bad Gateway", "waking"),  # no replica behind the proxy yet: starting
        (504, "Gateway Timeout", "waking"),
        (429, "Too Many Requests", "ready"),  # it runs, it is busy
        (400, "Endpoint is paused", "down"),
    ],
)
def test_status_reads_the_models_route_without_generating(status, text, state):
    c = client_answering(status, text)
    assert c.status() == state
    assert c.seen == ["https://x.example/v1/models"]  # a GET, no completion: nothing is generated


def test_model_state_is_cached_and_follows_live_turns():
    calls = []

    class Llm:
        def status(self):
            calls.append(1)
            return "down"

    assert ep.model_state(Llm()) == "down"
    assert ep.model_state(Llm()) == "down" and len(calls) == 1  # cached 30 s
    ep.note_model_state("ready")  # a live turn answered
    assert ep.model_state(Llm()) == "ready" and len(calls) == 1
    assert ep.model_state(None) == "ready"  # the demo: nothing to probe


def test_a_status_call_that_times_out_reads_waking_never_down():
    def handler(req):
        raise httpx.ReadTimeout("held while the replica boots", request=req)

    c = CompletionsClient("https://x.example/v1", "m", transport=httpx.MockTransport(handler))
    assert c.status() == "waking"


def test_unreachable_is_down_only_after_the_retries():
    calls, slept = [], []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("reset", request=req)
        return httpx.Response(200, text='{"data": []}')

    c = CompletionsClient("https://x.example/v1", "m", transport=httpx.MockTransport(handler), sleep=slept.append)
    assert c.status() == "ready" and len(calls) == 2 and slept == [0.5]  # one blip is not a paused model

    def never(req):
        raise httpx.ConnectError("refused", request=req)

    c = CompletionsClient("https://x.example/v1", "m", transport=httpx.MockTransport(never), sleep=lambda s: None)
    assert c.status() == "down"


def test_a_cold_health_still_probing_reads_probing_never_down(monkeypatch):
    import threading

    monkeypatch.setattr(ep, "MODEL_STATE_WAIT_S", 0.05)
    ep._STATE.update(at=-1e9, value=None, running=False)  # a fresh instance: never probed
    gate = threading.Event()

    class Slow:
        def status(self):
            gate.wait(2)
            return "ready"

    # the probe has not finished: unknown (no sheet, no opening card on a guess), never paused
    assert ep.model_state(Slow()) == "probing"
    gate.set()
    for _ in range(200):
        if not ep._STATE["running"]:
            break
        threading.Event().wait(0.01)
    assert ep.model_state(Slow()) == "ready"


def test_a_probe_that_breaks_never_reads_down():
    class Broken:
        def status(self):
            raise RuntimeError("bug")

    ep._STATE.update(at=-1e9, value=None, running=False)
    assert ep.model_state(Broken()) == "probing"
    ep._STATE.update(at=-1e9, value="ready", running=False)
    assert ep.model_state(Broken()) == "ready"  # the last known state stays


def test_a_waking_model_is_asked_again_sooner(monkeypatch):
    calls = []

    class Llm:
        def status(self):
            calls.append(1)
            return "waking"

    assert ep.model_state(Llm()) == "waking" and len(calls) == 1
    assert ep.model_state(Llm()) == "waking" and len(calls) == 1  # cached
    ep._STATE["at"] -= ep.MODEL_STATE_WAKING_TTL_S  # 8 s later, not 30
    assert ep.model_state(Llm()) == "waking" and len(calls) == 2


@pytest.mark.parametrize(
    "exc",
    [httpx.ConnectTimeout, httpx.PoolTimeout, httpx.WriteTimeout, httpx.ConnectError],
)
def test_a_timeout_before_the_request_is_a_failed_connection_not_a_start(exc):
    """Only a read that times out (connected, the proxy holds the call while the replica boots) means « waking »."""
    calls = []

    def handler(req):
        calls.append(1)
        raise exc("no connection", request=req)

    c = CompletionsClient("https://x.example/v1", "m", transport=httpx.MockTransport(handler), sleep=lambda s: None)
    assert c.status() == "down" and len(calls) == 2  # tried again, then down

    calls.clear()

    def once(req):
        calls.append(1)
        if len(calls) == 1:
            raise exc("blip", request=req)
        return httpx.Response(200, text='{"data": []}')

    c = CompletionsClient("https://x.example/v1", "m", transport=httpx.MockTransport(once), sleep=lambda s: None)
    assert c.status() == "ready" and len(calls) == 2


def test_waking_since_marks_the_first_sighting_of_a_start(monkeypatch):
    clock = [1_000_000.0]
    monkeypatch.setattr(ep.time, "time", lambda: clock[0])
    assert ep.waking_since() is None
    ep.note_model_state("waking")
    assert ep.waking_since() == 1_000_000
    clock[0] += 40
    ep.note_model_state("waking")  # the same start, seen again: it keeps its first sighting
    assert ep.waking_since() == 1_000_000
    ep.note_model_state("ready")
    assert ep.waking_since() is None
    ep.note_model_state("waking")  # a new start
    assert ep.waking_since() == 1_000_040
    ep.note_model_state("down")
    assert ep.waking_since() is None


def test_public_health_says_since_when_the_hosted_model_starts(monkeypatch):
    from birds.web import server as srv

    s = Settings.from_env({"BIRD_SIGNING_SECRET": "s", "BIRD_BASE_URL": "http://127.0.0.1:9/v1"})  # a hosted model
    s.rate_limit = 0
    app = create_app(s)
    monkeypatch.setattr(srv.ep, "model_state", lambda llm: "waking")
    ep.note_model_state("waking")
    h = TestClient(app).get("/api/health").json()
    assert h["model_state"] == "waking" and isinstance(h["waking_since"], int)
    monkeypatch.setattr(srv.ep, "model_state", lambda llm: "ready")
    assert TestClient(app).get("/api/health").json()["waking_since"] is None
