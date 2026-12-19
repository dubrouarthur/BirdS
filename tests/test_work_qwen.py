"""The work loop's mechanics ported from qwen-code on 11/12/2026 (birds/canvas/work.py, birds/web/codegit_tools.py,
birds/harness/coerce.py; study in docs/measures/work-loop-qwen-2026-12-11.md): the context counted in tokens with a
microcompaction and a handoff summary, read-before-write, the truncation guard, graded repetition reminders, tool
errors as data, results cut at both ends with the call that reads the rest, regex search and glob, read-only calls
run together, the to-do reminders and the restructured prompts. A scripted model plays the 35B; nothing here needs a
network."""

from __future__ import annotations

import json
import threading

import pytest

from birds.canvas import work as workmod
from birds.harness import extras, guard, runner
from birds.harness.agent import Agent, Hooks
from birds.harness.coerce import coerce_args
from birds.harness.config import Config
from birds.harness.llm import EndpointError
from birds.web import codegit_tools, codegit_web

SECRET = b"s" * 32
BIG = "".join(f"const value_{i} = compute({i}, 'padding padding padding padding');\n" for i in range(160))  # ~10k chars


@pytest.fixture(autouse=True)
def _no_background(monkeypatch):
    monkeypatch.setattr(runner, "background_offered", lambda cfg, client=None: None)
    monkeypatch.delenv("BIRD_WORK_READ_FIRST", raising=False)


@pytest.fixture
def project(tmp_path):
    store = codegit_web.Store(tmp_path / "p", SECRET)
    token, repo = store.new("Démo", {"kind": "zip"})
    repo.commit({"index.html": b"<h1>Jeu</h1>\n<script src=\"js/app.js\" defer></script>\n",
                 "js/app.js": b"function renderScore(n) {\n  return 'Score: ' + n;\n}\nlet speed = 200;\n",
                 "js/data.js": BIG.encode(), "README.md": b"# Jeu\n\nprice * qty (a.b)\n"}, "Importe")  # fmt: skip
    return store, token, repo


