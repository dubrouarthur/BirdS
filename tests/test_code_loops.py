"""The work loop's guards against work that turns in circles, and the mechanics taken from qwen-code v1.0.0-preview
on 11/12/2026 (birds/canvas/work.py, birds/web/codegit_tools.py; docs/measures/code-path-2026-12-11.md):

- two versions of one file written in turn (live: 51 project_edit on a portfolio), seen by the project's tree;
- runs that follow one another with no change of a file (live: 25 different ``node -e`` scripts);
- the error signature of ``node --test`` (two outputs that differ only by ``duration_ms``);
- exit status 1 of grep / diff / test is an answer; the files re-read after a compaction; the step budget told to
  the model and its one extension; omission placeholders refused; one retry of a malformed call;
- Bird Runner by default, with no confirmation card, and the person's « ask before each execution ».

A scripted model plays the 35B; nothing here needs a network."""

from __future__ import annotations

import json

import pytest

from birds.canvas import work as workmod
from birds.harness import extras, guard, runner
from birds.harness.agent import Agent, Hooks
from birds.harness.config import Config
from birds.web import canvas_work, codegit_tools, codegit_web, settings

SECRET = b"s" * 32
RUNNER = {"runner_url": "https://runner.example", "runner_token": "t" * 30}
PAGE = "<h1>Portfolio</h1>\n<nav class=\"menu\">\n  <a href=\"#a\">A</a>\n</nav>\n<script src=\"js/app.js\" defer></script>\n"


@pytest.fixture(autouse=True)
def _no_background(monkeypatch):
    monkeypatch.setattr(runner, "background_offered", lambda cfg, client=None: None)
    monkeypatch.delenv("BIRD_WORK_READ_FIRST", raising=False)
    monkeypatch.delenv("BIRD_RUNNER_ASK", raising=False)


@pytest.fixture
def project(tmp_path):
    store = codegit_web.Store(tmp_path / "p", SECRET)
    token, repo = store.new("Démo", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode(), "js/app.js": b"let speed = 200;\nfunction go() {\n  return speed;\n}\n",
                 "css/style.css": b".menu { display: flex; }\n"}, "Importe")  # fmt: skip
    return store, token, repo


def call(name: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


class Tok:
    def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        return json.dumps(msgs, ensure_ascii=False, default=str) + json.dumps(tools or [])[:200]


class Model:
    def __init__(self, texts):
        self.texts, self.seen = list(texts), []

    def generate(self, prompt, max_tokens, stop=None, **kw):
        self.seen.append(str(prompt))
        item = self.texts.pop(0) if self.texts else "Fini."
        if callable(item):
            item = item(str(prompt))
        text, finish = item if isinstance(item, tuple) else (item, "stop")
        return {"text": text, "completion_tokens": max(1, len(text) // 3), "prompt_tokens": len(prompt) // 3,
                "finish_reason": finish}  # fmt: skip


def loop_for(store, token, texts, tmp_path, *, policy=None, window: int = 0, confirm=None, extra=None, cfg_kw=None):
    cfg = Config(workspace=tmp_path, audit_file=None, context_tokens=window, max_tokens=1024, max_calls_per_step=6,
                 max_result_chars=24000, **(cfg_kw or {}))  # fmt: skip
    st: dict = {}
    live: dict = {}
    tools = codegit_tools.work_tools(store, token, lang="fr", cfg=cfg, state=st, live=live)
    repo = store.open(token)
    st["seen"].update({p: sha for p, (_, sha) in repo.read_tree(repo.commit_of(repo.ref()).tree).items()})
    llm = Model(texts)
    agent = Agent(llm, Tok(), cfg, confirm=confirm or (lambda tool, args: True), hooks=Hooks(), extras=tools)
    loop = workmod.Loop(agent, {t.name: t for t in tools}, policy or workmod.WorkPolicy(no_progress=99, end_gates=0),
                        "fr", False, st, {"token": token, **(extra or {})}, live,
                        head=lambda: store.open(token).ref())  # fmt: skip
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Corrige le menu sur téléphone."}]
    return loop, msgs, llm


def results(run) -> list[str]:
    return [str(m["content"]) for m in run.messages if m["role"] == "tool"]


def fake_runs(monkeypatch, reply=None):
    ran = []
    monkeypatch.setattr(runner, "put_file", lambda *a, **k: None)

    def execute(cfg, code, **k):
        ran.append(code)
        return dict((reply(code) if reply else None) or {"exit_code": 0, "stdout": "ok"})

    monkeypatch.setattr(runner, "execute", execute)
    return ran


# ------------------------------------------------------------------ A / B / A / B, seen by the project's tree


def test_the_live_alternation_between_two_versions_of_one_file_ends_after_a_few_edits(project, tmp_path):
    """The transcript of 11/12/2026 (project_create_eval, portfolio, pass 1): 51 project_edit that put a rule in
    css/style.css and took it out again, each one a new version, until the turn's write cap. The model did not send
    the very same call each time (another quote, another commit message): the guard by the call's arguments
    (REDO_AT) does not see those; the project's tree does."""
    store, token, _ = project
    texts = []
    for i in range(25):  # 50 edits, as live: never twice the same arguments
        texts.append(call("project_edit", path="css/style.css", message=f"Menu en colonne ({i})",
                          edits=[{"old": "display: flex; }", "new": "display: flex; flex-direction: column; }"}]))  # fmt: skip
        texts.append(call("project_edit", path="css/style.css", message=f"Menu en ligne ({i})",
                          edits=[{"old": " flex-direction: column;", "new": ""}]))  # fmt: skip
    loop, msgs, llm = loop_for(store, token, [*texts, "Bloqué."], tmp_path)
    run = loop.run(msgs)
    got = results(run)
    edits = [s for s in run.steps if s.tool == "project_edit"]
    # start (1), then back at the start after edits 2, 4, 6, 8: its 3rd visit is named, the 4th gets a stop, the 5th
    # ends the turn: 8 edits where the live turn made 51
    assert len(edits) == 8 and run.stop_reason == "no_progress"
    assert "exactly as it was 2 times before" in got[3] and "undo each other" in got[3]
    assert "STOP" in got[5] and "STOP" in got[6]
    assert run.report["work"]["flips"] >= 4 and len(llm.seen) < 12
    assert not any("flex-direction" in t for t in [store.open(token).files_at()["css/style.css"].decode()])


def test_an_undo_or_a_change_made_once_is_never_an_alternation(project, tmp_path):
    store, token, _ = project
    texts = [call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "250"}], message="Ralentit"),
             call("project_undo", to="turn"),  # back at the start once: its second visit, nothing to say
             call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "300"}], message="Ralentit plus"),
             *[call("project_write", path=f"js/m{i}.js", content=f"const v = {i};\n", message=f"Ajoute m{i}")
               for i in range(5)], "Fait."]  # fmt: skip
    loop, msgs, _ = loop_for(store, token, texts, tmp_path)
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and run.report["work"]["flips"] == 0
    assert not any("undo each other" in r or "STOP" in r for r in results(run))


