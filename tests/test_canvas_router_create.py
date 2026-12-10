"""A new deck or document the parsers do not see is opened by the router's own ``office`` decision
(canvas_web.router_create): « le modèle décide », the parsers' false-trigger families stay a guard. Live
10/12/2026 (docs_session_eval): courses, CVs and letters were written in the chat, the router's office/document
choice computed and ignored."""

from __future__ import annotations

import json
from types import SimpleNamespace

from birds.harness import Agent, Config, FakeClient
from birds.harness import router as R
from birds.harness.template import TemplateTokenizer
from birds.web import canvas_web

TOK = TemplateTokenizer()


def j(modules) -> str:
    return json.dumps({"modules": modules, "agent": "auto", "needs_web": False}, ensure_ascii=False)


def plan(tmp_path, monkeypatch, words: str, answer: str, attached: bool = False):
    monkeypatch.setenv("BIRD_ROUTER", "model")
    llm = FakeClient([answer])
    a = Agent(llm, TOK, Config(workspace=tmp_path, search_default="none"))
    req = SimpleNamespace(resume=None, canvas=None, messages=[{"role": "user", "content": words}])
    return canvas_web.plan_for(req, words, "fr", agent=a, history=[], attached=attached), a, llm


OFFICE_DOC = j([{"tool": "office", "args": {"kind": "document"}}])


def test_the_router_opens_a_document_the_parsers_miss(tmp_path, monkeypatch):
    for words in ("Rédige un cours complet sur les fractions pour des élèves de 5e, avec des exercices corrigés.",
                  "Fais-moi un CV : 6 ans de comptabilité chez Batimex, anglais courant, Excel avancé.",
                  "Écris la lettre de motivation pour ce poste de comptable."):  # fmt: skip
        p, a, llm = plan(tmp_path, monkeypatch, words, OFFICE_DOC)
        assert p is not None and p.mode == "create" and p.kind == "doc", words
        # the same router call serves Agent.run (memoised): one call in all
        R.plan_turn(a, words, [], attached=False, lang="fr", deadline=10**12)
        assert len(llm.prompts) == 1


def test_slides_open_a_deck(tmp_path, monkeypatch):
    p, _, _ = plan(tmp_path, monkeypatch, "Monte un support de formation pour les nouveaux arrivants",
                   j([{"tool": "office", "args": {"kind": "slides"}}]))  # fmt: skip
    assert p is not None and p.mode == "create" and p.kind == "deck"


def test_a_mail_a_sheet_or_no_office_stay_in_the_chat(tmp_path, monkeypatch):
    for answer in (j([{"tool": "office", "args": {"kind": "email"}}]),
                   j([{"tool": "office", "args": {"kind": "sheet"}}]), j([])):  # fmt: skip
        p, _, _ = plan(tmp_path, monkeypatch, "Prépare ça pour la réunion de lundi avec l'équipe", answer)
        assert p is None, answer


def test_the_known_false_trigger_families_are_never_asked(tmp_path, monkeypatch):
    for words in ("Comment rédiger un bon CV ?", "Rédige un cours sur les fractions en 3 lignes",
                  "Résume ce texte : la réunion a été reportée à jeudi.",
                  "Quels sont les éléments d'une lettre de motivation ?"):  # fmt: skip
        p, _, llm = plan(tmp_path, monkeypatch, words, OFFICE_DOC)
        assert p is None and not llm.prompts, words


def test_router_off_or_files_attached_keep_the_parsers(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_ROUTER", "regex")
    a = Agent(FakeClient([]), TOK, Config(workspace=tmp_path, search_default="none"))
    req = SimpleNamespace(resume=None, canvas=None, messages=[])
    assert canvas_web.plan_for(req, "Rédige un cours complet sur les fractions", "fr", agent=a, history=[]) is None
    p, _, llm = plan(tmp_path, monkeypatch, "Rédige un cours complet sur les fractions", OFFICE_DOC, attached=True)
    assert p is None and not llm.prompts  # an attached file: its own path (a question about it is never a creation)
