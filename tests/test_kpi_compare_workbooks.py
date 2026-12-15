"""An explicit period comparison reads only the requested sheets and preserves native chart data."""
import base64
from datetime import date
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile

import openpyxl
import pytest
from pptx import Presentation

from birds.web import kpi_compare, kpi_data, kpi_turn
from birds.web.backends import ChatRequest
from tests.test_kpi_compare import FIRST, SECOND, _raw
from tests.test_kpi_data import _book, _replace
from tests.test_kpi_turn import _body, _post, client  # noqa: F401

FR = "Compare les KPI de ces deux fichiers"
FR_BOTH = FR + " et prépare les diapositives."
EN = "Compare the KPIs of these two files"
HEADER = ["Région", "Ventes (€)"]
BEFORE = [HEADER, ["Nord", 70], ["Sud", 80], ["Nord", 30]]
AFTER = [["Ventes (€)", "Région"], [120, "Sud"], [90, "Nord"]]


def _upload(name, raw, **extra):
    return dict(name=name, content=base64.b64encode(raw).decode(), encoding="base64", fresh=True, **extra)


def _sheet(rows, *, title="Détail", second=None, formats=()):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = title
    for row in rows:
        sheet.append(row)
    for cell, fmt in formats:
        sheet[cell].number_format = fmt
    if second:
        other = book.create_sheet("Brouillon")
        for row in second:
            other.append(row)
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def _pair(rows, csv=SECOND, **options):
    return kpi_compare.compare([("test.xlsx", _sheet(rows, **options)),
                                (csv["name"], csv["content"].encode())], lang="fr")


@pytest.mark.parametrize("before,after", [
    (_upload("archive.XLSX", _book(BEFORE)), _upload("nouveau.xlsx", _book(AFTER))),
    (FIRST, _upload("nouveau.xlsx", _book(AFTER))),
    (_upload("archive.xlsx", _book(BEFORE)), SECOND),
])
def test_chat_mixed_pair_delivers_two_native_files_in_order(client, before, after):  # noqa: F811
    answer = _post(client, _body(FR_BOTH, before, after))
    content = answer["content"]
    assert "+30 (16,7" in content and "Rapport" in content
    assert content.index(before["name"]) < content.index(after["name"]) and "Confidentiel" not in content
    book, slides = answer["files"]
    wb = openpyxl.load_workbook(_raw(book)).active
    assert wb["D5"].data_type == wb["B7"].data_type == "f"
    assert before["name"] in wb["A2"].value and after["name"] in wb["A3"].value
    assert "Rapport" in wb["A2"].value + wb["A3"].value
    cached = openpyxl.load_workbook(_raw(book), data_only=True).active
    assert (cached["B7"].value, cached["C7"].value, cached["D7"].value) == (180, 210, 30)
    pages = Presentation(_raw(slides)).slides
    assert len(pages) == 2 and "Rapport" in pages[0].notes_slide.notes_text_frame.text
    chart, = [s.chart for s in pages[0].shapes if s.has_chart]
    for i, expected in enumerate(([100, 80], [90, 120])):
        series = wb._charts[0].series[i]
        assert list(chart.series[i].values) == [p.v for p in series.val.numRef.numCache.pt] == expected


def test_formula_result_requires_cache_and_chat_discloses_it(client):  # noqa: F811
    original = _book([HEADER, ["Nord", "=50+50"], ["Sud", 80]])
    part = "xl/worksheets/sheet1.xml"
    answer = _post(client, _body(FR, _upload("ventes.xlsx", original), SECOND))
    assert not answer["files"] and "Recalculez" in answer["content"]
    cached = _replace(original, part, b"</f><v></v>", b"</f><v>100</v>")
    cached = _replace(cached, part, b"A1:B3", b"A1:B2")
    answer = _post(client, _body(FR, _upload("ventes.xlsx", cached), SECOND))
    file, = answer["files"]
    assert "résultats enregistrés" in answer["content"] and "+30" in answer["content"]
    sheet = openpyxl.load_workbook(_raw(file)).active
    assert sheet["B5"].value == 100 and sheet["B5"].data_type == "n"
    assert any("résultats enregistrés" in str(cell.value) for row in sheet for cell in row)


