"""A natural chat request should produce a real deck even without inference."""

import base64
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from birds.web import kpi_turn
from birds.web.backends import ChatRequest
from tests.test_accounts import events, make, sign_in
from tests.test_birdcloud_metering import FACTORY, MonthlyPlans
from tests.test_kpi_data import _book

REQUEST = "Fais des KPI à partir de ça"
CSV = "Mois;Ventes;Coûts;Objectif\nJan;42;35;50\nFév;78;55;50\nTotal;120;90;100"
FILE = {"name": "ventes.csv", "content": CSV, "fresh": True}


def _body(prompt=REQUEST, *attachments, lang="fr"):
    return {"messages": [{"role": "user", "content": prompt}], "attachments": list(attachments), "lang": lang}


def _post(client, body):
    response = client.post("/api/chat", json=body)
    assert response.status_code == 200
    feed = events(response)
    assert not [e for e in feed if e["type"] == "error"]
    return next(e for e in feed if e["type"] == "answer")


@pytest.fixture(scope="module")
def client():
    app, _ = make(accounts=False, anon_daily_messages=0, anon_daily_agent=0)
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize(
    "prompt",
    [
        REQUEST,
        "Génère des KPI à partir de mon fichier CSV",
        "Crée un tableau de bord KPI à partir de ce fichier et prépare les diapositives.",
    ],
)
def test_chat_csv_native_chart_and_requested_exports(client, prompt):
    earlier = {"name": "autre.csv", "content": "Mois,Ventes\nJan,1000000", "fresh": False}
    answer = _post(client, _body(prompt, earlier, FILE))
    file, *extra = answer["files"]
    assert [f["name"] for f in extra] == (["Bird-KPI.xlsx"] if "diapositives" in prompt else [])
    if extra:
        from openpyxl import load_workbook

        ws = load_workbook(BytesIO(base64.b64decode(extra[0]["data"])), data_only=True).active
        assert len(ws._charts) == 1 and ws["B7"].value == 120 and ws["D7"].value == 30
    assert file["name"] == "Bird-KPI.pptx"
    data = file["preview"]
    assert data["kind"] == "kpi" and data["rows"] == 2 and data["total"] == 120
    assert not set(data) & {"columns", "sheets", "numeric"}
    assert data["warnings"][0] in answer["content"]
    assert all(s in answer["content"] for s in ("120", "25", "ventes.csv", "Mois", "Ventes"))
    raw = base64.b64decode(file["data"], validate=True)
    assert len(raw) == file["size"]
    slides = Presentation(BytesIO(raw)).slides
    chart = next(shape.chart for shape in slides[0].shapes if shape.has_chart)
    assert tuple(chart.series[0].values) == (42, 78)
    assert tuple(chart.series[1].values) == (50, 50)


def test_chat_uses_the_only_earlier_workbook(client):
    raw = _book([["Month", "Sales"], ["Jan", 5], ["Feb", 7]])
    upload = dict(name="book.xlsx", content=base64.b64encode(raw).decode(), encoding="base64", fresh=False)
    result = _post(client, _body("Build KPIs from this", upload))
    preview = result["files"][0]["preview"]
    assert preview["sheet"] == "Rapport" and preview["total"] == 12
    assert "Rapport" in result["content"] and "Sales" in result["content"] and "I summed" in result["content"]


@pytest.mark.parametrize("separator", [",", ";", "\t"])
def test_chat_paste_does_not_read_old_attachment(client, separator):
    data = "Month;Revenue;Costs;Target\nJan;60;45;50\nFeb;60;45;50".replace(";", separator)
    result = _post(
        client,
        _body(
            "Create a KPI dashboard from this file and prepare the slides.\n\n" + data,
            dict(FILE, fresh=False),
            lang="en",
        ),
    )
    assert result["files"][0]["preview"]["value"] == "Revenue"
    assert "25%" in result["content"] and "120%" in result["content"]
    assert "pasted table" in result["content"] and "csv" not in result["content"]


def test_tsv_identifier_column_is_counted_not_added(client):
    upload = dict(name="tickets.tsv", content="ID\tService\n301\tFinance\n401\tVentes\n501\tFinance")
    result = _post(client, _body("Fais-moi des KPI stp", upload))
    preview = result["files"][0]["preview"]
    assert preview["total"] == 3 and preview["group"] == "Service"
    assert "J’ai compté les lignes" in result["content"]


@pytest.mark.parametrize(
    "body",
    [
        _body("Qu’est-ce qu’un KPI ?", FILE),
        _body("KPI ?", FILE),
        _body("Ne fais pas de KPI.", FILE),
        _body("Create a KPI dashboard for Q2 only", FILE),
        _body("Fais un tableau de bord en Excel", FILE),
        _body("Export the KPIs as CSV", FILE),
        _body("Create a KPI dashboard from this file and export as CSV", FILE),
        _body("Envoie un tableau de bord KPI à mon équipe", FILE),
        _body(REQUEST),
        _body(REQUEST, FILE, dict(FILE, name="other.csv")),
        _body(REQUEST + "\n" + CSV, FILE),
        _body(REQUEST, dict(FILE, patches=[{}])),
    ],
)
def test_other_tasks_or_uncertain_source_reach_the_agent(client, body):
    answer = _post(client, body)
    assert answer["content"] == "ok" and not answer["files"]


def test_continuations_and_custom_agents_never_short_circuit():
    for key in ("resume", "agent_slice", "agent_plan", "studio", "repo"):
        request = ChatRequest(**_body(REQUEST, FILE), **{key: {"data": True}})
        assert kpi_turn._source(request) is None


