"""Research before writing (birds/harness/grounding.py): a deck or a document about something real is researched
first; the user's own material, an attachment, pasted notes, a template or fiction never is. Offline: recorded
entity cards (tests/fixtures/entity), no network."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.harness import crew_checks as cc
from birds.harness import grounding

FIX = Path(__file__).parent / "fixtures" / "entity"


def card(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def fake_tool(widget: dict | None = None, results: list | None = None, calls: list | None = None):
    """``tool(name, args) -> (step, text, ctx)`` as canvas_web.tool_runner gives it, from recorded outputs."""

    def tool(name, args, ctx=None):
        if calls is not None:
            calls.append((name, dict(args)))
        step = SimpleNamespace(error=None, flags=[], info={}, decision="allow", tool=name, arguments=args)
        if name == "lookup_entity":
            if widget is None:
                step.info = {"found": 0}
                return step, card("miss")["text"], ctx
            step.info = {"widget": widget, "found": 1}
            return step, "Fiche", ctx
        if name == "web_search":
            step.info = {"results": results or []}
            return step, "results", SimpleNamespace()
        step.error = "blocked"
        return step, "", ctx

    return tool


# ------------------------------------------------------------------ the decision: vetoes, hints


@pytest.mark.parametrize("q", [
    "présentation sur notre bilan 2016",
    "deck sur nos chiffres du T3 : CA 1,2 M€, marge 18 %",
    "présentation sur notre client Airbus pour la réunion de lundi",
    "modèle vierge de présentation de projet",
    "pitch pour une startup fictive",
    "conte pour enfants sur un dragon",
    "a deck about our Q3 numbers",
    "Fais un document Word avec le règlement intérieur de la cantine",
    "présentation sur Jean-Marc Dupuis, mon voisin",
    "Fais une présentation à partir de ces notes :\n- lancement le 3 mars\n- budget validé",
])  # fmt: skip
def test_own_material_and_fiction_are_never_looked_up(q):
    calls: list = []
    c = grounding.decide(q, False)
    assert not c.subject and c.source.startswith("veto:"), (q, c)
    sh = grounding.build(fake_tool(card("marie_curie"), calls=calls), c, "fr")
    assert calls == [] and sh.status == "skipped"


def test_an_attachment_is_never_researched():
    c = grounding.decide("Fais une présentation sur Airbus à partir de ce fichier", True)
    assert c.source == "veto:attachment" and not c.subject


def test_the_hint_names_the_subject_of_both_wordings():
    assert grounding.decide("Fais un powerpoint sur Marie Curie").subject == "Marie Curie"
    assert grounding.decide("Crée une présentation sur l'histoire du train de nuit en Europe").subject == \
        "train de nuit en Europe"  # fmt: skip
    assert grounding.decide("Fais un exposé sur Louis Pasteur pour ma classe de CM2").subject == "Louis Pasteur"
    assert grounding.decide("Make a deck about Ada Lovelace").subject == "Ada Lovelace"


def test_the_router_decides_and_the_veto_still_wins():
    from birds.harness import router as R

    d = R.Decision([R.Call("office", {"kind": "slides", "subject": "Airbus", "research": "entity"})], source="model")
    assert grounding.decide("Fais une présentation sur Airbus", False, R.Plan(d)).source == "model"
    assert grounding.decide("présentation sur notre client Airbus", False, R.Plan(d)).source == "veto:own"
    none = R.Decision([R.Call("office", {"kind": "slides"})], source="model")
    assert not grounding.decide("Fais une présentation sur Airbus", False, R.Plan(none)).subject  # the model said no


# ------------------------------------------------------------------ the sheet


def test_the_sheet_is_short_numbered_and_licensed():
    calls: list = []
    sh = grounding.build(fake_tool(card("marie_curie"), calls=calls), grounding.Choice("Marie Curie", "entity",
                                                                                         "model"), "fr")  # fmt: skip
    assert calls == [("lookup_entity", {"name": "Marie Curie"})]  # one lookup, no web search
    assert sh.found and sh.qid == "Q7186"
    assert 2 <= len(sh.lines) <= grounding.MAX_LINES and sum(len(t) for _, t in sh.lines) <= grounding.MAX_CHARS
    assert sh.lines[0][1].startswith("Marie Curie : physicienne")
    assert {s["licence"] for s in sh.sources} == {"CC BY-SA 4.0", "CC0"}
    assert all(1 <= n <= len(sh.sources) for n, _ in sh.lines)
    note = grounding.note(sh, "fr", {1: 4, 2: 5})
    assert "[4] Marie Curie : physicienne" in note and "n'ajoute aucune date" in note


def test_a_card_that_is_not_the_subject_is_rejected_on_a_hint():
    calls: list = []
    c = grounding.Choice("Mercure de France", "entity", "hint", hint_only=True)
    sh = grounding.build(fake_tool(card("disambiguation"), calls=calls), c, "fr")
    assert not sh.found and [n for n, _ in calls] == ["lookup_entity"]  # no web search on a guess either


def test_router_off_hint_without_a_card_makes_no_sheet():
    c = grounding.decide("présentation sur Jean-Marc Dupuis")
    assert c.hint_only
    calls: list = []
    sh = grounding.build(fake_tool(None, calls=calls), c, "fr")
    assert not sh.found and [n for n, _ in calls] == ["lookup_entity"]


def test_no_card_then_one_web_search_then_the_honest_none():
    calls: list = []
    c = grounding.Choice("Hubertine Auclert", "entity", "model")
    hit = [{"url": "https://fr.wikipedia.org/wiki/Hubertine_Auclert", "title": "Hubertine Auclert",
            "snippet": "Hubertine Auclert, née en 1848, est une journaliste et militante féministe française."}]  # fmt: skip
    sh = grounding.build(fake_tool(None, hit, calls), c, "fr")
    assert [n for n, _ in calls] == ["lookup_entity", "web_search"] and sh.found
    none = grounding.build(fake_tool(None, [], []), c, "fr")
    assert none.status == "none" and "Aucune source trouvée sur « Hubertine Auclert »" in grounding.note(none, "fr")
    assert "Rédigé sans recherche" in grounding.notice(none, "fr")


def test_no_egress_is_unavailable_with_zero_calls():
    calls: list = []
    c = grounding.Choice("Marie Curie", "entity", "model")
    sh = grounding.build(fake_tool(card("marie_curie"), calls=calls), c, "fr", unavailable="secure")
    assert sh.status == "unavailable" and calls == []
    assert grounding.build(None, c, "fr").status == "unavailable"
    assert "mode sécurisé" in grounding.notice(sh, "fr", secure=True)


# ------------------------------------------------------------------ the audit


def test_the_audit_drops_invented_dates_quotes_and_figures_and_keeps_the_sheet():
    sh = grounding.build(fake_tool(card("marie_curie")), grounding.Choice("Marie Curie", "entity", "model"), "fr")
    corpus = grounding.corpus_of(sh)
    block = {"parts": [
        {"t": "list", "items": [
            "Née à Varsovie en 1867 [1]",
            "Elle fonde l'Institut du radium en 1925",  # a date no source carries
            "« La science est une lumière qui guide l'humanité » — auteur inconnu",
            "Elle publie 42 % des articles de son laboratoire",
            "Elle travaille avec Pierre Curie et Paul Langevin",  # a name: counted, never dropped
        ]},
        {"t": "quote", "text": "Rien dans la vie n'est à craindre, tout est à comprendre", "by": "Expert en physique"},
    ]}  # fmt: skip
    a = grounding.Audit()
    grounding.audit_block(block, corpus, "Fais une présentation sur Marie Curie", a, figures=True)
    items = block["parts"][0]["items"]
    assert items == ["Née à Varsovie en 1867 [1]", "Elle travaille avec Pierre Curie et Paul Langevin"]
    assert len(block["parts"]) == 1  # the quotation of an invented author is gone
    assert a.removed == 4 and a.dropped.get("date") == 1 and a.names >= 1


def test_the_audit_checks_the_trained_tools_arguments():
    sh = grounding.build(fake_tool(card("marie_curie")), grounding.Choice("Marie Curie", "entity", "model"), "fr")
    args = {"title": "Marie Curie", "slides": [{"title": "Vie", "bullets": [
        "Prix Nobel de physique en 1903", "« Je n'ai jamais rien inventé » (citation inspirée de Marie Curie)"]}]}
    out, a = grounding.audit_args("make_slides", args, grounding.corpus_of(sh), "powerpoint sur Marie Curie")
    assert out["slides"][0]["bullets"] == ["Prix Nobel de physique en 1903"] and a.removed == 1


def test_dates_are_years_not_amounts():
    assert cc.dates("née le 7 novembre 1867 ; 1 200 € ; 1500 km ; (1867-1934)") == [1867, 1867, 1934]
    assert cc.quote_supported("tout est à comprendre", "Rien n'est à craindre, tout est à comprendre.")
    assert not cc.quote_supported("la science guide l'humanité", "Marie Curie est une physicienne.")
