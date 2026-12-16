"""A hosted Bird with a scripted model and a small daily quota, for tests/e2e/quota.spec.js (loopback only).

  .venv/bin/python tests/fixtures/quota_server.py --port 9463 [--messages 6] [--agent 1]

The real app (create_app) with a stable signing key, so the quota of visitors without an account applies exactly as
on the deployment: a daily allowance in credits (--messages is the legacy unit, 0.01 credit each: 0.06 credit by
default). The model is scripted (« panne » fails like a sleeping endpoint) and reports counted tokens worth exactly
0.01 credit a turn at the hosted model's rate (20 000 in, 1 296 out), so a journey is the same from run to run. One test-only route moves the
quota's clock: POST /__test/clock {"add": 86400} (the next day), {"reset": true}.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from birds.harness.llm import EndpointError  # noqa: E402
from birds.web.backends import usage_event  # noqa: E402
from birds.web.server import create_app  # noqa: E402
from birds.web.settings import Settings  # noqa: E402


class Model:
    kind, model, tools = "completions", "scripted", []

    def run(self, request, ctx) -> None:
        text = request.messages[-1]["content"]
        if "panne" in text:
            raise EndpointError("waking", "the endpoint is waking up")
        if request.agent == "on":  # a Mode Agent team starts, as a real one does (the mission is counted then)
            ctx.emit({"type": "agent_start", "recipe": "deck_research", "reason": "scripted", "mode": "on",
                      "forced": True, "lanes": [], "budget": {"max_calls": 4, "max_seconds": 60}})  # fmt: skip
            ctx.emit({"type": "agent_done", "recipe": "deck_research", "ok": True, "calls": 0, "caveats": []})
        n = sum(1 for m in request.messages if m["role"] == "user")
        ctx.emit({"type": "answer", "content": f"Réponse {n} : bien reçu.", "sources": [], "files": [],
                  "draft_email": None})  # fmt: skip
        ctx.emit(usage_event(model=self.model, thinking=False, prompt_tokens=20_000, completion_tokens=1_296,
                             tokens_kind="counted"))


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9463)
    ap.add_argument("--messages", type=int, default=6)
    ap.add_argument("--agent", type=int, default=1)
    args = ap.parse_args()
    s = Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"e2e-quota-key-" * 3,
                 anon_daily_messages=args.messages, anon_daily_agent=args.agent)  # fmt: skip
    app = create_app(s, server_backend=Model())
    offset = [0.0]
    app.state.quota_clock = lambda: time.time() + offset[0]

    async def clock(body: dict) -> dict:
        offset[0] = 0.0 if body.get("reset") else offset[0] + float(body.get("add") or 0)
        return {"offset": offset[0]}

    app.add_api_route("/__test/clock", clock, methods=["POST"])
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
