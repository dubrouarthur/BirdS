"""Live measure of « research before writing » (birds/harness/grounding.py) on the real model and the real tools.

Runs the grounding sets (scripts/bench_grounding.py) through the web app's real dispatch (canvas wording and the
« powerpoint / ppt / doc » wording go where the app sends them), at the reasoning levels given, and records per ask:
whether the subject was researched (the ``plan`` event's research step, the steps of the trained path), the entity
card's QID, the sources, what the check removed, whether a file was delivered, the time to the first slide and in
all, and the claims_score of the delivered file (scripts/claims_score.py: unsupported years, quotes, figures, names).

    BIRD_BASE_URL=… BIRD_MODEL=… .venv/bin/python scripts/grounding_eval.py --levels colibri,hirondelle,faucon \\
        --label after --out docs/measures/research-before-writing-2026-12-02-after.json
    .venv/bin/python scripts/grounding_eval.py --recount docs/measures/research-before-writing-…-after.json

Without BIRD_BASE_URL it refuses to run (it measures the real model); --recount needs no endpoint.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bench_grounding as G  # noqa: E402
import claims_score as CS  # noqa: E402
from progressive_eval import app_post, http_post  # noqa: E402


def run_one(post, ask: str, label: str, level: str, expect: str) -> dict:
    t0 = time.monotonic()
    first = None
    research, steps, final, answer, corpus = None, [], None, {}, []

    def card_text(w: dict) -> None:  # what the sheet was built from: the claims_score's evidence
        corpus.append(" ".join([str(w.get("description") or ""), str(w.get("extract") or "")] + [
            f"{f.get('value', '')} {f.get('date', '')}" for f in w.get("facts") or [] if isinstance(f, dict)]))
    for ev, at in post({"messages": [{"role": "user", "content": ask}], "reflexion": level, "lang": "fr"}):
        kind = ev.get("type")
        if kind == "plan":
            research = next((i for i in ev.get("items") or [] if i.get("kind") == "research"), research)
        elif kind == "canvas_research" and isinstance(ev.get("widget"), dict):
            card_text(ev["widget"])
        elif kind == "step" and ev.get("status") != "running":
            w = (ev.get("info") or {}).get("widget") or {}
            if isinstance(w, dict) and w.get("type") == "entity":
                card_text(w)
            steps.append({"tool": ev.get("tool"), "qid": w.get("qid") if isinstance(w, dict) else None})
        elif kind == "canvas" and ev.get("phase") == "stream" and first is None and any(
                b.get("parts") for b in (ev.get("doc") or {}).get("blocks") or []):  # fmt: skip
            first = at - t0
        elif kind == "canvas" and ev.get("phase") == "final":
            final = ev.get("doc")
        elif kind == "answer":
            answer = ev
    doc = final or ((answer.get("canvas") or {}).get("doc"))
    files = answer.get("files") or []
    looked = bool(research) or any(s["tool"] == "lookup_entity" for s in steps)
    row = {"ask": ask, "label": label, "level": level, "expect": expect, "researched": looked,
           "research_status": (research or {}).get("status"), "research_note": (research or {}).get("note"),
           "qids": [s["qid"] for s in steps if s.get("qid")], "steps": [s["tool"] for s in steps],
           "delivered": bool(doc) or bool(files), "chat": str(answer.get("content") or "")[:600],
           "first_slide_s": round(first, 1) if first is not None else None,
           "seconds": round(time.monotonic() - t0, 1), "doc": doc,
           "corpus": "\n".join(corpus)[:20000]}  # fmt: skip
    row.update({k: v for k, v in CS.score(row).items() if k not in ("n", "ask")})
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="")
    ap.add_argument("--label", default="after")
    ap.add_argument("--levels", default="colibri,hirondelle,faucon")
    ap.add_argument("--out", default="out/grounding_eval.json")
    ap.add_argument("--no", action="store_true", help="also the GROUND_NO set (false lookups)")
    ap.add_argument("--recount", default="", help="claims_score of a recorded file (no endpoint)")
    a = ap.parse_args()
    if a.recount:
        return CS.main([a.recount])
    if not a.url and not os.environ.get("BIRD_BASE_URL"):
        print("give --url or set BIRD_BASE_URL: this script measures the real model")
        return 2
    post = http_post(a.url) if a.url else app_post()
    asks = [(q, "yes") for q, _s, _r in G.GROUND_YES] + ([(q, "no") for q in G.GROUND_NO] if a.no else [])
    rows = []
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    for level in [x for x in a.levels.split(",") if x]:
        for ask, expect in asks:
            try:
                row = run_one(post, ask, a.label, level, expect)
            except Exception as e:  # noqa: BLE001 - a failed request is a row
                row = {"ask": ask, "level": level, "expect": expect, "error": f"{type(e).__name__}: {e}"[:200]}
            rows.append(row)
            print(json.dumps({k: row.get(k) for k in ("level", "expect", "researched", "research_status", "qids",
                                                      "delivered", "unsupported_years", "unsourced_quotes",
                                                      "unsourced_figures", "sources_n", "first_slide_s", "seconds",
                                                      "ask")}, ensure_ascii=False))  # fmt: skip
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")
    yes = [r for r in rows if r.get("expect") == "yes" and "error" not in r]
    no = [r for r in rows if r.get("expect") == "no" and "error" not in r]
    print(json.dumps({"sheet_hit": f"{sum(r['researched'] for r in yes)}/{len(yes)}",
                      "false_lookups": f"{sum(r['researched'] for r in no)}/{len(no)}",
                      "delivered": f"{sum(r['delivered'] for r in rows if 'error' not in r)}/{len(rows)}"}))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
