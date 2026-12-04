"""The format's slots never reach a reader (birds/canvas/placeholders.py): the two screenshots of 04/12/2026
(askbird.io, « dans les slides beaucoup de bug et toujours les références mal affichées »), replayed."""

from __future__ import annotations

import json
from pathlib import Path

from birds.canvas import citations, dsl, placeholders, turn

ROOT = Path(__file__).resolve().parents[1]

# screenshot 1: cards with chevrons, an empty card holding « [1] », an initial « < »
CARDS = """---
title: La CSRD en bref
---
# Qui est concerné
::: cards
Entreprises : <Elles couvrent les entreprises cotées ou non> [1]
<Grandes entreprises> : plus de 250 salariés [1]
 : [1]
[1]
:::
"""

# screenshot 2: « Ce qui change », the format's header row, a point said twice, « [1] » with no source
COMPARE = """---
title: La CSRD
---
# Ce qui change
::: compare
<option A> | <option B>
Un rapport extra-financier volontaire et hétérogène, sans audit [1] | Un rapport de durabilité normé ESRS et audité [1]
Un rapport extra-financier volontaire et hétérogène, sans audit [1] | <point B>
:::
"""


def _deck(text: str, sources: list[dict] | None = None) -> dict:
    doc = dsl.parse(text, "deck", "fr")
    if sources is not None:
        citations.attach(doc, sources, "deck")
    turn.finish_doc(doc, "deck", "présentation sur la CSRD", "fr")
    return dsl.validate(doc)


def _texts(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False)


def test_cards_unwrapped_and_empty_card_dropped():
    doc = _deck(CARDS, [{"n": 1, "url": "https://eur-lex.europa.eu/csrd", "title": "Directive CSRD",
                         "domain": "eur-lex.europa.eu"}])
    slide = next(b for b in doc["blocks"] if b["title"] == "Qui est concerné")
    cards = next(p for p in slide["parts"] if p["t"] == "cards")["items"]
    assert [c["title"] for c in cards] == ["Entreprises", "Grandes entreprises"]
    assert cards[0]["text"] == "Elles couvrent les entreprises cotées ou non [1]"
    assert all(c["title"][:1].isalnum() for c in cards)  # the initial drawn from it is a letter
    assert "<" not in _texts(doc) and ">" not in _texts(doc).replace("->", "")


def test_compare_slot_header_downgraded_and_repeated_point_kept_once():
    doc = _deck(COMPARE)  # no source read: « [1] » points nowhere
    slide = next(b for b in doc["blocks"] if b["title"] == "Ce qui change")
    assert not any(p["t"] == "compare" for p in slide["parts"])
    items = [x for p in slide["parts"] if p["t"] == "list" for x in p["items"]]
    assert items == ["Un rapport extra-financier volontaire et hétérogène, sans audit",
                     "Un rapport de durabilité normé ESRS et audité"]
    assert "[1]" not in _texts(doc) and "<option" not in _texts(doc) and "<point" not in _texts(doc)


def test_marker_with_a_source_kept_without_removed():
    doc = _deck(COMPARE, [{"n": 1, "url": "https://example.org/csrd", "title": "CSRD", "domain": "example.org"}])
    slide = next(b for b in doc["blocks"] if b["title"] == "Ce qui change")
    items = [x for p in slide["parts"] if p["t"] == "list" for x in p["items"]]
    assert items[0].endswith(" [1]") and len(items) == 2
    assert doc["blocks"][-1]["title"] == "Sources"
    assert doc["blocks"][-1]["parts"][0]["items"][0].startswith("[1] CSRD")  # the list of sources left as is
    raw = dsl.parse("# A\n- Un fait [1]\n- Un autre [7]\n", "deck", "fr")
    raw["sources"] = [{"n": 1}]
    placeholders.clean(raw)
    assert raw["blocks"][0]["parts"][0]["items"] == ["Un fait [1]", "Un autre"]


def test_compare_header_row_copied_above_the_real_one():
    # live (docs/measures/deck-eval-2026-11-28-after3.json): the format's row, then the model's own titles
    doc = dsl.parse("# Hier et aujourd'hui\n::: compare\n<option A> | <option B>\nL'Orient-Express | Les trains de "
                    "nuit modernes\nLuxe exclusif | Tarifs accessibles\nVitesse lente | Réseau européen\n:::\n",
                    "deck", "fr")
    placeholders.clean(doc)
    cmp_ = doc["blocks"][0]["parts"][0]
    assert cmp_["t"] == "compare"
    assert [c["title"] for c in cmp_["columns"]] == ["L'Orient-Express", "Les trains de nuit modernes"]
    assert cmp_["columns"][0]["items"] == ["Luxe exclusif", "Vitesse lente"]