def test_require_unambiguous_visible_sheets_and_keep_names_in_order(client):  # noqa: F811
    first = _upload("a.xlsx", _sheet(BEFORE, title="Série A", second=[HEADER, ["Nord", 9999]]))
    second = _upload("b.xlsx", _sheet(AFTER, title="Série B", second=[HEADER, ["Nord", 9999]]))
    answer = _post(client, _body(FR, first, second))
    assert not answer["files"] and "feuilles" in answer["content"] and "Brouillon" not in answer["content"]
    explicit = FR + " sur les feuilles « Série A » et « Série B » et prépare les diapositives."
    answer = _post(client, _body(explicit, first, second))
    assert len(answer["files"]) == 2 and "+30" in answer["content"] and "9999" not in answer["content"]
    answer = _post(client, _body(explicit, second, first))
    assert not answer["files"] and "visible" in answer["content"]
    answer = _post(client, _body(FR + ' sur la feuille "Confidentiel"', _upload("a.xlsx", _book(BEFORE)), SECOND))
    assert not answer["files"] and "visible" in answer["content"] and "Confidentiel" not in answer["content"]


@pytest.mark.parametrize("prompt", [EN + ' on sheet "Detail"', "Compare KPIs from these two workbooks on sheet “Detail”"])
def test_shared_sheet_choice_returns_only_the_requested_workbook(client, prompt):  # noqa: F811
    files = [_upload(name, _sheet(rows, title="Detail", second=[HEADER, ["Nord", 9999]]))
             for name, rows in [("a.xlsx", BEFORE), ("b.xlsx", AFTER)]]
    answer = _post(client, _body(prompt, *files, lang="en"))
    book, = answer["files"]
    assert book["name"].endswith(".xlsx")
    assert "Baseline" in answer["content"] and "+30 (16.7%" in answer["content"]


def test_one_sheet_selector_applies_to_the_only_workbook(client):  # noqa: F811
    mixed = _upload("jan.xlsx", _sheet(AFTER, second=[HEADER, ["Nord", 9999]]))
    answer = _post(client, _body(EN + ' on sheet "Détail" and prepare the slides.', FIRST, mixed, lang="en"))
    assert len(answer["files"]) == 2 and "Détail" in answer["content"] and "9999" not in answer["content"]


def test_date_dimension_matches_iso_csv_and_excel_amounts_keep_precision():
    data = _pair([["Date", "Ventes"], [date(2026, 2, 1), 1.234], [date(2026, 1, 1), 0]],
                 dict(name="b.csv", content="Date;Ventes (€)\n2026-01-01;0,1\n2026-02-01;1,24"),
                 formats=[("B2", "[$€-40C] #,##0.000"), ("B3", '"€"0.00')])
    assert data["items"][0] == dict(label="2026-02-01", before=Decimal("1.234"),
                                    after=Decimal("1.24"), delta=Decimal("0.006"))
    assert data["items"][1]["before"] == 0 and data["shared"] == 2