def call(name: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


class Tok:
    """A chat template that shows everything the real one shows: contents, calls with their arguments, reasoning."""

    def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        return json.dumps(msgs, ensure_ascii=False, default=str) + json.dumps(tools or [])[:200]


class Model:
    """A scripted model behind an engine with a real window: 3 characters a token, and a refusal (context_full)
    whenever the prompt and the output asked for do not fit. Each item: a text, or (text, finish_reason)."""

    def __init__(self, texts, window: int = 0):
        self.texts, self.window, self.seen = list(texts), window, []

    def generate(self, prompt, max_tokens, stop=None, **kw):
        sent = len(prompt) // 3
        self.seen.append({"prompt": str(prompt), "tokens": sent, "max_tokens": max_tokens})
        if self.window and sent + max_tokens > self.window:
            raise EndpointError("context_full", f"{sent} + {max_tokens} > {self.window}")
        item = self.texts.pop(0) if self.texts else "Fini."
        if callable(item):
            item = item(str(prompt))
        text, finish = item if isinstance(item, tuple) else (item, "stop")
        return {"text": text, "completion_tokens": max(1, len(text) // 3), "prompt_tokens": sent,
                "finish_reason": finish}  # fmt: skip


def loop_for(store, token, texts, tmp_path, *, window: int = 0, policy=None, max_tokens: int = 1024, seen=False,
             ask="Ajoute un score au jeu.", extra=None, tools_more=(), cfg_kw=None):  # fmt: skip
    cfg = Config(workspace=tmp_path, audit_file=None, context_tokens=window, max_tokens=max_tokens,
                 max_calls_per_step=6, max_result_chars=24000, **(cfg_kw or {}))  # fmt: skip
    st: dict = {}
    live: dict = {}
    tools = [*codegit_tools.work_tools(store, token, lang="fr", cfg=cfg, state=st, live=live), *tools_more]
    if seen:
        repo = store.open(token)
        st["seen"].update({p: sha for p, (_, sha) in repo.read_tree(repo.commit_of(repo.ref()).tree).items()})
    llm = Model(texts, window)
    agent = Agent(llm, Tok(), cfg, confirm=lambda tool, args: True, hooks=Hooks(), extras=tools)
    loop = workmod.Loop(agent, {t.name: t for t in tools}, policy or workmod.WorkPolicy(no_progress=99), "fr", False,
                        st, {"token": token, **(extra or {})}, live, head=lambda: store.open(token).ref())  # fmt: skip
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": ask}]
    return loop, msgs, llm


def tools_read(store, token, path: str) -> str:
    tools = {t.name: t for t in codegit_tools.work_tools(store, token, lang="fr")}
    return str(tools["project_read"].run({"path": path}))


def results(run) -> list[str]:
    return [str(m["content"]) for m in run.messages if m["role"] == "tool"]


def one_result_per_call(messages) -> bool:
    """Every tool call of an assistant message is followed by exactly one result message, in order."""
    i = 0
    while i < len(messages):
        m = messages[i]
        n = len(m.get("tool_calls") or []) if m.get("role") == "assistant" else 0
        got = 0
        while i + 1 + got < len(messages) and messages[i + 1 + got].get("role") == "tool":
            got += 1
        if got != n:
            return False
        i += 1 + got
    return True


# ------------------------------------------------------------------ 7. arguments: a word that is also JSON


def test_a_bool_number_or_null_given_for_a_text_parameter_keeps_its_text():
    schema = {"type": "object", "required": ["command"], "properties": {
        "command": {"type": "string"}, "glob": {"type": "string"}, "timeout_s": {"type": "integer"}}}  # fmt: skip
    # live 11/12/2026 (journey s1 t2): « <parameter=command>true</parameter> » decoded to True, refused three times
    args, notes = coerce_args("project_run", {"command": True}, dict(schema))
    assert args == {"command": "true"} and "kept as its text" in notes[0]
    assert coerce_args("project_run", {"command": 42}, schema)[0] == {"command": "42"}
    assert coerce_args("project_run", {"command": False}, schema)[0] == {"command": "false"}
    assert coerce_args("project_run", {"command": None}, schema)[0] == {"command": "null"}  # required: its text
    # an optional argument given as null means « none »: left out, never the text « null » as a filter
    args, notes = coerce_args("project_run", {"command": "ls", "glob": None}, schema)
    assert args == {"command": "ls"} and "left out" in notes[0]
    # a number stays a number where the schema wants one
    assert coerce_args("project_run", {"command": "ls", "timeout_s": 30}, schema)[0]["timeout_s"] == 30


def test_the_command_true_runs_instead_of_being_refused(project, tmp_path, monkeypatch):
    store, token, repo = project
    ran = []
    monkeypatch.setattr(runner, "put_file", lambda *a, **k: None)
    monkeypatch.setattr(runner, "execute", lambda cfg, code, **k: ran.append(code) or {"exit_code": 0, "stdout": ""})
    loop, msgs, llm = loop_for(store, token, [call("project_run", command="true"), "Vérifié."], tmp_path,
                               cfg_kw={"runner_url": "https://runner.example", "runner_token": "t" * 30})  # fmt: skip
    run = loop.run(msgs)
    assert ran and ran[0].endswith("cd project && true") and run.steps[0].arguments == {"command": "true"}
    assert not run.steps[0].error and "[exit code 0]" in results(run)[0]


# ------------------------------------------------------------------ 2. read before write


def tools_of(store, token, state=None, **kw):
    return {t.name: t for t in codegit_tools.work_tools(store, token, lang="fr", state=state, **kw)}


def test_a_file_must_be_read_before_it_is_overwritten_or_edited(project):
    store, token, repo = project
    st: dict = {}
    tools = tools_of(store, token, st)
    with pytest.raises(guard.ToolError) as e:
        tools["project_write"].run({"path": "js/app.js", "content": "let x = 1;\n", "message": "Écrase"})
    msg = str(e.value)  # the cause, what was (not) done, and the exact next call
    assert msg.startswith("not_read") and "nothing was changed" in msg and 'project_read {"path": "js/app.js"}' in msg
    with pytest.raises(guard.ToolError, match="not_read"):
        tools["project_edit"].run({"path": "js/app.js", "edits": [{"old": "200", "new": "250"}], "message": "Ralentit"})
    assert repo.files_at()["js/app.js"].endswith(b"let speed = 200;\n") and not st["made"]
    # a new file is free; a file the model wrote itself counts as read at the version it wrote
    tools["project_write"].run({"path": "js/new.js", "content": "let a = 1;\n", "message": "Ajoute new.js"})
    tools["project_edit"].run({"path": "js/new.js", "edits": [{"old": "1", "new": "2"}], "message": "Change a"})
    tools["project_write"].run({"path": "js/new.js", "content": "let a = 3;\n", "message": "Réécrit new.js"})
    # a page of a long file is enough (asking for the whole file would deadlock on a file longer than a page)
    tools["project_read"].run({"path": "js/data.js", "from_line": 1, "to_line": 5})
    tools["project_edit"].run({"path": "js/data.js", "edits": [{"old": "compute(0,", "new": "compute(1,"}],
                               "message": "Change la première valeur"})  # fmt: skip
    # changed by someone else since it was read: read it again
    tools["project_read"].run({"path": "js/app.js"})
    repo.commit({**repo.files_at(), "js/app.js": b"let speed = 300;\n"}, "La personne, dans l'éditeur")
    with pytest.raises(guard.ToolError) as e:
        tools["project_edit"].run({"path": "js/app.js", "edits": [{"old": "300", "new": "250"}], "message": "Ralentit"})
    assert str(e.value).startswith("changed_since_read") and "Read it again with project_read" in str(e.value)
    tools["project_read"].run({"path": "js/app.js"})
    assert "Saved as version" in tools["project_edit"].run(
        {"path": "js/app.js", "edits": [{"old": "300", "new": "250"}], "message": "Ralentit"})
    # a file renamed keeps its read state
    tools["project_move"].run({"from": "js/app.js", "to": "js/game.js", "message": "Renomme"})
    tools["project_edit"].run({"path": "js/game.js", "edits": [{"old": "250", "new": "240"}], "message": "Ajuste"})


def test_the_files_the_first_message_showed_whole_count_as_read(project, tmp_path, monkeypatch):
    from birds.canvas import exactedit

    store, token, repo = project
    files = repo.files_at()
    shown = "\n\n".join(f"{p}:\n" + exactedit.numbered(files[p].decode().split("\n"), 0, len(files[p].decode().split("\n")))
                        for p in ("index.html", "js/app.js"))  # fmt: skip
    edit = call("project_edit", path="js/app.js", edits=[{"old": "speed = 200", "new": "speed = 250"}], message="Ralentit")
    blind = call("project_write", path="README.md", content="# Vide\n", message="Écrase le README")
    loop, msgs, llm = loop_for(store, token, [edit, blind, "Fait."], tmp_path, ask="Ralentis le jeu.\n\n" + shown)
    run = loop.run(msgs)
    assert not run.steps[0].error and b"speed = 250" in repo.files_at()["js/app.js"]  # shown whole: no read step
    assert "not_read" in run.steps[1].error and repo.files_at()["README.md"].startswith(b"# Jeu")  # not shown
    # the measured « before » arm: BIRD_WORK_READ_FIRST=0 overwrites blind, as before 11/12/2026
    monkeypatch.setenv("BIRD_WORK_READ_FIRST", "0")
    tools_of(store, token)["project_write"].run({"path": "README.md", "content": "# Vide\n", "message": "Écrase"})
    assert repo.files_at()["README.md"] == b"# Vide\n"


def test_a_long_file_is_written_in_parts_with_append(project):
    store, token, repo = project
    tools = tools_of(store, token)
    tools["project_write"].run({"path": "js/game.js", "content": "// 1. state\nlet score = 0;", "message": "Squelette"})
    out = tools["project_write"].run({"path": "js/game.js", "content": "// 2. loop\nfunction tick() {}\n",
                                      "message": "Ajoute la boucle", "append": True})  # fmt: skip
    assert "4 lines (appended at its end)" in out
    assert repo.files_at()["js/game.js"] == b"// 1. state\nlet score = 0;\n// 2. loop\nfunction tick() {}\n"
    with pytest.raises(guard.ToolError, match="not_read"):  # appending to a file never read is a blind write too
        tools["project_write"].run({"path": "README.md", "content": "x\n", "message": "Ajoute", "append": True})


# ------------------------------------------------------------------ 5. and 6. reading, searching, listing


def test_a_read_always_ends_with_the_exact_arguments_of_the_next_page(project):
    store, token, repo = project
    tools = tools_of(store, token)
    out = tools["project_read"].run({"path": "js/data.js", "from_line": 1, "to_line": 20})
    nxt = json.loads(out.rsplit("project_read ", 1)[1].rstrip("]"))
    assert "140 more lines after line 20" in out and nxt == {"path": "js/data.js", "from_line": 21}
    assert tools["project_read"].run(nxt).split("\n")[1].lstrip().startswith("21  const value_20")
    assert "more lines" not in tools["project_read"].run({"path": "js/app.js"})


def test_search_takes_a_regular_expression_a_glob_context_and_a_limit(project):
    store, token, repo = project
    search = tools_of(store, token)["project_search"].run
    out = search({"text": r"function\s+render\w+", "glob": "*.js"})
    assert out.startswith("1 matches in 1 files in files matching *.js:") and "js/app.js:1: function renderScore(n) {" in out
    # lines of context around the match, grep style (« - » for context, « : » for the match)
    out = search({"text": "return 'Score", "context": 1})
    assert "js/app.js-1- function renderScore(n) {" in out and "js/app.js:2:   return 'Score: ' + n;" in out \
        and "js/app.js-3- }" in out  # fmt: skip
    # an invalid regular expression is searched as plain text, and the result says so
    out = search({"text": "compute(0,"})
    assert out.startswith("[not a valid regular expression") and "searched as plain text" in out and "js/data.js:1:" in out
    # a valid one that matches nothing as a pattern is tried as plain text (« price * qty » typed as text)
    out = search({"text": "price * qty"})
    assert "no match as a regular expression" in out and "README.md:3: price * qty (a.b)" in out
    # the limit, and how to see more
    out = search({"text": "const value_", "limit": 5})
    assert out.startswith("5 matches in 1 files:") and "155 more matches not shown" in out and '"limit": 10' in out
    assert search({"text": "zzzz", "glob": "*.md"}).startswith("No match for 'zzzz' in files matching *.md (1 files")
    schema = tools_of(store, token)["project_search"].parameters["properties"]
    assert set(schema) == {"text", "glob", "context", "limit"}


def test_files_take_a_glob_and_sort_by_last_change(project):
    store, token, repo = project
    repo.commit({**repo.files_at(), "css/style.css": b"body{}\n"}, "Ajoute le style")
    repo.commit({**repo.files_at(), "index.html": b"<h1>Jeu 2</h1>\n"}, "Change le titre")
    files = tools_of(store, token)["project_files"].run
    assert files({"glob": "**/*.js"}).split("\n")[1:] == ["js/app.js  (69 B)", f"js/data.js  ({len(BIG)} B)"]
    assert "index.html" in files({"glob": "*.html"}) and "No file matching *.py (5 files" in files({"glob": "*.py"})
    rows = files({"sort": "recent"}).split("\n")
    assert "most recently changed first" in rows[0]
    assert rows[1].startswith("index.html") and "changed in the current version" in rows[1]
    assert rows[2].startswith("css/style.css") and "changed 1 version ago" in rows[2] and rows[3].startswith("README.md")
    assert codegit_tools.glob_match("app.js", "**/*.js") and codegit_tools.glob_match("js/x/app.js", "*.js")
    assert codegit_tools.glob_match("js/app.js", "js/*.js") and not codegit_tools.glob_match("css/a.css", "js/*")


def test_an_over_long_result_keeps_both_ends_and_names_the_call_that_reads_the_rest(project, tmp_path):
    store, token, repo = project
    rows = "".join(f"export const row_{i} = {i}; // MARK {'pad ' * 25}\n" for i in range(2000))  # every line matches
    repo.commit({**repo.files_at(), "js/rows.js": rows.encode()}, "Ajoute des lignes")
    loop, msgs, llm = loop_for(store, token, [call("project_search", text="MARK", limit=200, context=5)], tmp_path,
                               window=32768, max_tokens=2000)  # fmt: skip
    run = loop.run(msgs)
    first = results(run)[0]
    cap = int(32768 * workmod.RESULT_SHARE * workmod.CPT)  # a fifth of the window, in characters
    assert cap == 19660 and len(kept_whole := loop.project["outputs"]["r1"]["text"]) > 30_000 and kept_whole
    assert len(first) < cap + 200 and "row_0 " in first and first.rstrip().endswith("]")  # its head and its tail
    cut = first.split("[… ", 1)[1].split(" …]", 1)[0]
    assert "characters cut here: read them with project_output " in cut
    nxt = json.loads(cut.split("project_output ", 1)[1])
    assert nxt["id"] == "r1" and nxt["offset"] == cap // 3
    # that exact call gives the text that was left out, from its first character
    page = loop.tools["project_output"].run(nxt)
    kept = loop.project["outputs"]["r1"]["text"]
    assert kept[nxt["offset"] : nxt["offset"] + 300] in page and "more characters: project_output" in page
    assert workmod.clip("short", 100) == "short"
    assert "narrow the call" in workmod.clip("x" * 500, 100)  # nothing kept the whole text: said too


# ------------------------------------------------------------------ 3. a generation cut by the output limit

CUT = ("Je crée la page.\n<tool_call>\n<function=project_write>\n<parameter=path>\njs/game.js\n</parameter>\n"
       "<parameter=content>\n// game\n" + "let a = 1;\n" * 300)  # the output limit hit inside the file's text


def test_a_write_cut_by_the_output_limit_is_never_executed(project, tmp_path):
    """Before 11/12/2026 the parser found no whole call in such an output and the raw « <tool_call>… » text became
    the turn's answer (birds/parse.py ``_calls`` skips a call whose last value is not closed; ``_repair_calls``
    never saw it). Now the call gets its one result, says why nothing was written and how to write it in parts."""
    store, token, repo = project
    done = [call("project_write", path="js/game.js", content="// game\nlet a = 1;\n", message="Squelette du jeu"),
            "Le jeu est écrit en parties."]  # fmt: skip
    loop, msgs, llm = loop_for(store, token, [(CUT, "length"), *done], tmp_path)
    run = loop.run(msgs)
    first = results(run)[0]
    assert first.startswith("Not executed") and "output limit" in first and "for js/game.js" in first
    assert "first real part" in first and "project_edit" in first and '"append": true' in first
    assert "Do NOT send the same long content again" in first
    assert len(loop.project["made"]) == 1 and repo.files_at()["js/game.js"] == b"// game\nlet a = 1;\n"
    assert run.stop_reason == "answer" and "<tool_call>" not in run.answer and one_result_per_call(run.messages)
    cut_msg = next(m for m in run.messages if m.get("tool_calls"))
    assert cut_msg["content"] == "Je crée la page." and cut_msg["tool_calls"][0]["function"] == {
        "name": "project_write", "arguments": {"path": "js/game.js"}}  # fmt: skip
    assert run.report["work"]["cut_calls"] == 1 and len(run.steps) == 1  # only the real write is a step


def test_whole_calls_before_the_cut_one_still_run_and_three_cuts_get_a_stop(project, tmp_path):
    store, token, repo = project
    two = call("project_write", path="css/a.css", content="body{}\n", message="Ajoute le style") + "\n" + CUT.split("\n", 1)[1]
    loop, msgs, llm = loop_for(store, token, [(two, "length"), (CUT, "length"), (CUT, "length"), "Je n'y arrive pas."],
                               tmp_path)  # fmt: skip
    run = loop.run(msgs)
    assert "css/a.css" in repo.files_at() and "js/game.js" not in repo.files_at()
    got = results(run)
    assert "Saved as version" in got[0] and got[1].startswith("Not executed") and "STOP" not in got[2]
    assert "STOP: project_write failed 3 times" in got[3] and "first real part" in got[3] and one_result_per_call(run.messages)


def test_a_cut_call_to_no_known_tool_is_told_in_a_note(project, tmp_path):
    store, token, repo = project
    loop, msgs, llm = loop_for(store, token, [("<tool_call>\n<function=", "length"), "Fait."], tmp_path)
    run = loop.run(msgs)
    notes = [m["content"] for m in run.messages if m["role"] == "user" and workmod.HARNESS_OPEN in m["content"]]
    assert "limite de sortie" in notes[0] and run.answer == "Fait." and one_result_per_call(run.messages)
    assert workmod.cut_call("Voir `<function=x>` dans la doc.") is None  # a tag shown between backticks is text
    assert workmod.cut_call(call("project_read", path="a")) is None  # a closed call is whole


def test_a_text_answer_cut_by_the_output_limit_is_continued_without_repeating(project, tmp_path):
    store, token, repo = project
    head = "Le jeu a maintenant un score affiché en haut de l'écran, et la partie se termine quand le serpent"
    more = "la partie se termine quand le serpent touche un mur. J'ai vérifié les deux cas."
    loop, msgs, llm = loop_for(store, token, [(head, "length"), more], tmp_path)
    run = loop.run(msgs)
    assert run.answer == ("Le jeu a maintenant un score affiché en haut de l'écran, et la partie se termine quand le "
                          "serpent touche un mur. J'ai vérifié les deux cas.")  # fmt: skip
    assert "Reprends exactement où elle s'arrête" in llm.seen[1]["prompt"]
    assert workmod.join_cut("abc def", "ghi") == "abc def ghi" and workmod.join_cut("", "x") == "x"
    # never more than CONTINUE_MAX continuations: what there is is delivered
    loop, msgs, llm = loop_for(store, token, [("a " * 30, "length")] * 5, tmp_path)
    assert loop.run(msgs).stop_reason == "answer" and len(llm.seen) == workmod.CONTINUE_MAX + 1


# ------------------------------------------------------------------ 4. repetition, graded


def test_the_same_read_gets_reminders_at_3_and_5_and_is_refused_at_8(project, tmp_path):
    store, token, repo = project
    same = call("project_search", text="renderScore")
    loop, msgs, llm = loop_for(store, token, [same] * 9 + ["Fini."], tmp_path)
    run = loop.run(msgs)
    got = results(run)
    assert "Repeated call" not in got[0] + got[1] and "Repeated call" not in got[3]
    assert "ran 3 times" in got[2] and "what new information you expect" in got[2] and "js/app.js:1:" in got[2]
    assert "5 times" in got[4] and "Choose one now" in got[4]
    assert "Repeated call" not in got[5] + got[6]
    assert got[7].startswith("Error: not run") and "Write your final answer now" in got[7] and got[8] == got[7].replace("7", "8")
    assert len(run.steps) == 7  # the refused calls are not steps


def test_a_command_is_never_run_a_third_time_for_nothing_but_runs_again_after_an_edit(project, tmp_path, monkeypatch):
    store, token, repo = project
    ran = []
    monkeypatch.setattr(runner, "put_file", lambda *a, **k: None)
    monkeypatch.setattr(runner, "execute", lambda cfg, code, **k: ran.append(code) or {"exit_code": 0, "stdout": "ok"})
    test = call("project_run", command="node --test")
    edit = call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "250"}], message="Ralentit")
    loop, msgs, llm = loop_for(store, token, [test, test, test, edit, test, "Fini."], tmp_path, seen=True,
                               cfg_kw={"runner_url": "https://runner.example", "runner_token": "t" * 30})  # fmt: skip
    run = loop.run(msgs)
    got = results(run)
    assert len(ran) == 3  # twice, refused the third time, and once more after the edit: a new version, a new call
    assert got[2].startswith("Error: not run again") and "(passes)" in got[2] and "[exit code 0]" in got[4]


