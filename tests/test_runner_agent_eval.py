"""The runner-agent eval's fixed set and scorer, offline (scripts/runner_agent_eval.py)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_P = Path(__file__).resolve().parents[1] / "scripts" / "runner_agent_eval.py"
_spec = importlib.util.spec_from_file_location("runner_agent_eval", _P)
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)
CASE = {c[0]: c for c in ev.CASES}


def test_the_set_is_the_documented_one():
    assert [c[0] for c in ev.CASES] == ["arith", "interest", "loan", "stats", "csv", "units", "dates", "fri13",
                                        "primes", "claim", "invoice", "sheet", "welch", "price", "chart", "followup",
                                        "ctrl_hello", "ctrl_capital"]  # fmt: skip
    assert sum(len(c[2]) for c in ev.CASES) == 19  # 18 cases, the follow-up has two turns
    assert sum(c[6] != "control" for c in ev.CASES) == 16
    assert {c[1] for c in ev.CASES} == {"fr", "en"}


def test_references_match_the_table():
    out = ev.check_references()
    assert out["welch_t"] == pytest.approx(4.37, abs=0.01)
    assert ev.statistics.mean(ev.TEMPS) == pytest.approx(12.5) and len(ev.TEMPS) == 12
    assert ev.TEMPS[0] == 4.2 and ev.TEMPS[-1] == 4.9


@pytest.mark.parametrize(
    "text,want",
    [
        ("Mensualité : 1 159,92 €", 1159.92),
        ("Mensualité : 1 159,92 €", 1159.92),
        ("vous aurez 15 633,73 €", 15633.73),
        ("t = 4,37", 4.37),
        ("about 1,159.92 per month", 1159.92),
        ("somme : 142 913 828 922", 142913828922),
        ("somme : 142 913 828 922", 142913828922),
        ("1.159,92 €", 1159.92),
        ("total 936,700", 936700),
        ("2^32 + 1 = 641 × 6700417", 6700417),
        ("**−12 345**", 12345),
    ],
)
def test_numbers_reads_french_and_english_formats(text, want):
    assert ev.has_number(ev.numbers(text), want, 0.001), ev.numbers(text)


def test_numbers_keep_operators_apart_and_do_not_glue_lists():
    got = ev.numbers("2^32 + 1 = 641x6700417 ; valeurs 12, 15, 9")
    assert 32 in got and 641 in got and 6700417 in got and 2 in got
    assert 12 in got and 15 in got and 9 in got and 12159 not in got


def test_tolerance():
    assert ev.has_number([15633.2], 15633.73, 1) and not ev.has_number([15631.0], 15633.73, 1)
    assert ev.has_number([1159.9], 1159.92, 0.05) and not ev.has_number([1160.0], 1159.92, 0.05)


def test_score_loan_and_partial():
    assert ev.score(CASE["loan"], "La mensualité est de **1 159,92 €**.", True, False)["correct"]
    got = ev.score(CASE["stats"], "Moyenne 16,375 ; médiane 15 ; écart type 7,1", True, False)
    assert not got["correct"] and got["partial"] == pytest.approx(2 / 3, abs=0.01) and got["missing"] == ["6.8"]


def test_score_regexes():
    claim = CASE["claim"]
    assert ev.score(claim, "Non : 2^32 + 1 = 4 294 967 297 = 641 × 6 700 417.", True, False)["correct"]
    assert ev.score(claim, "Il n’est pas premier : 641 × 6700417.", True, False)["correct"]
    assert not ev.score(claim, "Oui, il est premier (641, 6700417).", True, False)["correct"]
    welch = CASE["welch"]
    yes = "Welch: t = 4.37, p = 0.0011. The difference is significant at 5 %."
    no = "Welch: t = 4.37, p = 0.0011. The difference is not significant."
    assert ev.score(welch, yes, True, False)["correct"] and not ev.score(welch, no, True, False)["correct"]
    dates = CASE["dates"]
    assert ev.score(dates, "529 jours ; le 25/12/2027 est un samedi.", True, False)["correct"]
    assert not ev.score(dates, "529 jours ; c'est un dimanche.", True, False)["correct"]
    inv = CASE["invoice"]
    good = "Le total indiqué est erroné : 989,30 € HT, soit 1 187,16 € TTC."
    assert ev.score(inv, good, True, False)["correct"]
    assert not ev.score(inv, "Total 989,30 € HT, 1 187,16 € TTC.", True, False)["correct"]
    csv = CASE["csv"]
    ok = "Nord 251 600 ; Sud 195 400 ; Est 302 700 ; Ouest 187 000 ; total 936 700 ; Ouest progresse de 13,47 %."
    assert ev.score(csv, ok, True, False)["correct"]


def test_score_figure_and_controls():
    assert ev.score(CASE["chart"], "Moyenne annuelle : 12,5 °C.", True, True)["correct"]
    assert ev.score(CASE["chart"], "Moyenne annuelle : 12,5 °C.", True, False)["missing"] == ["figure"]
    assert ev.score(CASE["ctrl_hello"], "Bonjour, je suis Bird.", False, False)["correct"]
    assert not ev.score(CASE["ctrl_hello"], "Bonjour, je suis Bird.", True, False)["correct"]
    assert ev.score(CASE["ctrl_capital"], "The capital is Canberra.", False, False)["correct"]
    assert not ev.score(CASE["ctrl_capital"], "The capital is Sydney.", False, False)["correct"]


def test_turn_facts_from_events():
    term_ok = {"type": "terminal", "lang": "python", "exit_code": 0, "stderr": "", "images": [{"name": "t.png"}]}
    term_ne = {"type": "terminal", "lang": "python", "exit_code": 1, "stderr": "NameError: name 'df' is not defined"}
    events = [
        {"type": "step", "tool": "run_python", "status": "running", "info": {}},
        {"type": "step", "tool": "run_python", "status": "done", "info": {}},
        {"type": "widget", "widgets": [term_ne]},
        {"type": "step", "tool": "run_python", "status": "done", "info": {}},
        {"type": "widget", "widgets": [term_ok]},
        {"type": "step", "tool": "make_slides", "status": "denied", "summary": "Limite d'actions par requête atteinte"},
        {"type": "answer", "content": "Fait.", "stop_reason": "answer", "charts": []},
        {"type": "usage", "completion_tokens": 321},
    ]
    f = ev.turn_facts(events)
    assert (f["runs"], f["failed_runs"], f["name_errors"], f["denied_cap"]) == (2, 1, 1, 1)
    assert f["figure"] and f["widgets"] == ["terminal"] and f["output_tokens"] == 321
    assert f["answer"] == "Fait." and f["stop_reason"] == "answer"


def test_aggregate_and_table(tmp_path):
    rows = [
        {"id": "arith", "kind": "compute", "correct": True, "partial": 1.0, "python_used": True, "runs": 1,
         "failed_runs": 0, "name_errors": 0, "wall_s": 10.0, "generations": 2, "denied_cap": 0},
        {"id": "loan", "kind": "compute", "correct": False, "partial": 0.0, "python_used": False, "runs": 0,
         "failed_runs": 0, "name_errors": 0, "wall_s": 20.0, "generations": 1, "denied_cap": 0},
        {"id": "ctrl_hello", "kind": "control", "correct": True, "partial": 1.0, "python_used": False, "runs": 0,
         "failed_runs": 0, "name_errors": 0, "wall_s": 5.0, "generations": 1, "denied_cap": 0},
    ]  # fmt: skip
    a = ev.aggregate(rows)
    assert a["accuracy"] == 0.5 and a["python_use"] == 0.5 and a["control_false_use"] == 0 and a["wall_median"] == 10
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"meta": {"arm": "before"}, "rows": rows}), encoding="utf-8")
    md = ev.table([str(p), str(p)])
    assert "| arith | ✓ · 1 (0) · 10 | ✓ · 1 (0) · 10 |" in md and "| exactitude (16 cas de calcul) | 0.5 | 0.5 |" in md
