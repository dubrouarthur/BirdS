"""A failed preview can request one continuation in the same private CLI process."""
import json
import os
import shlex
import subprocess

import pytest

from birds.web import atelier_visual
from birds.workshop import preview_stdio as preview
from birds.workshop import preview_stop

CLICK = preview.flow_checks({"steps": [{"do": "click", "target": "Start"}], "expect": {"gone": "Start"}})
OTHER = preview.flow_checks({"steps": [{"do": "click", "target": "Start"}], "appears": "Ready"})
STOP = {"hook_event_name": "Stop", "stop_hook_active": False, "background_tasks": []}
EDIT = {"hook_event_name": "PostToolUse", "tool_name": "edit"}


def measured(flow="failed", **extra):
    return {"rendered": True, "timed_out": False, "missing_files": 0, "vendor_missing": 0,
            "widths": {str(w): {"rendered": True, "overflow_px": 0} for w in preview.WIDTHS},
            "errors_total": 0, "flow": flow, **extra}


def test_only_same_page_and_assertion_on_changed_files_can_close_the_failure():
    repairs = preview.Repairs()
    repairs.observe({"text": "old"}, {"entry": "./garden/index.html"}, CLICK, measured())
    repairs.observe({"text": "new"}, {"entry": "gallery/index.html"}, CLICK, measured("passed"))
    repairs.observe({"text": "new"}, {"entry": "garden/index.html"}, OTHER, measured("passed"))
    repairs.observe({"text": "old"}, {"entry": "garden/index.html"}, CLICK, measured("passed"))
    assert len(repairs.pending) == 1
    repairs.observe({"text": "new"}, {"entry": "garden/index.html"}, CLICK, measured("passed"))
    assert not repairs.pending


@pytest.mark.parametrize("extra", [{"timed_out": True}, {"rendered": False}, {"vendor_missing": 1},
                                    {"widths": {"360": {"rendered": False}}}, {"missing_files": 1}])
def test_incomplete_measurement_cannot_start_or_close_a_repair(extra):
    repairs = preview.Repairs()
    repairs.observe({}, {}, CLICK, measured(**extra))
    assert not repairs.pending
    repairs.observe({}, {}, CLICK, measured())
    repairs.observe({"text": "new"}, {}, CLICK, measured("passed", **extra))
    assert repairs.pending


def test_a_successful_click_does_not_clear_a_mobile_overflow_or_a_javascript_error():
    repairs = preview.Repairs()
    info = measured(errors_total=1)
    info["widths"]["360"]["overflow_px"] = 56
    repairs.observe({}, {}, CLICK, info)
    assert len(repairs.pending) == 3
    info["flow"] = "passed"
    repairs.observe({"text": "version2"}, {}, CLICK, info)
    assert len(repairs.pending) == 2
    repairs.observe({"text": "version3"}, {}, CLICK, measured("passed"))
    assert not repairs.pending


def test_a_crash_on_a_blank_screen_is_a_real_failure_even_without_a_render():
    repairs = preview.Repairs()
    repairs.observe({}, {}, [], measured(rendered=False, errors_total=1))
    assert len(repairs.pending) == 1
    repairs.observe({"text": "blank"}, {}, [], measured(rendered=False))
    assert repairs.pending
    repairs.observe({"text": "repaired"}, {}, [], measured())
    assert not repairs.pending


def test_a_specific_flow_cannot_clear_a_failed_generic_click_or_hide_it_by_removing_the_button():
    repairs = preview.Repairs()
    repairs.observe({}, {}, [], measured(errors_total=1, clicks={"errors": 1, "tried": 1, "clicked": 1}))
    repairs.observe({"text": "css"}, {}, CLICK, measured("passed"))
    assert len(repairs.pending) == 2
    repairs.observe({"text": "blank"}, {}, [], measured(clicks={"errors": 0, "tried": 0, "clicked": 0}))
    assert repairs.pending
    repairs.observe({"text": "repaired"}, {}, [], measured(clicks={"errors": 0, "tried": 1, "clicked": 1}))
    assert not repairs.pending


@pytest.fixture
def folder(tmp_path, monkeypatch):
    cfg = tmp_path / "system.json"
    cfg.write_text("{}")
    monkeypatch.setenv("QWEN_CODE_SYSTEM_SETTINGS_PATH", str(cfg))
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        yield fd, cfg.stat().st_mtime
    finally:
        os.close(fd)


