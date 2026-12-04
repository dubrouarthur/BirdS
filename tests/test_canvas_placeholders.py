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
    # every card cites the one source: it is said once, in the slide's footer (citations.attach, decks-docs-quality)
    assert cards[0]["text"] == "Elles couvrent les entreprises cotées ou non" and slide["cite"] == [1]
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
    assert doc["blocks"][-1]["title"] == "Sources" and doc["blocks"][-1]["role"] == "sources"
    assert doc["blocks"][-1]["parts"][0]["items"] == ["CSRD — example.org"]  # the list of sources left as is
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


# ---- review of 04/12/2026: what the net must never take for a slot, a repeat or a citation


def test_compare_keeps_its_rows_a_cell_like_its_neighbour_is_not_a_repeat():
    doc = dsl.parse("# Offres\n::: compare\nOffre Libre | Offre Pro\nSupport e-mail | Support e-mail\nOui | Non\n"
                    "Oui | Oui\n10 Go | 50 Go\nOui | Non\n:::\n", "deck", "fr")
    repairs = placeholders.clean(doc)
    cols = doc["blocks"][0]["parts"][0]["columns"]
    assert [c["title"] for c in cols] == ["Offre Libre", "Offre Pro"]
    assert cols[0]["items"] == ["Support e-mail", "Oui", "Oui", "10 Go"]  # the whole row said twice: once
    assert cols[1]["items"] == ["Support e-mail", "Non", "Oui", "50 Go"]
    assert repairs == ["repeated row removed (1)"]


def test_compare_with_slot_cells_keeps_its_rows_in_line():
    doc = dsl.parse("# Offres\n::: compare\nAvant | Après\n<point A> | Un seul espace\nDes outils épars | <point B>\n"
                    "Lent | Rapide\n:::\n", "deck", "fr")
    placeholders.clean(doc)
    cols = doc["blocks"][0]["parts"][0]["columns"]
    assert cols[0]["items"] == ["", "Des outils épars", "Lent"]
    assert cols[1]["items"] == ["Un seul espace", "", "Rapide"]


def test_a_compared_point_is_never_taken_for_the_column_titles():
    doc = dsl.parse("# S\n::: compare\n<option A> | <option B>\nPrix bas | Prix élevé\nQualité moyenne | Qualité haute\n"
                    ":::\n", "deck", "fr")
    placeholders.clean(doc)
    part = doc["blocks"][0]["parts"][0]
    assert part["t"] == "list" and "Prix bas" in part["items"] and "Qualité haute" in part["items"]
    doc = dsl.parse("# S\n::: compare\n<option A> | <option B>\n2024 | 2026\nUn | Deux\n:::\n", "deck", "fr")
    placeholders.clean(doc)
    assert doc["blocks"][0]["parts"][0]["t"] == "list"


def test_brackets_that_are_not_citations_are_left_alone():
    cases = {
        "Il a dit [sic] que": "Il a dit [sic] que",
        "Tâche [x] faite": "Tâche [x] faite",
        "Version [beta]": "Version [beta]",
        "[A] Option": "[A] Option",
        "Matrice M[2] [1]": "Matrice M[2]",
        "Utiliser `arr[i]` et `a[1]`": "Utiliser `arr[i]` et `a[1]`",
        "Voir [ici](https://example.com)": "Voir [ici](https://example.com)",
        "Lien [1](https://example.com) seul": "Lien [1](https://example.com) seul",
        "Fait sans source [3]": "Fait sans source",
    }
    for raw, want in cases.items():
        doc = dsl.parse(f"# S\n- {raw}\n- Autre point\n", "deck", "fr")
        placeholders.clean(doc)
        assert doc["blocks"][0]["parts"][0]["items"][0] == want, raw
    doc = dsl.parse("# Note\nCode `x[i]` et `y[2]`, texte [3].\n", "doc", "fr")
    placeholders.clean(doc)
    assert doc["blocks"][0]["parts"][0]["text"] == "Code `x[i]` et `y[2]`, texte."


