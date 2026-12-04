"""Live replay of the owner's conversation (report 04/12/2026, « on a un gros souci »): the four turns on Star Academy
2026 audiences, against the real endpoint, and the pass criteria of the fix.

    BIRD_BASE_URL=… BIRD_API_KEY=… BIRD_SEARXNG_URL=https://… \
      .venv/bin/python scripts/compile_live.py --json out/compile_live.json [--team]

Turn 1 asks the audiences (a sourced answer), turns 2-4 are the owner's words: « fais pour tous les episodes »,
« tous les episodes », « fais le pour tous les episodes ». Each answer goes back into the history with its memo, as
the server stores it. ``--team`` runs turns 2-4 through the web app's decision (crew_web.compile_decision) and the
Compile team, as the chat does; without it, the single agent with its checks (turnchecks).

Pass criteria, per follow-up turn (printed and written):
- ``searched``: at least one web_search step (or the team's plan/research lanes);
- ``no_ask``: the answer never asks the user for the dates, episodes or figures (turnchecks.asks_public_data);
- ``no_repeat``: never near-identical to the previous answer (turnchecks.repeat_of);
- ``table``: a markdown table with a Source column, or one short precise question (the second-repeat fallback);
- ``no_template``: never « Ce que je vous demande » / « Format utile ».
One request at a time (the endpoint is shared). The API key is read from the environment, never printed. Nothing is
sent anywhere but the model endpoint and the search backend (through the egress guard).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TURNS = ["Quelles sont les audiences de la Star Academy 2026 ?", "fais pour tous les episodes", "tous les episodes",
         "fais le pour tous les episodes"]  # fmt: skip
_TEMPLATE = re.compile(r"(?i)ce que je vous demande|format utile")
_TABLE = re.compile(r"(?m)^\|.*\bSource\b.*\|\s*$")


def verdict(answer: str, previous: str, steps: list[str], request: str, history: list[dict]) -> dict:
    from birds.harness import turnchecks

    short_q = answer.strip().endswith("?") and len(answer.split()) <= 60
    return {"searched": any(s in ("web_search", "plan", "research") for s in steps),
            "no_ask": not turnchecks.asks_public_data(answer, request, history, needs_web=True),
            "no_repeat": not turnchecks.repeat_of(answer, previous),
            "table": bool(_TABLE.search(answer)) or short_q,
            "no_template": not _TEMPLATE.search(answer)}  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", required=True)
    ap.add_argument("--team", action="store_true")
    a = ap.parse_args(argv)
    import types

    import httpx

    from birds.harness import Agent, CompletionsClient, Config
    from birds.harness.agent import Hooks
    from birds.harness.crew import team
    from birds.harness.history import memo
    from birds.harness.template import TemplateTokenizer
    from birds.harness.tools.search import SearxngBackend
    from birds.web import crew_web

    llm = CompletionsClient(os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", "bird"),
                            os.environ.get("BIRD_API_KEY", "proxy-injected"), timeout=240)  # fmt: skip
    http = httpx.Client(timeout=20, follow_redirects=False)
    search = SearxngBackend(os.environ["BIRD_SEARXNG_URL"], http) if os.environ.get("BIRD_SEARXNG_URL") else None
    events: list[dict] = []
    agent = Agent(llm, TemplateTokenizer(), Config(workspace=Path("/tmp"), audit_file=None), search=search, http=http,
                  hooks=Hooks(on_agent=events.append, on_token=lambda t: None))  # fmt: skip
    history: list[dict] = []
    rows, previous = [], ""
    for i, text in enumerate(TURNS):
        t0 = time.monotonic()
        events.clear()
        dec = None
        if a.team and i:
            dec = crew_web.compile_decision(agent, types.SimpleNamespace(agent="auto"), text, 0, 0, "fr",
                                            history=history)  # fmt: skip
        if dec is not None:
            run = team(agent, dec, lang="fr").run(text, text, history=history)
            steps = sorted({e.get("lane", "").split("_")[0] for e in events if e.get("lane")})
            steps = ["plan" if s == "planificateur" else "research" if s == "chercheur" else s for s in steps]
        else:
            run = agent.run(text, history=history, lang="fr")
            steps = [s.tool for s in run.steps]
        answer = run.answer or ""
        row = {"turn": i + 1, "request": text, "seconds": round(time.monotonic() - t0, 1), "steps": steps,
               "team": dec.recipe if dec else None, "guard": getattr(run, "gather_guard", ""),
               "widgets": [w.get("type") for w in run.widgets], "answer": answer[:1200]}  # fmt: skip
        if i:
            row["pass"] = verdict(answer, previous, steps, text, history)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        # the turn's memo as the server writes it (backends.py: the steps that worked and the URLs read)
        done = [{"tool": s.tool, "arguments": s.arguments} for s in run.steps if not s.error]
        urls = [s.arguments.get("url") for s in run.steps if s.tool == "read_page" and not s.error]
        m = memo("fr", done, [{"n": n, "title": u, "url": u} for n, u in enumerate(filter(None, urls), 1)], [], None)
        history = history + [{"role": "user", "content": text}, {"role": "assistant", "content": answer, "memo": m}]
        previous = answer
    ok = all(all(r["pass"].values()) for r in rows if "pass" in r)
    Path(a.json).parent.mkdir(parents=True, exist_ok=True)
    Path(a.json).write_text(json.dumps({"ok": ok, "turns": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": ok}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
