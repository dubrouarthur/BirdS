"""Exchanges that ended in a dead end (audit « échanges parfaits », 02/12/2026): each test replays one of them."""

from __future__ import annotations

import pytest

from birds.canvas import dsl, patch, turn


def _deck():
    from scripts.canvas_eval import BASE_DECK

    return dsl.parse(BASE_DECK, "deck", "fr")


# ---- 1. « supprime les diapositives 1 à 4 » deleted slide 1 only and said « C'est supprimé. »


@pytest.mark.parametrize(
    "words,ids",
    [
        # numbered as shown: the cover is slide 1, so slides 2 to 4 are the first three blocks
        ("supprime les diapos 2 à 4", ["b1", "b2", "b3"]),
        ("delete slides 2-4", ["b1", "b2", "b3"]),
        ("delete slides 2 through 4", ["b1", "b2", "b3"]),
        ("supprime les slides 2 à 5", ["b1", "b2", "b3", "b4"]),
        ("supprime les diapos de 2 à 4", ["b1", "b2", "b3"]),
        ("supprime la diapositive 2 et la 3", ["b1", "b2"]),
        ("supprime les diapositives 3, 4, 5 et 6", ["b2", "b3", "b4", "b5"]),
        ("supprime la diapo 3", ["b2"]),
    ],
)
def test_direct_delete_covers_ranges_and_lists(words, ids):
    ops, what = patch.direct_ops(words, _deck())
    assert what == "delete" and [o["id"] for o in ops] == ids


@pytest.mark.parametrize("words", ["supprime les diapos 2 à 9", "supprime la diapo 3 et la 9"])
def test_direct_delete_never_partial_when_a_number_is_out_of_reach(words):
    assert patch.direct_ops(words, _deck()) is None


@pytest.mark.parametrize("words", ["supprime les diapositives 1 à 4", "supprime les diapositives 1, 2, 3 et 4"])
def test_a_delete_that_names_the_cover_is_said_with_the_rest_one_click_away(words):
    # the cover (slide 1) is never deleted: said, and the slides that can go are a chip, never a partial change
    canvas = {"aid": "a0123456789ab", "version": 2, "doc": _deck(), "open": True}
    p = turn.plan(words, canvas, "fr")
    assert p.mode == "ask" and not p.ops and "couverture" in p.said
    assert p.chips[0] == {"label": "Supprimer les diapos 2 à 4", "prompt": "Supprime les diapos 2 à 4"}
    assert patch.direct_ops(p.chips[0]["prompt"], _deck())[0] == [{"op": "delete", "id": i} for i in ("b1", "b2", "b3")]


def test_direct_delete_answer_names_what_was_removed():
    d = _deck()
    canvas = {"aid": "a0123456789ab", "version": 2, "doc": d, "open": True}
    p = turn.plan("supprime les diapos 2 à 4", canvas, "fr")
    assert p.mode == "direct"
    # counted as the card counts (the cover included): six slides shown, three removed
    assert p.said == "Diapositives 2 à 4 supprimées : la présentation compte maintenant 3 diapositives."
    p = turn.plan("delete slide 4", canvas, "en")
    assert p.said == "Slide 4 (“Outils”) removed: the deck now has 5 slides."


def test_direct_theme_names_the_version_after_the_theme():
    # « v2 · Thème Nuit » in the version list, as for a theme picked by hand; the answer stays a sentence
    canvas = {"aid": "a0123456789ab", "version": 1, "doc": _deck(), "open": True}
    p = turn.plan("Passe la présentation en thème Nuit", canvas, "fr")
    assert p.mode == "direct" and p.said == "Thème appliqué : Nuit." and p.label == "Thème Nuit"
    p = turn.plan("delete slide 4", canvas, "en")
    assert p.label == "Slide 4 “Outils” removed"  # named, short (the answer keeps the full sentence: review 02/12/2026)


# ---- 2. « Voici le graphique : » over a correct table: NO_CHART threw the table away, the harness could not draw it

class Tok:
    def apply_chat_template(self, messages, tools=None, tokenize=False, add_generation_prompt=True, **kw):
        return "\n".join(str(m.get("content")) for m in messages)


BIRTHS = ("Voici le graphique de l'évolution :\n\n| Année | Naissances |\n|---|---|\n| 2020 | 735000 |\n"
          "| 2021 | 742000 |\n| 2022 | 726000 |\n| 2023 | 678000 |")  # fmt: skip


def test_a_chart_claim_over_a_table_keeps_the_table_and_the_harness_draws_it(tmp_path):
    from birds.harness import Agent, Config, FakeClient
    from birds.harness.agent import NO_CHART

    run = Agent(FakeClient([BIRTHS, BIRTHS]), Tok(), Config(workspace=tmp_path)).run(
        "fais un graphique des naissances en France 2020-2023", lang="fr")  # fmt: skip
    assert run.answer != NO_CHART["fr"] and "| 2023 | 678000 |" in run.answer
    assert "Voici le graphique" not in run.answer
    assert any(s.tool == "make_chart" for s in run.steps)


