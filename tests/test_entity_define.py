"""« cest quoi un maine coon » (owner report, production 02/12/2026): the encyclopedia card on the first turn, no
invented « Attention au piège » filler, and no next step that was already done in the conversation."""

from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_entity_define as ED  # noqa: E402

from birds.harness import catalog, nextsteps, turnchecks  # noqa: E402
from birds.harness import opendata_intents as O  # noqa: E402
from birds.harness import router as R  # noqa: E402

# ---------------------------------------------------------------- A. the card on the first turn


@pytest.mark.parametrize("q,name", ED.PARSER_YES)
def test_loose_question_words_with_a_capitalised_name_prefill_the_card(q, name):
    got = O.entity(q, "en" if q.lower().startswith("wh") else "fr")
    assert got is not None and got.tool == "lookup_entity" and got.args == {"name": name}


@pytest.mark.parametrize("q", ED.NO)
def test_false_friends_never_start_the_card(q):
    assert R.regex_decision(q).get("lookup_entity") is None


def test_a_lowercase_breed_after_un_is_the_models_call_and_the_harness_lets_it_through():
    # the parsers cannot know « maine coon » is an encyclopedia entry; the old veto removed the model's card too
    assert O.entity("cest quoi un maine coon") is None
    for q, name in ED.ROUTER_YES:
        call = R.Call("lookup_entity", {"name": name})
        assert not R.veto_reason(call, q), q


def test_the_guard_keeps_the_conversation_and_acronyms_out():
    for q, name in (("c'est quoi ton nom ?", "Ton nom"), ("c'est quoi la suite ?", "La suite"),
                    ("c'est quoi ce bruit ?", "Ce bruit"), ("c'est quoi un KPI ?", "KPI"), ("cest quoi un CDI", "CDI"),
                    ("what's your name?", "Your name"), ("c'est quoi le problème ?", "Problème")):  # fmt: skip
        assert R.veto_reason(R.Call("lookup_entity", {"name": name}), q), q
    # a name the model leaves lowercase is a common noun
    assert R.veto_reason(R.Call("lookup_entity", {"name": "maine coon"}), "cest quoi un maine coon")


def test_a_name_typed_as_one_word_is_grounded():
    from birds.harness.opendata_route import near_grounded

    assert near_grounded("Maine Coon", "c'est quoi un mainecoon")
    assert not near_grounded("Maine Coon", "c'est quoi un chat")


def test_fixed_set_measure_every_yes_gets_the_card_through_the_harness():
    m = ED.measure()
    assert m["router"]["card_on_yes"] == "30/30" and m["router"]["none_on_no"] == "30/30"
    assert m["regex"]["none_on_no"] == "30/30"
    assert int(m["regex"]["card_on_yes"].split("/")[0]) >= 12


def test_a_habit_capital_is_no_name():
    # review 02/12/2026: the first word of a message, Title Case, or the user's capitals after « un / a » prefilled
    # the card from the parsers (merged over the model's choice): « Bon, c'est quoi ? » → « Bon », « un Kpi »
    for q in ("Bon, c'est quoi ?", "Merci, c'est quoi ?", "C'est Quoi Un Chat ?", "What Is A Cat?",
              "c'est quoi un Kpi ?", "c'est quoi une Hypothèque ?", "c'est quoi un Maine Coon ?"):  # fmt: skip
        assert O.entity(q) is None, q
    # the form of a name still says it: an article before it, an acronym, a capital past the first word
    assert O.entity("Le Maine Coon, c'est quoi ?").args == {"name": "Maine Coon"}
    assert O.entity("NATO, c'est quoi ?").args == {"name": "NATO"}
    assert O.entity("Banque de France, c'est quoi ?").args == {"name": "Banque de France"}


def test_catalogue_and_examples_teach_species_and_breeds():
    line = next(x for x in catalog.text("fr").splitlines() if "lookup_entity(" in x)
    assert "espèce" in line and "race" in line
    assert any(ex == "cest quoi un shiba inu" for ex, _ in catalog.BY_NAME["lookup_entity"].examples)
    shots = " ".join(q for q, _ in R._FEW_SHOT["fr"])
    assert "shiba inu" in shots and "un ETP" in shots


def test_prompt_examples_stay_off_the_eval_set():
    # a few-shot or a catalogue example equal to an eval item measures the prompt, not the router
    bench = {" ".join(R.fold(q).split()) for q, _l, _n in ED.FIXED_SET}
    shots = [q.split(":", 1)[1] for lang in ("fr", "en") for q, _ in R._FEW_SHOT[lang]]
    examples = [ex for m in catalog.MODULES for ex, _ in m.examples]
    assert not [q for q in shots + examples if " ".join(R.fold(q).split()) in bench]


def test_training_examples_are_valid_labels_and_stay_off_the_eval_set():
    import build_tools_mix as M

    recs = list(M.entity_define(random.Random(0)))
    assert len(recs) > 100 and all(M.check(t, h, lab) for _, _, t, h, lab in recs)
    bench = {R.fold(q) for q, _l, _n in ED.FIXED_SET}
    assert not [t for _, _, t, _h, _lab in recs if R.fold(t) in bench]
    assert M.entity_define in M.FAMILIES


# ---------------------------------------------------------------- B. no invented filler

