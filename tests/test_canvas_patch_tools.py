"""On an edit of a document, a deck or a sheet, the web tools are offered only when the turn asks for research
(the router's own ``needs_web`` / Mode Agent « on », or an address in the words): live 10/12/2026 a conditional
format turned into a read_page on « Ecart > 10% » and a false « accès bloqué par la sécurité »."""

from __future__ import annotations

from types import SimpleNamespace

from birds.harness import router as R
from birds.web import canvas_web


def agent_with(decision):
    return SimpleNamespace(_router_memo=(("k",), R.Plan(decision)))


def test_research_only_when_the_router_asks_it():
    assert not canvas_web.wants_web(agent_with(R.Decision(needs_web=False)), "Mets en rouge les écarts > 10 %")
    assert canvas_web.wants_web(agent_with(R.Decision(needs_web=True)), "Ajoute le chiffre 2025 de RTE")
    assert canvas_web.wants_web(agent_with(R.Decision(agent="on")), "Approfondis la section 2")
    # an address in the words, or the router off (the turn is unchanged)
    assert canvas_web.wants_web(agent_with(R.Decision()), "ajoute ce lien https://rte-france.com/eco2mix")
    assert canvas_web.wants_web(agent_with(R.Decision(source="fallback")), "Mets en rouge les écarts")
    assert canvas_web.wants_web(SimpleNamespace(), "Mets en rouge les écarts")
