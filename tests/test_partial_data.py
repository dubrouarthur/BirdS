"""The model fails after a pre-called tool drew a chart (TURN-02, 28/11/2026): the harness's data is not lost. The
step, then the chart (``partial`` event), then the error: the page shows the data under a short banner. No network."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from birds.harness import FakeClient
from birds.harness.llm import EndpointError
from birds.harness.tools.opendata import http as odhttp
from birds.web import demo_widgets
from birds.web.backends import HarnessBackend
from birds.web.server import create_app
from birds.web.settings import Settings


class Tok:
    def apply_chat_template(self, messages, tools=None, **_):
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages})


class Down(FakeClient):
    def __init__(self):
        super().__init__([])

    def generate(self, prompt, max_tokens, stop, **kw):
        raise EndpointError("endpoint_down", "the endpoint is paused")


@pytest.fixture(autouse=True)
def recorded(monkeypatch):
    real = odhttp.get

    def get(ctx, u, **kw):
        ctx.recorded = demo_widgets.recorded  # the provider answers recorded for the demo: no network
        return real(ctx, u, **kw)

    monkeypatch.setattr(odhttp, "get", get)


def test_a_chart_drawn_before_the_model_fails_comes_before_the_error():
    app = create_app(Settings(rate_limit=0), server_backend=HarnessBackend(Down(), Tok()))
    with TestClient(app) as c:
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "population de Roubaix depuis 1968"}],
                                      "lang": "fr"})  # fmt: skip
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    kinds = [e["type"] for e in events]
    assert "partial" in kinds and "error" in kinds, kinds
    done = max(i for i, e in enumerate(events) if e["type"] == "step" and e.get("status") == "done")
    assert done < kinds.index("partial") < kinds.index("error")
    chart = next(e for e in events if e["type"] == "partial")["charts"][0]
    assert "Roubaix" in chart["title"] and chart["rows"] and chart["data_source"]["url"].startswith("https://")
    assert next(e for e in events if e["type"] == "error")["code"] == "endpoint_down"
