"""A failed ``project_edit`` the model can act on, and a loop that changes approach instead of spinning.

Owner's report, production, 11/12/2026 (« Mini GTA 3D », Bird 35B Fast): the same one-line edit of a `for` loop was
refused three times in six seconds, the file read again in between (« A lu index.html », « Modification non
appliquée : index.html », again and again), and the game opened on « COLLISION » at speed 0. What these tests hold
(docs/measures/edit-failures-2026-12-11.md):

- the edit of the report applies when its line is in the file once, whatever its indentation and however the
  ``edits`` argument arrived (a list, its JSON text, one object);
- found several times, the error shows every match with its neighbours and the one argument that settles it
  (``line``), and the same edit with ``line`` applies; a whole line quoted once among longer lines that hold the
  same text applies without it;
- not found while ``new`` stands elsewhere, the error shows where ``new`` is AND the lines closest to ``old``,
  never « this looks done, read the file again »;
- the same refusal a second time on the same version says that reading again changes nothing, a third gets the
  stop directive (which no longer sends the model back to read), a fifth ends the turn;
- a check that presses keys and waits for a text already on the page at load is not a pass, and the page's text at
  load is given with the checks; that text comes from a check of the harness's own played by Bird Runner as deployed
  (no runner change), and a runner that sends its own fact wins;
- the same failed page check after each of several different changes says that they miss the cause, then ends the
  turn (the micro measure's « before » run moved the car's start 15 times);
- the card of a failed project edit is Bird's own project, never a remote server, and « avec votre accord » only
  when the person was asked.
"""

from __future__ import annotations

import json

import pytest

from birds.canvas import acceptance, exactedit
from birds.canvas import work as workmod
from birds.harness import extras, guard, runner
from birds.harness.agent import Agent, Hooks
from birds.harness.config import Config
from birds.web import canvas_work, codegit_tools, codegit_web

SECRET = b"s" * 32
OLD = " for (let i = -2; i < 14; i++) {"  # the report's `old`: one leading space, as the card showed it
NEW = " for (let i = 0; i < 6; i++) {"
MESSAGE = "Corriger la boucle de positionnement des voitures"
EDIT = {"path": "index.html", "edits": [{"old": OLD, "new": NEW}], "message": MESSAGE}


def page(loop_lines: list[str], extra: list[str] | None = None) -> str:
    """A three.js page of about 230 lines, the car loop(s) in the middle."""
    head = ["<!doctype html>", '<html lang="fr">', "<head>", '<meta charset="utf-8">', "<title>Mini GTA 3D</title>",
            "<style>", "body { margin: 0; }", "</style>", "</head>", "<body>", '<script type="module">',
            "import * as THREE from 'three';"]  # fmt: skip
    body = [f"  const v{i} = new THREE.Vector3({i}, 0, {i});" for i in range(100)]
    mid = ["function buildCars() {", *loop_lines, "    const car = makeCar();", "    car.position.set(i * 8, 0.5, -20);",
           "    scene.add(car);", "  }", "}", *(extra or [])]  # fmt: skip
    tail = [f"  // tail {i}" for i in range(100)] + ["</script>", "</body>", "</html>", ""]
    return "\n".join(head + body + mid + tail)


LOOP = "  for (let i = -2; i < 14; i++) {"
TWICE = [LOOP, "    road(i);", "  }", LOOP]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(runner, "background_offered", lambda cfg, client=None: None)
    monkeypatch.delenv("BIRD_WORK_READ_FIRST", raising=False)


def project(tmp_path, text: str):
    store = codegit_web.Store(tmp_path / "p", SECRET)
    token, repo = store.new("Mini GTA 3D", {"kind": "bird"})
    repo.commit({"index.html": text.encode()}, "Crée le jeu")
    return store, token


def tools_of(store, token, st=None):
    return {t.name: t for t in codegit_tools.work_tools(store, token, lang="fr", state=st if st is not None else {})}


def edit(tools, args: dict) -> str:
    """The call as the loop makes it: the schema repairs and validation (extras.validate), then the tool."""
    fixed, err = extras.validate(tools["project_edit"], args)
    assert err is None, err
    try:
        return tools["project_edit"].run(fixed)
    except guard.ToolError as e:
        return "Error: " + str(e)


def text_of(store, token) -> str:
    return store.open(token).files_at()["index.html"].decode()


# ------------------------------------------------------------------ the report's edit, through the real tool path


@pytest.mark.parametrize("line", [LOOP, " for (let i = -2; i < 14; i++) {", "    for (let i = -2; i < 14; i++) {",
                                  "\tfor (let i = -2; i < 14; i++) {", "for (let i = -2; i < 14; i++) {"])  # fmt: skip
def test_the_reports_edit_applies_when_its_line_is_in_the_file_once_whatever_the_indentation(tmp_path, line):
    store, token = project(tmp_path, page([line]))
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    out = edit(tools, EDIT)
    assert out.startswith("Saved as version"), out
    got = text_of(store, token)
    assert "i < 14" not in got and got.count("for (let i = 0; i < 6; i++) {") == 1
    # the line keeps the indentation the file had, never the one the model typed nor both
    want = line[: len(line) - len(line.lstrip())] + "for (let i = 0; i < 6; i++) {"
    assert want in got.split("\n")


