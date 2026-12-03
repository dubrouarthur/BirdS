"""The component registry (birds/canvas/components.py): an unknown block degrades to the nearest component, visibly,
and a block whose body has text is never empty."""

from __future__ import annotations

import pytest

from birds.canvas import components, dsl


def _parts(src: str, kind: str = "deck") -> tuple[list[dict], list[str]]:
    rep: list[str] = []
    d = dsl.parse("---\ntitle: T\n---\n# S\n" + src + "\n", kind, repairs=rep)
    return d["blocks"][0]["parts"], rep


def test_the_fourteen_part_types_are_registered_with_their_own_renderer():
    for t in dsl.PART_TYPES:
        assert components.BY_NAME[t].part == t
    assert all(c.part in dsl.PART_TYPES for c in components.REGISTRY)
    for kind in ("deck", "doc", "site"):
        assert 0 < len(components.offered(kind)) <= components.MAX_ENUM
        assert all(n in components.BY_NAME for n in components.offered(kind))


@pytest.mark.parametrize(
    "word,part",
    [("jauge", "kpi"), ("gauge", "kpi"), ("compteur", "kpi"), ("faq", "list"), ("tarifs", "table"),
     ("pricing", "table"), ("team", "cards"), ("équipe", "cards"), ("frise", "timeline"), ("galerie", "image")],
)  # fmt: skip
def test_aliases_resolve_to_a_component_that_exists(word, part):
    assert components.of(word).part == part


def test_an_unknown_directive_becomes_its_fallback_with_a_visible_repair():
    parts, rep = _parts("::: jauge\n72 % | Taux de remplissage\n:::")
    assert parts == [{"t": "kpi", "items": [{"value": "72 %", "label": "Taux de remplissage", "delta": ""}]}]
    assert any("jauge" in r and "indicateur" in r for r in rep)
    parts, rep = _parts("::: tarifs\nFormule | Prix\nPro | 20 €\n:::")
    assert parts[0]["t"] == "table" and parts[0]["rows"][1] == ["Pro", "20 €"]


UNKNOWN = ["jauge", "gauge", "compteur", "progress", "faq", "tarifs", "pricing", "offres", "team", "membres",
           "galerie", "wibble", "gizmo", "sidebar", "hero", "banner", "matrix", "roadmap", "kanban", "accordion"]  # fmt: skip


@pytest.mark.parametrize("word", UNKNOWN)
def test_a_directive_with_a_body_is_never_an_empty_block(word):
    for body in ("Une ligne de texte simple\nUne autre ligne", "- un point\n- un autre", "sans chiffre ici"):
        parts, _ = _parts(f"::: {word}\n{body}\n:::")
        assert parts, (word, body)
        text = " ".join(str(p) for p in parts)
        assert "ligne" in text or "point" in text or "chiffre" in text, (word, parts)


def test_a_known_directive_that_does_not_parse_keeps_its_lines():
    parts, rep = _parts("::: kpi\n\n:::\n::: compare\nrien à comparer\n:::")
    assert any("comparer" in str(p) for p in parts)


def test_mentioned_and_placeholders_never_invent_a_figure():
    assert components.mentioned("Ajoute une section tarifs", "code").name == "pricing"
    assert components.mentioned("ajoute une jauge du taux de remplissage", "deck").name == "gauge"
    assert components.mentioned("ajoute un paragraphe", "deck") is None
    table = components.placeholder_part(components.BY_NAME["pricing"], "fr")
    cells = [c for r in table["rows"][1:] for c in r[1:]]
    assert cells and all(c == "[à compléter]" for c in cells)
    kpi = components.placeholder_part(components.BY_NAME["gauge"], "en")
    assert kpi["items"][0]["value"] == "[to be completed]"
