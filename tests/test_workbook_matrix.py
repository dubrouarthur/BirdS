from birds.harness.workbook import hooks, model, planner
from birds.harness.workbook.ops import State, region_of


def test_table_from_chat_totals_then_reopen(tmp_path):
    p = tmp_path / "Tableau-de-1-a-9.csv"
    p.write_text("1;2;3\r\n4;5;6\r\n7;8;9\r\n")
    ask = "Ajoute au tableau une ligne de totaux."
    result = hooks.prepare(tmp_path, [p.name], ask, mode="hybrid", llm=object())
    assert result.card["patch"]["applied"]
    state, error = hooks.load(p, p.name, [result.card["patch"]["ops"]])
    assert not error
    reg = region_of(state, "A1")
    assert reg.r0 == 1 and reg.r1 == 3 and reg.total_row == 4
    assert [state.book.value(reg.sheet, 4, c) for c in range(1, 4)] == [12, 15, 18]
    assert not planner.rule_plan(state, ask, [])


def test_matrix_keeps_duplicate_data_and_excludes_year_labels(tmp_path):
    p = tmp_path / "numbers.csv"
    p.write_text("1;1\n1;1\n3;4")
    state = State(model.open_book(p))
    assert region_of(state, "A1").n == 3
    assert state.book.sheets[0].cells[1, 2] == 1
    p.write_text("2024;2025\n10;15\n20;30")
    assert model.open_book(p).sheets[0].cells[1, 1] == "2024"
