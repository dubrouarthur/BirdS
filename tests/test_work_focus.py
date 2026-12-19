"""Model-only projection. All inputs are synthetic and no command is run."""

import json

import pytest

from birds.canvas import work_focus as focus


def _text():
    return "BEGIN\n" + ("1 " * 34 + "A\n") * 40 + "MIDDLE\n" + ("2 " * 34 + "B\n") * 40 + "END\n"


def _sample(text=None, *, command="inspect stats", **receipt):
    mem = {}
    args = {"command": command}
    got = {"command": command, "head": "tip", "complete": True, "ok": True, "exit": 0, **receipt}
    rows = [{"role": "user", "content": "pinned"},
            {"role": "assistant", "tool_calls": [{"id": "T", "function": {"name": "project_run"}}]},
            {"role": "tool", "content": _text() if text is None else text, "tool_call_id": "T"}]
    focus.remember(mem, 2, 1, args, got, rows[-1]["content"])
    return rows, mem


def test_cache_guard_recent_generations_and_non_destructive_ledger():
    rows, mem = _sample()
    original = json.dumps(rows)
    assert "MIDDLE" not in json.dumps(mem) and "inspect" not in json.dumps(mem)
    for gen in (1, 2):
        assert focus.project(rows, mem, gen, cached=False) is rows
    assert focus.project(rows, mem, 3, cached=True) is rows
    view = focus.project(rows, mem, 4, cached=False)
    assert view[:-1] == rows[:-1] and view[-1]["tool_call_id"] == "T"
    text = view[-1]["content"]
    assert text.startswith("BEGIN\n") and text.endswith("END\n")
    assert "omitted" in text and "MIDDLE" not in text and len(text) < len(rows[-1]["content"]) // 2
    assert json.dumps(rows) == original
    assert focus.project(rows, json.loads(json.dumps(mem)), 6, cached=True) == view


@pytest.mark.parametrize("overrides", [
    {"complete": False}, {"ok": False}, {"exit": False}, {"exit": 2}, {"head": None}, {"failed_checks": "x"},
    {"directory": "src"}, {"timed_out": True}, {"unverified": True}, {"empty_suite": True},
    {"background": True}, {"command": "node --test"}, {"command": "python3 -m pytest -q"},
])
def test_bad_unverified_or_test_receipts_untouched(overrides):
    rows, mem = _sample(**overrides)
    assert not mem and focus.project(rows, mem, 10, cached=False) is rows


@pytest.mark.parametrize("signal", [
    "Traceback (most recent call last):", "AssertionError", "TypeError: x", "FAIL", "1 warning", "FAILED",
    "123 bytes omitted", "characters cut", "[truncated]", "[stderr]", "[diagnostic excerpt]", "project_output", "not ok", "function process() {}", "def solve():",
])
def test_preserve_entire_command_with_diagnostics_or_code_in_the_middle(signal):
    rows, mem = _sample(_text().replace("MIDDLE", signal))
    assert not mem and focus.project(rows, mem, 10, cached=False) is rows


def test_stale_moved_and_handoff_rows_are_never_replaced():
    rows, mem = _sample()
    edited = {**rows[-1], "content": _text().replace("MIDDLE", "OTHER")}
    for changed in (rows[:2], [*rows[:2], edited], [*rows[:2], edited, rows[2]]):
        assert focus.project(changed, mem, 5, cached=False) is changed
    rows[-1]["role"] = "user"
    assert focus.project(rows, mem, 5, cached=False) is rows


def test_fixed_bound_and_long_scalar():
    rows, mem = _sample("x" * 8000)
    assert focus.project(rows, mem, 3, cached=False) is rows
    for i in range(1000):
        focus.remember(mem, i, 1, {"command": "inspect"}, {"command": "inspect", "head": "a",
                       "complete": True, "ok": True, "exit": 0}, _text())
    assert len(mem["focus_runs"]) == focus.MAX_RESULTS and len(json.dumps(mem)) < 1024


@pytest.mark.parametrize("enabled,cached,fold", [
    (True, False, True), (False, False, False), (True, True, False), (True, "nested", False),
])
def test_shared_loop_keeps_full_first_results_and_changes_only_old_prompt(monkeypatch, enabled, cached, fold, tmp_path):
    from birds import standalone
    from birds.canvas import work

    commands = []
    prompts = []
    original = work.Loop.run

    def enable(self, *args, **kwargs):
        self.extra["focus_long_runs"] = enabled
        return original(self, *args, **kwargs)

    def fake_rpc(self, name, args):
        if name == "head":
            return {"head": "tip"}
        assert name == "project_run"
        commands.append(args["command"])
        return {"head": "tip", "output": _text() if len(commands) == 1 else "short", "exit": 0, "timed_out": False}

    def send(payload, timeout):
        prompts.append([m["content"] for m in payload["messages"] if m["role"] == "tool"])
        if len(prompts) == 4:
            return {"choices": [{"message": {"content": "done"}, "finish_reason": "stop"}]}
        assert len(prompts) < 4
        tool = {"type": "function", "id": "t" + str(len(prompts)), "function": {
            "name": "project_run", "arguments": {"command": f"inspect group{len(prompts)}"}}}
        return {"choices": [{"message": {"tool_calls": [tool]}, "finish_reason": "tool_calls"}],
                "usage": ({"prompt_tokens_details": {"cached_tokens": 5}} if cached == "nested"
                          else {"cached_tokens": 10 if cached else 0})}

    monkeypatch.setattr(standalone.Project, "rpc", fake_rpc)
    monkeypatch.setattr(work.Loop, "run", enable)
    # A default in-workspace tmp_path is intentionally rejected by the trace writer.
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    trace = tmp_path / "trajectory.json"
    result = standalone.session("Inspect the groups", transport=send, model="fixture", effort="default",
                                prefix=[], trajectory=trace)
    original = json.loads(trace.read_text())["steps"][1]["observation"]["results"][0]["content"]
    assert original == "exit 0\n" + _text()
    assert result["answer"] == "done" and result["calls"] == 3 and len(commands) == 3
    assert prompts[1][0] == prompts[2][0] and "MIDDLE" in prompts[1][0]
    assert ("MIDDLE" not in prompts[3][0]) == fold
    assert all("short" in text for text in prompts[3][1:])
