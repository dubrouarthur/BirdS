"""An Atelier classic check only describes the exact command and revision that returned it."""

import pytest

from birds.canvas import work
from birds.harness import guard, runner
from tests import test_work_loop, test_work_qwen
from tests.test_work_loop import RCfg, call, loop_for, tools_of

project = test_work_loop.project
fake_runner = test_work_loop.fake_runner
_no_background = test_work_loop._no_background


def test_cut_after_the_last_parameter_does_not_write_the_file(project, tmp_path):
    store, token, repo = project
    cut = call("project_write", path="draft.js", content="draft", message="Ébauche").split("</function>")[0]
    loop, messages, _ = test_work_qwen.loop_for(store, token, [(cut, "length"), "Je reprends."], tmp_path)
    result = loop.run(messages)
    assert "draft.js" not in repo.files_at()
    assert len(test_work_qwen.results(result)) == 1
    assert test_work_qwen.results(result)[0].startswith("Not executed")


@pytest.mark.parametrize("first", [
    call("project_run", command="echo no"),
    call("project_write", path="js/game.js", content="draft", message="Ébauche"),
])
def test_no_mixed_or_same_file_prefix_on_a_cut(project, tmp_path, fake_runner, first):
    store, token, repo = project
    partial = first + "\n" + test_work_qwen.CUT.split("\n", 1)[1]
    loop, messages, _ = test_work_qwen.loop_for(store, token, [(partial, "length"), "Je reprends."], tmp_path,
                                                cfg_kw={"runner_url": RCfg.runner_url, "runner_token": RCfg.runner_token})
    result = loop.run(messages)
    assert not result.steps and not fake_runner.calls and "js/game.js" not in repo.files_at()


def test_gate_rechecks_the_whole_command_on_the_edited_revision(project, tmp_path, fake_runner):
    store, token, repo = project
    command = "printf '%s' " + "x" * 300 + " && grep -q 'a - b' calc.py"
    loop, messages, _ = loop_for(store, token, [
        call("project_run", command=command),
        call("project_edit", path="calc.py", edits=[{"old": "a - b", "new": "a + b"}], message="Corrige"),
        "C’est fait.",
    ], tmp_path)
    loop.run(messages)
    assert fake_runner.calls == [command, command]
    assert loop.project["last_run"]["head"] == repo.ref()
    assert not loop.project["last_run"]["ok"]


def test_legacy_truncated_check_is_never_replayed_after_a_resume(project, tmp_path, fake_runner):
    store, token, _ = project
    loop, messages, _ = loop_for(store, token, ["C’est vérifié."], tmp_path)
    loop.project["last_run"] = {"ok": True, "head": "before", "command": "echo " + "x" * 295}
    result = loop.run(messages)
    assert not fake_runner.calls
    assert any("incomplète" in m["content"] for m in result.messages if m["role"] == "user")


def test_resumed_subdirectory_check_cannot_fall_back_to_the_root(project, tmp_path, fake_runner):
    store, token, _ = project
    loop, messages, _ = loop_for(store, token, ["C’est vérifié."], tmp_path)
    loop.project["last_run"] = {"ok": True, "head": "before", "command": "pwd", "directory": "src", "complete": True}
    result = loop.run(messages)
    assert not fake_runner.calls
    assert any("indisponible" in m["content"] for m in result.messages if m["role"] == "user")


@pytest.mark.parametrize("reply", [{}, {"exit_code": None}, {"exit_code": False}, runner.RunnerDown("offline")])
def test_unconfirmed_run_replaces_an_earlier_success_until_retry(project, fake_runner, monkeypatch, reply):
    store, token, repo = project
    state = {}
    tool = tools_of(store, token, RCfg(), state=state)["project_run"]
    tool.run({"command": "echo ok"})
    assert state["last_run"]["ok"]

    def interrupted(*args, **kwargs):
        if isinstance(reply, Exception):
            raise reply
        return reply

    with monkeypatch.context() as patch:
        patch.setattr(runner, "execute", interrupted)
        with pytest.raises(guard.ToolError):
            tool.run({"command": "echo verify"})
    check = state["last_run"]
    assert check["command"] == "echo verify" and check["head"] == repo.ref()
    assert check["unverified"] and not check["ok"] and "indisponible" in work.check_line(state, "fr")
    tool.run({"command": "echo verify"})
    assert state["last_run"]["ok"] and not state["last_run"].get("unverified")


def test_ambiguous_interruption_does_not_trigger_automatic_replay(project, tmp_path, fake_runner, monkeypatch):
    store, token, _ = project
    ran = []

    def interrupted(*args, **kwargs):
        ran.append(True)
        raise runner.RunnerError("Lost connection")

    monkeypatch.setattr(runner, "execute", interrupted)
    loop, messages, _ = loop_for(store, token, [
        call("project_run", command="echo verify"),
        call("project_edit", path="calc.py", edits=[{"old": "a - b", "new": "a + b"}], message="Corrige"),
        "Vérifié.", "Résultat inconnu.",
    ], tmp_path)
    result = loop.run(messages)
    assert ran == [True] and result.answer == "Résultat inconnu."
    assert "unavailable" in work.check_line(loop.project, "en")


def test_repeat_refusal_does_not_borrow_success_from_another_command(project, tmp_path, fake_runner):
    store, token, _ = project
    fail = call("project_run", command="false")
    loop, messages, _ = loop_for(store, token, [
        fail, fail, call("project_run", command="echo ok"), fail, "Fin.",
    ], tmp_path)
    result = loop.run(messages)
    refused = [m["content"] for m in result.messages if m["role"] == "tool" and "not run again" in m["content"]]
    assert len(refused) == 1 and "(passes)" not in refused[0]
