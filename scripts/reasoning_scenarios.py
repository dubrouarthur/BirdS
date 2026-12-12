"""Reasoning scenarios: does a draft that stops too early still reach the user?

  .venv/bin/python scripts/reasoning_scenarios.py                         # offline, this checkout (the fixed set)
  .venv/bin/python scripts/reasoning_scenarios.py --root <old checkout>   # the same set on another harness (before)
  .venv/bin/python scripts/reasoning_scenarios.py --base-url URL --model NAME [--api-key K]   # the real endpoint

Offline, the model is simulated from ``reasoning_data``: each scenario scripts a first draft with a known flaw (a
part of the request left out, an answer cut by the length limit, a give-up after one weak search, a wrong
calculation, an edit that does half the ask, a second document made for an edit, a thin or cut slide) and what the
model writes when it is sent back; the verdicts of its short self-check calls are scripted too. What is measured is
the HARNESS: with the same model behaviour, is the answer delivered complete? It says nothing of how often the real
model has the flaw, nor of how well its own self-check sees it: that is the live run (same scenarios, same ``must``
patterns, chat family only), to be recorded when the endpoint answers.

One JSON line per scenario, then a summary by family; ``--out`` writes them. Exit code 1 when a scenario fails
(offline, this checkout: tests/test_reasoning_scenarios.py keeps the set green).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
OK = '{"verdict":"ok","issues":[],"action":"rewrite"}'
LEVEL_MARKS = ("combien Bird réfléchit", "how long Bird thinks")
CRITIC_MARKS = ("Tu relis le brouillon", "You re-read Bird's draft")
EDIT_MARKS = ("Tu vérifies une modification", "You check a change Bird has just made")


def _score(sc: dict, text: str) -> tuple[bool, list[str]]:
    miss = [p for p in sc.get("must", []) if not re.search(p, text, re.M | re.I)]
    miss += ["NOT " + p for p in sc.get("must_not", []) if re.search(p, text, re.M | re.I)]
    return not miss, miss


def make_sim(fake_client):
    """The simulated model, built on the harness's own ``FakeClient`` (of the checkout under test)."""

    class Sim(fake_client):
        router_structured = "structured_outputs"
        url = "sim://bird"

        def __init__(self, sc: dict):
            super().__init__([])
            self.sc, self.n, self.lock = sc, 0, threading.Lock()
            self.critic, self.edit = list(sc.get("critic", [])), list(sc.get("edit", []))
            self.selfchecks = self.editchecks = 0

        def generate(self, prompt, max_tokens, stop, **kw):
            with self.lock:
                if any(m in prompt for m in LEVEL_MARKS):
                    return {"text": json.dumps({"level": self.sc.get("level", "hirondelle")}), "completion_tokens": 6}
                if any(m in prompt for m in CRITIC_MARKS):
                    self.selfchecks += 1
                    return {"text": self.critic.pop(0) if self.critic else OK, "completion_tokens": 30}
                if any(m in prompt for m in EDIT_MARKS):
                    self.editchecks += 1
                    return {"text": self.edit.pop(0) if self.edit else OK, "completion_tokens": 30}
                if self.sc.get("ladder") and ("planificateur de recherche de Bird" in prompt
                                              or "Bird's search planner" in prompt):  # fmt: skip
                    return {"text": self.sc["ladder"], "completion_tokens": 20}  # the model's own choice of rungs
                if max_tokens <= 320:  # the router and the other short deciders: unusable, their fallbacks decide
                    return {"text": "", "completion_tokens": 0}
                i, gens = self.n, self.sc.get("gens", [])
                self.n += 1
                raw = gens[i] if i < len(gens) else ""
                tail = prompt[prompt.rfind("<|im_start|>assistant") :]
                if isinstance(raw, tuple):
                    raw = raw[1] if "</think>" in tail else f"{raw[0]}</think>{raw[1]}"
                self.outputs = [raw]
            out = super().generate(prompt, max_tokens, stop, **kw)
            return {**out, "finish_reason": "length"} if i in self.sc.get("cut", []) else out

    return Sim


class Search:
    name, label = "sim", "Simulated search"

    def __init__(self, table: dict):
        self.table, self.queries = table, []

    def search(self, query, n=5, lang=None, **_):
        self.queries.append(query)
        key = next((k for k in self.table if k and k.lower() in query.lower()), "")
        return [dict(r) for r in self.table.get(key, [])][:n]


