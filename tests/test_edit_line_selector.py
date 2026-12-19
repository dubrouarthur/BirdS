"""When selecting among repeated matches, a stale line must not edit another line."""

import pytest

from birds import standalone
from birds.canvas import exactedit
from birds.harness.guard import ToolError

SOURCE = "ready()\nif enabled: ready()\nfinish()\n"
CHANGE = {"old": "ready()", "new": "start()"}


@pytest.mark.parametrize("line", [3, 99])
def test_stale_line_cannot_fall_back_to_the_only_whole_line(line):
    with pytest.raises(exactedit.EditError, match=f"No match covers line {line}"):
        exactedit.apply(SOURCE, [{**CHANGE, "line": line}])


def test_multiple_matches_on_selected_line_do_not_edit_another_line():
    text = "ready()\ncombine(ready(), ready())\n"
    with pytest.raises(exactedit.EditError, match="Multiple matches cover line 2"):
        exactedit.apply(text, [{**CHANGE, "line": 2}])


def test_unique_and_global_and_implicit_matches_keep_the_prior_contract():
    assert exactedit.apply(SOURCE, [CHANGE]).text == SOURCE.replace("ready()", "start()", 1)
    assert exactedit.apply(SOURCE, [{**CHANGE, "line": 2}]).text == "ready()\nif enabled: start()\nfinish()\n"
    assert exactedit.apply(SOURCE, [{**CHANGE, "line": 99, "replace_all": True}]).text == SOURCE.replace(
        "ready()", "start()")
    # A unique target still wins over an irrelevant line hint.
    assert exactedit.apply("ready()\n", [{**CHANGE, "line": 99}]).text == "start()\n"


def test_original_coordinates_and_any_covered_line_select_a_multiline_block():
    text = "ready()\ngo()\n# ready()\ngo()\n"
    edit = {"old": "ready()\ngo()", "new": "start()"}
    assert exactedit.apply(text, [{**edit, "line": 4}]).text == "ready()\ngo()\n# start()\n"
    with pytest.raises(exactedit.EditError, match="No match covers line 5"):
        exactedit.apply(text, [{**edit, "line": 5}])


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_worker_rejects_entire_batch_without_disclosing_neighbor_or_writing(tmp_path, monkeypatch, eol):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "source.py"
    source.write_bytes((SOURCE + "# private-neighbor\n").replace("\n", eol).encode())
    before = source.read_bytes()
    project = standalone.Project([], [])
    args = {"path": "source.py", "edits": [{"old": "finish()", "new": "stop()"}, {**CHANGE, "line": 3}]}
    with pytest.raises(ToolError, match="No match covers line 3") as exc:
        project.execute("project_edit", args)
    assert source.read_bytes() == before and not project.state["made"]
    assert "private-neighbor" not in str(exc.value) + str(project.records)
    args["edits"][1]["line"] = 2
    project.execute("project_edit", args)
    assert source.read_bytes() == before.replace(b"finish()", b"stop()").replace(b": ready()", b": start()")
