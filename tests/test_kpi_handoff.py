"""Keep the requested deliverables and budget reconciliation consistent across formats."""
import base64
from io import BytesIO

import pytest
from openpyxl import load_workbook

from tests.test_kpi_data import _book
from tests.test_kpi_turn import FILE, _body, _post, client  # noqa: F401


@pytest.mark.parametrize(("instruction", "extensions"), [
    ("Crée une présentation et un tableur KPI à partir de ce fichier.", ["pptx", "xlsx"]),
    ("Crée un tableau de bord KPI dans un classeur.", ["xlsx"]),
    ("Crée un classeur et une présentation KPI.", ["pptx", "xlsx"]),
    ("Crée une présentation KPI à partir de mon tableur.", ["pptx"]),
    ("Prépare un tableur KPI à partir de ce fichier.", ["xlsx"]),
    ("Create a KPI presentation and a spreadsheet from this file.", ["pptx", "xlsx"]),
    ("Make a spreadsheet and slides for the KPIs.", ["pptx", "xlsx"]),
    ("Build a KPI dashboard in a workbook.", ["xlsx"]),
    ("Prepare a KPI presentation from a spreadsheet.", ["pptx"]),
    ("Create a KPI workbook from the spreadsheet.", ["xlsx"]),
    ("Fais une présentation KPI depuis un classeur.", ["pptx"]),
    ("Crée un tableau de bord KPI à partir du tableur et prépare les diapositives.", ["pptx", "xlsx"]),
    ("Prépare les diapositives et le tableau de bord KPI avec ce fichier.", ["pptx", "xlsx"]),
    ("Create a slide deck and a KPI dashboard from this spreadsheet.", ["pptx", "xlsx"]),
    ("Fais les KPI en tableur.", ["xlsx"]),
    ("Crée mon classeur KPI.", ["xlsx"]),
    ("Crée des KPI dans mon tableur.", ["xlsx"]),
    ("KPI tableur", ["xlsx"]),
    ("Export KPI as spreadsheet.", ["xlsx"]),
    ("Create my KPI workbook.", ["xlsx"]),
    ("Crée une présentation KPI et des diapos.", ["pptx"]),
    ("Turn this spreadsheet into a KPI presentation.", ["pptx"]),
    ("Transforme ce classeur en présentation KPI.", ["pptx"]),
    ("Create a KPI deck based on the attached spreadsheet.", ["pptx"]),
    ("Prépare des diapositives KPI à partir du classeur joint.", ["pptx"]),
])
def test_order_and_source(client, instruction, extensions):  # noqa: F811
    answer = _post(client, _body(instruction, FILE))
    assert [f["name"].split(".")[-1] for f in answer["files"]] == extensions
    if extensions == ["xlsx"]:
        assert "présentation" not in answer["content"].lower()
        assert "presentation" not in answer["content"].lower()


@pytest.mark.parametrize("instruction", [
    "Crée une présentation KPI à partir de ce classeur.",
    "Prepare KPI slides using the data in this workbook.",
])
def test_source_workbook_is_not_an_extra_deliverable(client, instruction):  # noqa: F811
    raw = _book([["Month", "Sales"], ["Jan", 5], ["Feb", 7]])
    upload = dict(name="input.xlsx", content=base64.b64encode(raw).decode(), encoding="base64", fresh=True)
    answer = _post(client, _body(instruction, upload))
    deck, = answer["files"]
    assert deck["name"] == "Bird-KPI.pptx"
    assert deck["preview"]["total"] == 12


@pytest.mark.parametrize("costs", [False, True])
def test_native_budget_variances_and_target_series(client, costs):  # noqa: F811
    rows = "Mois;Ventes;Objectif;Coûts\nJan;42;50;35\nFév;78;50;55\nMars;5;0;3"
    if not costs:
        rows = "\n".join(s.rsplit(";", 1)[0] for s in rows.splitlines())
    answer = _post(client, _body("Crée un tableur KPI", {**FILE, "content": rows}))
    raw = base64.b64decode(answer["files"][0]["data"])
    sheet = load_workbook(BytesIO(raw)).active
    values = load_workbook(BytesIO(raw), data_only=True).active
    target, diff, rate = "FGH" if costs else "CDE"
    assert sheet[diff + "5"].value == f"=B5-{target}5"
    assert sheet[rate + "8"].value == f'=IF({target}8>0,B8/{target}8,"")'
    assert [values[diff + str(n)].value for n in range(5, 9)] == [-8, 28, 5, 25]
    assert values[rate + "7"].value is None
    assert values[rate + "8"].value == pytest.approx(1.25)
    sales, budget = sheet._charts[0].series
    assert sales.val.numRef.f.endswith("$B$5:$B$7")
    assert budget.val.numRef.f.endswith(f"${target}$5:${target}$7")
