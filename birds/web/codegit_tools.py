"""The tools a turn gets when a code project is open in the canvas (docs/CODE_PROJECTS.md § Le modèle et le projet):
read the project's tree, read a file, search it, change a file (a patch, committed with the model's own message),
and run a command on Bird Runner. They join the turn through the same door as a Studio agent's MCP tools
(``birds/harness/extras.py``): validated against their schema, audited, every result treated as untrusted data (a
stranger's repository can hold anything), and the step's card says « Projet » with the tool's name.

- Reading and changing stay in the person's own project (every change is a commit: « Restaurer » brings any version
  back), so they do not ask first; after a result that looked like orders, they ask, like every extra tool.
- ``project_run`` runs only on Bird Runner (the project sent as a .zip into the conversation's folder there, network
  off, CPU / memory / time limits), never on this server. Since 11/12/2026 it no longer asks the person before each
  command (owner: « laisse bird utiliser le birdrunner par défaut, ne demande que si la personne a mis dans les
  paramètres de demander à chaque fois »): the runner has no network interface and holds none of the person's data,
  only a copy of the project, so a command can send nothing out and change nothing the person keeps. It still asks
  for an install (a package registry is reached), after a result that looked like orders, and always when the
  person chose « ask before each execution » (``Config.runner_ask``; birds/canvas/work.py ``WorkPolicy.ask_runs``).
"""

from __future__ import annotations

import fnmatch
import io
import json
import os
import re
import time
import zipfile

from birds.canvas import code as codemod
from birds.canvas import commitmsg, gitrepo
from birds.canvas import work as workmod
from birds.canvas.coderepair import (
    bad_append,
    decode_edits,
    decode_entities,
    incomplete_html,
    placeholder_only,
    wrong_kind,
)
from birds.harness.extras import ExtraTool

READ_LINES = 300
# the commit subject of a write: one line, said to be short; a longer one is shortened (commitmsg.shorten), never a
# refused call, which made the model send the whole file again
MESSAGE = {"type": "string", "minLength": 3,
           "description": f"commit subject, one line of {commitmsg.SUBJECT_MAX} characters at most"}
READ_CHARS = 16_000
LIST_MAX = 400
HITS_MAX = 60
COMMAND_MAX = 2000


def _require_exit(result: dict) -> None:
    # A transport-level "ok" is not a process exit. In particular False == 0 in Python.
    code = result.get("exit_code")
    if not result.get("timed_out") and (not isinstance(code, int) or isinstance(code, bool)):
        raise gitrepo.GitError("runner", "No exit status received. The command result is unknown.")


def _schema(name: str, desc: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": required, "additionalProperties": False}}}


DESC = {
    "project_files": "List the files of the code project open in the canvas (path and size). Optional glob filter.",
    "project_read": "Read a file of the open code project, with line numbers (a range for long files).",
    "project_search": "Search a text (case-insensitive) in the files of the open code project: path:line: line.",
    "project_edit": "Change one file of the open code project: replace the exact text `search` by `replace` (an "
                    "empty `search` creates the file). Saved as a new version (git commit) with `message`: one line, "
                    "imperative, ≤ 72 characters, saying what the change does.",
    "project_run": "Run one shell command (tests, a build, a script) in the open code project on Bird's isolated "
                   "remote computer (no network). Returns the output and the exit code.",
}  # fmt: skip


def tools(store, token: str, *, lang: str = "fr", cfg=None, on_commit=None) -> list[ExtraTool]:
    """The project's tools for one turn (``project_run`` only with a runner configured). ``on_commit(sha)``: told
    of each new commit (the page reloads the project after the turn)."""
    try:
        name = (store.meta(token).get("name") or "Projet")[:60]
        store.open(token)
    except gitrepo.GitError:
        return []
    server = f"Projet · {name}" if lang != "en" else f"Project · {name}"

    def repo():
        return store.open(token)

    def run_files(args: dict) -> str:
        r = repo()
        tree = r.read_tree(r.commit_of(r.resolve(None)).tree)
        pat = str(args.get("glob") or "").strip()
        rows = []
        for path in sorted(tree):
            if pat and not fnmatch.fnmatch(path, pat):
                continue
            mode, sha = tree[path]
            size = len(r.get(sha)[1]) if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) else 0
            rows.append(f"{path}  ({size} B)" if mode != gitrepo.MODE_GITLINK else f"{path}  (submodule, not fetched)")
        more = f"\n… {len(rows) - LIST_MAX} more" if len(rows) > LIST_MAX else ""
        return f"{len(rows)} files on branch {r.head_branch()}:\n" + "\n".join(rows[:LIST_MAX]) + more

    def run_read(args: dict) -> str:
        r = repo()
        path = gitrepo.clean_path(args.get("path"))
        data = r.files_at(None, paths=[path]).get(path)
        if data is None:
            raise gitrepo.GitError("not_found", path)
        if gitrepo.is_binary(data):
            return f"{path} is a binary file ({len(data)} bytes): not shown."
        lines = data.decode("utf-8", "replace").split("\n")
        a = max(1, int(args.get("from_line") or 1))
        b = min(len(lines), int(args.get("to_line") or a + READ_LINES - 1), a + READ_LINES - 1)
        out = "\n".join(f"{i:>5}  {lines[i - 1]}" for i in range(a, b + 1))
        tail = f"\n(lines {a}-{b} of {len(lines)})" if b < len(lines) or a > 1 else ""
        return f"{path}:\n" + out[:READ_CHARS] + tail

    def run_search(args: dict) -> str:
        r = repo()
        needle = str(args.get("text") or "").casefold()
        if len(needle) < 2:
            raise gitrepo.GitError("bad_search")
        pat = str(args.get("glob") or "").strip()
        hits = []
        for path, data in sorted(r.files_at().items()):
            if (pat and not fnmatch.fnmatch(path, pat)) or gitrepo.is_binary(data):
                continue
            for i, line in enumerate(data.decode("utf-8", "replace").split("\n"), 1):
                if needle in line.casefold():
                    hits.append(f"{path}:{i}: {line.strip()[:200]}")
                    if len(hits) >= HITS_MAX:
                        return "\n".join(hits) + "\n(first matches only)"
        return "\n".join(hits) or "No match."

    def run_edit(args: dict) -> str:
        r = repo()
        path = gitrepo.clean_path(args.get("path"))
        search, replace = str(args.get("search") or ""), str(args.get("replace") or "")
        with store.lock(token):
            head = r.ref()
            tree = r.read_tree(r.commit_of(head).tree)
            files = {p: (m, r.get(s)[1]) for p, (m, s) in tree.items()
                     if m in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC, gitrepo.MODE_LINK)}  # fmt: skip
            old = files.get(path)
            if old is None:
                if search.strip():
                    raise gitrepo.GitError("not_found", f"{path} does not exist: give an empty search to create it")
                new_text, mode = replace, gitrepo.MODE_FILE
            else:
                if gitrepo.is_binary(old[1]):
                    raise gitrepo.GitError("binary", path)
                text = old[1].decode("utf-8", "replace")
                if not search:
                    raise gitrepo.GitError("bad_edit", "search is empty but the file exists: quote the lines to change")
                if text.count(search) > 1:
                    raise gitrepo.GitError("bad_edit", "the search text appears several times: quote more lines")
                block = f"<<<<<<< SEARCH\n{search}\n=======\n{replace}\n>>>>>>> REPLACE"
                got, applied, _ = codemod.apply_edits(text, block)
                if not applied:
                    raise gitrepo.GitError("bad_edit", "the search text is not in the file: read it again first")
                new_text, mode = got, old[0]
            files[path] = (mode, new_text.encode("utf-8"))
            gitlinks = {p: v for p, v in tree.items() if v[0] == gitrepo.MODE_GITLINK}
            entries = {p: (m, r.put("blob", d)) for p, (m, d) in files.items()}
            entries.update(gitlinks)
            gitrepo.check_files({p: d for p, (m, d) in files.items()})
            new_tree = r.write_tree(entries)
            if new_tree == r.commit_of(head).tree:
                return f"{path}: nothing changed."
            from .codegit_web import _changes_between

            changes = _changes_between(r, head, new_tree)
            message = (commitmsg.check({"subject": commitmsg.shorten(args.get("message"))})
                       or commitmsg.fallback(changes, lang))
            sha = r._commit_tree(new_tree, [head], message, ("Bird", "bird@askbird.io"), r.head_branch(), head)
            meta = store.meta(token)
            meta.setdefault("sources", {})[sha] = "model"
            store.write_meta(token, meta)
        if on_commit:
            on_commit(sha)
        c = changes[0] if changes else {"plus": 0, "minus": 0}
        return f"Saved as version {sha[:7]} « {message.split(chr(10))[0]} » ({path} +{c['plus']} −{c['minus']})."

    def run_command(args: dict) -> str:
        from birds.harness import runner

        command = str(args.get("command") or "").strip()
        if not command or len(command) > COMMAND_MAX or "\0" in command:
            raise gitrepo.GitError("bad_command")
        r = repo()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            tree = r.read_tree(r.commit_of(r.resolve(None)).tree)
            for path, (mode, sha) in tree.items():
                if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC):
                    info = zipfile.ZipInfo(path)
                    info.external_attr = ((0o100755 if mode == gitrepo.MODE_EXEC else 0o100644) & 0xFFFF) << 16
                    z.writestr(info, r.get(sha)[1])
        session = runner.session_of(cfg) + "p"
        try:
            runner.put_file(cfg, session, "project.zip", buf.getvalue())
            script = ("rm -rf project && python3 -c \"import zipfile,os;z=zipfile.ZipFile('project.zip');"
                      "z.extractall('project');[os.chmod('project/'+i.filename,(i.external_attr>>16)&0o777) "
                      "for i in z.infolist() if (i.external_attr>>16)&0o111]\" && cd project && " + command)  # fmt: skip
            got = runner.execute(cfg, script, kind="shell", timeout=float(getattr(cfg, "python_wall_s", 30) or 30),
                                 session=session)  # fmt: skip
        except runner.RunnerError as e:
            raise gitrepo.GitError("runner", str(e)) from None
        _require_exit(got)
        out = str(got.get("stdout") or "")[-6000:]
        err = str(got.get("stderr") or "")[-3000:]
        state = "timed out" if got.get("timed_out") else f"exit code {got.get('exit_code')}"
        return f"$ {command}\n{out}" + (f"\n[stderr]\n{err}" if err.strip() else "") + f"\n[{state}]"

    def wrap(fn):
        def run(args: dict) -> str:
            from birds.harness import guard

            try:
                return fn(args)
            except gitrepo.GitError as e:
                raise guard.ToolError(f"{e.code}: {e.detail}" if e.detail else e.code) from None
            except (TypeError, ValueError) as e:
                raise guard.ToolError(f"invalid arguments ({type(e).__name__})") from None

        return run

    def info(tool: str, title: str) -> dict:
        return {"server": server, "tool": tool, "title": title, "project": True}

    fr = lang != "en"
    out = [
        ExtraTool("project_files", _schema("project_files", DESC["project_files"],
                  {"glob": {"type": "string", "maxLength": 100}}, []), wrap(run_files), read_only=True,
                  label="Fichiers du projet" if fr else "Project files", origin="project",
                  info=info("project_files", "Fichiers" if fr else "Files")),
        ExtraTool("project_read", _schema("project_read", DESC["project_read"],
                  {"path": {"type": "string", "maxLength": gitrepo.MAX_PATH},
                   "from_line": {"type": "integer", "minimum": 1}, "to_line": {"type": "integer", "minimum": 1}},
                  ["path"]), wrap(run_read), read_only=True, label="Lire un fichier" if fr else "Read a file",
                  origin="project", info=info("project_read", "Lire" if fr else "Read")),
        ExtraTool("project_search", _schema("project_search", DESC["project_search"],
                  {"text": {"type": "string", "minLength": 2, "maxLength": 200},
                   "glob": {"type": "string", "maxLength": 100}}, ["text"]), wrap(run_search), read_only=True,
                  label="Chercher" if fr else "Search", origin="project",
                  info=info("project_search", "Chercher" if fr else "Search")),
        ExtraTool("project_edit", _schema("project_edit", DESC["project_edit"],
                  {"path": {"type": "string", "maxLength": gitrepo.MAX_PATH},
                   "search": {"type": "string", "maxLength": 20_000},
                   "replace": {"type": "string", "maxLength": 60_000},
                   "message": MESSAGE},
                  ["path", "search", "replace", "message"]), wrap(run_edit), read_only=True,
                  label="Modifier et enregistrer" if fr else "Change and save", origin="project",
                  info=info("project_edit", "Modifier (commit)" if fr else "Change (commit)")),
    ]  # fmt: skip
    from birds.harness import runner

    if cfg is not None and runner.configured(cfg):
        out.append(ExtraTool("project_run", _schema("project_run", DESC["project_run"],
                             {"command": {"type": "string", "minLength": 1, "maxLength": COMMAND_MAX}}, ["command"]),
                             wrap(run_command), read_only=False, sandboxed=True,
                             asks=lambda a: workmod.is_install(a.get("command")),
                             label="Lancer une commande" if fr else "Run a command", origin="project",
                             info=info("project_run", "Commande (Bird Runner)" if fr else "Command (Bird Runner)")))  # fmt: skip
    return out


