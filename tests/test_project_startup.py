"""Private project startup. Synthetic accounts, local command emulator, no paid calls."""
from __future__ import annotations

import json
import os
import subprocess

import pytest

from birds.canvas import gitrepo
from birds.web import atelier_turn
from birds.workshop import engine, project_env, project_shell
from birds.workshop.workspace import WorkspaceError
from tests import test_codegit_store as stores
from tests.test_atelier_public_web import project as panel  # noqa: F401
from tests.test_atelier_turn import OWNER, scenario  # noqa: F401
from tests.test_private_project_commands import _shell, fake_runner, owned, project, ws_with  # noqa: F401
from tests.test_session_environment import API, USER, panel_plan

SETUP = "test -s main.py\necho 'internal setup text' >&2\nprintf '%s\\n' \"$PORT\" >> ../installs"
PREFERENCE = "Conserver les accents et ajouter un test de régression."


def configured(store, token, **changes):
    with store.lock(token):
        meta = store.meta(token)
        runtime = project_env.updated(meta, **changes)
        store.write_meta(token, {**meta, project_env.KEY: runtime})


def test_project_owner_can_save_reload_update_and_revoke_both_fields(panel):  # noqa: F811
    client, store, pid = panel
    read = client.post(API, json={"project": pid}).json()
    assert read["setup"] == read["instructions"] == ""
    patch = {"project": pid, "revision": read["revision"], "setup": SETUP, "instructions": PREFERENCE}
    saved = client.post(API, json=patch)
    assert saved.status_code == 200 and saved.json()["setup"] == SETUP
    assert saved.json()["instructions"] == PREFERENCE
    assert client.post(API, json={"project": pid}).json() == saved.json()
    assert client.post(API, json=patch).status_code == 409
    summary = client.post("/api/session/state", json={"project": pid}).text
    assert PREFERENCE not in summary and "internal setup text" not in summary
    next_save = client.post(API, json={"project": pid, "revision": saved.json()["revision"], "ports": [5121]})
    assert next_save.json()["setup"] == SETUP and next_save.json()["instructions"] == PREFERENCE
    removed = client.post(API, json={**patch, "revision": next_save.json()["revision"], "setup": "", "instructions": ""})
    assert removed.json()["setup"] == removed.json()["instructions"] == ""
    assert "internal setup text" not in str(store.meta(pid))
    panel_plan(client, USER.user_id, "free")
    assert client.post(API, json={**patch, "revision": removed.json()["revision"]}).status_code == 404


@pytest.mark.parametrize("field,limit", [("setup", 4000), ("instructions", 2000)])
@pytest.mark.parametrize("value", ["export NPM_TOKEN=demo", "curl -H 'Authorization: Bearer syntheticKey'", "x\r\ny",
                                    "x\x00y", "echo 'Bearer syntheticKey'", "https://a:b@example.org", None])
def test_bad_script_or_preference_refused_atomically(panel, field, limit, value):  # noqa: F811
    client, store, pid = panel
    revision = client.post(API, json={"project": pid}).json()["revision"]
    before = store.meta(pid)
    value = value or ("a" * (limit + 1))
    response = client.post(API, json={"project": pid, "revision": revision, "ports": [5001], field: value})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_" + field
    assert value not in response.text and store.meta(pid) == before


def test_setup_runs_in_synced_private_folder_once_and_does_not_enter_prompt_or_history(owned, fake_runner):  # noqa: F811
    store, token, _ = owned
    configured(store, token, setup=SETUP, instructions=PREFERENCE)
    state = {"workspace_kind": "private"}
    tool = _shell(owned, state)
    for _ in range(2):
        result = tool.run({"command": "echo ready"})
        assert "exit code 0" in result and "ready" in result
        assert "internal setup text" not in result + str(state) + str(tool.schema)
    assert (fake_runner.root / "installs").read_text() == "5191\n"
    configured(store, token, instructions="Autre instruction")
    tool.run({"command": "true"})
    assert (fake_runner.root / "installs").read_text() == "5191\n"
    configured(store, token, setup="echo encore >> ../installs")
    tool.run({"command": "true"})
    assert (fake_runner.root / "installs").read_text() == "5191\nencore\n"
    configured(store, token, setup="")
    tool.run({"command": "true"})
    assert "installs" not in fake_runner.calls[-1]
    configured(store, token, setup=SETUP)
    tool.run({"command": "true"})
    assert (fake_runner.root / "installs").read_text() == "5191\nencore\n5191\n"


