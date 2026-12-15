"""The project's machine as the agent's executor (plan docs/audit/2026-12-11/qwencode-atelier-PLAN.md § 2-3, lot P5a;
docs/ATELIER.md « Exécuteur »).

A ``Workspace`` is ONE project's working copy on its machine, for the tools of one turn. Bird's git stays the truth
(``birds/envs/sync.py``): before each command the copy is brought to the project's head (a delta; everything once on a
new machine, or when the machine says its copy is not the expected one), after it what the command wrote in
``project/`` is taken back as one commit « Commande : `…` ». The machine is a cache: lost, the next call prepares
another one (the Atelier manager: a warm machine from the pool, else a new one) and sends the project again.

    ws = Workspace(manager_connect(manager, owner, project), session=route.session_for(key, owner, project),
                   store=codegit_store, token=project_token, state=turn_state.setdefault("atelier", {}),
                   heartbeat=lambda: manager.heartbeat(owner, project))
    ws.run("pytest -q", timeout_s=120, on_output=print)        # foreground, streamed, synced both ways
    tid = ws.start("npm run dev", directory="app")              # background task (the runner's /v1/bg)
    ws.read(tid, wait_s=5); ws.fetch(5173, "/", tid); ws.screenshot("http://127.0.0.1:5173/", tid=tid)
    ws.stop(tid)                                                # stopped, then what it wrote is taken
    ws.convert("rapport.md", "rapport.pdf")                     # bird-convert, the result committed and checked

Every runner call goes to the machine's runner (``birds/harness/runner.py``: /v1/exec, /v1/files, /v1/file, /v1/bg,
/healthz), under the session's jail: no network but the package registries, its own uid, its own namespaces. Nothing
here runs as root on the machine (``RailwayDriver.exec`` is for Bird's own maintenance only).

A long command keeps its machine: ``heartbeat`` (the manager's) wraps every runner call. The state of the copy and
of the turn's background tasks lives in ``state`` (plain JSON: the turn saves it with its own).
"""

from __future__ import annotations

import contextlib
import json
import re
import shlex
import struct
import time
import urllib.parse
from dataclasses import dataclass, field

from birds.canvas import gitrepo
from birds.envs import sync
from birds.harness import runner
from birds.workshop import project_shell

