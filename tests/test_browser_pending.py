"""A passing substitute suite cannot certify a failed interaction, even if sent repeatedly."""

import json

import pytest

from birds.canvas import acceptance
from birds.web import canvas_work
from tests.test_code_path import CHECKS, PAGE, WRITE, new, result, say, script_accept
from tests.test_code_path import store as store
from tests.test_work_loop import call, fake_runner  # noqa: F401
from tests.test_work_new_project import agent_for, checked, script_checks


def check(i):
    return {"name": f"Case {i}", "steps": [{"do": "click", "target": f"#button{i}"}], "expect": {"text": f"x{i}"}}


ORIGINAL = [check(i) for i in range(4)]
OTHER = [check(i) for i in range(4, 9)]


def verdict(checks, failed=()):
    return result(*(i not in failed for i, c in enumerate(checks)), names=[c["name"] for c in checks])


@pytest.mark.parametrize("fix", [False, True])
def test_substitute_replays_exact_original_and_preserves_receipts_after_resume(store, tmp_path, monkeypatch, fix):
    token, repo = store.new("Tasks", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Write")
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [verdict(ORIGINAL, (1, 2)), verdict(OTHER),
                                         verdict(ORIGINAL, () if fix else (2,)), verdict(ORIGINAL)])
    state = {}
    agent = agent_for(tmp_path, [])
    tool = canvas_work.check_tool(agent, token, "en", None, state, "Create a list")
    tool.run({"checks": ORIGINAL})
    tool.run({"checks": OTHER})
    scenarios = tool.after()["pagecheck"]["scenarios"]
    assert scenarios["passed"] == 5 and not state["last_page"]["ok"]
    assert scenarios["omitted_names"] == ["Case 1", "Case 2"]
    state = json.loads(json.dumps(state))
    tool = canvas_work.check_tool(agent, token, "en", None, state, "Create a list")
    response = tool.run({"checks": [dict(c, name="New name") for c in reversed(OTHER)]})
    assert played[2] == played[0] == acceptance.clean(ORIGINAL)
    assert "original" in response and tool.after()["pagecheck"]["scenarios"]["replayed"]
    receipt = state["last_page"]
    assert receipt["ok"] is fix
    if fix:
        assert receipt["card"]["status"] == "verified" and not state["checks_pending"]
        assert not store.meta(token).get("page_checks_pending")
        assert "Not rerun" in tool.run({"checks": [dict(c, name="Again") for c in reversed(OTHER)]})
        assert len(seen) == 3 and state["last_page"] is receipt
        tool.run({"checks": ORIGINAL})
        assert len(seen) == 4  # only the substitute is redundant
    else:
        assert receipt["accept"]["failed"] == ["Case 2"]
        assert store.meta(token)["page_checks_pending"]["indices"] == [2]
        assert "Not rerun" in tool.run({"checks": OTHER})
        assert "Not rerun" in tool.run({})
        assert len(seen) == 3 and state["last_page"] is receipt
        repo.commit({"index.html": PAGE.replace("Tâches", "Courses").encode()}, "Edit")
        tool.run({})
        assert played[3] == played[0] and state["last_page"]["ok"]


def test_desktop_pass_cannot_clear_a_phone_failure_or_expose_typed_text(store, tmp_path, monkeypatch):
    token, repo = store.new("Tasks", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Write")
    script_checks(monkeypatch, [checked()])
    phone = [dict(CHECKS[0], at="phone", name="Add Pain")]
    played = script_accept(monkeypatch, [verdict(phone, (0,)), verdict(CHECKS[:1]), verdict(phone)])
    state = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", None, state, "Create a list")
    tool.run({"checks": phone})
    tool.run({"checks": CHECKS[:1]})
    assert not state["last_page"]["ok"]
    scenarios = tool.after()["pagecheck"]["scenarios"]
    assert scenarios["omitted_names"] == ["Parcours 1"] and "Pain" not in str(scenarios)
    tool.run({"checks": CHECKS[:1]})
    assert played[-1] == played[0] and played[-1][0]["at"] == "phone"


@pytest.mark.usefixtures("fake_runner")
def test_repeated_five_of_five_cannot_hide_a_three_of_four_failure(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [verdict(ORIGINAL, (1,)), verdict(OTHER), verdict(ORIGINAL, (1,))])
    calls = [call("check_page", checks=ORIGINAL)] + [call("check_page", checks=OTHER)] * 5
    run = new(agent_for(tmp_path, [WRITE, *calls, *([say("Page vérifiée.")] * 5)]))
    assert len(seen) == len(played) == sum(s.tool == "check_page" for s in run.steps) == 3
    assert played[2] == played[0] and run.report["work"]["reason"] == "no_progress"
    assert "3/4" in run.answer and "Case 1" in run.answer and "5/5" not in run.answer