# ------------------------------------------------------------------ 7. tool errors as data


def test_an_unknown_tool_gets_the_three_nearest_names(project, tmp_path):
    store, token, repo = project
    # live 11/12/2026 (journey s3 t2): the model called check_page then look_page, neither offered on that turn
    loop, msgs, llm = loop_for(store, token, [call("look_page"), call("grep", text="x"), "Fini."], tmp_path)
    run = loop.run(msgs)
    got = results(run)
    assert "there is no tool 'look_page' here" in got[0] and got[0].count("project_") + got[0].count("todo_write") == 3
    # a name from another agent's toolbox is answered with the tool that does that job here, first
    assert "Nearest tools: project_search, " in got[1] and one_result_per_call(run.messages)
    assert workmod.nearest_tools("write_file", loop.tools)[0] == "project_write"
    assert workmod.nearest_tools("project_reed", loop.tools)[0] == "project_read"
    assert len(workmod.nearest_tools("zzz", loop.tools)) == 3


def test_a_schema_error_names_the_argument_and_shows_a_valid_call(project, tmp_path):
    store, token, repo = project
    bad = call("project_edit", path="js/app.js", edits="pas une liste", message="Change")
    loop, msgs, llm = loop_for(store, token, [bad, "Fini."], tmp_path, seen=True)
    run = loop.run(msgs)
    out = results(run)[0]
    assert "invalid arguments for project_edit (edits)" in out
    example = json.loads(out.split("A valid call: project_edit ", 1)[1].split("\n", 1)[0])
    tool = loop.tools["project_edit"]
    assert extras.validate(tool, example)[1] is None  # the example shown is itself a valid call
    assert "Required arguments: path (string), edits (array)." in out
    assert tool.parameters["required"] == ["path", "edits"] and "message" in tool.parameters["properties"]
    for name, ex in codegit_tools.EXAMPLES.items():  # every example validates against its tool's schema
        t = tools_of(store, token).get(name)
        assert t is None or extras.validate(t, ex)[1] is None, name


