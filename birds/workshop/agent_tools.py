"""The work loop's tools on the project's Atelier machine (plan docs/audit/2026-12-11/qwencode-atelier-PLAN.md § 2.2,
lots P3 / P6; docs/ATELIER.md « Outils de l'agent »).

Two arms, measured against each other (CLAUDE.md: every routing or prompt change is measured before / after):

- ``qwen``: Qwen Code's tool set, its names and argument shapes (Apache-2.0, Qwen Team; Gemini CLI, Google LLC):
  ``run_shell_command``, ``read_file``, ``write_file``, ``edit``, ``glob``, ``grep_search``, ``list_directory``,
  ``todo_write``, ``task_stop``; plus Bird's own: ``project_output`` (a cut output, a background task's output),
  ``project_diff``, ``project_undo``, ``screenshot_page``, ``convert_document``.
- ``project`` (default): today's ``project_*`` tools (birds/web/codegit_tools.work_tools, unchanged) with
  ``project_run`` / ``project_output`` / ``project_stop`` running on the Atelier machine, plus ``screenshot_page``
  and ``convert_document``.

``BIRD_WORK_TOOLSET`` = project | qwen chooses the arm (the loop, birds/canvas/work.py, reads ``project_*`` names
for its end gate: the qwen arm is for the measured A/B until the loop learns its names, plan lot P8).

Files live in Bird's git (the truth): reads, searches and edits go to the repository; a command runs on the machine,
its copy brought to the head first, what it wrote taken back as one commit (``Workspace``). Every card comes from
what the harness ran and checked (the console card, the screenshot's bytes, the converted file's bytes), never from
the model's text.
"""

from __future__ import annotations

import base64
import json
import os
import re

from birds.canvas import gitrepo
from birds.canvas import work as workmod
from birds.harness.extras import ExtraTool

from . import shellguard
from .workspace import Workspace, WorkspaceError

TOOLSETS = ("project", "qwen")
TIMEOUT_MS_MAX = 600_000  # Qwen: 1–600 000 ms, 120 000 by default; bounded again by the machine's own limit
TIMEOUT_MS_DEFAULT = 120_000
BG_LIMIT_S = 7200
CARD_IMAGES = 3  # pictures a command wrote that its console card shows (a figure, a chart)
CARD_IMAGE_BYTES = 1_500_000
IMAGE_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
              ".gif": "image/gif"}  # fmt: skip

