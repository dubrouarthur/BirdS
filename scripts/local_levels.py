"""Bird local: the table of Mode Réflexion levels against the model server's context and speed (birds/harness/capacity.py).

  .venv/bin/python scripts/local_levels.py                  # the table and the thresholds (no model needed)
  .venv/bin/python scripts/local_levels.py --measure-prompt # also re-measure PROMPT_TOKENS (a few minutes)
  .venv/bin/python scripts/local_levels.py --tokenizer PATH/tokenizer.json
  .venv/bin/python scripts/local_levels.py --simulate       # before / after on simulated 4 k, 8 k, 16 k servers

``--measure-prompt`` renders, with the harness and a scripted model (no endpoint), the first prompt of a turn for
every phrase of the trigger bench and of the reflexion cases, and counts its tokens with Bird's tokenizer (the
``tokenizers`` package and a local tokenizer.json; else characters / 3.5, said so). capacity.PROMPT_TOKENS is the
95th percentile, rounded up to the hundred: change it there when this measure moves.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import statistics
import sys
import threading
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(1, str(HERE))

CONTEXTS = (4096, 8192, 12288, 16384, 32768, 131072)
SPEEDS = (None, 12, 22, 30, 50)


def find_tokenizer() -> Path | None:
    hub = Path.home() / ".cache" / "huggingface" / "hub"
    for repo in ("models--adubrou--Bird-S-4B", "models--adubrou--Bird-S-4B-FP8"):
        for p in sorted((hub / repo / "snapshots").glob("*/tokenizer.json")):
            return p
    return None


def phrases() -> list[str]:
    import router_data as rd
    import trigger_bench as tb

    out: list[str] = []
    for name in dir(tb):
        v = getattr(tb, name)
        if name.isupper() and isinstance(v, list):
            for x in v:
                t = (
                    x
                    if isinstance(x, str)
                    else (x[0] if isinstance(x, tuple | list) and x and isinstance(x[0], str) else None)
                )
                if t:
                    out.append(t)
    return out + [x[0] for x in rd.REFLEXION_LEVELS] + [x[1] for x in rd.REFLEXION_CALC]


def measure_prompt(tokenizer: Path | None, limit: int = 0) -> dict:
    from birds.harness.llm import FakeClient
    from birds.web.backends import ChatRequest, HarnessBackend, RunContext
    from birds.web.server import harness_config
    from birds.web.settings import Settings

    count = (lambda p: math.ceil(len(p) / 3.5)) if tokenizer is None else None
    if tokenizer is not None:
        from tokenizers import Tokenizer

        tk = Tokenizer.from_file(str(tokenizer))
        count = lambda p: len(tk.encode(p).ids)  # noqa: E731
    s = Settings.from_env()
    cfg = harness_config(s)
    sizes = []
    todo = phrases()[: limit or None]
    for msg in todo:
        llm = FakeClient(["Réponse."] * 3)
        b = HarnessBackend(llm, kind="completions", model="bird", config=cfg)
        ctx = RunContext(lambda e: None, threading.Event(), lambda p: "x", time.monotonic() + 30, 1_000_000)
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                b.run(
                    ChatRequest([{"role": "user", "content": msg}], False, "fr", reflexion="colibri", agent="off"), ctx
                )
            except Exception:  # noqa: BLE001 - a phrase whose tool fails offline still has its first prompt
                pass
        first = next((p for p in llm.prompts if p and p != "<chat>"), None)
        if first:
            sizes.append(count(first))
    sizes.sort()
    return {"n": len(sizes), "p50": statistics.median(sizes), "p95": sizes[int(len(sizes) * 0.95)], "max": sizes[-1],
            "tokenizer": "bird" if tokenizer else "chars/3.5"}  # fmt: skip


def table(max_tokens: int, max_seconds: float) -> dict:
    from birds.harness import capacity as C

    rows = [{"level": r.key, "context": r.context, "output": r.output,
             "min_speed": round(r.output / max_seconds, 1)} for r in C.needs(max_tokens)]  # fmt: skip
    team_ctx, team_speed = C.team_need()
    grid = {}
    for ctx in CONTEXTS:
        for sp in SPEEDS:
            f = C.fit(ctx, sp, max_tokens=max_tokens, max_seconds=max_seconds)
            grid[f"{ctx}@{sp or '?'}"] = {"levels": list(f.levels), "agent": f.agent}
    return {"prompt_tokens": C.PROMPT_TOKENS, "tool_result_tokens": C.tool_result_tokens(), "max_tokens": max_tokens,
            "max_seconds": max_seconds, "levels": rows, "team": {"context": team_ctx, "min_speed": team_speed},
            "grid": grid}  # fmt: skip


def simulate(contexts=(4096, 8192, 16384), choices=("auto", "chouette", "albatros"), speed: float = 50.0) -> dict:
    """Before / after on a simulated model server that holds ``context`` tokens: every phrase of REFLEXION_LEVELS and
    REFLEXION_CALC, one turn each, through the harness. « before »: the level as sent (what Bird local did until now);
    « after »: the server's policy (capacity.within, « Auto » restricted). A generation overflows when its prompt
    (characters / 3.8, measured on Bird's prompts) plus the max_tokens asked passes the context: the engine refuses
    it and llm.py asks again for less, so the reasoning budget the level promised is cut short."""
    import router_data as rd

    from birds.harness import Agent, Config, FakeClient
    from birds.harness import capacity as C
    from birds.harness import reflexion as R
    from birds.harness.template import TemplateTokenizer
    from birds.web.settings import Settings

    s = Settings.from_env()
    texts = [x[0] for x in rd.REFLEXION_LEVELS] + [x[1] for x in rd.REFLEXION_CALC]

    class Server(FakeClient):
        router_structured = "structured_outputs"
        url = "http://127.0.0.1:8000/v1/completions"

        def __init__(self, context):
            super().__init__([])
            self.context, self.gens, self.over, self.levels = context, 0, 0, []

        def generate(self, prompt, max_tokens, stop, **kw):
            if "combien Bird réfléchit" in prompt or "how long Bird thinks" in prompt:
                enum = (((kw.get("extra") or {}).get("structured_outputs") or {}).get("json") or {})
                allowed = enum.get("properties", {}).get("level", {}).get("enum") or list(R.AUTO_LEVELS)
                want = R.hint_level(prompt.rsplit("Message", 1)[-1])  # the model's likely pick, for the simulation
                got = want if want in allowed else allowed[-1]
                return {"text": R.decision_json(got), "prompt_tokens": 300, "completion_tokens": 6, "seconds": 0.1}
            if "Indices" in prompt or "Hints" in prompt:
                return {"text": '{"modules":[],"agent":"off","needs_web":false}', "prompt_tokens": 800,
                        "completion_tokens": 12, "seconds": 0.1}  # fmt: skip
            self.gens += 1
            if len(prompt) / 3.8 + max_tokens > self.context:
                self.over += 1
            self.outputs = ["Réponse."]
            return super().generate(prompt, max_tokens, stop, **kw)

    from birds.harness.history import window

    long_answer = ("Voici une réponse détaillée, point par point, avec les chiffres et les sources. " * 80)[:5400]
    EARLIER = [{"role": "user", "content": "Explique-moi le budget de l'association."},  # noqa: N806
               {"role": "assistant", "content": long_answer},
               {"role": "user", "content": "Et pour l'an prochain ?"},
               {"role": "assistant", "content": long_answer}]  # fmt: skip
    out = {}
    tok = TemplateTokenizer()
    for ctx in contexts:
        f = C.fit(ctx, speed, max_tokens=s.max_tokens, max_seconds=s.max_seconds)
        for choice in choices:
            for arm in ("before", "after"):
                llm = Server(ctx)
                levels: list[str] = []
                for k, text in enumerate(texts):
                    cfg = Config(workspace=Path("/tmp"), audit_file=None, max_tokens=s.max_tokens,
                                 reflexion_levels=f.levels if arm == "after" else None)  # fmt: skip
                    want = C.within(choice, f.levels) if arm == "after" else choice
                    # every other turn is a follow-up: two earlier exchanges whose answers ran to max_tokens, through
                    # the history window the server sends (Settings' budget before, the context's after)
                    history = None
                    if k % 2:
                        hist_budget = C.history_budget(f, want, max_tokens=s.max_tokens, history_tokens=s.history_tokens,
                                                       msg_cap_tokens=s.history_msg_tokens) if arm == "after" else None  # fmt: skip
                        budget, cap = hist_budget or (s.history_tokens, s.history_msg_tokens)
                        history, _, _ = window(EARLIER, budget, msg_cap_tokens=cap)
                    with contextlib.redirect_stdout(io.StringIO()):
                        run = Agent(llm, tok, cfg).run(text, reflexion=want, history=history)
                    levels.append((run.reflexion or {}).get("level", "?"))
                out[f"{ctx}/{choice}/{arm}"] = {"turns": len(texts), "generations": llm.gens, "overflow": llm.over,
                                                "levels": dict(sorted(Counter(levels).items()))}  # fmt: skip
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--measure-prompt", action="store_true")
    ap.add_argument("--tokenizer", default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--simulate", action="store_true", help="before / after on simulated 4 k, 8 k, 16 k servers")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    from birds.web.settings import Settings

    s = Settings.from_env()
    out = table(s.max_tokens, s.max_seconds)
    if a.measure_prompt:
        tok = Path(a.tokenizer) if a.tokenizer else find_tokenizer()
        out["prompt_measure"] = measure_prompt(tok, a.limit)
    if a.simulate:
        out["simulation"] = simulate()
    text = json.dumps(out, ensure_ascii=False, indent=1)
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