TASK_ID = re.compile(r"^b[0-9a-f]{8}$")
SHOT_NAME = "bird_shot.png"
FETCH_NAME = "bird_fetch.bin"
OWN_NAMES = frozenset({sync.PUSH_NAME, sync.HARVEST_JSON, sync.HARVEST_ZIP, SHOT_NAME, FETCH_NAME})
TOOLBOX_JSON = "/opt/bird-atelier/toolbox.json"
BG_DEFAULT_S = 1800  # a background task's time limit unless asked (the Atelier's runner allows 7 200 s)
FILE_PORT = 47613  # where a project file is served for its picture (a run's own loopback, never shared)
FETCH_MAX = 4_000_000  # bytes of one page fetched from a dev server (a preview)
SHOT_MAX = 6_000_000  # bytes of one screenshot
LOOPBACK = re.compile(r"^http://(?:127\.0\.0\.1|localhost):(\d{2,5})(/[^\s\"'`\\]*)?$")
PNG_SIG = b"\x89PNG\r\n\x1a\n"
# what a converted file must start with (the harness checks the bytes, never the command's word)
MAGIC = {".pdf": (b"%PDF-",), ".png": (PNG_SIG,), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",),
         ".gif": (b"GIF87a", b"GIF89a"), ".webp": (b"RIFF",), ".docx": (b"PK\x03\x04",), ".xlsx": (b"PK\x03\x04",),
         ".pptx": (b"PK\x03\x04",), ".odt": (b"PK\x03\x04",), ".ods": (b"PK\x03\x04",), ".odp": (b"PK\x03\x04",),
         ".epub": (b"PK\x03\x04",), ".mp3": (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"), ".wav": (b"RIFF",),
         ".ogg": (b"OggS",), ".webm": (b"\x1aE\xdf\xa3",), ".mkv": (b"\x1aE\xdf\xa3",)}  # fmt: skip
TEXT_OUT = (".html", ".htm", ".md", ".txt", ".csv", ".json", ".tex", ".rst", ".svg")


class WorkspaceError(Exception):
    """A refusal or a failure the model may read: ``code`` (unavailable | down | runner | sync | too_large |
    setup | bad_directory | not_found | bg_full | shot | convert | fetch) and a sentence that names the next step."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}" if message else code)
        self.code, self.message = code, message


@dataclass
class Target:
    """Where the project's runner answers. Never printed with its token."""

    runner_url: str
    runner_token: str = field(repr=False)
    machine: str = ""  # who holds the copy (its address): another machine means a full copy
    pooled: bool = False


def manager_connect(manager, owner: str, project_key: str, policy=None, *, wait_s: float | None = None):
    """``connect`` for a Workspace: the project's machine from the Atelier manager (claimed from the warm pool on first
    use, the same one after), or WorkspaceError("unavailable", why)."""

    def connect() -> Target:
        got = manager.ensure(owner, project_key, policy, wait_s=wait_s)
        if not got.ready:
            raise WorkspaceError("unavailable", got.reason or got.state)
        return Target(got.url, got.token, machine=got.url, pooled=got.pooled)

    connect.lost = lambda: manager.doubt(owner, project_key)  # the Workspace saw it stop answering
    return connect


def png_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) of a PNG, read from its header; None when it is not one."""
    if len(data) < 24 or not data.startswith(PNG_SIG) or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def looks_like(name: str, data: bytes) -> bool:
    """Do these bytes look like a ``name`` file (its extension)? Unknown extensions: any bytes."""
    low = name.lower()
    ext = low[low.rfind(".") :] if "." in low else ""
    if ext in MAGIC:
        return any(data.startswith(m) for m in MAGIC[ext])
    if ext in TEXT_OUT:
        return bool(data) and not gitrepo.is_binary(data)
    if ext in (".mp4", ".mov", ".m4a"):
        return data[4:8] == b"ftyp"
    return bool(data)


def _line(text: str, prefix: str) -> dict | None:
    """The JSON a Bird command printed on its own line (``BIRD-SHOT {...}``)."""
    for ln in reversed(str(text or "").splitlines()):
        if ln.startswith(prefix + " "):
            try:
                got = json.loads(ln[len(prefix) + 1 :])
            except ValueError:
                return None
            return got if isinstance(got, dict) else None
    return None


class Workspace:
    def __init__(self, connect, *, session: str, store, token: str, state: dict, heartbeat=None, client=None,
                 on_commit=None, lang: str = "fr", clock=time.monotonic, sleep=time.sleep, environment_owner=""):
        if not session or not token:
            raise ValueError("a workspace needs the project's session and token")
        self._connect, self.session, self.store, self.token = connect, session, store, token
        self._environment_owner = environment_owner
        self.lang, self.on_commit, self._client = lang, on_commit, client
        self._heartbeat = heartbeat or contextlib.nullcontext
        self.clock, self.sleep = clock, sleep
        self.before_publish = None  # optional, record the candidate SHA before a remote Git write
        self.prepare_metadata = None  # optional, use the local Git snapshot before a remote write
        self.st = state
        self.st.setdefault("sync", sync.new_state())
        self.st.setdefault("tasks", {})
        self._target: Target | None = None
        # what this turn cost on the wire (the measures of docs/ATELIER.md read them)
        self.stats = {"execs": 0, "pushes": 0, "pushed_bytes": 0, "full": 0, "resyncs": 0, "harvests": 0, "commits": 0}

    def __repr__(self) -> str:
        return f"<workspace session={self.session[:8]}…>"

    # ------------------------------------------------------------------ the machine

    def _environment(self):
        try:
            return project_shell.current(self.store, self.token, self._environment_owner)
        except gitrepo.GitError:
            raise WorkspaceError("unavailable", "review the project's command settings") from None

    def _preview_port(self, port: int, code: str):
        ports = self._environment().ports
        if ports and port not in ports:
            raise WorkspaceError(code, "choose a configured local preview port: " + ", ".join(map(str, ports)))
        return ports

    def target(self) -> Target:
        if self._target is None:
            t = self._connect()
            if self.st["sync"].get("machine") not in ("", t.machine):  # another machine: its tasks are gone
                for task in self.st["tasks"].values():
                    if task.get("status") == "running":
                        task["status"] = "lost"
            self._target = t
        return self._target

    def _lost(self) -> None:
        """The machine stopped answering: forget it, and tell whoever gave it (the next call has it checked, then
        prepares another and copies everything)."""
        self._target = None
        lost = getattr(self._connect, "lost", None)
        if callable(lost):
            with contextlib.suppress(Exception):  # telling must never hide the refusal the model reads
                lost()
        self.st["sync"].update(sync.new_state())
        for task in self.st["tasks"].values():
            if task.get("status") == "running":
                task["status"] = "lost"

    @contextlib.contextmanager
    def _calling(self):
        try:
            with self._heartbeat():
                yield
        except runner.RunnerDown as e:
            self._lost()
            raise WorkspaceError("down", f"{e}; the project's files are safe in its history: the next command "
                                         "prepares the machine again") from None  # fmt: skip
        except runner.RunnerError as e:
            raise WorkspaceError("runner", str(e)) from None

    def _read_again(self, fetch, *args, **kwargs):
        """One short retry for a lost reply on a read, on the very same machine and offset.

        Keep this inside _calling: once a transport error leaves it, _lost discards the sync
        mark and the job can no longer be harvested. The runner already retries a slow wake.
        Never replay a command, task launch or write.
        """
        started = self.clock()
        try:
            return fetch(*args, **kwargs)
        except runner.RunnerDown:
            if self.clock() - started >= runner.CONNECT_S:
                raise
            self.sleep(0.25)
            return fetch(*args, **kwargs)

    def _repo(self) -> gitrepo.Repo:
        return self.store.open(self.token)

    # ------------------------------------------------------------------ commands

    def prepare_setup(self) -> None:
        """Complete private project setup before the engine stages any per-turn credentials."""
        if self._environment().setup:
            result = self.run(":", timeout_s=60)["got"]
            if result.get("exit_code") != 0 or result.get("timed_out"):
                raise WorkspaceError("setup", "Review the installation script in Cloud environment settings.")

    def run(self, command: str, *, directory: str = "", timeout_s: float = 120.0, on_output=None,
            harvest: bool = True) -> dict:  # fmt: skip
        """``command`` in ``project/<directory>`` on the machine, its copy first brought to the project's head; what
        it wrote then taken as one commit. -> {got: the runner's answer (sync files and lines left out), head: the
        version it ran on, saved: sync.Accepted | None, push: {full, files, removed, bytes} | None, resynced,
        join: the background task whose machine it shared}."""
        try:
            directory = gitrepo.clean_path(directory) if str(directory or "").strip(" ./") else ""
        except gitrepo.GitError:
            raise WorkspaceError("bad_directory", f"{directory!r} is not a folder of the project") from None
        t = self.target()
        sst = self.st["sync"]
        resynced, got, push, head = False, {}, None, None
        for attempt in range(2):
            r = self._repo()
            head = r.ref()
            branch = r.head_branch()
            try:
                push = sync.plan_push(r, sst, head, t.machine)
            except gitrepo.GitError as e:
                raise WorkspaceError("too_large", e.detail or e.code) from None
            if push is not None:
                self._environment()  # do not transfer a project whose ownership has changed
                with self._calling():
                    runner.put_file(t, self.session, sync.PUSH_NAME, push.data, client=self._client)
                self.stats["pushes"] += 1
                self.stats["pushed_bytes"] += len(push.data)
                self.stats["full"] += int(push.full)
            def prepare(push=push):
                inner = project_shell.command(self._environment(), command, directory=directory)
                return sync.shell(inner, push=push, mark=push.mark if push else sst["mark"], directory=directory,
                                  harvest=harvest)

            join = self.running_task()
            got = self._exec(t, prepare, timeout_s, on_output, join)
            if sync.stale(got) and attempt == 0:  # a copy that is not the one expected: everything, once
                sst.update(sync.new_state())
                resynced = True
                self.stats["resyncs"] += 1
                continue
            break
        if sync.stale(got):
            raise WorkspaceError("sync", "the machine's copy of the project could not be brought up to date")
        why = sync.failed(got)
        if why:
            raise WorkspaceError("sync", why)
        if push is not None:
            sst.update(machine=t.machine, mark=push.mark, commit=push.head, branch=branch, pending="", resend=[])
        saved = self._take(t, command) if harvest and sync.harvested(got) else None
        lost = sync.harvest_failed(got) if harvest else ""  # what it wrote stays on the machine: say it, never hide it
        got["stdout"] = sync.clean_output(str(got.get("stdout") or ""))
        got["stderr"] = sync.clean_output(str(got.get("stderr") or ""))
        got["files"] = [f for f in got.get("files") or [] if isinstance(f, dict) and f.get("name") not in OWN_NAMES]
        pushed = None if push is None else {"full": push.full, "files": push.files, "removed": push.removed,
                                            "bytes": len(push.data)}  # fmt: skip
        return {"got": got, "head": head, "saved": saved, "push": pushed, "resynced": resynced,
                "join": got.pop("_join", ""), "harvest_error": lost}  # fmt: skip

    def _exec(self, t: Target, code, timeout_s: float, on_output, join: str) -> dict:
        def relay(ev):
            text = sync.clean_output(str((ev or {}).get("text") or ""))
            if text:
                on_output({**ev, "text": text})

        kw = {"kind": "shell", "timeout": float(timeout_s), "session": self.session, "client": self._client,
              "on_output": relay if on_output is not None else None}  # fmt: skip
        self.stats["execs"] += 1
        with self._calling():
            try:
                got = runner.execute(t, code() if callable(code) else code, join=join, **kw)
            except runner.RunnerError as e:
                if not join or "not running" not in str(e):
                    raise
                self.st["tasks"].get(join, {})["status"] = "done"  # it ended meanwhile: this run on its own
                join = ""
                got = runner.execute(t, code() if callable(code) else code, **kw)
        got["_join"] = join
        return got

    def _take(self, t: Target, command: str) -> sync.Accepted | None:
        """The harvest the last command left in the session folder, committed (under the project's lock)."""
        sst = self.st["sync"]
        with self._calling():
            try:
                meta = json.loads(self._read_again(runner.get_file, t, self.session, sync.HARVEST_JSON,
                                                   client=self._client) or b"{}")  # fmt: skip
            except ValueError:
                raise WorkspaceError("sync", "invalid project snapshot") from None
            if not isinstance(meta, dict) or meta.get("mark") != sst.get("mark"):
                raise WorkspaceError("sync", "project snapshot does not match the working copy")
            data = self._read_again(runner.get_file, t, self.session, sync.HARVEST_ZIP, client=self._client)
        cmd = " ".join(str(command).split())
        room = 72 - len("Commande : ``")
        cmd = cmd if len(cmd) <= room else cmd[: room - 1] + "…"
        message = f"Commande : `{cmd}`" if self.lang != "en" else f"Command: `{cmd}`"
        r = self._repo()
        # A detached recovery may only apply to the exact version the task was given.
        expected = self.st.get("recover_owner")
        lock = getattr(self.store, "recovery_lock", self.store.lock) if expected else self.store.lock
        with lock(self.token):
            if expected and (self.store.owner(self.token) != expected or r.head_branch() != sst["branch"]
                             or (r.ref() or "") != sst["commit"]):
                raise WorkspaceError("sync", "project changed during recovery")
            try:
                acc = sync.accept(r, meta, data, base=sst.get("commit") or None, message=message,
                                  page_layout=self.st.get("page_layout", ""))
            except gitrepo.GitError as e:
                raise WorkspaceError("sync", f"what the command wrote could not be saved ({e.code})") from None
            if acc.sha:
                m = self.store.meta(self.token)
                m.setdefault("sources", {})[acc.sha] = "model"
                if self.prepare_metadata:
                    self.prepare_metadata(r, acc, m)
                self.store.write_meta(self.token, m)
                if self.before_publish:
                    self.before_publish(acc.sha)
        self.stats["harvests"] += 1
        sst["pending"] = acc.id
        if acc.sha:
            sst["commit"] = acc.sha
            self.stats["commits"] += 1
        sst["resend"] = sorted(set(sst.get("resend") or []) | set(acc.resend))
        if acc.sha and self.on_commit:
            self.on_commit(acc.sha)
        return acc

    def harvest(self, label: str = "") -> sync.Accepted | None:
        """Take what the session's commands left (a background task, a command that timed out) without running
        anything else. None when nothing changed, or when the machine has no copy yet. ``label``: what the commit
        says it came from (the engine's turn, birds/workshop/engine.py), « récolte » by default."""
        if not self.st["sync"].get("mark") or self._target is None and not self.st["tasks"]:
            return None
        t = self.target()
        got = self._exec(t, sync.harvest_only(self.st["sync"]["mark"]), 60.0, None, "")
        if got.get("exit_code") != 0 or got.get("timed_out"):
            raise WorkspaceError("sync", "could not verify the project snapshot")
        if not sync.harvested(got):
            if str(got.get("stdout") or "").strip() == sync.CLEAN_MARK:
                return None  # a verified read-only turn
            raise WorkspaceError("sync", "could not verify the project snapshot")
        return self._take(t, label or ("récolte" if self.lang != "en" else "harvest"))

    # ------------------------------------------------------------------ background tasks

    def tasks(self) -> dict:
        return self.st["tasks"]

    def running_task(self) -> str:
        """The newest running background task (a run shares its machine: its loopback, the server it started)."""
        return next((k for k in reversed(list(self.st["tasks"])) if self.st["tasks"][k].get("status") == "running"), "")

    def start(self, command: str, *, directory: str = "", timeout_s: float = BG_DEFAULT_S) -> dict:
        """``command`` started in the background (a dev server, a watcher, a long test suite). The copy is first
        brought to the head by a short foreground step (which also takes what earlier commands left). -> {id, saved}"""
        pre = self.run(":", directory=directory, timeout_s=60)
        if pre["got"].get("exit_code") != 0 or pre["got"].get("timed_out"):
            raise WorkspaceError("setup", "The private project could not be prepared for this task.")
        t = self.target()
        inner = project_shell.command(self._environment(), command, directory=directory)
        code = sync.shell(inner, push=None, mark=self.st["sync"]["mark"], directory=directory, background=True)
        self.stats["execs"] += 1
        with self._calling():
            got = runner.background(t, self.session, "start", client=self._client, code=code, timeout=float(timeout_s))
        tid = str(got.get("id") or "")
        if not TASK_ID.match(tid):
            raise WorkspaceError("runner", "the machine gave no task id")
        self.st["tasks"][tid] = {"command": " ".join(str(command).split())[:300], "directory": directory,
                                 "status": "running", "exit": None, "read": 0, "size": 0, "ms": 0, "tail": "",
                                 "told": False, "head": pre["head"]}  # fmt: skip
        return {"id": tid, "saved": pre["saved"]}

    def _task(self, tid: str) -> dict:
        task = self.st["tasks"].get(str(tid or ""))
        if task is None:
            known = ", ".join(self.st["tasks"]) or "none"
            raise WorkspaceError("not_found", f"no background task {tid!r} (tasks: {known})")
        return task

    def _note(self, task: dict, got: dict) -> None:
        task["status"] = str(got.get("status") or task["status"])
        task["exit"] = got.get("exit_code")
        task["size"] = int(got.get("size") or 0)
        task["ms"] = got.get("duration_ms") or task.get("ms") or 0

    def read(self, tid: str, *, offset: int | None = None, limit: int = 32_000, wait_s: float = 0) -> dict:
        """A page of the task's output (from what was not read yet, or from ``offset``), waiting up to ``wait_s``
        for something new. -> the runner's view {status, exit_code, text, offset, next, size, dropped}."""
        task = self._task(tid)
        if task["status"] == "lost":
            raise WorkspaceError("not_found", f"task {tid} was on a machine that is gone: start it again")
        t = self.target()
        end = self.clock() + max(0.0, min(60.0, float(wait_s or 0)))
        while True:
            with self._calling():
                got = self._read_again(runner.background, t, self.session, "read", client=self._client, id=tid,
                                       offset=task["read"] if offset is None else int(offset), limit=int(limit))  # fmt: skip
            if got.get("text") or got.get("status") != "running" or self.clock() >= end:
                break
            self.sleep(min(1.0, max(0.1, end - self.clock())))
        self._note(task, got)
        if offset is None:
            task["read"] = max(int(task["read"]), int(got.get("next") or 0))
            task["tail"] = (task.get("tail", "") + str(got.get("text") or ""))[-3000:]
        return got

    def stop(self, tid: str, *, harvest=True) -> dict:
        """Stop the task (its whole process group, by the runner), then take what it wrote. -> {task, saved}"""
        task = self._task(tid)
        saved = None
        if task["status"] == "running":
            t = self.target()
            with self._calling():
                self._note(task, runner.background(t, self.session, "stop", client=self._client, id=tid))
                got = runner.background(t, self.session, "read", client=self._client, id=tid, limit=3000)
            task["tail"] = str(got.get("text") or "")
            if harvest:
                saved = self.harvest()
        task["told"] = True
        return {"task": dict(task, id=tid), "saved": saved}

    def poll(self) -> list[str]:
        """Between two steps: the tasks that ended since the model last heard of them (their ids); what they wrote
        is taken. One runner call per running task."""
        ended = []
        running = [k for k, v in self.st["tasks"].items() if v.get("status") == "running"]
        if not running or self._target is None:
            return []
        for tid in running:
            task = self.st["tasks"][tid]
            try:
                with self._calling():
                    got = runner.background(self._target, self.session, "read", client=self._client, id=tid, limit=3000)
            except WorkspaceError:
                continue
            self._note(task, got)
            task["tail"] = str(got.get("text") or "")[-3000:]
            if task["status"] != "running" and not task["told"]:
                task["told"] = True
                ended.append(tid)
        if ended:
            with contextlib.suppress(WorkspaceError):
                self.harvest()
        return ended

    def end(self) -> sync.Accepted | None:
        """The turn ends: every task still running is stopped (none outlives its turn) and what they wrote is
        taken. Never raises."""
        if self._target is None:
            return None
        for tid, task in self.st["tasks"].items():
            if task.get("status") != "running":
                continue
            try:
                with self._calling():
                    self._note(task, runner.background(self._target, self.session, "stop", client=self._client, id=tid))
            except WorkspaceError:
                task["status"] = "stopped"
            if task["status"] == "running":
                task["status"] = "stopped"
        try:
            return self.harvest()
        except WorkspaceError:
            return None

    # ------------------------------------------------------------------ preview, screenshot, conversion

    def fetch(self, port: int, path: str = "/", *, tid: str = "", max_bytes: int = FETCH_MAX) -> dict:
        """A page of a dev server the session runs (127.0.0.1:``port`` inside its task's namespaces): Bird's server
        reads it for the person (the browser never reaches the machine: CSP). -> {status, type, body, ms}"""
        port = int(port)
        if not 1024 <= port <= 65535:
            raise WorkspaceError("fetch", "a dev server listens on a port from 1024 to 65535")
        ports = self._preview_port(port, "fetch")
        path = "/" + str(path or "/").lstrip("/")
        if not re.fullmatch(r"/[A-Za-z0-9._~!$&'()*+,;=:@%/?-]*", path) or len(path) > 600:
            raise WorkspaceError("fetch", "not a page path")
        tid = tid or self.running_task()
        redirects = ""
        if ports:
            redirects = ("class LocalOnly(u.HTTPRedirectHandler):\n"
                         " def redirect_request(self,req,fp,code,msg,headers,newurl):\n"
                         "  d=urllib.parse.urlsplit(newurl)\n"
                         "  if d.scheme != 'http' or d.hostname not in ('127.0.0.1','localhost') or "
                         f"d.username is not None or d.port not in {ports!r}:raise ValueError('redirect')\n"
                         "  return super().redirect_request(req,fp,code,msg,headers,newurl)\n")
        prog = ("import json,os,sys,time,urllib.parse,urllib.request as u\n"
                f"{redirects}o=u.build_opener(u.ProxyHandler({{}}){',LocalOnly()' if ports else ''})\n"
                f"t=time.time();url={json.dumps(f'http://127.0.0.1:{port}{path}')}\n"
                "try:\n r=o.open(url,timeout=15);s=r.status;h=r.headers.get('content-type','');b=r.read(" + str(int(max_bytes) + 1) + ")\n"
                "except u.HTTPError as e:\n s=e.code;h=e.headers.get('content-type','');b=e.read(65536)\n"
                "except Exception as e:\n print('BIRD-FETCH '+json.dumps({'ok':False,'error':type(e).__name__}));sys.exit(0)\n"
                "open(os.path.join(os.environ['HOME'],'" + FETCH_NAME + "'),'wb').write(b)\n"
                "print('BIRD-FETCH '+json.dumps({'ok':True,'status':s,'type':h[:120],'bytes':len(b),'ms':int((time.time()-t)*1000)}))\n")  # fmt: skip
        t = self.target()
        got = self._exec(t, "python3 -I - <<'BIRD_PY'\n" + prog + "BIRD_PY\n", 30.0, None, tid)
        info = _line(got.get("stdout"), "BIRD-FETCH")
        if not info or not info.get("ok"):
            raise WorkspaceError("fetch", f"nothing answers on port {port}" + (f" ({info.get('error')})" if info else ""))
        if int(info.get("bytes") or 0) > max_bytes:
            raise WorkspaceError("fetch", f"the page is larger than {max_bytes // 1_000_000} MB")
        with self._calling():
            body = runner.get_file(t, self.session, FETCH_NAME, client=self._client)
        return {"status": int(info["status"]), "type": str(info.get("type") or ""), "body": body,
                "ms": info.get("ms"), "task": got.get("_join") or ""}  # fmt: skip

    def screenshot(self, target: str, *, width: int = 1280, height: int = 800, full: bool = False,
                   dark: bool = False, tid: str = "", wait_ms: int = 0) -> dict:  # fmt: skip
        """A picture of a page the project serves (``http://127.0.0.1:<port>/…`` of a background task) or of one of
        its files (``index.html``: the working copy on the machine), taken by the machine's Chromium (bird-shot).
        The harness checks the bytes (a PNG of the asked width) before anyone sees them. -> {png, width, height,
        info: what bird-shot measured (status, title, console errors, overflow…), url}"""
        width, height = max(320, min(1920, int(width))), max(240, min(2400, int(height)))
        raw = str(target or "").strip()
        m = LOOPBACK.match(raw)
        if m:
            self._preview_port(int(m[1]), "shot")
            url, shell_url = raw, shlex.quote(raw)
            tid = tid or self.running_task()
            if not tid:
                raise WorkspaceError("shot", "no background task serves a page: start the dev server with "
                                             "is_background first")  # fmt: skip
        else:
            try:
                rel = gitrepo.clean_path(raw)
            except gitrepo.GitError:
                raise WorkspaceError("shot", "give http://127.0.0.1:<port>/… or a file of the project") from None
            url = rel
            shell_url = shlex.quote(f"http://127.0.0.1:{FILE_PORT}/" + urllib.parse.quote(rel))
        flags = f"--width {width} --height {height}" + (" --full" if full else "") + (" --dark" if dark else "")
        if wait_ms:
            flags += f" --wait {max(0, min(10_000, int(wait_ms)))}"
        if not m:  # a file: the copy first brought to the head (the model may have just written it)
            self.run(":", timeout_s=60)
        t = self.target()
        shot = f'rm -f "$HOME/{SHOT_NAME}"; bird-shot {shell_url} "$HOME/{SHOT_NAME}" {flags}'
        if not m:  # a file: served for the picture only, inside this run's own namespace (its loopback), then gone
            shot = (f"cd {sync.PROJECT} && {{ python3 -m http.server {FILE_PORT} --bind 127.0.0.1 >/dev/null 2>&1 & }}\n"
                    f"__bird_srv=$!\nfor i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do python3 -c \"import socket; "
                    f"socket.create_connection(('127.0.0.1', {FILE_PORT}), 0.2)\" 2>/dev/null && break; sleep 0.2; done\n"
                    f"{shot}\n__bird_rc=$?\nkill $__bird_srv 2>/dev/null\nexit $__bird_rc")  # fmt: skip
        got = self._exec(t, shot, 90.0, None, tid if m else "")
        info = _line(got.get("stdout"), "BIRD-SHOT") or {}
        if not info.get("ok"):
            why = info.get("error") or (str(got.get("stderr") or "").strip().splitlines() or ["no picture"])[-1]
            raise WorkspaceError("shot", f"the page could not be pictured ({str(why)[:160]})")
        with self._calling():
            png = runner.get_file(t, self.session, SHOT_NAME, client=self._client)
        size = png_size(png)
        if size is None or size[0] != width or len(png) > SHOT_MAX:
            raise WorkspaceError("shot", "the picture the machine sent is not the one asked for")
        return {"png": png, "width": size[0], "height": size[1], "info": info, "url": url}

    def convert(self, source: str, output: str) -> dict:
        """``source`` converted to ``output`` by the machine's tools (LibreOffice, pandoc, ffmpeg, ImageMagick:
        bird-convert picks by the extensions), the result committed; the harness checks its bytes. -> {path, bytes,
        tool, ms, saved}"""
        try:
            src, out = gitrepo.clean_path(source), gitrepo.clean_path(output)
        except gitrepo.GitError:
            raise WorkspaceError("convert", "give two files of the project") from None
        if src == out:
            raise WorkspaceError("convert", "the output must be another file")
        ran = self.run(f"bird-convert {shlex.quote(src)} {shlex.quote(out)}", timeout_s=300)
        got = ran["got"]
        info = _line(got.get("stdout"), "BIRD-CONVERT") or {}
        if not info.get("ok"):
            why = info.get("error") or (str(got.get("stderr") or "").strip().splitlines() or ["failed"])[-1]
            raise WorkspaceError("convert", f"{src} could not be converted to {out} ({str(why)[:200]})")
        r = self._repo()
        data = r.files_at(None, paths=[out]).get(out)
        if data is None:
            skipped = next((s for s in (ran["saved"].skipped if ran["saved"] else []) if s.get("path") == out), None)
            if skipped:
                raise WorkspaceError("convert", f"{out} was made but stays on the machine ({skipped.get('why')})")
            if ran.get("harvest_error"):
                raise WorkspaceError("convert", f"{out} was made but could not be saved ({ran['harvest_error']})")
            raise WorkspaceError("convert", f"{out} was not made")
        if not looks_like(out, data):
            raise WorkspaceError("convert", f"{out} is not a valid {out.rsplit('.', 1)[-1].upper()} file")
        return {"path": out, "bytes": len(data), "tool": str(info.get("tool") or ""), "ms": info.get("ms"),
                "saved": ran["saved"]}  # fmt: skip

    # ------------------------------------------------------------------ what the machine offers

    def facts(self) -> dict:
        """What the machine offers, for the turn's environment block: the runner's own statement (/healthz: limits,
        network, background tasks, packages) and the toolbox manifest. Read once per machine (kept in the state)."""
        t = self.target()
        got = self.st.get("facts") or {}
        if got.get("machine") == t.machine:
            return got
        with self._calling():
            h = runner.health(t, client=self._client) or {}
        box: dict = {}
        try:
            ran = self._exec(t, f"cat {TOOLBOX_JSON} 2>/dev/null || echo '{{}}'", 20.0, None, "")
            box = json.loads(str(ran.get("stdout") or "{}").strip() or "{}")
        except (WorkspaceError, ValueError):
            box = {}
        limits = h.get("limits") if isinstance(h.get("limits"), dict) else {}
        got = {"machine": t.machine, "network": h.get("network"), "packages": list(h.get("packages") or []),
               "timeout_s": limits.get("timeout_s"), "mem_mb": limits.get("mem_mb"), "session_mb": limits.get("session_mb"),
               "background": bool(h.get("background")), "browser": bool(h.get("browser") or box.get("bird")),
               "commands": {k: v for k, v in (box.get("commands") or {}).items() if v},
               "python": sorted(k for k, v in (box.get("python_packages") or {}).items() if v),
               "bird": list(box.get("bird") or []), "templates": list(box.get("templates") or [])}  # fmt: skip
        self.st["facts"] = got
        return got


NAMES = {"python": "Python", "node": "Node.js", "npm": "npm", "pnpm": "pnpm", "git": "git", "sqlite3": "SQLite",
         "postgres": "PostgreSQL", "libreoffice": "LibreOffice", "pandoc": "pandoc", "ffmpeg": "ffmpeg",
         "imagemagick": "ImageMagick", "chromium": "Chromium", "gcc": "gcc", "jq": "jq", "ripgrep": "ripgrep",
         "jupyter": "Jupyter"}  # fmt: skip


def context_line(facts: dict, lang: str = "fr") -> str:
    """The facts as the model reads them at the start of a turn (a few lines, never an address or a size of the
    machine beyond its limits)."""
    fr = lang != "en"
    cmds = facts.get("commands") or {}
    tools = ", ".join(f"{NAMES.get(k, k)} {v}" if k in ("python", "node", "postgres") else NAMES.get(k, k)
                      for k, v in cmds.items())  # fmt: skip
    py = ", ".join((facts.get("python") or [])[:16])
    nets = ", ".join(facts.get("packages") or []) or ("aucun" if fr else "none")
    bird = ", ".join(facts.get("bird") or [])
    lines = [("Machine du projet (Atelier) : " if fr else "The project's machine (Workshop): ") + (tools or "shell"),
             ("Paquets Python déjà là : " if fr else "Python packages already there: ") + py if py else "",
             ("Commandes de Bird : " if fr else "Bird's commands: ") + bird if bird else "",
             ((f"Réseau : internet ouvert (réseaux internes de Bird fermés) ; délai d'une commande : {facts.get('timeout_s')} s."
               if fr else f"Network: the internet (Bird's internal networks closed); a command's time limit: {facts.get('timeout_s')} s.")
              if facts.get("network") == "open" else
              (f"Réseau : registres de paquets seulement ({nets}) ; délai d'une commande : {facts.get('timeout_s')} s."
               if fr else f"Network: package registries only ({nets}); a command's time limit: {facts.get('timeout_s')} s."))]  # fmt: skip
    return "\n".join(x for x in lines if x)