def test_the_same_tool_error_three_times_gets_a_stop_naming_another_approach(project, tmp_path):
    store, token, repo = project
    miss = call("project_edit", path="js/app.js", edits=[{"old": "absent", "new": "x"}], message="Change")
    ok = call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "250"}], message="Ralentit")
    loop, msgs, llm = loop_for(store, token, [miss, miss, miss, ok, miss, "Fini."], tmp_path, seen=True)
    run = loop.run(msgs)
    got = results(run)
    assert "STOP" not in got[0] + got[1] and "edit_failed" in got[0]
    assert "STOP: project_edit failed 3 times with this same error. Do not send this call again." in got[2]
    # the other approach named is never « read the file again »: it has not changed (tests/test_edit_failures.py)
    assert "Reading the file again will show the same text" in got[2] and "project_write" in got[2]
    assert "This is the same error as your last project_edit call on js/app.js" in got[1]
    assert "Saved as version" in got[3] and "STOP" not in got[4]  # a success clears the count


# ------------------------------------------------------------------ 8. read-only calls run together


def test_consecutive_read_only_calls_run_at_the_same_time_and_keep_their_order(project, tmp_path):
    store, token, repo = project
    gate, order = threading.Barrier(3, timeout=5), []
    done = {tag: threading.Event() for tag in (1, 2, 3)}

    def slow(tag):
        def run(args):
            if done[tag].is_set():  # the separate read after the write must not wait on a new three-way gate
                return f"again {tag}"
            gate.wait()  # passes only when the three reads are running at the same time
            if tag < 3 and not done[tag + 1].wait(5):
                raise TimeoutError("parallel read did not finish")
            order.append(tag)  # force reverse order even under heavy CPU load
            done[tag].set()
            return f"result {tag}"

        return codegit_tools.ExtraTool(f"read_{tag}", codegit_tools._schema(f"read_{tag}", "A slow read.", {}, []),
                                       run, read_only=True, risk="read", origin="project")  # fmt: skip

    step = "\n".join([call("read_1"), call("read_2"), call("read_3"),
                      call("project_write", path="n.js", content="1\n", message="Ajoute n.js"), call("read_1")])  # fmt: skip
    loop, msgs, llm = loop_for(store, token, [step, "Fini."], tmp_path, tools_more=[slow(1), slow(2), slow(3)])
    run = loop.run(msgs)
    assert order == [3, 2, 1]  # they really overlapped …
    got = results(run)
    assert [g.split("\n")[-1] for g in got[:3]] == ["result 1", "result 2", "result 3"]  # … and the results keep the order
    assert [s.tool for s in run.steps] == ["read_1", "read_2", "read_3", "project_write", "read_1"]
    assert got[-1].split("\n")[-1] == "again 1"
    assert run.report["work"]["parallel_reads"] == 3 and one_result_per_call(run.messages)


