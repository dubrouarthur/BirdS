"""History compaction on a fixed long-conversation set: tokens sent and facts still in the context, before / after.

The set (evals/compaction/long_chats.json): 8 conversations (5 FR, 3 EN) of 13 turns, where the person states facts
in the first two turns (a budget, an allergy, a name, a date; not always in the first sentence) and 11 ordinary turns
follow; each conversation ends on probes that need one of those facts (16 probes).

Arms, for each history budget (6 000 tokens: the hosted default; 2 000: a small Bird local context):

  full        every turn sent whole (no window): the tokens a « send everything » client would cost
  extractive  history.window as before (the note keeps the first sentences of each dropped turn, files, sources)
  facts       history.window + the facts the model kept from the dropped turns (birds/harness/compaction.py),
              checked in code; offline from a recorded file (--facts), live from the endpoint (--live)

Scored in code: tokens of history sent (estimate, history.tokens) and whether each probe's expected value is in
what the model receives (note + kept messages). With --live, each probe is also asked to the model and its answer
is scored on the expected value (correctness).

  .venv/bin/python scripts/compaction_eval.py                       # offline: full, extractive
  BIRD_BASE_URL=… BIRD_API_KEY=… .venv/bin/python scripts/compaction_eval.py --live --record out.json
  .venv/bin/python scripts/compaction_eval.py --facts out.json      # replays recorded facts offline

The API key is read from the environment and never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.harness import compaction  # noqa: E402
from birds.harness import history as H  # noqa: E402
from birds.sources.identity import DEFAULT_SYSTEM  # noqa: E402

SET = ROOT / "evals" / "compaction" / "long_chats.json"
BUDGETS = (6000, 2000)


def norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def messages(case: dict) -> list[dict]:
    out = []
    for t in case["turns"]:
        out += [{"role": "user", "content": t["user"]}, {"role": "assistant", "content": t["assistant"]}]
    return out


def found(text: str, expect: list[str]) -> bool:
    t = norm(text)
    return any(norm(e) in t for e in expect)


def misses(case: dict, r: dict) -> list[str]:
    return [p["q"] for p, ok in zip(case["probes"], r["probes"], strict=True) if not ok]


def arm(case: dict, budget: int, facts_for=None) -> dict:
    msgs = messages(case)
    kept, note, st = H.window(msgs, budget, lang=case["lang"], facts_for=facts_for)
    ctx = note + "\n" + "\n".join(m["content"] for m in kept)
    return {"tokens": st["history_tokens_est"] + (H.tokens(note) if note else 0), "note": note, "kept": kept,
            "stats": st, "probes": [found(ctx, p["expect"]) for p in case["probes"]]}  # fmt: skip


def full(case: dict) -> dict:
    msgs = messages(case)
    ctx = "\n".join(m["content"] for m in msgs)
    return {"tokens": sum(H.tokens(m["content"]) for m in msgs), "probes": [found(ctx, p["expect"]) for p in
                                                                            case["probes"]]}  # fmt: skip


def live_client():
    from birds.harness import models
    from birds.harness.llm import CompletionsClient
    from birds.harness.template import TemplateTokenizer

    url = os.environ.get("BIRD_BASE_URL")
    if not url:
        sys.exit("--live needs BIRD_BASE_URL (and BIRD_API_KEY when the endpoint asks for one)")
    m = models.spec(os.environ.get("BIRD_SERVED_MODEL") or "bird-35b")  # the model's own template and profile
    llm = CompletionsClient(url, os.environ.get("BIRD_MODEL", "bird"), api_key=os.environ.get("BIRD_API_KEY"),
                            timeout=120.0)  # fmt: skip
    return llm, models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m))


def ask(llm, tok, system: str, kept: list[dict], question: str) -> str:
    from birds.render import prompt as render_prompt

    msgs = [{"role": "system", "content": system}, *kept, {"role": "user", "content": question}]
    out = llm.generate(render_prompt(tok, msgs, [], False), 200, ["<|im_end|>"], extra={"temperature": 0})
    return out.get("text") or ""


def blocks_facts(cid: str, budget: int, llm, tok, recorded: dict | None, record: dict):
    """history.window's ``facts_for`` for one conversation: recorded facts (offline replay) or the live model's."""

    def run(blocks: list[dict], lang: str) -> list[list[dict]]:
        out = []
        for b in blocks:
            k = f"{cid}@{budget}#{b['first']}-{b['first'] + len(b['turns']) - 1}"
            if recorded is not None:
                given = recorded["facts"].get(k, [])
                kept = compaction.check({"facts": given}, b["turns"], b["first"])
                for f in given:
                    if f not in kept:
                        print(f"  rejected by the checks ({k}): {f['fact']}")
                out.append(kept)
                continue
            got = compaction.propose(llm, tok, b["turns"], first=b["first"], lang=lang)
            record["facts"][k] = got["facts"]
            record.setdefault("calls", []).append({"block": k, "source": got["source"], **(got.get("usage") or {}),
                                                   **({"reason": got["reason"]} if "reason" in got else {})})  # fmt: skip
            out.append(got["facts"])
        return out

    return run


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="facts and answers from the live endpoint")
    ap.add_argument("--record", help="with --live: write the facts and answers here")
    ap.add_argument("--facts", help="replay facts recorded by --live --record (offline)")
    ap.add_argument("--verbose", action="store_true", help="the probes whose fact is not in the context")
    args = ap.parse_args()
    cases = json.loads(SET.read_text(encoding="utf-8"))["cases"]
    recorded = json.loads(Path(args.facts).read_text(encoding="utf-8")) if args.facts else None
    llm = tok = None
    if args.live:
        llm, tok = live_client()
    record: dict = {"facts": {}, "answers": {}}

    n_probes = sum(len(c["probes"]) for c in cases)
    f_tok = sum(full(c)["tokens"] for c in cases)
    print(f"{len(cases)} conversations, {n_probes} probes; full history: {f_tok} tokens (estimate)")
    for budget in BUDGETS:
        rows = {"extractive": [0, 0, 0, 0]}
        if llm is not None or recorded is not None:
            rows["facts"] = [0, 0, 0, 0]
        for c in cases:
            got = {"extractive": arm(c, budget)}
            if "facts" in rows:
                got["facts"] = arm(c, budget, facts_for=blocks_facts(c["id"], budget, llm, tok, recorded, record))
            for name, r in got.items():
                row = rows[name]
                row[0] += r["tokens"]
                row[1] += sum(r["probes"])
                row[3] += r["stats"]["dropped_turns"]
                if name == "facts" and args.verbose:
                    for q in misses(c, r):
                        print(f"  not in context ({c['id']}@{budget}): {q}")
                if llm is not None:
                    system = DEFAULT_SYSTEM[c["lang"]] + ("\n\n" + r["note"] if r["note"] else "")
                    for p in c["probes"]:
                        a = ask(llm, tok, system, r["kept"], p["q"])
                        record["answers"].setdefault(f"{name}@{budget}", []).append({"id": c["id"], "q": p["q"],
                                                                                     "answer": a})  # fmt: skip
                        row[2] += found(a, p["expect"])
        print(f"\nbudget {budget} tokens")
        print(f"  {'arm':<11} {'tokens sent':>11} {'vs full':>8} {'facts in context':>17} {'answers right':>14}")
        for name, (tk, hit, right, dropped) in rows.items():
            ans = f"{right}/{n_probes}" if llm is not None else "–"
            print(f"  {name:<11} {tk:>11} {tk / f_tok:>7.0%} {hit:>8}/{n_probes:<8} {ans:>14}   "
                  f"({dropped} turns dropped)")  # fmt: skip
    calls = [c for c in record.get("calls", []) if c["source"] == "model"]
    if calls:
        secs = sorted(float(c.get("seconds") or 0) for c in calls)
        print(f"\nfacts calls: {len(calls)} made, {len(record['calls']) - len(calls)} failed; "
              f"seconds p50 {secs[len(secs) // 2]:.1f}, max {secs[-1]:.1f}; "
              f"tokens in/out per call {sum(c.get('prompt_tokens') or 0 for c in calls) // len(calls)}/"
              f"{sum(c.get('completion_tokens') or 0 for c in calls) // len(calls)}")  # fmt: skip
    if args.record and args.live:
        Path(args.record).write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