def test_tool_failure_cannot_run_compound_command_will_not_replay_and_can_be_repaired(owned, fake_runner):  # noqa: F811
    store, token, _ = owned
    configured(store, token, setup="echo start >> ../attempts\necho 'internal diagnostic' >&2\nexit 2")
    state = {"workspace_kind": "private"}
    tool = _shell(owned, state)
    for _ in range(2):
        result = tool.run({"command": "echo hello; touch ../wrong"})
        assert "setup" in result.lower() and "exit code 0" not in result
        assert "internal diagnostic" not in result + str(state) and not (fake_runner.root / "wrong").exists()
    assert (fake_runner.root / "attempts").read_text() == "start\n"
    configured(store, token, setup="true")
    assert "exit code 0" in tool.run({"command": "true"})


@pytest.mark.parametrize("kind,grant", [("private", False), ("shared", True), ("shared", False)])
def test_shared_or_missing_grant_never_uses_setup(owned, fake_runner, kind, grant):  # noqa: F811
    store, token, _ = owned
    configured(store, token, setup=SETUP, instructions=PREFERENCE)
    tool = _shell(owned, {"workspace_kind": kind}, grant)
    assert "exit code 0" in tool.run({"command": "true"})
    assert fake_runner.calls == ["true"] and PREFERENCE not in str(tool.schema)
    assert not (fake_runner.root / "installs").exists()


def test_revoking_setup_on_another_worker_blocks_stale_configuration(tmp_path):
    remote = stores.FakeSupabase()
    remote.users.add(USER.user_id)
    owner = "user:" + USER.user_id
    a, b = [stores.instance(remote, tmp_path, name) for name in ("a", "b")]
    pid = stores.make(a, owner=owner)
    configured(a, pid, setup=SETUP, instructions=PREFERENCE)
    assert project_shell.current(b, pid, owner).setup == SETUP
    assert b"internal setup text" not in b"".join(remote.objects.values())
    with b.lock(pid):
        configured(a, pid, setup="", instructions="")
        with pytest.raises(gitrepo.GitError, match="conflict"):
            project_shell.current(b, pid, owner)
    current = project_shell.current(b, pid, owner)
    assert not current.setup and not current.instructions


def test_subdirectory_setup_runs_at_repo_root_in_its_own_shell_and_keeps_caller_directory(tmp_path):
    start = tmp_path / "project"
    cwd = start / "lib" / "tests"
    cwd.mkdir(parents=True)
    (start / "main.py").write_text("print(1)")
    runtime = project_env.runtime({project_env.KEY: project_env.updated({}, ports=[5300], setup=SETUP + "\ncd ..")})
    shell = project_shell.command(runtime, 'test "$PORT" = "5300" && echo "$PWD"', directory="lib/tests")
    for _ in range(2):
        got = subprocess.run(["sh", "-c", shell], capture_output=True, timeout=5, cwd=cwd, text=True, check=True,
                             env={"PATH": os.environ["PATH"]})
        assert got.stdout.strip() == str(cwd) and not got.stderr
    assert (tmp_path / "installs").read_text() == "5300\n"
    assert not list(start.glob(".bird_setup*"))


def test_private_session_will_not_run_setup_with_an_engine_payload_already_staged(owned, fake_runner):  # noqa: F811
    store, token, _ = owned
    configured(store, token, setup=SETUP)
    fake_runner.root.mkdir()
    (fake_runner.root / engine.TURN_FILE).write_text("reserved")
    result = _shell(owned, {"workspace_kind": "private"}).run({"command": "echo hello"})
    assert "exit code 95" in result and "setup" in result
    assert not (fake_runner.root / "installs").exists()


def test_engine_setup_failure_prevents_staging_credentials_or_forking_a_task(owned):  # noqa: F811
    store, token, _ = owned
    configured(store, token, setup=SETUP)
    ws, rec, state = ws_with(owned, {"/v1/files": {"ok": True},
                                    "/v1/exec": {"ok": True, "exit_code": 95, "stderr": "Project setup failed"}},
                             environment_owner=OWNER)
    turn = engine.EngineTurn(ws, relay_url="https://test.invalid", token="reserved-credential",
                             turn_id="test", state={}, win=32000)
    with pytest.raises(WorkspaceError, match="setup"):
        turn.start("Request")
    assert [r for r, _ in rec.seen] == ["/v1/files", "/v1/exec"]
    assert rec.seen[0][1]["name"] != engine.TURN_FILE
    assert "reserved-credential" not in str(rec.seen) and "internal setup text" not in str(state)


