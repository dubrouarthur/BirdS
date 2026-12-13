"""An exact Wikipedia title may be a namesake of the subject of an Office request."""

from types import SimpleNamespace

import pytest

from birds.harness.tools.opendata import entity


@pytest.fixture
def wiki(monkeypatch):
    seen = []

    def summary(ctx, name, lang):
        seen.append(name)
        company = name.endswith(("International", "Inc."))
        description = (("entreprise française de maroquinerie" if lang == "fr" else "sportswear company")
                       if company else ("divinité grecque" if lang == "fr" else "Greek goddess of victory"))
        return {"title": name, "wikibase_item": "Q2" if company else "Q1", "description": description,
                "extract": name + " — " + description, "thumbnail": {"source": "synthetic"}}

    monkeypatch.setattr(entity, "_summary", summary)
    monkeypatch.setattr(entity, "_entities", lambda *a, **k: {})
    monkeypatch.setattr(entity, "_image", lambda ctx, page: seen.append("photo"))
    return seen


@pytest.mark.parametrize("lang,writer,prompt,name,qualified", [
    ("fr", "make_deck", "Crée dix diapositives sur les sacs de luxe.", "Hermès", "Hermès International"),
    ("en", "make_word", "Write a report comparing sportswear brands.", "Nike", "Nike Inc."),
])
def test_unqualified_mythological_namesake_is_not_evidence_for_a_brand(wiki, lang, writer, prompt, name, qualified):
    ctx = SimpleNamespace(lang=lang, request=prompt, office_subject=writer, agent_first=True,
                          entity_article=True, sources=[], office_photos=[])
    result = entity.lookup_entity({"name": name}, ctx)
    assert ctx.step_info["found"] == 0 and "widget" not in ctx.step_info
    assert not ctx.sources and wiki == [name] and not ctx.entity_article
    assert ("nom complet" if lang == "fr" else "full name") in result
    entity.lookup_entity({"name": qualified}, ctx)
    assert ctx.step_info["widget"]["title"] == qualified and wiki == [name, qualified, "photo"]
    assert ctx.sources == ["https://www.wikidata.org/wiki/Q2"]


@pytest.mark.parametrize("writer,prompt", [
    ("", "Donne-moi la fiche de la marque."),
    ("make_word", "Explique les liens entre la marque et la mythologie."),
    ("make_deck", "Ajoute la fiche Wikipédia d’Hermès à une présentation sur les marques."),
    ("make_deck", "Compare the brand to the goddess of victory."),
])
def test_explicit_and_unrelated_lookups_still_return_the_entry(wiki, writer, prompt):
    ctx = SimpleNamespace(lang="fr", request=prompt, office_subject=writer, sources=[])
    entity.lookup_entity({"name": "Hermès"}, ctx)
    assert ctx.step_info["widget"]["title"] == "Hermès" and len(ctx.sources) == 1
