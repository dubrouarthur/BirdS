"""The workbook routes (birds/web/workbook_api.py) and the chat turn of the workbook module (demo backend, the same
harness code as the real one): open / rows / apply / export, sizes, 413 / 415, nothing written outside a temporary
directory that is deleted, the patch log replayed each turn, the card built from harness results only."""

import base64
import io
import json
import tempfile
from pathlib import Path

import openpyxl
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from birds.web.server import create_app  # noqa: E402
from birds.web.settings import Settings  # noqa: E402

DATA = Path(__file__).parent / "fixtures" / "data"
B64 = base64.b64encode((DATA / "classeur_ventes.xlsx").read_bytes()).decode()


@pytest.fixture
def client():
    s = Settings(demo_delay=0.0, signing_secret=b"x" * 32, signing="configured", rate_limit=0)
    with TestClient(create_app(s)) as c:
        yield c


def body(**kw):
    return {"name": "classeur_ventes.xlsx", "content": B64, "encoding": "base64", "lang": "fr", **kw}


def events(r):
    return [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]


def test_open_gives_the_map_the_window_and_the_audit(client):
    r = client.post("/api/workbook/open", json=body())
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] and d["version"] == 1 and d["active"] == "Ventes" and [s["name"] for s in d["sheets"]] == ["Ventes",
                                                                                                          "Prix"]
    ventes = d["sheets"][0]
    assert ventes["freeze"] == {"r": 3, "c": 0} and ventes["headers"]["F"] == ["CA", "number"]
    rows = {row["r"]: {c[0]: c for c in row["cells"]} for row in d["window"]["rows"]}
    assert rows[4][6][1] == "174,00 €" and "f" in rows[4][6][2] and rows[4][6][3] == "=D4*E4"
    assert rows[10][6][1] == "#DIV/0!" and "e" in rows[10][6][2]
    assert rows[5][7][3] == "=RECHERCHEV(C5;Prix!$A$2:$B$4;3;FAUX)"  # French names for a French reader
    assert d["audit"]["line"].startswith("12 points à revoir") and d["stats"]["formulas"] == 36
    en = client.post("/api/workbook/open", json=body(lang="en")).json()
    rows = {row["r"]: {c[0]: c for c in row["cells"]} for row in en["window"]["rows"]}
    assert rows[4][6][1] == "174.00 €" and rows[5][7][3] == "=VLOOKUP(C5,Prix!$A$2:$B$4,3,FALSE)"


def test_apply_returns_the_stored_patch_and_replay_gives_the_same_state(client):
    r = client.post("/api/workbook/apply", json=body(patch={"ops": [{"op": "fix", "finding": "F1"}]}))
    d = r.json()
    assert d["ok"] and d["version"] == 2 and d["patch"]["ops"][0]["op"] == "set_formula"
    assert d["lines"] == ["1 formule corrigée dans Ventes!F9"] and d["diff"]["cells"][0]["after"]["f"] == "=D9*E9"
    log = [d["patch"]]
    again = client.post("/api/workbook/open", json=body(patches=log)).json()
    assert again["version"] == 2 and again["versions"][1]["title"] == "1 formule corrigée dans Ventes!F9"
    rows = {row["r"]: {c[0]: c for c in row["cells"]} for row in again["window"]["rows"]}
    assert rows[9][6][3] == "=D9*E9" and rows[9][6][1] == "330,00 €"
    undo = client.post("/api/workbook/open", json=body(patches=[])).json()  # undo = the log without its last patch
    rows = {row["r"]: {c[0]: c for c in row["cells"]} for row in undo["window"]["rows"]}
    assert rows[9][6][3] == "=D9*E8"