@pytest.mark.parametrize("edits", [json.dumps(EDIT["edits"]), EDIT["edits"][0], EDIT["edits"]])
def test_an_edits_argument_that_arrives_as_text_or_as_one_object_is_the_same_edit(tmp_path, edits):
    store, token = project(tmp_path, page([LOOP]))
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    assert edit(tools, {**EDIT, "edits": edits}).startswith("Saved as version")


def test_a_file_read_then_edited_needs_no_second_read_and_one_changed_meanwhile_says_so(tmp_path):
    store, token = project(tmp_path, page([LOOP]))
    tools = tools_of(store, token)
    assert "you have not read it" in edit(tools, EDIT)  # never read: the refusal names the read to make
    tools["project_read"].run({"path": "index.html", "from_line": 110, "to_line": 120})  # a page of it is enough
    store.open(token).commit({"index.html": (page([LOOP]) + "<!-- la personne -->\n").encode()}, "Autre")
    assert "changed since you read it" in edit(tools, EDIT)
    tools["project_read"].run({"path": "index.html"})
    assert edit(tools, EDIT).startswith("Saved as version")


# ------------------------------------------------------------------ found several times


def test_several_matches_are_shown_with_their_neighbours_and_the_argument_that_settles_it(tmp_path):
    store, token = project(tmp_path, page(TWICE))
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    out = edit(tools, EDIT)
    assert "edit_failed: edit 1: `old` matches 2 times (lines 114, 117):" in out  # what the page reads the count from
    # each match with the line before and after it, numbered as project_read numbers them
    assert "  113  function buildCars() {\n  114    for (let i = -2; i < 14; i++) {\n  115      road(i);" in out
    assert "  117    for (let i = -2; i < 14; i++) {\n  118      const car = makeCar();" in out
    assert '"line": 114' in out and '"replace_all": true' in out
    assert "do not read it again" in out and "project_read" not in out
    assert text_of(store, token) == page(TWICE)  # nothing applied
    # the same edit with the line of the match to change: applied there and nowhere else
    out = edit(tools, {**EDIT, "edits": [{"old": OLD, "new": NEW, "line": 117}]})
    assert out.startswith("Saved as version") and 'the match at line 117 was changed ("line": 117)' in out
    lines = text_of(store, token).split("\n")
    assert lines[113] == LOOP and lines[116] == "  for (let i = 0; i < 6; i++) {"


def test_line_may_arrive_as_text_and_a_line_no_match_covers_is_said(tmp_path):
    store, token = project(tmp_path, page(TWICE))
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    out = edit(tools, {**EDIT, "edits": [{"old": OLD, "new": NEW, "line": 50}]})
    assert "matches 2 times (lines 114, 117): No match covers line 50." in out
    assert edit(tools, {**EDIT, "edits": [{"old": OLD, "new": NEW, "line": "114"}]}).startswith("Saved as version")
    assert text_of(store, token).split("\n")[116] == LOOP  # the other one is untouched
    # a `line` given for a text that is in the file once changes nothing to the match: a wrong hint never refuses
    got = exactedit.apply("a = 1\nb = 2\n", [{"old": "b = 2", "new": "b = 3", "line": 1}])
    assert got.text == "a = 1\nb = 3\n" and not got.notes


def test_a_block_of_several_lines_is_chosen_by_any_line_it_covers():
    src = "if (a) {\n  go();\n}\nif (b) {\n  stop();\n}\nif (a) {\n  go();\n}\n"
    with pytest.raises(exactedit.EditError, match=r"matches 2 times \(lines 1, 7\)"):
        exactedit.apply(src, [{"old": "if (a) {\n  go();\n}", "new": "run();"}])
    got = exactedit.apply(src, [{"old": "if (a) {\n  go();\n}", "new": "run();", "line": 8}])
    assert got.text == "if (a) {\n  go();\n}\nif (b) {\n  stop();\n}\nrun();\n"
    # matches found only once spacing is set aside are chosen the same way
    src = "\tx = 1;\nfoo();\n\t\tx = 1;\n"
    with pytest.raises(exactedit.EditError, match=r"matches 2 places once spacing is set aside \(lines 1, 3\)"):
        exactedit.apply(src, [{"old": "  x = 1;", "new": "  x = 2;"}])
    # … and the line written keeps the file's own indentation (tabs), not the spaces the model typed
    assert exactedit.apply(src, [{"old": "  x = 1;", "new": "  x = 2;", "line": 3}]).text == "\tx = 1;\nfoo();\n\t\tx = 2;\n"


