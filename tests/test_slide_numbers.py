"""One numbering a person sees (audit 03/12/2026): a deck's cover is slide 1, as the panel, the slide footer
(« 3 / 8 »), the card's count and the exported .pptx show it; a document's sections start at 1. The words read, the
operations, the sentences, the counts, the chips and the model's prompts all use it. Also the small points of the
same audit: « 3 diapos » in the demo, a chart named by a pronoun, the quota line, « vers un ordinateur »."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from birds.canvas import intent, intents, patch, turn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_slide_numbers as B  # noqa: E402


def _canvas(doc: dict) -> dict:
    return {"aid": "a" + "1" * 12, "version": 1, "doc": doc, "open": True}


def test_the_numbers_shown_start_after_a_decks_cover_and_at_one_in_a_document():
    deck, doc = B._deck(), B._doc()
    assert patch.first_no(deck) == 2 and patch.first_no(doc) == 1
    assert patch.shown_count(deck) == 7 and patch.shown_count(doc) == 4
    assert patch.refs("la diapo 3", deck) == ["b2"] and patch.refs("la section 3", doc) == ["b3"]
    assert patch.refs("la diapo 1", deck) == [] and patch.cover_said("la diapo 1", deck)
    assert patch.refs("la première diapo", deck) == [] and patch.cover_said("la première diapo", deck)
    assert patch.refs("la dernière diapo", deck) == ["b6"] and patch.refs("la diapo 8", deck) == []
    assert patch.refs("les slides 2 à 4", deck) == ["b1", "b2", "b3"]
    assert not patch.cover_said("la section 1", doc) and patch.refs("la première section", doc) == ["b1"]
    assert patch.cover_said("enlève la photo de couverture", deck)
    assert not patch.cover_said("« diapo 1 » est un bon titre", deck)  # words in quotes are a title, not a number


def test_the_js_slide_footer_and_the_server_count_the_same_way():
    js = (ROOT / "birds/web/static/canvas.js").read_text("utf-8")
    assert "export const slideNo = (index) => index + 2;" in js
    deck = B._deck()
    assert [patch.shown_no(deck, i) for i in range(3)] == [2, 3, 4]
    pics = (ROOT / "birds/web/static/canvas-pictures.js").read_text("utf-8")
    assert 'doc?.kind === "deck" ? 2 : 1' in pics  # the « images manquantes » chip numbers its slides the same way


@pytest.mark.parametrize("case", B.CASES, ids=[c[0] for c in B.CASES])
def test_a_numbered_edit_hits_the_slide_shown_and_says_its_number(case):
    hit, said, got = B.run_case(case)
    assert hit and said, got


def test_the_sentences_and_the_counts_after_a_change_number_as_shown():
    for name, ok, sentence in B.describe_cases():
        assert ok, (name, sentence)


def test_the_cover_is_never_deleted_and_the_other_slides_are_one_click_away():
    p = turn.plan("Supprime la diapo 1", _canvas(B._deck()), "fr")
    assert p.mode == "ask" and not p.ops and "couverture" in p.said
    labels = [c["label"] for c in p.chips]
    assert labels[0] == "Supprimer la diapo 2 « Contexte »" and "Retirer la photo de couverture" in labels
    assert next(c for c in p.chips if c["label"] == "Changer le titre")["kind"] == "fill"
    # the chip is read back as the slide it names
    q = turn.plan(p.chips[0]["prompt"], _canvas(B._deck()), "fr")
    assert q.mode == "direct" and q.ops == [{"op": "delete", "id": "b1"}] and "Diapositive 2" in q.said
    # « ajoute une diapo après la couverture »: right after it
    assert patch._default_after(B._deck(), "ajoute une diapo après la couverture") == "start"


def test_the_models_prompts_carry_the_numbers_the_person_sees():
    deck = B._deck()
    p = turn.Plan("patch", "deck", "a" + "1" * 12, deck, 1)
    msg = turn.turn_message(p, "raccourcis la diapo 3", "fr")
    assert "diapo 1 = la couverture (@title, @subtitle), diapo 2 = [b1], diapo 3 = [b2]" in msg
    assert "slide 3 = [b2]" in turn.turn_message(p, "shorten slide 3", "en")
    doc = turn.Plan("patch", "doc", "a" + "1" * 12, B._doc(), 1)
    assert "section 2 = [b2]" in turn.turn_message(doc, "raccourcis la section 2", "fr")
    out = intent.outline(deck)
    assert out.splitlines()[0].startswith("(couverture · diapo 1") and "b2 · diapo 3 · " in out
    assert "b2 · slide 3 · " in intent.outline(deck, lang="en")
    system = intent.messages("Mets la diapo 3 en deux colonnes", deck)[0]["content"]
    assert "la couverture est la diapo 1" in system and '"target":"b2"' in system
    # the router's view and the read-only text of the deck count and number as the card
    assert "(7 diapositives, couverture comprise" in turn.describe({"doc": deck, "version": 1}, "fr")


def test_the_deck_text_the_model_reads_numbers_its_slides_as_shown(tmp_path):
    from birds.web import canvas_web

    paths = canvas_web.materialize({"doc": B._deck()}, tmp_path)
    text = (tmp_path / paths[0]).read_text("utf-8")
    assert "<!-- Diapositive 1 : couverture -->" in text and "<!-- Diapositive 3 -->\n# [b2] Enjeux" in text


def test_a_move_or_swap_by_bare_numbers_is_an_edit_of_the_open_deck():
    assert intents.edit_ask("Inverse la 3 et la 4", "deck") and intents.edit_ask("Déplace la 3 après la 5", "deck")
    assert not intents.edit_ask("Déplace la réunion de 14 h à 16 h", "deck")


def test_the_design_training_labels_follow_the_numbers_shown():
    import build_tools_mix as M

    got = M.design_intent_records(0)
    for r in got["train"] + got["eval"]:
        words = r["messages"][1]["content"].rsplit("\n", 1)[-1].split(":", 1)[1].strip()
        m = re.search(r"\b(?:diapo(?:sitive)?|slide)\s+(\d)", words)
        if not m:
            continue
        label = json.loads(r["messages"][-1]["content"])
        assert label.get("target") == f"b{int(m.group(1)) - 1}", (words, label)


# ------------------------------------------------------------------ the small points of the same audit


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from birds.web.backends import DemoBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    app = create_app(Settings(rate_limit=0), demo=DemoBackend(delay=0))
    with TestClient(app) as c:
        yield c


def _sse(r) -> list[dict]:
    return [json.loads(ln[5:]) for ln in r.text.splitlines() if ln.startswith("data:") and ln[5:].strip().startswith("{")]


def _post(c, messages: list[dict], canvas: dict | None = None) -> list[dict]:
    body = {"messages": messages, "lang": "fr", **({"canvas": canvas} if canvas else {})}
    return _sse(c.post("/api/chat", headers={"X-Bird-Mode": "demo"}, json=body))


def _answer(evs: list[dict]) -> dict:
    return next(e for e in reversed(evs) if e.get("type") == "answer")


def test_the_demo_keeps_the_count_asked(client):
    evs = _post(client, [{"role": "user", "content": "Fais une présentation sur le vélo en ville en 3 diapos"}])
    final = next(e for e in reversed(evs) if e.get("type") == "canvas" and e.get("phase") == "final")
    assert len(final["doc"]["blocks"]) == 3  # three content slides, the cover besides (as the real plan makes it)
    text = _answer(evs)["content"]
    assert "4 diapositives" in text and "une couverture et 3 diapositives de contenu" in text
    evs = _post(client, [{"role": "user", "content": "3 diapos sur le compostage"}])
    assert "3 diapositives" in _answer(evs)["content"]
    from birds.canvas import convert

    assert convert.subject("Rédige un rapport sur le vélo en 2 sections") == "Le vélo"


def test_the_demo_deletes_the_slide_shown_and_counts_as_the_card(client):
    evs = _post(client, [{"role": "user", "content": "Fais une présentation sur le vélo en ville"}])
    doc = next(e for e in reversed(evs) if e.get("type") == "canvas" and e.get("phase") == "final")["doc"]
    third = doc["blocks"][1]  # slide 3 on screen: the cover, then the first block, then this one
    evs = _post(client, [{"role": "user", "content": "Supprime la diapo 3"}], _canvas(doc))
    final = next(e for e in reversed(evs) if e.get("type") == "canvas" and e.get("phase") == "final")
    assert third["id"] not in [b["id"] for b in final["doc"]["blocks"]]
    shown = len(final["doc"]["blocks"]) + 1
    assert _answer(evs)["content"].startswith(f"Diapositive 3 (« {third['title']} ») supprimée : la présentation "
                                              f"compte maintenant {shown} diapositives.")  # fmt: skip


def test_a_chart_named_by_a_pronoun_is_an_edit_said_when_it_cannot_be_made(client):
    from birds.harness import chartedit

    first_ask = "Fais un graphique des ventes : Nord 120, Sud 135, Est 160, Ouest 150"
    first = _post(client, [{"role": "user", "content": first_ask}])
    ans = _answer(first)
    (spec,) = ans["charts"]
    hist = [{"role": "user", "content": first_ask},
            {"role": "assistant", "content": ans["content"], "memo": ans["memo"], "chart": spec}]  # fmt: skip
    prev = chartedit.previous_chart(hist)
    for words in ("Mets-le en violet fluo à paillettes", "Make it sparkly neon purple"):
        assert chartedit.edit_ask(words, prev), words
        got = _answer(_post(client, hist + [{"role": "user", "content": words}]))
        assert "je lis les changements simples" in got["content"] and len(got["charts"]) == 1, got["content"][:120]
        assert "Je suis **Bird**" not in got["content"]
    # the pronoun taken elsewhere (a file, a format, code, a language, new figures): never the chart's refusal
    for words in ("Envoie-le à Paul", "Mets-le dans la présentation", "Fais-moi un résumé", "Fais-le en Excel",
                  "Make it a PDF", "Fais-le en Python", "Mets-le en anglais", "Change-le pour 2023", "Mets-le en PNG"):
        assert not chartedit.edit_ask(words, prev), words


def test_the_one_before_the_last_is_read_as_shown():
    from birds.canvas import patch

    deck = {"kind": "deck", "blocks": [{"id": f"b{i}", "title": str(i)} for i in range(1, 5)]}
    doc = {**deck, "kind": "doc"}
    for words in ("Supprime l'avant-dernière diapo", "Supprime l’avant-dernière slide", "Delete the penultimate slide",
                  "Delete the second to last slide", "Delete the second-to-last slide"):
        assert patch.refs(words, deck) == ["b3"], words
    assert patch.refs("Supprime l'avant-dernière section", doc) == ["b3"]
    assert patch.refs("Supprime la dernière diapo", deck) == ["b4"]
    one = {"kind": "deck", "blocks": [{"id": "b1", "title": "x"}]}
    assert patch.refs("Supprime l'avant-dernière diapo", one) == []  # the cover: never another slide


def test_the_deck_text_the_model_reads_speaks_its_language(tmp_path):
    from birds.web import canvas_web

    for lang, cover, unit in (("fr", "Diapositive 1 : couverture", "Diapositive 2"), ("en", "Slide 1: cover", "Slide 2")):
        doc = {"kind": "deck", "lang": lang, "title": "T", "subtitle": "S",
               "blocks": [{"id": "b1", "title": "A", "parts": []}]}  # fmt: skip
        ws = tmp_path / lang
        (path,) = canvas_web.materialize({"doc": doc}, ws)
        text = (ws / path).read_text(encoding="utf-8")
        assert cover in text and f"<!-- {unit} -->" in text, text


def test_the_cover_chip_changes_the_title_it_promises():
    deck = B._deck()
    p = turn.plan("Supprime la diapo 1", _canvas(deck), "fr")
    fill = next(c for c in p.chips if c.get("kind") == "fill")
    q = turn.plan(fill["prompt"] + "Bilan 2026", _canvas(deck), "fr")
    assert q.mode == "direct" and q.ops == [{"op": "meta", "title": "Bilan 2026"}]
    assert q.said == "Titre : « Le vélo en ville » → « Bilan 2026 »."
    en = turn.plan("Delete slide 1", _canvas(deck), "en")
    fill = next(c for c in en.chips if c.get("kind") == "fill")
    assert turn.plan(fill["prompt"] + "Summary", _canvas(deck), "en").ops == [{"op": "meta", "title": "Summary"}]
    assert patch.direct_ops("Renomme le document en Rapport final", B._doc()) == (
        [{"op": "meta", "title": "Rapport final"}], "retitle")
    assert patch.direct_ops("Renomme la diapo 3 en Bilan", deck)[0] == [{"op": "retitle", "id": "b2", "title": "Bilan"}]
    for wish in ("Change le titre de la présentation en quelque chose de plus percutant",
                 "Change the deck's title to something catchier", "Change le titre de la présentation"):
        assert patch.direct_ops(wish, deck) is None, wish  # a wish: the model writes the title