def test_hosted_kpi_respects_limits_and_records_exact_zero_tokens_without_source_data():
    app, db = make(MonthlyPlans(), monthly_tracking=True, accounts=True)
    app.state.hosted.default.model_key = FACTORY
    with TestClient(app) as c:
        sign_in(c)
        body = _body(REQUEST, FILE)
        assert _post(c, body)["files"][0]["preview"]["total"] == 120
        (receipt,) = db.records
        assert receipt["prompt_tokens"] == receipt["completion_tokens"] == 0
        assert "ventes" not in str(receipt).lower()
        db.feature_access = {"files": False}
        assert c.post("/api/chat", json=body).status_code == 403
        db.remaining = 0
        assert c.post("/api/chat", json=body).status_code == 429
        assert len(db.records) == 1


def test_chat_preserves_the_flag_for_combined_groups(client):
    raw = "Service;Ventes\n" + "\n".join(f"Agence {n};{n}" for n in range(1, 31))
    result = _post(client, _body(REQUEST, {**FILE, "content": raw}))
    assert result["files"][0]["preview"]["combined"] is True


def _rent_file(years):
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Évolution des loyers à Paris"
    sheet.append(["Évolution des loyers à Paris sur dix ans"])
    sheet.append(["Année", "Loyer moyen (€/m²)"])
    for year, amount in years:
        sheet.append([year, amount])
    buf = BytesIO()
    book.save(buf)
    return dict(name="evolution-des-loyers-a-paris.xlsx", content=base64.b64encode(buf.getvalue()).decode(),
                encoding="base64", fresh=True)


def test_kpi_rent_history_never_becomes_a_workbook_edit_or_web_search(client):
    prompt = "Crée un tableau de bord KPI à partir de ce fichier et prépare les diapositives."
    years = [(2016 + i, (203 + 5 * i) / 10) for i in range(10)]
    body = _body(prompt, _rent_file(years[::-1]))
    body.update(search={"sources": "public", "depth": "deep"}, agent="on")
    response = client.post("/api/chat", json=body)
    assert response.status_code == 200
    feed = events(response)
    answer, = [e for e in feed if e["type"] == "answer"]
    usage, = [e for e in feed if e["type"] == "usage"]
    assert usage["prompt_tokens"] == usage["completion_tokens"] == usage["tool_calls"] == 0
    file, book = answer["files"]
    from openpyxl import load_workbook

    sheet = load_workbook(BytesIO(base64.b64decode(book["data"])), data_only=True).active
    assert len(sheet._charts) == 1 and sheet["B15"].value == 24.8
    assert sheet["A15"].value == "Dernière valeur"
    assert not answer["sources"] and file["name"].endswith(".pptx")
    assert file["preview"]["trend"] is True and file["preview"]["total"] is None
    assert "20,3" in answer["content"] and "24,8" in answer["content"] and "22,2" in answer["content"]
    slides = Presentation(BytesIO(base64.b64decode(file["data"], validate=True))).slides
    chart, = [shape.chart for shape in slides[0].shapes if shape.has_chart]
    assert tuple(chart.series[0].values) == tuple(n for _, n in years)
    assert [c.label for c in chart.plots[0].categories] == [str(y) for y, _ in years]


@pytest.mark.parametrize("upload", [
    dict(FILE, content="not a table"),
    dict(FILE, name="broken.xlsx", content="YmFk", encoding="base64"),
    _rent_file([(2018, 24), (2018, 25), (2019, 26)]),
])
def test_one_unusable_table_reports_the_issue_instead_of_spending_tokens(client, upload):
    answer = _post(client, _body(REQUEST, upload))
    assert "présentation KPI" in answer["content"] and not answer["files"] and not answer["sources"]


def test_chat_preserves_the_per_area_unit_from_cells_in_slides_and_preview(client):
    csv = "Année;Loyer\n2016;20,3 €/m²\n2017;20,7 €/m²"
    answer = _post(client, _body(REQUEST, {**FILE, "content": csv}))
    file, = answer["files"]
    assert file["preview"]["value"] == "Loyer (€/m²)"
    assert "Loyer (€/m²)" in answer["content"]
    slides = Presentation(BytesIO(base64.b64decode(file["data"], validate=True))).slides
    chart, = [s.chart for s in slides[0].shapes if s.has_chart]
    assert chart.series[0].name == "Loyer (€/m²)"


@pytest.mark.parametrize("valid", [True, False])
def test_local_dashboard_restores_guest_trial_without_an_extra_title_call(valid):
    from tests.test_quota_api import left, with_store

    app, store, _ = with_store(messages=2, agent=1)
    with TestClient(app) as c:
        initial = left(c)
        source = FILE if valid else {**FILE, "content": "Année;Loyer\n2017;20\n2017;26"}
        feed = events(c.post("/api/chat", json={**_body(REQUEST, source), "agent": "on"}))
        answer, = [e for e in feed if e["type"] == "answer"]
        assert bool(answer["files"]) is valid
        final, = [e for e in feed if e["type"] == "final"]
        adjustment, = [e for e in feed if e.get("ticket")]
        assert feed.index(adjustment) < feed.index(final) and "title_ticket" not in final
        assert adjustment["quota"] == initial
        assert store.data and all(value[0] == 0 for value in store.data.values())
        ticket = {"ticket": adjustment["ticket"]}
        assert c.post("/api/quota", json=ticket).json()["applied"]
        assert left(c) == initial
        assert not c.post("/api/quota", json=ticket).json()["applied"]
        # The fake hosted backend does not report token usage. This is still a model call.
        normal = events(c.post("/api/chat", json=_body("Analyse aussi les prévisions", FILE)))
        assert any(e.get("content") == "ok" for e in normal)
        assert not any(e.get("ticket") for e in normal)
        # Unmeasured, the turn keeps the hold taken at admission: half of the two-unit day.
        assert left(c)["credits"]["remaining"] == left(c)["credits"]["limit"] // 2
