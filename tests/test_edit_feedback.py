"""Portable exact-edit receipts on isolated, disposable files. No provider or background process."""

import json
import random

import pytest

from birds import standalone
from birds.canvas import exactedit
from birds.harness.guard import ToolError


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return standalone.Project([], []), tmp_path / "source.txt"


def execute(worker, changes):
    return worker.execute("project_edit", {"path": "source.txt", "edits": changes})


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_fragments_have_post_edit_numbers_without_file_context(workspace, eol, monkeypatch):
    project, path = workspace
    lines = ["DO_NOT_ECHO", "private:a=1", "DO_NOT_ECHO", "b=2:no_read"]
    path.write_bytes(eol.join(lines).encode())
    rpc, calls = project.rpc, []

    def spy(name, args):
        calls.append(name)
        return rpc(name, args)

    monkeypatch.setattr(project, "rpc", spy)
    receipt = execute(project, [{"old": "b=2", "new": "b=4"}, {"old": "a=1", "new": "a=7\nzz=1"}])
    assert path.read_bytes() == eol.join(
        ["DO_NOT_ECHO", "private:a=7", "zz=1", "DO_NOT_ECHO", "b=4:no_read"],
    ).encode()
    assert "+ 2: a=7\n+ 3: zz=1\n+ 5: b=4" in receipt
    assert receipt == project.records[-1]["result"]
    assert calls == ["project_read", "project_write"]
    assert not any(word in receipt for word in ("DO_NOT_ECHO", "private", "no_read"))


def test_repeated_match_needs_the_intended_original_line(workspace):
    project, path = workspace
    path.write_text("hidden\ndup\nprivate\ndup\nconfidential")
    before = path.read_bytes()
    with pytest.raises(ToolError, match=r"No edits applied.*lines 2, 4"):
        execute(project, [{"old": "dup", "new": "updated"}])
    assert path.read_bytes() == before and not project.state["made"]
    assert not any(word in str(project.records) for word in ("hidden", "private", "confidential"))
    receipt = execute(project, [{"old": "dup", "new": "updated", "line": 4}])
    assert "+ 4: updated" in receipt
    assert path.read_text().splitlines()[1:] == ["dup", "private", "updated", "confidential"]


@pytest.mark.parametrize(("line", "ok"), [(2, True), (False, False), (0, False), (-5, False), ("2", False)])
def test_schema_allows_positive_line_disambiguator_only(line, ok):
    args = {"path": "source.txt", "edits": [{"old": "dup", "new": "new", "line": line}]}
    call = {"id": "c1", "type": "function", "function": {"name": "project_edit", "arguments": json.dumps(args)}}
    data = {"choices": [{"message": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]}
    content, _, recovery = standalone.decode_response(data)
    if ok:
        assert content and not recovery
    else:
        assert not content and recovery == {"incomplete_tool_batch": True}


def test_missing_second_edit_never_reveals_close_text_or_applies_first(workspace):
    project, path = workspace
    path.write_text("initial\nclose enough PRIVATE source\nuntouched")
    before = path.read_bytes()
    with pytest.raises(ToolError, match=r"No edits applied.*edit 2") as exc:
        execute(project, [{"old": "initial", "new": "modified"},
                          {"old": "close enough UNKNOWN source", "new": "updated"}])
    assert "2-2" in str(exc.value)
    assert "PRIVATE" not in str(exc.value) + str(project.records)
    assert path.read_bytes() == before and not project.state["made"]


def test_already_present_diagnostic_has_no_source(workspace):
    project, path = workspace
    path.write_text("PRIVATE: existing value")
    with pytest.raises(ToolError, match="already") as exc:
        execute(project, [{"old": "absent", "new": "existing value"}])
    assert "PRIVATE" not in str(exc.value) + str(project.records)
    assert not project.state["made"]


def test_duplicate_indentation_is_not_rewritten_as_noop(workspace):
    project, path = workspace
    path.write_text("    flag = 1\n")
    before = path.stat()
    with pytest.raises(ToolError, match="unchanged"):
        execute(project, [{"old": "flag = 1", "new": "    flag = 1"}])
    assert not project.state["made"] and path.stat().st_ino == before.st_ino


def test_actual_indentation_and_deleted_fragment(workspace):
    project, path = workspace
    path.write_text("    a = 1\n    b = 2\ndelete me\nprivate")
    receipt = execute(project, [{"old": "a = 1\nb = 2", "new": "a = 9\nb = 4\nc = 3"},
                                {"old": "delete me\n", "new": ""}])
    assert "+ 1:     a = 9\n+ 2:     b = 4\n+ 3:     c = 3" in receipt
    assert "- original line 3: deletion" in receipt
    assert "private" not in receipt and "delete me" not in receipt
    assert path.read_text() == "    a = 9\n    b = 4\n    c = 3\nprivate"


@pytest.mark.parametrize("value", ["large" * 10000, "abc\n" * 5000, "x" * 450 + "\ny" * 500])
def test_bounded_preview_exact_file(workspace, value):
    project, path = workspace
    path.write_text("old")
    receipt = execute(project, [{"old": "old", "new": value}])
    assert len(receipt) <= 800 and "clipped" in receipt
    assert path.read_text() == value


def test_redaction_preserves_following_numbers_and_printable_output(workspace):
    project, path = workspace
    path.write_text("a\nb")
    value = 'api_key = "this-is-a-dummy-value"\nmore'
    receipt = execute(project, [{"old": "a", "new": value}, {"old": "b", "new": "ok\x1b[0m\u202e"}])
    assert "[redacted]" in receipt and "dummy" not in receipt
    assert "+ 3: ok" in receipt and all(c.isprintable() or c == "\n" for c in receipt)
    assert value in path.read_text()


def test_write_refusal_never_returns_preview(workspace, monkeypatch):
    project, path = workspace
    path.write_text("old")
    rpc = project.rpc

    def stale(name, args):
        if name == "project_write":
            path.write_text("race")
        return rpc(name, args)

    monkeypatch.setattr(project, "rpc", stale)
    with pytest.raises(ToolError, match="file changed"):
        execute(project, [{"old": "old", "new": "proposed"}])
    assert path.read_text() == "race"
    assert not project.state["made"] and "Saved" not in project.records[-1]["result"]


def test_positions_track_multiline_and_multiple_inline_edits():
    rnd = random.Random(349)
    for _ in range(100):
        tokens = [f"[mark-{i}]" for i in range(12)]
        text = "".join("pre" + mark + "post" + "\n" * rnd.randrange(3) for mark in tokens)
        values = [rnd.choice(["", "a", "b\nc", "é\n", "😀\n\nx"]) for _ in tokens]
        batch = [{"old": key, "new": value} for key, value in zip(tokens, values, strict=True)]
        rnd.shuffle(batch)
        result = exactedit.apply(text, batch)
        for token, value, (old_line, line, start, end) in zip(tokens, values, result.placements, strict=True):
            assert result.text[start:end] == value
            assert line == result.text[:start].count("\n") + 1
            assert old_line == text[:text.index(token)].count("\n") + 1
