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


# ---- a new page (live 04/12/2026, « Crée un mini-site sur biarritz avec des images »): the rules' hint plans the
# picture search before writing and names the subject researched (live, codekit.decide — the model — decides)
CREATE_YES = [c for c in _CASES["create_cases"] if c["images"]]
CREATE_NO = [c for c in _CASES["create_cases"] if not c["images"]]
EDITS = [(c["words"], c["op"]) for c in _CASES["edit_cases"]]


def _fold(s: str) -> str:
    from birds.canvas.codekit import fold

    return fold(s).replace("-", " ")


def create_planned(case) -> bool:
    """The hint plans pictures for a new page, and names the expected subject (null: not judged)."""
    from birds.canvas import codekit

    h = codekit.hint(case["words"])
    subject_ok = case["subject"] is None or _fold(h["subject"]) == _fold(case["subject"])
    return bool(h["images"]) and subject_ok


def create_touched(case) -> bool:
    """A false plan: pictures searched for a page that wants none (« sans images », a calculator), or a subject
    researched where none is (one's own business)."""
    from birds.canvas import codekit

    h = codekit.hint(case["words"])
    return bool(h["images"]) or (case["subject"] == "" and bool(h["subject"]))


def edit_ok(case) -> bool:
    """The rules' reading of a picture edit on an open page (a hint: Bird reads it live, ``codemedia.ask_edit``)."""
    from birds.canvas import codemedia

    words, op = case
    return codemedia.edit_hint(words) == op