_TOKEN = re.compile(r"^cp_[0-9a-f]{32}$")


def ref_in(raw) -> dict | None:
    """The project reference the browser sent with the canvas ({id, head, branch, auto}), checked; None otherwise.
    ``auto``: the project Bird made by itself for a page of the canvas (docs/CODE_PROJECTS.md § automatique)."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not _TOKEN.match(raw["id"]):
        return None
    head = raw.get("head") if isinstance(raw.get("head"), str) and re.fullmatch(r"[0-9a-f]{40}", raw["head"]) else None
    return {"id": raw["id"], "head": head, **({"auto": True} if raw.get("auto") is True else {})}


# ---------------------------------------------------------------------------------------------------------------------
# The work loop's tools (birds/canvas/work.py, docs/CODE_PROJECTS.md « Bird travaille en boucle »): offered only to a
# model whose profile has ``work_loop`` (Bird 35B), in canvas turns on a code project. The 4B keeps ``tools`` above,
# byte for byte (its ``project_run`` step has no console card). Same door (extras.call: schema, audit, redaction,
# injection scan, untrusted wrapping), each tool
# with its risk: reads never ask, writes never ask (every write is a commit: reversible), runs follow the policy.

WRITE_MAX = 200_000  # characters of one project_write
DIFF_CHARS = 12_000  # of a project_diff passed back
CARD_DIFF_LINES = 200  # of a change shown on the step's card
DELETE_MAX = 50
TODO_MAX = 12

WORK_DESC = {
    "project_edit": "Change one file of the open code project with exact replacements: each edit replaces the text "
                    "`old` (quoted exactly as in the file, without line numbers; it must match once unless "
                    "replace_all; when it is in the file several times, `line` gives the line number of the one to "
                    "change) by `new`. All edits apply or none. Saved as a new version (git commit) with "
                    "`message`: one imperative line ≤ 72 characters. On failure the error shows the file's lines: "
                    "correct the call from them, without reading the file again. The file must have been read "
                    "first (project_read).",
    "project_files": "List the files of the open code project (path and size). `glob` filters (`js/*.js`, "
                     "`**/*.test.js`); sort: \"recent\" lists the most recently changed first.",
    "project_read": "Read a file of the open code project, with line numbers (from_line / to_line for a long file; "
                    "the result gives the exact arguments of the next page). Read a file before you change it.",
    "project_search": "Search the files of the open code project: `text` is a regular expression, case-insensitive "
                      "(read as plain text when it is not a valid one). `glob` limits the files, `context` adds that "
                      "many lines around each match, `limit` caps the matches (60). Returns path:line: line.",
    "project_write": "Create a file of the open code project, or replace a whole file, with `content` (append: true "
                     "adds `content` at the end of the file instead: write a long file in parts). Saved as a new "
                     "version (git commit) with `message`. An existing file must have been read first; prefer "
                     "project_edit to change part of it.",
    "project_delete": "Delete files of the open code project (`paths`). Saved as a new version with `message`.",
    "project_move": "Rename or move one file of the open code project (`from` → `to`). Saved as a new version.",
    "project_diff": "Show what changed in the open code project: since the start of this turn (default), or since a "
                    "version sha. Unified diff.",
    "project_undo": "Bring the open code project back to an earlier version of this turn (`to`: a sha this turn "
                    "made, or « turn » for the version the turn started from), as a new commit (nothing is lost).",
    "project_run": "Run one shell command (tests, a build, a script) in the open code project on Bird's isolated "
                   "remote computer (no network; files kept between runs of this turn, node_modules included). "
                   "Returns the output and the exit code. Run the tests again after each fix.",
    "project_run_bg": "Run one shell command (tests, a build, a script) in the open code project on Bird's isolated "
                      "remote computer (no network; files kept between runs of this turn, node_modules included). "
                      "Returns the output and the exit code. Run the tests again after each fix. With background: "
                      "true, a long command (a dev server, a long test suite, a watch build) starts and returns at "
                      "once with a task id: go on working, read its output with project_output, stop it with "
                      "project_stop; while it runs, your other commands share its machine (curl "
                      "http://127.0.0.1:PORT reaches the server it started).",
    "project_output": "Read output by pages: of a background task (its id, b…), or the whole output of a run that was "
                      "cut (its id, r…). Without offset, the next unread page; wait_s waits up to that many seconds "
                      "for a running task to print more or end, and says its state and exit code.",
    "project_output_run": "Read by pages the whole output of a run or a result that was cut (its id, r…, given with "
                          "the cut). Without offset, the next unread page.",
    "project_stop": "Stop a background task (its id, b…) and get its state and the end of its output.",
    "todo_write": "Keep your to-do list for this task (shown to the user): the whole list each time, each item with "
                  "a status pending | in_progress | done. Use it for work of 3 steps or more; tick items as you go.",
}  # fmt: skip

# The project kept between runs of a turn on Bird Runner (its node_modules, a build): the new version is unzipped over
# it, and only the files the previous version had and this one has not are removed (a manifest written next to it)
SYNC = ("python3 -c \"import zipfile,os,json\n"
        "z=zipfile.ZipFile('project.zip');new={i.filename for i in z.infolist()}\n"
        "os.makedirs('project',exist_ok=True)\n"  # extractall creates nothing for an empty new project
        "old=set(json.load(open('.bird_manifest'))) if os.path.exists('.bird_manifest') else set()\n"
        "for p in old-new:\n"
        " f=os.path.join('project',p)\n"
        " if os.path.islink(f) or os.path.isfile(f): os.remove(f)\n"
        "z.extractall('project')\n"
        "for i in z.infolist():\n"
        " m=(i.external_attr>>16)&0o777\n"
        " m and os.chmod(os.path.join('project',i.filename),m)\n"
        "json.dump(sorted(new),open('.bird_manifest','w'))\"")  # fmt: skip


READ_LINE_CHARS = 2000  # of one line shown by the loop's project_read (a minified file: its lines are cut, and said)
SEARCH_LIMIT = 200  # matches one project_search may ask for (HITS_MAX when it asks nothing)
SEARCH_CONTEXT = 5  # lines around a match, at most
SEARCH_LINE = 2000  # characters of one line a pattern is tried on (a minified file never stalls a search)
SEARCH_FILE = 2_000_000  # bytes of one file searched
RECENT_LOG = 200  # versions walked to sort the files by their last change
SHOWN_FILE = 120_000  # characters of a file the first message may have shown whole (``mark_shown``)

# One valid call of each tool, shown with a schema error (« tool errors as data », qwen-code coreToolScheduler: the
# refusal names the argument and gives the model something right to copy, never only « is not of type »)
EXAMPLES = {
    "project_files": {"glob": "js/*.js", "sort": "recent"},
    "project_read": {"path": "js/app.js", "from_line": 1, "to_line": 120},
    "project_search": {"text": "function\\s+render\\w*", "glob": "*.js", "context": 2},
    "project_edit": {"path": "js/app.js", "edits": [{"old": "let speed = 200;", "new": "let speed = 250;"}],
                     "message": "Slow the game down"},
    "project_write": {"path": "css/style.css", "content": "body { margin: 0; }\n", "message": "Add the stylesheet"},
    "project_delete": {"paths": ["old.js"], "message": "Remove the unused script"},
    "project_move": {"from": "main.js", "to": "js/app.js", "message": "Move the script into js/"},
    "project_diff": {"since": "turn"},
    "project_undo": {"to": "turn"},
    "project_run": {"command": "node --test", "timeout_s": 60},
    "project_output": {"id": "r1", "offset": 4000},
    "project_stop": {"id": "b1a2b3c4"},
    "todo_write": {"todos": [{"text": "Write js/game.js", "status": "in_progress"},
                             {"text": "Check the page", "status": "pending"}]},
}  # fmt: skip
READ_FIRST = {
    "never": "{path} exists and you have not read it in this turn: nothing was changed. Read it first with "
             "project_read {args}, then change part of it with project_edit (or replace it whole with project_write).",
    "stale": "{path} changed since you read it (it is another version now): nothing was changed. Read it again with "
             "project_read {args}, then redo your change on what it really holds.",
}  # fmt: skip


# A write whose text stands for text it does not hold (« // rest of code ... », « <!-- unchanged --> », « # … reste
# du code inchangé … »): saved as it is, the file loses its real content. Adapted from qwen-code v1.0.0-preview
# ``tools/omissionPlaceholderDetector.ts`` (Apache-2.0; there: a comment line that is only « rest of code… »,
# « unchanged code… », « rest of methods… »), with the French forms a French request brings. Only a line that is
# NOTHING BUT the marker counts (a comment sign or brackets around it, an ellipsis or the « unchanged » family), and
# only when the text it replaces did not hold that line already: a tutorial that shows such a line stays writable.
_OMIT_OPEN = r"(?://+|#+|/\*+|<!--+|\{/\*|--|;+|%+)"
_OMIT_BODY = (
    r"(?:the\s+|le\s+|la\s+|les\s+|du\s+)?(?:"
    r"(?:rest|remaining|remainder|reste|suite)\b(?:\s+(?:of|du|de|des|de\s+la))?(?:\s+[\w'’-]+){0,4}"
    r"|(?:(?:[\w'’-]+\s+){0,3})(?:unchanged|unmodified|inchang[ée]e?s?|identique|as\s+before|comme\s+avant|"
    r"same\s+as\s+(?:before|above))(?:\s+[\w'’-]+){0,3}"
    r"|(?:existing|previous|original|other)\s+(?:code|content|methods?|functions?|styles?|rules?|markup|html|css|js|"
    r"imports?|tests?|items?|rows?)(?:\s+[\w'’-]+){0,3}"
    r"|(?:code|contenu|styles?|fonctions?|méthodes?)\s+(?:existante?s?|précédente?s?|d'origine)(?:\s+[\w'’-]+){0,3}"
    r")"
)
_DOTS = r"(?:\.{3,}|…)"
_OMISSION = re.compile(
    rf"^\s*(?:{_OMIT_OPEN}\s*[\[(]?\s*{_DOTS}?\s*[\[(]?\s*{_OMIT_BODY}\s*(?:here|ici)?\s*{_DOTS}?\s*[\])]?\s*(?:\*/\}}?|--+>)?"
    rf"|[\[(]\s*{_DOTS}?\s*{_OMIT_BODY}\s*{_DOTS}\s*[\])]"
    rf"|{_DOTS}\s*{_OMIT_BODY}\s*{_DOTS})\s*$", re.I)  # fmt: skip
_OMIT_NEEDS_DOTS = re.compile(r"\b(?:rest|remaining|remainder|reste|suite|existing|previous|original|other|existante?s?|"
                              r"précédente?s?|origine)\b", re.I)  # fmt: skip
OMITTED = ("the text you sent holds a placeholder instead of real content (line {n}: « {line} »). Saved as it is, "
           "{path} would lose what that line stands for. Nothing was saved. Either change only the part that changes "
           "with project_edit (quote the exact lines to replace), or send the whole real text: every line, no "
           "« rest of code » marker.")  # fmt: skip


def omission(new: str, old: str = "") -> tuple[int, str] | None:
    """(line number, the line) of the first omission placeholder ``new`` holds and ``old`` did not, else None. The
    « rest of / existing » family needs an ellipsis on the line (« // rest of the game loop » alone is a title);
    the « unchanged » family does not (« <!-- unchanged --> »)."""
    had = {ln.strip() for ln in str(old or "").split("\n")}
    for n, raw in enumerate(str(new or "").split("\n"), 1):
        line = raw.strip()
        if not line or len(line) > 120 or line in had or not _OMISSION.match(line):
            continue
        if _OMIT_NEEDS_DOTS.search(line) and not re.search(_DOTS, line) \
                and not re.search(r"unchanged|unmodified|inchang|identique|as before|comme avant|same as", line, re.I):  # fmt: skip
            continue
        return n, line[:80]
    return None


def read_first() -> bool:
    """Read-before-write is on (qwen-code ``priorReadEnforcement``), unless BIRD_WORK_READ_FIRST=0 (a measured arm)."""
    return os.environ.get("BIRD_WORK_READ_FIRST", "").strip() != "0"


def glob_match(path: str, pattern: str) -> bool:
    """``pattern`` against a project path, as a developer writes globs: « *.js » and « **/*.js » match at any depth
    (the root too), « js/*.js » under js/. Case-sensitive, like git."""
    pat = pattern.strip().lstrip("/")
    if pat.startswith("./"):
        pat = pat[2:]
    if not pat:
        return True
    if fnmatch.fnmatchcase(path, pat):
        return True
    while pat.startswith("**/"):  # « **/ » also means « no folder at all »
        pat = pat[3:]
        if fnmatch.fnmatchcase(path, pat):
            return True
    return "/" not in pat and fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pat)