# ------------------------------------------------------------------ runs with no change in between


PROBE = r"printf '%s\n' 'a' > /tmp/x && cat /tmp/x"


def test_a_failed_game_edit_and_a_temporary_probe_lead_to_a_real_rewrite(
    project, tmp_path, monkeypatch,
):
    from birds.canvas import exactedit

    store, token, repo = project
    ran = fake_runs(monkeypatch, lambda _: {"exit_code": 0, "stdout": "a\n"})
    attempted = []
    apply = exactedit.apply

    def observe(text, edits):
        attempted.append(edits)
        return apply(text, edits)

    monkeypatch.setattr(exactedit, "apply", observe)
    miss = call("project_edit", path="index.html", edits=[{"old": "camera.z = 5", "new": "camera.z = 7"}],
                message="Recule la caméra")
    probe = call("project_run", command=PROBE)
    page = '<!doctype html><title>Poursuite</title><canvas></canvas><script src="js/app.js"></script>\n'
    rewrite = call("project_write", path="index.html", content=page, message="Restaure la page du jeu")
    loop, msgs, _ = loop_for(store, token, [miss, miss, probe, probe + "\n" + rewrite, "Fait."], tmp_path,
                             cfg_kw=RUNNER, policy=workmod.WorkPolicy())
    run = loop.run(msgs)
    got = results(run)
    assert len(attempted) == 1 and "edit_failed" in got[0] and "edit_failed" in got[1]
    assert "project_write" in got[1] and "not applied again" in got[1]
    assert len(ran) == 1 and loop.policy.ran == 1 and run.report["work"]["runs_refused"] == 1
    assert "exit code 0" in got[2] and "not run again" in got[3] and "project_write" in got[3]
    assert "Saved as version" in got[4] and run.stop_reason == "answer"
    assert repo.files_at()["index.html"] == page.encode() and len(repo.log()) == 2


def test_an_identical_write_is_not_progress_and_is_valid_after_a_real_change(project, tmp_path):
    store, token, repo = project
    same = call("project_write", path="index.html", content=PAGE, message="Rétablit la page")
    edit = call("project_edit", path="index.html", edits=[{"old": "Portfolio", "new": "Jeu"}], message="Titre")
    loop, msgs, _ = loop_for(store, token, [same, same, edit, same, "Fait."], tmp_path)
    run = loop.run(msgs)
    got = results(run)
    assert "already has exactly this content" in got[0] and "not applied again" in got[1]
    assert "Saved as version" in got[2] and "Saved as version" in got[3]
    assert loop.policy.wrote == 3 and len(repo.log()) == 3 and repo.files_at()["index.html"] == PAGE.encode()


@pytest.mark.parametrize("command", [
    "node --test", "printf '%s' ok >> /tmp/x", "printf '%s' ok > /tmp/x && cat /tmp/y",
    "printf '%s' ok > /tmp/x && node --test", 'printf "%s" "$RANDOM" > /tmp/x',
])
def test_repeated_commands_that_may_give_new_results_still_run(project, tmp_path, monkeypatch, command):
    store, token, _ = project
    ran = fake_runs(monkeypatch)
    action = call("project_run", command=command)
    loop, msgs, _ = loop_for(store, token, [action, action, "Fait."], tmp_path, cfg_kw=RUNNER)
    run = loop.run(msgs)
    assert len(ran) == 2 and run.report["work"]["runs_refused"] == 0


def test_a_failed_probe_can_be_retried_without_hiding_its_failure(project, tmp_path, monkeypatch):
    store, token, _ = project
    responses = iter([{"exit_code": 2, "stderr": "write failed"}, {"exit_code": 0, "stdout": "a\n"}])
    ran = fake_runs(monkeypatch, lambda _: next(responses))
    probe = call("project_run", command=PROBE)
    loop, msgs, _ = loop_for(store, token, [probe, probe, "Fait."], tmp_path, cfg_kw=RUNNER)
    got = results(loop.run(msgs))
    assert len(ran) == 2 and "write failed" in got[0] and "exit code 0" in got[1]


def test_runs_with_no_change_in_between_get_a_directive_then_are_refused(project, tmp_path, monkeypatch):
    """Live 11/12/2026 (portfolio, pass 2): 25 different ``node -e`` scripts in a row, no edit between them."""
    store, token, _ = project
    ran = fake_runs(monkeypatch)
    looks = [call("project_run", command=f"node -e \"console.log({i})\"") for i in range(12)]
    edit = call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "250"}], message="Ralentit")
    loop, msgs, _ = loop_for(store, token, [*looks, edit, call("project_run", command="node --test"), "Fini."],
                             tmp_path, cfg_kw=RUNNER)  # fmt: skip
    run = loop.run(msgs)
    got = results(run)
    assert all("since your last change" not in r for r in got[:4])
    assert "5 commands or page checks ran since your last change" in got[4] and "project_edit" in got[4]
    assert all(r.startswith("Error: not run. 8 commands") for r in got[8:12])  # refused: they cost no run
    assert len(ran) == 9 and "[exit code 0]" in got[13]  # 8 looks, then the run that follows the edit
    assert run.report["work"]["runs_refused"] == 4 and loop.policy.ran == 9