@pytest.mark.parametrize("rows,formats", [
    ([HEADER, ["Nord", date(2026, 1, 1)]], ()),
    ([HEADER, ["Nord", True]], ()),
    ([HEADER, ["Nord", "#N/A"]], ()),
    ([HEADER, ["Nord", 10], ["Sud", None]], ()),
    ([HEADER, ["Nord", 10, 20]], ()),
    ([HEADER, ["Nord", 10], ["Total", 10]], ()),
    ([HEADER, ["Nord", 1, None], [None, 10]], ()),
    ([HEADER, ["Nord", 10]], [("B2", "0%")]),
    ([HEADER, ["Nord", 10]], [("B2", "[$$-409] #,##0.00")]),
    ([HEADER, ["Nord", 10]], [("B2", '0 "€/m²"')]),
    ([HEADER, ["Nord", 10]], [("B2", '0 "k€"')]),
    ([["Région", "Ventes"], ["Nord", 10], ["Sud", 5]], [("B2", '0 "€"')]),
    ([["Région", "Ventes"], ["Nord", 10], ["Sud", 5]], [("B2", '0 "€"'), ("B3", '0 "$"')]),
])
def test_invalid_cells_cannot_yield_an_apparent_comparison(rows, formats):
    with pytest.raises(kpi_data._Error):
        _pair(rows, formats=formats)


def test_unsafe_or_corrupt_xlsx_reports_safe_error_without_table(client):  # noqa: F811
    out = BytesIO()
    with ZipFile(out, mode="w") as target, ZipFile(BytesIO(_book(BEFORE))) as source:
        for part in source.namelist():
            target.writestr(part, source.read(part))
        target.writestr("xl/vbaProject.bin", b"synthetic")
    for bad in (out.getvalue(), b"plain text", b"PK1234"):
        answer = _post(client, _body(FR_BOTH, _upload("a.xlsx", bad), SECOND))
        assert not answer["files"] and "XLSX" in answer["content"]
        assert "Traceback" not in answer["content"]


def test_mixed_pair_never_steals_another_task():
    x = _upload("a.xlsx", _book(BEFORE))
    for prompt in ("Compare les KPI de ces deux CSV", FR + " pour le Nord", FR + " sans le Sud",
                   FR + " sur la feuille Ventes", FR + ' sur les feuilles "Ventes" et "Coûts"'):
        assert not kpi_turn._pair(ChatRequest(**_body(prompt, x, SECOND)))
    for extra in ({"patches": [1]}, {"selection": {"sheet": "Rapport"}}, {"fresh": False}):
        assert not kpi_turn._pair(ChatRequest(**_body(FR, dict(x, **extra), SECOND)))


@pytest.mark.parametrize("prompt,answer_start", [
    ("Crée un tableau de bord KPI à partir de ce fichier et prépare les diapositives.", "Joignez le fichier"),
    ("Create a KPI dashboard from this file and prepare the slides.", "Attach a file"),
    (FR_BOTH, "Joignez deux fichiers"),
    (EN + " and prepare the slides.", "Attach two files"),
])
def test_empty_quick_action_requests_upload_without_generating(client, prompt, answer_start):  # noqa: F811
    reply = _post(client, _body(prompt))
    assert not reply["files"] and reply["content"].startswith(answer_start)
    assert "CSV" in reply["content"] and "XLSX" in reply["content"]


@pytest.mark.parametrize("context", [
    dict(canvas={"name": "file"}), dict(made=[FIRST]), dict(repo={"name": "file"}),
    dict(studio={"owner": "someone"}), dict(images=[{"name": "file"}]), dict(knowledge=object()),
    dict(history_brief=("old content", "")), dict(notes={"items": ["old content"]}),
    dict(attachments=[FIRST | {"fresh": False}]), dict(personal={"project": {"name": "old"}}),
    dict(api={"task": "ask"}), dict(agent_slice={}),
])
def test_empty_quick_action_does_not_interrupt_a_project(context):
    messages = [{"role": "user", "content": FR_BOTH}]
    assert not kpi_turn.try_run(ChatRequest(messages, **context), None)


def test_empty_quick_action_preserves_followup_and_custom_requests():
    user = {"role": "user", "content": FR_BOTH}
    prior = {"role": "assistant", "content": "analyse"}
    for messages in ([user, prior, user], [user | {"content": FR_BOTH + " Utilise un exemple."}],
                     [user | {"content": FR_BOTH + "\nX,Y\nA,1"}]):
        assert not kpi_turn.try_run(ChatRequest(messages), None)


