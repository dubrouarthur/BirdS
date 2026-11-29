"""The scientific grapher end to end on the harness: does the graph card come up? (before/after measure).

For each ask of ``bench_plot.PLOT_YES`` / ``PLOT_NO`` (33 « oui », 24 « non »):

- ``parser``: the parsers' decision (``router.regex_decision``, the router's hints and fallback) holds the expected
  plot_function call;
- ``card``: a whole turn (scripted model, so the parsers decide, as when the router is off) runs plot_function and
  the server builds the « Graphique scientifique » card from its result;
- ``data chart``: the decision offers make_chart instead (a chart of figures the model would have to make up).

The grapher needs no network; nothing here leaves the machine. Run it on a checkout without the grapher for the
« before » column (scripts/bench_plot.py alone is copied there: nothing else of the grapher is imported). Usage::

    .venv/bin/python scripts/bench_plot_live.py            # a table, then one JSON line with the totals
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

import bench_plot as PL  # noqa: E402


def decision(q: str):
    from birds.harness import router

    return router.regex_decision(q, lang=PL._lang(q))


def card(q: str) -> bool:
    import httpx

    from birds.harness import Agent, Config
    from birds.harness.llm import FakeClient
    from birds.harness.template import TemplateTokenizer
    from birds.harness.tools import StaticBackend
    from birds.web.widgets import build_widgets

    cfg = Config(workspace=Path(tempfile.mkdtemp()), audit_file=None, geo_cache_dir=None)
    agent = Agent(FakeClient(["D'accord."] * 6), TemplateTokenizer(), cfg, search=StaticBackend([]),
                  http=httpx.Client())  # fmt: skip
    run = agent.run(q, lang=PL._lang(q))
    from datetime import datetime

    cards = build_widgets(run.steps, q, PL._lang(q), datetime.now(), b"k" * 32)
    return any(c.get("type") == "plot" for c in cards)


def main() -> int:
    import logging

    logging.disable(logging.CRITICAL)
    tot = {"parser_yes": 0, "card_yes": 0, "data_chart_yes": 0, "parser_no_false": 0, "card_no_false": 0}
    for q, a in PL.PLOT_YES:
        d = decision(q)
        c = d.get("plot_function")
        p = c is not None and PL.args_match(c.args, a)
        k, ch = card(q), d.get("make_chart") is not None
        tot["parser_yes"] += p
        tot["card_yes"] += k
        tot["data_chart_yes"] += ch
        print(f"yes  parser={int(p)} card={int(k)} data-chart={int(ch)}  {q}")
    for q in PL.PLOT_NO:
        d = decision(q)
        p, k = d.get("plot_function") is not None, card(q)
        tot["parser_no_false"] += p
        tot["card_no_false"] += k
        print(f"no   parser={int(p)} card={int(k)}  {q}")
    print(json.dumps({**tot, "n_yes": len(PL.PLOT_YES), "n_no": len(PL.PLOT_NO)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
