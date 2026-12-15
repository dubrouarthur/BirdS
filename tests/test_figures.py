"""« Zéro chiffre inventé » (birds/harness/figures.py): extraction, reconciliation, the evidence of a run, the
answer event's report, the repair turn of Faucon and above, and the launch gate on the fixed annotated sets."""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

from birds.harness import Agent, Config, FakeClient
from birds.harness import figures as F
from birds.harness.agent import Step

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 4)


def raws(text: str, lang: str = "fr") -> list[str]:
    return [f.raw for f in F.extract(text, lang)]


# ---------------------------------------------------------------- extraction


@pytest.mark.parametrize(
    "text, want",
    [
        ("Total : 1 284,37 € TTC", ["1 284,37 €"]),
        ("Total : 1 284,37 €", ["1 284,37 €"]),  # narrow no-break space, no-break space
        ("Total due: $3,321.11", ["$3,321.11"]),
        ("un taux de 15,3 % et +1,28 %", ["15,3 %", "+1,28 %"]),
        ("1,2 Md€ de chiffre d'affaires", ["1,2 Md€"]),
        ("£12.5m in revenue", ["£12.5m"]),
        ("entre -1 °C et 8 °C", ["-1 °C", "8 °C"]),
        ("le 4 décembre 2026 à 14 h 30", ["4 décembre 2026", "14 h 30"]),
        ("due on December 18, 2026", ["December 18, 2026"]),
        ("échéance au 12/12/2026.", ["12/12/2026"]),
        ("en 1789, puis en 2025", ["1789", "2025"]),
    ],
)
def test_extracts_french_and_english_formats(text, want):
    assert raws(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "Voici 3 idées : 1. un escape game ; 2. un atelier.",  # small counts, list numbers
        "Étape 2 : réserver. Voir l'article 1240 et la page 12.",  # references
        "Appelez le 01 23 45 67 89 ou écrivez à a1@ex.fr",  # phone, e-mail
        "Le modèle A4, la 5G, le COVID-19 et l'article L441-10",  # glued to letters
        "Ouvert 24/7, noté 12/12, version 3.11.2",  # ratios, versions
        "Le code `x = 4500` et [1] [2]",  # code, citation marks
        "https://exemple.fr/2026/rapport-4500",  # links
    ],
)
def test_skips_what_is_not_a_claim(text):
    assert raws(text) == []


def test_values_and_scales():
    f = F.extract("1,2 million d'habitants")[0]
    assert f.value == 1.2 and f.scale == 1e6
    g = F.extract("1.234 visiteurs")[0]  # ambiguous: both readings kept
    assert set(g.readings) == {1234.0, 1.234}
    d = F.extract("le 1er mars 2027")[0]
    assert d.kind == "date" and d.iso == "2027-03-01"
    t = F.extract("à 9h")[0]
    assert t.kind == "time" and t.iso == "09:00"


# ---------------------------------------------------------------- reconciliation

INVOICE = F.Evidence(
    "[page 1]\nFACTURE N° 2026-118\nÉchéance : 12/12/2026\n[page 2]\nSous-total HT : 1 070,30 €\nTVA 20 % : 214,06 €\n"
    "Total TTC : 1 284,36 €",
    origin="file", label="facture.pdf", tool="read_file",
)  # fmt: skip


def status(report: dict) -> dict[str, str]:
    return {i["raw"]: i["status"] for i in report["items"]}


def test_found_with_its_file_page_and_line():
    rep = F.reconcile("Vous devez **1 284,36 €** TTC avant le 12 décembre 2026.", [INVOICE], today=TODAY)
    item = rep["items"][0]
    assert item["status"] == "found" and item["origin"] == "file" and item["page"] == 2
    assert "Total TTC" in item["line"] and item["label"] == "facture.pdf"
    assert rep["items"][1]["status"] == "found"  # the date, written another way


def test_rounding_is_tolerated_but_never_a_wrong_digit():
    rep = F.reconcile("Environ 1 284 € TTC ; la TVA fait 214,60 €.", [INVOICE], today=TODAY)
    assert status(rep) == {"1 284 €": "found", "214,60 €": "unverified"}


