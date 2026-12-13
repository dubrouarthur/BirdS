"""Office grocery budget. Local model output, real validation and a queued Office.js double."""

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from birds.web import ms365_plan as plan
from birds.web import ms365_turn as ms
from tests.test_atelier_turn import _stream, scenario  # noqa: F401
from tests.test_ms365_api import USER, office  # noqa: F401
from tests.test_ms365_turn import _closed, selection_turn  # noqa: F401

ASK = {"host": "excel", "lang": "en", "instruction": "cree un budjet courses d'un mois pour une famille de 4"}
PATH = "/api/microsoft365/chat"
BUDGET = {
    "op": "create_budget",
    "name": "Courses du mois",
    "headers": ["Catégorie", "Montant (€)"],
    "rows": [["Fruits et légumes", 0], ["Épicerie", 0], ["Produits laitiers", 0], ["Pain", 0]],
}
MESSAGE = "Je vous propose un budget mensuel pour quatre personnes. Modifiez les montants pour mettre à jour le total."


def _answer(*actions):
    return json.dumps({"message": MESSAGE, "actions": actions}, ensure_ascii=False)


def test_french_request_in_english_excel_without_range(selection_turn):  # noqa: F811
    turn = selection_turn
    _stream(turn.ws, [], _answer(BUDGET))
    args = turn.args | ASK
    args.pop("selection")
    reply = ms.chat(**args)
    assert json.loads(turn.spec["prompt"]) == {"host": "excel", "instruction": ASK["instruction"], "history": []}
    system = turn.spec["system_prompt"]
    assert "create_budget" in system and "language of the current" in system and "numeric 0" in system
    assert ASK["instruction"] not in system
    assert reply == {"message": MESSAGE, "actions": plan.expand_budget([BUDGET])}
    assert ms.valid_reply(reply, "excel")
    assert not ms.valid_reply({"message": MESSAGE, "actions": [BUDGET]}, "excel")
    _closed(turn)


@pytest.mark.parametrize("count", [1, 4, 12, 48])
def test_one_native_sum_and_formats_cover_only_the_generated_rows(count):
    rows = [[f"Poste {n}", 0 if n == 0 else n + 0.25] for n in range(count)]
    name = BUDGET["name"]
    last = count + 2
    steps = plan.expand_budget([dict(BUDGET, rows=rows)])
    assert plan.validate(steps, "excel")
    assert steps == [
        {"op": "add_sheet", "name": name},
        {"op": "write_table", "sheet": name, "address": "A1", "rows": [BUDGET["headers"], *rows]},
        {"op": "write_table", "sheet": name, "address": f"A{last}", "rows": [["Total"]]},
        {"op": "sum", "sheet": name, "address": f"B{last}", "source": f"B2:B{last - 1}"},
        {"op": "format_range", "sheet": name, "address": "A1:B1", "style": "header"},
        {"op": "format_range", "sheet": name, "address": f"B2:B{last}", "style": "currency"},
        {"op": "format_range", "sheet": name, "address": f"A{last}:B{last}", "style": "bold"},
        {"op": "format_range", "sheet": name, "address": f"A1:B{last}", "style": "autofit"},
    ]
    assert plan.expand_budget(steps) == steps