def test_engine_setup_runs_before_upload_and_start(owned):  # noqa: F811
    store, token, _ = owned
    configured(store, token, setup=SETUP)
    ws, rec, state = ws_with(owned, {"/v1/files": {"ok": True},
                                    "/v1/exec": {"ok": True, "exit_code": 0, "stdout": "", "files": []},
                                    "/v1/bg": {"ok": True, "id": "b12345678"}}, environment_owner=OWNER)
    turn = engine.EngineTurn(ws, relay_url="https://test.invalid", token="reserved-credential",
                             turn_id="test", state={}, win=32000)
    turn.start("Request")
    assert [r for r, _ in rec.seen][:3] == ["/v1/files", "/v1/exec", "/v1/files"]
    assert rec.seen[2][1]["name"] == engine.TURN_FILE and rec.seen[-1][0] == "/v1/bg"
    assert "internal setup text" in rec.seen[1][1]["code"] and "internal setup text" not in str(state)


def test_engine_preferences_go_only_to_user_prompt_and_leave_system_and_grants_untouched(scenario):  # noqa: F811
    args, record, *_ = scenario
    args["projects"].meta = lambda _: {"name": "Sample", "owner": OWNER, project_env.KEY:
                                      project_env.updated({}, setup=SETUP, instructions=PREFERENCE)}
    run, _ = atelier_turn.drive(**args)
    assert run.answer == "Terminé."
    prompt = record.pop("prompt")
    assert PREFERENCE in prompt and args["prompt"] in prompt
    assert PREFERENCE not in json.dumps(record, ensure_ascii=False)
    assert "internal setup text" not in str(record) + prompt


def test_setup_diagnostic_is_actionable_without_transcript_or_retry(scenario):  # noqa: F811
    args, _, _, ws = scenario

    def fail(*a, **kw):
        raise WorkspaceError("setup", "private diagnostic")

    ws.start = fail
    run, _ = atelier_turn.drive(**args)
    assert "script d’installation" in run.answer and "private diagnostic" not in run.answer
    assert run.report["engine_failure"] == "setup"
    final = atelier_turn._finalize(run, [], None, None, {"base": None, "new": True}, "fr")
    assert final.answer == run.answer and not final.chips


def test_loop_preferences_survive_in_user_scope_without_becoming_tool_permissions(owned, tmp_path, monkeypatch):  # noqa: F811
    from birds.web import canvas_work
    from tests.test_work_new_project import Ctx, Req, agent_for, plan

    store, token, repo = owned
    configured(store, token, setup=SETUP, instructions=PREFERENCE)
    agent, ctx = agent_for(tmp_path, []), Ctx()

    def authorize(ctx, cfg, projects, token, state, extra):
        ctx.project_environment = (token, OWNER)
        state["workspace_kind"] = "private"
        return cfg

    ctx.project_runner = authorize
    monkeypatch.setattr(canvas_work, "_page_prompt", lambda *a, **kw: "")
    ask = "Crée un test."
    extra = {"ask_chars": len(ask), "token": token}
    loop, messages = canvas_work._start(agent, plan(), Req(), ctx, token=token, repo=repo, extra=extra,
                                       system=None, body=ask + "\n\nOverview", history=[], lg="fr")
    assert PREFERENCE in messages[-1]["content"] and messages[-1]["role"] == "user"
    assert messages[-1]["content"][:extra["ask_chars"]].endswith(ask)
    assert PREFERENCE not in str(messages[:-1]) + str(loop.tools["project_run"].schema)
    assert "internal setup text" not in str(messages)


def test_real_sync_allows_first_command_and_setup_even_on_an_empty_archive(tmp_path):
    import zipfile

    from birds.web.codegit_tools import SYNC

    with zipfile.ZipFile(tmp_path / "project.zip", "w"):
        pass
    runtime = project_env.runtime({project_env.KEY: project_env.updated({}, setup="echo ready > installed")})
    first = project_shell.command(runtime, "cat installed")
    run = subprocess.run(["sh", "-c", SYNC + " && cd project && " + first], capture_output=True, timeout=5,
                         cwd=tmp_path, env={"PATH": os.environ["PATH"]}, text=True, check=True)
    assert run.stdout == "ready\n" and run.stderr == ""


def test_parallel_launches_never_repeat_setup_or_start_a_command_before_setup_completes(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    cwd = tmp_path / "project"
    cwd.mkdir()
    setup = "echo start >> ../runs\nsleep 0.1\ntouch ready"
    runtime = project_env.runtime({project_env.KEY: project_env.updated({}, setup=setup)})
    shell = project_shell.command(runtime, "test -e ready || touch ../early")

    def launch(_):
        return subprocess.run(["sh", "-c", shell], capture_output=True, timeout=5, cwd=cwd,
                              env={"PATH": os.environ["PATH"]}).returncode

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(launch, range(2)))
    assert 0 in results and set(results) <= {0, 95} and launch(None) == 0
    assert (tmp_path / "runs").read_text() == "start\n" and not (tmp_path / "early").exists()