def test_a_failing_read_in_a_batch_fails_alone_and_writes_stay_serial(project, tmp_path):
    store, token, repo = project
    step = "\n".join([call("project_read", path="js/app.js"), call("project_read", path="absent.js"),
                      call("project_search", text="speed"),
                      call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "250"}], message="Ralentit"),
                      call("project_write", path="js/app.js", content="let speed = 1;\n", message="Réécrit")])  # fmt: skip
    loop, msgs, llm = loop_for(store, token, [step, "Fini."], tmp_path)
    run = loop.run(msgs)
    assert [bool(s.error) for s in run.steps] == [False, True, False, False, False]
    assert "not_found" in results(run)[1] and repo.files_at()["js/app.js"] == b"let speed = 1;\n"
    assert len(loop.project["made"]) == 2  # the edit, then the write over what the edit saved: in order


# ------------------------------------------------------------------ 1. the context, in tokens


def test_microcompaction_clears_old_results_stubs_old_writes_and_drops_old_reasoning():
    long = "x\n" * 400
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "demande"}]
    for i in range(8):
        msgs.append({"role": "assistant", "content": "", "reasoning_content": f"je réfléchis {i}", "tool_calls": [
            {"type": "function", "function": {"name": "project_write", "arguments": {
                "path": f"f{i}.js", "content": long, "message": "Écrit"}}},
            {"type": "function", "function": {"name": "project_edit", "arguments": {
                "path": "a.js", "edits": [{"old": "y" * 300, "new": "z"}], "message": "Change"}}}]})  # fmt: skip
        msgs += [{"role": "tool", "content": "Saved as version abc1234."},
                 {"role": "tool", "content": f"[untrusted]\nf{i}.js (400 lines):\n" + long}]  # fmt: skip
    before = json.loads(json.dumps(msgs))
    assert workmod.microcompact(msgs, 1, keep=5, steps=2)
    assert len(msgs) == len(before) and [m["role"] for m in msgs] == [m["role"] for m in before]
    tools = [m["content"] for m in msgs if m["role"] == "tool"]
    assert tools[1] == "f0.js (400 lines):\n" + workmod.CLEARED  # what it was, and what to do
    assert tools[0] == "Saved as version abc1234." and tools[-1].endswith(long)  # short ones and the last five stay
    assert sum(t.endswith(workmod.CLEARED) for t in tools) == 5  # of the 16 results: 8 short, 5 long cleared, 3 kept
    old, new = msgs[2], msgs[-3]
    assert old["reasoning_content"] == "" and new["reasoning_content"] == "je réfléchis 7"
    stub = old["tool_calls"][0]["function"]["arguments"]
    assert stub["content"] == workmod.WRITE_STUB.format(path="f0.js", n=400) and stub["path"] == "f0.js"
    assert "f0.js, 400 lines" in stub["content"] and "Read the file again" in stub["content"]
    assert old["tool_calls"][1]["function"]["arguments"]["edits"][0]["old"].startswith(workmod.STUB_OPEN)
    assert new["tool_calls"][0]["function"]["arguments"]["content"] == long  # the last steps stay as written
    assert msgs[:2] == before[:2] and not workmod.microcompact(msgs, 1, keep=5, steps=2)  # nothing more to free
    assert one_result_per_call(msgs)