def test_the_end_gates_own_run_is_not_counted_as_a_look(project, tmp_path, monkeypatch):
    store, token, _ = project
    fake_runs(monkeypatch)
    texts = [call("project_run", command="node --test"),
             call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "250"}], message="Ralentit"), "Fini."]
    loop, msgs, _ = loop_for(store, token, texts, tmp_path, cfg_kw=RUNNER,
                             policy=workmod.WorkPolicy(no_progress=99, runs_idle=(1, 1)))  # fmt: skip
    run = loop.run(msgs)
    gate = [s for s in run.steps if s.info.get("gate")]
    assert run.stop_reason == "answer" and len(gate) == 1 and not gate[0].error  # the harness ran the tests again


# ------------------------------------------------------------------ the error's signature; exit status 1


def test_two_node_test_outputs_that_differ_by_their_durations_are_the_same_error():
    a = ("not ok 1 - moves a card\n  ---\n  duration_ms: 1.482\n  failureType: 'testCodeFailure'\n  ...\n"
         "# tests 7\n# pass 6\n# fail 1\n# duration_ms 61.7")  # fmt: skip
    b = a.replace("1.482", "0.911").replace("61.7", "118.25")
    assert workmod.error_signature(a, "node --test") == workmod.error_signature(b, "node --test")
    assert workmod.error_signature(a, "node --test") != workmod.error_signature(a.replace("fail 1", "fail 2"), "node --test")
    assert workmod.error_signature(a, "node --test") != workmod.error_signature(a.replace("moves a card", "adds"), "node --test")


def test_the_same_failing_test_three_times_ends_the_turn_whatever_its_durations(project, tmp_path, monkeypatch):
    store, token, _ = project
    n = [0]

    def reply(code):
        n[0] += 1
        return {"exit_code": 1, "stdout": f"not ok 1 - adds\n# fail 1\n# duration_ms {n[0] * 13.37}", "stderr": ""}

    fake_runs(monkeypatch, reply)
    texts = []
    for i in range(4):
        texts += [call("project_run", command="node --test"),
                  call("project_edit", path="js/app.js", edits=[{"old": f"{200 + i}", "new": f"{201 + i}"}], message=f"Essai {i}")]
    loop, msgs, _ = loop_for(store, token, texts, tmp_path, cfg_kw=RUNNER)
    run = loop.run(msgs)
    assert run.stop_reason == "stuck" and n[0] == 3


def test_exit_status_1_of_a_search_is_an_answer_not_a_failed_run(project, tmp_path, monkeypatch):
    assert workmod.exit_one_answer("grep -n \"a|b\" index.html") == "no match"
    assert workmod.exit_one_answer("git diff --quiet a b") == "the files differ"
    assert workmod.exit_one_answer("test -f dist/app.js") == "the condition is false"
    for cmd in ("grep x f | wc -l", "grep x f && echo oui", "node --test", "npm test", "pytest -q", ""):
        assert workmod.exit_one_answer(cmd) is None, cmd
    store, token, _ = project

    def reply(code):
        if "grep -c" in code:
            return {"exit_code": 2, "stdout": "", "stderr": "grep: nope: No such file"}
        return {"exit_code": 1, "stdout": "", "stderr": ""}

    ran = fake_runs(monkeypatch, reply)
    texts = [call("project_run", command="grep -n localStorage js/app.js"), "Le fichier n'utilise pas localStorage."]
    loop, msgs, _ = loop_for(store, token, texts, tmp_path, cfg_kw=RUNNER, policy=workmod.WorkPolicy(no_progress=99))
    run = loop.run(msgs)
    got = results(run)
    assert "[exit code 1: no match (an answer, not an error)]" in got[0] and "The command failed" not in got[0]
    assert loop.project["last_run"]["ok"] is True and loop.project["last_run"]["answer"] == "no match"
    # the end gate neither runs the search again nor sends « the last command failed »
    assert run.stop_reason == "answer" and len(ran) == 1 and run.report["work"]["gates"] == 0
    # exit status 2 stays an error
    loop, msgs, _ = loop_for(store, token, [call("project_run", command="grep -c x nope"), "Vu.", "Vu."], tmp_path,
                             cfg_kw=RUNNER, policy=workmod.WorkPolicy(no_progress=99))  # fmt: skip
    run = loop.run(msgs)
    assert "The command failed" in results(run)[0] and loop.project["last_run"]["ok"] is False


# ------------------------------------------------------------------ after a compaction: the live state


