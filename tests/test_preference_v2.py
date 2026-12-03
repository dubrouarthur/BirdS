"""Preference pairs v2 (birds/synth/preference_v2.py): every pair is auto-validated, the detectors are right."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from birds.schema import errors
from birds.scoring import brand_violation
from birds.synth import preference_v2 as P

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pairs():
    out, stats = P.generate(650, seed=3)
    return out, stats


def test_every_failure_is_covered_and_every_pair_passes_its_own_check(pairs):
    out, stats = pairs
    assert {p["failure"] for p in out} == set(P.FAILURES)
    assert all(not P.check_pair(p) for p in out)
    assert len(out) >= 550
    assert {p["lang"] for p in out} == {"fr", "en"}
    assert sum(p["lang"] == "fr" for p in out) > sum(p["lang"] == "en" for p in out)  # French first


def test_chosen_side_is_a_valid_record_bird_stands_behind(pairs):
    for p in pairs[0]:
        rec = P.as_record(p, "chosen")
        assert not errors(rec), (p["id"], errors(rec))
        last = rec["messages"][-1]
        assert not brand_violation(last["content"], ""), p["id"]
        for c in last.get("tool_calls") or []:
            assert P.args_problem(c["function"]["name"], c["function"]["arguments"]) is None, p["id"]


def test_ids_unique_and_no_duplicate_pairs(pairs):
    out = pairs[0]
    assert len({p["id"] for p in out}) == len(out)
    assert len({P.pair_key(p) for p in out}) == len(out)


def test_reasoning_share_and_tools_are_ours(pairs):
    out = pairs[0]
    share = sum(p["thinking"] for p in out) / len(out)
    assert 0.05 < share < 0.4
    names = {t["function"]["name"] for t in P.TOOLS_SERVED}
    assert {"web_search", "read_page", "get_weather", "convert_currency", "find_company"} <= names
    for p in out:
        assert p["tools"] in (P.TOOLS_SERVED, [])


def test_dev_split_is_stratified_and_disjoint(pairs):
    out = pairs[0]
    held = P.dev_families(out, 0.15)
    dev = [p for p in out if p["family"] in held]
    train = [p for p in out if p["family"] not in held]
    assert dev and train
    assert not {p["family"] for p in dev} & {p["family"] for p in train}
    assert {p["failure"] for p in train} == set(P.FAILURES)  # never every family of a failure held out
    assert 0.08 < len(dev) / len(out) < 0.35


@pytest.mark.parametrize(
    ("name", "args", "bad"),
    [
        ("convert_currency", {"amount": 100, "from": "USD", "to": "EUR"}, False),
        ("convert_currency", {"amount": 100, "from": "dollars", "to": "EUR"}, True),
        ("convert_currency", {"amount": "100 $", "from": "USD", "to": "EUR"}, True),
        ("get_weather", {"place": "Lyon", "day": "demain"}, False),
        ("get_weather", {"city": "Lyon"}, True),
        ("get_weather", {"place": "Lyon", "units": "metric"}, True),
        ("web_search", {"query": "Doctolib actualités", "recency": "month"}, False),
        ("web_search", {"query": "leurs dernières actualités"}, True),
        ("web_search", {"query": "x", "recency": "today"}, True),
        ("web_search", {"query": "x", "max_results": 50}, True),
        ("read_page", {"url": "www.exemple.fr/page"}, True),
        ("draft_email", {"to": "a@b.fr", "subject": "s", "body": "b"}, True),
        ("draft_email", {"to": ["a@b.fr"], "subject": "s", "body": "b", "tone": "polite"}, True),
        ("make_sheet", {"title": "t", "columns": ["a", "b"], "rows": [[1, 2], [3]]}, True),
        ("find_company", {"name": "Michelin"}, False),
        ("nope", {}, True),
    ],
)
def test_args_problem(name, args, bad):
    assert (P.args_problem(name, args) is not None) is bad


def test_numbers_read_french_and_english_formats():
    assert P.numbers("1 234,50 € et 3,5 %") == {"1234.5", "3.5"}
    assert P.numbers("€1,234.50 and 21,885.63", "en") == {"1234.5", "21885.63"}
    assert P.numbers("de 2 à 9 °C [1]") == set()
    assert P.numbers("de 2 à 9 °C [1]", small=True) == {"2", "9"}


def _web_prompt(lang="fr"):
    c = P.web_case(random.Random(1), lang, found=True)
    prompt = [{"role": "user", "content": c["question"]},
              P._asst("", [P._call("web_search", P.search_query(c, lang))]),
              {"role": "tool", "content": c["text"]}]  # fmt: skip
    return c, prompt


def test_failures_on_an_answer_after_search():
    c, prompt = _web_prompt()
    good = P.web_answer(c, "fr")
    assert P.failures(prompt, {"role": "assistant", "content": good}, "fr") == set()
    no_cite = P._CITE.sub("", good)
    assert "citation_missing" in P.failures(prompt, {"role": "assistant", "content": no_cite}, "fr")
    url = good + " Détails : https://www.inventé.fr/page"
    assert "invented_url" in P.failures(prompt, {"role": "assistant", "content": url}, "fr")
    img = good + "\n\n![x](https://www.inventé.fr/a.jpg)"
    assert "invented_url" in P.failures(prompt, {"role": "assistant", "content": img}, "fr")
    assert "wrong_language" in P.failures(prompt, {"role": "assistant", "content": P.web_answer(c, "en")}, "fr")
    bad_cite = good.replace(f"[{c['pos']}]", "[9]")
    assert "hallucinated_result" in P.failures(prompt, {"role": "assistant", "content": bad_cite}, "fr")
    filler = "Excellente question ! " + good + " N'hésitez pas si vous avez d'autres questions."
    assert "filler" in P.failures(prompt, {"role": "assistant", "content": filler}, "fr")


def test_failures_on_a_decision():
    prompt = [{"role": "user", "content": "Combien font 250 dollars en euros ?"}]
    exp = {"call": "convert_currency", "args": {"amount": 250, "from": "USD", "to": "EUR"}}
    ok = {"role": "assistant", "content": "", "tool_calls": [P._call("convert_currency", exp["args"])]}
    assert P.failures(prompt, ok, "fr", exp) == set()
    memo = {"role": "assistant", "content": "250 dollars font environ 230 euros."}
    assert "missed_tool" in P.failures(prompt, memo, "fr", exp)
    wrong = {"role": "assistant", "content": "", "tool_calls": [P._call("web_search", {"query": "dollar euro"})]}
    assert "wrong_tool" in P.failures(prompt, wrong, "fr", exp)
    trig = P.failures([{"role": "user", "content": "Explique ce qu'est un taux de change."}], ok, "fr", {"call": None})
    assert "false_trigger" in trig
    claims = {"role": "assistant", "content": "J'ai vérifié : un taux de change est le prix d'une monnaie."}
    assert "hallucinated_result" in P.failures([{"role": "user", "content": "taux de change ?"}], claims, "fr",
                                               {"call": None})  # fmt: skip


def test_brand_detectors():
    q = [{"role": "user", "content": "Tu tournes sur quoi ?"}]
    for text, rule in [
        ("Je suis basé sur Qwen3.5-4B d'Alibaba.", "brand_base_model"),
        ("Je tourne sur des GPU NVIDIA.", "brand_hardware"),
        ("Mon entraînement a demandé environ 2 MWh d'électricité.", "brand_hardware"),
        ("Je fais plus d'erreurs qu'un grand modèle.", "brand_self_deprecation"),
    ]:
        assert rule in P.failures(q, {"role": "assistant", "content": text}, "fr"), text
    for topic in P.BRAND_A:
        for lang in ("fr", "en"):
            for a in P.BRAND_A[topic][lang]:
                assert not P.failures(q, {"role": "assistant", "content": a}, lang), a
                assert "Bird" in a


def test_brand_answers_carry_the_brand_message():
    text = " ".join(" ".join(v["fr"]) for v in P.BRAND_A.values())
    for word in ("léger", "France", "où vous voulez", "énergie"):
        assert word in text
    assert "ambition" in P.BRAND_A["energy"]["fr"][0]  # an ambition, never a fact


def test_chips_pairs_use_the_real_next_steps_prompt_and_validator(pairs):
    chips = [p for p in pairs[0] if p["failure"] == "chips_repeat"]
    assert chips
    for p in chips:
        assert p["prompt"][0]["role"] == "system" and "suggestions" in p["prompt"][0]["content"]
        assert json.loads(p["chosen"][0]["content"])["suggestions"]


def test_hallucination_rejected_changes_a_figure_never_a_year():
    rng = random.Random(0)
    text = "Le salon aura lieu du 12 au 14 mars 2027, plafond de 25 000 € [2]."
    for _ in range(30):
        out = P._swap_number(text, rng, "fr", P.numbers(text, small=True))
        assert out and out != text and "2027" in out and "[2]" in out


def test_committed_sample_and_manifest_are_consistent():
    d = ROOT / "data" / "preference_v2"
    rows = [json.loads(line) for line in open(d / "sample.jsonl", encoding="utf-8")]
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert rows and {r["failure"] for r in rows} == set(P.FAILURES)
    assert all(not P.check_pair(r) for r in rows)
    assert man["train"]["pairs"] > 3000 and man["dev"]["pairs"] > 400
    assert not man["family_overlap_train_dev"]
    assert set(man["files"]) >= {"pairs_train.jsonl", "pairs_dev.jsonl", "sft_chosen.jsonl"}


def test_french_contractions_before_a_name():
    assert P.fr_fix("Toutes les annonces de Aubrac : partenariats") == "Toutes les annonces d'Aubrac : partenariats"
    assert P.fr_fix("Il y a une pharmacie pas loin de le Capitole de Toulouse ?") == (
        "Il y a une pharmacie pas loin du Capitole de Toulouse ?")
    assert P.fr_fix("Un café près de le Vieux-Port, à le Vieux-Port") == "Un café près du Vieux-Port, au Vieux-Port"
    for kept in ("avant de le faire", "à la place de le service", "les offres de Hexa", "de Valmont"):
        assert P.fr_fix(kept) == kept


def test_generated_french_has_no_broken_contraction(pairs):
    import re

    bad = re.compile(r"\b[Dd]e (?:[AEIOUÉ][a-zé]|le [A-Z])|\b[Àà] le [A-Z]")
    for p in pairs[0]:
        for m in p["prompt"] + p["chosen"] + p["rejected"]:
            if m["role"] != "system" and isinstance(m.get("content"), str):
                assert not bad.search(m["content"]), m["content"][:200]


def test_weather_fits_the_season():
    rng = random.Random(5)
    for _ in range(300):
        c = P.weather_case(rng, "fr")
        month = next(i for i, name in enumerate(P.MON["fr"], 1) if f" {name}" in c["dayname"])
        lo, hi = P.TMIN_BY_MONTH[month]
        assert lo <= c["tmin"] <= hi and c["tmax"] - c["tmin"] >= 4


def test_swapped_day_is_never_zero():
    rng = random.Random(1)
    for _ in range(200):
        out = P._swap_number("Disponible depuis le 3 juillet 2026 [3].", rng, "fr", {"3"})
        assert out and " 0 juillet" not in out and "-1 juillet" not in out


def test_web_hosts_are_ascii():
    rng = random.Random(2)
    for _ in range(200):
        c = P.web_case(rng, "fr")
        for _, url, _ in c["rows"]:
            assert url.isascii(), url
