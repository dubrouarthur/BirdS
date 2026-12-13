"""Replay the current workbook only, even when the request also carries earlier deliveries."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table

from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.workbook import agenttool, hooks


def _delivery(root, name="population-v3.xlsx"):
    path = root / "pieces-jointes" / name
    path.parent.mkdir()
    wb = Workbook()
    ws = wb.active
    ws.title = "Population"
    ws.append(["Année", "France", "Paris"])
    ws.append([2023, 100, 10])
    ws.append([2024, 110, 12])
    ws.add_table(Table(displayName="PopulationTable", ref="A1:C3"))
    wb.create_sheet("Synthèse").append(["=Population!B3", "=Population!C3"])
    wb.save(path)
    made = root / ".bird_made" / "0004" / name
    made.parent.mkdir(parents=True)
    made.write_bytes(path.read_bytes())
    return path, made


def _history(path):
    return {path.name: [
        {"origin": "user", "ops": [{"op": "set_values", "range": "Population!B3", "values": [[111]]}]},
        {"ops": [{"op": "set_formula", "range": "Population!D3", "formula": "=B3/B2-1"},
                 {"op": "number_format", "range": "Population!D3", "format": "custom", "custom": "0.0%"}]},
    ]}


@pytest.mark.parametrize("name,lang", [("population.xlsx", "fr"), ("population-v3.xlsx", "en")])
def test_current_delivery_can_replay_its_own_history_despite_duplicate_in_previous_answers(tmp_path, name, lang):
    path, made = _delivery(tmp_path, name)
    logs = _history(path)
    if name.endswith("-v3.xlsx"):
        # v1 and v2 are no longer in the conversation. Never transfer an older file's log.
        logs["population.xlsx"] = [{"ops": [{"op": "invalid"}]}]
    assert not hooks.load(path, name, logs[name], lang)[1]
    state = hooks.stage_xlsx(tmp_path, [path.relative_to(tmp_path)], logs, None, lang)
    assert not isinstance(state, hooks.WbPrep) and state.version == 3
    assert officetools.resolve(tmp_path, "population.xlsx")[0] == made
    assert made.read_bytes() == path.read_bytes()
    wb = load_workbook(made)
    assert wb.sheetnames == ["Population", "Synthèse"]
    assert wb["Population"].tables["PopulationTable"].ref == "A1:C3"
    assert wb["Population"]["B3"].value == 111
    assert wb["Population"]["D3"].value == "=B3/B2-1"
    assert wb["Population"]["D3"].number_format == "0.0%"
    assert [c.value for c in wb["Synthèse"][1]] == ["=Population!B3", "=Population!C3"]


def test_agent_adds_percentage_to_the_latest_complete_workbook_without_old_files(tmp_path):
    path, made = _delivery(tmp_path)
    names = [str(path.relative_to(tmp_path))]
    patches = {path.name: _history(path)[path.name][:1]}
    agenttool.note_state(tmp_path, names, patches)
    assert not isinstance(hooks.stage_xlsx(tmp_path, names, patches, None, "fr"), hooks.WbPrep)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    officetools.edit(None, {"path": "population.xlsx", "operations": [
        {"op": "set_value", "id": "Population!D1", "value": "Variation (%)"},
        {"op": "set_value", "id": "Population!D3", "value": "=B3/B2-1"},
    ]}, SimpleNamespace(lang="fr", flagged=False), ctx)
    assert ctx.files == ["bird_out/population-v5.xlsx"]
    result = tmp_path / ctx.files[0]
    wb = load_workbook(result)
    assert wb["Population"]["B3"].value == 111 and "PopulationTable" in wb["Population"].tables
    assert wb["Population"]["D3"].value == "=B3/B2-1"
    assert wb["Synthèse"]["B1"].value == "=Population!C3"
    assert load_workbook(result, data_only=True)["Population"]["D3"].value == pytest.approx(0.11)
    assert load_workbook(made)["Population"]["D3"].value is None


@pytest.mark.parametrize("lang,amount", [("fr", "12,50"), ("en", "12.50")])
def test_pasted_identifiers_survive_replay_and_the_next_formula(tmp_path, lang, amount):
    path, made = _delivery(tmp_path)
    wb = load_workbook(path)
    wb["Population"]["F2"].number_format = "@"
    wb["Synthèse"]["C1"] = "=Population!G2*2"
    wb.save(path)
    made.write_bytes(path.read_bytes())
    row = ["06000", "1234567890123456789", "1234", amount]
    patches = {path.name: [
        {"origin": "user", "ops": [{"op": "set_values", "range": "Population!D2:G2", "values": [row]}]},
        {"ops": [{"op": "set_formula", "range": "Population!H2", "formula": "=G2*2"}]},
    ]}
    state = hooks.stage_xlsx(tmp_path, [path.relative_to(tmp_path)], patches, None, lang)
    assert state.version == 3 and path.read_bytes() == made.read_bytes()
    sheet = load_workbook(made)["Population"]
    assert [(cell.value, cell.data_type) for cell in sheet["D2:F2"][0]] == [(v, "s") for v in row[:3]]
    assert sheet["F2"].number_format == "@"
    assert sheet["G2"].value == 12.5 and sheet["H2"].value == "=G2*2"
    result = load_workbook(made, data_only=True)
    assert result["Population"]["H2"].value == result["Synthèse"]["C1"].value == 25


def test_numbers_near_the_excel_precision_limit_do_not_change_in_the_export(tmp_path):
    path, _ = _delivery(tmp_path)
    row = ["0", "0,125", "-12.50", "+3", "123456789012345", "1234567890123456", "0.1234567890123456",
           "0." + "0" * 330 + "1", "9" * 400]
    patches = {path.name: [{"ops": [{"op": "set_values", "range": "Population!D2:L2", "values": [row]}]}]}
    state = hooks.stage_xlsx(tmp_path, [path.relative_to(tmp_path)], patches, None, "fr")
    assert state.version == 2
    result = load_workbook(path)["Population"]
    assert [cell.value for cell in result["D2:L2"][0]] == [0, 0.125, -12.5, 3, 123456789012345, *row[5:]]


@pytest.mark.parametrize("failure", ["different", "missing_sheet", "newer", "canvas", "symlink", "publish"])
def test_conflicting_versions_or_failed_replay_leave_both_files_intact(tmp_path, monkeypatch, failure):
    path, made = _delivery(tmp_path)
    logs = _history(path)
    if failure == "different":
        Workbook().save(made)
    elif failure == "missing_sheet":
        logs[path.name][-1]["ops"][0]["range"] = "Missing!D3"
    elif failure == "newer":
        made.with_name("population-v4.xlsx").write_bytes(path.read_bytes())
    elif failure == "canvas":
        made.parent.rename(made.parent.with_name("9999"))
    elif failure == "symlink":
        target = tmp_path / "elsewhere"
        made.parent.rename(target)
        made.parent.symlink_to(target, target_is_directory=True)
    else:
        replace = Path.replace

        def fail_mirror(self, target):
            if target == made:
                raise OSError("disk full")
            return replace(self, target)

        monkeypatch.setattr(Path, "replace", fail_mirror)

    def files():
        return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    before = files()
    refused = hooks.stage_xlsx(tmp_path, [path.relative_to(tmp_path)], logs, None, "fr")
    assert refused.card["error"] and "patch" not in refused.card
    assert files() == before
