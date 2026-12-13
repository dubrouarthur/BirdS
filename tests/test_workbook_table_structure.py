"""An Excel table, its filter and its structured formulas must follow the same columns across turns."""

import io

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.table import Table, TableColumn, TableFormula

from birds.harness.workbook import hooks, ops


def source(path, *, header=True):
    wb = Workbook()
    ws = wb.active
    ws.title = "Ventes"
    heads = ["Produit", "Qté", "Column1", "Prix", "Total"]
    if header:
        ws.append([None, *heads])
    rows = [("A", 2, 15), ("B", 3, 10), ("C", 4, 5)]
    for r, (row, qty, price) in enumerate(rows, start=1 + int(header)):
        for c, value in enumerate([row, qty, "-", price, f"=C{r}*E{r}"], 2):
            ws.cell(r, c, value)
    end = ws.max_row
    ws.cell(end + 1, 6, f"=SUM(F{1 + int(header)}:F{end})")
    columns = [TableColumn(id=i, name=n) for i, n in zip((11, 23, 30, 45, 80), heads, strict=True)]
    last = columns[-1]
    last.calculatedColumnFormula = TableFormula(attr_text=f"C{1 + int(header)}*E{1 + int(header)}")
    last.totalsRowFunction = "sum"
    filters = AutoFilter(ref=f"B1:F{end}") if header else None
    if filters:
        filters.add_filter_column(2, ["-"])
        filters.add_filter_column(4, ["20", "30"])
        filters.add_sort_condition(f"F2:F{end}", descending=True)
    table = Table(displayName="TVentes", ref=f"B1:F{end + 1}", tableColumns=columns, headerRowCount=int(header),
                  totalsRowCount=1, autoFilter=filters)
    ws.add_table(table)
    summary = wb.create_sheet("Bilan")
    summary["A1"] = "=SUM(TVentes[Total])"
    summary["A2"] = f"=SUM(Ventes!F{1 + int(header)}:F{end})"
    wb.save(path)


def staged(path, *changes):
    patches = [{"origin": "user", "ops": [op]} for op in changes]
    state = hooks.stage_xlsx(path.parent, [path.name], {path.name: patches}, None, "fr")
    assert isinstance(state, ops.State) and state.version == len(changes) + 1
    data = path.read_bytes()
    return load_workbook(io.BytesIO(data)), load_workbook(io.BytesIO(data), data_only=True)


def check_table(wb, cached, heads, end_col, filters, formula):
    assert wb["Bilan"]["A1"].value == "=SUM(TVentes[Total])"
    assert cached["Bilan"]["A1"].value == cached["Bilan"]["A2"].value == 80
    sheet = wb["Ventes"]
    table = sheet.tables["TVentes"]
    assert table.ref == f"B1:{end_col}5"
    assert table.column_names == heads == [cell.value for cell in sheet[1][1:]]
    assert len({c.id for c in table.tableColumns}) == len(heads)
    last = table.tableColumns[-1]
    assert last.id == 80 and last.totalsRowFunction == "sum"
    assert last.calculatedColumnFormula.text == formula
    assert sheet[end_col + "2"].value == "=" + formula
    assert sheet[end_col + "5"].value == f"=SUM({end_col}2:{end_col}4)"
    assert table.autoFilter.ref == f"B1:{end_col}4"
    assert [f.colId for f in table.autoFilter.filterColumn] == filters
    sort = table.autoFilter.sortState
    assert sort.ref == table.autoFilter.ref
    assert sort.sortCondition[0].ref == f"{end_col}2:{end_col}4" and sort.sortCondition[0].descending


def test_new_table_then_new_formula_column_keeps_all_native_headers(tmp_path):
    path = tmp_path / "report.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Données"
    ws.append([None, "Qty", "Price"])
    ws.append([None, 2, 5])
    ws.append([None, 3, 10])
    wb.create_sheet("Summary")["A1"] = "=SUM(TOrders[Amount])"
    wb.save(path)
    wb, cached = staged(path, {"op": "to_table", "range": "Données!B1:C3", "name": "TOrders"},
                        {"op": "add_column", "region": "TOrders", "header": "Amount", "formula": "=B2*C2"})
    table = wb["Données"].tables["TOrders"]
    assert table.column_names == ["Qty", "Price", "Amount"]
    assert table.autoFilter.ref == table.ref == "B1:D3"
    assert cached["Summary"]["A1"].value == 40
    assert wb["Données"]["D3"].value == "=B3*C3"


def test_insert_and_remove_columns_inside_table_across_reopened_revisions(tmp_path):
    path = tmp_path / "sales.xlsx"
    source(path)
    wb, cached = staged(path, {"op": "insert_cols", "sheet": "Ventes", "at": "C", "count": 2})
    check_table(wb, cached, ["Produit", "Column2", "Column3", "Qté", "Column1", "Prix", "Total"],
                "H", [4, 6], "E2*G2")
    wb, cached = staged(path, {"op": "delete_cols", "sheet": "Ventes", "at": "C", "count": 2})
    check_table(wb, cached, ["Produit", "Qté", "Column1", "Prix", "Total"], "F", [2, 4], "C2*E2")