def test_a_repeated_value_is_a_new_edit_and_survives_export(client):
    log = []
    for value in ("77", "42", "77"):
        patch = {"ops": [{"op": "set_values", "range": "Ventes!J4", "values": [[value]]}]}
        result = client.post("/api/workbook/apply", json=body(patches=log, patch=patch)).json()
        assert result["ok"] and result["version"] == len(log) + 2
        log.append(result["patch"])
    assert len({p["id"] for p in log}) == 3  # the browser appends each distinct id only once
    r = client.post("/api/workbook/export", json=body(patches=log))
    assert openpyxl.load_workbook(io.BytesIO(r.content))["Ventes"]["J4"].value == 77


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_incomplete_history_can_only_be_recovered_explicitly(client, lang):
    valid = {"ops": [{"op": "set_values", "range": "Ventes!J4", "values": [["77"]]}]}
    broken = {"ops": [{"op": "obsoleted"}]}
    data = body(lang=lang, patches=[valid, broken, valid], sheet="Ventes", patch=valid)
    opened = client.post("/api/workbook/open", json=data).json()
    assert opened["replay_error"] and opened["version"] == 2
    for path in ("rows", "apply", "export"):
        r = client.post(f"/api/workbook/{path}", json=data)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "workbook_history"
        assert ("historique" if lang == "fr" else "history") in r.json()["detail"]["message"]
        assert "Content-Disposition" not in r.headers
    r = client.post("/api/workbook/export", json=body(patches=data["patches"][:1]))
    assert openpyxl.load_workbook(io.BytesIO(r.content))["Ventes"]["J4"].value == 77


def test_last_reopenable_workbook_version_is_not_exceeded(client):
    patch = {"ops": [{"op": "set_values", "range": "Ventes!J4", "values": [["77"]]}]}
    r = client.post("/api/workbook/apply", json=body(patches=[patch] * 200, patch=patch))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "workbook_history_full"


def test_apply_asks_a_confirmation_before_deleting(client):
    p = {"ops": [{"op": "dedupe", "region": "Ventes!A3:H15"}]}
    d = client.post("/api/workbook/apply", json=body(patch=p)).json()
    assert d["ok"] is False and d["confirm"] == "delete" and "supprime 1 ligne en double" in d["lines"][0]
    d = client.post("/api/workbook/apply", json=body(patch=p, confirmed=True)).json()
    assert d["ok"] and d["patch"]["confirmed"] is True and d["lines"][0].startswith("1 doublon supprimé")
    replay = client.post("/api/workbook/open", json=body(patches=[d["patch"]])).json()
    assert replay["version"] == 2  # a confirmed patch replays without asking again


def test_apply_refuses_bad_patches_with_a_reason(client):
    d = client.post("/api/workbook/apply", json=body(patch={"ops": [{"op": "set_values", "range": "Ventes!J1",
                                                                     "values": [["=HYPERLINK(1)"]]}]})).json()  # fmt: skip
    assert d["ok"] is False and "formule" in d["error"]
    d = client.post("/api/workbook/apply", json=body(patch={"ops": [{"op": "set_formula", "range": "Ventes!J4",
                                                                     "formula": "=D4/0"}]})).json()  # fmt: skip
    assert d["error"] == "formule refusée : #DIV/0! en J4"


def test_rows_window_for_the_virtual_scroll(client):
    lines = ["Date;Région;CA"] + [f"0{1 + i % 9}/01/2025;R{i % 4};{i},5" for i in range(3000)]
    b = {"name": "grand.csv", "content": "\n".join(lines), "encoding": "text", "lang": "fr"}
    d = client.post("/api/workbook/open", json=b).json()
    assert d["sheets"][0]["used"] == 3001 and d["window"]["r1"] == 120
    w = client.post("/api/workbook/rows", json={**b, "sheet": d["active"], "r0": 2900, "r1": 3001}).json()["window"]
    assert w["rows"][0]["r"] == 2900 and w["rows"][-1]["r"] == 3001 and w["rows"][-1]["cells"][2][1] == "2\u00a0999,5"
    big = client.post("/api/workbook/rows", json={**b, "sheet": d["active"], "r0": 1, "r1": 5000}).json()["window"]
    assert big["r1"] == 500  # a window is 500 rows at most


def test_export_names_the_version_and_reports_what_was_kept(client):
    patch = client.post("/api/workbook/apply", json=body(patch={"ops": [{"op": "fix", "finding": "F1"}]})).json()
    r = client.post("/api/workbook/export", json=body(patches=[patch["patch"]]))
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert "classeur_ventes-bird-v2.xlsx" in r.headers["content-disposition"]
    report = json.loads(base64.b64decode(r.headers["x-bird-report"]))
    assert report["lost"] == {} and report["cached"] > 30
    ws = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)["Ventes"]
    assert ws["F9"].value == 330
    csv = client.post("/api/workbook/export", json=body(fmt="csv", sheet="Prix"))
    assert csv.content.startswith(b"\xef\xbb\xbfProduit;Tarif") and "Prix-bird-v1.csv" in csv.headers["content-disposition"]