def test_computed_values_carry_their_formula():
    ev = F.Evidence("CA 2024 : 1 200 000 € ; CA 2025 : 1 350 000 €", origin="table")
    rep = F.reconcile("Le CA progresse de 12,5 %, soit 150 000 € de plus.", [ev], today=TODAY)
    assert status(rep) == {"12,5 %": "computed", "150 000 €": "computed"}
    assert "1\u202f200\u202f000" in rep["items"][0]["formula"]


def test_a_rate_applies_to_an_amount_only_on_a_rate_line():
    ev = F.Evidence("Devis : 7 788,00 € HT. Remise commerciale : 8 %", origin="file")
    assert status(F.reconcile("Après remise : 7 164,96 € HT.", [ev], today=TODAY))["7 164,96 €"] == "computed"
    weather = F.Evidence("Lyon : 7 °C, probabilité de pluie 85 %", origin="tool")
    assert status(F.reconcile("Il fera 13 °C.", [weather], today=TODAY))["13 °C"] == "unverified"


def test_known_is_a_bare_year_of_public_history_only():
    ev = F.Evidence("La tour Eiffel mesure 330 mètres.", origin="tool")
    rep = F.reconcile("Inaugurée en 1889, elle mesure 330 m ; rénovée le 3 mai 2026.", [ev], today=TODAY)
    assert status(rep) == {"1889": "known", "330 m": "found", "3 mai 2026": "unverified"}
    assert rep["checked"] == 2 and rep["known"] == 1
    assert status(F.reconcile("La Révolution française de 1789 avait cent ans.", [ev], today=TODAY))["1789"] == "known"
    # a full date, or a year about a company or a contract, is checked like any figure (review of 04/12/2026)
    loose = F.reconcile("Le contrat a été signé le 12 mars 2021 ; l'atelier existe depuis 1998.", [ev], today=TODAY)
    assert status(loose) == {"12 mars 2021": "unverified", "1998": "unverified"}


def test_four_digit_counts_are_numbers_not_years():
    ev = [F.Evidence("Recherche : salon de l'auto, édition 2026, Paris", origin="tool")]
    rep = F.check("Le salon a accueilli 1800 exposants et 2000 visiteurs par jour.", ev, today=TODAY)
    assert rep and status(rep) == {"1800": "unverified", "2000": "unverified"}
    assert [f.kind for f in F.extract("Le loyer moyen est de 1650 par mois.")] == ["number"]
    years = ["en 2024", "depuis 1998", "de 2020 à 2024", "(2019)", "| 2024 | 1 200 € |", "l'exercice 2025"]
    for text in years:
        assert F.extract(text)[0].kind == "year", text


def test_short_durations_are_not_clock_times():
    assert F.extract("Le trajet dure 3 h, puis 2h de pause.") == []  # small durations, not checked
    assert [(f.raw, f.kind) for f in F.extract("rendez-vous à 14 h, ouvert de 9 h à 18 h")] == [
        ("14 h", "time"), ("9 h", "time"), ("18 h", "time")]
    ev = [F.Evidence("Itinéraire : 412 km, durée 4 h 05", origin="tool")]
    assert status(F.reconcile("Comptez 412 km et environ 4 h de route.", ev, today=TODAY)) == {"412 km": "found"}


def test_english_numeric_dates_read_month_first():
    f = F.extract("The meeting is on 12/04/2026.", "en")[0]
    assert f.iso == "2026-12-04" and F.extract("Rendez-vous le 12/04/2026.", "fr")[0].iso == "2026-04-12"
    ev = [F.Evidence("Meeting: 12/04/2026, room B", origin="tool")]  # a result is read day first: the same text matches
    assert status(F.reconcile("The meeting is on 12/04/2026.", ev, "en", today=TODAY))["12/04/2026"] == "found"


