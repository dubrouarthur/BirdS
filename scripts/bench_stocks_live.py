"""Shares, indices and ETF asks, end to end on the harness: does the quote card come up? (before/after measure).

For each ask of ``bench_finance.STOCKS_YES`` / ``STOCKS_NO``:

- ``parser``: the market parser starts the expected get_quote call (the trigger bench's own check);
- ``card without key``: the agent (fake LLM, so the parsers decide, as when the router is off) runs get_quote and
  draws the card on a deployment WITHOUT ``BIRD_TWELVEDATA_API_KEY``;
- ``card with key``: the same with a key, Twelve Data answered by a synthetic body (its answers are never stored).

No network: every egress goes to a fake that only answers Twelve Data. Usage::

    .venv/bin/python scripts/bench_stocks_live.py          # a table, then one JSON line with the totals
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import bench_finance as FI  # noqa: E402


def _body() -> dict:
    days = [(f"2026-11-{d:02d}", 100 + d) for d in range(2, 28) if d not in (8, 9, 15, 16, 22, 23)]  # synthetic
    return {"meta": {"currency": "EUR"}, "values": [{"datetime": d, "close": str(c)} for d, c in days],
            "status": "ok"}  # fmt: skip


def _install_fake() -> None:
    from birds.harness import geo, guard

    def fake(http, cfg, url, **kw):
        if "api.twelvedata.com" in url:
            return 200, "application/json", json.dumps(_body()).encode(), {}
        raise guard.ToolError("HTTP 404")

    geo.POLICY.wait_turn = lambda host: None
    geo.POLICY.get = lambda key, disk=None: None
    geo.POLICY.put = lambda *a, **k: None
    guard.fetch_bytes = fake


def card(q: str, key: str | None) -> bool:
    import httpx

    from birds.harness import Agent, Config
    from birds.harness.llm import FakeClient
    from birds.harness.template import TemplateTokenizer
    from birds.harness.tools import StaticBackend

    cfg = Config(workspace=Path(tempfile.mkdtemp()), audit_file=None, twelvedata_api_key=key, geo_cache_dir=None)
    agent = Agent(FakeClient(["D'accord."] * 6), TemplateTokenizer(), cfg, search=StaticBackend([]),
                  http=httpx.Client())  # fmt: skip
    run = agent.run(q, lang=FI._lang(q))
    return any(s.tool == "get_quote" and not s.error for s in run.steps)


def main() -> int:
    _install_fake()
    tot = {"parser_yes": 0, "card_nokey_yes": 0, "card_key_yes": 0, "parser_no_false": 0, "card_key_no_false": 0}
    for q, a in FI.STOCKS_YES:
        p, c0, c1 = FI.started((q, a)), card(q, None), card(q, "k")
        tot["parser_yes"] += p
        tot["card_nokey_yes"] += c0
        tot["card_key_yes"] += c1
        print(f"yes  parser={int(p)} no-key={int(c0)} key={int(c1)}  {q}")
    for q in FI.STOCKS_NO:
        p, c1 = FI.touched(q), card(q, "k")
        tot["parser_no_false"] += p
        tot["card_key_no_false"] += c1
        print(f"no   parser={int(p)} key={int(c1)}  {q}")
    print(json.dumps({**tot, "n_yes": len(FI.STOCKS_YES), "n_no": len(FI.STOCKS_NO)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
