"""Evaluate the model router on the whole trigger bench, against the regex parsers.

  # the real endpoint (vLLM), when it is up:
  .venv/bin/python -I scripts/router_eval.py --base-url https://…/v1 --model bird-s-4b [--mode model|hybrid]
  # plumbing only, with the scripted stand-in (no network):
  .venv/bin/python -I scripts/router_eval.py --fake

The API key is read from BIRD_API_KEY (never on the command line). Prints, per bench family, accuracy, precision
and recall of the router and of the parsers (``router.regex_decision``), then latency p50/p95, the invalid-JSON
rate and the fallback rate. ``--out`` writes every row (text, label, both decisions) as JSON lines for review.
A "yes" counts as found only with the right arguments where the bench names them (place, cities, query…).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import router_data as D  # noqa: E402

from birds.harness import router as R  # noqa: E402
from birds.harness.template import TemplateTokenizer  # noqa: E402


def _pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))], 3)


def sample(data: list[dict], per_class: int, seed: int = 0) -> list[dict]:
    """At most ``per_class`` items per (family, label), drawn with a fixed seed, in bench order."""
    import random

    rng, keep = random.Random(seed), set()
    groups: dict[tuple, list[int]] = {}
    for i, it in enumerate(data):
        groups.setdefault((it["family"], it["label"]), []).append(i)
    for idx in groups.values():
        keep.update(rng.sample(idx, min(per_class, len(idx))))
    return [it for i, it in enumerate(data) if i in keep]


def run(llm, tok, data, *, mode: str, structured: str, budget: float, lang_of, names=None) -> list[dict]:
    rows = []
    for i, it in enumerate(data):
        lang = lang_of(it["text"])
        base = R.regex_decision(it["text"], history=it["history"], lang=lang)
        if it.get("files"):
            # as in production (router.file_job_base): the job read against the files at hand leads the hints
            from birds.harness import intents

            hit = intents.file_job_hint(it["text"], lang, [it["files"]])
            if hit is not None and hit.args:
                base.modules = [R.Call("file_job", dict(hit.args)),
                                *(c for c in base.modules if c.tool != "office")][: R.catalog.MAX_MODULES]  # fmt: skip
        t0 = time.monotonic()
        d = R.decide(llm, tok, it["text"], history=it["history"], lang=lang, mode=mode, structured=structured,
                     budget=budget, base=base, names=names)  # fmt: skip
        wall = time.monotonic() - t0
        # hybrid is the same call, merged afterwards with the parsers: scored from this one call. ``plain`` is the
        # merge before own_words (every parser call of a family the model left out comes back), kept for comparison
        own = R.own_decision(it["text"], history=it["history"], lang=lang)
        h = d if d.source in ("fallback", "regex") or mode == "hybrid" else R.merge(d, base, own)
        p = d if d.source in ("fallback", "regex") or mode == "hybrid" else R.merge(d, base)
        jm, jb, jh, jp = D.judge(d, it), D.judge(base, it), D.judge(h, it), D.judge(p, it)
        rows.append({**{k: it[k] for k in ("family", "label", "text")}, "ok": jm["ok"], "pred": jm["pred"],
                     "regex_ok": jb["ok"], "regex_pred": jb["pred"],
                     "hybrid_ok": jh["ok"], "hybrid_pred": jh["pred"], "plain_ok": jp["ok"], "plain_pred": jp["pred"],
                     "source": d.source,
                     "fallback": d.meta.get("fallback"), "invalid": bool(d.meta.get("invalid")),
                     "seconds": d.meta.get("seconds", round(wall, 3)), "router": d.as_dict(),
                     "regex": base.as_dict(), "dropped": d.meta.get("dropped", []),
                     "vetoed": d.meta.get("vetoed", [])})  # fmt: skip
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(data)}", file=sys.stderr, flush=True)
    return rows


def run_canvas(llm, tok, *, structured: str, budget: float) -> dict:
    """``--canvas``: the router with a deliverable open (scripts/bench_canvas_followups.py, FOLLOWUPS + MODEL_ONLY):
    does its ``canvas`` (edit | new | none) match, and does it keep the team off an edit? Against the parsers'
    guess (``intents.edit_ask``). Numbers to note in docs/measures/."""
    import bench_canvas_followups as BC
    import bench_doc_followups as BD

    from birds.canvas import intents, turn
    from birds.harness.agent import detect_lang

    # the document follow-ups about a chart, a table or a named section (owner's report 30/11/2026): the router is
    # told what the conversation holds (turn.describe); its ``canvas`` must say « edit » for every insertion or edit
    held = {words: holds for words, _, _, holds, _ in BD.CASES}
    more = [(w, k, s, "none" if want == "none" else "edit") for w, k, s, _, want in BD.CASES]
    rows = []
    for words, kind, shown, want in BC.FOLLOWUPS + BC.MODEL_ONLY + more:
        lang = detect_lang(words)
        canvas = {"doc": BC.DOCS[kind], "version": 4}
        if (words, kind, shown, want) in more:
            from birds.canvas import inserts

            canvas = {"doc": BD.DOCS[kind], "version": 3,
                      "charts": [inserts.chart_part(BD.CHART)] if held.get(words) == BD.C else [],
                      "table": {"rows": BD.TABLE_ROWS} if held.get(words) == BD.T else None}  # fmt: skip
        hint = "edit" if intents.edit_ask(words, kind, shown=shown) else "none"
        t0 = time.monotonic()
        d = R.decide(llm, tok, words, lang=lang, mode="model", structured=structured, budget=budget,
                     artifact=turn.describe(canvas, lang), canvas_hint=hint)  # fmt: skip
        want_c = "none" if want == "team" else want
        rows.append({"text": words, "kind": kind, "want": want, "canvas": d.canvas, "hint": hint, "agent": d.agent,
                     "ok": d.canvas == want_c, "hint_ok": hint == want_c, "model_only": (words, kind, shown, want)
                     in BC.MODEL_ONLY, "team_on_edit": want == "edit" and d.agent == "on", "source": d.source,
                     "seconds": d.meta.get("seconds", round(time.monotonic() - t0, 3))})  # fmt: skip
    n = len(rows)
    only = [r for r in rows if r["model_only"]]
    out = {"n": n, "router_ok": sum(r["ok"] for r in rows), "parsers_ok": sum(r["hint_ok"] for r in rows),
           "model_only": [sum(r["ok"] for r in only), len(only)],
           "team_on_edit": sum(r["team_on_edit"] for r in rows),
           "fallback": sum(r["source"] == "fallback" for r in rows),
           "p50_s": _pct([r["seconds"] for r in rows], 0.5)}  # fmt: skip
    print(json.dumps(out, ensure_ascii=False))
    for r in rows:
        if not r["ok"]:
            print(f"  MISS want={r['want']:4} got={r['canvas'] or '-':4} [{r['kind']}] {r['text']}")
    return {"summary": out, "rows": rows}


def report(rows: list[dict]) -> dict:
    model = D.summarise(rows)
    regex = D.summarise([{**r, "ok": r["regex_ok"], "pred": r["regex_pred"]} for r in rows])
    hybrid = D.summarise([{**r, "ok": r["hybrid_ok"], "pred": r["hybrid_pred"]} for r in rows])
    plain = D.summarise([{**r, "ok": r.get("plain_ok", r["hybrid_ok"]), "pred": r.get("plain_pred", r["hybrid_pred"])}
                         for r in rows])  # fmt: skip
    fmt = lambda v: "  -  " if v is None else f"{v:.3f}"  # noqa: E731
    trio = lambda x: f"{fmt(x['accuracy'])} {fmt(x['precision'])} {fmt(x['recall'])}"  # noqa: E731
    print(f"{'family':14s} {'n':>4s}   {'router acc/prec/rec':>17s}   {'hybrid acc/prec/rec':>17s}   "
          f"{'plain merge':>17s}   {'regex acc/prec/rec':>17s}  wrong args")  # fmt: skip
    for fam in sorted(model):
        m = model[fam]
        print(f"{fam:14s} {m['n']:4d}   {trio(m)}   {trio(hybrid[fam])}   {trio(plain[fam])}   {trio(regex[fam])}  "
              f"{m['wrong_args']}")  # fmt: skip
    lat = [r["seconds"] for r in rows if r["seconds"] is not None and r["source"] != "regex"]
    out = {
        "items": len(rows),
        "router_accuracy": round(sum(r["ok"] for r in rows) / len(rows), 3),
        "hybrid_accuracy": round(sum(r["hybrid_ok"] for r in rows) / len(rows), 3),
        "plain_merge_accuracy": round(sum(r.get("plain_ok", r["hybrid_ok"]) for r in rows) / len(rows), 3),
        "regex_accuracy": round(sum(r["regex_ok"] for r in rows) / len(rows), 3),
        "latency_p50": _pct(lat, 0.5),
        "latency_p95": _pct(lat, 0.95),
        "invalid_json_rate": round(sum(r["invalid"] for r in rows) / len(rows), 3),
        "fallback_rate": round(sum(r["source"] == "fallback" for r in rows) / len(rows), 3),
        "vetoed": sum(bool(r["vetoed"]) for r in rows),
        "router_only_right": sum(r["ok"] and not r["regex_ok"] for r in rows),
        "regex_only_right": sum(r["regex_ok"] and not r["ok"] for r in rows),
        "families": {"router": model, "hybrid": hybrid, "plain_merge": plain, "regex": regex},
    }
    print(json.dumps({k: v for k, v in out.items() if k != "families"}))
    return out


class GroundingOracle:
    """The labelled decision on the grounding sets (scripts/bench_grounding.py), as the router would write it: office
    + the subject + research on a YES, office with no subject on a NO (it is still a deck or a document)."""

    def __init__(self):
        import bench_grounding as G

        self.yes = {q: (s, r) for q, s, r in G.GROUND_YES}

    def generate(self, prompt: str, max_tokens: int, stop, **kw) -> dict:
        m = D._MSG.search(prompt.rsplit("<|im_start|>user", 1)[-1])
        q = m.group("m").strip() if m else ""
        got = next((v for k, v in self.yes.items() if " ".join(k.split()) == q), None)
        kind = "slides" if re.search(r"pr[ée]sentation|ppt|powerpoint|deck|slides|expos", q, re.I) else "document"
        args = {"kind": kind}
        if got:
            args.update(subject=got[0], research=got[1])
        text = json.dumps({"modules": [{"tool": "office", "args": args}], "agent": "auto",
                           "needs_web": bool(got)}, ensure_ascii=False)  # fmt: skip
        if prompt.endswith(R.PREFIX) and text.startswith(R.PREFIX):
            text = text[len(R.PREFIX) :]
        return {"text": text, "prompt_tokens": len(prompt) // 4, "completion_tokens": len(text) // 4, "seconds": 0.0}


def run_grounding(llm, tok, *, structured: str, budget: float, lang_of) -> dict:
    """Research before writing (birds/harness/grounding.py): does the router name the subject of a deck or a document
    about something real, and research nothing on the user's own material? Scored apart from module accuracy."""
    import bench_grounding as G

    from birds.harness import crew_checks as cc
    from birds.harness import grounding

    rows = []
    for item in [(x, "yes") for x in G.GROUND_YES] + [((q, "", "none"), "no") for q in G.GROUND_NO]:
        (q, want, research), label = item
        d = R.decide(llm, tok, q, lang=lang_of(q), mode="model", structured=structured, budget=budget)
        c = d.get("office")
        subj = str((c.args if c else {}).get("subject") or "")
        res = str((c.args if c else {}).get("research") or "none")
        ch = grounding.decide(q, False, R.Plan(d))
        rows.append({"text": q, "label": label, "office": c is not None, "subject": subj, "research": res,
                     "needs_web": d.needs_web, "source": d.source, "looked_up": bool(ch.subject),
                     "subject_ok": (cc.fold(want) in cc.fold(subj) or cc.fold(subj) in cc.fold(want)) and bool(subj)
                     if label == "yes" else not subj,
                     "research_ok": res == research if label == "yes" else res == "none"})  # fmt: skip
    yes = [r for r in rows if r["label"] == "yes"]
    no = [r for r in rows if r["label"] == "no"]
    out = {"yes": len(yes), "no": len(no),
           "office": round(sum(r["office"] for r in rows) / len(rows), 3),
           "research_recall": round(sum(r["research"] != "none" for r in yes) / len(yes), 3),
           "research_exact": round(sum(r["research_ok"] for r in yes) / len(yes), 3),
           "subject_match": round(sum(r["subject_ok"] for r in yes) / len(yes), 3),
           "needs_web_recall": round(sum(r["needs_web"] for r in yes) / len(yes), 3),
           "looked_up_yes": sum(r["looked_up"] for r in yes),
           "false_lookups_no": sum(r["looked_up"] for r in no),
           "no_false_research": sum(r["research"] != "none" for r in no)}  # fmt: skip
    print(json.dumps(out, ensure_ascii=False))
    return {"summary": out, "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.environ.get("BIRD_BASE_URL", ""))
    ap.add_argument("--model", default=os.environ.get("BIRD_MODEL", "bird-s-4b"))
    ap.add_argument("--mode", choices=["model", "hybrid"], default="model")
    ap.add_argument(
        "--structured", default="auto", help="auto (probe once), none, or one of " + ", ".join(R.STRUCTURED_KINDS)
    )
    ap.add_argument("--budget", type=float, default=R.BUDGET_S, help="latency budget per call, seconds")
    ap.add_argument("--families", nargs="*", default=[])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument(
        "--per-class", type=int, default=0, help="at most N items per (family, yes/no), seeded: a capped live run"
    )
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--fake", action="store_true", help="scripted stand-in, no network (plumbing check)")
    ap.add_argument("--out", default="", help="JSON lines of every row")
    ap.add_argument("--without-family", default="", help="catalogue without this family's modules (a 'before' run)")
    ap.add_argument("--canvas", action="store_true", help="follow-ups on an open deliverable (the « canvas » field)")
    ap.add_argument("--recall", action="store_true", help="the personal recall's cases, its modules offered")
    ap.add_argument("--knowledge", action="store_true", help="the knowledge bases' cases, search_knowledge offered")
    ap.add_argument("--grounding", action="store_true", help="research before writing: subject / research labels")
    ap.add_argument("--file-job", action="store_true", help="the file jobs' cases, file_job offered (a file at hand)")
    ap.add_argument("--look-at-site", action="store_true", help="« inspire-toi de ce site »: look_at_site offered (35B)")
    a = ap.parse_args(argv)
    from birds.harness.agent import detect_lang

    pool = D.recall_items() if a.recall else D.items()  # --recall: the personal recall's cases (catalogue + recall)
    if a.knowledge:  # scripts/bench_knowledge.py: a turn that carries a base (catalogue + search_knowledge)
        pool = D.knowledge_items()
    if a.file_job:  # scripts/file_job_data.py: the bench phrases, the catalogue of a turn that holds a file
        pool = __import__("file_job_data").router_items()
    if a.look_at_site:  # scripts/look_at_site_data.py: the model that codes freely, look_at_site in its catalogue
        pool = __import__("look_at_site_data").router_items()
    data = [it for it in pool if not a.families or it["family"] in a.families]
    if a.per_class:
        data = sample(data, a.per_class, a.seed)
    data = data[: a.limit] if a.limit else data
    tok = TemplateTokenizer()
    if a.fake and a.grounding:
        llm, structured = GroundingOracle(), ""
    elif a.fake:
        llm, structured = D.Imitator(data), ""
    else:
        if not a.base_url:
            ap.error("--base-url (or BIRD_BASE_URL) is required, or --fake")
        from birds.harness.llm import CompletionsClient

        llm = CompletionsClient(a.base_url, a.model, os.environ.get("BIRD_API_KEY") or None, timeout=60.0)
        if a.structured == "auto":
            structured = R.structured_kind(llm, deadline=time.monotonic() + 30)
        else:
            structured = "" if a.structured == "none" else a.structured
        print(f"structured outputs: {structured or 'none (prompt + JSON repair)'}", file=sys.stderr)
    if a.grounding:
        got = run_grounding(llm, tok, structured=structured, budget=a.budget, lang_of=detect_lang)
        if a.out:
            Path(a.out).write_text(json.dumps(got, indent=1, ensure_ascii=False), encoding="utf-8")
        return 0
    if a.canvas:
        if a.fake:
            ap.error("--canvas needs the real endpoint")
        got = run_canvas(llm, tok, structured=structured, budget=a.budget)
        if a.out:
            Path(a.out).write_text(json.dumps(got, indent=1, ensure_ascii=False), encoding="utf-8")
        return 0
    from birds.harness import catalog

    names = None
    if a.recall:  # offered as the server does for a person with their own recall (router.available_names)
        names = {m.name for m in catalog.MODULES if m.available} | set(catalog.RECALL_MODULES)
    if a.knowledge:  # offered as the server does on a turn that carries a base (router.available_names)
        names = {m.name for m in catalog.MODULES if m.available} | set(catalog.KNOWLEDGE_MODULES)
    if a.file_job:
        names = __import__("file_job_data").names()
    if a.look_at_site:
        names = __import__("look_at_site_data").names()
    if a.without_family:
        names ={m.name for m in catalog.MODULES if m.available and m.family != a.without_family}
    rows = run(llm, tok, data, mode=a.mode, structured=structured, budget=a.budget, lang_of=detect_lang, names=names)
    out = report(rows)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        Path(a.out).with_suffix(".summary.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