def test_a_whole_line_quoted_once_among_longer_lines_holding_the_same_text_is_the_one_meant():
    src = "let max = 10;\nx = 1\nlet index = 1;\nconst prefix = 12;\n"
    got = exactedit.apply(src, [{"old": "x = 1", "new": "x = 2"}])
    assert got.text == "let max = 10;\nx = 2\nlet index = 1;\nconst prefix = 12;\n"
    assert any("the one place where it is the whole line (line 2) was changed" in n for n in got.notes)
    # two whole lines: still not settled, and replace_all still changes every occurrence
    with pytest.raises(exactedit.EditError, match=r"matches 3 times"):
        exactedit.apply("x = 1\nmax = 10\nx = 1\n", [{"old": "x = 1", "new": "x = 2"}])
    # a whole line at the top and the same whole line indented in a function: two places, never a guess (review
    # 12/12/2026: the flush-left one was changed, and the note called the indented one « a longer line »)
    with pytest.raises(exactedit.EditError, match=r"matches 2 times \(lines 1, 3\)"):
        exactedit.apply("x = 1\ndef f():\n    x = 1\n    return x\n", [{"old": "x = 1", "new": "x = 2"}])
    assert exactedit.apply(src, [{"old": "x = 1", "new": "y", "replace_all": True}]).text.count("y") == 4


def test_many_matches_show_a_few_and_keep_the_first_line_the_page_reads():
    src = "x = 1\n" * 12
    with pytest.raises(exactedit.EditError) as e:
        exactedit.apply(src, [{"old": "x = 1", "new": "x = 2"}])
    msg = str(e.value)
    assert msg.startswith("edit 1: `old` matches 12 times (lines 1, 2, 3, 4, 5, 6, 7, 8, …):")
    assert msg.count("\n...\n") == exactedit.MANY_SHOWN - 1 and "to change all 12" in msg


# ------------------------------------------------------------------ not found, `new` somewhere in the file


def test_old_misquoted_while_new_stands_elsewhere_shows_both_places_and_asks_for_no_read(tmp_path):
    # the loop is « i < 12 » (the model remembered « i < 14 »), and another loop of the file reads like `new`
    other = ["function buildTrees() {", "  for (let i = 0; i < 6; i++) {", "    tree(i);", "  }", "}"]
    store, token = project(tmp_path, page(["  for (let i = -2; i < 12; i++) {"], other))
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    out = edit(tools, EDIT)
    assert "`old` is not in the file, but `new` already is (line 121):\n  121    for (let i = 0; i < 6; i++) {" in out
    assert "If you meant another place" in out and "  114    for (let i = -2; i < 12; i++) {" in out
    assert "do not read it again" in out and "project_read" not in out and "looks done" not in out
    # what the error shows is enough for the right call
    fixed = {**EDIT, "edits": [{"old": "  for (let i = -2; i < 12; i++) {", "new": "  for (let i = 0; i < 6; i++) {"}]}
    assert edit(tools, fixed).startswith("Saved as version")


def test_a_change_sent_twice_is_told_done_with_the_line_that_holds_it(tmp_path):
    store, token = project(tmp_path, page([LOOP]))
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    assert edit(tools, EDIT).startswith("Saved as version")
    out = edit(tools, EDIT)
    assert "but `new` already is (line 114):\n  114    for (let i = 0; i < 6; i++) {" in out
    assert "the change is already made: do not send it again" in out and "project_read" not in out


def test_a_plain_miss_still_shows_the_nearest_lines_and_a_far_miss_still_asks_for_a_read():
    src = page(["  for (let i = -2; i < 12; i++) {"])
    with pytest.raises(exactedit.EditError) as e:
        exactedit.apply(src, [{"old": OLD, "new": " for (let i = 0; i < 4; i++) {"}])
    assert "not in the file. The nearest lines are:\nlines 114-114:\n  114    for (let i = -2; i < 12; i++) {" in str(e.value)
    assert e.value.near == [(113, 114)]
    with pytest.raises(exactedit.EditError, match="nothing in it is close. Read the file again"):
        exactedit.apply("alpha\nbeta\n", [{"old": "zzzz qqqq 12345", "new": "x"}])


