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
    ep._STATE.update(at=-1e9, value="ready", running=False)
    yield
    ep._STATE.update(at=-1e9, value="ready", running=False)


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
