"""Consecutive missing browser evidence on one revision must not spin the project loop."""

import json

import pytest

from birds.canvas import acceptance, pagecheck
from birds.web import canvas_work
from tests.test_code_path import CHECKS, PAGE, WRITE, new, result, say, script_accept
from tests.test_code_path import store as store
from tests.test_work_loop import call, fake_runner  # noqa: F401
from tests.test_work_new_project import agent_for, checked, script_checks


def timeout():
    return pagecheck.parse({"ok": True, "timed_out": True, "widths": {}, "errors": []})


@pytest.mark.parametrize("second", [pagecheck.unavailable("failed"), timeout()])
def test_browser_outage_survives_resume_but_not_a_revision(store, tmp_path, monkeypatch, second):
    token, repo = store.new("Tasks", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Write")
    seen = script_checks(monkeypatch, [timeout(), second, checked()])
    played = script_accept(monkeypatch, [result(True, True)])
    state = {}
    agent = agent_for(tmp_path, [])
    tool = canvas_work.check_tool(agent, token, "en", None, state, "Create a list")
    tool.run({"checks": CHECKS})
    tool.run({"checks": CHECKS[:1]})
    state = json.loads(json.dumps(state))
    page = state["last_page"]
    resumed = canvas_work.check_tool(agent, token, "en", None, state, "Create a list")
    for args in ({"checks": CHECKS[1:]}, {}, {"checks": CHECKS}):
        message = resumed.run(args)
        assert "Not rerun" in message and "unverified" in message
        assert state["last_page"] is page and not page["ok"]
        assert resumed.after().get("pagecheck") is None
    assert len(seen) == 2 and not played
    repo.commit({"index.html": PAGE.replace("Tâches", "Courses").encode()}, "Edit")
    resumed.run({"checks": CHECKS})
    assert len(seen) == 3 and played == [acceptance.clean(CHECKS)]
    assert state["last_page"]["ok"] and state["last_page"]["head"] == repo.ref()


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("edit", [False, True])
def test_model_cannot_spin_by_rewriting_scenarios(store, tmp_path, monkeypatch, edit):
    seen = script_checks(monkeypatch, [timeout(), pagecheck.unavailable("failed"), checked()])
    played = script_accept(monkeypatch, [result(True, True)])
    attempts = [call("check_page", checks=suite) for suite in (CHECKS, CHECKS[:1], CHECKS[1:])]
    if edit:
        attempts += [call("project_edit", path="index.html", message="Renomme",
                          edits=[{"old": "<h1>Tâches</h1>", "new": "<h1>Courses</h1>"}]),
                     call("check_page", checks=CHECKS)]
    else:
        attempts += [call("check_page", checks=[dict(CHECKS[0], name="Retry")])]
    run = new(agent_for(tmp_path, [WRITE, *attempts, *([say("Page vérifiée.")] * 5)]))
    assert len(seen) == sum(s.tool == "check_page" for s in run.steps) == (3 if edit else 2)
    if edit:
        assert len(played) == 1 and "2/2 passent" in run.answer
        assert "Courses" in seen[-1]["code"]["text"]
    else:
        assert not played and "Page vérifiée" not in run.answer
        assert "Non vérifié" in run.answer and run.report["work"]["reason"] == "no_progress"


def test_measured_defects_and_recovery_interrupt_a_technical_streak(store, tmp_path, monkeypatch):
    token, repo = store.new("Tasks", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Write")
    fault = pagecheck.parse({"ok": True, "timed_out": True, "widths": {}, "errors": [{"text": "Uncaught TypeError"}]})
    seen = script_checks(monkeypatch, [timeout(), fault, timeout(), checked(), timeout(), checked()])
    played = script_accept(monkeypatch, [result(False, True), result(True, True)])
    state = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "en", None, state, "Create a list")
    for _ in range(6):
        tool.run({"checks": CHECKS})
    assert len(seen) == 6 and len(played) == 2 and state["last_page"]["ok"]


def test_unconfirmed_page_drops_short_verdict_but_keeps_caveats():
    from birds.web.atelier_turn import _without_verdict

    for claim in ("Page vérifiée.", "La page validée !", "Page verified.", "The page checked."):
        text = f"{claim} Use the search field."
        assert _without_verdict(text, unsaved=False, unconfirmed_page=True) == "Use the search field."
    for note in ("Page vérifiée hier.", "Page verified before the edit.", "Page vérifiée ?", "`Page verified.`"):
        assert _without_verdict(note, unsaved=False, unconfirmed_page=True) == note


def test_two_missing_action_receipts_cannot_be_bypassed_by_a_third_action(store, tmp_path, monkeypatch):
    token, repo = store.new("Tasks", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Write")
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [acceptance.unavailable("timeout"), acceptance.unavailable("no_results")])
    state = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "en", None, state, "Create a list")
    tool.run({"checks": CHECKS[:1]})
    tool.run({"checks": CHECKS[1:]})
    third = {"name": "Escape", "steps": [{"do": "press", "key": "Escape"}], "expect": {"changed": True}}
    assert "Not rerun" in tool.run({"checks": [third]})
    assert len(played) == len(seen) == 2 and not state["last_page"]["ok"]


def test_prior_js_permits_only_one_final_original_check_after_two_outages(store, tmp_path, monkeypatch):
    token, repo = store.new("Tasks", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Write")
    broken = checked([pagecheck.PageError("Uncaught SyntaxError: incomplete input", "index.html", 1)])
    seen = script_checks(monkeypatch, [broken, timeout(), pagecheck.unavailable("failed"), timeout()])
    played = script_accept(monkeypatch, [])
    state = {}
    agent = agent_for(tmp_path, [])
    tool = canvas_work.check_tool(agent, token, "en", None, state, "Check")
    tool.run({"checks": CHECKS})
    tool.run({})
    tool.run({})
    assert "Not rerun" in tool.run({"checks": CHECKS[:1]})
    assert len(seen) == 3
    assert "Not rerun" not in tool.run({})
    state = json.loads(json.dumps(state))
    resumed = canvas_work.check_tool(agent, token, "en", None, state, "Check")
    for args in ({}, {"checks": CHECKS}, {}):
        assert "Not rerun" in resumed.run(args)
    assert len(seen) == 4 and not played
    assert "SyntaxError" in state["last_page"]["prior_js"]