def test_sizes_types_and_origin(client):
    assert client.post("/api/workbook/open", json=body(name="x.pdf")).status_code == 415
    assert client.post("/api/workbook/open", json={"name": "x.exe", "content": "a", "lang": "fr"}).status_code == 415
    from birds.web import workbook_api

    big = "A" * (workbook_api.MAX_B64 + 4)
    assert client.post("/api/workbook/open", json=body(content=big)).status_code in (413, 422)
    bad = base64.b64encode(b"not a zip").decode()
    assert client.post("/api/workbook/open", json=body(content=bad)).status_code == 422
    r = client.post("/api/workbook/open", json=body(), headers={"origin": "https://evil.test"})
    assert r.status_code == 403


def test_nothing_is_left_on_disk(client, monkeypatch):
    seen = []
    real = tempfile.mkdtemp

    def spy(*a, **k):
        p = real(*a, **k)
        seen.append(Path(p))
        return p

    monkeypatch.setattr(tempfile, "mkdtemp", spy)
    client.post("/api/workbook/open", json=body())
    client.post("/api/workbook/apply", json=body(patch={"ops": [{"op": "freeze", "cell": "A2"}]}))
    client.post("/api/workbook/export", json=body())
    assert seen and all(not p.exists() for p in seen)


def test_macro_workbook_is_accepted_everywhere(client):
    b64 = base64.b64encode((DATA / "classeur_macros.xlsm").read_bytes()).decode()
    d = client.post("/api/workbook/open", json=body(name="budget.xlsm", content=b64)).json()
    assert d["ok"] and d["preservation"]["macros"] is True and d["kind"] == "xlsm"
    r = client.post("/api/workbook/export", json=body(name="budget.xlsm", content=b64))
    assert "budget-bird-v1.xlsm" in r.headers["content-disposition"]
    chat = {"messages": [{"role": "user", "content": "vérifie mon fichier"}], "lang": "fr",
            "attachments": [{"name": "budget.xlsm", "content": b64, "encoding": "base64", "fresh": True}]}  # fmt: skip
    assert client.post("/api/chat", json=chat).status_code == 200


def test_chat_turn_fixes_formulas_and_shows_the_new_version(client):
    chat = {"messages": [{"role": "user", "content": "corrige les formules"}], "lang": "fr",
            "attachments": [{"name": "classeur_ventes.xlsx", "content": B64, "encoding": "base64", "fresh": True}]}  # fmt: skip
    answer = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")
    card = answer["widgets"][0]
    assert card["type"] == "workbook" and card["version"] == 2 and card["patch"]["applied"]
    assert card["patch"]["lines"][0].startswith("8 formules corrigées dans Ventes!F9")
    assert any(c["ref"] == "F9" for c in card["patch"]["diff"]["cells"]) and 2 <= len(card["next"]) <= 3
    assert "version 2" in answer["content"] and "8 formules corrigées" in answer["content"]
    # next turn: the browser sends the patch log; the chip « Supprimer les doublons » asks a confirmation
    chat["attachments"][0].update({"fresh": False, "patches": [card["patch"]["ops"]]})
    chat["messages"] += [{"role": "assistant", "content": answer["content"]},
                         {"role": "user", "content": "Supprimer les doublons"}]  # fmt: skip
    answer2 = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")
    card2 = answer2["widgets"][0]
    assert card2["patch"]["confirm"] == "delete" and card2["patch"]["applied"] is False and card2["version"] == 2


def test_chat_turn_on_a_workbook_hands_plain_computations_to_the_data_card(client):
    chat = {"messages": [{"role": "user", "content": "quel est le CA par région ?"}], "lang": "fr",
            "attachments": [{"name": "classeur_ventes.xlsx", "content": B64, "encoding": "base64", "fresh": True}]}  # fmt: skip
    answer = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")
    card = answer["widgets"][0]
    assert card["type"] == "datacard" and card["answer"]["query"]["measure"] == "CA"  # G2: CA has values now
    assert "Total" not in [c["name"] for c in card["columns"]] and card["columns"][0]["name"] == "Date"  # G3