def test_after_a_handoff_the_files_changed_last_are_read_again_from_the_store(project, tmp_path):
    store, token, _ = project
    big = "".join(f"const value_{i} = compute({i}, 'padding padding padding padding');\n" for i in range(160))
    repo = store.open(token)
    repo.commit({**repo.files_at(), "js/data.js": big.encode()}, "Données")
    window = 8000  # a 32k window with everything four times smaller
    work = []
    for i in range(30):  # page after page of a big file read, files written: the old steps must go
        work.append(call("project_read", path="js/data.js", from_line=1 + 5 * (i // 2), to_line=110 + 5 * (i // 2))
                    if i % 2 == 0 else
                    call("project_write", path=f"js/part{i}.js", content=f"// part {i}\n" + "let v = 1;\n" * 60,
                         message=f"Ajoute la partie {i}"))  # fmt: skip
    script = iter([*work, "Fait."])
    summary = ("1. Décisions : un fichier par partie.\n2. Fichiers : js/part1.js… écrits.\n"
               "3. Reste : vérifier la page, rien d'autre à faire ensuite.")  # fmt: skip

    def reply(prompt: str):
        return summary if "résumé de passation" in prompt[-3000:] else next(script)

    loop, msgs, llm = loop_for(store, token, [reply] * 80, tmp_path, window=window)
    loop.agent.cfg.max_tokens = 2000
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and run.report["work"]["compactions"] >= 1
    restored = [str(m["content"]) for m in run.messages if "relus à l'instant" in str(m.get("content"))]
    assert restored, "no file was read again after the handoff"
    note = restored[-1]
    assert workmod.HARNESS_OPEN in note and "js/part" in note and "// part" in note
    assert "let v = 1;" in note
    # at most RESTORE_FILES files, each within its share of the window; data, never an instruction
    assert 1 <= sum(1 for i in range(30) if f"js/part{i}.js:\n" in note) <= workmod.RESTORE_FILES
    assert guard.UNTRUSTED_NOTE["fr"] in note


def test_a_file_too_large_secret_or_gone_is_not_restored(project):
    store, token, repo = project
    st: dict = {}
    live: dict = {}
    codegit_tools.work_tools(store, token, lang="fr", state=st, live=live)
    assert "let speed = 200;" in live["reread"]("js/app.js", 4000)
    assert st["seen"]["js/app.js"]  # counts as read: the next edit needs no project_read
    assert live["reread"]("js/app.js", 10) is None and live["reread"]("nope.js", 4000) is None
    repo.commit({**{k: v for k, v in repo.files_at().items()}, ".env": b"KEY=abcdefgh\n"}, "Secret")
    assert live["reread"](".env", 4000) is None


# ------------------------------------------------------------------ the step budget, told


def steps_script(n: int) -> list[str]:
    return [call("project_write", path=f"js/s{i}.js", content=f"const s = {i};\n", message=f"Ajoute s{i}")
            for i in range(n)]  # fmt: skip


def test_the_model_is_told_its_steps_at_half_and_near_the_end_and_gets_one_extension(project, tmp_path):
    store, token, _ = project
    pol = workmod.WorkPolicy(max_steps=16, extend_steps=4, no_progress=99, end_gates=0)
    loop, msgs, llm = loop_for(store, token, steps_script(40), tmp_path, policy=pol)
    run = loop.run(msgs)
    notes = [str(m["content"]) for m in run.messages if m["role"] == "user" and "étapes" in str(m.get("content"))]
    assert any("Il te reste 8 étapes" in n for n in notes) and any("Il te reste 3 étapes" in n for n in notes)
    granted = [n for n in notes if "4 étapes de plus" in n]
    assert len(granted) == 1 and all(workmod.HARNESS_OPEN in n for n in notes)
    work = run.report["work"]
    assert run.stop_reason == "budget" and work["extended"] is True and work["steps"] == 20 and work["max_steps"] == 20
    # not at every step: half, three left, the extension, three left again
    assert len(notes) <= 4


def test_no_extension_for_work_that_stopped_changing_files(project, tmp_path):
    store, token, _ = project
    pol = workmod.WorkPolicy(max_steps=10, extend_steps=4, no_progress=99, end_gates=0, same_result=99)
    reads = [call("project_read", path="js/app.js", from_line=1, to_line=i + 1) for i in range(30)]
    loop, msgs, _ = loop_for(store, token, reads, tmp_path, policy=pol)
    run = loop.run(msgs)
    assert run.stop_reason == "budget" and run.report["work"]["extended"] is False and run.report["work"]["steps"] == 10
    assert workmod.WorkPolicy.load(pol.dump()) == pol  # the extension and the thresholds travel in the state


# ------------------------------------------------------------------ omission placeholders


@pytest.mark.parametrize("line", [
    "// rest of code ...", "<!-- unchanged -->", "# … reste du code inchangé …", "// ... existing code ...",
    "/* rest of styles unchanged */", "{/* ...rest of component... */}", "    // ... (le reste du script est inchangé)",
    "(unchanged code ...)", "<!-- ... rest of the page ... -->",
])  # fmt: skip
def test_an_omission_placeholder_is_found(line):
    assert codegit_tools.omission(f"function a() {{}}\n{line}\n")[0] == 2


@pytest.mark.parametrize("line", [
    "// rest of the game loop", "<!-- header -->", "// existing users are kept", "const rest = items.slice(1);",
    "/* ... */", "// …", "// TODO: later", "* Rest of the docs...", "console.log('unchanged');", "...args",
])  # fmt: skip
def test_real_code_and_real_comments_are_not_placeholders(line):
    assert codegit_tools.omission(f"function a() {{}}\n{line}\n") is None


def test_a_write_or_an_edit_holding_a_placeholder_is_refused_with_what_to_do(project, tmp_path):
    store, token, _ = project
    lazy = "let speed = 250;\n// ... rest of the code unchanged ...\n"
    texts = [call("project_write", path="js/app.js", content=lazy, message="Ralentit"),
             call("project_edit", path="index.html", message="Titre",
                  edits=[{"old": PAGE.split("\n")[1], "new": "<!-- unchanged -->"}]),
             call("project_write", path="docs/guide.md", content="Écrivez `// rest of code ...` jamais.\n// rest of code ...\n",
                  message="Guide"),
             call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "250"}], message="Ralentit"), "Fait."]  # fmt: skip
    loop, msgs, _ = loop_for(store, token, texts, tmp_path)
    run = loop.run(msgs)
    got = results(run)
    for r in got[:3]:
        assert "placeholder instead of real content" in r and "Nothing was saved" in r and "project_edit" in r
    assert "Saved as version" in got[3]
    files = store.open(token).files_at()
    assert files["js/app.js"] == b"let speed = 250;\nfunction go() {\n  return speed;\n}\n" and "docs/guide.md" not in files
    # a file that already holds such a line (a guide that shows one) stays writable
    repo = store.open(token)
    repo.commit({**files, "notes.md": b"Exemple :\n// rest of code ...\n"}, "Notes")
    st: dict = {}
    tools = {t.name: t for t in codegit_tools.work_tools(store, token, lang="fr", state=st)}
    tools["project_read"].run({"path": "notes.md"})
    assert "Saved as version" in tools["project_write"].run(
        {"path": "notes.md", "content": "Exemple, encore :\n// rest of code ...\n", "message": "Notes"})


# ------------------------------------------------------------------ a malformed call: one retry


def test_a_call_nothing_could_read_gets_one_retry_and_is_never_shown_as_the_answer(project, tmp_path):
    store, token, _ = project
    broken = "Je corrige.\n<tool_call>\n<function=project_edit\n<parameter=path>js/app.js"
    good = call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "250"}], message="Ralentit")
    loop, msgs, llm = loop_for(store, token, [broken, good, "Fait."], tmp_path)
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and run.answer == "Fait." and run.report["work"]["malformed_calls"] == 1
    assert "mal formé" in llm.seen[1] and b"250" in store.open(token).files_at()["js/app.js"]
    # twice in a row: one retry only, and the broken call's text is dropped from what the person reads
    loop, msgs, llm = loop_for(store, token, [broken, broken, "x"], tmp_path)
    run = loop.run(msgs)
    assert len(llm.seen) == 2 and run.answer == "Je corrige." and "<function" not in run.answer


# ------------------------------------------------------------------ Bird Runner by default, no question