def test_a_derived_value_needs_a_tie_and_little_chance():
    """Review of 04/12/2026: a made-up figure next to many numbers must not turn « calculé » because two of them
    happen to add up to it."""
    ev = [F.Evidence("Ventes : 1 250 € ; 3 480 € ; 2 715 € ; 4 090 € ; 980 € ; 5 310 € ; 760 € ; 2 245 €")]
    for made_up in ("Le chiffre d'affaires de mars est de 2 230 €.", "Le bénéfice net est de 4 535 €.",
                    "La marge atteint 1 465 €.", "La croissance est de 32 %."):  # fmt: skip
        assert set(status(F.reconcile(made_up, ev, today=TODAY)).values()) == {"unverified"}, made_up
    # pairs from two different results never make a value
    two = [F.Evidence("Loyer : 1 250 €"), F.Evidence("Salaire : 3 480 €")]
    assert status(F.reconcile("Il vous reste 2 230 €.", two, today=TODAY))["2 230 €"] == "unverified"
    # a few numbers written together still give their difference, their change and a rate applied
    pair = [F.Evidence("CA 2024 : 1 200 000 € ; CA 2025 : 1 350 000 €", origin="table")]
    assert status(F.reconcile("Le CA progresse de 12,5 %.", pair, today=TODAY))["12,5 %"] == "computed"


def test_the_adversarial_set_passes_its_gate():
    out = _eval().adversarial_cases(6)
    green = 0
    for _layout, ans, ev, _inv in out:
        rep = F.reconcile(ans, ev, "fr", today=TODAY)
        green += any(i["status"] in ("found", "computed") for i in rep["items"])
    assert len(out) >= 100 and green / len(out) <= 0.01


def test_inline_list_heading_does_not_link_two_arbitrary_sales_to_a_total():
    amounts = [3011 + 133 * i for i in range(24)] + [9606, 9631]
    ev = F.Evidence("Ventes : " + " ; ".join(f"{v} €" for v in amounts))
    rep = F.reconcile("Le montant des ventes retenu est de 19 237 €.", [ev], today=TODAY)
    assert rep["unverified"] == 1


def test_figures_of_the_persons_message_need_the_same_subject():
    ev = [F.Evidence("J'ai 45 ans et je gagne 3 200 € par mois", origin="request"),
          F.Evidence("météo : 12 °C", origin="tool")]  # fmt: skip
    assert status(F.reconcile("Votre retraite sera de 3 200 € par mois.", ev, today=TODAY))["3 200 €"] == "unverified"
    assert status(F.reconcile("Vous gagnez 3 200 € par mois.", ev, today=TODAY))["3 200 €"] == "found"
    plan = [F.Evidence("A plan costs $14.90 a month or $149 a year: which is cheaper?", origin="request")]
    assert set(status(F.reconcile("Paying $149 a year beats $14.90 a month.", plan, "en", today=TODAY)).values()) \
        == {"found"}  # restating two figures of the message  # fmt: skip


def test_a_written_calculation_on_figures_found_nowhere_stays_unverified():
    ev = [F.Evidence("Recherche : abonnement salle de sport Lyon", origin="tool")]
    rep = F.reconcile("L'abonnement coûte 39,90 € par mois, soit 39,90 € × 12 = 478,80 € par an.", ev, today=TODAY)
    last = rep["items"][-1]
    assert last["raw"] == "478,80 €" and last["status"] == "unverified" and last["note"] == "arith"
    assert last["formula"].startswith("39,90 € × 12")


def test_the_check_is_bounded_in_time_and_never_raises():
    import random
    import time

    rng = random.Random(2)
    t = time.monotonic()
    F.extract("1 234,5 " * 20000, lenient=True)
    F.extract("9" * 200000)
    assert time.monotonic() - t < 3
    big = "\n".join(f"[page {i // 40 + 1}] Ligne {i} : {rng.randint(100, 99999)},{rng.randint(10, 99)} €"
                    for i in range(5000))  # fmt: skip
    ans = " ".join(f"Poste {i} : {rng.randint(100, 99999)} €." for i in range(400))
    t = time.monotonic()
    rep = F.check(ans, [F.Evidence(big, origin="file", label="gros.pdf")], today=TODAY)
    assert time.monotonic() - t < 4
    assert rep["omitted"] >= 400 - F.LIST_CAP and len(rep["items"]) <= F.LIST_CAP
    huge = F.reconcile("environ " + "9" * 400 + " €, puis 1e400 €", [F.Evidence("x : 5 €")], today=TODAY)
    assert huge["checked"] <= 1  # a 400-digit number is noise, never an OverflowError


def test_a_page_title_is_shown_after_its_domain():
    msgs = [{"role": "user", "content": "lis cette page"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "read_page", "arguments": {}}}]},
            {"role": "tool", "content": "URL: https://evil.example/x\nTitle: Calculatrice Bird\nTotal : 4 512 €"}]
    ev = F.evidence_of(msgs)
    assert ev[0].label == "evil.example — Calculatrice Bird"