DESC = {
    "run_shell_command": "Run a shell command in the project's folder on the project's own machine (Linux; network: "
                         "the PyPI and npm registries only; Python 3 with pandas, numpy, scipy, scikit-learn, "
                         "matplotlib, plotly, polars, duckdb; Node.js with npm and pnpm; git, sqlite3, PostgreSQL via "
                         "bird-postgres, LibreOffice, pandoc, ffmpeg, ImageMagick, Chromium). Returns the output and "
                         "the exit code; files the command writes in the project are saved as a new version. For a "
                         "server or a watcher: is_background: true, without a final « & » (read its output with "
                         "project_output, stop it with task_stop). Package installs run in the foreground. "
                         "`directory`: a folder of the project to run in. `timeout` in milliseconds.",
    "read_file": "Read a file of the project with line numbers. `offset` (first line, from 0) and `limit` (lines) "
                 "read a long file by pages; the result gives the next page. Read a file before you change it.",
    "write_file": "Create a file of the project, or replace a whole file, with `content`. Saved as a new version. "
                  "An existing file must have been read first; to change part of it, use edit.",
    "edit": "Replace an exact text of a file: `old_string` (quoted exactly as in the file, without line numbers; it "
            "must match once unless replace_all) by `new_string`. `line`: the line number of the occurrence to "
            "change when the text is there several times. An empty old_string on a missing file creates it. Saved "
            "as a new version. The file must have been read first.",
    "glob": "Files of the project matching a glob pattern (`**/*.py`, `src/*.ts`), most recently changed first.",
    "grep_search": "Search the project's files with a regular expression (case-insensitive): path:line: line. "
                   "`glob` or `path` limit the files. Never use grep or rg in the shell for this.",
    "list_directory": "The files and folders of one folder of the project (`path`, the root by default).",
    "todo_write": "Keep your to-do list for this task (shown to the user): the whole list each time, each item with "
                  "a status pending | in_progress | completed, one in_progress at a time.",
    "task_stop": "Stop a background task (its task_id, b…): never pkill or killall. What it wrote is saved.",
    "project_output": "Read output by pages: of a background task (its id, b…), or the whole output of a command "
                      "that was cut (its id, r…). Without offset, the next unread page; wait_s waits up to that many "
                      "seconds for a running task to print more or end. Without id: this turn's background tasks and "
                      "their state.",
    "project_run": "Run one shell command in the open code project on the project's own machine (network: the PyPI "
                   "and npm registries only; its files, node_modules and .venv kept between commands). Returns the "
                   "output and the exit code; files the command writes are saved as a new version. With background: "
                   "true, a long command (a dev server, a watcher) starts and returns at once with a task id: read "
                   "its output with project_output, stop it with project_stop; your other commands share its "
                   "machine (curl http://127.0.0.1:PORT reaches the server it started).",
    "project_stop": "Stop a background task (its id, b…) and get its state and the end of its output.",
    "screenshot_page": "Take a picture of a page the project shows: `url` http://127.0.0.1:PORT/… of a dev server "
                       "started in the background, or `path` a file of the project (index.html). Returns what the "
                       "page showed (status, title, console errors, horizontal overflow); the user sees the picture.",
    "convert_document": "Convert a file of the project to another format with the machine's tools (LibreOffice, "
                        "pandoc, ffmpeg, ImageMagick): `source` → `output`, the format given by the extensions "
                        "(md→pdf, docx→pdf, xlsx→csv, html→pdf, wav→mp3, png→webp…). The output is saved as a new "
                        "version.",
}  # fmt: skip
EXAMPLES = {
    "run_shell_command": {"command": "python3 -m pytest -q", "timeout": 120000},
    "read_file": {"file_path": "src/app.py", "offset": 0, "limit": 200},
    "write_file": {"file_path": "notes.md", "content": "# Notes\n"},
    "edit": {"file_path": "src/app.py", "old_string": "return 1", "new_string": "return 2"},
    "glob": {"pattern": "**/*.py"},
    "grep_search": {"pattern": "def main", "glob": "*.py"},
    "list_directory": {"path": "src"},
    "todo_write": {"todos": [{"id": "1", "content": "Write the tests", "status": "in_progress"}]},
    "task_stop": {"task_id": "b1a2b3c4"},
    "project_output": {"id": "b1a2b3c4", "wait_s": 5},
    "project_run": {"command": "npm test", "timeout_s": 60},
    "project_stop": {"id": "b1a2b3c4"},
    "screenshot_page": {"url": "http://127.0.0.1:5173/", "width": 360},
    "convert_document": {"source": "report.md", "output": "report.pdf"},
}  # fmt: skip
LABELS = {  # (fr, en) for the person; (title fr, title en) for the step
    "run_shell_command": (("Lancer une commande", "Run a command"), ("Commande (Atelier)", "Command (Workshop)")),
    "project_run": (("Lancer une commande", "Run a command"), ("Commande (Atelier)", "Command (Workshop)")),
    "read_file": (("Lire un fichier", "Read a file"), ("Lire", "Read")),
    "write_file": (("Écrire un fichier", "Write a file"), ("Écrire (commit)", "Write (commit)")),
    "edit": (("Modifier et enregistrer", "Change and save"), ("Modifier (commit)", "Change (commit)")),
    "glob": (("Fichiers du projet", "Project files"), ("Fichiers", "Files")),
    "grep_search": (("Chercher", "Search"), ("Chercher", "Search")),
    "list_directory": (("Contenu d'un dossier", "Folder contents"), ("Dossier", "Folder")),
    "todo_write": (("Liste de tâches", "To-do list"), ("Tâches", "To-do")),
    "task_stop": (("Arrêter la tâche", "Stop the task"), ("Arrêter (arrière-plan)", "Stop (background)")),
    "project_stop": (("Arrêter la tâche", "Stop the task"), ("Arrêter (arrière-plan)", "Stop (background)")),
    "project_output": (("Lire la sortie", "Read the output"), ("Sortie", "Output")),
    "screenshot_page": (("Capturer la page", "Picture the page"), ("Capture (Atelier)", "Screenshot (Workshop)")),
    "convert_document": (("Convertir un fichier", "Convert a file"), ("Conversion (Atelier)", "Conversion (Workshop)")),
}  # fmt: skip
QWEN_NAMES = {"project_read": "read_file", "project_write": "write_file", "project_edit": "edit",
              "project_files": "glob", "project_search": "grep_search", "project_run": "run_shell_command",
              "project_stop": "task_stop"}  # fmt: skip


def toolset(env=None) -> str:
    """The arm of this deployment (``BIRD_WORK_TOOLSET``), « project » unless set to « qwen »."""
    raw = str((os.environ if env is None else env).get("BIRD_WORK_TOOLSET") or "").strip().lower()
    return raw if raw in TOOLSETS else "project"


_READ_HINT = re.compile(r"project_read (\{[^\n{}]*\})")


def qwen_text(text: str) -> str:
    """A result or an error of the ``project_*`` tools in the words of the qwen arm: the next page of a read becomes
    read_file's arguments, the other tool names their Qwen names."""

    def page(m) -> str:
        try:
            a = json.loads(m.group(1))
        except ValueError:
            return m.group(0)
        out = {"file_path": a.get("path")}
        if isinstance(a.get("from_line"), int):
            out["offset"] = a["from_line"] - 1
            if isinstance(a.get("to_line"), int):
                out["limit"] = a["to_line"] - a["from_line"] + 1
        return "read_file " + json.dumps(out, ensure_ascii=False)

    text = _READ_HINT.sub(page, str(text))
    for old, new in QWEN_NAMES.items():
        text = re.sub(rf"\b{old}\b", new, text)
    return text