def test_html_tags_and_variables_are_content_slots_in_words_are_not():
    doc = dsl.parse('# Les balises\n- <header>\n- </div>\n- <a>\n- <x>\n- <div class="hero">\n', "deck", "fr")
    placeholders.clean(doc)
    assert doc["blocks"][0]["parts"][0]["items"] == ["<header>", "</div>", "<a>", "<x>", '<div class="hero">']
    for slot in ("<nom de la rue>", "<ce qu'il coûte>", "<what it measures>", "<option C>", "<xx>", "<étape suivante>"):
        assert placeholders.unwrap(slot) == ("", "slot"), slot
    assert placeholders.unwrap("<pollinisation naturelle>") == ("pollinisation naturelle", "unwrapped")


def test_titles_that_were_slots_are_never_left_blank():
    doc = dsl.parse("# <Titre>\n\n## <titre>\n- Point un\n- Point deux\n", "deck", "fr")
    turn.finish_doc(doc, "deck", "fais une présentation sur le vélo", "fr")
    assert doc["title"] == "Le vélo"
    assert all(b["title"] for b in doc["blocks"])
    assert "<" not in _texts(doc)


def test_the_progressive_preview_is_cleaned_while_it_is_written():
    from birds.canvas import progressive

    sent: list[dict] = []

    class Env:
        aid, kind, pause = "a1", "deck", 0

        def emit(self, ev: dict) -> None:
            sent.append(ev)

    pipe = progressive.Pipeline.__new__(progressive.Pipeline)
    pipe.env = Env()
    doc = dsl.parse("# Ce qui change\n::: compare\n<option A> | <option B>\nUn rapport audité [1] | <point B>\n:::\n"
                    "# Qui\n::: cards\n<nom> : <description courte>\nPME : dès 2026 [1]\n:::\n", "deck", "fr")
    before = dsl.clone(doc)
    pipe.snapshot(doc)
    shown = json.dumps(sent[-1]["doc"], ensure_ascii=False)
    assert "option A" not in shown and "<" not in shown and "description courte" not in shown
    assert "[1]" in shown  # the sources are listed at the end: the final pass decides
    assert doc == before  # the document being written is left as it is


def test_a_row_said_again_with_a_slot_cell_is_a_repeat():
    """The owner's CSRD « Ce qui change »: the format's header, the real one, then the first row again with
    « <point B> » for its second cell: shown once, the rows that differ kept in line."""
    doc = dsl.parse("# Ce qui change\n::: compare\n<option A> | <option B>\nAvant : NFRD | Après : CSRD\n"
                    "Sans audit [1] | Audité [1]\nEnviron 11 700 entreprises [2] | Près de 50 000 [2]\n"
                    "Sans audit [1] | <point B>\n:::\n", "deck", "fr")
    doc["sources"] = [{"n": 1}, {"n": 2}]
    placeholders.clean(doc)
    cols = doc["blocks"][0]["parts"][0]["columns"]
    assert [c["title"] for c in cols] == ["Avant : NFRD", "Après : CSRD"]
    assert cols[0]["items"] == ["Sans audit [1]", "Environ 11 700 entreprises [2]"]
    assert cols[1]["items"] == ["Audité [1]", "Près de 50 000 [2]"]


def test_a_key_figure_of_the_format_turned_into_a_point_is_dropped():
    """dsl.settle_kpi makes « <chiffre> | <ce qu'il mesure> » a point « <ce qu'il mesure> : <chiffre> »: each side is
    read as a field, so the slot point goes and a real one keeps its words."""
    doc = dsl.parse("# A\n::: kpi\n<chiffre> | <ce qu'il mesure>\n50 000 | entreprises concernées\n:::\n"
                    "- <Pays> : France\n", "deck", "fr")
    placeholders.clean(doc)
    s = _texts(doc)
    assert "<" not in s and "chiffre" not in s and "50 000" in s and "Pays : France" in s
    assert placeholders.leaks({"blocks": [{"parts": [{"t": "list", "items": ["<nom> : <chiffre>"]}]}]}) == 1


def _sources(n: int) -> list[dict]:
    return [{"n": i, "title": f"Rapport {i}", "site": "europa.eu", "domain": "europa.eu", "licence": "CC BY 4.0",
             "url": f"https://europa.eu/r{i}"} for i in range(1, n + 1)]  # fmt: skip