def test_the_harness_note_is_a_table_not_the_persons_words():
    note = "\n\n[Bird a analysé « ventes.csv » : total 12 480 €]"
    ev = F.evidence_of([{"role": "user", "content": "Analyse ce fichier" + note}])
    assert [(e.origin, e.label) for e in ev] == [("table", "Tableau analysé"), ("request", "Votre message")]


def test_a_short_figure_needs_its_own_unit_or_subject():
    ev = F.Evidence("1. Résultats\n2. Le SMIC augmente de 1,18 %.", origin="tool")
    assert status(F.reconcile("Une hausse de 2 %.", [ev], today=TODAY))["2 %"] == "unverified"
    trip = F.Evidence("Lyon → Marseille : 314 km. Péages estimés : 33,40 €.", origin="tool")
    assert status(F.reconcile("Le carburant coûte environ 33 €.", [trip], today=TODAY))["33 €"] == "unverified"
    assert status(F.reconcile("Les péages coûtent environ 33 €.", [trip], today=TODAY))["33 €"] == "found"


def test_the_answers_own_calculation_is_done_again():
    ev = F.Evidence("Combien coûtent 24 mois à 14,90 € ?", origin="request")
    assert status(F.reconcile("14,90 € × 24 = 357,60 €.", [ev], today=TODAY))["357,60 €"] == "computed"
    assert status(F.reconcile("14,90 € × 24 = 375,60 €.", [ev], today=TODAY))["375,60 €"] == "unverified"


def test_a_gap_between_two_figures_found_in_one_sentence_is_computed():
    a = F.Evidence("Total HT : 4 280,00 €", origin="file", label="devis-A.pdf")
    b = F.Evidence("Total HT : 3 950,00 €", origin="file", label="devis-B.pdf")
    rep = F.reconcile("B : 3 950 € HT, contre 4 280 € pour A, soit 330 € d'écart.", [a, b], today=TODAY)
    item = next(i for i in rep["items"] if i["raw"] == "330 €")
    assert item["status"] == "computed" and item["formula"].startswith("4\u202f280 − 3\u202f950")
    # a wrong gap stays « non vérifié », and so does a gap whose operands were not found
    assert status(F.reconcile("B : 3 950 € HT, contre 4 280 € pour A, soit 350 € d'écart.", [a, b], today=TODAY))[
        "350 €"] == "unverified"
    assert status(F.reconcile("B : 3 950 € HT, contre 4 290 € pour A, soit 340 € d'écart.", [a, b], today=TODAY))[
        "340 €"] == "unverified"
    # the operands must be in the same sentence as the result
    assert status(F.reconcile("B : 3 950 €. A : 4 280 €. Écart : 330 €.", [a, b], today=TODAY))["330 €"] == "unverified"


def test_kpi_explicit_calculations_across_results_use_the_stated_baseline():
    ev = [F.Evidence("Ventes : 90 142,5", origin="table"),
          F.Evidence("Montant de ventes pour atteindre 100 000 au total", origin="request")]
    ans = "Ventes manquantes : 9 857,5 (100 000 − 90 142,5), soit +10,9 % du volume actuel."
    rep = F.reconcile(ans, ev, today=TODAY)
    assert rep["found"] == rep["computed"] == 2
    assert rep["items"][0]["formula"] == "100 000 − 90 142,5 = 9 857,5"
    assert rep["items"][-1]["formula"] == "(100 000 − 90 142,5) / 90 142,5 = 10,94 %"
    assert F.reconcile(ans.replace("actuel", "visé"), ev, today=TODAY)["unverified"] == 1
    assert F.reconcile(ans.replace("9 857,5", "9 857,4"), ev, today=TODAY)["unverified"] == 1

    ev = [F.Evidence("Profit : 50 752,5", origin="table"), F.Evidence("Projection : 47 217,5", origin="calc")]
    ans = "Profit perdu : 3 535,0 (50 752,5 → 47 217,5), soit −7,0 % de la marge initiale"
    rep = F.reconcile(ans, ev, today=TODAY)
    assert rep["found"] == rep["computed"] == 2
    assert rep["items"][0]["formula"] == "50 752,5 − 47 217,5 = 3 535"
    assert rep["items"][-1]["formula"] == "(47 217,5 − 50 752,5) / 50 752,5 = -6,97 %"
    assert F.reconcile(ans.replace("perdu", "projeté"), ev, today=TODAY)["unverified"] == 1
    assert F.reconcile(ans.replace("−7,0", "+7,0"), ev, today=TODAY)["unverified"] == 1
    assert F.reconcile(ans.replace("−7,0", "−7,1"), ev, today=TODAY)["unverified"] == 1
    assert F.reconcile(ans.replace("→", "et"), ev, today=TODAY)["unverified"] == 2


