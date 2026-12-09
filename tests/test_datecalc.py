"""Exact sums on dates (birds/harness/datecalc.py): what fires, what does not, the values, and the browser's
recompute (static/modules.js ``dateRows``) saying the same as the harness on every case."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from birds.harness import calc, datecalc, modules

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 9)  # a Wednesday

YES = [  # (ask, lang, a piece of the exact facts)
    ("combien de jours entre le 3 mars 2026 et le 15 juin 2026 ?", "fr", "Durée : 104 jours"),
    ("combien de jours entre le 3 mars et le 15 juin 2026 ?", "fr", "Du mardi 3 mars 2026 au lundi 15 juin 2026"),
    ("combien de jours ouvrés entre le 3 et le 15 juin 2026 ?", "fr", "8 jours ouvrés"),
    ("combien de jours du 20 décembre au 5 janvier ?", "fr", "au mardi 5 janvier 2027. Durée : 16 jours"),
    ("nombre de jours entre le 01/01/2026 et le 31/12/2026", "fr", "Durée : 364 jours"),
    ("dans combien de jours est Noël ?", "fr", "Jours restants : 16 jours"),
    ("combien de jours avant le nouvel an ?", "fr", "Jusqu'au vendredi 1er janvier 2027. Jours restants : 23 jours"),
    ("combien de jours depuis le 1er janvier ?", "fr", "Jours écoulés : 342 jours"),
    ("quel âge a quelqu'un né le 14/03/1987 ?", "fr", "Âge : 39 ans ; Précisément : 39 ans, 8 mois et 25 jours"),
    ("quelle date dans 90 jours ?", "fr", "Date : mardi 9 mars 2027"),
    ("dans 3 semaines on sera le combien ?", "fr", "Date : mercredi 30 décembre 2026"),
    ("45 jours ouvrés après le 12 janvier 2027, ça tombe quand ?", "fr", "Date : mardi 16 mars 2027"),
    ("il y a 100 jours c'était quel jour ?", "fr", "Date : lundi 31 août 2026"),
    ("quelle date 1 mois après le 31 janvier 2027 ?", "fr", "Date : dimanche 28 février 2027"),
    ("quel jour de la semaine tombe le 14 juillet 2027 ?", "fr", "Jour : mercredi ; Semaine ISO : 28"),
    ("c'était quel jour le 6 juin 1944 ?", "fr", "Jour : mardi"),
    ("on est quelle semaine ?", "fr", "Semaine ISO : 50 (du 7 au 13 décembre 2026)"),
    ("How many days until Christmas?", "en", "Days left: 16 days"),
    ("how many days between 2026-03-03 and 2026-06-15", "en", "Duration: 104 days"),
    ("What date is 30 business days from today?", "en", "Date: Wednesday 20 January 2027"),
    ("what is the date 6 months after March 3, 2026?", "en", "Date: Thursday 3 September 2026"),
    ("How old is someone born on March 14, 1987?", "en", "Age: 39 years"),
    ("What day of the week was 6/6/1944?", "en", "Day: Tuesday"),
    ("What day of the week is 3/14/2027?", "en", "Sunday 14 March 2027"),  # month first in English
    ("what week number is it?", "en", "ISO week: 50 (7 to 13 December 2026)"),
]
NO = [  # a date in the words, no sum on it (or another module's ask)
    "rédige un mail pour la réunion du 14 juillet",
    "The loan committee meets on 12 March.",
    "quand sort le film dans 2 semaines",
    "combien de jours de congés me reste-t-il au 31 décembre",
    "quel temps fera-t-il dans 3 jours ?",
    "combien de jours dans une année ?",
    "quel jour sommes-nous ?",
    "dans combien de jours sont les vacances de Noël ?",
    "quels sont les jours fériés entre le 1er mai et le 15 juin 2027 ?",
    "planifie une réunion le 3 mars 2027 dans 3 jours quel jour",
    "écris une fonction python qui calcule le nombre de jours entre deux dates",
    "combien de jours entre deux dates ?",
    "quel âge a la tour Eiffel ?",
    "Bonjour",
    "j'ai rendez-vous le 14 mars 2027",
    "explique pourquoi le 29 février existe, quel jour tombe-t-il ?",
]


@pytest.mark.parametrize(("ask", "lang", "want"), YES)
def test_a_date_question_is_computed_by_the_harness(ask, lang, want):
    w, facts = calc.facts_for(ask, lang, TODAY)
    assert w and w["type"] == "calc" and w["kind"] == "date", ask
    assert want in facts, facts
    assert "calc" in modules.asked_kinds(ask)
    assert w["today"] == "2026-12-09" and w["lang"] == lang
    assert all(i["type"] in ("date", "number") for i in w["inputs"]) and sum(1 for r in w["rows"] if r.get("main")) == 1


@pytest.mark.parametrize("ask", NO)
def test_a_date_without_a_sum_gives_no_card(ask):
    for lang in ("fr", "en"):
        got = datecalc.detect(ask, lang, TODAY)
        assert got is None, (ask, got)


def test_the_sums_at_the_edges_of_the_calendar():
    assert datecalc.add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)  # a leap year
    assert datecalc.add_months(date(2027, 3, 31), -1) == date(2027, 2, 28)
    assert datecalc.add_months(date(2026, 11, 30), 14) == date(2028, 1, 30)
    assert datecalc.add_months(date(2999, 12, 1), 1) is None
    assert datecalc.ymd_between(date(1987, 3, 14), TODAY) == (39, 8, 25)
    assert datecalc.ymd_between(date(2024, 2, 29), date(2025, 2, 28)) == (0, 11, 30)
    assert datecalc.ymd_between(date(2024, 2, 29), date(2025, 3, 1)) == (1, 0, 1)
    assert datecalc.next_birthday(date(2000, 2, 29), date(2027, 1, 10)) == date(2027, 3, 1)
    assert datecalc.next_birthday(date(2000, 2, 29), date(2028, 1, 10)) == date(2028, 2, 29)
    assert datecalc.next_birthday(date(1987, 12, 9), TODAY) == TODAY  # today counts
    # a Friday + 1 working day is the Monday; a Monday − 1 the Friday; a Saturday + 1 the Monday
    assert datecalc.add_business(date(2026, 12, 11), 1) == date(2026, 12, 14)
    assert datecalc.add_business(date(2026, 12, 14), -1) == date(2026, 12, 11)
    assert datecalc.add_business(date(2026, 12, 12), 1) == date(2026, 12, 14)
    assert datecalc.week_text(date(2027, 1, 1), "fr") == "53 (du 28 décembre 2026 au 3 janvier 2027)"
    assert datecalc.week_text(date(2027, 2, 3), "fr") == "5 (du 1er au 7 février 2027)"
    assert datecalc.year_day_text(date(2028, 12, 31), "en") == "366th of 366"
    assert [datecalc.year_day_text(date(2027, 1, d), "en")[:4] for d in (1, 2, 3, 11, 22)] == [
        "1st ", "2nd ", "3rd ", "11th", "22nd"]  # fmt: skip


def test_working_days_are_counted_as_a_calendar_would():
    rng = random.Random(7)
    for _ in range(400):
        a = date(2020, 1, 1) + timedelta(days=rng.randrange(4000))
        b = a + timedelta(days=rng.randrange(900))
        brute = sum(1 for i in range(1, (b - a).days + 1) if (a + timedelta(days=i)).weekday() < 5)
        assert datecalc.business_between(a, b) == brute
        n = rng.randrange(1, 300)
        end = datecalc.add_business(a, n)
        assert end.weekday() < 5 and datecalc.business_between(a, end) == n
        assert datecalc.add_business(end, -n).weekday() < 5


def test_a_wrong_date_or_a_date_out_of_range_never_raises():
    for ask in ("combien de jours entre le 31/02/2026 et le 15/06/2026 ?", "quel jour tombe le 32 mars 2027 ?",
                "quelle date dans 999999 jours ?", "quelle date 99999 ans après le 1er janvier 2026 ?",
                "quel âge a quelqu'un né le 14/03/2099 ?", "quel jour tombe le 00/00/0000 ?"):  # fmt: skip
        assert calc.facts_for(ask, "fr", TODAY) == (None, ""), ask


def test_the_older_calculator_still_reads_its_own_asks():
    assert calc.detect("combien font 17 % de 3 450 € ?")["kind"] == "percent_of"
    assert calc.detect("mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %")["kind"] == "loan"
    assert calc.detect("convertis 5 miles en km")["kind"] == "unit"
    # a correction of a loan is still merged, and a date sum is never taken for one
    assert calc.refine("non, plutôt sur 25 ans", "mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %")
    assert calc.refine_chain("et à 4 % ?", ["combien de jours entre le 3 mars 2026 et le 15 juin 2026 ?"]) is None


def _cards() -> list[dict]:
    rng = random.Random(11)
    out = [calc.facts_for(ask, lang, TODAY)[0] for ask, lang, _ in YES]
    day = lambda: date(1950, 1, 1) + timedelta(days=rng.randrange(40_000))  # noqa: E731
    for _ in range(120):
        lang = rng.choice(("fr", "en"))
        today = day()
        a, b = day(), day()
        got = rng.choice([
            {"op": "span", "a": a, "b": b, "business": rng.random() < 0.3},
            {"op": "span", "a": min(a, today), "b": max(a, today), "countdown": True, "past": a < today,
             "business": False},
            {"op": "add", "start": a, "n": rng.randrange(1, 300), "back": rng.random() < 0.4,
             "unit": rng.choice(("day", "bday", "week", "month", "year"))},
            {"op": "age", "born": min(a, today)},
            {"op": "day", "date": a, "main": rng.choice(("weekday", "week"))},
        ])  # fmt: skip
        out.append(datecalc.card({"kind": "date", "today": today, **got}, lang))
    return out


def test_the_browser_recomputes_a_date_card_as_the_harness_wrote_it():
    """static/modules.js ``dateRows`` from a card's own inputs gives the card's caption and rows, in both languages:
    changing a date in the card can never show another rule than the harness's."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    cards = _cards()
    script = (
        f'import {{ dateRows }} from "{(ROOT / "birds/web/static/modules.js").as_posix()}";\n'
        "let raw = ''; for await (const c of process.stdin) raw += c;\n"
        "const out = JSON.parse(raw).map((w) => dateRows(w, Object.fromEntries(w.inputs.map((i) => [i.key, i.value]))));\n"
        "console.log(JSON.stringify(out));\n"
    )
    r = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps(cards), capture_output=True,
                       text=True, timeout=60, cwd=ROOT)  # fmt: skip
    assert r.returncode == 0, r.stderr[-2000:]
    for w, got in zip(cards, json.loads(r.stdout), strict=True):
        assert got, w
        assert got["caption"] == w["caption"], (w, got)
        assert [(x["label"], x["value"], bool(x["main"])) for x in got["rows"]] == [
            (x["label"], x["value"], bool(x.get("main"))) for x in w["rows"]], (w, got)  # fmt: skip
