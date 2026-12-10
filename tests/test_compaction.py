"""Long conversations: the facts of the dropped turns, kept by the model and checked in code (birds/harness/
compaction.py), in the history note (birds/harness/history.py). Offline: the model is a scripted client."""

import json
import random

import pytest

from birds.harness import FakeClient
from birds.harness import compaction as C
from birds.harness import history as H
from birds.harness.template import TemplateTokenizer
from birds.render import prompt as render_prompt
from birds.tools import BIRD_TOOLS
from birds.web.backends import prepare_turn

TOK = TemplateTokenizer()
FILL = ("Voici ce que je propose, étape par étape, avec les points à vérifier et les délais à prévoir. " * 18).strip()


class Probe(FakeClient):
    router_structured = "structured_outputs"
    url = "https://m.test/v1/completions"

    def generate(self, prompt, max_tokens, stop, **kw):
        self.extra = kw.get("extra")
        return super().generate(prompt, max_tokens, stop, **kw)


@pytest.fixture(autouse=True)
def _empty_cache():
    C._cache.clear()
    yield
    C._cache.clear()


def conversation(n: int) -> list[dict]:
    first = ("Bonjour Bird ! J'ai besoin d'aide pour un projet qui me tient à cœur depuis des semaines. On part le "
             "14 mars et notre budget total ne doit pas dépasser 1 450 euros pour nous deux.")  # fmt: skip
    msgs = [{"role": "user", "content": first}, {"role": "assistant", "content": "Avec plaisir. " + FILL}]
    for k in range(1, n):
        msgs += [{"role": "user", "content": f"Question numéro {k} sur le voyage ?"},
                 {"role": "assistant", "content": f"Réponse {k}. " + FILL}]  # fmt: skip
    return msgs


GOOD = {"facts": [{"turn": 1, "fact": "Budget total de 1 450 euros pour les deux, départ le 14 mars."}]}


# ------------------------------------------------------------------ checks


def test_numbers_read_thousands_and_decimal_separators_as_one_number():
    assert C.numbers("1 450 €, 25,000 pounds, 1,92 m, 8 %") == {"1450", "25000", "1.92", "8"}
    assert C.numbers("le 14 mars") == {"14"}


def test_grounded_keeps_restatements_and_rejects_invented_figures_and_ideas():
    src = "On part le 14 mars et notre budget total ne doit pas dépasser 1 450 euros pour nous deux."
    assert C.grounded("Budget total de 1 450 euros, départ le 14 mars.", src)
    assert C.grounded("Budget maximum : 1450 euros.", src)  # its own words around a figure of the turn
    assert not C.grounded("Budget total de 1 500 euros.", src)  # a figure the turn does not hold
    assert not C.grounded("Prévoir un orchestre de jazz et un feu d'artifice.", src)  # an idea, not a restatement
    assert not C.grounded("Le.", src)


def test_check_drops_out_of_block_turns_links_markup_and_duplicates():
    turns = H._turns(conversation(3))
    obj = {"facts": [
        {"turn": 1, "fact": "Budget total de 1 450 euros pour les deux."},
        {"turn": 1, "fact": "Budget total de 1 450 euros pour les deux !"},  # the same fact again
        {"turn": 9, "fact": "Budget total de 1 450 euros pour les deux."},  # not a turn of the block
        {"turn": 1, "fact": "Voir https://exemple.fr pour le budget de 1 450 euros."},
        {"turn": True, "fact": "Budget total de 1 450 euros pour les deux."},
        {"turn": 1, "fact": "x"},
        "texte",
    ]}  # fmt: skip
    got = C.check(obj, turns, 1)
    assert got == [{"turn": 1, "fact": "Budget total de 1 450 euros pour les deux."}]
    assert C.check({"facts": "non"}, turns, 1) == [] and C.check(None, turns, 1) == []
    assert C.clean("**Budget** | [1 450 €] <b>") == "Budget 1 450 € b"


def test_the_block_shows_the_persons_words_first_and_stays_bounded():
    turns = H._turns(conversation(30))
    text = C.block_text(turns, 1, "fr")
    assert text.startswith("Tour 1 — Personne : Bonjour Bird") and "1 450 euros" in text
    assert len(text) <= C.BLOCK_CHARS + 30 * 80
    memo = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "R. [Mémo de ce tour — outils : x]"}]
    assert "Mémo" not in C.block_text([memo], 4, "fr") and "Turn 4 — Person" in C.block_text([memo], 4, "en")


# ------------------------------------------------------------------ the call


def test_propose_makes_one_structured_call_checks_it_and_keeps_it():
    llm = Probe([json.dumps(GOOD)])
    turns = H._turns(conversation(3))
    got = C.propose(llm, TOK, turns, lang="fr", cache_salt="s1")
    assert got["source"] == "model" and got["facts"] == GOOD["facts"]
    assert len(llm.prompts) == 1 and llm.extra["temperature"] == 0 and "structured_outputs" in llm.extra
    assert llm.extra["cache_salt"] == "s1"
    again = C.propose(llm, TOK, turns, lang="fr", cache_salt="s1")
    assert again == {"facts": GOOD["facts"], "source": "cache"} and len(llm.prompts) == 1  # no second call
    other = C.propose(Probe(['{"facts": []}']), TOK, turns, lang="fr", cache_salt="s2")
    assert other["facts"] == [] and other["source"] == "model"  # another conversation: its own call


def test_a_failed_call_is_not_kept_and_never_raises():
    turns = H._turns(conversation(3))
    assert C.propose(Probe(["pas du json"]), TOK, turns)["reason"] == "invalid"
    assert C.propose(FakeClient(["{}"]), TOK, turns) == {"facts": [], "source": "none", "reason": "no_endpoint"}
    assert C.propose(None, TOK, turns)["reason"] == "no_endpoint"
    assert not C._cache  # the next turn tries again
    good = C.propose(Probe([json.dumps(GOOD)]), TOK, turns)
    assert good["source"] == "model"