def compile_search(text: str):
    """(compiled pattern, note). The text as a case-insensitive regular expression; one that does not compile is
    searched as plain text, and the result says so (the model learns its pattern was not read as it meant)."""
    try:
        return re.compile(text, re.I), ""
    except re.error as e:
        return re.compile(re.escape(text), re.I), f"[not a valid regular expression ({e.msg}): searched as plain text]"


def search_files(files: dict[str, bytes], args: dict) -> str:
    """project_search of the work loop (the shape of qwen-code's grep: pattern, glob, context, limit) over
    ``{path: bytes}``: « path:12: line » for a match, « path-11- line » for a line of context, groups parted by
    « -- ». A regular expression that matches nothing is tried once as plain text (« a.b( » typed as text)."""
    raw = str(args.get("text") or "")
    if len(raw.strip()) < 2:
        raise gitrepo.GitError("bad_search", "give at least 2 characters to search")
    pat = str(args.get("glob") or "").strip()
    ctx = args.get("context")
    ctx = max(0, min(SEARCH_CONTEXT, int(ctx))) if isinstance(ctx, int) and not isinstance(ctx, bool) else 0
    limit = args.get("limit")
    limit = max(1, min(SEARCH_LIMIT, int(limit))) if isinstance(limit, int) and not isinstance(limit, bool) else HITS_MAX
    rx, note = compile_search(raw)
    texts = {}
    for path in sorted(files):
        data = files[path]
        if (pat and not glob_match(path, pat)) or len(data) > SEARCH_FILE or gitrepo.is_binary(data):
            continue
        texts[path] = data.decode("utf-8", "replace").split("\n")

    def scan(rx) -> tuple[list[str], int, int]:
        rows, hits, in_files = [], 0, 0
        for path, lines in texts.items():
            at = [i for i, ln in enumerate(lines) if rx.search(ln[:SEARCH_LINE])]
            if not at:
                continue
            in_files += 1
            hit, shown_to = set(at), -1
            for i in at:
                hits += 1
                if hits > limit:
                    continue
                a, b = max(0, i - ctx, shown_to + 1), min(len(lines) - 1, i + ctx)
                if ctx and rows and a > shown_to + 1:
                    rows.append("--")
                for j in range(a, b + 1):
                    mark = ":" if j in hit else "-"
                    rows.append(f"{path}{mark}{j + 1}{mark} {lines[j].rstrip()[:240]}")
                shown_to = max(shown_to, b)
            if ctx and rows and rows[-1] != "--":
                rows.append("--")
        if rows and rows[-1] == "--":
            rows.pop()
        return rows, hits, in_files

    rows, hits, in_files = scan(rx)
    if not hits and not note and re.escape(raw) != raw:
        rows, hits, in_files = scan(re.compile(re.escape(raw), re.I))
        if hits:
            note = "[no match as a regular expression: matches of the plain text shown]"
    where = f" in files matching {pat}" if pat else ""
    if not hits:
        return (note + "\n" if note else "") + f"No match for {raw!r}{where} ({len(texts)} files searched)."
    head = f"{min(hits, limit)} matches in {in_files} files{where}:"
    more = ""
    if hits > limit:
        nxt = {"text": raw, **({"glob": pat} if pat else {}), "limit": min(SEARCH_LIMIT, limit * 2)}
        more = (f"\n[{hits - limit} more matches not shown: narrow the pattern or the glob, or ask more with "
                f"project_search {json.dumps(nxt, ensure_ascii=False)}]")  # fmt: skip
    return (note + "\n" if note else "") + head + "\n" + "\n".join(rows) + more


def list_files(r, args: dict) -> str:
    """project_files of the work loop: path and size, filtered by a glob, by name or by last change (qwen-code's
    glob sorts by modification time; here the project's own history says which version last touched each file)."""
    head = r.ref()
    tree = r.read_tree(r.commit_of(head).tree) if head else {}
    pat = str(args.get("glob") or "").strip()
    paths = [p for p in sorted(tree) if not pat or glob_match(p, pat)]
    recent = str(args.get("sort") or "").strip().lower() == "recent"
    age: dict[str, int] = {}
    if recent and head:
        newer = tree
        for n, c in enumerate(r.log(None, limit=RECENT_LOG)):
            older = r.read_tree(r.commit_of(c.parents[0]).tree) if c.parents and r.has(c.parents[0]) else {}
            for p in newer:
                if p in tree and p not in age and newer.get(p) != older.get(p):
                    age[p] = n
            newer = older
            if len(age) >= len(tree):
                break
        paths.sort(key=lambda p: (age.get(p, RECENT_LOG + 1), p))
    rows = []
    for path in paths[:LIST_MAX]:
        mode, sha = tree[path]
        if mode == gitrepo.MODE_GITLINK:
            rows.append(f"{path}  (submodule, not fetched)")
            continue
        size = len(r.get(sha)[1]) if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) else 0
        when = ""
        if recent and path in age:
            n = age[path]
            when = ", changed in the current version" if n == 0 else f", changed {n} version{'s' if n > 1 else ''} ago"
        rows.append(f"{path}  ({size} B{when})")
    what = f" matching {pat}" if pat else ""
    if not paths:
        return f"No file{what} ({len(tree)} files in the project)."
    more = ""
    if len(paths) > LIST_MAX:
        nxt = paths[LIST_MAX]
        hint = {"glob": nxt.rsplit("/", 1)[0] + "/*"} if "/" in nxt else {"glob": "*." + nxt.rsplit(".", 1)[-1]}
        more = (f"\n[{len(paths) - LIST_MAX} more files not shown: narrow with a glob, e.g. project_files "
                f"{json.dumps(hint, ensure_ascii=False)}]")  # fmt: skip
    order = ", most recently changed first" if recent else ""
    return f"{len(paths)} files{what} on branch {r.head_branch()}{order}:\n" + "\n".join(rows) + more