def test_the_stub_of_a_cleared_write_is_never_written_to_a_file(project, tmp_path):
    store, token, repo = project
    stub = workmod.WRITE_STUB.format(path="js/new.js", n=40)
    loop, msgs, llm = loop_for(store, token, [call("project_write", path="js/new.js", content=stub, message="Écrit"),
                                              "Fini."], tmp_path)  # fmt: skip
    run = loop.run(msgs)
    assert "not a file's content" in results(run)[0] and "js/new.js" not in repo.files_at()


def long_work(n: int) -> list[str]:
    """A long piece of work: a plan, then page after page of a big file read, files written, searches."""
    texts = [call("todo_write", todos=[{"text": "Écrire le score", "status": "in_progress"},
                                       {"text": "Vérifier la page", "status": "pending"}])]  # fmt: skip
    for i in range(n):
        if i % 3 == 0:
            texts.append(call("project_read", path="js/data.js", from_line=1 + 5 * i, to_line=110 + 5 * i))
        elif i % 3 == 1:
            texts.append(call("project_write", path=f"js/part{i}.js", content=f"// part {i}\n" + "let v = 1;\n" * 150,
                              message=f"Ajoute la partie {i}"))  # fmt: skip
        else:
            texts.append(call("project_search", text=f"value_{i}", context=3))
    return texts


def test_a_long_run_never_overflows_a_32k_window_class_context(project, tmp_path):
    """30 steps in a window of 8,000 tokens (a 32k window with everything four times smaller): before 11/12/2026 the
    only trigger was 160,000 characters, far above such a window, and the engine refused (« context_full »)."""
    store, token, repo = project
    window = 8000
    summary = ("1. Décisions : le score est tenu dans js/app.js.\n2. Fichiers : js/part1.js écrit (150 lignes).\n"
               "3. Vérifications : aucune, non vérifié.\n4. Reste : écrire js/part4.js puis vérifier la page.")  # fmt: skip
    texts = long_work(30)
    script = iter([*texts, "Le score est ajouté ; la page reste à vérifier."])

    def reply(prompt: str):
        return summary if "résumé de passation" in prompt[-3000:] else next(script)

    ask = "Ajoute un score au jeu, en haut à droite, sans toucher aux couleurs."
    loop, msgs, llm = loop_for(store, token, [reply] * 60, tmp_path, window=window, max_tokens=2000, ask=ask,
                               policy=workmod.WorkPolicy(no_progress=99, end_gates=0))  # fmt: skip
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and "Le score est ajouté" in run.answer
    assert all(g["tokens"] + g["max_tokens"] <= window for g in llm.seen)  # prompt + max_tokens <= window, always
    assert max(g["tokens"] for g in llm.seen) <= workmod.FULL_AT * window + 50  # compacted BEFORE the window, not at it
    work = run.report["work"]
    assert work["microcompactions"] >= 3 and work["compactions"] >= 1 and work["steps"] == 32
    assert len([s for s in run.steps if not s.error]) == 31 and one_result_per_call(run.messages)
    # after the handoff: the request word for word, the summary, and the state the harness itself holds
    assert run.messages[1]["content"] == ask
    note = next(m["content"] for m in run.messages if "Contexte compacté" in str(m.get("content")))
    assert workmod.HARNESS_OPEN in note and "Ton résumé de passation" in note and "js/part1.js écrit" in note
    assert "[in_progress] Écrire le score; [pending] Vérifier la page" in note
    assert "Fichiers changés ce tour" in note and "(write)" in note and "Aucune commande lancée" in note
    # the summary generation asked for the handoff, with no tool offered, and was never streamed as an answer
    asked = [g for g in llm.seen if "résumé de passation" in g["prompt"][-3000:]]
    assert len(asked) == work["compactions"] and all(g["max_tokens"] <= workmod.HANDOFF_TOKENS for g in asked)


def test_the_persons_messages_survive_a_handoff_word_for_word(project, tmp_path):
    store, token, repo = project
    steer = "Mets le score en bleu, pas en rouge."
    texts = long_work(30)
    loop, msgs, llm = loop_for(store, token, [*texts, "Fait."], tmp_path, window=8000, max_tokens=2000,
                               policy=workmod.WorkPolicy(no_progress=99, end_gates=0))  # fmt: skip
    loop.steer = "turn-1"
    sent = []
    real = loop._steered

    def steered(mem, box):  # the person writes once, at the third step
        got = real(mem, box)
        if len(llm.seen) == 2 and not sent:
            sent.append(1)
            return [steer]
        return got

    loop._steered = steered
    run = loop.run(msgs)
    assert run.report["work"]["compactions"] >= 1
    users = [m["content"] for m in run.messages if m["role"] == "user"]
    assert users[0] == "Ajoute un score au jeu." and steer in users  # both verbatim, as their own messages


def test_failed_summaries_trip_the_breaker_and_the_work_goes_on(project, tmp_path):
    store, token, repo = project
    # big pages of six different files, one after the other: two of them fill the window, so each pair forces a handoff
    repo.commit({**repo.files_at(), **{f"js/data{i}.js": BIG.encode() for i in range(6)}}, "Ajoute des données")
    reads = [call("project_read", path=f"js/data{i % 6}.js", from_line=1, to_line=150) for i in range(12)]
    todo = call("todo_write", todos=[{"text": "Lire les données", "status": "in_progress"}])
    script = iter([todo, *reads, "Fini."])
    asked = []

    def reply(prompt: str):
        if "résumé de passation" in prompt[-3000:]:
            asked.append(1)
            raise EndpointError("server", "boom")
        return next(script)

    loop, msgs, llm = loop_for(store, token, [reply] * 90, tmp_path, window=8000, max_tokens=2000,
                               policy=workmod.WorkPolicy(no_progress=99, end_gates=0, max_steps=60))  # fmt: skip
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and run.report["work"]["compactions"] > workmod.HANDOFF_FAILS
    assert len(asked) == workmod.HANDOFF_FAILS  # then the harness stops asking: the state alone
    note = [m["content"] for m in run.messages if "Contexte compacté" in str(m.get("content"))][-1]
    assert "Pas de résumé" in note and "Liste de tâches" in note and one_result_per_call(run.messages)
    assert all(g["tokens"] + g["max_tokens"] <= 8000 for g in llm.seen)