def test_a_run_in_bird_runner_does_not_ask_by_default_and_asks_when_the_person_chose_so(project, tmp_path, monkeypatch):
    store, token, _ = project
    ran = fake_runs(monkeypatch)
    asked = []

    def confirm(tool, args):
        asked.append(args.get("command"))
        return guard.PAUSE

    texts = [call("project_run", command="node --test"), call("project_run", command="node -e \"1\""), "Vérifié."]
    loop, msgs, _ = loop_for(store, token, list(texts), tmp_path, cfg_kw=RUNNER, confirm=confirm)
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and len(ran) == 2 and asked == []  # no card
    # the person's preference « ask before each execution »: the card comes back
    loop, msgs, _ = loop_for(store, token, list(texts), tmp_path, cfg_kw=RUNNER, confirm=confirm,
                             policy=workmod.WorkPolicy(no_progress=99, end_gates=0, ask_runs=True))  # fmt: skip
    run = loop.run(msgs)
    assert run.stop_reason == "confirm" and asked == ["node --test"] and len(ran) == 2


def test_an_install_and_a_run_after_injected_instructions_still_ask(project, tmp_path, monkeypatch):
    store, token, _ = project
    ran = fake_runs(monkeypatch)
    asked = []

    def confirm(tool, args):
        asked.append(args.get("command"))
        return guard.PAUSE

    loop, msgs, _ = loop_for(store, token, [call("project_run", command="npm install left-pad"), "x"], tmp_path,
                             cfg_kw=RUNNER, confirm=confirm)  # fmt: skip
    assert loop.run(msgs).stop_reason == "confirm" and asked == ["npm install left-pad"] and not ran
    asked.clear()
    pol = workmod.WorkPolicy(no_progress=99, end_gates=0, tainted=True)  # a file or a result looked like orders
    loop, msgs, _ = loop_for(store, token, [call("project_run", command="node --test"), "x"], tmp_path,
                             cfg_kw=RUNNER, confirm=confirm, policy=pol)  # fmt: skip
    assert loop.run(msgs).stop_reason == "confirm" and asked == ["node --test"] and not ran


def test_the_preference_is_read_from_the_request_then_the_turns_config_then_the_deployment(monkeypatch):
    class Req:
        runner_ask = None

    class Cfg:
        pass

    assert canvas_work.asks_runs(Req(), Cfg()) is False  # default: Bird Runner, no question
    monkeypatch.setenv("BIRD_RUNNER_ASK", "1")
    assert canvas_work.asks_runs(Req(), Cfg()) is True and settings.Settings.from_env({"BIRD_RUNNER_ASK": "1"}).runner_ask
    assert settings.Settings.from_env({}).runner_ask is False
    req = Req()
    req.runner_ask = False  # the person's own choice wins over the deployment's default, both ways
    assert canvas_work.asks_runs(req, Cfg()) is False
    monkeypatch.delenv("BIRD_RUNNER_ASK")
    req.runner_ask = True
    assert canvas_work.asks_runs(req, Cfg()) is True
    req.runner_ask = "yes"  # not a boolean: ignored
    cfg = Cfg()
    cfg.runner_ask = True
    assert canvas_work.asks_runs(req, cfg) is True and canvas_work.asks_runs(req, Cfg()) is False


def test_outside_the_loop_the_projects_run_tool_follows_the_same_rule(project, tmp_path):
    store, token, _ = project
    cfg = Config(workspace=tmp_path, audit_file=None, **RUNNER)
    tools = {t.name: t for t in codegit_tools.tools(store, token, lang="fr", cfg=cfg)}
    run = tools["project_run"]
    assert run.sandboxed and not extras.needs_confirm(run, False, {"command": "node --test"})
    assert extras.needs_confirm(run, False, {"command": "node --test"}, ask_runs=True)  # the person's choice
    assert extras.needs_confirm(run, False, {"command": "pip install x"})  # reaches a registry
    assert extras.needs_confirm(run, True, {"command": "node --test"})  # after content that looked like orders
    # every other guard is where it was: a connector's write asks, a read does not
    write = extras.ExtraTool("create_note", {}, lambda a: "", read_only=False, origin="mcp:Carnet")
    read = extras.ExtraTool("list_notes", {}, lambda a: "", read_only=True, origin="mcp:Carnet")
    assert extras.needs_confirm(write, False, {}) and extras.needs_confirm(write, False, {}, ask_runs=False)
    assert not extras.needs_confirm(read, False, {}) and extras.needs_confirm(read, True, {})


def test_run_python_asks_only_when_tainted_or_when_the_person_chose_to_be_asked(tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None)
    asked = []

    def confirm(tool, args):
        asked.append(tool)
        return True

    kw = {"side_effects": 0, "cfg": cfg, "confirm": confirm, "user_text": "calcule"}
    assert guard.gate("run_python", {"code": "print(1)"}, tainted=False, **kw) == "allow" and not asked
    assert guard.gate("run_python", {"code": "print(1)"}, tainted=True, **kw) == "confirmed" and asked == ["run_python"]

    class Asking:
        max_side_effects = cfg.max_side_effects
        runner_ask = True

    kw["cfg"] = Asking()
    assert guard.gate("run_command", {"command": "ls"}, tainted=False, **kw) == "confirmed"
    assert guard.gate("make_document", {"title": "x"}, tainted=False, **kw) == "allow"  # only the runner's tools