def test_explain_and_audit_turns(client):
    chat = {"messages": [{"role": "user", "content": "explique la formule de G5"}], "lang": "fr",
            "attachments": [{"name": "classeur_ventes.xlsx", "content": B64, "encoding": "base64", "fresh": True}]}  # fmt: skip
    answer = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")
    ex = answer["widgets"][0]["explain"]["cells"][0]
    assert ex["formula"] == "=RECHERCHEV(C5;Prix!$A$2:$B$4;3;FAUX)" and ex["error"] and ex["precedents"][0]["ref"] == "C5"
    chat["messages"][0]["content"] = "Analyse ou améliore mon fichier Excel"
    answer = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")
    card = answer["widgets"][0]
    assert card["intent"] == "audit" and len(card["audit"]["items"]) == 12 and card["audit"]["fixable"] == 11


# ---------------------------------------------------------------- the workbook's Bird panel


def test_a_preview_is_the_same_answer_as_applying_it(client):
    p = {"ops": [{"op": "dedupe", "region": "Ventes!A3:H15"}]}
    d = client.post("/api/workbook/apply", json=body(patch=p, confirmed=True, dry_run=True)).json()
    assert d["ok"] and d["dry_run"] and d["version"] == 2 and d["diff"]["total"] > 0
    # the server keeps nothing: the browser's log is what makes a version (« Appliquer » adds the patch)
    again = client.post("/api/workbook/open", json=body()).json()
    assert again["version"] == 1


def test_charts_are_listed_with_the_values_the_engine_reads(client):
    d = client.post("/api/workbook/open", json=body()).json()
    before = d["sheets"][0]["charts"]
    p = {"ops": [{"op": "add_chart", "data": "Ventes!C3:D15", "type": "bar"}]}
    a = client.post("/api/workbook/apply", json=body(patch=p)).json()
    assert a["ok"], a
    charts = next(s for s in a["sheets"] if s["name"] == "Ventes")["charts"]
    assert len(charts) == len(before) + 1
    new = charts[-1]
    assert new["data"] == "Ventes!D4:D15" and new["spec"]["source"] == "file"  # the values, under their header
    values = [v for s in new["spec"]["series"] for v in s["values"]]
    assert values[:3] == [12, 5, None]  # the cells' values; D6 is « 8 » stored as text: no bar, nothing made up
    # never drawn over a chart already there
    for old in before:
        assert abs(old["r"] - new["r"]) >= 18 or abs(old["c"] - new["c"]) >= 9


def test_chart_move_keeps_native_index_after_skipped_chart_and_survives_export(client):
    from openpyxl.chart import RadarChart, Reference

    book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(B64)))
    sheet = book["Ventes"]
    original, = sheet._charts
    original.anchor._from.colOff = 542
    skipped = RadarChart()
    skipped.add_data(Reference(sheet, min_col=4, min_row=4, max_row=8))
    sheet.add_chart(skipped, "B22")
    sheet._charts.reverse()
    data = io.BytesIO()
    book.save(data)
    source = base64.b64encode(data.getvalue()).decode()

    def request(url, **kw):
        return client.post("/api/workbook/" + url, json=body(content=source, **kw))

    def chart(d):
        one, = d["sheets"][0]["charts"]
        return one

    before = chart(request("open").json())
    assert (before["index"], before["at"]) == (1, "J3")
    op = {"op": "move_chart", "sheet": "Ventes", "index": before["index"], "from": before["at"], "at": "C18"}
    moved = request("apply", patch={"ops": [op]}).json()
    assert moved["ok"] and moved["version"] == 2
    assert chart(moved) == {**before, "at": "C18", "r": 18, "c": 3}
    assert moved["steps"][0]["ref"] == "C18" and "déplace" in moved["steps"][0]["label"]
    assert "J3" in moved["lines"][0] and "C18" in moved["lines"][0]
    log = [moved["patch"]]
    assert chart(request("open", patches=log).json()) == chart(moved)
    assert not request("apply", patches=log, patch={"ops": [op]}).json()["ok"]  # stale drag
    assert chart(request("open").json()) == before
    data = request("export", patches=log).content
    radar, result = openpyxl.load_workbook(io.BytesIO(data))["Ventes"]._charts
    assert (radar.anchor._from.row, radar.anchor._from.col) == (21, 1)
    assert (result.anchor._from.row, result.anchor._from.col, result.anchor._from.colOff) == (17, 2, 542)
    assert result.anchor.ext == original.anchor.ext and type(result) is type(original)
    assert result.series[0].val.numRef.f == original.series[0].val.numRef.f