def test_the_prefix_form_without_structured_outputs_is_parsed():
    assert C.parse('{"turn": 1, "fact": "Budget de 1 450 euros."}]}', C.PREFIX) == {
        "facts": [{"turn": 1, "fact": "Budget de 1 450 euros."}]}  # fmt: skip
    assert C.parse("<think>…</think>" + json.dumps(GOOD)) == GOOD
    assert C.parse("rien") is None


def test_facts_for_makes_at_most_max_calls_per_turn():
    blocks = [{"first": 1 + 3 * i, "turns": H._turns(conversation(3))} for i in range(3)]
    for i, b in enumerate(blocks):
        b["turns"] = [[{"role": "user", "content": f"Tour {i}: budget de 1 450 euros."}]]
    llm = Probe(['{"facts": []}'] * 5)
    run = C.facts_for(llm, TOK, max_calls=2)
    assert run(blocks, "fr") == [[], [], []]
    assert len(llm.prompts) == 2 and [g["source"] for g in run.log] == ["model", "model", "none"]
    run2 = C.facts_for(llm, TOK, max_calls=2)
    run2(blocks, "fr")
    assert [g["source"] for g in run2.log] == ["cache", "cache", "model"]


# ------------------------------------------------------------------ in the history note


def test_window_puts_the_checked_facts_after_the_extractive_lines():
    msgs = conversation(24)
    seen = []

    def facts_for(blocks, lang):
        seen.extend((b["first"], len(b["turns"])) for b in blocks)
        return [GOOD["facts"] if b["first"] == 1 else [] for b in blocks]

    kept, note, st = H.window(msgs, 2000, facts_for=facts_for)
    assert st["dropped_turns"] > 0 and st["summary"] == "facts" and st["facts"] == 1
    assert st["full_tokens_est"] > st["history_tokens_est"]
    assert note.index(H.NOTE["fr"]) < note.index(H.FACTS_HEAD["fr"])
    assert "- tour 1 : Budget total de 1 450 euros pour les deux, départ le 14 mars." in note
    assert seen[0][0] == 1 and sum(n for _, n in seen) == st["dropped_turns"]  # the blocks cover the dropped turns
    _, plain, st2 = H.window(msgs, 2000)
    assert H.FACTS_HEAD["fr"] not in plain and st2["summary"] == "extractive" and st2["facts"] == 0
    _, _, short = H.window(conversation(2), 2000)
    assert "summary" not in short  # nothing dropped: nothing to say


def test_the_blocks_do_not_move_as_the_conversation_grows():
    msgs = conversation(40)
    per_turn = []
    for n in range(2, 41):
        got = []
        H.window(
            msgs[: 2 * n],
            2000,
            facts_for=lambda b, lang, g=got: (g.extend((x["first"], len(x["turns"])) for x in b), [[] for _ in b])[1],
        )
        per_turn.append(got)
    for a, b in zip(per_turn, per_turn[1:], strict=False):
        assert b[: len(a)] == a  # a block once made is never redrawn: its facts are made once


def test_a_failing_facts_for_leaves_the_extractive_note():
    def boom(blocks, lang):
        raise RuntimeError("x")

    _, note, st = H.window(conversation(24), 2000, facts_for=boom)
    assert note and st["summary"] == "extractive"


def test_facts_share_the_cap_between_blocks():
    many = [[{"turn": k, "fact": f"Fait numéro {k} avec un peu de texte pour remplir la ligne du résumé."}
             for k in range(1 + 5 * i, 6 + 5 * i)] for i in range(4)]  # fmt: skip
    block = H.facts_block(many, "fr")
    assert len(block) <= H.FACTS_CAP + len(H.FACTS_HEAD["fr"]) + 1
    assert "tour 1 :" in block and "tour 16 :" in block  # the oldest and the newest blocks both keep facts
    assert H.facts_block([[], []], "en") == ""
    assert H.facts_block([[{"turn": 2, "fact": "The loan is capped at 25,000 pounds."}]], "en").startswith(
        H.FACTS_HEAD["en"])  # fmt: skip


# ------------------------------------------------------------------ the request: prefix cache, system message


@pytest.mark.parametrize("seed", range(12))
def test_the_prompt_prefix_stays_stable_between_two_cuts_with_facts(seed):
    rng = random.Random(seed)
    llm = Probe([json.dumps(GOOD)] * 200)
    messages, prompts, stats = [], [], []
    for k in range(rng.randint(10, 30)):
        raw = (
            "Bonjour, départ le 14 mars, budget total de 1 450 euros pour les deux."
            if k == 0
            else "x" * rng.randint(10, 2500)
        )
        run = C.facts_for(llm, TOK, cache_salt="c")
        system, kept, user_sent, st = prepare_turn([*messages, {"role": "user", "content": raw}], "fr", "fr", [],
                                                   [], 2000, 3168, facts_for=run)  # fmt: skip
        msgs = [{"role": "system", "content": system}, *kept, {"role": "user", "content": user_sent}]
        prompts.append(render_prompt(TOK, msgs, BIRD_TOOLS, False))
        stats.append(st)
        messages += [{"role": "user", "content": user_sent},
                     {"role": "assistant", "content": "R" * rng.randint(20, 1500)}]  # fmt: skip
    for k in range(1, len(prompts)):
        if stats[k]["cut_moved"]:
            continue
        prev = prompts[k - 1]
        assert prompts[k].startswith(prev[: prev.rindex("<|im_start|>user\n")]), k
    assert any(s.get("summary") == "facts" for s in stats) or not any(s["dropped_turns"] for s in stats)