def test_a_chart_claim_without_figures_asks_one_precise_question_with_a_chip(tmp_path):
    from birds.harness import Agent, Config, FakeClient
    from birds.harness.agent import NO_CHART

    said = "Voici le graphique de l'évolution des naissances."
    run = Agent(FakeClient([said, said]), Tok(), Config(workspace=tmp_path)).run(
        "fais un graphique des naissances en France 2020-2023", lang="fr")  # fmt: skip
    assert run.answer == NO_CHART["fr"] and "Redemandez" not in run.answer
    assert run.chips and run.chips[0]["label"] == "Chercher les chiffres"
    assert "naissances en France" in run.chips[0]["prompt"]


# ---- 5. NO_FILE threw away the section the model wrote inline and asked the person to re-send it

SECTION = ("## Budget\n\nLe budget prévisionnel s'élève à 120 000 € sur deux ans : 70 000 € pour le développement, "
           "30 000 € pour la communication et 20 000 € de réserve.\n\nLa section a été ajoutée au document.")  # fmt: skip


def test_a_false_file_claim_keeps_the_content_written_and_offers_the_file(tmp_path):
    from birds.harness import Agent, Config, FakeClient

    run = Agent(FakeClient([SECTION, SECTION]), Tok(), Config(workspace=tmp_path)).run(
        "ajoute une section budget au document", lang="fr")  # fmt: skip
    assert "120 000 €" in run.answer and "ajoutée au document" not in run.answer
    assert "Redemandez" not in run.answer and "« Créer le fichier »" in run.answer
    assert run.chips == [{"label": "Créer le fichier", "prompt": "Crée le document Word avec ce contenu."}]


def test_a_bare_false_file_claim_says_so_with_the_chip(tmp_path):
    from birds.harness import Agent, Config, FakeClient
    from birds.harness.agent import NO_FILE

    claim = "Voici la diapositive 6, intégrée à votre présentation."
    run = Agent(FakeClient([claim, claim]), Tok(), Config(workspace=tmp_path)).run(
        "Ajoute une diapo sur les risques", lang="fr")  # fmt: skip
    assert run.answer == NO_FILE["fr"]
    assert run.chips[0]["prompt"] == "Crée la présentation : Ajoute une diapo sur les risques"


# ---- the server: the harness's chips reach the browser; an answer cut by length keeps its next steps


def _server(llm):
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_web import _Tok, settings

    return create_app(settings(), server_backend=HarnessBackend(llm, _Tok(), kind="completions", model="bird-test"))


def _post(app, text, messages=None):
    from fastapi.testclient import TestClient

    from tests.test_web import post_chat

    with TestClient(app) as client:
        return post_chat(client, {"messages": messages or [{"role": "user", "content": text}], "lang": "fr"})


def test_the_harness_chips_are_sent_as_suggestions(monkeypatch):
    from birds.harness import FakeClient

    monkeypatch.setenv("BIRD_NEXTSTEPS", "off")
    said = "Voici le graphique de l'évolution des naissances."
    events = _post(_server(FakeClient([said, said, said, said])), "fais un graphique des naissances en France 2020-2023")
    chips = [e for e in events if e["type"] == "suggestions"]
    assert chips and chips[0]["source"] == "harness" and chips[0]["items"][0]["label"] == "Chercher les chiffres"


def test_a_conversation_of_seventy_messages_still_gets_an_answer():
    from birds.harness import FakeClient

    llm = FakeClient(["Voici la suite."])
    many = []
    for i in range(35):
        many += [{"role": "user", "content": f"question {i}"}, {"role": "assistant", "content": f"réponse {i}"}]
    many.append({"role": "user", "content": "et la suite ?"})
    events = _post(_server(llm), "", messages=many)
    assert next(e for e in events if e["type"] == "answer")["content"].startswith("Voici la suite")
    assert not [e for e in events if e["type"] == "error"]
    assert "question 0" not in llm.prompts[0] and "et la suite ?" in llm.prompts[0]


def test_keep_tail_starts_on_a_user_message_and_fits_the_size():
    from birds.web.server import ChatBody, keep_tail

    body = ChatBody(messages=[{"role": "user", "content": "a" * 50}, {"role": "assistant", "content": "b" * 50},
                              {"role": "user", "content": "c" * 50}, {"role": "assistant", "content": "d" * 50},
                              {"role": "user", "content": "e"}])  # fmt: skip
    assert [m.content[0] for m in keep_tail(body.messages, 4, 10_000)] == ["c", "d", "e"]
    assert [m.content[0] for m in keep_tail(body.messages, 60, 120)] == ["c", "d", "e"]
    assert [m.content[0] for m in keep_tail(body.messages, 60, 10)] == ["e"]


