"""Recorded upstream answers for the cache tests and scripts/cache_bench.py: an httpx client that serves the demo's
recordings (birds/web/demo_data) and counts every request that reached « upstream». No network."""

from __future__ import annotations

import json
from datetime import datetime

import httpx

from birds.harness import Config, Context, guard
from birds.web import demo_widgets


class RecordedHttp(httpx.Client):
    """An httpx client over a MockTransport that answers from the recordings and counts the upstream calls."""

    def __init__(self):
        self.calls: list[str] = []
        self._mark = 0
        super().__init__(transport=httpx.MockTransport(self._handle))

    def _handle(self, req: httpx.Request) -> httpx.Response:
        host = req.headers.get("host", req.url.host)
        url = f"https://{host}{req.url.raw_path.decode()}"
        self.calls.append(host)
        try:
            data = demo_widgets.recorded(url)
        except Exception:  # noqa: BLE001 - a recorded 404
            return httpx.Response(404, headers={"content-type": "application/json"}, content=b"{}")
        if isinstance(data, str):
            return httpx.Response(200, headers={"content-type": "application/xml"}, content=data.encode())
        return httpx.Response(200, headers={"content-type": "application/json"}, content=json.dumps(data).encode())

    def mark(self) -> None:
        self._mark = len(self.calls)

    @property
    def calls_after_first(self) -> int:
        return len(self.calls) - self._first if hasattr(self, "_first") else 0


def offline(monkeypatch, now: datetime) -> None:
    """No DNS, the recorded weather's clock."""
    from birds.harness.tools import weather

    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    monkeypatch.setattr(weather, "utcnow", lambda: now)


def run_tool(fn, args: dict, cfg: Config, http: RecordedHttp, now: float | None = None, lang: str = "fr") -> dict:
    """One tool call as the agent makes it; the widget it leaves for the UI, its text."""
    if not hasattr(http, "_first"):
        http._first = None
    before = len(http.calls)
    ctx = Context(config=cfg, http=http, lang=lang)
    text = fn(dict(args), ctx)
    if http._first is None:
        http._first = len(http.calls)
    info = ctx.step_info or {}
    return {"text": text, "widget": info.get("widget"), "calls": len(http.calls) - before}