def test_the_sources_slides_are_a_record_the_net_never_touches():
    """Role « sources » (whatever its title) and « Sources (suite) » / « Sources (cont.) »: their rows are left as
    the harness wrote them (merge of fix/deck-placeholders with feat/decks-docs-quality, 04/12/2026)."""
    doc = {"kind": "deck", "title": "CSRD", "sources": _sources(8), "blocks": [
        {"id": "b1", "title": "Ce qui change", "parts": [{"t": "list", "items": ["Un fait [1]", "Un autre [2]"]}]},
        *citations.sources_blocks({"blocks": []}, _sources(8), "fr"),
        {"id": "b9", "title": "Sources (cont.)", "parts": [{"t": "list", "items": ["[42] Annexe <option A>"]}]},
        {"id": "b10", "role": "sources", "title": "Pour aller plus loin",
         "parts": [{"t": "list", "items": ["<Rapport> — site [77]"]}]},
    ]}  # fmt: skip
    doc["blocks"][1]["parts"][0]["items"][0] += " [99]"  # a row of the record, never a call to check
    before = json.loads(json.dumps(doc["blocks"][1:]))
    assert [b["title"] for b in before[:2]] == ["Sources", "Sources (suite)"]
    placeholders.clean(doc)
    assert doc["blocks"][1:] == before
    assert all(placeholders.is_sources(b) for b in doc["blocks"][1:])
    assert not placeholders.is_sources(doc["blocks"][0])


def test_an_edit_turn_refreshes_the_sources_after_the_net_keeping_valid_markers():
    """canvas_web: patch.apply_all, then placeholders.clean, then citations.refresh. A dead « [7] » goes, every
    marker a listed source answers stays (as a chip, or as the slide's footer when it is the only one)."""
    base = {"kind": "deck", "title": "CSRD", "sources": _sources(2), "blocks": [
        {"id": "b1", "title": "Ce qui change", "parts": [{"t": "compare", "columns": [
            {"title": "Avant", "items": ["NFRD : 500 entreprises [1]", "Pas d'audit [2]"]},
            {"title": "Après", "items": ["CSRD : 50 000 entreprises [1] [7]", "Audit obligatoire [2]"]}]}]},
        {"id": "b2", "title": "Qui est concerné", "parts": [{"t": "list", "items": [
            "Grandes entreprises [1]", "<option A>", "PME cotées [1] [7]"]}]},
    ]}  # fmt: skip
    base["blocks"] += citations.sources_blocks(base, _sources(2), "fr")
    doc = json.loads(json.dumps(base))
    placeholders.clean(doc)
    citations.refresh(doc, base)
    compare = doc["blocks"][0]["parts"][0]
    assert compare["columns"][1]["items"] == ["CSRD : 50 000 entreprises [1]", "Audit obligatoire [2]"]
    assert compare["columns"][0]["items"] == ["NFRD : 500 entreprises [1]", "Pas d'audit [2]"]
    assert "cite" not in doc["blocks"][0]  # two sources on one slide: the chips stay
    assert doc["blocks"][1]["parts"][0]["items"] == ["Grandes entreprises", "PME cotées"]
    assert doc["blocks"][1]["cite"] == [1]  # one source said once, in the footer
    assert doc["blocks"][-1]["role"] == "sources" and len(doc["blocks"][-1]["parts"][0]["items"]) == 2
    src = (ROOT / "birds/web/canvas_web.py").read_text(encoding="utf-8")
    at = src.index("placeholders.clean(doc, repairs)  # an edit")
    assert at < src.index("citations.refresh(doc, p.base)", at)


def test_the_writing_pass_keeps_a_card_name_in_chevrons():
    """progressive.scrub ran before the net and dropped « <Grandes entreprises> » whole (a 2-40 character « <…> »
    was a note): the card lost its name and showed a plain dot. The net decides now, the same in both passes."""
    from birds.canvas import progressive

    block = {"id": "b1", "title": "Qui est concerné", "parts": [{"t": "cards", "items": [
        {"title": "<Grandes entreprises>", "text": "plus de 250 salariés [1]"},
        {"title": "<étape>", "text": "<ce qu'on y fait>"},
        {"title": "Pays tiers", "text": "à partir de 2028 <date> [2]"}]}]}  # fmt: skip
    progressive.scrub(block)
    items = block["parts"][0]["items"]
    assert items == [{"title": "Grandes entreprises", "text": "plus de 250 salariés [1]"},
                     {"title": "Pays tiers", "text": "à partir de 2028 [2]"}]  # fmt: skip