def test_a_panel_turn_sends_its_selection(client):
    chat = {"messages": [{"role": "user", "content": "mets en euros"}], "lang": "fr",
            "attachments": [{"name": "classeur_ventes.xlsx", "content": B64, "encoding": "base64", "fresh": True,
                             "selection": {"sheet": "Ventes", "range": "D4:D15"}}]}  # fmt: skip
    card = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")["widgets"][0]
    assert card["patch"]["applied"] and card["patch"]["ops"]["ops"][0]["range"] == "Ventes!D4:D15"
    # a selection that is not an A1 range is refused before anything runs
    for bad in ({"sheet": "Ventes", "range": "=HYPERLINK(1)"}, {"sheet": "", "range": "A1"}, {"sheet": "V", "range": "A" * 50}):
        chat["attachments"][0]["selection"] = bad
        assert client.post("/api/chat", json=chat).status_code == 422, bad


def test_a_selection_in_several_parts_reaches_the_harness_and_a_figure_comes_back(client):
    """Ctrl + click: every range goes with the turn (10/12/2026); « somme de la sélection » is computed by the harness
    on all of them and comes back as the card's figure, never as a new version."""
    chat = {"messages": [{"role": "user", "content": "fais la somme de la sélection"}], "lang": "fr",
            "attachments": [{"name": "classeur_ventes.xlsx", "content": B64, "encoding": "base64", "fresh": True,
                             "selection": {"sheet": "Ventes", "range": "E4:E5", "ranges": ["E12:E13", "E4:E5"]}}]}  # fmt: skip
    card = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")["widgets"][0]
    assert card["calc"]["range"] == "Ventes!E12:E13, Ventes!E4:E5" and card["calc"]["value"] == 14.5 + 31 + 41 + 55
    assert card["calc"]["text"].startswith("141,5") and "patch" not in card and card["version"] == 1
    assert [n["ask"] for n in card["next"]][:2] == ["Moyenne de Ventes!E12:E13, Ventes!E4:E5",
                                                    "Maximum de Ventes!E12:E13, Ventes!E4:E5"]  # fmt: skip
    # the same range typed in the message, as in a spreadsheet, with nothing selected
    chat["attachments"][0].pop("selection")
    chat["messages"][0]["content"] = "moyenne de E4:E7"
    card = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")["widgets"][0]
    assert card["calc"]["fn"] == "mean" and card["calc"]["value"] == 29.75
    # selected in the open sheet with no chip (the message box, « Tout le classeur »): sent soft, used only when the
    # words point at it — « mets en euros » stays a request about the workbook, « ces cellules » reads the selection
    chat["attachments"][0]["selection"] = {"sheet": "Ventes", "range": "D4:D15", "soft": True}
    chat["messages"][0]["content"] = "mets en euros"
    card = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")["widgets"][0]
    assert all(o.get("range") != "Ventes!D4:D15" for o in ((card.get("patch") or {}).get("ops") or {}).get("ops", []))
    chat["messages"][0]["content"] = "quel est le maximum de ces cellules ?"
    card = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")["widgets"][0]
    assert card["calc"]["range"] == "Ventes!D4:D15" and card["calc"]["fn"] == "max"
    # refused before anything runs: a range that is not A1, more than ten ranges
    for bad in (["E4:E5", "=1+1"], ["A1"] * 11, "E4:E5"):
        chat["attachments"][0]["selection"] = {"sheet": "Ventes", "range": "E4:E5", "ranges": bad}
        assert client.post("/api/chat", json=chat).status_code == 422, bad


