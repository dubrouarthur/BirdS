"""Progressive free slides keep the substance readers need on the page."""

import pytest

from birds.canvas import progressive as pg


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("photo", [True, False])
def test_slide_guidance_yields_to_the_request_but_keeps_sources_and_layout(lang, photo):
    fr = lang == "fr"
    words = "Une phrase sans notes." if fr else "Just one sentence without notes."
    fact = "La piste relie la gare au parc." if fr else "The path connects the station to the park."
    item = pg.Item(title="Trajet" if fr else "Route", visual="image", layout="grid")
    outline = pg.Outline("deck", "Mobilité" if fr else "Mobility", items=[item])
    got = pg.Gathered(facts=[pg.Fact(fact, 7)], media={"id": "m1"} if photo else None)
    prompt = pg.write_message(outline, 0, words, lang, got, free=True)

    assert prompt.startswith(("Demande de l'utilisateur : « " if fr else 'The user\'s request: "') + words)
    assert f"# {item.title}\n" in prompt and "{grid}" in prompt
    assert f"[7] {fact}" in prompt and ("entre crochets" if fr else "in brackets") in prompt
    assert ("sur la diapositive elle-même" if fr else "on the slide itself") in prompt
    assert ("exemple concret" if fr else "concrete example") in prompt
    assert ("sont prioritaires" if fr else "take priority") in prompt
    assert ("Bird place" in prompt) == photo
    for rule in ("3 à 5", "3 to 5", "25 mots", "25 words", "3 ou 4", "3 or 4"):
        assert rule not in prompt


def _checked(text, words, lang, gathered=None):
    outline = pg.Outline("deck", "Atlas", items=[pg.Item("Plan")])
    env = pg.Env(None, None, lang, words, "deck", "a1", None, None, free=True)
    pipeline = pg.Pipeline(env)
    pipeline.sources = [{"n": 1, "url": "https://example.org/atlas", "title": "Atlas"}]
    block = pg.read_block("# Plan\n" + text, outline, 0, lang, [], free=True)
    doc = {"kind": "deck", "lang": lang, "blocks": [block]}
    pipeline.check(outline, doc, gathered or {}, full=False)
    return doc


def test_requested_list_and_its_trailing_citation_survive_the_final_check():
    detail = (
        "Le centre accueille les habitants qui souhaitent se déplacer à vélo pour la première fois. "
        "Ils peuvent y emprunter du matériel, faire vérifier les freins et repérer avec un conseiller "
        "un trajet qui évite les carrefours dangereux. [1]"
    )
    services = [detail, "Réparation", "Guidage", "Livraison", "Assurance", "Stationnement", "Formation"]
    text = "\n".join(f"- {s}" for s in services)
    doc = _checked(text, "Reprends ces sept services.\n" + text, "fr")
    assert doc["blocks"][0]["parts"][0]["items"] == services
    assert doc["sources"][0]["title"] == "Atlas"


def test_empty_slide_recovery_keeps_the_fourth_fact_and_long_fact_source():
    detail = (
        "Residents can borrow bikes for their first ride, ask a mechanic to inspect the brakes, "
        "meet a volunteer who can help them plan their journey and practise riding on the quiet "
        "streets near the station before joining the group."
    )
    assert pg.POINT_CHARS < len(detail) <= pg.FACT_CHARS
    facts = [pg.Fact(detail, 1), pg.Fact("Repairs"), pg.Fact("Delivery"), pg.Fact("Training")]
    doc = _checked("", "List the services.", "en", {0: pg.Gathered(facts=facts)})
    assert doc["blocks"][0]["parts"][0]["items"] == [detail + " [1]", "Repairs", "Delivery", "Training"]


def test_paragraph_keeps_its_conclusion_and_prompt_echo_does_not_leak():
    text = (
        "The trail follows an old railway track from the village station to the market on the far side "
        "of the river. Commuters used to travel along a busy road with no pavement or dedicated cycle lane "
        "because the railway bridge remained closed for maintenance. Reopening the bridge gives families "
        "a safe route to the village school."
    )
    doc = _checked(text + "\n\nDevelop the idea on the slide itself.", "Keep the whole paragraph.\n" + text, "en")
    assert [p["text"] for p in doc["blocks"][0]["parts"]] == [text]
