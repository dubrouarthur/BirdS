"""« Exporte-le en .docx » on an open deliverable: the router's « deliver » hands over the file of the version shown,
nothing rewritten (live 10/12/2026, docs_session_eval s1-t4: a patch turn answered « Aucun changement n'est
nécessaire » and no file came)."""

from __future__ import annotations

from types import SimpleNamespace

from birds.canvas import deliver
from birds.harness import catalog
from birds.harness import router as R
from birds.web import canvas_web

DOC = {"kind": "doc", "title": "Éolien en mer", "blocks": [
    {"id": "b1", "title": "Introduction", "parts": [{"t": "text", "text": "Le contexte."}]}]}  # fmt: skip
DECK = {"kind": "deck", "title": "Vélos cargo", "blocks": [
    {"id": "b1", "title": "Le problème", "parts": [{"t": "list", "items": ["trop de voitures"]}]}]}  # fmt: skip


def plan(monkeypatch, doc, words, canvas_choice="deliver", lang="fr"):
    monkeypatch.setattr(R, "plan_turn", lambda *a, **k: R.Plan(R.Decision([], "off", False, "model",
                                                                          canvas=canvas_choice)))  # fmt: skip
    return canvas_web._model_plan(SimpleNamespace(llm=None), None, {"doc": doc, "aid": "a1", "version": 3}, words,
                                  lang, False, [])  # fmt: skip


def test_the_router_may_say_deliver():
    assert "deliver" in catalog.decision_schema(canvas=True)["properties"]["canvas"]["enum"]
    d, _, _ = R.validate({"modules": [], "agent": "off", "needs_web": False, "canvas": "deliver"}, "Exporte-le")
    assert d.canvas == "deliver"
    assert "deliver" in catalog.CANVAS_LINE["fr"] and "deliver" in catalog.CANVAS_LINE["en"]
    shots = " ".join(a for _q, a in R._FEW_SHOT["fr"]) + " ".join(a for _q, a in R._FEW_SHOT["en"])
    assert shots.count('"canvas":"deliver"') == 2


def test_deliver_hands_over_the_file_never_a_patch(monkeypatch):
    p = plan(monkeypatch, DOC, "Exporte-le en .docx.")
    assert p.mode == "deliver" and p.fmt == "docx" and p.version == 3 and p.aid == "a1"
    assert "« Éolien en mer »" in p.said and ".docx" in p.said and 2 <= len(p.chips) <= 3
    events = []
    run = canvas_web._run_canvas(SimpleNamespace(cfg=SimpleNamespace(), llm=None), p, None,
                                 SimpleNamespace(emit=events.append), user_sent="", words="Exporte-le en .docx.",
                                 system="", history=[], lang="fr", mode="server")  # fmt: skip
    assert len(events) == 1 and {k: events[0][k] for k in ("type", "phase", "aid", "kind", "format", "version")} == \
        {"type": "canvas", "phase": "deliver", "aid": "a1", "kind": "doc", "format": "docx", "version": 3}
    assert events[0]["doc"]["title"] == "Éolien en mer"  # a page that lost the deliverable still makes the file
    assert run.answer == p.said and run.chips == p.chips
    ref = canvas_web.ref(run)  # the answer's card: the version handed over, not a new one
    assert ref["aid"] == "a1" and ref["version"] == 3 and "doc" not in ref and "base" not in ref
    assert ref["next"] == p.chips  # its chips first in the row (followups.js suggestions)


def test_the_format_follows_the_words_and_the_kind():
    assert deliver.format_of("Exporte-le en .docx", "doc") == "docx"
    assert deliver.format_of("je le veux en PDF", "doc") == "pdf"
    assert deliver.format_of("télécharge-le", "deck") == "pptx"
    assert deliver.format_of("en Word stp", "deck") == "docx"
    assert deliver.format_of("en Word stp", "sheet") == "xlsx"  # a sheet has no Word file: its own
    assert deliver.format_of("en csv", "sheet") == "csv"
    assert "PDF" in deliver.said("doc", "pdf", "Rapport", "fr")
    assert deliver.said("deck", "pptx", "Pitch", "en").startswith("Here is the deck")


def test_an_edit_and_a_page_are_never_delivered(monkeypatch):
    assert plan(monkeypatch, DOC, "Rends-le plus formel", "edit").mode == "patch"
    page = {"kind": "code", "title": "Site", "files": [{"name": "index.html", "text": "<p>x</p>"}]}
    p = plan(monkeypatch, page, "exporte-le")
    assert p is None or p.mode != "deliver"


def test_the_page_builds_every_format_the_harness_names():
    """canvas.js onEvent (phase « deliver ») makes the file only for the formats its pattern lists: a format the
    harness could name and the page would not build would claim a download that never starts."""
    import re
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "birds/web/static/canvas.js").read_text(encoding="utf-8")
    at = js.index("function deliver(c, ev)")
    listed = re.search(r"/\^\(([a-z|]+)\)\$/", js[at:at + 800])
    assert listed, "the deliver handler checks its formats"
    page = set(listed.group(1).split("|"))
    for kind, fmts in deliver.FORMATS.items():
        assert set(fmts) <= page, kind
