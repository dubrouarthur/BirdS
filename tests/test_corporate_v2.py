"""Corporate v2 family (birds/synth/corporate_v2.py): every record checked, the checks themselves catch what they
must, translation pairs match, nothing from the evaluations leaks in."""

from __future__ import annotations

import copy
import json
from collections import Counter

import pytest

from birds.checks import extract_numbers
from birds.schema import errors
from birds.synth import corporate_v2 as C
from birds.synth import corporate_v2_base as B
from birds.synth.corporate_v2_base import TOOLS_BY_NAME, de, strip_accents


@pytest.fixture(scope="module")
def recs():
    out, stats = C.generate(700, seed=3)
    assert len(out) == 700, stats
    return out


def _first(recs, task, pred=lambda r: True):
    return copy.deepcopy(next(r for r in recs if r["task"] == task and pred(r)))


def test_every_record_passes_schema_and_checks(recs):
    for r in recs:
        assert not errors(C.train_view(r)), r["id"]
        assert C.check(r) == [], (r["id"], C.check(r))


def test_deterministic():
    a, _ = C.generate(60, seed=9)
    b, _ = C.generate(60, seed=9)
    assert json.dumps(a, ensure_ascii=False) == json.dumps(b, ensure_ascii=False)


def test_mix_shape(recs):
    tasks = Counter(r["task"] for r in recs)
    assert {f"corporate_{f}" for f, _ in C.FAMILIES} <= set(tasks)
    share = sum(r["thinking"] for r in recs) / len(recs)
    assert 0.25 <= share <= 0.42  # docs/CADRAGE.md: about a third with a reasoning trace
    langs = Counter(r["lang"] for r in recs)
    assert langs["fr"] > langs["en"] > 0.3 * len(recs)
    assert len({C.key(r) for r in recs}) == len(recs)


def test_tools_are_the_catalogue(recs):
    for r in recs:
        for t in r.get("tools") or []:
            assert t == TOOLS_BY_NAME[t["function"]["name"]]
    calls = Counter(tc["function"]["name"] for r in recs for m in r["messages"] for tc in m.get("tool_calls") or [])
    assert {"draft_email", "make_document", "make_slides", "make_sheet", "make_chart", "about_bird"} <= set(calls)


def test_check_catches_an_invented_number(recs):
    r = _first(recs, "corporate_deck")
    r["messages"][-1]["content"] += " Le retour sur investissement attendu est de 4 321 €."
    assert any("numbers not given" in p for p in C.check(r))


def test_check_catches_a_made_up_address(recs):
    r = _first(recs, "corporate_mail", lambda r: r["meta"].get("draft"))
    call = next(m for m in r["messages"] if m.get("tool_calls"))["tool_calls"][0]["function"]
    call["arguments"]["to"] = ["inconnu@exemple.fr"]
    assert any("not given by the user" in p for p in C.check(r))


def test_check_catches_bad_arguments(recs):
    r = _first(recs, "corporate_deck")
    call = next(m for m in r["messages"] if m.get("tool_calls"))["tool_calls"][0]["function"]
    call["arguments"]["slides"][0]["bullets"] = "pas une liste"
    assert any("make_slides args" in p for p in C.check(r))


def test_check_catches_french_typography_and_brand(recs):
    r = _first(recs, "corporate_clarify", lambda r: r["lang"] == "fr")
    r["messages"][-1]["content"] = "Voici le plan: trois parties."
    assert any("typography" in p for p in C.check(r))
    r["messages"][-1]["content"] = "Je suis basé sur Qwen, un modèle d'Alibaba."
    assert any("brand" in p for p in C.check(r))


def test_check_catches_the_wrong_language(recs):
    r = _first(recs, "corporate_minutes", lambda r: r["lang"] == "fr")
    r["messages"][-1]["content"] = "The minutes are ready, with the decisions and the actions, each with its owner."
    assert any("expected fr" in p for p in C.check(r))


def test_translation_pairs_match(recs):
    pairs = [r for r in recs if r["task"] == "corporate_translate"]
    assert pairs
    for r in pairs:
        src = r["messages"][-2]["content"].split("\n\n", 1)[1]
        dst = r["messages"][-1]["content"]
        assert sorted(abs(x) for x in extract_numbers(src)) == sorted(abs(x) for x in extract_numbers(dst)), r["id"]
        assert r["meta"]["answer_lang"] != r["lang"]
        names = {w.strip(",.") for w in src.split()} & set(B.LAST_FR + B.FIRST_F_FR + B.FIRST_M_FR)
        assert names and all(n in dst for n in names), r["id"]


def test_chart_and_about_results_come_from_the_harness(recs):
    from types import SimpleNamespace

    from birds.harness.tools.opendata.about import result

    r = _first(recs, "corporate_bird")
    about = next(m for m in r["messages"] if m.get("tool_calls"))["tool_calls"][0]["function"]["arguments"]["about"]
    tool = next(m for m in r["messages"] if m["role"] == "tool")["content"]
    assert tool == result(about, r["lang"], SimpleNamespace(lang=r["lang"], sources=[], step_info=None))
    c = _first(recs, "corporate_chart")
    assert next(m for m in c["messages"] if m["role"] == "tool")["content"].startswith("Chart displayed to the user")


def test_no_eval_leak(recs):
    assert C.eval_grams()
    assert not any(C.contaminated(r) for r in recs)
    leak = copy.deepcopy(recs[0])
    text = sorted(C.eval_grams())[0]
    leak["messages"][next(i for i, m in enumerate(leak["messages"]) if m["role"] == "user")]["content"] = text
    assert C.contaminated(leak)


def test_register_follows_the_user(recs):
    for r in recs:
        if r["lang"] != "fr" or r["task"] == "corporate_translate":
            continue
        user = next(m["content"] for m in r["messages"] if m["role"] == "user").split("\n\n")[0]
        said_tu = bool(B.TU.search(user)) or user.startswith("Salut")
        answer = r["messages"][-1]["content"]
        if not said_tu:
            assert not any(w in answer for w in ("Veux-tu", "Colle-les", "relis-le", "si tu veux")), r["id"]


def test_helpers():
    assert de("Inès Morel") == "d'Inès Morel" and de("Groupe Vernet") == "de Groupe Vernet"
    assert strip_accents("Réponds à Hélène : 25 000 €") == "Reponds a Helene : 25 000 €"