class _Cut:
    """A model whose answer stops at the length limit."""

    def __init__(self, text):
        from birds.harness import FakeClient

        self.inner, self.text = FakeClient([]), text

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def generate(self, prompt, max_tokens, stop, *, on_token=None, **_):
        self.inner.prompts.append(prompt)
        if on_token:
            on_token(self.text)
        return {"text": self.text, "prompt_tokens": 10, "completion_tokens": max_tokens, "seconds": 0.01,
                "finish_reason": "length"}  # fmt: skip

    def chat(self, messages, max_tokens, *, on_token=None, **_):
        return self.generate("<chat>", max_tokens, [], on_token=on_token)


def test_an_answer_cut_by_length_is_marked_and_still_gets_next_steps(monkeypatch):
    monkeypatch.setenv("BIRD_NEXTSTEPS", "on")
    text = "Le compostage transforme les déchets organiques en humus. Il demande de l'air, de l'eau et"
    events = _post(_server(_Cut(text)), "Explique-moi le compostage en détail")
    answer = next(e for e in events if e["type"] == "answer")
    assert answer["stop_reason"] == "length" and answer["content"].startswith("Le compostage")
    final = next(e for e in events if e["type"] == "final")
    assert "suggestions" in (final.get("pending") or [])


# ---- 3. « plus court » answered by refused operations ended with « précisez le bloc à changer »

LIVE_SHORT = ("@replace b3   # Outils\n- Messagerie et visioconférence\n- Documents partagés\n- Accès sécurisé (VPN)\n"
              "- Gestion des risques (cybersécurité, continuité d'activité)\n- Formation aux outils numériques\n"
              "@after b4   ## [b4.5] Indicateurs clés\n- Taux de satisfaction : 78 %\n- Taux d'absentéisme : 4 %\n"
              "@delete b2")  # fmt: skip (recorded live, 27/11/2026: tests/test_canvas.py)


def _canvas_turn(outputs, words="plus court"):
    from birds.harness import FakeClient

    llm = FakeClient(outputs)
    canvas = {"aid": "a0123456789ab", "version": 2, "doc": _deck()}
    return _post_canvas(_server(llm), words, canvas), llm


def _post_canvas(app, words, canvas):
    from fastapi.testclient import TestClient

    from tests.test_web import post_chat

    with TestClient(app) as client:
        return post_chat(client, {"messages": [{"role": "user", "content": words}], "lang": "fr", "canvas": canvas})


def test_a_refused_edit_is_asked_again_once_and_applied(monkeypatch):
    from birds.canvas import images

    monkeypatch.setattr(images, "search_commons", lambda *a, **k: None)
    monkeypatch.setenv("BIRD_NEXTSTEPS", "off")
    short = "@replace b3\n# Outils\n- Visio et documents partagés"
    events, llm = _canvas_turn([LIVE_SHORT, short])
    assert len(llm.prompts) == 2 and "Your answer changed nothing" in llm.prompts[1]
    assert "delete of b2 not asked" in llm.prompts[1]
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    assert final and [b["id"] for b in final[-1]["doc"]["blocks"]] == ["b1", "b2", "b3", "b4", "b5"]
    assert "Visio et documents partagés" in str(final[-1]["doc"]["blocks"][2])
    usage = [e for e in events if e["type"] == "usage"][-1]
    assert usage["completion_tokens"] >= (len(LIVE_SHORT) + len(short)) // 4  # both generations in the receipt


def test_an_edit_refused_twice_asks_one_question_with_block_chips(monkeypatch):
    from birds.canvas import images

    monkeypatch.setattr(images, "search_commons", lambda *a, **k: None)
    monkeypatch.setenv("BIRD_NEXTSTEPS", "off")
    events, llm = _canvas_turn([LIVE_SHORT, LIVE_SHORT])
    said = next(e for e in events if e["type"] == "answer")["content"]
    assert said == "Je n'ai pas encore modifié la présentation : sur quelle diapositive appliquer « plus court » ?"
    assert "précisez" not in said
    chips = next(e for e in events if e["type"] == "suggestions")["items"]
    assert [c["label"] for c in chips] == ["Organisation", "Outils", "Toutes"]
    # numbered as shown (the cover is slide 1): « Organisation » is slide 3
    assert [c["prompt"] for c in chips] == ["plus court : diapositive 3", "plus court : diapositive 4",
                                            "plus court : toutes les diapositives"]  # fmt: skip
    assert patch.named_target(chips[1]["prompt"], _deck()) == "b3"  # the chip names one slide: the edit is aimed


# ---- 6. the team's abstention told the person to « relancez en mode simple » with no button once done


def test_the_team_abstention_names_the_one_click_way_out():
    from birds.harness.crew import ABSTAIN

    for lang, button in (("fr", "« Répondre en mode simple »"), ("en", "“Answer in simple mode”")):
        for text in ABSTAIN[lang].values():
            assert button in text and "elancez" not in text and "try again" not in text.lower()