def test_window_carries_the_look_of_the_cells_and_the_export_keeps_it(client):
    """The « Mise en forme » block of the grid: a style patch is a version like any other, the window says how each
    cell looks (read in the file, never guessed) and the downloaded .xlsx holds it."""
    d = client.post("/api/workbook/apply", json=body(sheet="Ventes", patch={"origin": "user", "ops": [
        {"op": "style", "range": "Ventes!B4:C4", "bold": True, "italic": True, "underline": True, "color": "#C00000",
         "fill": "#FFF2CC", "align": "right", "wrap": True},
        {"op": "number_format", "range": "Ventes!D4:D5", "format": "custom", "custom": "0.0"}]})).json()  # fmt: skip
    assert d["ok"] and d["version"] == 2 and d["lines"][0].startswith("Mise en forme de Ventes!B4:C4")
    look = {(r, c): s for r, c, s in d["window"]["styles"]}
    assert look[(4, 2)] == {"b": 1, "i": 1, "u": 1, "fg": "#C00000", "bg": "#FFF2CC", "al": "r", "w": 1}
    assert look[(4, 4)]["nf"] == "0.0" and (9, 2) not in look
    # the log replayed (stateless server): the same look, then undone by dropping the patch
    again = client.post("/api/workbook/open", json=body(patches=[d["patch"]])).json()
    assert {(r, c): s for r, c, s in again["window"]["styles"]}[(4, 3)]["bg"] == "#FFF2CC"
    plain = client.post("/api/workbook/open", json=body()).json()
    assert "bg" not in {(r, c): s for r, c, s in plain["window"]["styles"]}.get((4, 3), {})
    r = client.post("/api/workbook/export", json=body(patches=[d["patch"]]))
    ws = openpyxl.load_workbook(io.BytesIO(r.content))["Ventes"]
    assert ws["B4"].font.b and ws["B4"].font.i and ws["B4"].font.color.rgb == "FFC00000"
    assert ws["C4"].fill.fgColor.rgb == "00FFF2CC" and ws["B4"].alignment.wrap_text and ws["D4"].number_format == "0.0"
    # a colour that is not one is refused with a sentence, nothing applied
    bad = client.post("/api/workbook/apply", json=body(patch={"ops": [
        {"op": "style", "range": "Ventes!B4", "fill": "url(x)"}]})).json()  # fmt: skip
    assert not bad["ok"] and "couleur" in bad["error"]
    # clear formatting on a CSV opened as a workbook
    csv = {"name": "t.csv", "content": "Produit,Prix\nA,12\nB,7\n", "encoding": "text", "lang": "fr"}
    c = client.post("/api/workbook/apply", json={**csv, "patch": {"ops": [
        {"op": "style", "range": "A1:B1", "clear": True}]}}).json()  # fmt: skip
    assert c["ok"] and not any(s.get("b") for r, _c, s in c["window"]["styles"] if r == 1)


def test_a_chat_table_opened_in_the_spreadsheet_keeps_numbers_percentages_and_headers(client):
    """« Ouvrir dans le tableur » on a table of an answer: the browser sends the table as a CSV (tablekit.js
    workbookFile: « ; », cells as shown, quoted when they hold a comma). French numbers are numbers, « 12 % » is
    the number 12 shown with its sign (never divided: edits, formulas and the CSV export read what was written), euros are euros, dates are dates, the first row is the header."""
    content = ('Produit;Quantité;Part;Prix;Date;Note\r\nAlpha;"1 234,5";12 %;"12,50 €";03/01/2026;\'=A1\r\n'
               'Bêta;2 000;"3,5 %";7 €;04/01/2026;ok\r\n')  # fmt: skip
    d = client.post("/api/workbook/open", json={"name": "ventes.csv", "content": content, "encoding": "text",
                                                 "lang": "fr"}).json()  # fmt: skip
    assert d["ok"] and d["sheets"][0]["headers"]["B"] == ["Quantité", "number"]
    assert d["sheets"][0]["freeze"] == {"r": 1, "c": 0}  # the header row stays in view
    rows = {row["r"]: {c[0]: [x.replace("\xa0", " ") if isinstance(x, str) else x for x in c] for c in row["cells"]}
            for row in d["window"]["rows"]}  # fmt: skip
    assert rows[1][1][1] == "Produit" and "b" in rows[1][1][2]
    assert rows[2][2][1] == "1 234,5" and "n" in rows[2][2][2] and rows[3][2][1] == "2 000"
    assert rows[2][3][1] == "12,0 %" and rows[3][3][1] == "3,5 %" and "n" in rows[3][3][2]
    assert rows[2][3][3] == "12"  # the value itself: the number as written
    assert rows[2][4][1] == "12,50 €" and rows[2][5][1] == "03/01/2026" and "n" in rows[2][5][2]
    assert rows[2][6][1] == "'=A1" and "f" not in rows[2][6][2]  # text, never a formula
    look = {(r, c): s for r, c, s in d["window"]["styles"]}
    assert look[(1, 1)] == {"b": 1} and look[(2, 3)]["nf"] == '0.0" %"'
    # a « % » that is only in the header leaves the numbers as written
    d = client.post("/api/workbook/open", json={"name": "t.csv", "content": "Nom;Taux %\r\na;12\r\nb;3\r\n",
                                                 "encoding": "text", "lang": "fr"}).json()  # fmt: skip
    rows = {row["r"]: {c[0]: c for c in row["cells"]} for row in d["window"]["rows"]}
    assert rows[2][2][1] == "12"