def test_the_chat_body_s_runner_ask_reaches_the_turn_s_config_both_ways(tmp_path, monkeypatch):
    """/api/chat body → ChatRequest → the turn's Config: what the work loop's policy, extras.needs_confirm and
    guard.gate read. Absent or malformed: the deployment's default decides."""
    from types import SimpleNamespace

    from birds.web import server
    from birds.web.backends import ChatRequest, HarnessBackend

    msg = {"messages": [{"role": "user", "content": "x"}]}
    assert server.ChatBody(**msg).runner_ask is None
    assert server.ChatBody(**msg, runner_ask=True).runner_ask is True
    assert server.ChatBody(**msg, runner_ask=False, run_ask=False).runner_ask is False  # the alias is ignored
    assert server.ChatBody(**msg, runner_ask="yes").runner_ask is None
    assert server.ChatBody(**msg, runner_ask=1).runner_ask is None

    monkeypatch.delenv("BIRD_RUNNER_ASK", raising=False)
    class Llm:
        def generate(self, prompt, max_tokens, stop, **kw):
            return {"text": "ok", "prompt_tokens": 1, "completion_tokens": 1}

    backend = HarnessBackend(Llm(), None, model="bird-test", config=dict(RUNNER))
    ctx = SimpleNamespace(seconds_left=lambda: 60.0, max_inline_file_bytes=1000)

    def cfg_of(**kw):
        return backend._config(tmp_path, ChatRequest([{"role": "user", "content": "x"}], **kw), ctx)

    assert cfg_of().runner_ask is False and cfg_of(runner_ask=False).runner_ask is False
    asking = cfg_of(runner_ask=True)
    assert asking.runner_ask is True and workmod.WorkPolicy.for_cfg(asking, "fr").ask_runs is True
    assert workmod.WorkPolicy.for_cfg(cfg_of(), "fr").ask_runs is False
    asked = []
    kw = {"tainted": False, "side_effects": 0, "confirm": lambda t, a: asked.append(t) or True, "user_text": "x"}
    assert guard.gate("run_command", {"command": "ls"}, cfg=asking, **kw) == "confirmed" and asked == ["run_command"]
    assert guard.gate("run_command", {"command": "ls"}, cfg=cfg_of(), **kw) == "allow" and len(asked) == 1
    monkeypatch.setenv("BIRD_RUNNER_ASK", "1")  # the deployment asks; the person's « do not ask » still wins
    assert cfg_of().runner_ask is True and cfg_of(runner_ask=False).runner_ask is False


def test_a_web_page_written_as_a_file_opens_in_the_canvas():
    """Live 11/12/2026 (« fais le site de ce restaurant à partir de ce document »): read_file then write_file
    index.html gave a download card and nothing to look at. The page opens in the canvas; a text file stays a file."""
    from types import SimpleNamespace

    from birds.web import canvas_web

    page = "<!DOCTYPE html>\n<html lang=\"fr\">\n<head><title>Le Figuier</title></head>\n<body>\n" + "<p>x</p>\n" * 14 + "</body></html>"

    def run_of(*writes, answer="Le site est prêt."):
        steps = [SimpleNamespace(tool="write_file", arguments={"name": n, "content": c}, error=None) for n, c in writes]
        return SimpleNamespace(steps=steps, answer=answer, canvas=None, files=[], chips=[])

    run = run_of(("style.css", "body{margin:0}"), ("index.html", page))
    canvas_web.adopt_files(run, None, "fr")
    assert run.canvas and run.canvas["adopted"] and run.canvas["doc"]["kind"] == "code"
    assert run.canvas["doc"]["title"] == "Le Figuier" and run.canvas["doc"]["code"]["entry"] == "index.html"
    assert sorted(run.canvas["files"]) == ["index.html", "style.css"] and run.answer == "Le site est prêt."
    ref = canvas_web.ref(run)
    assert ref["open"] is True and ref["kind"] == "code" and sorted(ref["files"]) == ["index.html", "style.css"]
    for writes in ([("notes.md", "# x\n" * 30)], [("data.json", "{}")], [("index.html", "<p>court</p>")]):
        run = run_of(*writes)
        canvas_web.adopt_files(run, None, "fr")
        assert run.canvas is None
    failed = run_of(("index.html", page))
    failed.steps[0].error = "refused"
    canvas_web.adopt_files(failed, None, "fr")
    assert failed.canvas is None


def test_a_file_read_in_parts_keeps_every_part_until_it_is_shown_again_or_changed(project, tmp_path):
    """Live 11/12/2026 (3D game): a 190-line file read in three parts lost each part when the next arrived, and the
    model read the three parts three times over. A part leaves the context only when shown again, or on a change."""
    store, token, _ = project
    texts = [call("project_read", path="js/app.js", from_line=1, to_line=2),
             call("project_read", path="js/app.js", from_line=3, to_line=4),
             call("project_read", path="js/app.js", from_line=1, to_line=2),
             call("project_edit", path="js/app.js", edits=[{"old": "speed = 200", "new": "speed = 250"}], message="Vitesse"),
             "fini"]  # fmt: skip
    loop, msgs, _ = loop_for(store, token, texts[:2] + ["fini"], tmp_path)
    got = results(loop.run(msgs))
    assert "let speed" in got[0] and "return speed" in got[1]  # both parts still there
    loop, msgs, _ = loop_for(store, token, texts[:3] + ["fini"], tmp_path)
    got = results(loop.run(msgs))
    assert got[0].startswith("[superseded") and "return speed" in got[1] and "let speed" in got[2]
    loop, msgs, _ = loop_for(store, token, texts, tmp_path)
    got = results(loop.run(msgs))
    assert all(g.startswith("[superseded") for g in got[:3]) and "250" not in got[0]


# ------------------------------------------------------------------ the model's own checks are not a proof

GAME = "<!doctype html><title>Jeu</title><button>Jouer</button><canvas></canvas><script>let over = false;</script>\n"
PLAYS = {"name": "Le jeu tourne seul", "steps": [{"do": "click", "target": "Jouer"}, {"do": "wait", "ms": 1500}],
         "expect": {"moving": True}}
DIES = {"name": "Fin de partie", "steps": [{"do": "click", "target": "Jouer"}, {"do": "wait", "ms": 1500}],
        "expect": {"text": "Partie terminée"}}