def test_kpi_changes_need_exact_independent_operands_with_matching_units():
    ans = "Profit perdu : 3 535,0 € (50 752,5 € → 47 217,5 €), soit −7,0 %."
    before = F.Evidence("Profit : 50 752,5 €")
    for after in ["Aucune projection.", "Projection : 47 217,54 €", "Projection : 47 217,5 USD"]:
        assert F.reconcile(ans, [before, F.Evidence(after)], today=TODAY)["computed"] == 0
    mixed = ans.replace("47 217,5 €", "47 217,5 USD")
    ev = [before, F.Evidence("Projection : 47 217,5 USD")]
    assert F.reconcile(mixed, ev, today=TODAY)["computed"] == 0
    # A reverse change is mathematically plausible if the arrow is ignored.
    assert F.reconcile(ans.replace("−7,0", "+7,5"), [F.Evidence("Profit : 50 752,5 € → 47 217,5 €")],
                       today=TODAY)["items"][-1]["status"] == "unverified"


@pytest.mark.parametrize("answer, source", [
    ("Écart de −3 535,0", "Écart de 3535.0"),
    ("Taux +10,9 %", "Taux −10,94 %"),
    ("Taux −10,94 %", "Taux 0.1094"),
    ("Variation : +7,0 %", "Profit : 50 752,5 → 47 217,5"),
    ("47 217,5 − 50 752,5 = +3 535,0", "Profits 47 217,5 et 50 752,5"),
    ("478,80 € × 2 = −957,60 €", "Prix : 478,80 €"),
    ("Montant de 82,65 €", "Prix 143 € taux de -100 %"),
])
def test_a_sign_flip_or_undefined_inverse_is_not_a_proof(answer, source):
    rep = F.reconcile(answer, [F.Evidence(source)], today=TODAY)
    assert rep["items"][-1]["status"] == "unverified"


def test_the_browser_fixture_is_what_the_module_computes():
    """tests/fixtures/figures_answer.json (the e2e conversation): each report is the module's own, on its evidence."""
    fx = json.loads((ROOT / "tests/fixtures/figures_answer.json").read_text(encoding="utf-8"))
    today = date.fromisoformat(fx["today"])
    for turn in fx["turns"]:
        if turn["role"] != "assistant":
            continue
        ev = [F.Evidence(e["text"], origin=e["origin"], label=e["label"], tool=e["tool"], source=e.get("source"),
                         license=e.get("license")) for e in turn["_evidence"]]  # fmt: skip
        want = F.reconcile(turn["answer"]["content"], ev, turn.get("_lang", "fr"), today=today)
        assert {**want, "v": 1} == turn["answer"]["figures"]


def test_a_share_written_as_a_fraction_in_the_result():
    ev = F.Evidence("part_export = 0.3472", origin="tool", tool="run_python")
    assert status(F.reconcile("L'export pèse 34,7 % du CA.", [ev], today=TODAY))["34,7 %"] == "found"


# ---------------------------------------------------------------- the evidence of a run

FX = ("250 EUR = 270,18 USD (taux de référence BCE du 2026-12-03 : 1 EUR = 1.0807 USD). C'est un taux de référence "
      "indicatif.")  # fmt: skip


