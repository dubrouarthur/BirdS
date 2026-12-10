"""The tools an edit of a document, a deck or a sheet is offered (review finding 8, 10/12/2026): with no research
asked, ``_run_canvas`` hides the web tools (live 10/12/2026: « mets en rouge les écarts > 10 % » called read_page on
a non-address and came back as « accès bloqué par la sécurité »); a research asked, or a new document, keeps them."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from birds.canvas import turn
from birds.harness.agent import Hooks
from birds.web import canvas_web, canvas_work

DOC = {"kind": "doc", "title": "Rapport", "blocks": [
    {"id": "b1", "title": "Introduction", "parts": [{"t": "text", "text": "Le contexte."}]}]}  # fmt: skip


class Stop(Exception):
    pass


def offered(monkeypatch, mode: str, kind: str, words: str, needs_web: bool) -> tuple:
    """The ``hide`` tuple ``_run_canvas`` gives the derived agent, the run stopped there."""
    seen: dict = {}

    def derive(_agent, _hooks, _sink, *, hide=(), **_kw):
        seen["hide"] = tuple(hide)
        raise Stop

    monkeypatch.setattr(canvas_work, "wanted", lambda *a, **k: False)
    monkeypatch.setattr(canvas_web, "free_for", lambda *a, **k: None)
    monkeypatch.setattr(canvas_web, "progressive_for", lambda *a, **k: False)
    monkeypatch.setattr(turn, "derive_agent", derive)
    got = SimpleNamespace(active=True, decision=SimpleNamespace(needs_web=needs_web, agent="off"))
    agent = SimpleNamespace(cfg=SimpleNamespace(), llm=None, hooks=Hooks(), _router_memo=(words, got))
    base = dict(DOC, kind=kind) if mode == "patch" else None
    p = turn.Plan(mode, kind, "a1", base, 2 if base else 0)
    with pytest.raises(Stop):
        canvas_web._run_canvas(agent, p, SimpleNamespace(thinking=False, tz=None), SimpleNamespace(emit=lambda e: None),
                               user_sent=words, words=words, system="", history=[], lang="fr",
                               mode="server")  # fmt: skip
    return seen["hide"]


@pytest.mark.parametrize("kind", ["doc", "deck", "sheet"])
def test_an_edit_without_research_hides_the_web_tools(monkeypatch, kind):
    hide = offered(monkeypatch, "patch", kind, "Mets en rouge les écarts supérieurs à 10 %", needs_web=False)
    assert "web_search" in hide and "read_page" in hide


def test_an_edit_that_asks_a_research_keeps_them(monkeypatch):
    hide = offered(monkeypatch, "patch", "doc", "Complète avec les chiffres 2025 trouvés en ligne", needs_web=True)
    assert "web_search" not in hide and "read_page" not in hide


def test_an_address_in_the_words_keeps_them(monkeypatch):
    hide = offered(monkeypatch, "patch", "doc", "Résume https://example.org/rapport dans l'introduction",
                   needs_web=False)  # fmt: skip
    assert "read_page" not in hide


def test_a_new_document_keeps_them(monkeypatch):
    hide = offered(monkeypatch, "create", "doc", "Rédige un rapport sur l'éolien en mer", needs_web=False)
    assert "web_search" not in hide