def test_what_the_grid_sends_for_a_paste_a_fill_and_an_inserted_row(client):
    """The ops the editor builds (workbook-core.js pasteOps / fillOps / lineOp, same shapes as in its tests)."""
    paste = {"ops": [{"op": "set_values", "range": "Ventes!K4:L5", "values": [["Nord", "12"], ["Sud", ""]]},
                     {"op": "set_formula", "range": "Ventes!L5", "formula": "=L4*2", "fill": "none"}],
             "origin": "user", "title": "Collage"}  # fmt: skip
    d = client.post("/api/workbook/apply", json=body(patch=paste)).json()
    assert d["ok"] and d["version"] == 2, d
    log = [d["patch"]]
    fill = {"ops": [{"op": "set_formula", "range": "Ventes!M4:M6", "formula": "=D4*E4", "fill": "down"}], "origin": "user"}
    d = client.post("/api/workbook/apply", json=body(patch=fill, patches=log)).json()
    assert d["ok"] and d["version"] == 3, d
    log.append(d["patch"])
    row = {"ops": [{"op": "insert_rows", "sheet": "Ventes", "at": 5, "count": 1}], "origin": "user"}
    d = client.post("/api/workbook/apply", json=body(patch=row, patches=log)).json()
    assert d["ok"] and d["version"] == 4, d
    log.append(d["patch"])
    win = client.post("/api/workbook/open", json=body(patches=log)).json()["window"]
    rows = {r["r"]: {c[0]: c for c in r["cells"]} for r in win["rows"]}
    assert rows[4][11][1] == "Nord" and rows[4][12][1] == "12"
    assert rows[6][12][3] == "=L4*2" and rows[6][12][1] == "24"  # the pasted formula moved down with its row
    assert rows[4][13][3] == "=D4*E4" and rows[6][13][3] == "=D6*E6" and rows[7][13][3] == "=D7*E7"  # relative fill
    gone = client.post("/api/workbook/apply", json=body(
        patch={"ops": [{"op": "delete_cols", "sheet": "Ventes", "at": "K", "count": 1}], "origin": "user"}, patches=log)).json()
    assert gone["ok"] is False and gone["confirm"] == "delete"  # a deletion asks first


def _xls(**kw):
    # BIFF8 / OLE, generated with xlwt. Column G stores B * (1 + E), with the numeric result
    # cached in each BIFF FORMULA record. Column F contains a literal string starting with '='.
    contents = (DATA / "ventes_biff8.xls").read_bytes()
    return body(name="ventes.xls", content=base64.b64encode(contents).decode(), **kw)


def test_xls_import_edit_replay_and_export_are_separate_from_the_original(client):
    data = client.post("/api/workbook/open", json=_xls(quick=True)).json()
    assert data["name"] == "ventes.xls" and data["kind"] == "xlsx" and data["source_format"] == "xls"
    assert "formules" in data["import_notice"] and data["stats"]["formulas"] == 0
    assert [(s["name"], s["hidden"]) for s in data["sheets"]] == [("Ventes", False), ("Infos", True)]
    cells = {c[0]: c for c in data["window"]["rows"][1]["cells"]}
    assert cells[2][1] == "200" and cells[3][1] == "01/01/2026" and cells[5][1].replace(" ", "") == "20%"
    assert cells[6][1] == "=1+1" and "f" not in cells[6][2] and cells[7][1] == "240"
    second = client.post("/api/workbook/rows", json=_xls(sheet="Infos")).json()
    assert second["window"]["rows"][0]["cells"][0][1] == "Feuille annexe"
    edit = {"ops": [{"op": "set_values", "range": "Ventes!B2", "values": [[250]]}]}
    result = client.post("/api/workbook/apply", json=_xls(patch=edit)).json()
    assert result["ok"] and result["version"] == 2
    log = [result["patch"]]
    again = client.post("/api/workbook/open", json=_xls(patches=log, lang="en")).json()
    assert again["version"] == 2 and "Original formulas" in again["import_notice"]
    response = client.post("/api/workbook/export", json=_xls(patches=log))
    assert "ventes-bird-v2.xlsx" in response.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(response.content))
    ws = wb["Ventes"]
    assert ws["B2"].value == 250 and ws["D2"].value is True and ws["D3"].value is False
    assert ws["F2"].value == "=1+1" and ws["F2"].data_type == "s"
    assert ws["G2"].value == 240 and ws["G2"].data_type == "n"  # the saved value, no invented formula
    original = client.post("/api/workbook/open", json=_xls()).json()
    assert original["version"] == 1 and original["window"] == data["window"]


