"""Score web_search's arguments on bench/search_args.py.

Offline (default): the harness's safety net alone (tools/web.py ``recency_of`` on the request, as if the model had
left ``recency`` out): how often it adds a freshness where one is needed (recall) and never where none is (false).
Live (``--endpoint URL --model NAME``): the model's own first web_search call through the real agent, scored on
``recency`` (exact, or « some freshness » for the needs-fresh cases) and on a self-contained query (expected words
kept). Run: .venv/bin/python scripts/search_args_eval.py [--endpoint … --model …]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))

import search_args  # noqa: E402

from birds.harness.tools.web import recency_of  # noqa: E402


def offline() -> dict:
    need = [c for c in search_args.CASES if c[2]]
    stable = [c for c in search_args.CASES if not c[2]]
    hit = sum(1 for _, ask, _, _ in need if recency_of({"query": ask}, SimpleNamespace(request=ask)))
    false = sum(1 for _, ask, _, _ in stable if recency_of({"query": ask}, SimpleNamespace(request=ask)))
    return {"cases": len(search_args.CASES), "hint_recall": f"{hit}/{len(need)}", "hint_false": f"{false}/{len(stable)}"}


def live(endpoint: str, model: str, key: str | None) -> dict:
    import tempfile

    import httpx

    from birds.harness import Agent, CompletionsClient, Config
    from birds.harness.template import TemplateTokenizer
    from birds.harness.tools.web import StaticBackend

    class Nothing(StaticBackend):  # the search finds nothing: only the model's first call is scored
        def search(self, query, n, lang=None, **kw):
            return []

    exact = fresh = words = 0
    for _lang, ask, want, keep in search_args.CASES:
        cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, max_steps=1)
        agent = Agent(CompletionsClient(endpoint, model, key), TemplateTokenizer(), cfg, search=Nothing([]),
                      http=httpx.Client())  # fmt: skip
        run = agent.run(ask)
        first = next((s for s in run.steps if s.tool == "web_search"), None)
        args = dict(getattr(first, "arguments", {}) or {})
        got = args.get("recency")
        exact += got == want
        fresh += bool(got) == bool(want)
        q = str(args.get("query") or "").lower()
        words += all(w in q for w in keep)
    n = len(search_args.CASES)
    return {"recency_exact": f"{exact}/{n}", "recency_needed_or_not": f"{fresh}/{n}", "query_keeps_words": f"{words}/{n}"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint")
    ap.add_argument("--model", default="adubrou/Bird-S-4B")
    ap.add_argument("--key")
    a = ap.parse_args(argv)
    print("offline safety net:", offline())
    if a.endpoint:
        print("live model:", live(a.endpoint, a.model, a.key))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
