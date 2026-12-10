"""The tools a turn gets when a code project is open in the canvas (docs/CODE_PROJECTS.md § Le modèle et le projet):
read the project's tree, read a file, search it, change a file (a patch, committed with the model's own message),
and run a command on Bird Runner. They join the turn through the same door as a Studio agent's MCP tools
(``birds/harness/extras.py``): validated against their schema, audited, every result treated as untrusted data (a
stranger's repository can hold anything), and the step's card says « Projet » with the tool's name.

- Reading and changing stay in the person's own project (every change is a commit: « Restaurer » brings any version
  back), so they do not ask first; after a result that looked like orders, they ask, like every extra tool.
- ``project_run`` runs only on Bird Runner (the project sent as a .zip into the conversation's folder there, network
  off, CPU / memory / time limits), never on this server, and asks the person before each command.
"""

from __future__ import annotations

import fnmatch
import io
import re
import zipfile

from birds.canvas import code as codemod
from birds.canvas import commitmsg, gitrepo
from birds.harness.extras import ExtraTool

READ_LINES = 300
READ_CHARS = 16_000
LIST_MAX = 400
HITS_MAX = 60
COMMAND_MAX = 2000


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
            message = commitmsg.check({"subject": args.get("message")}) or commitmsg.fallback(changes, lang)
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
                   "message": {"type": "string", "minLength": 3, "maxLength": commitmsg.SUBJECT_MAX}},
                  ["path", "search", "replace", "message"]), wrap(run_edit), read_only=True,
                  label="Modifier et enregistrer" if fr else "Change and save", origin="project",
                  info=info("project_edit", "Modifier (commit)" if fr else "Change (commit)")),
    ]  # fmt: skip
    from birds.harness import runner

    if cfg is not None and runner.configured(cfg):
        out.append(ExtraTool("project_run", _schema("project_run", DESC["project_run"],
                             {"command": {"type": "string", "minLength": 1, "maxLength": COMMAND_MAX}}, ["command"]),
                             wrap(run_command), read_only=False,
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