def checker(tmp_path, monkeypatch, outcomes):
    """``check_page`` of a one-page project, the browser and the runner scripted: ``outcomes`` gives, call after
    call, whether each played check passes."""
    from types import SimpleNamespace

    from birds.canvas import acceptance, pagecheck

    store = codegit_web.Store(tmp_path / "g", SECRET)
    monkeypatch.setattr(codegit_web, "STORE", store)
    token, repo = store.new("Jeu", {"kind": "bird"})
    repo.commit({"index.html": GAME.encode()}, "Jeu")
    page = pagecheck.PageCheck(status="checked", rendered=True, overflow={360: 0, 1280: 0}, clicks_tried=1)
    monkeypatch.setattr(pagecheck, "check", lambda *a, **k: page)
    monkeypatch.setattr(acceptance, "offered", lambda cfg, client=None: (True, ""))
    played, script = [], list(outcomes)

    def run(cfg, doc, frame, checks, **kw):
        played.append(checks)
        return acceptance.Result(status="ran", outcomes=tuple(
            acceptance.Outcome(name=c["name"], passed=ok, ran=True, why="" if ok else "the text « Partie terminée » is not on the page")
            for c, ok in zip(checks, script.pop(0), strict=True)))  # fmt: skip

    monkeypatch.setattr(acceptance, "run", run)
    st: dict = {}
    agent = SimpleNamespace(cfg=Config(workspace=tmp_path, audit_file=None, **RUNNER), llm=None, images=False)
    monkeypatch.setattr("birds.web.canvas_web.page_sees", lambda agent: False)
    tool = canvas_work.check_tool(agent, token, "fr", None, st, "fais un jeu")
    return tool, st, repo, played


def test_project_browser_report_keeps_missing_widths_and_unconfirmed_clicks_out_of_success(tmp_path, monkeypatch):
    from birds.canvas import pagecheck

    tool, st, _, _ = checker(tmp_path, monkeypatch, [[True], [True]])
    partial = pagecheck.PageCheck("checked", rendered=True, overflow={360: 0}, clicks_tried=3)
    monkeypatch.setattr(pagecheck, "check", lambda *a, **k: partial)
    report = tool.run({"checks": [PLAYS]})
    assert "Incomplete check" in report and "no complete browser measurement at 1280 px" in report
    assert "Problems to fix" not in report and "clicked without error" not in report
    assert not st["last_page"]["ok"] and not st["last_page"]["browser_ok"]
    passed = pagecheck.PageCheck("checked", rendered=True, overflow={360: 0, 1280: 0}, clicks_tried=3, clicked=1)
    monkeypatch.setattr(pagecheck, "check", lambda *a, **k: passed)
    report = tool.run({"checks": [PLAYS]})
    assert st["last_page"]["ok"] and "Completed button clicks: 1." in report


def test_a_failed_check_is_questioned_before_the_page_is_touched(tmp_path, monkeypatch):
    """Live 11/12/2026 (3D game, r2): « click Play, wait 1.5 s, see "Partie terminée" » failed on a sound game, the
    harness said « Fix the page so each failed check passes », and the model narrowed the asteroids' spawn zone five
    times until the player died at once. The result now asks first whether the check is what a person wants."""
    tool, st, _, _ = checker(tmp_path, monkeypatch, [[True, False]])
    out = tool.run({"checks": [PLAYS, DIES]})
    assert "Acceptance checks: 1/2 passed." in out and "acceptance check « Fin de partie » failed" in out
    assert "Fix the page so each failed check passes" not in out
    assert out.index("the CHECK is wrong") < out.index("Otherwise fix the page")
    assert "must describe what the person asked" in out and "Never make the page worse" in out
    assert not st["last_page"]["ok"] and "rewritten" not in st["last_page"]["accept"]
    for lg in ("fr", "en"):  # the standing rule and the end gate say the same, in both languages
        assert ("jamais ce qu'elle ne voudrait pas" if lg == "fr" else "never something they would not want") in canvas_work.PAGE_RULE[lg]
        assert ("sans abîmer la page" if lg == "fr" else "without damaging the page") in workmod.GATE_PAGE[lg]


def test_the_answer_names_the_checks_as_birds_own_and_never_says_verified_over_a_rewritten_one(tmp_path, monkeypatch):
    tool, st, repo, played = checker(tmp_path, monkeypatch, [[True, False], [True, True], [True, True]])
    tool.run({"checks": [PLAYS, DIES]})
    said = canvas_work.verified_lines(st, repo.ref(), "fr")
    assert said[1] == ("2 vérifications écrites par Bird, jouées dans le navigateur : 1/2 passe ; en échec : "
                       "« Fin de partie ».")  # fmt: skip
    # the same checks played again on a fixed page: nothing was rewritten, the count is said as Bird's own
    tool.run({})
    assert played[1] == played[0] and "rewritten" not in st["last_page"]["accept"]
    said = canvas_work.verified_lines(st, repo.ref(), "fr")
    assert said == ["Page vérifiée dans un navigateur (360 et 1280 px) : elle s'affiche, sans erreur JavaScript.",
                    "2 vérifications écrites par Bird, jouées dans le navigateur : 2/2 passent."]
    assert not any("Scénarios" in x or "réussis" in x for x in said)
    # the failed check stated again with another expectation: it passes, and the answer says what happened
    eased = {**DIES, "expect": {"moving": True}}
    tool.run({"checks": [PLAYS, eased]})
    assert st["last_page"]["accept"]["rewritten"] == 1 and st["last_page"]["ok"]
    fr = canvas_work.verified_lines(st, repo.ref(), "fr")
    assert fr == ["Page ouverte dans un navigateur (360 et 1280 px) : elle s'affiche, sans erreur JavaScript.",
                  "2 vérifications écrites par Bird, jouées dans le navigateur : 2/2 passent, dont 1 réécrite après un "
                  "échec (à essayer vous-même)."]  # fmt: skip
    assert not any("vérifié" in x.lower() for x in fr)
    en = canvas_work.verified_lines(st, repo.ref(), "en")
    assert en == ["Page opened in a browser (360 and 1280 px): it renders, no JavaScript error.",
                  "2 checks written by Bird, played in the browser: 2/2 pass, 1 of them rewritten after failing (worth "
                  "trying yourself)."]  # fmt: skip
    one = {"last_page": {"checked": True, "ok": True, "head": "h", "accept": {"status": "ran", "passed": 1, "total": 1}}}
    assert canvas_work.verified_lines(one, "h", "fr")[1] == "1 vérification écrite par Bird, jouée dans le navigateur : 1/1 passe."
    assert canvas_work.verified_lines(one, "h", "en")[1] == "1 check written by Bird, played in the browser: 1/1 passes."


def test_a_renamed_check_is_the_same_check_and_a_dropped_one_counts_as_rewritten(tmp_path, monkeypatch):
    tool, st, _, _ = checker(tmp_path, monkeypatch, [[True, False], [True, False], [True]])
    tool.run({"checks": [PLAYS, DIES]})
    tool.run({"checks": [PLAYS, {**DIES, "name": "La partie se termine"}]})
    assert "rewritten" not in st["last_page"]["accept"]
    tool.run({"checks": [PLAYS]})  # the failing one left out
    assert st["last_page"]["accept"]["rewritten"] == 1