ANSWER_1 = ("Un Maine Coon, c’est la race de chat la plus grande du monde : il pèse souvent plus de six kilos.\n\n"
            "Attention au piège : le Maine Coon n’est pas un animal sauvage. Il est une race de chat domestique, comme "
            "le chat de gouttière ou le chat de bureau.")
ANSWER_2 = ("Le Maine Coon est la plus grande race de chat domestique.\n\nÀ noter : le Maine Coon n’est pas un animal "
            "sauvage, contrairement à ce que raconte une légende.")


def test_an_invented_trap_or_legend_is_removed_after_a_plain_question():
    assert turnchecks.drop_invented_caveats(ANSWER_1, "cest quoi un maine coon") == ANSWER_1.split("\n\n")[0]
    out = turnchecks.drop_invented_caveats(ANSWER_2, "Trouve des photos de Maine Coon sur internet.")
    assert out == "Le Maine Coon est la plus grande race de chat domestique."
    en = "The okapi lives in Congo.\n\nWatch out for the trap: it is not a zebra."
    assert turnchecks.drop_invented_caveats(en, "what is an okapi?") == "The okapi lives in Congo."


def test_a_claim_or_a_belief_the_user_states_keeps_its_correction():
    for req in ("c'est vrai que le maine coon est sauvage ?", "on dit que le maine coon est sauvage",
                "si j'augmente de 20 % puis baisse de 20 %, je reviens au prix de départ",
                "is it true that the okapi is a zebra?"):  # fmt: skip
        assert turnchecks.drop_invented_caveats(ANSWER_1, req) == ANSWER_1, req
    # nothing to remove, or almost nothing left: the answer as it was
    assert turnchecks.drop_invented_caveats("Le Maine Coon est un chat.", "cest quoi un maine coon") == \
        "Le Maine Coon est un chat."
    short = "Attention au piège : non."
    assert turnchecks.drop_invented_caveats(short, "cest quoi un maine coon") == short


def test_the_persona_generator_rejects_the_reflex():
    import gen_persona as G

    assert G._TRAP_LINE.search(ANSWER_1) and G._MYTH.search(ANSWER_2)
    assert "lui-même" in G.CATEGORIES["false_premise"][1]


def test_the_pictures_note_asks_for_a_short_grounded_text():
    from birds.harness.agent import IMAGES_NOTE

    assert "légende" in IMAGES_NOTE["fr"] and "ne réexplique pas" in IMAGES_NOTE["fr"]
    assert "legend" in IMAGES_NOTE["en"] and "do not explain" in IMAGES_NOTE["en"]


# ---------------------------------------------------------------- C. next steps

STEPS = {"suggestions": [
    {"needs": "web", "label": "Montre-moi des photos de Maine Coon", "prompt": "Montre-moi des photos de Maine Coon."},
    {"needs": "web", "label": "Actualités récentes sur Maine Coon", "prompt": "Actualités récentes sur Maine Coon."},
    {"needs": "recall", "label": "Retrouve l'échange sur les chats", "prompt": "Retrouve l'échange sur les chats."},
]}  # fmt: skip
EARLIER = ["cest quoi un maine coon", "Trouve des photos de Maine Coon sur internet."]


def test_next_steps_never_redo_what_the_conversation_did_nor_recall_the_exchange_on_screen():
    kept, dropped = nextsteps.validate(STEPS, request="C'est quoi Maine Coon ?",
                                       answer="Le Maine Coon est une race de chat à poil long.", earlier=EARLIER)
    assert [k["label"] for k in kept] == ["Actualités récentes sur Maine Coon"]
    assert dict(dropped) == {"Montre-moi des photos de Maine Coon": "done", "Retrouve l'échange sur les chats": "on_screen"}


def test_next_steps_keep_a_new_subject_and_a_recall_of_another_conversation():
    steps = {"suggestions": [
        {"needs": "recall", "label": "Retrouve l'échange sur le budget", "prompt": "Retrouve notre échange sur le budget 2027."},
        {"needs": "web", "label": "Photos du Sacré de Birmanie", "prompt": "Montre-moi des photos du Sacré de Birmanie."},
    ]}  # fmt: skip
    kept, dropped = nextsteps.validate(steps, request="C'est quoi Maine Coon ?",
                                       answer="Le Maine Coon est une race de chat.", earlier=EARLIER)
    assert len(kept) == 2 and not dropped
    # no earlier turn: the photos step stays
    kept, _ = nextsteps.validate(STEPS, request="C'est quoi Maine Coon ?", answer="Une race de chat.")
    assert "Montre-moi des photos de Maine Coon" in [k["label"] for k in kept]


def test_a_step_labelled_with_another_module_is_no_recall():
    # « Retrouve des photos de chats » (images) in a talk about dogs: « retrouve » and « chats » are not a recall
    assert not nextsteps.recall_here("Retrouve des photos de chats", "Retrouve des photos de chats", "images",
                                     "Parle-moi des chiens")
    assert nextsteps.recall_here("Retrouve l'échange sur les chats", "Retrouve l'échange sur les chats", None,
                                 "Parle-moi des chats")


def test_done_before_in_english():
    assert nextsteps.done_before("More pictures", "Show me pictures of the okapi", ["find photos of the okapi online"])
    assert not nextsteps.done_before("Pictures", "Show me pictures of the okapi", ["what is an okapi?"])