@pytest.mark.parametrize("attr", [b'hidden="1"', b"hidden='true'", b'hidden="&#49;"'])
def test_filtered_or_hidden_rows_are_not_silently_summed(attr):
    raw = _sheet(BEFORE, second=AFTER)
    part = "xl/worksheets/sheet1.xml"
    raw = _replace(raw, part, b'<row r="3">', b'<row r="3" ' + attr + b'>')
    files = [("a.xlsx", raw), ("b.xlsx", _book(AFTER))]
    with pytest.raises(kpi_data._Error, match="masqu"):
        kpi_compare.compare(files, lang="fr", sheets=("Détail", ""))
    result = kpi_compare.compare(files, lang="fr", sheets=("Brouillon", ""))
    assert result["totals"] == (210, 210)


def test_scaled_number_formats_cannot_silently_change_units():
    raw = _sheet([["Zone", "CA"], ["A", 1000]], formats=[("B2", '#,##0, "k€"')])
    with pytest.raises(kpi_data._Error, match="échelle"):
        kpi_compare.compare([("a.xlsx", raw), ("b.csv", "Zone;CA (k€)\nA;2".encode())], lang="fr")


def _clarify(api, *, prompt=FR_BOTH, lang="fr", reply='sur les feuilles « Janvier » et « Février »',
             first_title="Janvier", second_title="Février", first_ambiguous=True):
    other = [HEADER, ["Sud", 9999]]
    a = _upload("a.xlsx", _sheet(BEFORE, title=first_title, second=other if first_ambiguous else None))
    b = _upload("b.xlsx", _sheet(AFTER, title=second_title, second=other))
    body = _body(prompt, a, b, lang=lang)
    body["conversation_id"] = "a8519af4-c6ba-4be6-b4ca-735ac4209de6"
    question = _post(api, body)
    assert not question["files"] and "kpi-sheet" not in question["content"]
    assert question.get("memo", "").startswith("kpi-sheet:")
    body["attachments"] = [dict(a, fresh=False), dict(b, fresh=False)]
    body["messages"].extend([{"role": "assistant", "content": question["content"], "memo": question["memo"]},
                             {"role": "user", "content": reply}])
    return body


def test_sheet_reply_resumes_in_file_order_and_preserves_both_deliverables(client):  # noqa: F811
    body = _clarify(client)
    result = _post(client, body)
    assert "+30 (16,7" in result["content"] and "9999" not in result["content"]
    book, deck = result["files"]
    sheet = openpyxl.load_workbook(_raw(book), data_only=True).active
    assert "Janvier" in sheet["A2"].value and "Février" in sheet["A3"].value
    assert sheet["D7"].value == 30 and len(Presentation(_raw(deck)).slides) == 2


@pytest.mark.parametrize("lang,prompt,reply", [
    ("en", EN, 'on sheet "Ventes"'),
    ("en", EN, 'on sheets "Ventes" and "Ventes"'),
    ("fr", FR, 'sur la feuille "Ventes"'),
    ("fr", FR, 'Sur la feuille « Ventes ».'),
    ("en", EN, 'On sheet "Ventes".'),
])
def test_second_file_clarification_preserves_single_output_and_language(client, lang, prompt, reply):  # noqa: F811
    body = _clarify(client, prompt=prompt, lang=lang, reply=reply, first_title="Ventes", second_title="Ventes",
                    first_ambiguous=False)
    result = _post(client, body)
    book, = result["files"]
    assert book["name"].endswith(".xlsx") and not result.get("memo")
    assert ("Baseline" if lang == "en" else "Référence") in result["content"]