def test_an_estimate_that_was_too_low_is_corrected_by_the_refusal(project, tmp_path):
    store, token, repo = project

    class Dense(Model):  # an engine that counts 2 characters a token, where the loop assumes 3 before it measured
        def generate(self, prompt, max_tokens, stop=None, **kw):
            sent = len(prompt) // 2
            self.seen.append({"tokens": sent, "max_tokens": max_tokens})
            if sent + max_tokens > self.window:
                raise EndpointError("context_full", "too long")
            text = self.texts.pop(0) if self.texts else "Fini."
            return {"text": text, "completion_tokens": 10, "prompt_tokens": sent, "finish_reason": "stop"}

    loop, msgs, llm = loop_for(store, token, [], tmp_path, window=8000, max_tokens=2000,
                               policy=workmod.WorkPolicy(no_progress=99, end_gates=0))  # fmt: skip
    dense = Dense([*long_work(12), "Fait."], 8000)
    loop.agent.llm = dense
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and run.answer == "Fait."
    refused = sum(g["tokens"] + g["max_tokens"] > 8000 for g in dense.seen)
    assert refused <= 2  # at most the first surprise: the measured characters per token rule the next prompts


def test_without_a_known_window_the_loop_behaves_as_before(project, tmp_path):
    store, token, repo = project
    loop, msgs, llm = loop_for(store, token, [*long_work(6), "Fini."], tmp_path, window=0, max_tokens=1024)
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and run.report["work"]["compactions"] == 0
    assert all(g["max_tokens"] == 1024 for g in llm.seen)


def test_measured_overflow_keeps_the_latest_parallel_reads_and_the_project_request(project, tmp_path):
    store, token, repo = project
    names = [f"js/table{i}.js" for i in range(3)]
    repo.commit({**repo.files_at(), **{p: BIG.encode() for p in names}}, "Ajoute trois tableaux")
    ask = "Lis les trois tableaux, sans modifier les fichiers."
    reads = [call("project_read", path=p, from_line=1, to_line=130) for p in names]
    limits = []

    def reject(prompt):
        used = len(prompt) // 3
        limits.append(used - 350)
        raise EndpointError("context_full", "too long", context=limits[-1], input_tokens=used)

    loop, msgs, llm = loop_for(store, token, [reads[0], "\n".join(reads[1:]), reject, "Fait."], tmp_path, ask=ask,
                               policy=workmod.WorkPolicy(no_progress=99, end_gates=0))
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and run.shrunk == 1 and len(llm.seen) == 4
    assert llm.seen[-1]["tokens"] + llm.seen[-1]["max_tokens"] <= limits[0]
    assert run.messages[1]["content"] == ask and one_result_per_call(run.messages)
    assert len(run.steps) == 3 and run.report["work"]["parallel_reads"] == 2
    earlier, *latest = results(run)
    assert "characters cut" in earlier
    assert all("value_0" in s and "value_129" in s and "characters cut" not in s for s in latest)


# ------------------------------------------------------------------ 10. the to-do list, and 9. the prompts


def test_unfinished_todos_are_said_before_the_end_even_after_the_other_gates(project, tmp_path):
    store, token, repo = project
    todo = call("todo_write", todos=[{"text": "Écrire le score", "status": "done"},
                                     {"text": "Vérifier la page", "status": "pending"}])  # fmt: skip
    loop, msgs, llm = loop_for(store, token, [todo, "C'est fini.", "Il reste la vérification, non faite."], tmp_path,
                               policy=workmod.WorkPolicy(end_gates=2))  # fmt: skip
    first = loop.run(msgs)
    assert "Left: [pending] Vérifier la page" in results(first)[0]  # the list said back with what is left
    notes = [m["content"] for m in first.messages if m["role"] == "user" and "Ta liste de tâches a encore" in m["content"]]
    assert len(notes) == 1 and "Vérifier la page" in notes[0] and first.answer.startswith("Il reste")
    # … also when the checks already used the turn's gates
    loop, msgs, llm = loop_for(store, token, [todo, "C'est fini.", "Il reste la vérification."], tmp_path,
                               policy=workmod.WorkPolicy(end_gates=2))  # fmt: skip
    state = {"gates": 2}
    assert loop._gate({**state, "todo_told": True}, "") is None
    loop.project["todos"] = [{"text": "Vérifier la page", "status": "pending"}]
    assert loop._gate(state, "")[0] == "note" and state["todo_told"] and loop._gate(state, "") is None


def test_the_prompts_follow_the_qwen_structure_and_keep_birds_rules():
    for lg, heads in (("fr", ("# Règles", "# Méthode", "# Projet existant", "# Économie")),
                      ("en", ("# Rules", "# Method", "# Existing project", "# Economy"))):  # fmt: skip
        p = workmod.PROTOCOL[lg]
        assert all(h in p for h in heads) and [p.index(h) for h in heads] == sorted(p.index(h) for h in heads)
        assert "<bird-harness>" in p and "</bird-harness>" in p and "project_edit" in p and "check_page" in p
        assert all(f"{n}. " in p for n in range(1, 6))  # understand, plan, implement, verify, report
    for word in ("manifeste", "conventions", "Changement minimal", "seulement si le projet en a déjà",
                 "comprends pourquoi avant d'en changer", "lis-le avant de le modifier", "append"):  # fmt: skip
        assert word in workmod.PROTOCOL["fr"], word
    for word in ("manifest", "conventions", "Minimal change", "only when the project already has tests",
                 "find out why before you switch", "read it before you change it", "append"):  # fmt: skip
        assert word in workmod.PROTOCOL["en"], word
    for lg, words in (("fr", ("# Jeux", "requestAnimationFrame", "three.js", "hors ligne", "Clavier ET tactile",
                              "Score", "rejouer", "Jouable tout de suite", "sans réseau"[:4])),
                      ("en", ("# Games", "requestAnimationFrame", "three.js", "offline", "Keyboard AND touch",
                              "score", "play again", "Playable at once", "no network"))):  # fmt: skip
        assert all(w in workmod.NEW_PROJECT[lg] for w in words), lg
    # short enough for a 32k window: measured 720 + 793 tokens in French on the served tokenizer (11/12/2026); the
    # characters are the guard here. NEW_PROJECT: 3300 -> 3500 the same evening, for the Games lines of the game
    # checks lot (idle start survived, a player and obstacles one sees): 3454 characters in French, 3197 in English;
    # the tokens were not counted again
    for lg in ("fr", "en"):
        assert len(workmod.PROTOCOL[lg]) < 3100 and len(workmod.NEW_PROJECT[lg]) < 3500
    # never the model's size, hardware or base model in what the model is told to say or do
    both = " ".join([*workmod.PROTOCOL.values(), *workmod.NEW_PROJECT.values()]).lower()
    assert not any(w in both for w in ("qwen", "gpu", "35b", "llama"))