def test_xls_reaches_chat_and_data_tools_without_a_runner(client, tmp_path):
    from birds.harness import runner
    from birds.harness.tools.files import READERS
    from birds.harness.workbook import agenttool, hooks

    original = base64.b64decode(_xls()["content"])
    path = tmp_path / "ventes.xls"
    path.write_bytes(original)
    assert not runner.computer_only(path.name) and hooks.handles(path.name)
    assert "Est | 200" in READERS[".xls"](path)
    agenttool.note_state(tmp_path, [path.name], {})
    ctx = type("Context", (), {"workspace": tmp_path, "lang": "fr"})()
    assert agenttool.on(ctx) == {"name": path.name}
    assert "formules d’origine" in agenttool.context_line(ctx, "fr")
    assert path.read_bytes() == original and list(tmp_path.iterdir()) == [path]
    table = client.post("/api/data/table", json=_xls()).json()
    assert table["name"] == path.name and table["n"] == 4 and table["totals"][1]["sum"] == 695
    chat = {"messages": [{"role": "user", "content": "Analyse ou améliore mon fichier Excel"}],
            "lang": "fr", "attachments": [_xls(fresh=True)]}
    answer = next(e for e in events(client.post("/api/chat", json=chat)) if e["type"] == "answer")
    card = answer["widgets"][0]
    assert card["type"] == "workbook" and card["name"] == path.name and card["source_format"] == "xls"
    assert "aucune erreur de formule" not in answer["content"] and "valeurs" in answer["content"]


@pytest.mark.parametrize("filename,kind", [("classeur_ventes.xlsx", "xlsx"), ("classeur_macros.xlsm", "xlsm")])
def test_ooxml_named_xls_preserves_the_workbook_and_its_identity(client, filename, kind):
    import zipfile

    content = (DATA / filename).read_bytes()
    payload = body(name="budget.XLS", content=base64.b64encode(content).decode())
    data = client.post("/api/workbook/open", json=payload).json()
    assert data["name"] == "budget.XLS" and data["kind"] == kind and "import_notice" not in data
    assert data["preservation"]["macros"] is (kind == "xlsm")
    exported = client.post("/api/workbook/export", json=payload)
    assert "budget-bird-v1." + kind in exported.headers["content-disposition"]
    if kind == "xlsx":
        assert data["stats"]["formulas"] == 36
        assert openpyxl.load_workbook(io.BytesIO(exported.content))["Ventes"]["F4"].value == "=D4*E4"
    else:
        with zipfile.ZipFile(io.BytesIO(content)) as before, zipfile.ZipFile(io.BytesIO(exported.content)) as after:
            assert before.read("xl/vbaProject.bin") == after.read("xl/vbaProject.bin")


def test_xls_rejects_bad_signatures_and_respects_biff_and_zip_limits(client, monkeypatch):
    import zipfile

    from birds.harness.tools import files
    from birds.harness.workbook import legacy

    malformed = io.BytesIO()
    with zipfile.ZipFile(malformed, "w") as archive:
        archive.writestr("xl/workbook.xml", "")
        archive.writestr("[Content_Types].xml", "damaged")
    bad_crc = malformed.getvalue().replace(b"damaged", b"invalid")
    for raw in [b"not an Excel file", b"PK\x03\x04broken", legacy._OLE + b"bad", bad_crc]:
        data = body(name="broken.xls", content=base64.b64encode(raw).decode())
        assert client.post("/api/workbook/open", json=data).status_code == 422
        assert client.post("/api/data/table", json=data).status_code == 422
    monkeypatch.setattr(legacy, "MAX_CELLS", 10)
    assert client.post("/api/workbook/open", json=_xls()).status_code == 422
    monkeypatch.setattr(files, "ZIP_MAX_BYTES", len(base64.b64decode(B64)) + 1)
    assert client.post("/api/workbook/open", json=body(name="budget.xls")).status_code == 422
