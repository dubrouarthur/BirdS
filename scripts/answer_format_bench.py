"""Offline measure of the answer text the person reads, on the RECORDED live answers (no model call).

Every recorded answer of the fixed sets (docs/measures: local-practical, followups, brand-eval) is scored as the model
wrote it (« raw ») and as the final clean-up now shows it (« shown »: strip_tool_echo, clean_draft_answer when a draft
card was made, fix_foreign_script), on the defects of the answer-format pass (02/12/2026):

    osm        an OpenStreetMap opening-hours code in a French answer (Mo-Sa, Su, PH, 24/7)
    tool       an internal tool name (find_places, web_search…) or « réponse de l'outil »
    chart      a chart tool note (« Graphique affiché à l'utilisateur », « Chart displayed to the user »)
    log        the draft card's fields as a log line (« To: … Subject: … Body: … », « Objet : »)
    cjk        Chinese, Japanese or Korean characters in a French or English answer (outside code and quotes)
    near_len   mean length of the answers to a 'near' places request (the card shows the places already)

The prompt-side fixes (opening hours in words, the near instruction) change what the model writes: they are
measured live, on the same sets, with scripts/local_practical_eval.py; this bench gives the raw baseline and what
the server now removes from the recorded answers.

    .venv/bin/python scripts/answer_format_bench.py
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.harness import facts  # noqa: E402
from birds.harness.tools import TOOLS  # noqa: E402
from birds.web.answer_checks import clean_draft_answer, fix_foreign_script  # noqa: E402
from birds.web.backends import strip_tool_echo  # noqa: E402

M = ROOT / "docs" / "measures"
OSM = re.compile(r"\b(?:Mo|Tu|We|Th|Fr|Sa|Su|PH)\b|\b24/7\b")
TOOL = re.compile(r"\b(?:" + "|".join(map(re.escape, TOOLS)) + r")\b|r[ée]ponse de l['’]outil", re.I)
CHART = re.compile(r"Graphique (?:scientifique )?affich[ée] (?:à|a) l['’]utilisateur|Chart (?:shown|displayed) to the "
                   r"user|Ne redessine pas le graphique", re.I)  # fmt: skip
LOG = re.compile(r"(?:^|[.!]\s)(?:To|Subject|Body|Objet|Corps)\s*:", re.M)


def rows() -> list[dict]:
    """(set, lang, ask, answer, draft, near) of every recorded answer."""
    out = []
    lp = json.loads((M / "local-practical-2026-11-28.json").read_text(encoding="utf-8"))
    for arm, cases in lp.items():
        for c in cases:
            out.append({"set": f"local-practical/{arm}", "lang": "fr", "ask": c["prompt"], "answer": c.get("answer") or "",
                        "draft": None, "near": "near" in (c.get("modes") or [])})  # fmt: skip
    for name in ("followups-2026-11-28.json", "followups-2026-11-28-replay.json"):
        for c in json.loads((M / name).read_text(encoding="utf-8")):
            ans = c.get("answer")
            if isinstance(ans, str) and ans.startswith("{"):
                try:
                    ans = ast.literal_eval(ans)
                except (ValueError, SyntaxError):
                    pass
            content = ans.get("content", "") if isinstance(ans, dict) else str(ans or "")
            draft = ans.get("draft_email") if isinstance(ans, dict) else None
            if draft and isinstance(draft.get("to"), str):
                draft = {**draft, "to": [a.strip() for a in draft["to"].split(",") if a.strip()]}
            out.append({"set": name.removesuffix(".json"), "lang": c.get("lang") or "fr", "ask": c["prompt"],
                        "answer": content, "draft": draft, "near": c.get("family") == "map"})  # fmt: skip
    for name in ("brand-eval-2026-11-28-v1.json", "brand-eval-2026-11-28-v2.json"):
        for c in json.loads((M / name).read_text(encoding="utf-8")):
            if c["kind"] != "ordinary":
                continue
            mail = re.search(r"\bmail\b|\bnote\b", c["ask"], re.I)
            answer = c["answer"].split("\n", 1)[0] if mail else c["answer"]  # the draft's subject/body follow
            out.append({"set": name.removesuffix(".json"), "lang": c["lang"], "ask": c["ask"], "answer": answer,
                        "draft": {"to": []} if mail else None, "near": False})  # fmt: skip
    return out


def shown(r: dict) -> str:
    text = strip_tool_echo(r["answer"])
    if r["draft"] is not None:
        text = clean_draft_answer(text, r["draft"], ["colleague@example.com"])
    return fix_foreign_script(text, r["lang"], r["ask"], r["draft"])[0]


def score(text: str, r: dict) -> dict:
    return {
        "osm": r["lang"] == "fr" and bool(OSM.search(text)),
        "tool": bool(TOOL.search(text)),
        "chart": bool(CHART.search(text)),
        "log": bool(LOG.search(text)),
        "cjk": facts.foreign_script(text, r["lang"], r["ask"]),
    }


def main() -> int:
    data = rows()
    print(f"{len(data)} recorded answers\n")
    print("| set | n | osm raw/shown | tool raw/shown | chart raw/shown | log raw/shown | cjk raw/shown | near_len |")
    print("|---|---|---|---|---|---|---|---|")
    for name in dict.fromkeys(r["set"] for r in data):
        rs = [r for r in data if r["set"] == name]
        raw = [score(r["answer"], r) for r in rs]
        out = [score(shown(r), r) for r in rs]
        near = [len(r["answer"]) for r in rs if r["near"] and r["answer"]]
        cells = [f"{sum(x[k] for x in raw)}/{sum(x[k] for x in out)}" for k in ("osm", "tool", "chart", "log", "cjk")]
        nl = f"{sum(near) / len(near):.0f} ({len(near)})" if near else "–"
        print(f"| {name} | {len(rs)} | " + " | ".join(cells) + f" | {nl} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