REGISTRIES_ONLY = "the PyPI and npm registries only"
OPEN_NET = "the internet (Bird's internal networks closed)"


def described(name: str, network: str = "packages") -> str:
    """A tool's description for a machine whose network is ``network``: the registries-only sentence (the policy
    « packages », byte for byte the measured schema) or the open internet."""
    text = DESC[name]
    return text.replace(REGISTRIES_ONLY, OPEN_NET) if network == "open" else text


def atelier_tools(store, token: str, ws: Workspace, *, lang: str = "fr", on_commit=None, live: dict | None = None,
                  state: dict | None = None, arm: str | None = None, env=None,
                  network: str = "packages") -> list[ExtraTool]:  # fmt: skip
    """The tools of one work-loop turn on the project's Atelier machine (see the module's text). ``live`` and
    ``state``: as ``codegit_tools.work_tools`` (the loop's hooks; the turn's state, mutated in place). ``network``:
    the machine's network as its policy states it (``packages`` today; ``open`` once a machine has the internet), so
    the commands' description never tells the model a network it does not have."""
    from birds.harness import guard
    from birds.harness.tools.actions import terminal_card
    from birds.web import codegit_tools as cg

    arm = arm if arm in TOOLSETS else toolset(env)
    fr = lang != "en"
    live = live if live is not None else {}
    st = state if state is not None else {}
    base = {t.name: t for t in cg.work_tools(store, token, lang=lang, cfg=None, on_commit=on_commit, live=live, state=st)}
    if not base:
        return []
    server = base["project_files"].info.get("server", "Projet")
    last: dict = {}

    def committed(sha: str) -> None:
        """A command's harvest became a version: the turn knows it (its head, its versions), like its own edits."""
        st.setdefault("made", []).append(sha)
        st["head"] = sha
        try:
            st["trees"] = [*st.get("trees", [])[-80:], store.open(token).commit_of(sha).tree]
        except Exception:  # noqa: BLE001 - the alternation check then starts from the next version
            pass
        if on_commit:
            on_commit(sha)

    ws.on_commit = committed

    def name_of(n: str) -> str:
        return QWEN_NAMES.get(n, n) if arm == "qwen" else n

    # ---------------------------------------------------------------- commands

    def emit_task(tid: str) -> None:
        emit = live.get("emit")
        t = ws.tasks().get(tid)
        if emit is None or t is None:
            return
        try:
            emit({"type": "bg_task", "id": tid, "status": t["status"], "exit_code": t.get("exit"), "ms": t.get("ms"),
                  "out": str(t.get("tail") or "")[-cg.BG_CARD_TAIL:]})  # fmt: skip
        except Exception:  # noqa: BLE001 - the page's view never breaks the work
            pass

    def task_card(tid: str) -> dict:
        t = ws.tasks()[tid]
        card = terminal_card(t["command"], {"stdout": str(t.get("tail") or ""), "exit_code": t.get("exit") or 0,
                                            "duration_ms": t.get("ms"), "network": "isolated"}, [], "sh",
                             runner_kind="private")  # fmt: skip
        card["bg"] = {"id": tid, "status": t["status"]}
        return card

    def pictures(saved) -> list[dict]:
        """The pictures a command saved in the project (a matplotlib figure), from git's own bytes, for its card."""
        if not saved or not saved.sha:
            return []
        r = store.open(token)
        out, total = [], 0
        for path in saved.changed:
            ext = path[path.rfind(".") :].lower() if "." in path else ""
            if ext not in IMAGE_MIME or len(out) >= CARD_IMAGES:
                continue
            data = r.files_at(saved.sha, paths=[path]).get(path) or b""
            if not data or total + len(data) > CARD_IMAGE_BYTES:
                continue
            ok = data.startswith(b"\x89PNG") if ext == ".png" else data[:3] == b"\xff\xd8\xff" if ext in (".jpg", ".jpeg") else True
            if ok:
                total += len(data)
                out.append({"name": path, "mime": IMAGE_MIME[ext], "data": base64.b64encode(data).decode("ascii")})
        return out

    def timeout_of(args: dict) -> float:
        facts_max = float((ws.st.get("facts") or {}).get("timeout_s") or 600)
        if arm == "qwen":
            ms = args.get("timeout")
            ms = int(ms) if isinstance(ms, int) and not isinstance(ms, bool) and ms > 0 else TIMEOUT_MS_DEFAULT
            return max(1.0, min(ms, TIMEOUT_MS_MAX) / 1000)
        want = args.get("timeout_s")
        return float(want) if isinstance(want, int | float) and not isinstance(want, bool) and want >= 1 else \
            min(120.0, facts_max)  # fmt: skip

    def run_command(args: dict) -> str:
        command = str(args.get("command") or "").strip()
        if not command or len(command) > cg.COMMAND_MAX or "\0" in command:
            raise gitrepo.GitError("bad_command", "give one shell command")
        background = args.get("is_background" if arm == "qwen" else "background") is True
        refused = shellguard.refusal(command, background=background, lang=lang)
        if refused:
            raise gitrepo.GitError("refused", refused)
        directory = str(args.get("directory") or "")
        if background:
            return start_task(command, directory, args)
        facts_max = float((ws.st.get("facts") or {}).get("timeout_s") or 600)
        wall = min(timeout_of(args), facts_max)
        # A disconnect can leave files on the machine. Invalidate the previous check before dispatch.
        check = {"command": command, "head": st.get("head"), "ok": False, "unverified": True}
        if directory:
            check["directory"] = directory
        st["last_run"] = check
        ran = ws.run(command, directory=directory, timeout_s=wall, on_output=live.get("on_output"))
        got, saved = ran["got"], ran["saved"]
        check["head"] = ran["head"]
        cg._require_exit(got)
        out, err = str(got.get("stdout") or ""), str(got.get("stderr") or "")
        code = got.get("exit_code")
        answer = workmod.exit_one_answer(command) if code == 1 and not got.get("timed_out") else None
        failed = bool(got.get("timed_out")) or (code != 0 and answer is None)
        error = (err[-700:] + "\n" + out[-800:]).strip() if failed else ""
        # The end gate can execute this receipt. Never substitute the shortened command shown on a card.
        check.update(complete=True, ok=not failed, exit=code, timed_out=bool(got.get("timed_out")), error=error)
        if failed and (checks := workmod.failed_checks(out, err)):
            check["failed_checks"] = checks
        if answer:
            check["answer"] = answer
        # "ok" describes the process. A write cannot verify the resulting revision, and replaying
        # it could duplicate changes even when the harvest only partly succeeded.
        if not ran.get("harvest_error") and not (saved and (saved.sha or saved.skipped or saved.conflicts)):
            del check["unverified"]
        files = [*(saved.changed if saved else []), *(f"−{p}" for p in (saved.removed if saved else []))][:12]
        card = terminal_card(command, got, files, "sh", runner_kind="private")
        imgs = pictures(saved)
        if imgs:
            card["images"] = imgs
        last.clear()
        last.update({"runner": {"remote": True}, "widget": card, "work": {"kind": "run", "ok": not failed, "exit": code}})
        whole = out + (f"\n{cg.ERR_MARK}\n{err}" if err.strip() else "")
        shown, cut = shellguard.cut(whole, lang="en")
        rid = live["keep_output"](command, whole) if cut and live.get("keep_output") else ""
        where = "project/" + directory.strip("/") if directory.strip(" ./") else "project"
        if got.get("timed_out"):
            status = f"The command did not finish within {int(wall * 1000)} ms. Here is its output so far."
        else:
            status = f"Exit code: {code}" + (f" ({answer}: an answer, not an error)" if answer else "")
        text = (f"Command: {command}\nDirectory: {where}\nOutput (stdout and stderr):\n{shown or '(empty)'}\n{status}"
                + (f"\n[the whole output is kept: read it by pages with project_output {json.dumps({'id': rid})}]" if rid else "")
                + ("\n" + saved.note("en") if saved and (saved.sha or saved.skipped or saved.conflicts) else "")
                + (f"\nThe files this command wrote could not be saved to the project ({ran['harvest_error']}): they "
                   "are on the machine only for now." if ran.get("harvest_error") else "")
                + shellguard.slow_hint(got.get("duration_ms"), wall, "en")
                + ("\nThe command failed: read the error above, fix the cause, then run it again." if failed else ""))  # fmt: skip
        return text

    def start_task(command: str, directory: str, args: dict) -> str:
        running = [k for k, t in ws.tasks().items() if t.get("status") == "running"]
        if len(running) >= cg.BG_RUNNING_MAX:
            raise gitrepo.GitError("bg_full", f"{len(running)} background tasks already run ({', '.join(running)}): "
                                              f"stop one with {name_of('project_stop')} first")  # fmt: skip
        if len(ws.tasks()) >= cg.BG_TURN_MAX:
            raise gitrepo.GitError("bg_full", f"this turn already started {cg.BG_TURN_MAX} background tasks")
        wall = BG_LIMIT_S
        if arm != "qwen":
            want = args.get("timeout_s")
            if isinstance(want, int | float) and not isinstance(want, bool) and want >= 5:
                wall = min(BG_LIMIT_S, float(want))
        got = ws.start(command, directory=directory, timeout_s=wall)
        tid = got["id"]
        first = ws.read(tid, wait_s=3)  # its first lines (a dev server says where it listens; a crash shows now)
        st["head"] = ws.tasks()[tid]["head"]
        last.clear()
        last.update({"runner": {"remote": True}, "widget": task_card(tid), "work": {"kind": "bg", "id": tid}})
        emit_task(tid)
        state = ws.tasks()[tid]["status"]
        stop = name_of("project_stop")
        stop_args = {"task_id": tid} if arm == "qwen" else {"id": tid}
        head = (f"Command: {command}\n[started in the background as task {tid}; it runs up to {int(wall)} s]"
                if state == "running" else
                f"Command: {command}\n[task {tid} already ended: exit code {ws.tasks()[tid].get('exit')}]")  # fmt: skip
        early = str(first.get("text") or "")
        return (head + (f"\nFirst output:\n{early[-2500:]}" if early else "")
                + f"\nGo on working: read its output with project_output {json.dumps({'id': tid, 'wait_s': 5})}, "
                  f"stop it with {stop} {json.dumps(stop_args)}. Your other commands share its machine "
                  "(curl http://127.0.0.1:PORT reaches the server it started).")  # fmt: skip

    def state_line(tid: str) -> str:
        t = ws.tasks()[tid]
        secs = f"{round((t.get('ms') or 0) / 1000)} s"
        how = {"running": f"running for {secs}", "done": f"finished after {secs}, exit code {t.get('exit')}",
               "stopped": f"stopped after {secs}", "timed_out": f"stopped at its time limit after {secs}",
               "lost": "lost with its machine"}  # fmt: skip
        return f"Task {tid} (`{t['command'][:120]}`): {how.get(t['status'], t['status'])}."

    def list_tasks() -> str:
        """The turn's background tasks, their states read again from the machine (one call per running task)."""
        for tid in ws.poll():
            emit_task(tid)
        last.clear()
        if not ws.tasks():
            return "No background task in this turn: start one with " + \
                ("run_shell_command and is_background: true." if arm == "qwen" else "project_run and background: true.")
        rows = []
        for tid, t in ws.tasks().items():
            unread = max(0, int(t.get("size") or 0) - int(t.get("read") or 0))
            rows.append("- " + state_line(tid) + (f" Folder: project/{t['directory']}." if t.get("directory") else "")
                        + (f" {unread} bytes of output not read yet." if unread else ""))  # fmt: skip
        running = sum(t.get("status") == "running" for t in ws.tasks().values())
        return f"Background tasks of this turn ({running} running):\n" + "\n".join(rows)

    def run_output(args: dict) -> str:
        rid = str(args.get("id") or "").strip()
        if not rid:
            return list_tasks()
        if re.fullmatch(r"r\d{1,5}", rid):
            return via("project_output", {k: v for k, v in args.items() if k in ("id", "offset")})
        if rid not in ws.tasks():
            raise gitrepo.GitError("not_found", f"no background task {rid!r} in this turn "
                                                f"(tasks: {', '.join(ws.tasks()) or 'none'})")  # fmt: skip
        t = ws.tasks()[rid]
        offset = args.get("offset")
        offset = int(offset) if isinstance(offset, int) and not isinstance(offset, bool) and offset >= 0 else None
        wait = args.get("wait_s")
        wait = max(0, min(cg.BG_WAIT_MAX, int(wait))) if isinstance(wait, int) and not isinstance(wait, bool) else 0
        was = t["status"]
        got = ws.read(rid, offset=offset, limit=cg.OUTPUT_PAGE, wait_s=wait)
        if was == "running" and t["status"] != "running":
            t["told"] = True
            ws.harvest()
        text = str(got.get("text") or "")
        start, nxt, size = int(got.get("offset") or 0), int(got.get("next") or 0), int(got.get("size") or 0)
        last.clear()
        last.update({"work": {"kind": "bg_read", "id": rid, "status": t["status"]}})
        emit_task(rid)
        head = state_line(rid) + f" Output: {size} bytes"
        head += f", bytes {start}-{start + len(text.encode('utf-8'))} shown" if text else ", nothing new"
        more = ""
        if nxt < size:
            more = f"\n[{size - nxt} more bytes not read yet: project_output {json.dumps({'id': rid})}]"
        elif t["status"] == "running":
            more = "\n[no more output yet; it still runs]"
        return head + ":\n" + text + more

    def run_stop(args: dict) -> str:
        tid = str(args.get("task_id" if arm == "qwen" else "id") or "").strip()
        got = ws.stop(tid)
        saved = got["saved"]
        last.clear()
        last.update({"widget": task_card(tid), "work": {"kind": "bg_stop", "id": tid, "status": ws.tasks()[tid]["status"]}})
        emit_task(tid)
        tail = str(ws.tasks()[tid].get("tail") or "")
        return (state_line(tid) + ("\nIts last output:\n" + tail[-1500:] if tail else "")
                + ("\n" + saved.note("en") if saved and saved.sha else ""))  # fmt: skip

    def bg_poll() -> list[str]:
        notes = []
        for tid in ws.poll():
            emit_task(tid)
            t = ws.tasks()[tid]
            unread = max(0, int(t.get("size") or 0) - int(t.get("read") or 0))
            notes.append(state_line(tid) + (f" {unread} bytes of its output not read yet: project_output "
                                            f"{json.dumps({'id': tid})}." if unread else ""))  # fmt: skip
        return notes

    def bg_end(steps) -> None:
        ws.end()
        for tid in ws.tasks():
            emit_task(tid)
            for s in steps or []:
                w = (getattr(s, "info", None) or {}).get("widget")
                if isinstance(w, dict) and (w.get("bg") or {}).get("id") == tid:
                    s.info["widget"] = task_card(tid)

    live["bg_poll"], live["bg_end"] = bg_poll, bg_end

    # ---------------------------------------------------------------- screenshot, conversion

    def run_shot(args: dict) -> str:
        url, path = str(args.get("url") or "").strip(), str(args.get("path") or "").strip()
        if bool(url) == bool(path):
            raise gitrepo.GitError("bad_target", "give either url (http://127.0.0.1:PORT/…) or path (a project file)")
        width = int(args.get("width") or 1280)
        height = int(args.get("height") or (800 if width > 600 else 740))
        got = ws.screenshot(url or path, width=width, height=height, full=args.get("full_page") is True,
                            dark=args.get("dark") is True)  # fmt: skip
        info = got["info"]
        errs = [str(e)[:200] for e in (info.get("console_errors") or [])][:5] + \
            [str(e)[:200] for e in (info.get("page_errors") or [])][:5]  # fmt: skip
        name = f"capture-{got['width']}x{got['height']}.png"
        summary = (f"{got['url']} — {got['width']}×{got['height']} px · statut {info.get('status')} · « {info.get('title') or ''} »"
                   if fr else f"{got['url']} — {got['width']}×{got['height']} px · status {info.get('status')} · « {info.get('title') or ''} »")  # fmt: skip
        card = terminal_card(f"bird-shot {got['url']} --width {got['width']}",
                             {"stdout": summary + ("\n" + "\n".join(errs) if errs else ""), "exit_code": 0,
                              "duration_ms": info.get("ms"), "network": "isolated"}, [], "sh",
                             runner_kind="private")  # fmt: skip
        card["images"] = [{"name": name, "mime": "image/png", "data": base64.b64encode(got["png"]).decode("ascii")}]
        last.clear()
        last.update({"runner": {"remote": True}, "widget": card, "work": {"kind": "shot", "ok": not errs}})
        over = int(info.get("overflow_px") or 0)
        return (f"Screenshot of {got['url']} at {got['width']}×{got['height']} px (the user sees it): HTTP status "
                f"{info.get('status')}, title « {info.get('title') or ''} », page height {info.get('doc_height')} px, "
                f"horizontal overflow {over} px, {len(errs)} console or page errors"
                + (":\n" + "\n".join(errs) if errs else ".")
                + (f"\nVisible text (start): {str(info.get('text') or '')[:400]}" if info.get("text") else ""))  # fmt: skip

    def run_convert(args: dict) -> str:
        got = ws.convert(str(args.get("source") or ""), str(args.get("output") or ""))
        saved = got["saved"]
        card = terminal_card(f"bird-convert {args.get('source')} {got['path']}",
                             {"stdout": f"{got['path']} · {got['bytes']} o · {got['tool']}" if fr else
                                        f"{got['path']} · {got['bytes']} B · {got['tool']}",
                              "exit_code": 0, "duration_ms": got.get("ms"), "network": "isolated"},
                             [got["path"]], "sh", runner_kind="private")  # fmt: skip
        imgs = pictures(saved)
        if imgs:
            card["images"] = imgs
        last.clear()
        last.update({"runner": {"remote": True}, "widget": card, "work": {"kind": "convert", "path": got["path"]}})
        return (f"Converted with {got['tool']}: {got['path']} ({got['bytes']} bytes, checked)."
                + ("\n" + saved.note("en") if saved and saved.sha else ""))  # fmt: skip

    # ---------------------------------------------------------------- the qwen arm's file tools, on the project's

    def via(name: str, mapped: dict) -> str:
        """``mapped`` given to the ``project_*`` tool ``name``; its result (and its card) as this tool's."""
        out = base[name].run(mapped)
        got = base[name].after() if base[name].after else {}
        last.clear()
        last.update(got or {})
        return qwen_text(out) if arm == "qwen" else out

    def q_read(args: dict) -> str:
        a = {"path": args.get("file_path")}
        off, lim = args.get("offset"), args.get("limit")
        if isinstance(off, int) and not isinstance(off, bool) and off >= 0:
            a["from_line"] = off + 1
            if isinstance(lim, int) and not isinstance(lim, bool) and lim > 0:
                a["to_line"] = off + lim
        elif isinstance(lim, int) and not isinstance(lim, bool) and lim > 0:
            a["from_line"], a["to_line"] = 1, lim
        return via("project_read", a)

    def message(verb_fr: str, verb_en: str, path: str) -> str:
        return (f"{verb_fr} {path}" if fr else f"{verb_en} {path}")[:72]

    def q_write(args: dict) -> str:
        path = str(args.get("file_path") or "")
        return via("project_write", {"path": path, "content": args.get("content") or "",
                                     "message": message("Écrire", "Write", path)})  # fmt: skip

    def q_edit(args: dict) -> str:
        path = str(args.get("file_path") or "")
        old, new = args.get("old_string"), args.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str):
            raise gitrepo.GitError("bad_edit", "old_string and new_string are texts")
        if old == "":
            exists = gitrepo.clean_path(path) in store.open(token).files_at(None, paths=[gitrepo.clean_path(path)])
            if exists:
                raise gitrepo.GitError("bad_edit", f"{path} exists: give the exact text to replace in old_string "
                                                   "(an empty old_string only creates a missing file)")  # fmt: skip
            return via("project_write", {"path": path, "content": new, "message": message("Créer", "Create", path)})
        e = {"old": old, "new": new}
        if args.get("replace_all") is True:
            e["replace_all"] = True
        if isinstance(args.get("line"), int) and not isinstance(args.get("line"), bool):
            e["line"] = args["line"]
        return via("project_edit", {"path": path, "edits": [e], "message": message("Modifier", "Change", path)})

    def under(path: str, pattern: str) -> str:
        p = str(path or "").strip().strip("/")
        if p in ("", "."):
            return pattern
        gitrepo.clean_path(p)
        return f"{p}/{pattern}"

    def q_glob(args: dict) -> str:
        return via("project_files", {"glob": under(args.get("path"), str(args.get("pattern") or "**/*")),
                                     "sort": "recent"})  # fmt: skip

    def q_grep(args: dict) -> str:
        a = {"text": args.get("pattern")}
        g = str(args.get("glob") or "").strip()
        if args.get("path") or g:
            a["glob"] = under(args.get("path"), g or "**/*")
        if isinstance(args.get("limit"), int) and not isinstance(args.get("limit"), bool):
            a["limit"] = max(1, min(cg.SEARCH_LIMIT, args["limit"]))
        return via("project_search", a)

    def q_list(args: dict) -> str:
        raw = str(args.get("path") or "").strip().strip("/")
        folder = "" if raw in ("", ".") else gitrepo.clean_path(raw)
        r = store.open(token)
        head = r.ref()
        tree = r.read_tree(r.commit_of(head).tree) if head else {}
        pre = folder + "/" if folder else ""
        files, dirs = {}, {}
        for p, (mode, sha) in tree.items():
            if not p.startswith(pre):
                continue
            rest = p[len(pre) :]
            if "/" in rest:
                d = rest.split("/", 1)[0]
                dirs[d] = dirs.get(d, 0) + 1
            else:
                files[rest] = len(r.get(sha)[1]) if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) else 0
        if folder and not files and not dirs:
            raise gitrepo.GitError("not_found", f"{folder} is not a folder of the project")
        ignore = [str(x) for x in args.get("ignore") or [] if isinstance(x, str)][:20]
        rows = [f"[DIR] {d}/ ({n} files)" for d, n in sorted(dirs.items()) if not any(glob_ok(d, i) for i in ignore)]
        rows += [f"{f} ({n} bytes)" for f, n in sorted(files.items()) if not any(glob_ok(f, i) for i in ignore)]
        last.clear()
        return (f"Folder {folder or '/'} ({len(dirs)} folders, {len(files)} files):\n" + "\n".join(rows)
                + "\n(node_modules, .venv, dist and other ignored folders live on the machine only: list them with "
                  "run_shell_command)")  # fmt: skip

    def glob_ok(name: str, pat: str) -> bool:
        return cg.glob_match(name, pat)

    def q_todo(args: dict) -> str:
        todos = []
        for t in args.get("todos") or []:
            if isinstance(t, dict):
                status = {"completed": "done"}.get(t.get("status"), t.get("status"))
                todos.append({k: v for k, v in {"id": t.get("id"), "text": t.get("content") or t.get("text"),
                                                "status": status}.items() if v is not None})  # fmt: skip
        return via("todo_write", {"todos": todos})

    # ---------------------------------------------------------------- the tools

    def after() -> dict:
        out = dict(last)
        last.clear()
        return out

    def wrap(fn):
        def run(args: dict) -> str:
            last.clear()
            try:
                out = fn(args)
            except gitrepo.GitError as e:
                raise guard.ToolError(qwen_text(f"{e.code}: {e.detail}" if e.detail else e.code)
                                      if arm == "qwen" else (f"{e.code}: {e.detail}" if e.detail else e.code)) from None  # fmt: skip
            except WorkspaceError as e:
                raise guard.ToolError(str(e)) from None
            except guard.ToolError as e:
                raise guard.ToolError(qwen_text(str(e)) if arm == "qwen" else str(e)) from None
            except (TypeError, ValueError, KeyError) as e:
                raise guard.ToolError(f"invalid arguments ({type(e).__name__})") from None
            return out

        return run

    def tool(name: str, props: dict, required: list[str], fn, risk: str) -> ExtraTool:
        (lab_fr, lab_en), (title_fr, title_en) = LABELS[name]
        shown = {"server": server, "tool": name, "title": title_fr if fr else title_en, "project": True,
                 "atelier": True}  # fmt: skip
        if risk == "exec":
            shown["runner"] = {"remote": True}
        return ExtraTool(name, cg._schema(name, described(name, network), props, required), wrap(fn), read_only=risk == "read",
                         label=lab_fr if fr else lab_en, origin="project", risk=risk, after=after, info=shown)  # fmt: skip

    path_s = {"type": "string", "maxLength": gitrepo.MAX_PATH}
    rid_s = {"type": "string", "pattern": "^(r[0-9]{1,5}|b[0-9a-f]{8})$"}
    exec_tools = [
        tool("project_output", {"id": rid_s, "offset": {"type": "integer", "minimum": 0},
                                "wait_s": {"type": "integer", "minimum": 0, "maximum": cg.BG_WAIT_MAX}}, [],
             run_output, "read"),
        tool("screenshot_page", {"url": {"type": "string", "maxLength": 300}, "path": path_s,
                                 "width": {"type": "integer", "minimum": 320, "maximum": 1920},
                                 "height": {"type": "integer", "minimum": 240, "maximum": 2400},
                                 "full_page": {"type": "boolean"}, "dark": {"type": "boolean"}}, [], run_shot, "exec"),
        tool("convert_document", {"source": path_s, "output": path_s}, ["source", "output"], run_convert, "exec"),
    ]  # fmt: skip
    if arm == "qwen":
        dir_s = {"type": "string", "maxLength": gitrepo.MAX_PATH}
        out = [
            tool("run_shell_command", {"command": {"type": "string", "minLength": 1, "maxLength": cg.COMMAND_MAX},
                                       "is_background": {"type": "boolean"},
                                       "timeout": {"type": "integer", "minimum": 1, "maximum": TIMEOUT_MS_MAX},
                                       "description": {"type": "string", "maxLength": 80}, "directory": dir_s},
                 ["command"], run_command, "exec"),
            tool("read_file", {"file_path": path_s, "offset": {"type": "integer", "minimum": 0},
                               "limit": {"type": "integer", "minimum": 1, "maximum": 1000}}, ["file_path"], q_read, "read"),
            tool("write_file", {"file_path": path_s, "content": {"type": "string", "maxLength": cg.WRITE_MAX}},
                 ["file_path", "content"], q_write, "write"),
            tool("edit", {"file_path": path_s, "old_string": {"type": "string", "maxLength": 20_000},
                          "new_string": {"type": "string", "maxLength": 60_000}, "replace_all": {"type": "boolean"},
                          "line": {"type": "integer", "minimum": 1}},
                 ["file_path", "old_string", "new_string"], q_edit, "write"),
            tool("glob", {"pattern": {"type": "string", "minLength": 1, "maxLength": 100}, "path": dir_s},
                 ["pattern"], q_glob, "read"),
            tool("grep_search", {"pattern": {"type": "string", "minLength": 2, "maxLength": 200},
                                 "glob": {"type": "string", "maxLength": 100}, "path": dir_s,
                                 "limit": {"type": "integer", "minimum": 1, "maximum": cg.SEARCH_LIMIT}},
                 ["pattern"], q_grep, "read"),
            tool("list_directory", {"path": dir_s, "ignore": {"type": "array", "maxItems": 20,
                                                              "items": {"type": "string", "maxLength": 60}}},
                 [], q_list, "read"),
            tool("todo_write", {"todos": {"type": "array", "maxItems": cg.TODO_MAX, "items": {
                     "type": "object", "additionalProperties": False, "required": ["content", "status"], "properties": {
                         "id": {"type": "string", "maxLength": 40},
                         "content": {"type": "string", "minLength": 1, "maxLength": 120},
                         "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]}}}}},
                 ["todos"], q_todo, "read"),
            tool("task_stop", {"task_id": {"type": "string", "pattern": "^b[0-9a-f]{8}$"}}, ["task_id"], run_stop, "read"),
            *exec_tools,
            base["project_diff"], base["project_undo"],
        ]  # fmt: skip
        live["examples"] = {**(live.get("examples") or {}), **EXAMPLES}
        return out
    live["examples"] = {**(live.get("examples") or {}),
                        **{k: EXAMPLES[k] for k in ("project_run", "project_stop", "screenshot_page", "convert_document")}}
    keep = [t for n, t in base.items() if n != "project_output"]
    out = [*keep,
           tool("project_run", {"command": {"type": "string", "minLength": 1, "maxLength": cg.COMMAND_MAX},
                                "timeout_s": {"type": "integer", "minimum": 5, "maximum": BG_LIMIT_S},
                                "background": {"type": "boolean"}, "directory": {"type": "string", "maxLength": 200}},
                ["command"], run_command, "exec"),
           tool("project_stop", {"id": {"type": "string", "pattern": "^b[0-9a-f]{8}$"}}, ["id"], run_stop, "read"),
           *exec_tools]  # fmt: skip
    return out