def run_chat(sc: dict, llm=None, tok=None) -> dict:
    from birds.harness import Agent, Config, FakeClient
    from birds.harness.template import TemplateTokenizer

    live = llm is not None
    sim = llm if live else make_sim(FakeClient)(sc)
    search = Search(sc["search"]) if sc.get("search") and not live else None
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Config(workspace=Path(tmp), audit_file=None, **({} if live or search else {"search_default": "none"}))
        agent = Agent(sim, tok or TemplateTokenizer(), cfg, confirm=lambda *_: False,
                      **({"search": search} if search else {}))  # fmt: skip
        t0 = time.monotonic()
        run = agent.run(sc["user"], history=sc.get("history") or None, lang=sc["lang"], reflexion="auto")
        secs = time.monotonic() - t0
    answer = run.answer or ""
    good, miss = _score(sc, answer)
    rx = getattr(run, "reflexion", None) or {}
    gens = [u for u in run.usage if u.get("kind") not in ("router", "reflexion", "selfcheck")]
    row = {"id": sc["id"], "family": sc["family"], "ok": good, "missing": miss, "stop": run.stop_reason,
           "level": rx.get("level"), "generations": len(gens) if live else sim.n,
           "selfchecks": sum(u.get("kind") == "selfcheck" for u in run.usage) if live else sim.selfchecks,
           "sent_back": (rx.get("critic") or {}).get("rounds", 0), "continued": rx.get("continued", 0),
           "think_chars": rx.get("think_chars", 0), "seconds": round(secs, 2)}  # fmt: skip
    if live:
        row["answer"] = answer[:500]
    else:
        if sc.get("stop") and run.stop_reason != sc["stop"]:
            row["ok"], row["missing"] = False, miss + [f"stop_reason {run.stop_reason} != {sc['stop']}"]
        if sc.get("max_gens") and sim.n > sc["max_gens"]:
            row["ok"], row["missing"] = False, row["missing"] + [f"{sim.n} generations > {sc['max_gens']}"]
        if sc.get("min_searches") and (search is None or len(search.queries) < sc["min_searches"]):
            row["ok"] = False
            row["missing"] = row["missing"] + [f"{len(search.queries) if search else 0} searches < {sc['min_searches']}"]
        if sc.get("no_selfcheck") and sim.selfchecks:
            row["ok"], row["missing"] = False, row["missing"] + ["a self-check call on small talk"]
    return row


@patch.dict(os.environ, {"BIRD_CANVAS_PROGRESSIVE": "0"})
def run_canvas(sc: dict) -> dict:
    from fastapi.testclient import TestClient

    from birds.canvas import dsl, images
    from birds.harness import FakeClient
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_web import _Tok, post_chat, settings

    kind, text = sc["base"]
    base = dsl.parse(text, kind, sc["lang"])
    sim = make_sim(FakeClient)(sc)
    orig = sim.generate

    def generate(prompt, max_tokens, stop, **kw):
        # the test tokenizer renders JSON: the open reasoning block is read from its « think » flag
        raw = sim.sc["gens"][sim.n] if sim.n < len(sim.sc["gens"]) else ""
        if isinstance(raw, tuple) and max_tokens > 320 and not any(
                m in prompt for m in LEVEL_MARKS + CRITIC_MARKS + EDIT_MARKS):  # fmt: skip
            sim.sc = {
                **sim.sc,
                "gens": [
                    g if j != sim.n else (f"{g[0]}</think>{g[1]}" if '"think": true' in prompt[:20] else g[1])
                    for j, g in enumerate(sim.sc["gens"])
                ],
            }
        return orig(prompt, max_tokens, stop, **kw)

    sim.generate = generate
    app = create_app(settings(), server_backend=HarnessBackend(sim, _Tok(), kind="completions", model="bird-sim"))
    # Keep every provider offline for this scenario only, even when the turn fails.
    with patch.object(images, "search_web", return_value=None), TestClient(app) as client:
        events = post_chat(client, {"messages": [{"role": "user", "content": sc["user"]}], "reflexion": "auto",
                                    "lang": sc["lang"],
                                    "canvas": {"aid": "a0123456789ab", "version": 2, "doc": base}})  # fmt: skip
    answer = next((e for e in events if e["type"] == "answer"), {})
    final = [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]
    ref = final[-1] if final else (answer.get("canvas") or {})
    doc = ref.get("doc") or {}
    good, miss = _score(sc, json.dumps(doc, ensure_ascii=False))
    if sc.get("same_aid") and ref.get("aid") != "a0123456789ab":
        good, miss = False, miss + [f"another deliverable was made (aid {ref.get('aid')})"]
    if sc.get("blocks") and len(doc.get("blocks") or []) != sc["blocks"]:
        good, miss = False, miss + [f"{len(doc.get('blocks') or [])} blocks != {sc['blocks']}"]
    if sc.get("max_gens") and sim.n > sc["max_gens"]:
        good, miss = False, miss + [f"{sim.n} generations > {sc['max_gens']}"]
    return {"id": sc["id"], "family": sc["family"], "ok": good, "missing": miss, "generations": sim.n,
            "selfchecks": sim.editchecks, "version": ref.get("version")}  # fmt: skip