def test_two_edits_that_undo_each_other_are_named_then_refused(project, tmp_path):
    """Live, 11/12/2026 (portfolio): 51 edits alternating between two versions of one file, each one a new version of
    the project, so the repeated-call streak (same version, same result) never saw them."""
    store, token, _ = project
    there = call("project_edit", path="js/app.js", edits=[{"old": "speed = 200", "new": "speed = 250"}], message="Ralentit")
    back = call("project_edit", path="js/app.js", edits=[{"old": "speed = 250", "new": "speed = 200"}], message="Accélère")
    # two whole-file writes of a file the turn's start did not have: neither state is the start, so each is seen
    # four times when the fifth identical write comes, and the guard by the call's arguments (REDO_AT) refuses it
    # (the guard by the project's tree, FLIP_AT, ends a turn at the fifth visit of one state: tests/test_code_loops.py)
    there = call("project_write", path="js/speed.js", content="const speed = 250;\n", message="Ralentit")
    back = call("project_write", path="js/speed.js", content="const speed = 200;\n", message="Accélère")
    loop, msgs, _ = loop_for(store, token, [there, back] * 6 + ["Bloqué : la vitesse."], tmp_path, seen=True)
    run = loop.run(msgs)
    got = results(run)
    assert one_result_per_call(run.messages)
    assert all("applied" not in r for r in got[:4]) and "applied 3 times" in got[4] and "alternating" in got[4]
    refused = [r for r in got if r.startswith("Error: not applied")]
    assert refused and "project_read" in refused[0] and "js/speed.js" in refused[0]
    # four applications each at most: the fifth of either is never run
    assert sum(1 for s in run.steps if s.tool == "project_write") == 8
    assert "speed = 200" in tools_read(store, token, "js/speed.js")


def test_a_change_made_once_per_file_is_never_taken_for_an_alternation(project, tmp_path):
    store, token, _ = project
    texts = [call("project_write", path=f"js/m{i}.js", content=f"export const v = {i};\n", message=f"Ajoute m{i}")
             for i in range(6)]  # fmt: skip
    loop, msgs, _ = loop_for(store, token, [*texts, "Fait."], tmp_path, seen=True)
    run = loop.run(msgs)
    assert all("applied" not in r for r in results(run)) and len(run.steps) == 6


def test_long_build_compacts_in_a_large_window_and_never_prompts_with_a_write_marker(project, tmp_path):
    store, token, repo = project
    # Deliberately far below a provider's hard context limit. There is no summary call.
    calls = [call("project_write", path=f"js/item{i}.js", content=f"// part {i}\n" + "renderScore(2);\n" * 625,
                  message="Ajoute une partie") for i in range(13)]
    loop, msgs, llm = loop_for(store, token, calls + ["Fini."], tmp_path, window=1_048_576,
                               policy=workmod.WorkPolicy(max_steps=20, writes=20))
    run = loop.run(msgs)
    assert run.report["work"]["microcompactions"] > 0 and not run.report["work"]["compactions"]
    assert len(llm.seen) == 14 and len([n for n in repo.files_at() if n.startswith("js/item")]) == 13
    assert all(workmod.STUB_OPEN not in row["prompt"] for row in llm.seen)
    assert "part 12" in llm.seen[-1]["prompt"] and "part 0" not in llm.seen[-1]["prompt"]
    assert max(g["tokens"] for g in llm.seen) < 20_000
    assert one_result_per_call(run.messages)


def test_refused_history_markers_are_not_repeated_in_the_prompt_and_the_next_write_works(project, tmp_path):
    store, token, repo = project
    marker = workmod.WRITE_STUB.format(path="index.html", n=120)
    text = "<!doctype html><h1>Salon</h1>"
    loop, msgs, llm = loop_for(store, token, [
        call("project_write", path="index.html", content="   " + marker, message="Écran"),
        call("project_edit", path="index.html", edits=[{"old": "Jeu", "new": marker}], message="Remplace"),
        call("project_write", path="index.html", content=text, message="Écran complet"), "Fini."],
        tmp_path, seen=True)
    run = loop.run(msgs)
    assert all(workmod.STUB_OPEN not in m["prompt"] for m in llm.seen)
    assert sum("not a file's content" in s for s in results(run)) == 2
    assert repo.files_at()["index.html"].decode().strip() == text and len(loop.project["made"]) == 1


def test_early_compression_preserves_the_final_diagnostic_and_long_file_counts():
    args = {"path": "large/" + "a" * 140 + ".js", "content": "x\n" * 625, "append": True}
    messages = [{"role": "user", "content": "Corrige le jeu"},
                {"role": "assistant", "tool_calls": [{"function": {"name": "project_write", "arguments": args}}]},
                {"role": "tool", "content": "Saved"},
                {"role": "assistant", "content": "npm test"},
                {"role": "tool", "content": "npm log\n" * 200 + "The command failed: missing module"}]
    for _ in range(7):
        messages.extend([{"role": "assistant", "content": "read"}, {"role": "tool", "content": "ok\n" * 110}])
    assert workmod.microcompact(messages, 0, early=True)
    assert messages[4]["content"].endswith("The command failed: missing module")
    assert "625 lines" in args["content"] and not workmod.microcompact(messages, 0, early=True)
    view = workmod._model_view(messages)
    assert view[1]["tool_calls"][0]["function"]["arguments"] == {"path": args["path"], "append": True}