@pytest.mark.parametrize("at,heads,filters,formula", [
    ("D", ["Produit", "Qté", "Prix", "Total"], [3], "C2*D2"),
    ("B", ["Qté", "Column1", "Prix", "Total"], [1, 3], "B2*D2"),
])
def test_deleting_a_column_moves_only_the_surviving_filters(tmp_path, at, heads, filters, formula):
    path = tmp_path / "sales.xlsx"
    source(path)
    wb, cached = staged(path, {"op": "delete_cols", "sheet": "Ventes", "at": at, "count": 1})
    check_table(wb, cached, heads, "E", filters, formula)


def test_headerless_table_keeps_first_data_row(tmp_path):
    path = tmp_path / "sales.xlsx"
    source(path, header=False)
    wb, cached = staged(path, {"op": "insert_cols", "sheet": "Ventes", "at": "D", "count": 1})
    assert wb["Ventes"]["D1"].value is None and wb["Ventes"]["B1"].value == "A"
    assert wb["Ventes"].tables["TVentes"].column_names == ["Produit", "Qté", "Column2", "Column1", "Prix", "Total"]
    assert cached["Bilan"]["A1"].value == 80


def test_header_after_insert_and_rename_keeps_the_same_structured_formula(tmp_path):
    path = tmp_path / "sales.xlsx"
    source(path)
    wb = load_workbook(path)
    summary = wb["Bilan"]
    summary["A3"] = "=SUM(TVentes[[#Data],[Total]])"
    summary["B3"] = '="TVentes[Total]"'
    other = wb.create_sheet("Archive")
    other.append(["Poste", "Total"])
    other.append(["Avant", 25])
    other.add_table(Table(displayName="TArchive", ref="A1:B2"))
    summary["A4"] = "=SUM(TArchive[Total])"
    table = wb["Ventes"].tables["TVentes"]
    table.tableColumns[-1].calculatedColumnFormula.text = "[@Qté]*[@Prix]"
    wb.save(path)
    wb, cached = staged(path,
                        {"op": "insert_cols", "sheet": "Ventes", "at": "D", "count": 1},
                        {"op": "set_values", "range": "Ventes!D1", "values": [["Adresse"]]},
                        {"op": "set_values", "range": "Ventes!F1:G1", "values": [["Tarif", "Montant"]]})
    table = wb["Ventes"].tables["TVentes"]
    assert table.column_names == ["Produit", "Qté", "Adresse", "Column1", "Tarif", "Montant"]
    assert table.tableColumns[-1].calculatedColumnFormula.text == "[@Qté]*[@Tarif]"
    assert wb["Bilan"]["A1"].value == "=SUM(TVentes[Montant])"
    assert wb["Bilan"]["A3"].value == "=SUM(TVentes[[#Data],[Montant]])"
    assert wb["Bilan"]["A4"].value == "=SUM(TArchive[Total])"
    assert wb["Bilan"]["B3"].value == '="TVentes[Total]"'
    assert [cached["Bilan"][addr].value for addr in ["A1", "A2", "A3"]] == [80] * 3
    assert cached["Bilan"]["A4"].value == 25


def test_deleted_filter_and_sort_column_are_not_retargeted_to_neighbour(tmp_path):
    path = tmp_path / "sales.xlsx"
    source(path)
    wb, cached = staged(path, {"op": "delete_cols", "sheet": "Ventes", "at": "F", "count": 1})
    table = wb["Ventes"].tables["TVentes"]
    assert table.autoFilter.sortState is None
    assert [f.colId for f in table.autoFilter.filterColumn] == [2]
    assert "Total" not in table.column_names
    assert cached["Bilan"]["A1"].value == "#REF!"


def test_shift_before_table_keeps_column_ids_and_excludes_the_totals_row(tmp_path):
    path = tmp_path / "sales.xlsx"
    source(path)
    wb, cached = staged(path, {"op": "insert_cols", "sheet": "Ventes", "at": "B", "count": 1},
                        {"op": "insert_rows", "sheet": "Ventes", "at": 1, "count": 2})
    t = wb["Ventes"].tables["TVentes"]
    assert t.ref == "C3:G7" and t.autoFilter.ref == "C3:G6"
    assert [c.id for c in t.tableColumns] == [11, 23, 30, 45, 80]
    assert [f.colId for f in t.autoFilter.filterColumn] == [2, 4]
    assert t.autoFilter.sortState.sortCondition[0].ref == "G4:G6"
    assert t.tableColumns[-1].calculatedColumnFormula.text == "D4*F4"
    assert cached["Bilan"]["A1"].value == 80


@pytest.mark.parametrize("heading", ["Total", "", None])
def test_invalid_header_cannot_corrupt_a_previous_turn(tmp_path, heading):
    path = tmp_path / "sales.xlsx"
    source(path)
    original = path.read_bytes()
    state, error = hooks.load(path, path.name, [
        {"ops": [{"op": "insert_cols", "sheet": "Ventes", "at": "D", "count": 1}]},
        {"ops": [{"op": "set_values", "range": "Ventes!D1", "values": [[heading]]}]},
    ])
    assert error and state.version == 2 and path.read_bytes() == original
    assert state.wb["Ventes"].tables["TVentes"].column_names[2] == "Column2"
    assert state.wb["Ventes"]["D1"].value == "Column2"
    assert state.book.value("Bilan", 1, 1) == 80