def test_http_proposal_to_native_excel(office, monkeypatch):  # noqa: F811
    run = Mock(return_value=_answer(BUDGET))
    monkeypatch.setattr(ms, "_run", run)
    response = office.send(PATH, json=ASK)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    proposal = response.json()
    assert proposal == {"message": MESSAGE, "actions": plan.expand_budget([BUDGET]), "engine": "qwen-code"}
    assert run.call_args.kwargs["selection"] is None and run.call_args.kwargs["history"] == []
    office.accounts.charge.assert_called_once()
    office.accounts.adjust.assert_not_called()
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the Excel host contract")
    # Send the actual HTTP actions to the Office double. JS tests can also run independently.
    adapter = Path(__file__).with_name("js") / "ms365-excel-actions.test.mjs"
    result = subprocess.run(
        [node, "--test", str(adapter)],
        env={"BIRD_TEST_BUDGET_ACTIONS": json.dumps(proposal["actions"])},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("host", ["word", "powerpoint"])
@pytest.mark.parametrize("expanded", [False, True])
def test_budget_must_not_cross_hosts(office, monkeypatch, host, expanded):  # noqa: F811
    actions = plan.expand_budget([BUDGET]) if expanded else [BUDGET]
    assert "create_budget" not in ms._chat_prompt(host, "en")
    monkeypatch.setattr(ms, "_run", Mock(return_value=_answer(*actions)))
    response = office.send(PATH, json=dict(ASK, host=host))
    assert response.status_code == 422 and MESSAGE not in response.text
    office.accounts.adjust.assert_called_once_with(USER, -1, 0, 1024)


@pytest.mark.parametrize(
    "change",
    [
        {"name": "History"}, {"name": "A:B"}, {"name": ""}, {"name": "x" * 32},
        {"address": "B7"}, {"source": "B2:B5"}, {"formula": "=SUM(B2:B5)"},
        {"headers": ["Poste"]}, {"headers": [123, "EUR"]}, {"headers": ["Poste", " ＋1"]},
        {"rows": []}, {"rows": [["Pain", 0]] * 49}, {"rows": [["Pain"]]}, {"rows": [["A", 0, 1]]},
        {"rows": [["Pain", 0], ["Riz"]]}, {"rows": [[1, 0]]}, {"rows": [["", 0]]},
        {"rows": [["=SUM(A1)", 0]]}, {"rows": [["' ＠A1", 0]]}, {"rows": [["<b>test</b>", 0]]},
        {"rows": [["Pain", True]]}, {"rows": [["Pain", None]]}, {"rows": [["Pain", "0"]]},
        {"rows": [["Pain", "=1+2"]]}, {"rows": [["Pain", float("nan")]]}, {"rows": [["Pain", float("inf")]]},
    ],
)
def test_invalid_budget_data_never_expands(change):
    with pytest.raises(ValueError):
        plan.expand_budget([BUDGET | change])


@pytest.mark.parametrize(
    "answer",
    [
        _answer(BUDGET, {"op": "add_sheet", "name": "Autre"}),
        _answer(BUDGET, BUDGET),
        _answer(dict(BUDGET, rows=[["Pain", 0], ["Riz", "=1+2"]])),
        _answer(dict(BUDGET, rows=[["Pain", 10**500]])),
        _answer(BUDGET).replace('"rows":', '"rows":[],"rows":'),
    ],
)
def test_invalid_or_mixed_budget_has_no_partial_proposal(office, monkeypatch, answer):  # noqa: F811
    monkeypatch.setattr(ms, "_run", Mock(return_value=answer))
    response = office.send(PATH, json=ASK)
    assert response.status_code == 422 and response.json()["detail"]["code"] == "invalid"
    assert MESSAGE not in response.text and BUDGET["name"] not in response.text
    office.accounts.adjust.assert_called_once_with(USER, -1, 0, 1024)


@pytest.mark.parametrize("expanded", [False, True])
@pytest.mark.parametrize(
    "instruction,lang,expected",
    [
        ("Estime un mois de courses pour une famille de quatre personnes.", "en", "estimation"),
        ("Propose un budget estimatif pour deux personnes.", "en", "estimation"),
        ("Prépare un budget mensuel chiffré pour quatre personnes.", "en", "estimation"),
        ("Estimate a monthly grocery budget for a family of four.", "fr", "estimate"),
        ("Crée un budget avec le pain à 0,75 € et le riz à 2 €.", "en", "montants"),
        ("Répartis un budget de 1 200,50 euros pour les courses.", "en", "montants"),
        ("Create a grocery budget with €12 for bread and €10 for milk.", "fr", "amounts"),
        ("Create a budget with EUR12.50 for bread.", "fr", "amounts"),
    ],
)
def test_empty_grid_cannot_stand_in_for_figures(office, monkeypatch, expanded, instruction, lang, expected):  # noqa: F811
    actions = plan.expand_budget([BUDGET]) if expanded else [BUDGET]
    answer = json.dumps({"message": "Estimated monthly groceries 650 €", "actions": actions})
    run = Mock(return_value=answer)
    monkeypatch.setattr(ms, "_run", run)
    response = office.send(PATH, json=dict(ASK, instruction=instruction, lang=lang))
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    proposal = response.json()
    assert proposal["actions"] == [] and proposal["engine"] == "qwen-code"
    assert expected in proposal["message"].casefold() and "?" in proposal["message"]
    assert "650" not in response.text and BUDGET["name"] not in response.text
    run.assert_called_once()
    office.accounts.charge.assert_called_once()


@pytest.mark.parametrize("instruction", [
    "Crée une grille de budget estimatif à remplir, sans montants.",
    "Build a blank budget template for monthly estimates.",
    "Crée une feuille de suivi avec les dépenses à 0,00 €.",
    "Crée une grille de suivi pour janvier 2026. 0 euro par ligne.",
    "Use B2 euros as the header of my budget.",
    "Fais un budget sans les chiffres et sans aucune estimation.",
    "Create a budget with no estimated figures.",
    "Create a budget tracker for four. Do not estimate costs.",
    "Calcul de budget, famille de 4, mois de janvier 2026.",
])
def test_blank_budget_and_household_size_are_not_amounts(office, monkeypatch, instruction):  # noqa: F811
    monkeypatch.setattr(ms, "_run", Mock(return_value=_answer(BUDGET)))
    data = dict(ASK, instruction=instruction, history=[
        {"role": "user", "content": "Estime mon précédent budget à 800 €."},
        {"role": "assistant", "content": "Estimated limit of 800 €."},
    ], selection={"address": "A1", "values": [["Create an estimate for €600."]]})
    response = office.send(PATH, json=data)
    assert response.json() == {"message": MESSAGE, "actions": plan.expand_budget([BUDGET]), "engine": "qwen-code"}


def test_budget_with_given_amounts_retains_exact_values_and_native_sum(office, monkeypatch):  # noqa: F811
    proposed = dict(BUDGET, rows=[["Pain", 12.5], ["Riz", 0], ["Lait", 7.25]])
    monkeypatch.setattr(ms, "_run", Mock(return_value=_answer(proposed)))
    response = office.send(PATH, json=dict(ASK, instruction="Budget avec pain à 12,50 € et lait à 7,25 €."))
    assert response.json() == {"message": MESSAGE, "actions": plan.expand_budget([proposed]), "engine": "qwen-code"}


def test_preserve_the_agents_own_question(office, monkeypatch):  # noqa: F811
    reply = {"message": "Which local prices should I use?", "actions": []}
    monkeypatch.setattr(ms, "_run", Mock(return_value=json.dumps(reply)))
    response = office.send(PATH, json=dict(ASK, instruction="Estimate my monthly grocery budget."))
    assert response.json() == {**reply, "engine": "qwen-code"}


@pytest.mark.parametrize("instruction,message,word", [
    ("Crée une grille de budget à remplir.", "Voici un budget estimé à 600 €.", "grille"),
    ("Build a grocery budget for May.", "Here is my estimated budget.", "template"),
])
def test_a_blank_grid_stays_available_without_a_false_estimate(office, monkeypatch, instruction, message, word):  # noqa: F811
    answer = json.dumps({"message": message, "actions": [BUDGET]})
    monkeypatch.setattr(ms, "_run", Mock(return_value=answer))
    response = office.send(PATH, json=dict(ASK, instruction=instruction))
    assert response.json()["actions"] == plan.expand_budget([BUDGET])
    assert word in response.json()["message"] and "600" not in response.text


def test_a_zero_balance_is_not_a_blank_sheet():
    data = dict(BUDGET, rows=[["Courses", 125], ["Remboursement", -125]])
    assert not plan.empty_budget(plan.expand_budget([data]))
    assert plan.empty_budget(plan.expand_budget([BUDGET]))


def test_a_user_confirmed_assumption_can_be_used_for_an_estimate(office, monkeypatch):  # noqa: F811
    data = dict(BUDGET, rows=[["Courses", 120]])
    reply = {"message": "J’estime les courses à 120 € pour deux semaines à 60 €.", "actions": [data]}
    monkeypatch.setattr(ms, "_run", Mock(return_value=json.dumps(reply)))
    response = office.send(PATH, json=dict(ASK, instruction="Estime les courses sur deux semaines à 60 € par semaine."))
    assert response.json() == dict(reply, engine="qwen-code", actions=plan.expand_budget([data]))


@pytest.mark.parametrize("expanded", [True, False])
@pytest.mark.parametrize("fr,message,values,expected", [
    (True, "Hypothèse pour deux semaines. Le total est de 600 €. Vérifiez le prix du riz.",
     [12.50, 7.25], "Hypothèse pour deux semaines. Le total est de 19,75 €. Vérifiez le prix du riz."),
    (False, "The total is €1,250.00. This includes a refund.", [100, -125.25],
     "The total is -€25.25. This includes a refund."),
    (True, "Total estimé : 1 500 euros", [84, 1200.4], "Total estimé : 1 284,40 €"),
    (False, "Estimated total: EUR 499.99", [1210.50, 0.05], "Estimated total: €1,210.55"),
    (True, "Les postes totalisent 70 €.", [0.1, 0.2], "Les postes totalisent 0,30 €."),
    (False, "That's €39.66 in total.", [125, -125], "That's €0.00 in total."),
    (False, "Grand total: €0.02.", [0.005, 0.005], "Grand total: €0.01."),
    (True, "Total : 2 €", [1.004, 1.004], "Total : 2,01 €"),
    (True, "Je propose un total de 600 €.", [100, 400], "Je propose un total de 500,00 €."),
    (False, "I propose a total of €600.", [125, 205], "I propose a total of €330.00."),
    (True, "Le budget total est de 20 euros.", [0.01, 0.075], "Le budget total est de 0,09 €."),
    (False, "The estimated total is €0.00.", [0.01, -0.015], "The estimated total is -€0.01."),
    (True, "Coût de référence 60 €. Total de la proposition : 500 €.", [40, 20],
     "Coût de référence 60 €. Total de la proposition : 60,00 €."),
])
def test_budget_total_comes_from_the_formula_rows(office, monkeypatch, expanded, fr, message, values, expected):  # noqa: F811
    proposal = dict(BUDGET, rows=[["A", values[0]], ["B", values[1]]])
    native = plan.expand_budget([proposal])
    answer = {"message": message, "actions": native if expanded else [proposal]}
    run = Mock(return_value=json.dumps(answer))
    monkeypatch.setattr(ms, "_run", run)
    data = dict(ASK, instruction="Crée un budget de courses." if fr else "Create a budget for groceries.",
                lang="en" if fr else "fr")
    response = office.send(PATH, json=data)
    assert response.status_code == 200
    assert response.json() == {"message": expected, "engine": "qwen-code", "actions": native}
    run.assert_called_once()
    office.accounts.charge.assert_called_once()


@pytest.mark.parametrize("message", [
    "Total : 20 €.", "Le total est de 20,00 euros.", "Total: EUR 20.",
    "Le budget cible est de 90 €. Pain 12 €, lait 8 €.",
    "Comparez avec l’ancien total de 50 €.", "The original total was €40.",
    "The target is €100 in total.", "Le total doit rester sous 90 €.",
    "Vos courses coûtaient 30 € au total le mois dernier.", "Would the total be €90?",
    "Le tableau inclut 10 € par semaine pour deux semaines.", "Le total de la colonne B reste modifiable.",
    "Le total est de 20 €. Référence : 100 €.", "Le total mensuel cible de 500 € reste indicatif.",
    "Dans la note « Total : 300 € », remplacez le libellé.", "Per person: €10. Weekly total: €10.",
    "Dépenses du mois dernier. Total : 50 €.", "Last week's expenses. Total: €100.",
    "Dépenses du mois dernier.\nTotal : 50 €.\nBudget proposé.\nTotal : 20 €.",
    "|Year|2025|2026|\n|Total|€5,000.00|€4,000.00|",
    "Quotation from their email.\n“Proposed figures.\nTotal: €300.”",
    "Budget pour mai. Total : 15 € par semaine.", "Total: €40 per person.",
    "Le plafond à ne pas dépasser est de 100 €. Total : 20 €.",
])
def test_preserve_amounts_that_are_not_contradicted_proposal_totals(message):
    actions = plan.expand_budget([dict(BUDGET, rows=[["A", 12], ["B", 8]])])
    reply = {"message": message, "actions": actions}
    assert ms._budget_reply(reply, "Prépare un budget.", "fr") == reply


def test_do_not_infer_budget_from_unrelated_native_actions():
    actions = plan.expand_budget([dict(BUDGET, rows=[["A", 10], ["B", 20]])])
    actions[3]["source"] = "B2:B2"
    assert plan.validate(actions, "excel")
    reply = {"message": "Total : 10 €", "actions": actions}
    assert ms._budget_reply(reply, "Crée une feuille.", "fr") == reply


@pytest.mark.parametrize("expanded", [True, False])
@pytest.mark.parametrize("total", ["Total", "TOTAL GÉNÉRAL", "Grand Total"])
def test_formula_replaces_duplicate_total_in_a_proposed_budget(office, monkeypatch, expanded, total):  # noqa: F811
    rows = [["Train", 45.05], ["Hôtel", 100.1]]
    spec = dict(BUDGET, rows=[*rows, [total, 145.15]])
    actions = plan.expand_budget([spec]) if expanded else [spec]
    message = "Le total est de 145,15 €."
    monkeypatch.setattr(ms, "_run", Mock(return_value=json.dumps({"message": message, "actions": actions})))
    result = office.send(PATH, json=dict(ASK, instruction="Crée un budget de voyage avec le train et l’hôtel."))
    assert result.json() == {"message": message, "engine": "qwen-code",
                             "actions": plan.expand_budget([dict(BUDGET, rows=rows)])}


def test_repeated_amounts_and_a_supplier_named_total_are_not_a_formula():
    spec = dict(BUDGET, rows=[["Train", 50], ["Repas", 50], ["Total", 100]])
    reply = {"message": "Le total est de 200 €.", "actions": plan.expand_budget([spec])}
    assert ms._budget_reply(reply, "Ajoute 100 € de carburant chez Total.", "fr") == reply


@pytest.mark.parametrize("fr", [True, False])
def test_ambiguous_extra_total_requires_a_choice_instead_of_double_counting(fr):
    spec = dict(BUDGET, rows=[["Train", 45], ["Hôtel", 100], ["Grand total", 140]])
    reply = {"message": "Total : 140 €.", "actions": plan.expand_budget([spec])}
    request = "Crée un budget de voyage." if fr else "Create a travel budget."
    answer = ms._budget_reply(reply, request, "en" if fr else "fr")
    assert not answer["actions"] and "?" in answer["message"]
    assert ("dépense" if fr else "expense") in answer["message"]
    assert "285" not in answer["message"] and "140" not in answer["message"]


@pytest.mark.parametrize("instruction", [
    "Prépare une feuille avec Shell 100 € et Total 100 €.",
    "Create a budget for Shell €100 and Total €100.",
    "Ajoute 100 € chez Total.", "C’est une dépense.", "It's an expense.",
])
def test_same_amount_never_silently_deletes_a_supplier(instruction):
    spec = dict(BUDGET, rows=[["Shell", 100], ["Total", 100]])
    reply = {"message": "Total : 200 €.", "actions": plan.expand_budget([spec])}
    assert ms._budget_reply(reply, instruction, "fr") == reply


@pytest.mark.parametrize("instruction", [
    "La dernière ligne est un total, pas une dépense.", "This is a total, not an expense.",
    "Crée une feuille avec une dépense.",
])
def test_total_clarification_never_doubles_a_budget(instruction):
    rows = [["Train", 100], ["Hôtel", 50]]
    actions = plan.expand_budget([dict(BUDGET, rows=[*rows, ["Total", 150]])])
    result = ms._budget_reply({"message": "Total : 150 €.", "actions": actions}, instruction, "fr")
    assert result["actions"] == plan.expand_budget([dict(BUDGET, rows=rows)])


def test_repeated_summary_does_not_hide_a_second_total():
    rows = [["Train", 45], ["Hôtel", 100], ["Total", 145], ["Grand total", 290]]
    actions = plan.expand_budget([dict(BUDGET, rows=rows)])
    result = ms._budget_reply({"message": "Total : 290 €.", "actions": actions}, "Crée un budget.", "fr")
    assert result["actions"] == [] and "?" in result["message"]


def test_long_cost_explanation_survives_overflowing_number_correction():
    explanation = "Sales information. " * 104 + "Final note"
    message = explanation + "\nTotal: €1."
    assert len(message) <= 2000 and ms._chat_message(message)
    corrected = ms._budget_message(message, [1234567.89], False)
    assert explanation in corrected and "€1." not in corrected and ms._chat_message(corrected)


@pytest.mark.parametrize("request_text,selection", [
    ("Crée un budget. Shell 100 €, Total 100 €.", None),
    ("Create a budget. Shell €100, Total €100.", None),
    ("Fais un budget avec les dépenses jointes.", {"address": "Frais!A1:B2", "values": [["Shell", 100], ["Total", 100]]}),
])
def test_source_rows_cannot_be_silently_removed(office, monkeypatch, request_text, selection):  # noqa: F811
    proposal = dict(BUDGET, rows=[["Shell", 100], ["Total", 100]])
    answer = {"message": "Total : 200 €.", "actions": [proposal]}
    monkeypatch.setattr(ms, "_run", Mock(return_value=json.dumps(answer)))
    data = dict(ASK, instruction=request_text)
    if selection:
        data["selection"] = selection
    response = office.send(PATH, json=data)
    assert response.status_code == 200
    assert response.json()["actions"] == [] and "?" in response.json()["message"]
    assert "Shell" not in response.json()["message"]


@pytest.mark.parametrize("request_text", ["C’est le total.", "It is the total."])
def test_confirmation_of_total_keeps_only_the_expenses(request_text):
    proposal = dict(BUDGET, rows=[["Train", 100], ["Total", 100]])
    reply = {"message": "Total : 100 €.", "actions": plan.expand_budget([proposal])}
    result = ms._budget_reply(reply, request_text, "fr")
    assert result["actions"] == plan.expand_budget([dict(BUDGET, rows=[["Train", 100]])])


def test_unexpected_summary_inside_a_budget_requires_clarification():
    proposal = dict(BUDGET, rows=[["Train", 100], ["Total", 100], ["Repas", 30]])
    reply = {"message": "Total : 230 €.", "actions": plan.expand_budget([proposal])}
    answer = ms._budget_reply(reply, "Prépare un budget.", "fr")
    assert not answer["actions"] and "?" in answer["message"]


@pytest.mark.parametrize("fr", [True, False])
def test_wrong_total_followup_never_repeats_the_same_question(fr):
    proposal = dict(BUDGET, rows=[["Train", 50], ["Repas", 10], ["Grand Total", 100]])
    reply = {"message": "Total : 100 €.", "actions": plan.expand_budget([proposal])}
    lang = "fr" if fr else "en"
    first = ms._budget_reply(reply, "Prépare un budget." if fr else "Make a budget.", lang)
    assert not first["actions"]
    expense = ms._budget_reply(reply, "C’est une dépense." if fr else "It's an expense.", lang)
    assert expense["actions"] == reply["actions"] and "160" in expense["message"]
    total = ms._budget_reply(reply, "C’est le total." if fr else "It's the total.", lang)
    assert not total["actions"] and total["message"] != first["message"]
    assert ("corriger" if fr else "correct") in total["message"]
