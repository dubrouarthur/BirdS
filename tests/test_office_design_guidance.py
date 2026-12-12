"""Verify the native authoring directions actually offered to Bird and Qwen Code, offline."""

import re
from types import SimpleNamespace

import pytest

from birds.canvas import birddeck, birddoc, birdsheet
from birds.engine import catalog, skills
from birds.harness import agentfirst

THEMES = ("atlas", "iris", "print", "rosewood", "tide")
WRITERS = {"make_deck": "bird-deck", "make_word": "bird-word", "make_excel": "bird-excel"}


@pytest.mark.parametrize("theme", THEMES)
def test_suggested_palette_is_accepted_by_all_three_native_constructors(theme, tmp_path):
    files = [writer("Bilan", theme=theme, folder=str(tmp_path))
             for writer in (birddeck.Deck, birddoc.Doc, birdsheet.Book)]
    assert all(f.theme == theme and not f.problems for f in files)
    for role in ("head", "ink", "accent"):
        assert len({f.c[role] for f in files}) == 1


@pytest.mark.parametrize("lang", skills.LANGS)
def test_native_tools_and_localised_skills_offer_distinct_optional_compositions(lang, tmp_path):
    parents = {catalog.PARENT[name] for name in WRITERS}
    meta = agentfirst.schemas([], canvas=False, deck=True, docs=True)
    agent = SimpleNamespace(_allowed=lambda: parents, tools=[], _meta=meta)
    ctx = SimpleNamespace(deck_native=True, docs_native=True)
    tools = catalog.build(agent, ctx, {"mode": "work-docs", "tools": parents})
    descriptions = {t.name: t.mcp(lang)["description"] for t in tools if t.name in WRITERS}
    assert descriptions.keys() == WRITERS.keys()
    assert sum(map(len, descriptions.values())) < 18000  # cached native writer descriptions, characters
    examples = set()
    for name, description in descriptions.items():
        offered = "mcp__bird__" + name
        guides = skills.materialize(tmp_path / name, "work-docs", lang, [offered], machine=False)
        assert [p.parent.name for p in guides] == [WRITERS[name]]
        guide = guides[0].read_text(encoding="utf-8")
        assert offered in guide and len(guide) < 2600
        assert "Optional theme=" in description and "Preserve branding on edits" in description
        assert ("facultatifs" in guide and "Préserve la charte" in guide if lang == "fr"
                else "Optional" in guide and "Preserve branding" in guide)
        for theme in THEMES:
            found = re.search(rf"\b{theme} \([^)]+?, ([^)]+)\)", description)
            assert found and found[1] not in examples
            examples.add(found[1])
            assert re.search(rf"\b{theme} \([^)]+\)", guide)