@pytest.mark.parametrize("reply", ['sur les feuilles « Janvier » et « Février »', "Feuilles visibles n° 1 et 1."])
def test_sheet_reply_rejects_changed_file_context_and_different_history(client, reply):  # noqa: F811
    body = _clarify(client, reply=reply)
    a, b = body["attachments"]
    prompt, question, answer = body["messages"]
    for attachments in ([a], [b, a], [a, b, FIRST], [a, dict(b, fresh=True)], [a, dict(b, name="other.xlsx")],
                        [a, dict(b, selection={"sheet": "Février"})], [dict(a, patches=[{}]), b],
                        [a, dict(b, content=a["content"])], [dict(a, fresh=None), b]):
        assert not kpi_turn._pair(ChatRequest(**(body | {"attachments": attachments})))
    for history in ([prompt, dict(question, memo=""), answer], [dict(prompt, content=FR), question, answer],
                    [prompt, dict(question, interrupted=True), answer], [prompt, dict(question, content="ok"), answer],
                    [prompt, question, answer, dict(question, content="ok"), answer],
                    [answer, dict(question, content="autre chose"), prompt, question, answer]):
        assert not kpi_turn._pair(ChatRequest(**(body | {"messages": history})))
    for changed in ({"conversation_id": None}, {"conversation_id": "aa63abdd-f805-4287-bd45-8bb31ae926b3"},
                    {"canvas": {"name": "file"}}, {"made": [a]}, {"personal": {"project": {"name": "old"}}}):
        assert not kpi_turn._pair(ChatRequest(**(body | changed)))
    for reply in ('sur la feuille "Ventes" pour Paris', 'on sheets "Janvier" and "Février" and add a chart',
                  'sur les feuilles "Janvier" et "Février"\npuis envoie un message', 'sur les feuilles "Janvier"',
                  'sur la feuille "Janvier" et "Février"', 'Feuille 1', 'fais autre chose'):
        assert not kpi_turn._pair(ChatRequest(**(body | {"messages": [prompt, question, dict(answer, content=reply)]})))


def test_kpi_metadata_is_not_rendered_in_a_later_model_prompt(client):  # noqa: F811
    body = _clarify(client)
    body["messages"] += [{"role": "assistant", "content": "OK", "memo": "memo distant"},
                         {"role": "user", "content": "Autre question"}]
    request = ChatRequest(**body)
    text = request.messages[1]["content"]
    assert not kpi_turn.try_run(request, None)
    assert request.messages[1]["content"] == text and not request.messages[1].get("memo")
    assert request.messages[3]["memo"] == "memo distant"


def test_only_two_distinct_inputs_in_one_thread_can_request_a_sheet_reply(client):  # noqa: F811
    first = _upload("a.xlsx", _sheet(BEFORE, second=AFTER))
    second = _upload("b.xlsx", _book(AFTER))
    thread = "a8519af4-c6ba-4be6-b4ca-735ac4209de6"
    for files, cid in [([first, second], None), ([first, dict(second, name="a.xlsx")], thread),
                       ([first, second, dict(FIRST, fresh=False)], thread)]:
        answer = _post(client, _body(FR_BOTH, *files) | {"conversation_id": cid})
        assert "Plusieurs feuilles" in answer["content"] and not answer.get("memo")


@pytest.mark.parametrize("reverse", [False, True])
def test_clarification_of_only_workbook_keeps_the_csv_in_place(client, reverse):  # noqa: F811
    first = _upload("a.xlsx", _sheet(BEFORE, title="Ventes", second=AFTER))
    attachments = [SECOND, first] if reverse else [first, SECOND]
    body = _body(FR_BOTH, *attachments) | {"conversation_id": "a8519af4-c6ba-4be6-b4ca-735ac4209de6"}
    question = _post(client, body)
    assert not question["files"] and question["memo"].startswith("kpi-sheet:")
    body["attachments"] = [dict(a, fresh=False) for a in attachments]
    body["messages"] += [{"role": "assistant", "content": question["content"], "memo": question["memo"]},
                         {"role": "user", "content": 'Sur la feuille "Ventes".'}]
    assert not kpi_turn._pair(ChatRequest(**(body | {"attachments": body["attachments"][::-1]})))
    book, deck = _post(client, body)["files"]
    sheet = openpyxl.load_workbook(_raw(book), data_only=True).active
    assert sheet["D7"].value == (-30 if reverse else 30)
    assert len(Presentation(_raw(deck)).slides) == 2