# ------------------------------------------------------------------ the loop: the same refusal again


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
        text = self.texts.pop(0) if self.texts else "Fini."
        return {"text": text, "completion_tokens": max(1, len(text) // 3), "prompt_tokens": len(prompt) // 3,
                "finish_reason": "stop"}  # fmt: skip


def loop_for(store, token, texts, tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None, context_tokens=0, max_tokens=1024, max_calls_per_step=6,
                 max_result_chars=24000)  # fmt: skip
    st: dict = {}
    live: dict = {}
    tools = codegit_tools.work_tools(store, token, lang="fr", cfg=cfg, state=st, live=live)
    llm = Model(texts)
    agent = Agent(llm, Tok(), cfg, confirm=lambda tool, args: True, hooks=Hooks(), extras=tools)
    loop = workmod.Loop(agent, {t.name: t for t in tools}, workmod.WorkPolicy(no_progress=99, end_gates=0), "fr",
                        False, st, {"token": token}, live, head=lambda: store.open(token).ref())  # fmt: skip
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Corrige les voitures."}]
    return loop, msgs, llm


def results(run) -> list[str]:
    return [str(m["content"]) for m in run.messages if m["role"] == "tool"]


READ = call("project_read", path="index.html")
SAME = call("project_edit", **EDIT)
FLUSH = call("project_edit", path="index.html", edits=[{"old": OLD.strip(), "new": NEW.strip()}], message=MESSAGE)


INDEX = "<!doctype html>\n<h1>Budget</h1>\n<main>Opérations</main>\n<script src='js/storage.js'></script>\n"
STORAGE = 'var STORAGE_KEY = "budget-entries-v1";\nvar storage = safeStorage();\n'
STORAGE_EDIT = {"old": "var storage = safeStorage();", "new": "const storage = safeStorage();"}
MISPLACED = {"path": "index.html", "edits": [STORAGE_EDIT], "message": "Ajuste le stockage"}


def budget(tmp_path, files=None):
    store = codegit_web.Store(tmp_path / "p", SECRET)
    token, repo = store.new("Budget", {"kind": "bird"})
    repo.commit({"index.html": INDEX.encode(), **(files or {"js/storage.js": STORAGE.encode()})}, "Crée la page")
    return store, token, repo


def test_wrong_file_hint_needs_a_separate_edit_and_never_redirects_a_batch(tmp_path):
    store, token, repo = budget(tmp_path)
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    tools["project_read"].run({"path": "js/storage.js"})
    before = repo.ref()
    out = edit(tools, {**MISPLACED, "edits": [{"old": "Budget", "new": "Dépenses"}, STORAGE_EDIT]})
    assert 'edit_failed: edit 2: `old` is not in the file' in out and '"js/storage.js", line 2' in out
    assert "separate project_edit" in out and "budget-entries" not in out
    assert repo.ref() == before and repo.files_at() == {"index.html": INDEX.encode(), "js/storage.js": STORAGE.encode()}
    assert edit(tools, {**MISPLACED, "path": "js/storage.js"}).startswith("Saved as version")
    assert repo.files_at()["index.html"] == INDEX.encode()
    assert repo.files_at()["js/storage.js"] == STORAGE.replace("var storage", "const storage").encode()


@pytest.mark.parametrize("case", ["unread", "stale", "hidden", "private", "binary", "duplicate", "several", "approximate"])
def test_no_wrong_file_hint_from_an_unverified_or_ambiguous_match(tmp_path, case):
    path = {"hidden": ".config/other.js", "private": "project.key"}.get(case, "other.js")
    data = STORAGE.encode()
    if case == "binary":
        data += b"\0"
    if case == "duplicate":
        data *= 2
    if case == "approximate":
        data = data.replace(b" = ", b"  =  ")
    files = {path: data}
    if case == "several":
        files["second.js"] = data
    store, token, repo = budget(tmp_path, files)
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    if case != "unread":
        for name in files:
            tools["project_read"].run({"path": name})
    if case == "stale":
        repo.commit({**repo.files_at(), path: data + b"// changed\n"}, "Nouvelle version")
    head = repo.ref()
    out = edit(tools, MISPLACED)
    assert "edit_failed" in out and "exact match" not in out and path not in out and repo.ref() == head


def test_wrong_file_rereads_only_skip_the_lines_still_shown_and_allow_a_correction(tmp_path):
    store, token, repo = budget(tmp_path)
    miss = call("project_edit", **MISPLACED)
    start = call("project_read", path="index.html", from_line=1, to_line=2)
    subset = call("project_read", path="index.html", from_line=2, to_line=2)
    fresh = call("project_read", path="index.html", from_line=2, to_line=3)
    fixed = call("project_edit", path="index.html", message="Ajoute le sélecteur",
                 edits=[{"old": "<main>", "new": "<select id='category'></select><main>"}])
    loop, msgs, _ = loop_for(store, token, [start, call("project_read", path="js/storage.js"), miss,
                                            subset, fresh, subset + "\n" + fixed, READ, "Fait."], tmp_path)
    run = loop.run(msgs)
    got = results(run)
    assert "js/storage.js" in got[2] and "Not read again" in got[3] and "Not read again" in got[5]
    assert len(got) == 8 and "Saved as version" in got[6] and "category" in got[7]
    reads = [s.arguments for s in run.steps if s.tool == "project_read"]
    assert [a.get("to_line") for a in reads] == [2, None, 3, None]
    assert repo.files_at()["js/storage.js"] == STORAGE.encode() and len(repo.log()) == 2


@pytest.mark.parametrize("reason", ["clipped", "compacted", "changed"])
def test_a_wrong_file_hint_does_not_hide_unseen_lines_or_another_revision(tmp_path, monkeypatch, reason):
    store, token, repo = budget(tmp_path)
    if reason == "clipped":
        monkeypatch.setattr(codegit_tools, "READ_LINES", 2)
    want = call("project_read", path="index.html", from_line=3, to_line=3)
    loop, msgs, llm = loop_for(store, token, [READ, call("project_read", path="js/storage.js"),
                                            call("project_edit", **MISPLACED), want, "Fait."], tmp_path)
    generate = llm.generate

    def before_next(*args, **kwargs):
        if len(llm.seen) == 3:
            if reason == "compacted":
                next(m for m in msgs if m["role"] == "tool")["content"] = workmod.CLEARED
            if reason == "changed":
                repo.commit({**repo.files_at(), "index.html": INDEX.replace("Opérations", "Dépenses").encode()}, "Titre")
        return generate(*args, **kwargs)

    llm.generate = before_next
    run = loop.run(msgs)
    assert ("Dépenses" if reason == "changed" else "Opérations") in results(run)[3]
    assert sum(s.tool == "project_read" for s in run.steps) == 3


def test_production_sequence_the_second_same_refusal_says_reading_again_changes_nothing(tmp_path):
    # what production logged at 20:45:58 - 20:46:06: edit refused, file read, the same edit, the edit flush left
    store, token = project(tmp_path, page(TWICE))
    loop, msgs, llm = loop_for(store, token, [READ, SAME, call("project_read", path="index.html", from_line=110, to_line=120),
                                              SAME, FLUSH, "Bloqué."], tmp_path)  # fmt: skip
    run = loop.run(msgs)
    got = results(run)
    first, second, third = got[1], got[3], got[4]
    assert "matches 2 times (lines 114, 117)" in first and "This is the same error" not in first and "STOP" not in first
    assert "This is the same error as your last project_edit call on index.html" in second
    assert "reading the file again, cannot give another result" in second and "STOP" not in second
    # the third, though typed with another spacing, is the same refusal: the stop directive, which sends nobody
    # back to read a file that did not change
    assert "STOP: project_edit failed 3 times with this same error. Do not send this call again." in third
    assert '"line"' in third and "it has not changed" in third and "read the file again (project_read)" not in third
    assert text_of(store, token) == page(TWICE)


def test_the_error_is_enough_to_get_it_right_at_the_second_call(tmp_path):
    store, token = project(tmp_path, page(TWICE))
    right = call("project_edit", path="index.html", edits=[{"old": OLD, "new": NEW, "line": 117}], message=MESSAGE)
    loop, msgs, llm = loop_for(store, token, [READ, SAME, right, "Fait."], tmp_path)
    run = loop.run(msgs)
    got = results(run)
    assert "matches 2 times" in got[1] and "Saved as version" in got[2] and run.stop_reason == "answer"
    assert text_of(store, token).split("\n")[116] == "  for (let i = 0; i < 6; i++) {"
    assert [s.tool for s in run.steps] == ["project_read", "project_edit", "project_edit"]


def test_the_same_refusal_a_fifth_time_ends_the_turn_and_a_success_clears_the_count(tmp_path):
    store, token = project(tmp_path, page(TWICE))
    loop, msgs, llm = loop_for(store, token, [READ, SAME, SAME, SAME, READ, SAME, SAME, SAME, "jamais lu"], tmp_path)
    run = loop.run(msgs)
    assert run.stop_reason == "stuck"
    assert [s.tool for s in run.steps].count("project_edit") == workmod.SAME_ERROR_END  # the sixth is never run
    assert "La même erreur revient (5 fois)" in llm.seen[-1]  # the wrap-up: say what blocks, ask one question
    # a success in between: the count starts again, and a refusal on another version of the file is not « the same »
    store, token = project(tmp_path / "b", page(TWICE))
    ok = call("project_edit", path="index.html", edits=[{"old": "    road(i);", "new": "    route(i);"}], message="Renomme")
    loop, msgs, llm = loop_for(store, token, [READ, SAME, ok, SAME, SAME, "Fini."], tmp_path / "b")
    got = results(loop.run(msgs))
    assert "This is the same error" not in got[3] and "This is the same error" in got[4] and "STOP" not in got[4]


def test_a_refusal_that_asks_for_a_read_is_not_told_that_reading_is_useless(tmp_path):
    # never read: the right next call IS project_read, and after it the edit applies
    store, token = project(tmp_path, page([LOOP]))
    loop, msgs, llm = loop_for(store, token, [SAME, READ, SAME, "Fait."], tmp_path)
    got = results(loop.run(msgs))
    assert "you have not read it" in got[0] and "Saved as version" in got[2]


def test_the_tool_says_how_to_settle_several_matches_and_its_example_is_valid(tmp_path):
    store, token = project(tmp_path, page([LOOP]))
    tool = tools_of(store, token)["project_edit"]
    item = tool.parameters["properties"]["edits"]["items"]
    assert item["properties"]["line"] == {"type": "integer", "minimum": 1} and item["required"] == ["old", "new"]
    assert "`line` gives the line number of the one to change" in tool.schema["function"]["description"]
    assert extras.validate(tool, codegit_tools.EXAMPLES["project_edit"])[1] is None
    assert extras.validate(tool, {**EDIT, "edits": [{"old": "a", "new": "b", "line": 0}]})[1]  # lines start at 1


# ------------------------------------------------------------------ a page that opens on its end state


CHECKS = [
    {"name": "Une collision arrête la voiture", "steps": [{"do": "press", "key": "ArrowUp", "times": 10},
                                                          {"do": "wait", "ms": 1500}], "expect": {"text": "COLLISION"}},
    {"name": "Le score est affiché", "steps": [{"do": "wait", "ms": 500}], "expect": {"text": "Score"}},
    {"name": "Avancer change la vitesse", "steps": [{"do": "press", "key": "ArrowUp", "times": 5}],
     "expect": {"text": "km/h", "changed": True}},
]  # fmt: skip
AT_LOAD = "Score: 0 Vitesse: 0 km/h COLLISION"


def answer(rows):
    return {"ok": True, "duration_ms": 4000, "accept": rows}


def row(name, at_start, passed=True):
    return {"name": name, "ran": True, "pass": passed, "why": "",
            "facts": {"text_before": AT_LOAD, "text_at_start": at_start, "text_after": AT_LOAD}}  # fmt: skip


def test_a_check_that_acts_and_waits_for_a_text_already_there_at_load_is_not_a_pass():
    got = acceptance.parse(answer([row(c["name"], True) for c in CHECKS]), checks=acceptance.clean(CHECKS))
    collision, score, speed = got.outcomes
    assert not collision.passed and collision.vacuous
    assert "« COLLISION » was already on the page before the first step" in collision.why
    assert "the page starts in it with no input: fix the page's start" in collision.why
    assert score.passed and speed.passed  # a check that only waits, or that also expects a change, stays as it is
    assert got.passed == 2 and not got.ok and got.as_dict()["failed"] == ["Une collision arrête la voiture"]
    lines = got.lines()
    assert "- acceptance check « Une collision arrête la voiture » proves nothing: the text « COLLISION »" in lines
    assert lines.count("Page text at load, before any input: « Score: 0 Vitesse: 0 km/h COLLISION »") == 1
    assert "must not open on an end or a failure (game over, collision, lost, an error)" in lines
    # the text appeared because of the steps: a pass, as before
    fine = acceptance.parse(answer([row(CHECKS[0]["name"], False)]), checks=acceptance.clean(CHECKS[:1]))
    assert fine.ok and not fine.outcomes[0].vacuous


def test_a_runner_that_sends_no_such_fact_is_read_as_before():
    old = {"name": "ok", "ran": True, "pass": True, "facts": {"text_after": "Score"}}
    got = acceptance.parse(answer([old]), checks=acceptance.clean(CHECKS[:1]))
    assert got.ok and "Page text at load" not in got.lines()
    assert acceptance.parse(answer([row("x", True)])).ok  # no check known for the row: nothing is judged vacuous


def test_the_failed_check_guidance_follows_a_check_that_proves_nothing():
    got = acceptance.parse(answer([row(CHECKS[0]["name"], True)]), checks=acceptance.clean(CHECKS[:1]))
    assert got.failures() and "decide which before you change" in canvas_work.ON_FAILED


# ------------------------------------------------------------------ the page at load, seen without a new runner


class LoadRunner:
    """Bird Runner v10 as deployed (no ``text_before``): every check, the harness's own probe included, is played on
    a fresh load and reports ``text_after``. ``at_load``: the page's text with no input; ``after``: with the steps."""

    def __init__(self, at_load: str, after: str, probe_timed: bool = False):
        self.at_load, self.after, self.probe_timed, self.calls = at_load, after, probe_timed, []

    def post(self, url, json=None, **kw):
        self.calls.append([c["name"] for c in json["accept"]])
        rows = []
        for c in json["accept"]:
            idle = not any(s["do"] != "wait" for s in c["steps"])
            text = self.at_load if idle else self.after
            want = (c.get("expect") or {}).get("text")
            timed = self.probe_timed and c["name"] == acceptance.AT_LOAD_CHECK["name"]
            rows.append({"name": c["name"], "ran": not timed, "pass": not timed and (not want or want in text),
                         "timeout": timed, "why": "", "facts": {} if timed else {"text_after": text}})  # fmt: skip

        class R:
            status_code = 200

            @staticmethod
            def json():
                return {"ok": True, "accept": rows, "duration_ms": 6000}

        return R()


@pytest.fixture
def runner_cfg(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(acceptance, "offered", lambda cfg, client=None: (True, ""))
    return SimpleNamespace(runner_url="http://runner.test", runner_token="t" * 24, conversation_id="c1")


def play(cfg, fake, checks=CHECKS):
    doc = canvas_work.page_doc({"index.html": "<!doctype html><html><body><canvas></canvas></body></html>"})
    return acceptance.run(cfg, doc, ("<html></html>", "default-src 'none'"), checks, session="s", client=fake)


def test_the_page_at_load_comes_from_a_check_of_the_harness_with_the_runner_as_deployed(runner_cfg):
    acting = [CHECKS[0], CHECKS[2]]  # every check presses a key: nothing of the model's shows the page untouched
    fake = LoadRunner(at_load=AT_LOAD, after="Score: 40 Vitesse: 0 km/h COLLISION")
    got = play(runner_cfg, fake, acting)
    # the model's checks, then the probe in a call of its own (never with them: it would take their time); it is
    # never one of the outcomes the model or the page see
    assert fake.calls == [[c["name"] for c in acting], [acceptance.AT_LOAD_CHECK["name"]]]
    assert [o.name for o in got.outcomes] == [c["name"] for c in acting] and got.as_dict()["total"] == 2
    collision, speed = got.outcomes
    assert collision.vacuous and not collision.passed and collision.facts["text_at_start"] is True
    assert "« COLLISION » was already on the page before the first step" in collision.why
    assert speed.passed and not got.ok
    assert got.lines().count(f"Page text at load, before any input: « {AT_LOAD} »") == 1
    # the same checks on a page that starts well: the keys cause the collision, the check proves it
    good = play(runner_cfg, LoadRunner(at_load="Score: 0 Vitesse: 0 km/h", after="Score: 0 Vitesse: 9 km/h COLLISION"),
                acting)  # fmt: skip
    assert good.ok and good.outcomes[0].facts["text_at_start"] is False and not good.outcomes[0].vacuous


def test_a_check_of_the_model_that_only_waits_shows_the_page_untouched_and_no_probe_is_added(runner_cfg):
    fake = LoadRunner(at_load=AT_LOAD, after="Score: 40 Vitesse: 0 km/h COLLISION")
    got = play(runner_cfg, fake)  # « Le score est affiché » only waits
    assert fake.calls == [[c["name"] for c in CHECKS]]
    collision, score, speed = got.outcomes
    assert collision.vacuous and score.passed and speed.passed
    assert got.lines().count(f"Page text at load, before any input: « {AT_LOAD} »") == 1


def test_a_long_wait_is_not_the_page_at_load_and_another_page_is_not_judged_by_the_entry(runner_cfg):
    # review 12/12/2026: three waits of 1.5 s with no input are not « at load » (an idle snake has reached its
    # wall by then): the harness's own probe is played instead
    idle = {"name": "Le jeu tourne seul", "steps": [{"do": "wait", "ms": 1500}] * 3, "expect": {"moving": True}}
    fake = LoadRunner(at_load=AT_LOAD, after=AT_LOAD)
    got = play(runner_cfg, fake, [idle, CHECKS[0]])
    assert fake.calls == [[idle["name"], CHECKS[0]["name"]], [acceptance.AT_LOAD_CHECK["name"]]]
    assert got.outcomes[1].vacuous and got.lines().count(f"Page text at load, before any input: « {AT_LOAD} »") == 1
    assert acceptance._untouched(acceptance.clean([CHECKS[1]])[0]) and not acceptance._untouched(acceptance.clean([idle])[0])
    # a check on another page of a site: the entry page's text says nothing about it
    other = {**CHECKS[0], "name": "Commander", "page": "commande.html"}
    got = play(runner_cfg, LoadRunner(at_load=AT_LOAD, after=AT_LOAD), [CHECKS[1], other])
    score, order = got.outcomes
    assert score.facts["text_before"] == AT_LOAD and "text_before" not in order.facts
    assert order.passed and not order.vacuous


def test_no_probe_on_a_page_too_heavy_for_the_checks_and_no_fact_when_the_probe_was_not_played(runner_cfg):
    class Heavy(LoadRunner):  # time for one check a call, as a three.js page in software WebGL
        def post(self, url, json=None, **kw):
            r = super().post(url, json=json, **kw)
            rows = r.json()["accept"]
            for row in rows[1:]:
                # check_page.cjs returns before loading this page, with no observations.
                row.update(ran=False, timeout=True, why="not run: the check's time was spent", facts={}, **{"pass": False})
            return type("R", (), {"status_code": 200, "json": staticmethod(lambda: {"ok": True, "accept": rows})})()

    acting = [CHECKS[0], CHECKS[2], {**CHECKS[2], "name": "Freiner"}]
    heavy = Heavy(at_load=AT_LOAD, after=AT_LOAD)
    got = play(runner_cfg, heavy, acting)
    assert len(heavy.calls) == acceptance.ROUNDS and acceptance.AT_LOAD_CHECK["name"] not in sum(heavy.calls, [])
    assert "Page text at load" not in got.lines()
    timed = play(runner_cfg, LoadRunner(at_load=AT_LOAD, after=AT_LOAD, probe_timed=True), [CHECKS[0], CHECKS[2]])
    assert timed.passed == 2 and "Page text at load" not in timed.lines()
    assert all("text_before" not in o.facts for o in timed.outcomes)


def test_a_runner_that_sends_its_own_fact_wins_over_the_probe(runner_cfg):
    class Own(LoadRunner):
        def post(self, url, json=None, **kw):
            r = super().post(url, json=json, **kw)
            rows = r.json()["accept"]
            rows[-1]["facts"].update(text_before="Prêt", text_at_start=False)
            return type("R", (), {"status_code": 200, "json": staticmethod(lambda: {"ok": True, "accept": rows})})()

    got = play(runner_cfg, Own(at_load=AT_LOAD, after=AT_LOAD), CHECKS[:1])
    assert got.ok and got.outcomes[0].facts["text_before"] == "Prêt"


# ------------------------------------------------------------------ the card: Bird's own project, not a remote server


def test_a_failed_project_edit_card_is_never_a_remote_server_and_asks_nothing_it_did_not_ask():
    from birds.harness.agent import Step
    from birds.web.backends import HarnessBackend

    with pytest.raises(exactedit.EditError) as e:
        exactedit.apply(page(TWICE), [{"old": OLD, "new": NEW}])
    studio = {"server": "Projet · Mini GTA 3D", "tool": "project_edit", "title": "Modifier (commit)", "project": True}
    for decision, asked in (("allow", False), ("confirmed", True)):
        step = Step(generation=0, tool="project_edit", arguments=EDIT)
        step.decision, step.error = decision, f"edit_failed: {e.value}"
        step.info = {"studio": dict(studio)}
        ev = HarnessBackend._step_event(1, step, "fr")
        data = ev.data if hasattr(ev, "data") else ev
        text = json.dumps(data, ensure_ascii=False, default=str)
        assert ("\"asked\": true" in text) is asked
        assert "Résultat reçu de" not in text and "rien d'autre n'a été fait" not in text
        assert "apparaît 2 fois dans index.html" in text


# ------------------------------------------------------------------ the same failed check after every change


def page_checker(st: dict, store, token, problems):
    """check_page as the loop sees it: it records ``last_page`` for the version it looked at (canvas_work)."""

    def run(args):
        ok = problems(text_of(store, token)) == []
        st["last_page"] = {"checked": True, "ok": ok, "head": store.open(token).ref(),
                           "problems": problems(text_of(store, token))}  # fmt: skip
        return "Page index.html checked in a browser." + ("" if ok else " Problems to fix:\n- " + "\n- ".join(
            problems(text_of(store, token))))  # fmt: skip

    schema = {"type": "function", "function": {"name": "check_page", "description": "Check the page.",
                                               "parameters": {"type": "object", "properties": {}}}}  # fmt: skip
    return extras.ExtraTool("check_page", schema, run, read_only=True, origin="project", risk="read")


def loop_with_check(store, token, texts, tmp_path, problems):
    loop, msgs, llm = loop_for(store, token, texts, tmp_path)
    loop.tools["check_page"] = page_checker(loop.project, store, token, problems)
    return loop, msgs, llm


STUCK = ["acceptance check « Le jeu tourne tout seul » failed: the text « COLLISION » is still on the page after the "
         "steps (page text then: « Vitesse : 0 km/h COLLISION »)"]  # fmt: skip
CHECK = call("check_page")


def nudge(z: int) -> str:
    return call("project_edit", path="index.html", edits=[{"old": f"  state.z = {z - 16};", "new": f"  state.z = {z};"}],
                message="Départ plus loin")  # fmt: skip


def test_the_same_failed_check_after_each_change_says_the_changes_miss_the_cause_then_ends(tmp_path):
    # the micro measure's « before » run: the start moved 16 units further, 15 times, the check failing alike
    store, token = project(tmp_path, page([LOOP], extra=["  state.z = 0;"]))
    texts = [READ, CHECK] + [x for z in range(16, 16 * 9, 16) for x in (nudge(z), CHECK)] + ["Bloqué."]
    loop, msgs, llm = loop_with_check(store, token, texts, tmp_path, lambda text: STUCK)
    run = loop.run(msgs)
    checks = [r for r in results(run) if "Page index.html checked" in r]
    assert "exactly the same problems" not in checks[0] + checks[1]
    assert "The page check found exactly the same problems after each of your last 2 changes" in checks[2]
    assert "One more change that leaves it as it is ends the turn" in checks[4]
    assert run.stop_reason == "no_progress" and len(checks) == workmod.SAME_FAIL_AT[1]
    assert "Le travail n'avance plus" in llm.seen[-1]


def test_a_check_whose_problems_move_or_pass_is_never_told_it_misses_the_cause(tmp_path):
    store, token = project(tmp_path, page([LOOP], extra=["  state.z = 0;"]))
    texts = [READ, CHECK] + [x for z in range(16, 16 * 6, 16) for x in (nudge(z), CHECK)] + ["Fait."]

    def moving(text):  # each change moves the failure: work in progress, never « the same problems »
        z = next(int(x.split("=")[1].strip(" ;")) for x in text.split("\n") if "state.z =" in x)
        return [] if z >= 80 else [f"the car is at z = {z}, the road starts at 80"]

    loop, msgs, llm = loop_with_check(store, token, texts, tmp_path, moving)
    run = loop.run(msgs)
    assert not any("exactly the same problems" in r for r in results(run)) and run.stop_reason == "answer"


def test_saved_edits_report_positions_without_echoing_adjacent_source(tmp_path):
    store, token = project(tmp_path, page([LOOP], ["// adjacent private context", "// remove me"]))
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    original = text_of(store, token).splitlines()
    out = edit(tools, {**EDIT, "edits": [
        {"old": "// remove me\n", "new": ""},
        {"old": "const v1 =", "new": "// marker\n  const v1 ="},
        {"old": "i < 14", "new": "i < 6"},
    ]})
    current = text_of(store, token).splitlines()
    assert out.startswith("Saved as version")
    assert "// adjacent private context" not in out
    assert f"original line {original.index('// remove me') + 1}: deletion" in out
    position = next(i for i, row in enumerate(current, 1) if "i < 6" in row)
    assert f"+ {position}: i < 6" in out
    assert "// remove me" not in current


def test_large_saved_edit_has_bounded_numbered_feedback(tmp_path):
    store, token = project(tmp_path, page([LOOP]))
    tools = tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    lines = "\n".join(f"// new fragment {i}" for i in range(120))
    out = edit(tools, {**EDIT, "edits": [{"old": LOOP, "new": lines + "\n" + NEW}]})
    assert out.startswith("Saved as version")
    assert "+ 114: // new fragment 0" in out
    assert "clipped" in out and len(out) < 1200
    assert "// new fragment 119" in text_of(store, token)