def test_the_guidance_for_games_asks_for_an_idle_start_survived_and_a_player_that_is_seen():
    from birds.canvas import acceptance

    how = acceptance.HOW
    assert "does nothing for several seconds has not lost" in how and "Never expect the end of the game after a wait alone" in how
    assert "what the person asked" in how
    fr, en = workmod.NEW_PROJECT["fr"], workmod.NEW_PROJECT["en"]
    assert "ne touche à rien au départ survit plusieurs secondes" in fr and "touches nothing at the start survives several seconds" in en
    assert "une couleur vive et opaque qui tranche sur le fond" in fr and "a bright, opaque colour that stands out" in en
    assert canvas_work.BUILD is workmod.NEW_PROJECT


def _run_after_edits(project, monkeypatch, tmp_path, sequence, commands=None):
    store, token, _ = project
    replies = iter(sequence)
    fake_runs(monkeypatch, lambda _: next(replies))
    texts = []
    for i, command in enumerate(commands or ["node --test"] * len(sequence)):
        if i:
            texts.append(call("project_edit", path="js/app.js",
                              edits=[{"old": str(199 + i), "new": str(200 + i)}], message=f"Essai {i}"))
        texts.append(call("project_run", command=command))
    loop, msgs, model = loop_for(store, token, [*texts, "Bilan."], tmp_path, cfg_kw=RUNNER)
    return loop.run(msgs), model


def test_repaired_failure_does_not_count_against_a_later_revision(project, tmp_path, monkeypatch):
    fail = {"exit_code": 1, "stdout": "not ok 1 - adds"}
    ok = {"exit_code": 0, "stdout": "ok"}
    run, _ = _run_after_edits(project, monkeypatch, tmp_path, [fail, fail, ok, fail, ok])
    assert run.stop_reason == "answer"
    assert len([s for s in run.steps if s.tool == "project_run"]) == 5


def test_unrelated_success_never_resets_a_stalled_check(project, tmp_path, monkeypatch):
    fail = {"exit_code": 1, "stdout": "not ok 1 - saves"}
    run, _ = _run_after_edits(project, monkeypatch, tmp_path,
                              [fail, fail, {"exit_code": 0, "stdout": "ok"}, fail],
                              ["node --test", "node --test", "pwd", "node --test"])
    assert run.stop_reason == "stuck"


def test_failed_checks_with_identical_long_tail_can_still_make_progress(project, tmp_path, monkeypatch):
    tail = "  at assert (app.js:10:2)\n" * 60 + "# fail 1"
    failures = [{"exit_code": 1, "stdout": f"not ok 1 - {case}\n{tail}"} for case in ("add", "edit", "save")]
    run, _ = _run_after_edits(project, monkeypatch, tmp_path, [*failures, {"exit_code": 0, "stdout": "ok"}])
    assert run.stop_reason == "answer"


def test_agent_gets_a_diagnostic_before_the_same_failure_stops_the_turn(project, tmp_path, monkeypatch):
    fail = {"exit_code": 1, "stdout": "not ok 1 - adds"}
    run, model = _run_after_edits(project, monkeypatch, tmp_path, [fail, fail, fail])
    assert run.stop_reason == "stuck"
    assert any("Inspect the failing assertion" in p for p in model.seen[:-1])


def test_a_timeout_is_not_the_previous_assertion_failure(project, tmp_path, monkeypatch):
    fail = {"exit_code": 1, "stdout": "running the test"}
    run, _ = _run_after_edits(project, monkeypatch, tmp_path,
                              [fail, fail, dict(fail, timed_out=True), {"exit_code": 0, "stdout": "ok"}])
    assert run.stop_reason == "answer"


def test_command_retries_require_a_matching_completed_run_and_same_directory():
    errors = {}
    call_args = {"command": "node --test", "directory": "frontend"}
    receipt = {**call_args, "ok": False, "exit": 1, "complete": True, "error": "assertion failed"}
    count = workmod.command_failure_count
    assert count(errors, receipt, call_args) == 1
    assert count(errors, receipt, dict(call_args, background=True)) == 0
    assert count(errors, dict(receipt, complete=False), call_args) == 0
    assert count(errors, dict(receipt, ok=True, unverified=True), call_args) == 0
    other = dict(call_args, directory="backend")
    assert count(errors, {**receipt, **other}, other) == 1
    restored = json.loads(json.dumps(errors))
    assert count(restored, receipt, call_args) == 2
    assert count(restored, dict(receipt, ok=True, exit=0), call_args) == 0
    assert count(restored, receipt, call_args) == 1
    assert count(restored, {**receipt, **other}, other) == 2


def test_a_user_correction_while_the_third_run_is_finishing_is_processed(project, tmp_path, monkeypatch):
    store, token, _ = project
    texts = []
    for i in range(3):
        texts += [call("project_edit", path="js/app.js", edits=[{"old": str(200 + i), "new": str(201 + i)}],
                       message=f"Essai {i}"), call("project_run", command="node --test")]
    loop, msgs, model = loop_for(store, token, [*texts, "Bien reçu."], tmp_path, cfg_kw=RUNNER)
    loop.steer = "change-of-goal"
    seen = []
    def reply(_):
        seen.append(1)
        if len(seen) == 3:
            assert workmod.STEER.deliver(loop.steer, {"id": "new-1", "text": "Garde la version de démonstration."})
        return {"exit_code": 1, "stdout": "not ok 1 - saves"}
    fake_runs(monkeypatch, reply)
    run = loop.run(msgs)
    assert len(seen) == 3 and run.stop_reason == "answer"
    assert "Garde la version de démonstration." in model.seen[-1]


def test_test_names_in_a_long_trace_ignore_timing_and_order():
    first = workmod.failed_checks("not ok 1 - adds (0.32s)\nFAILED t.py::price", "")
    assert first and first == workmod.failed_checks("FAILED t.py::price\nnot ok 3 - adds (2.24s)", "")
    assert first != workmod.failed_checks("not ok 1 - adds (0.32s)\nFAILED t.py::discount", "")
