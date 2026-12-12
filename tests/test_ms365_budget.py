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
