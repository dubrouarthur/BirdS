"""A short calculation preview must never determine which Excel changes are checked."""

import io
from types import SimpleNamespace

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.utils.datetime import MAC_EPOCH
from openpyxl.worksheet.table import Table

from birds.canvas import officemap
from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.guard import ToolError


def _book():
    wb = Workbook()
    ws = wb.active
    ws.title = "Chiffres d'affaires"
    ws.append(["Année", "Ventes", "Taxe"])
    ws.append([2024, 100, "=B2*0.2"])
    ws.append([2025, 111, "=B3*0.2"])
    ws.add_table(Table(displayName="Chiffres", ref="A1:C3"))
    review = wb.create_sheet("Bilan")
    review.append(["Année", "Ventes", "Variation"])
    review.append([2024, "='Chiffres d''affaires'!B2"])
    review.append([2025, "='Chiffres d''affaires'!B3"])
    return wb


def _ratio(address, formula):
    return {"op": "set_value", "id": "Bilan!" + address, "value": formula, "format": "0.0%"}


def _agent(tmp_path, lang="fr"):
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang=lang)
    ctx.agent_first = True
    path = tmp_path / "ventes.xlsx"
    _book().save(path)

    def edit(*ops):
        args = {"path": path.name, "operations": list(ops)}
        return officetools.edit(None, args, SimpleNamespace(lang=lang, flagged=False), ctx)

    return path, ctx, edit


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_retry_on_cross_sheet_blank_preserves_input_formulas_and_table(tmp_path, lang):
    path, ctx, edit = _agent(tmp_path, lang)
    original = path.read_bytes()
    header = {"op": "set_value", "id": "Bilan!C1", "value": "Variation (%)"}
    with pytest.raises(ToolError, match="D3"):
        edit(header, _ratio("C3", "='Chiffres d''affaires'!$D$3/B2-1"))
    assert not ctx.files and path.read_bytes() == original
    # Even if the model stops, the person gets an address and no internal retry instructions.
    stopped = officetools.ensure_statement("", ctx, lang)
    assert "Bilan!C3" in stopped and "D3" in stopped and "Chiffres" in stopped
    assert ("vide" if lang == "fr" else "empty") in stopped
    assert "repeat the same operations" not in stopped and "Preserve the source" not in stopped

    formula = "='Chiffres d''affaires'!$B$3/B2-1"
    edit(header, _ratio("C3", formula))
    assert ctx.files == ["bird_out/ventes-v2.xlsx"] and path.read_bytes() == original
    result = tmp_path / ctx.files[0]
    wb = load_workbook(result)
    assert wb.sheetnames == ["Chiffres d'affaires", "Bilan"]
    assert wb.active.tables["Chiffres"].ref == "A1:C3" and wb.active["C3"].value == "=B3*0.2"
    assert wb["Bilan"]["C3"].value == formula and wb["Bilan"]["C3"].number_format == "0.0%"
    assert load_workbook(result, data_only=True)["Bilan"]["C3"].value == pytest.approx(0.11)
    assert "D3" not in officetools.ensure_statement("", ctx, lang)


def test_six_blank_inputs_cannot_hide_a_later_circular_reference_even_on_retry(tmp_path):
    path, ctx, edit = _agent(tmp_path)
    original = path.read_bytes()
    ops = [_ratio(f"C{row}", f"=D{row}/$B$2") for row in range(3, 9)]
    ops.append(_ratio("C9", "=C9/$B$2"))
    for _ in range(2):
        with pytest.raises(ToolError, match="circular"):
            edit(*ops)
    assert not ctx.files and path.read_bytes() == original
    assert "circulaire" in officetools.ensure_statement("", ctx, "fr")


@pytest.mark.parametrize("variant", ["calendar", "large", "case"])
def test_direct_cycles_checked_outside_calculation_preview(variant):
    wb = _book()
    ops = []
    if variant == "calendar":
        wb.epoch = MAC_EPOCH
    if variant == "large":
        ops.append(_ratio("C3:C403", "=$B$3/$B$2-1"))
    ops.append(_ratio("D3", "=bILAN!D3/B2" if variant == "case" else "=D3/B2"))
    buf = io.BytesIO()
    wb.save(buf)
    checks = []
    data, _ = officemap.apply(buf.getvalue(), "ventes.xlsx", ops, formula_checks=checks)
    assert data and any(cell == "Bilan!D3" and cyclic for cell, _, cyclic in checks)


@pytest.mark.parametrize("formula,expected", [
    ("=100/C3", "circular"),
    ("=100/Fantôme!A2", "Fantôme"),
    ("=B2/C3", "circular"),
    ("=SUM(A2:A3)/C3", "circular"),
    ("=100/D3", None),
    ("=B2/D3", None),
])
def test_non_reference_or_merged_numerator_does_not_hide_a_broken_denominator(formula, expected):
    wb = _book()
    wb["Bilan"].merge_cells("A2:B2")
    buf = io.BytesIO()
    wb.save(buf)
    checks = []
    data, _ = officemap.apply(buf.getvalue(), "ventes.xlsx", [_ratio("C3", formula)], formula_checks=checks)
    assert data
    if expected:
        assert any(cell == "Bilan!C3" and expected in reason and broken for cell, reason, broken in checks)
    else:
        assert not checks


def test_same_coordinate_on_a_different_sheet_and_zero_are_valid(tmp_path):
    _, ctx, edit = _agent(tmp_path)
    edit(_ratio("C3", "='Chiffres d''affaires'!C3/B2"),
         _ratio("D3", "='Chiffres d''affaires'!D3/B2"),
         {"op": "set_value", "id": "'Chiffres d''affaires'!D3", "value": 0})
    result = load_workbook(tmp_path / ctx.files[0], data_only=True)["Bilan"]
    assert result["C3"].value == pytest.approx(0.222) and result["D3"].value == 0


def test_missing_worksheet_is_repairable_in_the_same_batch_not_by_a_blind_retry(tmp_path):
    path, ctx, edit = _agent(tmp_path)
    original = path.read_bytes()
    ratio = _ratio("C3", "='Chiffres 2025'!B3/B2-1")
    for _ in range(2):
        with pytest.raises(ToolError, match="Chiffres 2025") as error:
            edit(ratio)
        assert "repeat the same operations" not in str(error.value)
    assert not ctx.files and path.read_bytes() == original
    stopped = officetools.ensure_statement("", ctx, "fr")
    assert "Bilan!C3" in stopped and "feuille" in stopped and "Chiffres 2025" in stopped
    edit(ratio, {"op": "add_sheet", "id": "Chiffres 2025!"},
         {"op": "set_value", "id": "'Chiffres 2025'!B3", "value": 112})
    result = load_workbook(tmp_path / ctx.files[0], data_only=True)
    assert result["Bilan"]["C3"].value == pytest.approx(0.12)
