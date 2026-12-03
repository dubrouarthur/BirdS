"""Picture asks on an open code page (owner's report 02/12/2026, « ajoute des images » to « Châteaux de la Loire »):
the turn is an edit of the page, and the harness plans its free-licence picture search before the model writes
(birds/canvas/codemedia.py); never on other edits (« ajoute une page contact », « retire les images »). The cases are
evals/canvas_media.json (scripts/canvas_media_eval.py measures the rest: invented addresses, credits, fences)."""

from __future__ import annotations

import json
from pathlib import Path

_CASES = json.loads((Path(__file__).resolve().parents[1] / "evals" / "canvas_media.json").read_text(encoding="utf-8"))
YES = [c["words"] for c in _CASES["plan_cases"] if c["needs"]]
NO = [c["words"] for c in _CASES["plan_cases"] if not c["needs"]]


def planned(words: str) -> bool:
    from birds.canvas import code as codefiles
    from birds.canvas import codemedia, turn

    page = _CASES["page"]
    doc = {"kind": "code", "title": page["title"], "lang": page["lang"], "code": codefiles.make_code(page["files"])}
    p = turn.plan(words, {"aid": "a1", "version": 3, "doc": doc}, "fr")
    return bool(p and p.mode == "patch" and codemedia.wants(words) and codemedia.by_rule(page["files"]))