def run_pipeline(sc: dict) -> dict:
    import reasoning_data as D

    from birds.canvas import progressive as pg

    class Tok:
        def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False, **kw):
            return "\n".join(m["content"] for m in messages)

    class PipeSim:
        def __init__(self):
            self.lock, self.writes, self.reviews, self.cut_done = threading.Lock(), 0, 0, False

        def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
            if "[Plan]" in prompt:
                return {"text": json.dumps(D.DECK_PLAN, ensure_ascii=False), "completion_tokens": 300}
            if "[Relecture]" in prompt or "[Review]" in prompt:
                with self.lock:
                    self.reviews += 1
                return {"text": json.dumps(sc.get("review") or {}, ensure_ascii=False), "completion_tokens": 40}
            m = re.search(r"(?:diapositive|section) (\d+) sur \d+ : « (.+?) »", prompt)
            title = m.group(2) if m else "Diapositive"
            points = D.SLIDE_BODY.get(title, ["Un point"])
            redo = "Défaut à corriger" in prompt
            with self.lock:
                self.writes += 1
                cut = sc.get("cut_slide") == title and not self.cut_done
                self.cut_done = self.cut_done or cut
            if sc.get("thin") == title and not redo:
                points = points[1:2]
            body = f"# {title}\n" + "".join(f"- {p}\n" for p in points)
            if cut:
                return {"text": body[: len(f"# {title}\n- {points[0]}\n- {points[1][:8]}")], "completion_tokens": 20,
                        "finish_reason": "length"}  # fmt: skip
            return {"text": body, "completion_tokens": 60}

    sim = PipeSim()
    env = pg.Env(llm=sim, tok=Tok(), lang=sc["lang"], words=sc["user"], kind=sc["kind"], aid="a0123456789ab",
                 emit=lambda e: None, finder=lambda *a: None, tool=None, level="faucon", structured="")  # fmt: skip
    res = pg.Pipeline(env).run()
    doc = res.doc or {}
    good, miss = _score(sc, json.dumps(doc, ensure_ascii=False))
    if sc.get("max_writes") and sim.writes > sc["max_writes"]:
        good, miss = False, miss + [f"{sim.writes} writes > {sc['max_writes']}"]
    return {"id": sc["id"], "family": sc["family"], "ok": good, "missing": miss, "generations": sim.writes + 1,
            "selfchecks": sim.reviews, "blocks": len(doc.get("blocks") or [])}  # fmt: skip


def run_all(only: set[str] | None = None, live=None) -> list[dict]:
    import reasoning_data as D

    rows = []
    for sc in D.CHAT:
        if not only or sc["id"] in only:
            rows.append(run_chat(sc, *(live or ())))
    if live is None:
        for sc in D.CANVAS:
            if not only or sc["id"] in only:
                rows.append(run_canvas(sc))
        for sc in D.PIPELINE:
            if not only or sc["id"] in only:
                rows.append(run_pipeline(sc))
    return rows


def summarize(rows: list[dict]) -> dict:
    fam: dict[str, list[int]] = {}
    for r in rows:
        got = fam.setdefault(r["family"], [0, 0])
        got[0] += bool(r["ok"])
        got[1] += 1
    return {"passed": sum(bool(r["ok"]) for r in rows), "n": len(rows),
            "by_family": {k: f"{a}/{b}" for k, (a, b) in fam.items()},
            "generations": sum(r.get("generations", 0) for r in rows),
            "selfchecks": sum(r.get("selfchecks", 0) for r in rows)}  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(HERE.parent), help="checkout whose harness runs the scenarios")
    ap.add_argument("--only", default="", help="comma-separated scenario ids")
    ap.add_argument("--base-url", default="", help="run the chat scenarios on a real endpoint")
    ap.add_argument("--model", default="")
    ap.add_argument("--api-key", default=None)
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    sys.path.insert(0, str(root))  # the harness under test, imported first
    sys.path.insert(1, str(HERE))  # the scenarios of this checkout
    import birds

    assert Path(birds.__file__).resolve().is_relative_to(root), birds.__file__
    import logging

    logging.disable(logging.CRITICAL)
    live = None
    if a.base_url:
        from birds.harness.llm import CompletionsClient
        from birds.harness.template import TemplateTokenizer

        live = (CompletionsClient(a.base_url, a.model, api_key=a.api_key or "proxy-injected", timeout=240.0),
                TemplateTokenizer())  # fmt: skip
    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()):  # the harness's audit lines (stdout when no audit file is set)
        rows = run_all({x for x in a.only.split(",") if x} or None, live)
    for r in rows:
        print(json.dumps(r, ensure_ascii=False), flush=True)
    summary = {"root": str(root), "mode": "live" if live else "offline", **summarize(rows)}
    print(json.dumps({"summary": summary}, ensure_ascii=False))
    if a.out:
        Path(a.out).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1) + "\n")
    return 0 if live or summary["passed"] == summary["n"] else 1


if __name__ == "__main__":
    sys.exit(main())