@pytest.mark.parametrize("reply", ["Feuilles visibles n° 1 et 2.", "Visible sheets #1 and #2.",
                                   '« Janvier » et « Février »', '"Janvier" and "Février"'])
def test_sheet_picker_counts_only_visible_tabs_and_accepts_quoted_names(client, reply):  # noqa: F811
    books = []
    for title, state, rows in (("Janvier", "hidden", BEFORE), ("Février", "veryHidden", AFTER)):
        wb = openpyxl.load_workbook(BytesIO(_sheet(rows, title=title, second=[HEADER, ["Sud", 9999]])))
        if state == "veryHidden":
            wb.move_sheet("Brouillon", offset=-1)
        wb.create_sheet("Confidentiel", 0).sheet_state = state
        raw = BytesIO()
        wb.save(raw)
        books.append(_upload(f"{title}.xlsx", raw.getvalue()))
    body = _body(FR_BOTH, *books) | {"conversation_id": "a8519af4-c6ba-4be6-b4ca-735ac4209de6"}
    question = _post(client, body)
    assert question["kpi_sheets"] == [{"period": 0, "names": ["Janvier", "Brouillon"]},
                                      {"period": 1, "names": ["Brouillon", "Février"]}]
    assert "Confidentiel" not in str(question) and "9999" not in question["content"]
    assert "Janvier" not in question["content"] and "Février" not in question["content"]
    body["attachments"] = [dict(a, fresh=False) for a in books]
    body["messages"] += [{"role": "assistant", "content": question["content"], "memo": question["memo"]},
                         {"role": "user", "content": reply}]
    answer = _post(client, body)
    assert len(answer["files"]) == 2 and "+30 (16,7" in answer["content"]
    assert "kpi_sheets" not in answer and "9999" not in answer["content"]


def test_sheet_picker_never_guesses_a_missing_or_out_of_range_choice(client):  # noqa: F811
    body = _clarify(client, reply="Visible sheets #1 and #99.")
    result = _post(client, body)
    assert "visible" in result["content"] and not result["files"]
    for prompt in ("Visible sheet #1.", "Visible sheets #0 and #1.", "Visible sheets #1 and #1. Add a graph",
                   '"Janvier" and "Février" for Paris', "Feuilles visibles n° 1 et 2.\nFais autre chose."):
        body["messages"][-1]["content"] = prompt
        assert not kpi_turn._pair(ChatRequest(**body))


def test_quoted_sheet_name_with_trailing_space_is_not_its_neighbour(client):  # noqa: F811
    wb = openpyxl.load_workbook(BytesIO(_sheet(BEFORE, title="Ventes ", second=[HEADER, ["Sud", 9999]])))
    wb["Brouillon"].title = "Ventes"
    raw = BytesIO()
    wb.save(raw)
    body = _body(FR_BOTH, _upload("a.xlsx", raw.getvalue()), SECOND)
    body["conversation_id"] = "a8519af4-c6ba-4be6-b4ca-735ac4209de6"
    question = _post(client, body)
    body["attachments"] = [dict(a, fresh=False) for a in body["attachments"]]
    body["messages"] += [{"role": "assistant", "content": question["content"], "memo": question["memo"]},
                         {"role": "user", "content": '"Ventes "'}]
    assert kpi_turn._pair(ChatRequest(**body))[2] == ["Ventes ", ""]
    answer = _post(client, body)
    assert len(answer["files"]) == 2 and "+30 (16,7" in answer["content"]
