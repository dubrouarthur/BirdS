"""A format slot inside a longer field never reaches the page, and is never cut out alone (live 10/12/2026,
docs_session_eval: « Capacité installée: <nombre> » shown in a table, « ancien chef de projet chez . » on a pitch)."""

from __future__ import annotations

from birds.canvas import dsl, placeholders, progressive


def test_a_sentence_with_a_slot_goes_whole():
    assert placeholders.drop_inner("Capacité installée: <nombre>") == ""
    said = placeholders.drop_inner("Paul, ancien chef de projet chez <entreprise>. Il a dix ans de métier.")
    assert said == "Il a dix ans de métier." and "chez ." not in said
    assert placeholders.drop_inner("<nombre> MW") == ""  # a lone unit is no figure
    # a slot the sentence stands without is cut out alone (test_canvas_placeholders: the writing pass)
    assert placeholders.drop_inner("à partir de 2028 <date> [2]") == "à partir de 2028 [2]"


def test_content_in_chevrons_is_kept():
    for t in ("<Grandes entreprises> couvrent 40 %", "une balise <div> ici", "la valeur de <x> est 2",
              "si a < b et c > d alors"):  # fmt: skip
        assert placeholders.drop_inner(t) == t and not placeholders.inner_slot(t), t


def test_clean_removes_inner_slots_in_every_field():
    doc = dsl.parse("# Parcs\n\n# Chiffres\n- Capacité installée: <nombre>\n- Trois parcs en service\n\n| Parc | Capacité |"
                    "\n|---|---|\n| Saint-Nazaire | <nombre> MW |\n| Fécamp | 497 MW |", "doc", "fr")  # fmt: skip
    rep: list[str] = []
    placeholders.clean(doc, rep)
    assert placeholders.leaks(doc) == 0 and "<" not in dsl.to_dsl(doc)
    assert any("format slot" in r for r in rep)


def test_progressive_scrub_drops_the_sentence_not_the_slot():
    block = {"title": "L'équipe", "parts": [{"t": "text", "text": "Léa, ancienne cheffe de projet chez <entreprise>. "
                                                                 "Elle dirige le produit."}]}  # fmt: skip
    progressive.scrub(block)
    assert block["parts"][0]["text"] == "Elle dirige le produit."


def test_symbols_in_chevrons_are_content():
    """Review 10/12/2026: « <=> » and « <-> » were cut out of maths and logic courses as slots."""
    for t in ("Le symbole <=> signifie équivalence logique.", "L'opérateur <-> relie deux sommets du graphe.",
              "En Python, a <> b est l'ancienne écriture de a != b.", "Le vaisseau <|> la comparaison."):
        assert placeholders.drop_inner(t) == t and not placeholders.inner_slot(t), t
    assert placeholders.drop_inner("Voir <...> la suite du rapport ici.") == "Voir la suite du rapport ici."


def test_a_slot_in_the_middle_of_a_sentence_drops_the_sentence():
    """Review 10/12/2026: « chez, puis directeur », « produit MW par an », « Contact: pour toute question »."""
    cases = {
        "Paul, chef de projet chez <entreprise>, puis directeur. Il a dix ans de métier.": "Il a dix ans de métier.",
        "Le parc produit <nombre> MW par an. Il est en mer.": "Il est en mer.",
        "Contact : <email> pour toute question. Merci de votre aide.": "Merci de votre aide.",
        "Le parc produit <nombre> par an. Il est en mer.": "Il est en mer.",
    }
    for t, want in cases.items():
        assert placeholders.drop_inner(t) == want, t
    # a slot the sentence stands without, mid-sentence, is cut out alone
    said = placeholders.drop_inner("Le projet <nom> vise à réduire les déchets.")
    assert said == "Le projet vise à réduire les déchets."


def test_no_chart_of_the_request_without_a_figure():
    item = progressive.Item(title="Le marché", intent="la taille du marché", visual="chart", data="request")
    o = progressive.Outline(kind="deck", title="Pitch", items=[item])
    got = progressive.Gathered()
    msg = progressive.write_message(o, 0, "fais un pitch pour Ecobox", "fr", got, free=True)
    assert "<nombre>" not in msg and "::: chart" not in msg
    msg = progressive.write_message(o, 0, "pitch : 120 clients, 40 k€ de revenus", "fr", got, free=True)
    assert "::: chart" in msg


def test_the_4b_prompt_keeps_its_chart_request():
    """The 4B prompt is unchanged (scripts/canvas_4b_fingerprint.py renders this item): its slots are scrubbed on
    output (_clean, _Run), never asked differently."""
    item = progressive.Item(title="Le marché", intent="la taille du marché", visual="chart", data="request")
    o = progressive.Outline(kind="deck", title="Pitch", items=[item])
    msg = progressive.write_message(o, 0, "fais un pitch pour Ecobox", "fr", progressive.Gathered())
    assert "::: chart" in msg