def test_slots_everywhere_dropped_content_kept():
    doc = dsl.parse("---\ntitle: <titre>\n---\n# <titre de la diapositive>\n- <point court>\n- Vrai point\n"
                    "::: timeline\n<date> : <étape>\n2026 : Entrée en vigueur\n:::\n"
                    "::: kpi\n<chiffre> | <ce qu'il mesure>\n50 000 | entreprises concernées\n:::\n"
                    '::: image query="<2 à 4 mots en anglais pour chercher une photo>"\n:::\n'
                    "# Étapes\n::: steps\n<étape> : Cadrer le périmètre\n</étape>\n:::\n", "deck", "fr")
    placeholders.clean(doc)
    assert doc["title"] == ""
    s = _texts(doc)
    for slot in ("<titre", "<point", "<date>", "<étape>", "</étape>", "<chiffre>", "<2 à 4"):
        assert slot not in s
    assert "Vrai point" in s and "Entrée en vigueur" in s and "50 000" in s and "Cadrer le périmètre" in s
    assert not any(p["t"] == "image" for b in doc["blocks"] for p in b["parts"])


def test_names_and_sentences_in_chevrons_are_content():
    assert placeholders.unwrap("<Bird>") == ("Bird", "unwrapped")
    assert placeholders.unwrap("<pollinisation naturelle>") == ("pollinisation naturelle", "unwrapped")
    assert placeholders.unwrap("<option A>") == ("", "slot")
    assert placeholders.unwrap("<point B> [2]") == ("", "slot")
    assert placeholders.unwrap("<…>") == ("", "slot")
    assert placeholders.unwrap("<nom>") == ("", "slot")
    assert placeholders.unwrap("Un texte avec <b> au milieu") == ("Un texte avec <b> au milieu", "")
    assert placeholders.unwrap("x < y et y > z")[1] == ""


def test_document_footnotes_kept_dead_calls_removed():
    doc = dsl.parse("# Contexte\nUn fait sourcé.[^1] Un autre.[^4] Et [2].\n\n[^1]: Source réelle\n", "doc", "fr")
    placeholders.clean(doc)
    assert doc["blocks"][0]["parts"][0]["text"] == "Un fait sourcé.[^1] Un autre. Et."


def test_clean_is_idempotent_and_leaves_good_decks_alone():
    good = dsl.parse("# Méthode\n::: compare\nAvant | Après\nOutils dispersés | Un seul espace\n:::\n"
                     "# Équipe\n::: cards\nAlice : produit\nBruno : données\n:::\n", "deck", "fr")
    before = dsl.clone(good)
    assert placeholders.clean(good) == []
    assert good == before
    assert placeholders.clean(good) == []


def test_live_measures_no_leak_after_the_net():
    """Every deck and document recorded live in docs/measures: what a reader saw wrong, before and after."""
    before = after = 0
    for f in sorted((ROOT / "docs" / "measures").glob("*.json")):
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        for r in rows if isinstance(rows, list) else []:
            raw = r.get("raw") if isinstance(r, dict) else None
            if not isinstance(raw, str) or "\n# " not in raw:
                continue
            doc = dsl.parse(dsl.split_answer(raw)[1], "deck", "fr")
            before += placeholders.leaks(doc)
            placeholders.clean(doc)
            after += placeholders.leaks(doc)
    assert before > 0 and after == 0


def test_the_format_shows_examples_not_slots_for_text_blocks():
    """The blocks a model copied as is (« <option A> | <option B> ») are shown by a concrete example (FR and EN)."""
    from birds.canvas import progressive

    for lg in ("fr", "en"):
        spec = turn.SPEC["deck"][lg]
        hints = "".join(progressive.VISUAL_HINT[lg][k] for k in ("compare", "cards", "steps", "timeline"))
        for block in ("compare", "cards", "steps", "timeline"):
            body = spec.split(f"::: {block}\n", 1)[1].split(":::", 1)[0]
            assert "<" not in body and body.count("\n") >= 2
        assert "<" not in hints
    assert placeholders.is_slot("option A") and placeholders.is_slot("ce qu'on y fait")