def blob_of(r, path: str) -> str | None:
    """The blob a path holds at the head (what « this version of the file » means for read-before-write)."""
    head = r.ref()
    got = (r.read_tree(r.commit_of(head).tree) if head else {}).get(path)
    return got[1] if got else None


def read_page(r, args: dict, seen: dict | None = None) -> str:
    """A page of a file for the work loop, true to what it shows (kimi-code readTool): whole lines only, up to
    ``READ_LINES`` lines and ``READ_CHARS`` characters; whenever lines are left after the page, the exact
    arguments of the next page are given, never a silent cut. A line longer than ``READ_LINE_CHARS`` is cut and
    says so. ``seen``: the turn's read record ({path: blob}); a page read counts as the file read (qwen-code
    ``priorReadEnforcement``: asking for a full read deadlocks on a file longer than one page)."""
    path = gitrepo.clean_path(args.get("path"))
    data = r.files_at(None, paths=[path]).get(path)
    if data is None:
        raise gitrepo.GitError("not_found", path)
    if seen is not None:
        # A concurrent edit can move HEAD between files_at() and a second lookup.
        seen[path] = gitrepo.object_sha("blob", data)
    if gitrepo.is_binary(data):
        return f"{path} is a binary file ({len(data)} bytes): not shown."
    lines = data.decode("utf-8", "replace").split("\n")
    if lines and lines[-1] == "" and len(lines) > 1:
        lines.pop()  # the final newline ends the last line, it opens no other
    total = len(lines)
    a = max(1, int(args.get("from_line") or 1))
    if a > total:
        return f"{path} has {total} lines: from_line {a} is past its end."
    want = min(total, max(a, int(args.get("to_line") or total)))
    rows, used, b = [], 0, a - 1
    for i in range(a, want + 1):
        ln = lines[i - 1]
        if len(ln) > READ_LINE_CHARS:
            ln = ln[:READ_LINE_CHARS] + f" […line cut: {len(lines[i - 1])} characters]"
        row = f"{i:>5}  {ln}"
        if rows and (len(rows) >= READ_LINES or used + len(row) + 1 > READ_CHARS):
            break
        rows.append(row)
        used += len(row) + 1
        b = i
    head = f"{path} (lines {a}-{b} of {total}):" if (a > 1 or b < total) else f"{path} ({total} lines):"
    more = ""
    if b < want:
        nxt = {"path": path, "from_line": b + 1} | ({"to_line": want} if want < total else {})
        more = (f"\n[page ends at line {b}: {want - b} more lines asked. Next page: project_read "
                f"{json.dumps(nxt, ensure_ascii=False)}]")  # fmt: skip
    elif b < total:
        nxt = {"path": path, "from_line": b + 1}
        more = (f"\n[{total - b} more lines after line {b}. To read on: project_read "
                f"{json.dumps(nxt, ensure_ascii=False)}]")  # fmt: skip
    return head + "\n" + "\n".join(rows) + more


def head_tail(text: str, keep: int, saved: tuple[str, int] | None = None) -> str:
    """A long output kept at both ends (kimi-code toolResultTruncation): the start (the command's first error, a
    collection error) and the end (the summary), with how much was left out between, said. ``saved``: (the id of
    the whole output kept for project_output, where ``text`` starts in it): the cut says how to read what it left."""
    if len(text) <= keep:
        return text
    head = keep // 3
    tail = keep - head
    cut = len(text) - head - tail
    how = f": project_output {json.dumps({'id': saved[0], 'offset': saved[1] + head})}" if saved else ""
    return f"{text[:head]}\n[… {cut} characters cut here{how} …]\n{text[-tail:]}"


# Background commands and whole outputs (idea from Kimi Code, MIT: background tasks started, read by pages,
# stopped; a long output kept whole behind a pointer instead of lost): a long command runs on Bird Runner (v8)
# while the loop goes on, and a run's output cut for the model is kept whole in the turn's state (the newest
# OUTPUT_SAVED ones, OUTPUT_KEEP characters each); both are read with project_output.
ERR_MARK = "[stderr]"
OUTPUT_PAGE = 4000  # characters (bytes for a background task) one project_output page gives
OUTPUT_KEEP = 64_000  # characters of a run's whole output kept for paging (its two ends past that)
OUTPUT_SAVED = 2  # whole outputs kept in the turn's state, the newest
BG_TURN_MAX = 6  # background tasks one turn may start
BG_RUNNING_MAX = 2  # running at the same time (the runner has its own ceiling too)
BG_TIMEOUT_S = 600.0  # the longest a background task lives when the model asks nothing shorter
BG_WAIT_MAX = 30  # seconds project_output may wait for a task to print more or end
BG_CARD_TAIL = 3200  # characters of a task's output its card shows (its end)


def _diff_rows(text: str, limit: int = CARD_DIFF_LINES) -> list[list[str]]:
    """A unified diff as card rows [[mark, line]] (mark « + », « - », « @ » or « »), headers left out, cut."""
    rows: list[list[str]] = []
    for ln in text.split("\n"):
        if ln.startswith(("+++", "---", "diff --git", "index ")):
            continue
        mark = "@" if ln.startswith("@@") else ln[:1] if ln[:1] in ("+", "-") else " "
        rows.append([mark, (ln if mark == "@" else ln[1:])[:300]])
        if len(rows) >= limit:
            break
    return rows


_sleep = time.sleep


def background_offer(cfg) -> dict | None:
    """Background commands for this turn: the runner says it runs them (v8), unless BIRD_WORK_BG=0 (an A/B arm, or
    an operator who turns them off)."""
    from birds.harness import runner

    if cfg is None or not runner.configured(cfg) or os.environ.get("BIRD_WORK_BG", "").strip() == "0":
        return None
    return runner.background_offered(cfg)


def _edit_location(files, blobs, seen, path: str, old: str) -> tuple[str, int] | None:
    """One exact occurrence among previously read, still-current public text files. A hint only."""
    from . import canvas_work

    if not isinstance(old, str) or len(old.strip()) < 8 or not canvas_work._show_file(path):
        return None
    candidate = None
    needle = old.encode("utf-8")
    for other, (mode, data) in files.items():
        if (other == path or mode not in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)
                or seen.get(other) != blobs[other] or not canvas_work._show_file(other) or gitrepo.is_binary(data)):
            continue
        at = data.find(needle)
        if at < 0:
            continue
        if candidate or data.find(needle, at + 1) >= 0 or not re.fullmatch(r"[\w./-]+", other):
            return None
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return None
        candidate = other, data.count(b"\n", 0, at) + 1
    return candidate