def test_no_intervention_on_read_only_or_no_time_and_only_one_attempt(folder, tmp_path):
    fd, started = folder
    repairs = preview.Repairs()
    repairs.observe({}, {}, CLICK, measured())
    repairs.signal(2)
    for tool in ("read_file", "run_shell_command", "mcp__preview__check_page"):
        preview_stop.hook(dict(EDIT, tool_name=tool), fd, 180, started)
    assert not preview_stop.hook(STOP, fd, 180, started)
    preview_stop.hook(EDIT, fd, 180, started)
    assert not preview_stop.hook(STOP, fd, 180, started + 121)
    for blocked in ({"stop_hook_active": True}, {"stop_hook_active": None}, {"background_tasks": ["active"]}):
        assert not preview_stop.hook({**STOP, **blocked}, fd, 180, started)
    repairs.signal(1)
    decision = preview_stop.hook(dict(STOP, last_assistant_message="private-text"), fd, 180, started)
    assert decision["decision"] == "block" and "private-text" not in decision["reason"]
    assert not preview_stop.hook(STOP, fd, 180, started)
    assert {p.name for p in tmp_path.iterdir() if p.is_file()} == {"system.json"}


def test_missing_preview_only_for_an_edited_page_and_never_without_budget(folder):
    fd, started = folder
    repairs = preview.Repairs()
    for path in ("README.md", "data.csv"):
        preview_stop.hook(dict(EDIT, tool_input={"file_path": path}), fd, 180, started)
    assert not preview_stop.hook(STOP, fd, 180, started)
    write = dict(EDIT, tool_input={"file_path": "private-path.html"})
    preview_stop.hook(write, fd, 180, started)
    repairs.signal(2, opening=True)
    assert not preview_stop.hook(STOP, fd, 180, started)
    preview_stop.hook(write, fd, 180, started)
    repairs.signal(0)
    assert not preview_stop.hook(STOP, fd, 180, started)


def test_new_page_without_preview_gets_one_request_for_a_real_interaction(folder):
    fd, started = folder
    preview_stop.hook(dict(EDIT, tool_input={"file_path": "private-path.HTML"}), fd, 180, started)
    decision = preview_stop.hook(STOP, fd, 180, started)
    assert "primary action" in decision["reason"] and "private-path" not in decision["reason"]
    assert not preview_stop.hook(STOP, fd, 180, started)


def test_repair_cannot_replay_commands_or_external_actions_and_never_grants_access(folder):
    fd, started = folder

    def before(tool):
        return preview_stop.hook({"hook_event_name": "PreToolUse", "tool_name": tool,
                                  "tool_input": {"arg": "private text"}}, fd, 180, started)

    assert before("run_shell_command") is None
    preview_stop.hook(dict(EDIT, tool_input={"file_path": "index.html"}), fd, 180, started)
    assert preview_stop.hook(STOP, fd, 180, started)["decision"] == "block"
    for tool in ("run_shell_command", "task", "mcp__other__check_page", "mcp__bird__send", None):
        result = before(tool)
        assert result["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert "private text" not in str(result)
    for tool in ("read_file", "edit", "write_file", "mcp__preview__check_page"):
        assert before(tool) is None


def test_no_extra_round_after_a_successful_repair(folder):
    fd, started = folder
    repairs = preview.Repairs()
    preview_stop.hook(EDIT, fd, 180, started)
    repairs.observe({}, {}, CLICK, measured())
    repairs.signal(2)
    repairs.observe({"text": "new"}, {}, CLICK, measured("passed"))
    repairs.signal(1)
    assert not preview_stop.hook(STOP, fd, 180, started)


def test_hook_never_reads_or_follows_project_files(tmp_path):
    cfg = tmp_path / "system.json"
    cfg.write_text("{}")
    marker = tmp_path / "preview-edited"
    marker.symlink_to(tmp_path, target_is_directory=True)
    (tmp_path / "preview-pending").mkdir()
    hook = atelier_visual.repair_hooks(180)["Stop"][0]["hooks"][0]
    argv = shlex.split(hook["command"])
    assert argv[:3] == ["/usr/bin/python3", "-I", "-c"]
    for data in ("invalid", json.dumps(STOP), json.dumps({**STOP, "last_assistant_message": "arbitrary"})):
        result = subprocess.run(argv, env={"QWEN_CODE_SYSTEM_SETTINGS_PATH": str(cfg)}, input=data, text=True,
                                capture_output=True, check=True, timeout=4)
        assert not result.stdout and not result.stderr
    assert not (tmp_path / "preview-continued").exists()