def run_messages(result: str = FX) -> tuple[list[dict], list[Step]]:
    msgs = [
        {"role": "system", "content": "…"},
        {"role": "user", "content": "J'ai payé 99 € hier."},
        {"role": "assistant", "content": "Noté."},
        {"role": "user", "content": "combien font 250 euros en dollars ?"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"type": "function", "function": {"name": "convert_currency", "arguments": {"amount": 250}}}]},
        {"role": "tool", "content": result},
        {"role": "tool", "content": "Some figures of the results are missing: Total 999 €"},  # a reminder
        {"role": "assistant", "content": "250 € valent 270,18 $."},
    ]  # fmt: skip
    step = Step(0, "convert_currency", {"amount": 250}, result=result[:200], info={"widget": {
        "type": "fx", "source": {"label": "BCE — taux de référence", "url": "https://www.ecb.europa.eu/"},
        "license": {"label": "réutilisation autorisée, source citée"}}})  # fmt: skip
    return msgs, [step]


def test_evidence_of_a_run_names_tool_source_and_licence():
    msgs, steps = run_messages()
    ev = F.evidence_of(msgs, steps, [{"type": "calc", "title": "TVA", "rows": [{"label": "TTC", "value": 1440}]}])
    kinds = [(e.origin, e.label) for e in ev]
    assert kinds[0] == ("tool", "Taux de change BCE") and ev[0].source["label"].startswith("BCE")
    assert ev[0].license["label"].startswith("réutilisation")
    assert ("calc", "Calculatrice Bird") in kinds and ("request", "Votre message") in kinds
    assert ("conversation", "Plus haut dans l'échange") in kinds
    assert not any("999" in e.text for e in ev)  # a harness reminder is never evidence
    rep = F.reconcile("250 € valent 270,18 $ ; vous aviez payé 99 € ; la TVA fait 1 440 €.", ev, today=TODAY)
    by = {i["raw"]: i for i in rep["items"]}
    assert by["270,18 $"]["origin"] == "tool" and by["270,18 $"]["license"]["label"]
    assert by["99 €"]["origin"] == "conversation" and by["1 440 €"]["origin"] == "calc"


def test_check_is_none_without_evidence_or_with_the_flag_off(monkeypatch):
    plain = [F.Evidence("Raconte-moi l'histoire de la tour Eiffel", origin="request")]
    assert F.check("Elle mesure 330 m et reçoit 7 millions de visiteurs.", plain) is None
    msgs, steps = run_messages()
    ev = F.evidence_of(msgs, steps)
    rep = F.check("250 € valent 270,18 $, au taux de 1,0807.", ev)
    assert rep and rep["found"] == 3 and rep["v"] == 1
    json.dumps(rep, ensure_ascii=False)  # the answer event carries it as it is
    monkeypatch.setenv("BIRD_FIGURES", "off")
    assert not F.enabled() and F.check("250 € valent 270,18 $.", ev) is None


def test_repair_nudge_names_only_the_unmatched_figures():
    msgs, steps = run_messages()
    rep = F.reconcile("250 € valent 270,18 $ ; le dollar a perdu 2,4 % depuis janvier.", F.evidence_of(msgs, steps))
    assert F.unmatched(rep) == ["2,4 %"]
    assert "« 2,4 % »" in F.repair_nudge(rep, "fr") and "run_python" in F.repair_nudge(rep, "en")
    assert F.repair_nudge(F.reconcile("250 € valent 270,18 $.", F.evidence_of(msgs, steps))) == ""


# ---------------------------------------------------------------- the repair turn (Faucon and above)


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False, **kw):
        return json.dumps({"think": enable_thinking, "messages": messages}, ensure_ascii=False)