def work_tools(store, token: str, *, lang: str = "fr", cfg=None, on_commit=None, live: dict | None = None,
               state: dict | None = None, environment_owner: str = "") -> list[ExtraTool]:
    """The project's tools for one work-loop turn. ``live``: {"on_output": callable | None}, set by the loop around a
    call (a run's output while it prints); ``state``: what the turn carries across a pause or a continuation (base:
    the version the turn started from, made: the commits it made, head: the version the model last saw, last_run,
    todos). Mutated in place: the loop saves it with its own state."""
    base = tools(store, token, lang=lang, cfg=None)
    if not base:
        return []
    fr = lang != "en"
    live = live if live is not None else {}
    st = state if state is not None else {}
    st.setdefault("base", store.open(token).ref())
    st.setdefault("made", [])
    st.setdefault("head", st["base"])
    if "trees" not in st:  # the tree of every version of this turn, its start first (work.py FLIP_AT: A/B/A/B)
        try:
            _r = store.open(token)
            st["trees"] = [_r.commit_of(st["base"]).tree] if st["base"] else []
        except Exception:  # noqa: BLE001 - the alternation is then seen from the turn's first change
            st["trees"] = []
    # read-before-write (qwen-code priorReadEnforcement): {path: the blob the model read or wrote}, for the whole
    # turn (its segments and pauses included)
    seen: dict = st.setdefault("seen", {})
    server = base[0].info.get("server", "Projet")
    last: dict = {}  # what the latest call did, for its card (ExtraTool.after)
    blobs: dict = {}  # {path: blob} of the head a change is being applied to (``commit``), for ``must_read``
    edit_head = None
    bg_offer = background_offer(cfg)  # the runner's background tasks ({max_s, per_session, join}), or None

    def project_command(command):
        if environment_owner:
            from birds.workshop import project_shell

            command = project_shell.command(project_shell.current(store, token, environment_owner), command)
        return SYNC + " && cd project && " + command

    def repo():
        return store.open(token)

    def info(tool: str, title: str) -> dict:
        return {"server": server, "tool": tool, "title": title, "project": True}

    def moved_note(r, head: str | None) -> str:
        """A head the model never saw (the person committed meanwhile): said, with the files they changed."""
        known = st.get("head")
        if not head or not known or head == known or head in st["made"]:
            return ""
        try:
            changed = [c["path"] for c in r.changes(known, head)][:6]
        except gitrepo.GitError:
            changed = []
        return (f"\nNote: the project changed since you last saw it (version {head[:7]}"
                + (f": {', '.join(changed)}" if changed else "") + "). Re-read a file before editing it.")  # fmt: skip

    def mark_shown(text: str) -> list[str]:
        """The files the turn's first message showed whole (canvas_work ``_overview``: « path: » then every line,
        numbered) count as read: found by their exact text, so a file the overview cut, redacted or left out does
        not. Returns their paths."""
        from birds.canvas import exactedit

        r = repo()
        head = r.ref()
        tree = r.read_tree(r.commit_of(head).tree) if head else {}
        got = []
        for path, (mode, sha) in tree.items():
            if mode not in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) or f"{path}:\n" not in text:
                continue
            data = r.get(sha)[1]
            if len(data) > SHOWN_FILE or gitrepo.is_binary(data):
                continue
            lines = data.decode("utf-8", "replace").split("\n")
            if f"{path}:\n{exactedit.numbered(lines, 0, len(lines))}" in text:
                seen[path] = sha
                got.append(path)
        return got

    def reread(path: str, cap: int) -> str | None:
        """A file at the head, numbered like project_read and counted as read, for the loop's restore after a
        handoff (work.py ``_restored``); None when it is gone, binary, secret by its name or longer than ``cap``."""
        from birds.canvas import exactedit

        r = repo()
        head = r.ref()
        tree = r.read_tree(r.commit_of(head).tree) if head else {}
        got = tree.get(path)
        if got is None or got[0] not in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC):
            return None
        data = r.get(got[1])[1]
        low = "/" + path.lower()
        if len(data) > cap or gitrepo.is_binary(data) or low.endswith((".env", ".pem", ".key")) or "/.env." in low:
            return None
        lines = data.decode("utf-8", "replace").split("\n")
        numbered = exactedit.numbered(lines, 0, len(lines))
        if len(numbered) > cap:  # thousands of short lines can grow beyond the restoration budget
            return None
        seen[path] = got[1]
        return numbered

    live["shown"] = mark_shown
    live["reread"] = reread
    live["examples"] = EXAMPLES  # one valid call per tool, given by the loop with a schema error

    def must_read(path: str, blob: str | None) -> None:
        """Refuses a change of an existing file the model did not read at this version (never read, or changed
        since): the refusal names the next call. A file the model wrote itself counts as read."""
        if blob is None or not read_first():
            return
        known = seen.get(path)
        if known == blob:
            return
        args = json.dumps({"path": path}, ensure_ascii=False)
        raise gitrepo.GitError("not_read" if known is None else "changed_since_read",
                               READ_FIRST["never" if known is None else "stale"].format(path=path, args=args))

    def commit(mutate, message_arg, wrote: tuple = ()) -> tuple[str | None, list[dict], str]:
        """``mutate(files)`` applied to the head's files under the project's lock, then committed: (sha, or None when
        nothing changed; the changes; a note when the head moved under the model). ``wrote``: the paths whose new
        text is the model's own (they count as read at their new version)."""
        nonlocal edit_head
        r = repo()
        with store.lock(token):
            edit_head = head = r.ref()
            note = moved_note(r, head)
            tree = r.read_tree(r.commit_of(head).tree) if head else {}
            blobs.clear()
            blobs.update({p: s for p, (m, s) in tree.items()})
            files = {p: (m, r.get(s)[1]) for p, (m, s) in tree.items()
                     if m in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC, gitrepo.MODE_LINK)}  # fmt: skip
            gitlinks = {p: v for p, v in tree.items() if v[0] == gitrepo.MODE_GITLINK}
            mutate(files)
            gitrepo.check_files({p: d for p, (m, d) in files.items()})
            entries = {p: (m, r.put("blob", d)) for p, (m, d) in files.items()}
            entries.update(gitlinks)
            new_tree = r.write_tree(entries) if entries else r.put("tree", b"")
            for p in wrote:
                if p in entries:
                    seen[p] = entries[p][1]
            if head and new_tree == r.commit_of(head).tree:
                st["head"] = head
                return None, [], note
            from .codegit_web import _changes_between

            changes = _changes_between(r, head, new_tree)
            message = commitmsg.check({"subject": commitmsg.shorten(message_arg)}) or commitmsg.fallback(changes, lang)
            sha = r._commit_tree(new_tree, [head] if head else [], message, ("Bird", "bird@askbird.io"),
                                 r.head_branch(), head)  # fmt: skip
            meta = store.meta(token)
            meta.setdefault("sources", {})[sha] = "model"
            store.write_meta(token, meta)
        st["made"].append(sha)
        st["head"] = sha
        st["trees"] = [*st.get("trees", [])[-80:], new_tree]
        if on_commit:
            on_commit(sha)
        return sha, changes, note

    def card(sha: str, changes: list[dict], kind: str) -> None:
        """The step's card: the change as a diff, read from the commit itself."""
        r = repo()
        c = r.commit_of(sha)
        text, _ = r.patch(c.parents[0] if c.parents else None, sha, limit=DIFF_CHARS)
        files = [{"path": x["path"], "plus": x.get("plus", 0), "minus": x.get("minus", 0)} for x in changes[:12]]
        last.clear()
        last.update({"work": {"kind": kind, "sha": sha, "files": files},
                     "view": {"kind": "diff", "rows": _diff_rows(text), "files": files}})  # fmt: skip

    def saved(sha: str, changes: list[dict], note: str) -> str:
        stats = ", ".join(f"{c['path']} +{c.get('plus', 0)} −{c.get('minus', 0)}" for c in changes[:8])
        return f"Saved as version {sha[:7]} « {repo().commit_of(sha).subject} » ({stats}).{note}"

    def run_edit(args: dict) -> str:
        from birds.canvas import exactedit

        live.pop("misplaced_edit", None)
        path = gitrepo.clean_path(args.get("path"))
        edits = args.get("edits")
        if not edits and ("search" in args or "replace" in args):  # the older shape, still read
            edits = [{"old": args.get("search") or "", "new": args.get("replace") or ""}]
        got: dict = {}

        def mutate(files):
            old = files.get(path)
            if old is None:
                raise gitrepo.GitError("not_found", f"{path} does not exist: create it with project_write")
            if gitrepo.is_binary(old[1]):
                raise gitrepo.GitError("binary", path)
            must_read(path, blobs.get(path))
            before = old[1].decode("utf-8", "replace")
            # quotes sent entity-escaped (&lt; for <) are decoded like a whole file is: said in the result
            nonlocal edits
            edits, got["decoded"] = decode_edits(path, before, edits)
            for e in edits if isinstance(edits, list) else []:
                lazy = omission(str(e.get("new") or ""), before) if isinstance(e, dict) else None
                if lazy:
                    raise gitrepo.GitError("omission", OMITTED.format(n=lazy[0], line=lazy[1], path=path))
            try:
                got["res"] = exactedit.apply(before, edits)
            except exactedit.EditError as e:
                if e.missing and (where := _edit_location(files, blobs, seen, path, edits[e.missing - 1]["old"])):
                    other, line = where
                    hint = (f'edit {e.missing}: `old` is not in the file. One exact match in the files already read: '
                            f'"{other}", line {line}. No change was saved. If intended, send a separate project_edit '
                            f'with "path": "{other}" for that edit only. Otherwise correct the quote in the original file.')
                    # Restrict the read guard to a small, unchanged file. Never carry its text in a checkpoint.
                    if len(before) <= READ_CHARS:
                        live["misplaced_edit"] = (edit_head, path, before.removesuffix("\n").split("\n"), hint)
                    raise gitrepo.GitError("edit_failed", hint) from None
                raise gitrepo.GitError("edit_failed", str(e)) from None
            # a file that already was no page can still be repaired by edits
            if (why := incomplete_html(path, got["res"].text)) and not incomplete_html(path, before):
                raise gitrepo.GitError("incomplete_html", why)
            # an edit never turns a page into a script (a file that already was one can still be repaired by edits)
            kind, why = wrong_kind(path, got["res"].text)
            if kind and not wrong_kind(path, before)[0]:
                raise gitrepo.GitError(kind, why)
            files[path] = (old[0], got["res"].text.encode("utf-8"))

        sha, changes, note = commit(mutate, args.get("message"), (path,))
        if sha is None:
            return f"{path}: nothing changed.{note}"
        card(sha, changes, "edit")
        res = got["res"]
        how = ("\n" + "\n".join(res.notes)) if res.notes else ""
        if got.get("decoded"):
            how += ("\nThe edit arrived with HTML entities (&lt; &gt; &amp;) in place of the characters: it was decoded "
                    "and applied as real source. Send raw characters next time.")
        # Share the terminal's bounded, numbered view of what was actually written.
        # This also identifies deletions and edits larger than the former context window.
        from birds.harness import guard

        preview = exactedit.feedback(res, guard.redact, show_indent=True)
        if "clipped]" not in preview and "[preview clipped" not in preview and "[redacted]" not in preview:
            preview += "\nCheck the saved change above (no need to read it again)."
        return saved(sha, changes, note) + how + "\n" + preview

    def run_write(args: dict) -> str:
        path = gitrepo.clean_path(args.get("path"))
        content = str(args.get("content") if args.get("content") is not None else "")
        # a file sent wholly entity-escaped is decoded once instead of being saved as text or refused in a loop
        content, decoded = decode_entities(path, content)
        if len(content) > WRITE_MAX:
            raise gitrepo.GitError("too_large", f"at most {WRITE_MAX} characters")
        append = args.get("append") is True
        made: dict = {}

        def mutate(files):
            old = files.get(path)
            made["new"] = old is None
            if old is not None:
                must_read(path, blobs.get(path))
            lazy = omission(content, old[1].decode("utf-8", "replace") if old is not None
                            and not gitrepo.is_binary(old[1]) else "")  # fmt: skip
            if lazy:
                raise gitrepo.GitError("omission", OMITTED.format(n=lazy[0], line=lazy[1], path=path))
            data = content.encode("utf-8")
            if append and old is not None:
                if gitrepo.is_binary(old[1]):
                    raise gitrepo.GitError("binary", path)
                # the part goes after the file's last line (a file that does not end with a newline gets one)
                data = old[1] + (b"" if not old[1] or old[1].endswith(b"\n") else b"\n") + data
                if len(data) > WRITE_MAX * 4:
                    raise gitrepo.GitError("too_large", f"{path} would pass {WRITE_MAX * 4} characters")
            extends = append and old is not None and bool(old[1].strip())
            if why := incomplete_html(path, content if append and content.strip() else data, continuation=extends):
                raise gitrepo.GitError("incomplete_html", why)
            if why := placeholder_only(path, content):
                raise gitrepo.GitError("placeholder", why)
            # the name says what the preview, the page check and the download make of the file: the WHOLE result
            # has to be of that kind (a script saved as index.html shows as text; append is checked on old + part)
            kind, why = (bad_append(path, old[1], content) if append and old is not None and old[1].strip()
                         else wrong_kind(path, data))
            if kind:
                raise gitrepo.GitError(kind, why)
            made["lines"] = data.count(b"\n") + (0 if data.endswith(b"\n") or not data else 1)
            files[path] = (old[0] if old else gitrepo.MODE_FILE, data)

        sha, changes, note = commit(mutate, args.get("message"), (path,))
        if sha is None:
            return f"{path}: " + ("nothing to append." if append else "already has exactly this content. Sending it "
                                  "again changes nothing: write what is still missing instead.") + note  # fmt: skip
        card(sha, changes, "write")
        how = " (new file)." if made["new"] else " (appended at its end)." if append else "."
        fixed = (" The content arrived with HTML entities (&lt; &gt; &amp;) in place of the characters: it was "
                 "decoded and saved as real source. Send raw characters next time; do not rewrite this file for "
                 "that reason.") if decoded else ""  # fmt: skip
        return saved(sha, changes, note) + f" {path}: {made['lines']} lines" + how + fixed

    def run_delete(args: dict) -> str:
        paths = [gitrepo.clean_path(p) for p in (args.get("paths") or [])][:DELETE_MAX]
        if not paths:
            raise gitrepo.GitError("bad_path", "give the paths to delete")

        def mutate(files):
            missing = [p for p in paths if p not in files]
            if missing:
                raise gitrepo.GitError("not_found", ", ".join(missing[:5]))
            # Replacing an entry page is atomic. Do not let a delete/recreate loop
            # empty a new site if the next write is cut off or the turn stops.
            if st.get("made") and not st.get("base"):
                entries = {p for p in files if p.lower() in ("index.html", "index.htm")}
                if entries and entries <= set(paths) and all(seen.get(p) == blobs.get(p) for p in entries):
                    raise gitrepo.GitError(
                        "keep_entry", "The entry page created this turn was kept. Do not delete it first. "
                        "Replace it directly with project_write (append=false) or use project_edit. "
                        "Keep HTML short. Put scripts and styles in separate files, then run check_page.",
                    )
            for p in paths:
                files.pop(p)

        sha, changes, note = commit(mutate, args.get("message"))
        if sha is None:
            return f"Nothing deleted.{note}"
        card(sha, changes, "delete")
        return saved(sha, changes, note)

    def run_move(args: dict) -> str:
        src, dst = gitrepo.clean_path(args.get("from")), gitrepo.clean_path(args.get("to"))

        def mutate(files):
            if src not in files:
                raise gitrepo.GitError("not_found", src)
            if dst in files:
                raise gitrepo.GitError("exists", f"{dst} already exists: delete it first or choose another name")
            files[dst] = files.pop(src)

        sha, changes, note = commit(mutate, args.get("message"))
        if sha is None:
            return f"Nothing moved.{note}"
        if src in seen:
            seen[dst] = seen.pop(src)  # the same text under another name: read it was, read it stays
        card(sha, changes, "move")
        return saved(sha, changes, note) + f" {src} → {dst}."

    def run_diff(args: dict) -> str:
        r = repo()
        head = r.ref()
        since = str(args.get("since") or "turn").strip()
        if not head:
            return "The project has no version yet."
        start = st.get("base") if since == "turn" else r.resolve(since)
        text, cut = r.patch(start, head, limit=DIFF_CHARS)
        st["head"] = head
        if not text.strip():
            return "No change since " + ("the start of this turn." if since == "turn" else f"{since[:12]}.")
        return text + ("\n[diff cut]" if cut else "")

    def run_undo(args: dict) -> str:
        r = repo()
        to = str(args.get("to") or "").strip().lower()
        if to in ("turn", "base"):
            target = st.get("base")
        else:
            target = next((s for s in st["made"] if len(to) >= 4 and s.startswith(to)), None)
        if not target:
            raise gitrepo.GitError("bad_rev", "only a version this turn made, or « turn », can be brought back")
        c = r.commit_of(target)
        text = (f"Revient à la version « {c.subject[:50]} » ({c.sha[:7]})" if fr
                else f"Back to the version “{c.subject[:50]}” ({c.sha[:7]})")  # fmt: skip
        with store.lock(token):
            head = r.ref()
            sha = r.restore(c.sha, text, author=("Bird", "bird@askbird.io"))
            if sha == head:
                st["head"] = head
                return f"The project is already at version {c.sha[:7]}."
            meta = store.meta(token)
            meta.setdefault("sources", {})[sha] = "model"
            store.write_meta(token, meta)
        changes = r.changes(head, sha)
        st["made"].append(sha)
        st["head"] = sha
        st["trees"] = [*st.get("trees", [])[-80:], r.commit_of(sha).tree]
        if on_commit:
            on_commit(sha)
        card(sha, changes, "undo")
        return saved(sha, changes, "")

    def upload(r, head) -> str:
        """The project at ``head`` put on Bird Runner as project.zip (SYNC unzips it): the turn's session folder."""
        from birds.harness import runner

        if environment_owner:
            from birds.workshop import project_shell

            project_shell.current(store, token, environment_owner)  # owner may have changed since tool discovery
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            tree = r.read_tree(r.commit_of(head).tree) if head else {}
            for path, (mode, sha) in tree.items():
                if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC):
                    zi = zipfile.ZipInfo(path)
                    zi.external_attr = ((0o100755 if mode == gitrepo.MODE_EXEC else 0o100644) & 0xFFFF) << 16
                    z.writestr(zi, r.get(sha)[1])
        # one folder for the whole turn, kept across its segments (a deployment without a per-conversation salt too)
        session = st.setdefault("session", runner.session_of(cfg) + "p")
        runner.put_file(cfg, session, "project.zip", buf.getvalue())
        return session

    def run_command(args: dict) -> str:
        from birds.harness import runner
        from birds.harness.tools.actions import terminal_card

        command = str(args.get("command") or "").strip()
        if not command or len(command) > COMMAND_MAX or "\0" in command:
            raise gitrepo.GitError("bad_command")
        if args.get("background") is True and bg_offer:
            return start_background(command, args)
        r = repo()
        head = r.ref()
        # Invalidate the previous receipt before upload. If the connection drops, the command may have
        # run without returning a result. Never replay it at the end gate or report an earlier success.
        st["last_run"] = {"command": command, "head": head, "ok": False, "unverified": True}
        wall = float(getattr(cfg, "runner_wall_s", 0) or 0) or float(getattr(cfg, "python_wall_s", 30) or 30)
        want = args.get("timeout_s")
        if isinstance(want, int | float) and not isinstance(want, bool):
            wall = max(5.0, min(float(want), wall))
        # with a background task running (a dev server), the run shares its machine: its loopback, its /tmp
        join = next((t for t in reversed(list(bgs())) if bgs()[t].get("status") == "running"), "") \
            if bg_offer and bg_offer.get("join") else ""  # fmt: skip
        try:
            session = upload(r, head)
            try:
                got = runner.execute(cfg, project_command(command), kind="shell", timeout=wall,
                                     session=session, on_output=live.get("on_output"), **({"join": join} if join else {}))  # fmt: skip
            except runner.RunnerError as e:
                if not join or "not running" not in str(e):
                    raise
                bgs()[join]["status"] = "done"  # it ended meanwhile: told at the next step; this run on its own
                got = runner.execute(cfg, project_command(command), kind="shell", timeout=wall,
                                     session=session, on_output=live.get("on_output"))  # fmt: skip
        except runner.RunnerDown as e:
            raise gitrepo.GitError("runner_down", str(e)) from None
        except runner.RunnerError as e:
            raise gitrepo.GitError("runner", str(e)) from None
        _require_exit(got)
        out_n = int(getattr(cfg, "runner_out_chars", 4000) or 4000)
        err_n = int(getattr(cfg, "runner_err_chars", 1500) or 1500)
        out, err = str(got.get("stdout") or ""), str(got.get("stderr") or "")
        code = got.get("exit_code")
        # exit status 1 of grep / rg / diff / test is the command's ANSWER (no match, the files differ), never a
        # failed run: it must not feed the end gate nor « the same error ×3 » (work.py ``exit_one_answer``)
        answer = workmod.exit_one_answer(command) if code == 1 and not got.get("timed_out") else None
        failed = bool(got.get("timed_out")) or (code != 0 and answer is None)
        status = "timed out" if got.get("timed_out") else f"exit code {code}" + (
            f": {answer} (an answer, not an error)" if answer else "")
        st["head"] = head
        # the failure's end (both streams: a test runner may write its summary on either), for « the same error »
        error = (err[-700:] + "\n" + out[-800:]).strip() if failed else ""
        # Only displays may abbreviate a command. The gate uses this value as executable input.
        st["last_run"] = {"command": command, "complete": True, "ok": not failed, "exit": code, "head": head,
                          "timed_out": bool(got.get("timed_out")), "error": error,
                          **({"answer": answer} if answer else {})}  # fmt: skip
        if failed and (checks := workmod.failed_checks(out, err)):
            st["last_run"]["failed_checks"] = checks
        last.clear()
        card = terminal_card(command, got, [], "sh", runner_kind=runner.kind_of(cfg))
        last.update({"runner": {"remote": True}, "widget": card,
                     "work": {"kind": "run", "ok": not failed, "exit": code}})  # fmt: skip
        whole = out + (f"\n{ERR_MARK}\n{err}" if err.strip() else "")
        rid = save_output(command, whole) if (len(out) > out_n or len(err) > err_n) else ""
        at_err = whole.find(f"\n{ERR_MARK}\n") + len(ERR_MARK) + 2 if err.strip() else 0
        cut_out = head_tail(out, out_n, (rid, 0) if rid else None)
        exact = len(whole) <= OUTPUT_KEEP or at_err + err_n < OUTPUT_KEEP // 4  # the offset is right in what is kept
        cut_err = head_tail(err, err_n, (rid, at_err) if rid and exact else None)
        whole_note = (f"\n[the whole output is kept: read it by pages with project_output {json.dumps({'id': rid})}]"
                      if rid else "")  # fmt: skip
        return (f"$ {command}\n{cut_out}" + (f"\n{ERR_MARK}\n{cut_err}" if err.strip() else "") + f"\n[{status}]"
                + whole_note
                + ("\nThe command failed: read the error above, fix the cause, then run it again." if failed else ""))

    # ---- a run's whole output, kept when the model was shown it cut (kimi-code: a long output goes to a file the
    # model reads by pages, behind a pointer, instead of being lost); kept in the turn's state, the newest only

    def outputs() -> dict:
        return st.setdefault("outputs", {})

    def save_output(command: str, whole: str) -> str:
        """``whole`` kept for project_output (its id): a run's output, or any tool result the loop had to cut
        (``live["keep_output"]``, the label then says which call)."""
        n = int(st.get("outputs_n") or 0) + 1
        st["outputs_n"] = n
        rid = f"r{n}"
        if len(whole) > OUTPUT_KEEP:  # the runner sends 64,000 characters of each stream at most; here its two ends
            head = OUTPUT_KEEP // 4
            whole = (whole[:head] + f"\n[… {len(whole) - OUTPUT_KEEP} characters not kept here …]\n"
                     + whole[-(OUTPUT_KEEP - head):])  # fmt: skip
        keep = outputs()
        keep[rid] = {"command": command[:300], "text": whole, "read": 0}
        for old in list(keep)[:-OUTPUT_SAVED]:
            keep.pop(old, None)
        return rid

    def read_saved(rid: str, args: dict) -> str:
        o = outputs().get(rid)
        if o is None:
            gone = int(rid[1:]) <= int(st.get("outputs_n") or 0)
            raise gitrepo.GitError("not_found", f"output {rid} " + (
                "is no longer kept (only the newest are): run the command again" if gone else "does not exist"))
        offset = args.get("offset")
        start = int(offset) if isinstance(offset, int) and not isinstance(offset, bool) and offset >= 0 else o["read"]
        text = o["text"]
        start = min(start, len(text))
        page = text[start : start + OUTPUT_PAGE]
        end = start + len(page)
        if not isinstance(offset, int) or isinstance(offset, bool):
            o["read"] = end
        last.clear()
        last.update({"work": {"kind": "output_read", "id": rid}})
        more = (f"\n[{len(text) - end} more characters: project_output {json.dumps({'id': rid, 'offset': end})}]"
                if end < len(text) else "\n[end of the output]")  # fmt: skip
        return (f"Output {rid} of `{o['command'][:120]}`: {len(text)} characters, {start}-{end} shown:\n{page}"
                + more)

    live["keep_output"] = save_output

    # ---- background tasks (runner v8): started by project_run {background: true}, read, stopped; told when they end

    def bgs() -> dict:
        """The turn's background tasks, by id, in the order they started: {command, status, exit, read, size,
        told, ms}. Kept in the turn's state (a continuation reads them on)."""
        return st.setdefault("bg", {})

    def tell(tid: str) -> None:
        """The page's card of the task follows its state (« bg_task » event, never the model's words)."""
        emit = live.get("emit")
        t = bgs().get(tid)
        if emit is None or t is None:
            return
        try:
            emit({"type": "bg_task", "id": tid, "status": t["status"], "exit_code": t.get("exit"),
                  "ms": t.get("ms"), "out": str(t.get("tail") or "")[-BG_CARD_TAIL:]})  # fmt: skip
        except Exception:  # noqa: BLE001 - the page's view never breaks the work
            pass

    def note(tid: str, got: dict) -> None:
        t = bgs()[tid]
        t["status"], t["exit"] = str(got.get("status") or t["status"]), got.get("exit_code")
        t["size"], t["ms"] = int(got.get("size") or 0), got.get("duration_ms")

    def bg_card(tid: str) -> dict:
        from birds.harness.tools.actions import terminal_card

        t = bgs()[tid]
        card = terminal_card(t["command"], {"stdout": str(t.get("tail") or ""), "exit_code": t.get("exit") or 0,
                                            "duration_ms": t.get("ms"), "network": "isolated"}, [], "sh",
                             runner_kind=t.get("runner_kind"))  # fmt: skip
        card["bg"] = {"id": tid, "status": t["status"]}
        return card

    def start_background(command: str, args: dict) -> str:
        from birds.harness import runner

        running = [k for k, t in bgs().items() if t["status"] == "running"]
        if len(running) >= BG_RUNNING_MAX:
            raise gitrepo.GitError("bg_full", f"{len(running)} background tasks already run ({', '.join(running)}): "
                                              "stop one with project_stop first")  # fmt: skip
        if len(bgs()) >= BG_TURN_MAX:
            raise gitrepo.GitError("bg_full", f"this turn already started {BG_TURN_MAX} background tasks")
        r = repo()
        head = r.ref()
        limit = float(bg_offer.get("max_s") or BG_TIMEOUT_S)
        want = args.get("timeout_s")
        wall = min(limit, BG_TIMEOUT_S)
        if isinstance(want, int | float) and not isinstance(want, bool) and want >= 5:
            wall = min(limit, float(want))
        try:
            session = upload(r, head)
            got = runner.background(cfg, session, "start", code=project_command(command), timeout=wall)
        except runner.RunnerDown as e:
            raise gitrepo.GitError("runner_down", str(e)) from None
        except runner.RunnerError as e:
            raise gitrepo.GitError("runner", str(e)) from None
        tid = str(got.get("id") or "")
        if not re.fullmatch(r"b[0-9a-f]{8}", tid):
            raise gitrepo.GitError("runner", "the remote computer gave no task id")
        bgs()[tid] = {"command": command[:300], "runner_kind": runner.kind_of(cfg),
                      "status": "running", "exit": None, "read": 0, "size": 0,
                      "told": False, "ms": 0, "head": head, "tail": ""}  # fmt: skip
        st["head"] = head
        last.clear()
        last.update({"runner": {"remote": True}, "widget": bg_card(tid), "work": {"kind": "bg", "id": tid}})
        tell(tid)
        return (f"$ {command}\n[started in the background as task {tid}; it runs up to {int(wall)} s]\nGo on "
                f"working: read its output with project_output {json.dumps({'id': tid, 'wait_s': 5})}, stop it with "
                f"project_stop {json.dumps({'id': tid})}. Your other commands share its machine while it runs.")

    def task_of(args: dict) -> str:
        tid = str(args.get("id") or "").strip()
        if tid not in bgs():
            known = ", ".join(bgs()) or "none"
            raise gitrepo.GitError("not_found", f"no background task {tid!r} in this turn (tasks: {known})")
        return tid

    def state_line(tid: str) -> str:
        t = bgs()[tid]
        secs = f"{round((t.get('ms') or 0) / 1000)} s"
        how = {"running": f"running for {secs}", "done": f"finished after {secs}, exit code {t.get('exit')}",
               "stopped": f"stopped after {secs}", "timed_out": f"stopped at its time limit after {secs}"}  # fmt: skip
        return f"Task {tid} (`{t['command'][:120]}`): {how.get(t['status'], t['status'])}."

    def run_output(args: dict) -> str:
        from birds.harness import runner

        if re.fullmatch(r"r\d{1,5}", str(args.get("id") or "").strip()):
            return read_saved(str(args["id"]).strip(), args)
        tid = task_of(args)
        t = bgs()[tid]
        session = st.get("session") or ""
        offset = args.get("offset")
        offset = int(offset) if isinstance(offset, int) and not isinstance(offset, bool) and offset >= 0 else None
        wait = args.get("wait_s")
        wait = max(0, min(BG_WAIT_MAX, int(wait))) if isinstance(wait, int) and not isinstance(wait, bool) else 0
        end = time.monotonic() + wait
        try:
            while True:
                got = runner.background(cfg, session, "read", id=tid, offset=t["read"] if offset is None else offset,
                                        limit=OUTPUT_PAGE)  # fmt: skip
                if got.get("text") or got.get("status") != "running" or time.monotonic() >= end:
                    break
                _sleep(min(1.0, max(0.1, end - time.monotonic())))
        except runner.RunnerDown as e:
            raise gitrepo.GitError("runner_down", str(e)) from None
        except runner.RunnerError as e:
            raise gitrepo.GitError("runner", str(e)) from None
        was = t["status"]
        note(tid, got)
        text = str(got.get("text") or "")
        start, nxt, size = int(got.get("offset") or 0), int(got.get("next") or 0), int(got.get("size") or 0)
        if offset is None:
            t["read"] = max(t["read"], nxt)
        t["tail"] = (str(t.get("tail") or "") + text)[-BG_CARD_TAIL:] if offset is None else t.get("tail", "")
        if was == "running" and t["status"] != "running":
            t["told"] = True  # the model reads it now: no note at the next step
        last.clear()
        last.update({"work": {"kind": "bg_read", "id": tid, "status": t["status"]}})
        tell(tid)
        lost = int(got.get("dropped") or 0)
        head = state_line(tid) + f" Output: {size} bytes"
        head += f", bytes {start}-{start + len(text.encode('utf-8'))} shown" if text else ", nothing new"
        more = ""
        if nxt < size:
            more = f"\n[{size - nxt} more bytes not read yet: project_output {json.dumps({'id': tid})}]"
        elif t["status"] == "running":
            more = "\n[no more output yet; it still runs]"
        drop = f" (its first {lost} bytes were not kept)" if lost and start <= lost else ""
        return head + drop + ":\n" + (text or "") + more

    def run_stop(args: dict) -> str:
        from birds.harness import runner

        tid = task_of(args)
        t = bgs()[tid]
        if t["status"] == "running":
            try:
                note(tid, runner.background(cfg, st.get("session") or "", "stop", id=tid))
                got = runner.background(cfg, st.get("session") or "", "read", id=tid, limit=1500)
                t["tail"] = str(got.get("text") or "")
            except runner.RunnerDown as e:
                raise gitrepo.GitError("runner_down", str(e)) from None
            except runner.RunnerError as e:
                raise gitrepo.GitError("runner", str(e)) from None
        t["told"] = True
        last.clear()
        last.update({"work": {"kind": "bg_stop", "id": tid, "status": t["status"]}})
        tell(tid)
        return state_line(tid) + ("\nIts last output:\n" + t["tail"][-1500:] if t.get("tail") else "")

    def bg_poll() -> list[str]:
        """Between two steps: the tasks that ended since the model last heard of them, as harness notes (one
        call to the runner, only while some task runs); the page's cards follow."""
        from birds.harness import runner

        running = [k for k, t in bgs().items() if t["status"] == "running"]
        if not running:
            return []
        session = st.get("session") or ""
        notes = []
        for tid in running:
            t = bgs()[tid]
            try:
                got = runner.background(cfg, session, "read", id=tid, limit=BG_CARD_TAIL)
            except runner.RunnerError:
                continue
            note(tid, got)
            t["tail"] = str(got.get("text") or "")
            tell(tid)
            if t["status"] != "running" and not t["told"]:
                t["told"] = True
                unread = max(0, int(got.get("size") or 0) - int(t["read"]))
                notes.append(state_line(tid) + (f" {unread} bytes of its output not read yet: "
                                                f"project_output {json.dumps({'id': tid})}." if unread else ""))  # fmt: skip
        return notes

    def bg_end(steps) -> None:
        """The turn ends: every task still running is stopped (none outlives its turn), and the cards of the
        answer show each task's last state, read from the runner."""
        from birds.harness import runner

        session = st.get("session") or ""
        for tid, t in bgs().items():
            try:
                if t["status"] == "running":
                    note(tid, runner.background(cfg, session, "stop", id=tid))
                got = runner.background(cfg, session, "read", id=tid, limit=BG_CARD_TAIL)
                note(tid, got)
                t["tail"] = str(got.get("text") or "")
            except runner.RunnerError:
                if t["status"] == "running":
                    t["status"] = "stopped"
            tell(tid)
            for s in steps or []:
                w = (getattr(s, "info", None) or {}).get("widget")
                if isinstance(w, dict) and (w.get("bg") or {}).get("id") == tid:
                    s.info["widget"] = bg_card(tid)

    def run_todo(args: dict) -> str:
        items = []
        for i, t in enumerate((args.get("todos") or [])[:TODO_MAX]):
            if isinstance(t, dict) and str(t.get("text") or "").strip():
                status = "done" if t.get("status") == "completed" else t.get("status")
                if status not in ("pending", "in_progress", "done"):
                    status = "pending"
                items.append({"id": str(t.get("id") or i + 1)[:8], "text": " ".join(str(t["text"]).split())[:120],
                              "status": status})  # fmt: skip
        # Models sometimes send only pending rows. Start the first open item
        # without treating a file write as proof that its requirements are met.
        if items and all(t["status"] == "pending" for t in items):
            items[0]["status"] = "in_progress"
        st["todos"] = items
        last.clear()
        last.update({"work": {"kind": "todo", "todos": items}})
        left = [i for i in items if i["status"] != "done"]
        busy = sum(i["status"] == "in_progress" for i in items)
        # the unfinished items said back (qwen-code todoWrite echoes the list): the plan stays in the latest
        # results even after the older ones were cleared
        rest = ("\nLeft: " + "; ".join(f"[{i['status']}] {i['text']}" for i in left[:TODO_MAX])) if left else ""
        return f"To-do list saved: {len(items)} items, {len(left)} left." + (
            f" {busy} items are in_progress: keep one at a time." if busy > 1 else "") + rest

    def after() -> dict:
        out = dict(last)
        last.clear()
        return out

    def wrap(fn, risk):
        def run(args: dict) -> str:
            from birds.harness import guard

            last.clear()
            made = len(st["made"])
            try:
                result = fn(args)
                if risk == "write" and len(st["made"]) > made:
                    st.pop("save_error", None)
                    st.pop("save_size", None)
                return result
            except gitrepo.GitError as e:
                # The model may claim success after a storage rejection. Preserve the reason through the
                # end gate, which may no longer be able to open a rejected first version.
                if (risk == "write" and len(st["made"]) == made
                        and e.code in {"quota", "too_large", "store_error", "conflict"}):
                    st["save_error"] = e.code
                    if e.code in {"store_error", "conflict"}:
                        st["save_uncertain"] = True  # a later refusal cannot disprove an earlier ambiguous commit
                    # what the refused version weighed (codegit_store): the room a new project's first version
                    # needs, said on the « projectspace » card (canvas_work.run_new)
                    size = getattr(e, "size", None)
                    if e.code == "quota" and isinstance(size, int) and size > 0:
                        st["save_size"] = size
                    else:
                        st.pop("save_size", None)
                raise guard.ToolError(f"{e.code}: {e.detail}" if e.detail else e.code) from None
            except (TypeError, ValueError, KeyError) as e:
                raise guard.ToolError(f"invalid arguments ({type(e).__name__})") from None

        return run

    # The work loop already derives an absent subject from the files that actually changed.
    # Keep subjects mandatory for moves and deletions.
    msg = MESSAGE
    path_s = {"type": "string", "maxLength": gitrepo.MAX_PATH}
    labels_of = {t.name: (t.label, t.info.get("title", "")) for t in base}

    def tool(name, props, required, fn, risk, labels, titles, desc=None, card=True):
        shown = info(name, titles[0] if fr else titles[1])
        if risk == "exec":  # a run on Bird Runner: the page opens its console from the step's start (runner_mark)
            shown["runner"] = {"remote": True}
        return ExtraTool(name, _schema(name, desc or WORK_DESC.get(name) or DESC[name], props, required), wrap(fn, risk),
                         read_only=risk == "read", label=labels[0] if fr else labels[1], origin="project", risk=risk,
                         after=after if card else None, info=shown)  # fmt: skip

    def plain(name, props, required, fn):
        """A pure read (no card of its own, nothing kept in ``last``): the loop may run several at once."""
        lab, title = labels_of[name]
        return tool(name, props, required, fn, "read", (lab, lab), (title, title), card=False)

    glob_s = {"type": "string", "maxLength": 100}
    out = [
        plain("project_files", {"glob": glob_s, "sort": {"type": "string", "enum": ["name", "recent"]}}, [],
              lambda args: list_files(repo(), args)),
        # the loop's read says exactly what it shows: whole lines, and the arguments of the next page
        plain("project_read", {"path": path_s, "from_line": {"type": "integer", "minimum": 1},
                               "to_line": {"type": "integer", "minimum": 1}}, ["path"],
              lambda args: read_page(repo(), args, seen)),
        plain("project_search", {"text": {"type": "string", "minLength": 2, "maxLength": 200}, "glob": glob_s,
                                 "context": {"type": "integer", "minimum": 0, "maximum": SEARCH_CONTEXT},
                                 "limit": {"type": "integer", "minimum": 1, "maximum": SEARCH_LIMIT}}, ["text"],
              lambda args: search_files(repo().files_at(), args)),
        tool("project_diff", {"since": {"type": "string", "maxLength": 40}}, [], run_diff, "read",
             ("Voir les changements", "See the changes"), ("Changements", "Changes")),
        tool("project_edit", {"path": path_s, "edits": {"type": "array", "minItems": 1, "maxItems": 20, "items": {
                 "type": "object", "additionalProperties": False, "required": ["old", "new"], "properties": {
                     "old": {"type": "string", "minLength": 1, "maxLength": 20_000},
                     "new": {"type": "string", "maxLength": 60_000}, "replace_all": {"type": "boolean"},
                     "line": {"type": "integer", "minimum": 1}}}},
             "message": msg}, ["path", "edits"], run_edit, "write",
             ("Modifier et enregistrer", "Change and save"), ("Modifier (commit)", "Change (commit)")),
        tool("project_write", {"path": path_s, "content": {"type": "string", "maxLength": WRITE_MAX}, "message": msg,
                               "append": {"type": "boolean"}},
             ["path", "content"], run_write, "write",
             ("Écrire un fichier", "Write a file"), ("Écrire (commit)", "Write (commit)")),
        tool("project_delete", {"paths": {"type": "array", "minItems": 1, "maxItems": DELETE_MAX, "items": path_s},
                                "message": msg}, ["paths", "message"], run_delete, "write",
             ("Supprimer des fichiers", "Delete files"), ("Supprimer (commit)", "Delete (commit)")),
        tool("project_move", {"from": path_s, "to": path_s, "message": msg}, ["from", "to", "message"], run_move,
             "write", ("Renommer un fichier", "Rename a file"), ("Renommer (commit)", "Rename (commit)")),
        tool("project_undo", {"to": {"type": "string", "minLength": 4, "maxLength": 40}}, ["to"], run_undo, "write",
             ("Revenir en arrière", "Go back"), ("Revenir (commit)", "Go back (commit)")),
        tool("todo_write", {"todos": {"type": "array", "maxItems": TODO_MAX, "items": {
                 "type": "object", "additionalProperties": False, "required": ["text", "status"], "properties": {
                     "id": {"type": "string", "maxLength": 8},
                     "text": {"type": "string", "minLength": 1, "maxLength": 120},
                     "status": {"type": "string", "enum": ["pending", "in_progress", "done", "completed"]}}}}},
             ["todos"], run_todo, "read", ("Liste de tâches", "To-do list"), ("Tâches", "To-do")),
    ]  # fmt: skip
    from birds.harness import runner

    if cfg is not None and runner.configured(cfg):
        props = {"command": {"type": "string", "minLength": 1, "maxLength": COMMAND_MAX},
                 "timeout_s": {"type": "integer", "minimum": 5, "maximum": 120}}  # fmt: skip
        if bg_offer:  # a runner that runs commands in the background (v8): the model may start one
            props["timeout_s"] = {"type": "integer", "minimum": 5, "maximum": int(BG_TIMEOUT_S)}
            props["background"] = {"type": "boolean"}
        desc = WORK_DESC["project_run_bg" if bg_offer else "project_run"]
        if environment_owner:
            from birds.workshop import project_shell

            try:
                runtime = project_shell.current(store, token, environment_owner)
                hint = project_shell.hint(runtime)
                live["project_preferences"] = project_shell.preferences(runtime)
            except gitrepo.GitError:
                hint = ""  # upload will reject the command, but unrelated tools must remain usable
            desc = (desc + " " + hint).rstrip()
        out.append(tool("project_run", props, ["command"], run_command, "exec", ("Lancer une commande", "Run a command"),
                        ("Commande (Bird Runner)", "Command (Bird Runner)"), desc))
    # the whole output of a run or of a result that was cut (r…), and with a v8 runner a background task's (b…):
    # offered on every turn, with or without a runner (the loop keeps any over-long result behind an id)
    rid = {"type": "string", "pattern": "^(r[0-9]{1,5}|b[0-9a-f]{8})$" if bg_offer else "^r[0-9]{1,5}$"}
    oprops = {"id": rid, "offset": {"type": "integer", "minimum": 0}}
    if bg_offer:
        oprops["wait_s"] = {"type": "integer", "minimum": 0, "maximum": BG_WAIT_MAX}
    out.append(tool("project_output", oprops, ["id"], run_output, "read", ("Lire la sortie", "Read the output"),
                    ("Sortie", "Output"),
                    WORK_DESC["project_output"] if bg_offer else WORK_DESC["project_output_run"]))  # fmt: skip
    if bg_offer:
        tid = {"type": "string", "pattern": "^b[0-9a-f]{8}$"}
        out.append(tool("project_stop", {"id": tid}, ["id"], run_stop, "read", ("Arrêter la tâche", "Stop the task"),
                        ("Arrêter (arrière-plan)", "Stop (background)")))  # fmt: skip
        live["bg_poll"], live["bg_end"] = bg_poll, bg_end
    return out
