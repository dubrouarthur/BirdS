"""Background commands in Bird's work loop (birds/web/codegit_tools.py, birds/canvas/work.py; Bird Runner v8): a
long command started in the background returns at once with an id, its output is read by pages, it is stopped,
the model is told when it ends, a foreground run shares its machine, and no task outlives its turn. An older runner
keeps the feature off. A scripted model plays the 35B; the runner is this machine in a temporary folder (the real
service is covered by tests/test_runner_bg.py). Idea from Kimi Code's background tasks (MIT)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import time
import zipfile
from pathlib import Path

import pytest

from birds.canvas import work as workmod
from birds.harness import guard, runner
from birds.harness.agent import Agent, Hooks
from birds.harness.config import Config
from birds.web import codegit_tools, codegit_web

SECRET = b"s" * 32
OFFER = {"max_s": 60, "per_session": 2, "join": True}


@pytest.fixture
def project(tmp_path):
    store = codegit_web.Store(tmp_path / "p", SECRET)
    token, repo = store.new("Démo", {"kind": "zip"})
    repo.commit({"calc.py": b"def total(a, b):\n    return a + b\n", "index.html": b"<h1>Calc</h1>\n"}, "Importe")
    return store, token, repo


class BgRunner:
    """Bird Runner v8 as far as the work tools use it: the project unzipped in a folder, foreground runs and
    background tasks run there with this machine's shell."""

    def __init__(self, root: Path):
        self.root, self.zip, self.calls, self.tasks, self.joins = root, b"", [], {}, []

    def _sync(self) -> Path:
        folder = self.root / "project"
        folder.mkdir(parents=True, exist_ok=True)
        zipfile.ZipFile(io.BytesIO(self.zip)).extractall(folder)
        return folder

    def put_file(self, cfg, session, name, data):
        self.zip = data

    def execute(self, cfg, code, *, kind="python", timeout=10.0, session="", on_output=None, client=None, join=""):
        command = code.split(" && cd project && ", 1)[1]
        self.calls.append(command)
        self.joins.append(join)
        if join and self.tasks[join]["p"].poll() is not None:
            raise runner.RunnerError("the remote computer could not run the code (this background task is not running)")
        p = subprocess.run(command, shell=True, cwd=self._sync(), capture_output=True, text=True, timeout=30)
        return {"exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr, "timed_out": False}

    def background(self, cfg, session, action, client=None, **kw):
        if action == "start":
            command = kw["code"].split(" && cd project && ", 1)[1]
            tid = f"b{len(self.tasks) + 1:08x}"
            out = self.root / f"{tid}.log"
            p = subprocess.Popen(command, shell=True, cwd=self._sync(), stdout=out.open("wb"),
                                 stderr=subprocess.STDOUT, start_new_session=True)  # fmt: skip
            self.tasks[tid] = {"p": p, "log": out, "stopped": False, "timeout": kw.get("timeout")}
            return {"ok": True, "id": tid, "status": "running"}
        t = self.tasks.get(kw.get("id"))
        if t is None:
            raise runner.RunnerError("the remote computer could not read the background task (not_found)")
        if action == "stop" and t["p"].poll() is None:
            os.killpg(t["p"].pid, 9)
            t["p"].wait()
            t["stopped"] = True
        code = t["p"].poll()
        status = "running" if code is None else "stopped" if t["stopped"] else "done"
        data = t["log"].read_bytes()
        off = kw.get("offset")
        start = len(data) - min(len(data), kw.get("limit") or 64000) if off is None else min(off, len(data))
        chunk = data[start : start + (kw.get("limit") or 64000)]
        return {"ok": True, "id": kw["id"], "status": status, "exit_code": None if status != "done" else code,
                "text": chunk.decode(), "offset": start, "next": start + len(chunk), "size": len(data),
                "dropped": 0, "duration_ms": 1200}  # fmt: skip

    def close(self):
        for t in self.tasks.values():
            if t["p"].poll() is None:
                os.killpg(t["p"].pid, 9)
                t["p"].wait()


class RCfg:
    runner_url, runner_token, python_wall_s, runner_wall_s, cache_salt = "https://runner.example", "t" * 30, 20, 60, "s"
    runner_out_chars, runner_err_chars = 4000, 1500


@pytest.fixture
def bg_runner(tmp_path, monkeypatch):
    fr = BgRunner(tmp_path / "runner")
    for name in ("put_file", "execute", "background"):
        monkeypatch.setattr(runner, name, getattr(fr, name))
    monkeypatch.setattr(runner, "background_offered", lambda cfg, client=None: dict(OFFER))
    monkeypatch.setattr(codegit_tools, "_sleep", lambda s: time.sleep(min(s, 0.2)))
    monkeypatch.delenv("BIRD_WORK_BG", raising=False)
    yield fr
    fr.close()


def tools_of(store, token, cfg=None, state=None, live=None):
    return {t.name: t for t in codegit_tools.work_tools(store, token, lang="fr", cfg=cfg, state=state, live=live)}


def until_done(tool, tid, tries=40):
    for _ in range(tries):
        out = tool.run({"id": tid, "wait_s": 1})
        if "running for" not in out:
            return out
    return out


def test_an_old_runner_or_the_switch_keeps_background_off(project, monkeypatch, tmp_path):
    store, token, _ = project
    monkeypatch.setattr(runner, "background_offered", lambda cfg, client=None: None)  # a v7 runner
    tools = tools_of(store, token, cfg=RCfg(), state={}, live={})
    props = tools["project_run"].schema["function"]["parameters"]["properties"]
    assert "project_stop" not in tools and "background" not in props
    # the whole output of a cut run is still read by pages (r…), never a background task's (b…)
    pattern = tools["project_output"].schema["function"]["parameters"]["properties"]["id"]["pattern"]
    assert pattern == "^r[0-9]{1,5}$"
    monkeypatch.setattr(runner, "background_offered", lambda cfg, client=None: dict(OFFER))
    monkeypatch.setenv("BIRD_WORK_BG", "0")
    assert "project_stop" not in tools_of(store, token, cfg=RCfg(), state={}, live={})


def test_a_long_output_is_kept_whole_and_read_by_pages(project, bg_runner, monkeypatch):
    store, token, _ = project
    monkeypatch.setattr(runner, "background_offered", lambda cfg, client=None: None)
    st: dict = {}
    tools = tools_of(store, token, cfg=RCfg(), state=st, live={})
    long_cmd = "for i in $(seq 1 2000); do echo \"line $i\"; done; echo 'FAILED test_x.py::test_a' >&2; exit 1"
    out = tools["project_run"].run({"command": long_cmd})
    # the model's view keeps both ends, and says exactly where the cut part is read
    assert "line 1\n" in out and "line 2000" in out and "[exit code 1]" in out
    cut = out.split("characters cut here: project_output ", 1)[1].split(" …]", 1)[0]
    pointer = json.loads(cut)
    assert pointer["id"] == "r1" and pointer["offset"] == 4000 // 3
    assert 'the whole output is kept: read it by pages with project_output {"id": "r1"}' in out
    page = tools["project_output"].run(pointer)
    whole = st["outputs"]["r1"]["text"]
    assert page.split(":\n", 1)[1].startswith(whole[pointer["offset"] : pointer["offset"] + 50])
    assert f"{pointer['offset']}-{pointer['offset'] + 4000} shown" in page and "more characters" in page
    # without offset: the next unread page, from the start, then on
    first = tools["project_output"].run({"id": "r1"})
    assert "0-4000 shown" in first and "line 1\n" in first
    second = tools["project_output"].run({"id": "r1"})
    assert "4000-8000 shown" in second
    # the stderr of the run is in the whole output too
    assert "[stderr]\nFAILED test_x.py::test_a" in whole
    # only the newest are kept (the turn's state travels with a continuation)
    for _ in range(2):
        tools["project_run"].run({"command": long_cmd})
    assert list(st["outputs"]) == ["r2", "r3"]
    with pytest.raises(guard.ToolError, match="no longer kept"):
        tools["project_output"].run({"id": "r1"})
    with pytest.raises(guard.ToolError, match="does not exist"):
        tools["project_output"].run({"id": "r9"})
    # a short output keeps nothing aside
    short = tools["project_run"].run({"command": "echo ok"})
    assert "project_output" not in short and list(st["outputs"]) == ["r2", "r3"]


def test_the_runner_says_whether_it_runs_background_tasks(monkeypatch):
    calls = []

    def health(cfg, client=None):
        calls.append(1)
        return {"version": 8, "background": dict(OFFER)} if len(calls) > 1 else None

    monkeypatch.setattr(runner, "health", health)
    monkeypatch.setattr(runner, "_FEATURES", {})
    assert runner.background_offered(RCfg()) is None  # asleep: asked again next time, never remembered « without »
    assert runner.background_offered(RCfg()) == OFFER and runner.background_offered(RCfg()) == OFFER
    assert len(calls) == 2  # then kept a while
    monkeypatch.setattr(runner, "_FEATURES", {})
    monkeypatch.setattr(runner, "health", lambda cfg, client=None: {"version": 7, "browser": True})
    assert runner.background_offered(RCfg()) is None


def test_a_background_task_starts_is_read_by_pages_and_is_stopped(project, bg_runner):
    store, token, _ = project
    st, live = {}, {}
    events = []
    live["emit"] = events.append
    tools = tools_of(store, token, cfg=RCfg(), state=st, live=live)
    assert tools["project_output"].kind == "read" and tools["project_stop"].kind == "read"
    run = tools["project_run"]
    out = run.run({"command": "for i in 1 2 3; do echo line-$i; done; sleep 30", "background": True})
    tid = st["bg"] and next(iter(st["bg"]))
    assert f"task {tid}" in out and "project_output" in out
    card = run.after()
    assert card["widget"]["type"] == "terminal" and card["widget"]["bg"] == {"id": tid, "status": "running"}
    assert events[-1]["type"] == "bg_task" and events[-1]["status"] == "running"
    got = tools["project_output"].run({"id": tid, "wait_s": 3})
    assert "running for" in got and "line-1" in got and "line-3" in got
    again = tools["project_output"].run({"id": tid})
    assert "nothing new" in again and "it still runs" in again  # the next page: only what is new
    first = tools["project_output"].run({"id": tid, "offset": 7})
    assert first.split(":\n", 1)[1].startswith("line-2")  # a page from an offset, the cursor left where it was
    # a foreground run shares the task's machine while it runs (its loopback: a server it started)
    run.run({"command": "echo hi"})
    assert bg_runner.joins[-1] == tid
    stopped = tools["project_stop"].run({"id": tid})
    assert "stopped after" in stopped and "line-3" in stopped and st["bg"][tid]["status"] == "stopped"
    run.run({"command": "echo after"})
    assert bg_runner.joins[-1] == ""  # nothing runs: the run is on its own
    with pytest.raises(guard.ToolError, match="not_found"):
        tools["project_output"].run({"id": "b99999999"})


def test_limits_per_turn(project, bg_runner, monkeypatch):
    store, token, _ = project
    st = {}
    tools = tools_of(store, token, cfg=RCfg(), state=st, live={})
    for _ in range(codegit_tools.BG_RUNNING_MAX):
        tools["project_run"].run({"command": "sleep 30", "background": True})
    with pytest.raises(guard.ToolError, match="bg_full.*project_stop"):
        tools["project_run"].run({"command": "sleep 30", "background": True})
    # the time asked is bounded by the runner's own ceiling
    for tid in list(st["bg"]):
        tools["project_stop"].run({"id": tid})
    tools["project_run"].run({"command": "sleep 30", "background": True, "timeout_s": 500})
    assert bg_runner.tasks[list(st["bg"])[-1]]["timeout"] == OFFER["max_s"]


# ------------------------------------------------------------------ in the loop


def call(name: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


class Scripted:
    def __init__(self, texts, before=None):
        self.texts, self.prompts, self.before = list(texts), [], before

    def generate(self, prompt, max_tokens, stop=None, **kw):
        if self.before:
            self.before(len(self.prompts))
        self.prompts.append(prompt)
        text = self.texts.pop(0) if self.texts else "Fini."
        return {"text": text, "completion_tokens": 20, "prompt_tokens": 100, "finish_reason": "stop"}


class Tok:
    def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        return json.dumps([{"role": m["role"], "content": m.get("content")} for m in msgs], ensure_ascii=False)[-4000:]


def loop_for(store, token, texts, tmp_path, policy=None, before=None):
    cfg = Config(workspace=tmp_path, audit_file=None, runner_url=RCfg.runner_url, runner_token=RCfg.runner_token,
                 runner_wall_s=60, runner_kind="shared")  # fmt: skip
    st: dict = {}
    live: dict = {}
    tools = codegit_tools.work_tools(store, token, lang="fr", cfg=cfg, state=st, live=live)
    agent = Agent(Scripted(texts, before), Tok(), cfg, confirm=lambda tool, args: True, hooks=Hooks(), extras=tools)
    loop = workmod.Loop(agent, {t.name: t for t in tools}, policy or workmod.WorkPolicy(end_gates=0), "fr", False, st,
                        {"token": token}, live, head=lambda: store.open(token).ref())  # fmt: skip
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Lance le serveur et vérifie la page."}]
    return loop, msgs


def test_the_model_is_told_when_a_task_ends_and_none_outlives_the_turn(project, bg_runner, tmp_path):
    store, token, _ = project
    texts = [
        call("project_run", command="echo built; exit 3", background=True),
        call("project_run", command="echo serving; sleep 30", background=True),
        call("project_search", text="total"),
        call("project_read", path="calc.py"),
        "Le build a échoué (code 3) ; le serveur tournait.",
    ]

    def settle(i):
        if i == 2:  # the first task has ended by the third generation
            bg_runner.tasks["b00000001"]["p"].wait(timeout=10)
            # The second process may still be starting when this scripted turn ends.
            second = bg_runner.tasks["b00000002"]
            deadline = time.monotonic() + 5
            while not second["log"].stat().st_size and second["p"].poll() is None and time.monotonic() < deadline:
                time.sleep(0.01)

    loop, msgs = loop_for(store, token, texts, tmp_path, before=settle)
    run = loop.run(msgs)
    assert run.stop_reason == "answer"
    notes = [m["content"] for m in run.messages if m["role"] == "user" and "arrière-plan" in str(m["content"])]
    assert len(notes) == 1 and workmod.HARNESS_OPEN in notes[0]
    assert "b00000001" in notes[0] and "exit code 3" in notes[0] and "b00000002" not in notes[0]
    # the turn's end: the server still running was stopped, and its card says so
    assert loop.project["bg"]["b00000002"]["status"] == "stopped"
    assert bg_runner.tasks["b00000002"]["p"].poll() is not None
    cards = [s.info["widget"] for s in run.steps if (s.info.get("widget") or {}).get("bg")]
    assert [c["bg"]["status"] for c in cards] == ["done", "stopped"] and cards[0]["exit_code"] == 3
    assert [c["runner_kind"] for c in cards] == ["shared", "shared"]
    assert "built" in cards[0]["stdout"] and "serving" in cards[1]["stdout"]


def test_a_stopped_turn_stops_its_tasks_too(project, bg_runner, tmp_path):
    store, token, _ = project
    import threading

    hooks = Hooks(cancel=threading.Event())
    texts = [call("project_run", command="sleep 30", background=True), call("project_search", text="x")]

    def stop(i):
        if i == 1:
            hooks.cancel.set()

    loop, msgs = loop_for(store, token, texts, tmp_path, before=stop)
    loop.agent.hooks = hooks
    run = loop.run(msgs)
    assert run.stop_reason == "stopped" and all(t["p"].poll() is not None for t in bg_runner.tasks.values())


def test_a_wait_counts_in_the_calls_time():
    loop = workmod.Loop(type("A", (), {"cfg": RCfg()})(), {}, workmod.WorkPolicy(), "fr")
    out = codegit_tools.ExtraTool("project_output", {}, lambda a: "", risk="read")
    run = codegit_tools.ExtraTool("project_run", {}, lambda a: "", risk="exec")
    assert loop._call_time(out, {"wait_s": 20}) == 30.0 and loop._call_time(run, {"background": True}) == 30.0
    assert loop._call_time(run, {}) == 70.0
