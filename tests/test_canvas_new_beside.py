"""The router's « new » with a deliverable open (live 10/12/2026, Bird 35B Fast, docs_session_eval s8-t3: « Écris
maintenant la lettre de motivation qui va avec » beside the CV went to the chat with « [poste actuel] chez
[entreprise] »): another deliverable made in the canvas, written from the open one; and a deck's edit always ends
with next steps read in the deck (CLAUDE.md « Continuité des échanges »)."""

from __future__ import annotations

from types import SimpleNamespace

from birds.canvas import templates
from birds.harness import router as R
from birds.web import canvas_web

CV = {"kind": "doc", "title": "Julie Martin", "blocks": [
    {"id": "b1", "title": "Profil", "parts": [{"t": "text", "text": "Développeuse web depuis 5 ans (React, Node.js)."}]}]}  # fmt: skip


def plan(monkeypatch, words, modules=(), doc=CV):
    monkeypatch.setattr(R, "plan_turn", lambda *a, **k: R.Plan(R.Decision(list(modules), "off", False, "model",
                                                                          canvas="new")))  # fmt: skip
    return canvas_web._model_plan(SimpleNamespace(llm=None), None, {"doc": doc, "aid": "a1", "version": 2}, words,
                                  "fr", False, [])  # fmt: skip


def test_a_letter_beside_the_cv_is_a_new_document_written_from_it(monkeypatch):
    p = plan(monkeypatch, "Écris maintenant la lettre de motivation qui va avec, pour une PME lyonnaise.")
    assert p is not None and p.mode == "create" and p.kind == "doc" and p.aid != "a1"
    assert "« Julie Martin »" in p.beside and "React, Node.js" in p.beside


def test_the_router_office_kind_wins(monkeypatch):
    p = plan(monkeypatch, "Fais maintenant une présentation de ce profil", [R.Call("office", {"kind": "slides"})])
    assert p is not None and p.mode == "create" and p.kind == "deck"


def test_a_mail_a_module_or_a_question_keep_their_own_path(monkeypatch):
    assert plan(monkeypatch, "Écris un mail au recruteur pour lui envoyer le CV") is None
    assert plan(monkeypatch, "Quelle météo demain à Lyon ?", [R.Call("get_weather", {"place": "Lyon"})]) is None
    assert plan(monkeypatch, "Fais un tableur des candidatures", [R.Call("office", {"kind": "sheet"})]) is None


def test_the_create_turn_reads_the_open_deliverable(monkeypatch):
    """``_run_canvas`` writes it in one generation whose message carries the open deliverable's text."""
    from birds.canvas import turn
    from birds.harness.agent import Hooks
    from birds.web import canvas_work

    class Stop(Exception):
        pass

    seen = {}
    monkeypatch.setattr(canvas_work, "wanted", lambda *a, **k: False)
    monkeypatch.setattr(canvas_web, "progressive_for", lambda *a, **k: seen.setdefault("progressive", True))
    monkeypatch.setattr(turn, "turn_message", lambda p, sent, lang: seen.setdefault("sent", sent) or sent)
    monkeypatch.setattr(turn, "derive_agent", lambda *a, **k: (_ for _ in ()).throw(Stop()))
    p = plan(monkeypatch, "Écris maintenant la lettre de motivation qui va avec.")
    agent = SimpleNamespace(cfg=SimpleNamespace(), llm=None, hooks=Hooks())
    try:
        canvas_web._run_canvas(agent, p, SimpleNamespace(thinking=False, tz=None), SimpleNamespace(emit=lambda e: 0),
                               user_sent="Écris la lettre", words="Écris la lettre", system="", history=[], lang="fr",
                               mode="server")  # fmt: skip
    except Stop:
        pass
    assert "progressive" not in seen  # one generation, never the steps planned from the words alone
    assert "Développeuse web depuis 5 ans" in p.beside


def test_a_deck_gets_its_own_next_steps():
    deck = {"kind": "deck", "theme": None, "blocks": [
        {"id": "b1", "title": "Le marché", "parts": [{"t": "kpi", "items": [{"value": "42 000"}]}], "notes": ""},
        {"id": "b2", "title": "Processus", "parts": [{"t": "steps", "items": [{"title": "A"}, {"title": "B"}]}]}]}  # fmt: skip
    chips = templates.deck_next_steps(deck, "fr")
    assert [c["label"] for c in chips] == ["Notes de l'orateur", "Graphique des chiffres"]
    deck["blocks"][0]["notes"] = deck["blocks"][1]["notes"] = "Insister sur la demande."
    deck["blocks"][0]["parts"] = [{"t": "image", "media": "m1"}]
    deck["theme"] = "night"
    # never a lone chip: the file comes next, and it is a delivery the turn understands
    chips = templates.deck_next_steps(deck, "en")
    assert [c["label"] for c in chips] == ["Tighter", "Export as PowerPoint"]
    from birds.canvas import deliver

    assert deliver.format_of(templates.deck_next_steps(deck, "fr")[-1]["prompt"], "deck") == "pptx"
    assert templates.deck_next_steps({"kind": "deck", "blocks": []}) == []