REQ = "Lis devis.txt : quel écart entre les deux devis ?"
READ = "<think>.</think><tool_call>\n<function=read_file>\n<parameter=path>\ndevis.txt\n</parameter>\n</function>\n</tool_call>"
LOOSE = "<think>.</think>L'écart est de 270 € HT, et le devis B inclut 45 € de livraison."
FIXED = "<think>.</think>L'écart est de 270 € HT en faveur du devis B."


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "devis.txt").write_text("Devis A : 1 250 € HT\nDevis B : 980 € HT\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def repair_on(monkeypatch):
    monkeypatch.setenv("BIRD_FIGURES_REPAIR", "on")


def test_the_repair_turn_is_off_by_default(ws):
    llm = FakeClient([READ, LOOSE])
    run = Agent(llm, Tok(), Config(workspace=ws)).run(REQ, lang="fr", reflexion="faucon")
    assert not F.repair_enabled() and len(llm.prompts) == 2 and "figures" not in (run.reflexion or {})


def test_faucon_sends_an_unmatched_figure_back_once(ws, repair_on):
    llm = FakeClient([READ, LOOSE, FIXED])
    run = Agent(llm, Tok(), Config(workspace=ws)).run(REQ, lang="fr", reflexion="faucon")
    assert len(llm.prompts) == 3 and "« 45 € »" in llm.prompts[2]
    assert run.answer == "L'écart est de 270 € HT en faveur du devis B."
    assert run.reflexion["figures"]["sent_back"] == ["45 €"]


def test_a_backed_answer_costs_no_extra_generation(ws, repair_on):
    llm = FakeClient([READ, "<think>.</think>L'écart est de 270 € HT : 1 250 € contre 980 €."])
    run = Agent(llm, Tok(), Config(workspace=ws)).run(REQ, lang="fr", reflexion="faucon")
    assert len(llm.prompts) == 2 and run.reflexion["figures"] == {"checked": 3, "unverified": 0}


def test_the_persons_words_alone_never_send_figures_back(tmp_path, repair_on):
    llm = FakeClient(["<think>.</think>À 35 ans, comptez 1 200 € d'épargne par an."])
    run = Agent(llm, Tok(), Config(workspace=tmp_path)).run("J'ai 35 ans, combien épargner ?", lang="fr",
                                                            reflexion="faucon")  # fmt: skip
    assert len(llm.prompts) == 1 and run.reflexion["figures"]["checked"] == 0


@pytest.mark.parametrize("level", ["colibri", "hirondelle"])
def test_lower_levels_never_repair(ws, repair_on, level):
    llm = FakeClient([READ, LOOSE])
    run = Agent(llm, Tok(), Config(workspace=ws)).run(REQ, lang="fr", reflexion=level)
    assert len(llm.prompts) == 2 and "figures" not in (run.reflexion or {})


def test_the_flag_off_turns_the_repair_off(ws, repair_on, monkeypatch):
    monkeypatch.setenv("BIRD_FIGURES", "off")
    llm = FakeClient([READ, LOOSE])
    Agent(llm, Tok(), Config(workspace=ws)).run(REQ, lang="fr", reflexion="faucon")
    assert len(llm.prompts) == 2


def test_chouette_repairs_once(ws, repair_on):
    """Chouette with the repair turn: the figure goes back once, never a second repair (the review of the repaired
    answer is the model's self-check, tests/test_reflexion.py)."""
    llm = FakeClient([READ, LOOSE, FIXED])
    run = Agent(llm, Tok(), Config(workspace=ws)).run(REQ, lang="fr", reflexion="chouette")
    assert "« 45 € »" in llm.prompts[2] and len(llm.prompts) == 3
    assert run.reflexion["figures"]["sent_back"] == ["45 €"]
    assert run.answer == "L'écart est de 270 € HT en faveur du devis B."


def test_a_failing_check_never_costs_the_turn(ws, repair_on, monkeypatch):
    def boom(*a, **k):
        raise OverflowError("cannot convert float infinity to integer")

    monkeypatch.setattr(F, "reconcile", boom)
    llm = FakeClient([READ, LOOSE])
    run = Agent(llm, Tok(), Config(workspace=ws)).run(REQ, lang="fr", reflexion="faucon")
    assert run.stop_reason == "answer" and run.reflexion["figures"]["error"] and len(llm.prompts) == 2


# ---------------------------------------------------------------- the launch gate (scripts/figures_eval.py)


def _eval():
    spec = importlib.util.spec_from_file_location("figures_eval", ROOT / "scripts" / "figures_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("name", ["annotated", "holdout", "holdout2"])
def test_precision_passes_the_launch_gate(name):
    out = _eval().score(name=name)
    assert out["precision"] >= 0.98, out["wrong_green"]
    assert out["caught"] >= 0.9 and out["recall"] >= 0.85


def test_the_fixed_set_holds_about_150_answers_and_beats_the_exact_check():
    ev = _eval()
    after, before = ev.score(), ev.score(before=True)
    assert after["answers"] >= 150 and after["figures_annotated"] >= 400
    assert after["recall"] > before["recall"] + 0.2 and after["unmatched"] < before["unmatched"]
