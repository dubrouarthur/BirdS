"""The canvas turn on a code project, as a loop (birds/canvas/work.py; docs/CODE_PROJECTS.md « Bird travaille en
boucle »). For a model whose profile has ``work_loop`` (Bird 35B, Bird 35B Fast), an edit of a code page backed by
a project no longer goes through one generation parsed afterwards: the model reads the project, changes it with
exact edits (each one a commit), runs the tests on Bird Runner, reads the errors, fixes and runs again, and the
harness checks before the turn ends.

Then, from the repository only (never from the model's text):

- the canvas gets the new version of the page (the files it showed, read again at the new head, plus the web files
  the model created), so the preview and the version list follow the work (continuity rule);
- the answer is the model's few sentences, then what the harness saw: files changed with +/−, versions saved, the
  last check (« Vérifié : `pytest -q` passe » or « Dernière vérification : … échoue »), the to-do items left;
- 2-3 next steps from the last check.

The 4B, a deck or a document: ``wanted`` is False and the turn runs as before.

**Every new code request** (``new_wanted`` / ``run_new``; docs/CODE_PROJECTS.md « Le chemin du code »). Until
11/12/2026 only a request the kit call named a « project » was built by the loop; live on Bird 35B that call said
« page » 5 times in 6, so « code un jeu de snake », a tetris, a pomodoro were written in ONE generation and never
iterated (docs/measures/code-path-2026-12-11.md). Since then, on a model whose profile works in a loop, every new
code request (a page, an app, a game, a site, a script) is built by the loop: a to-do list when the work has steps,
the files written one by one (one file for a small request, several for an app: ``BUILD`` lets the model choose, no
classifier), the page opened in a real browser (``check_page``) with the acceptance checks the model itself states
(birds/canvas/acceptance.py), the end gate. The page written at once stays as the fallback when the loop cannot
start (no project can be made), and as the small model's only path (``enabled`` is False: unchanged).

Pictures and a real subject to research do not exclude the loop: the harness finds the pictures and builds the
research sheet first (canvas_web.loop_brief, the same steps as the page written at once), the loop writes the page
with them (``Brief``), and the same guard runs on the result (credits, « Sources » footer, invented addresses);
what the guard changes is committed to the project, so the repository and the canvas hold the same files.

**The project store.** The loop works in a git repository of the store (codegit_web.STORE). An edit of a code page
that has no project the store can open (a page made before, a serverless instance that lost its temporary folder) gets
one seeded from the canvas's own files (``_seeded``), so the loop still runs; where projects are not kept
(``codegit_web.auto_projects`` False) the canvas is not bound to it and each turn seeds again from the page the
browser holds. A segment continued on an instance that no longer has the repository restores it from the snapshot the
paused state carries (``_snapshot`` / ``_restore``); too large for that, the turn ends with an honest message.

**Checked, whatever made the page.** ``check_page`` and the end gate are given to every project that has an HTML
entry page (until 11/12/2026 only to source kind « bird »: an edit of a page made in the chat, kind « canvas », had
neither, and the model called check_page, found nothing and gave up: live s3). One user turn is one canvas version:
the commits stay in the project's history, the canvas shows drafts while Bird works and one version at the end.
The answer always says what was verified and what was not (« non vérifié dans le navigateur » when no check ran).
"""

from __future__ import annotations

import dataclasses
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections.abc import Callable

from birds.canvas import code as codefiles
from birds.canvas import turn, work_evidence
from birds.canvas import work as workmod
from birds.canvas.gitrepo import GitError

SHOW_CHARS = 12_000  # of the project's files shown whole in the first message (the rest: read with project_read)
SHOW_FILE = 6_000
_PRIVATE = ("/.env", "/.npmrc", "/.pypirc", "/.netrc", "/id_rsa", "/id_ed25519", ".pem", ".key", "/credentials")


def private(path: str) -> bool:
    """A file that holds secrets by its name (.env, a key): named in the overview, never shown whole."""
    p = "/" + path.lower()
    return any(p.endswith(x) or (x == "/.env" and "/.env." in p) for x in _PRIVATE)


def _show_file(path: str) -> bool:
    """Files automatically added to a public canvas must also survive the next turn's validation."""
    return codefiles.project_path(path) and not private(path) and not any(p.startswith(".") for p in path.split("/"))


def creatable(agent) -> bool:
    """A model that works in a loop, with the project store up: a new code request is built by the loop."""
    from . import codegit_web

    return agent is not None and enabled(getattr(agent, "cfg", None)) and codegit_web.STORE is not None


def new_wanted(agent, p: turn.Plan, request) -> bool:
    """A new code request on a model that works in a loop: built by the loop, whatever its size (module docstring
    « Every new code request »). The kit call's ``scope`` no longer decides (it said « page » for a snake, a tetris,
    a pomodoro: live 11/12/2026); two variants shown side by side stay written at once."""
    if p.mode != "create" or p.kind != "code" or p.variants:
        return False
    return creatable(agent)


def enabled(cfg) -> bool:
    """The model's profile (``Config.work_loop``), or BIRD_WORK_LOOP=0|1 for an A/B arm."""
    forced = os.environ.get("BIRD_WORK_LOOP", "").strip()
    if forced in ("0", "1"):
        return forced == "1"
    return bool(getattr(cfg, "work_loop", False))


def asks_runs(request, cfg=None) -> bool:
    """« Ask before each execution »: whether this turn's runs in Bird Runner ask the person first. Default NO
    (owner, 11/12/2026: « laisse bird utiliser le birdrunner par défaut, ne demande que si la personne a mis dans
    les paramètres de demander à chaque fois »; the security reasoning is on ``WorkPolicy.ask_runs``). In order:

    1. the person's preference, sent by the chat with the request like the other chat preferences: the request
       body's boolean ``runner_ask`` (ChatRequest.runner_ask; the toggle lives in the chat's tools menu);
    2. the harness configuration of the turn (``Config.runner_ask``), when the backend set one;
    3. the deployment's default, BIRD_RUNNER_ASK (birds/web/settings.py ``runner_ask_default``).

    A missing or malformed value never turns asking ON by accident nor OFF against a deployment's default."""
    from . import settings

    for holder in (request, cfg):
        got = getattr(holder, "runner_ask", None) if holder is not None else None
        if isinstance(got, bool):
            return got
    return settings.runner_ask_default()


def project_of(request) -> dict | None:
    canvas = getattr(request, "canvas", None)
    proj = canvas.get("project") if isinstance(canvas, dict) else None
    return proj if isinstance(proj, dict) and proj.get("id") else None


def _opens(request) -> bool:
    """The canvas's project, when the store of this instance can open it."""
    from . import codegit_web

    ref = project_of(request)
    if ref is None:
        return False
    try:
        codegit_web.STORE.open(ref["id"])
    except Exception:  # noqa: BLE001 - a project the store lost
        return False
    return True


def wanted(agent, p: turn.Plan, request) -> bool:
    """A patch of a code page on a model that works in a loop, with the project store up: in its project when the
    store opens it, else in one seeded from the canvas's own files (``_seeded``)."""
    from . import codegit_web

    if not enabled(agent.cfg) or codegit_web.STORE is None or p.mode != "patch" or p.variants:
        return False
    if (p.base or {}).get("kind") != "code":
        return False
    return _opens(request) or bool(codefiles.files_of(p.base))


def bound(store=None) -> bool:
    """Whether the canvas is bound to the project the loop worked in (later turns send it back): only where projects
    are kept (codegit_web.auto_projects: a persistent store, or a server that stays up)."""
    from . import codegit_web

    store = codegit_web.STORE if store is None else store
    try:
        return store is not None and codegit_web.auto_projects(store)
    except Exception:  # noqa: BLE001
        return False


def _owner(request) -> str:
    who = getattr(request, "code_owner", None)
    try:
        return (who() if callable(who) else "") or ""
    except Exception:  # noqa: BLE001 - no owner: the project opens with its capability alone
        return ""


def _seeded(request, p: turn.Plan, words: str, lang: str) -> str:
    """A project made from the canvas's own files, for an edit of a page that has none the store can open: its
    first commit is the page as the browser holds it. Raises when the store refuses (quota, down)."""
    from . import codegit_web

    files = {f["name"]: str(f.get("text") or "").encode("utf-8") for f in codefiles.files_of(p.base)}
    if not files:
        raise ValueError("no file to seed the project from")
    name = str((p.base or {}).get("title") or "") or codefiles.page_title(codefiles.files_of(p.base)) or \
        " ".join(str(words or "").split()[:NEW_NAME_WORDS])  # fmt: skip
    with codegit_web.STORE.canvas_seed(name[:60] or "Projet", _owner(request), seeded=True) as (token, repo):
        repo.commit(files, "Page du canevas" if lang != "en" else "The canvas's page")
    return token


def _overview(repo, lang: str, focus: list[str]) -> str:
    """The project as the first message shows it: its files with sizes, then the open page's files whole (within
    SHOW_CHARS), numbered like project_read."""
    from birds.canvas import exactedit, gitrepo

    head = repo.ref()
    tree = repo.read_tree(repo.commit_of(head).tree) if head else {}
    rows, shown, left = [], [], SHOW_CHARS
    for path in sorted(tree):
        mode, sha = tree[path]
        size = len(repo.get(sha)[1]) if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) else 0
        rows.append(f"- {path} ({size} B)")
    order = [p for p in focus if p in tree] + [p for p in sorted(tree) if p not in focus]
    for path in order:
        mode, sha = tree[path]
        if mode not in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) or private(path):
            continue
        data = repo.get(sha)[1]
        if gitrepo.is_binary(data) or len(data) > SHOW_FILE or len(data) > left:
            continue
        lines = data.decode("utf-8", "replace").split("\n")
        shown.append(f"{path}:\n{exactedit.numbered(lines, 0, len(lines))}")
        left -= len(data)
    fr = lang != "en"
    head_line = (f"Projet ouvert ({len(tree)} fichiers, branche {repo.head_branch()}, version {(head or '')[:7]}) :"
                 if fr else f"Open project ({len(tree)} files, branch {repo.head_branch()}, version {(head or '')[:7]}):")  # fmt: skip
    more = ("\n\nFichiers montrés en entier (numéros de ligne pour te repérer, à ne pas recopier) :\n\n" if fr else
            "\n\nFiles shown whole (line numbers to find your way, not to copy):\n\n") if shown else ""  # fmt: skip
    return head_line + "\n" + "\n".join(rows[:200]) + more + "\n\n".join(shown)


def _level(agent, request, p: turn.Plan):
    """The reasoning of the loop's steps: the bird the person chose, else Auto's floor for code (canvas_web)."""
    from birds.harness import reflexion as reflex

    from . import canvas_web

    asked = getattr(request, "reflexion", None)
    key = asked if asked in reflex.LEVELS else canvas_web.reasoning_floor(p, 0, agent.llm) or "faucon"
    key = reflex.auto_within(key, getattr(agent.cfg, "reflexion_levels", None)) if asked not in reflex.LEVELS else key
    return reflex.LEVELS[key], asked in reflex.LEVELS


def _loop_agent(agent, tools: list, lvl):
    from birds.harness import Agent

    cfg = dataclasses.replace(agent.cfg, max_tokens=max(agent.cfg.max_tokens, int(agent.cfg.code_patch_tokens or 0)),
                              work=None)  # fmt: skip
    a = Agent(agent.llm, agent.tok, cfg, confirm=agent.confirm, http=agent.http, search=agent.search,
              hooks=agent.hooks, extras=tools)  # fmt: skip
    if lvl is not None and hasattr(a.tok, "with_level"):
        a.tok = a.tok.with_level(lvl.key)
    return a


def _tools(token: str, lang: str, cfg, ctx, project_state: dict, live: dict, agent=None, extra: dict | None = None):
    from . import codegit_tools, codegit_web

    def on_commit(sha: str) -> None:
        # the canvas follows the work as a draft (phase « stream »: shown, no version): one user turn is ONE canvas
        # version, made at the end (``finish``). Until 11/12/2026 each commit sent a « project » event, the page
        # reloaded the project and every project_edit became a visible version (« Version 4 » after one request)
        if extra:
            project_state.pop("web_missing", None)
            doc = stream_page(ctx, extra, lang)
            if extra.get("new") and not extra.get("attached") and (missing := _missing_web(doc)):
                project_state["web_missing"] = missing

    if ctx is not None:
        live["emit"] = ctx.emit  # a background task's card follows its state (« bg_task »)

    environment_owner = ""
    if project_state.get("workspace_kind") == "private" and (grant := getattr(ctx, "project_environment", None)):
        if grant[0] == token:
            environment_owner = grant[1]
    out = codegit_tools.work_tools(codegit_web.STORE, token, lang=lang, cfg=cfg, on_commit=on_commit, live=live,
                                   state=project_state, environment_owner=environment_owner)
    if out and agent is not None and extra and extra.get("page"):
        out.append(check_tool(agent, token, lang, ctx, project_state, str(extra.get("words") or ""),
                              base=lambda: extra.get("base"), extra=extra, live=live))
    if (out and agent is not None and project_state.get("workspace_kind") == "private"
            and (permission := getattr(ctx, "project_web", None))):
        from . import atelier_sources

        chat, policy, verified_token, owner = permission
        if token == verified_token:
            out.extend(atelier_sources.project_readers(agent, chat, policy, codegit_web.STORE, token, owner, lang, live))
    # Keep a broad, non-sensitive explanation with the actual project steps, including after a confirmation.
    fallback = (extra or {}).get("atelier_fallback")
    if fallback in {"confirmation", "studio", "untrusted", "unavailable", "cap", "fleet"}:
        for tool in out:
            if tool.info.get("project"):
                tool.info["atelier_fallback"] = fallback
                if fallback == "cap" and "atelier_limit" in extra:
                    tool.info["atelier_limit"] = extra["atelier_limit"]
    if out and agent is not None:
        # the turn's own extra tools (Bird's notepad, birds/web/notes_web.py): the same function in the work loop
        # as in the chat loop, so a plan or a decision noted while coding is found again at the next turn
        have = {t.name for t in out}
        out.extend(t for t in getattr(agent, "_turn_extras", None) or [] if t.name not in have)
    return out


# ---------------------------------------------------------------- the project's page, read from the repository

PAGE_FILES = codefiles.MAX_FILES  # the web files of the page the canvas holds (linked ones first)
_LINKED = re.compile(r"""<(?:link\b[^>]*\bhref|script\b[^>]*\bsrc)\s*=\s*["']?([^"'\s>]+)""", re.I)
_SKIP_DIRS = ("node_modules/", "tests/", "test/", "__tests__/", "dist/", "build/", ".github/")


def checks_page(agent, repo=None, new: bool = False) -> bool:
    """Whether this turn's project gets ``check_page`` and the page gate: Bird Runner is configured, and the project
    has an HTML entry page (or is new: its page is about to be written). Whatever made the project: until
    11/12/2026 only source kind « bird » qualified, so an edit of a page made in the chat (kind « canvas ») ran with
    no browser check and no gate (live s3: the model called check_page and look_page, found neither, gave up)."""
    from birds.harness import runner

    try:
        if not runner.configured(agent.cfg):
            return False
        return new or _has_page(repo)
    except Exception:  # noqa: BLE001 - never a reason for the turn to fail
        return False


def _has_page(repo) -> bool:
    """A capability probe needs the entry only, not the contents of every image and dependency."""
    from birds.canvas import gitrepo

    head = repo.ref()
    if not head:
        return False
    for path, (mode, sha) in repo.read_tree(repo.commit_of(head).tree).items():
        if (mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) and path.lower().endswith((".html", ".htm"))
                and not path.startswith(_SKIP_DIRS) and not gitrepo.is_binary(repo.get(sha)[1])):
            return True
    return False


def _tree_text(repo, *, page_only=False) -> dict[str, str]:
    """{path: text} of the head's text files (binary ones left out)."""
    from birds.canvas import gitrepo

    head = repo.ref()
    if not head:
        return {}
    tree = repo.read_tree(repo.commit_of(head).tree)
    out = {}
    linked = set()
    if page_only:
        # A page may link a built asset in dist/ or build/. Probe the HTML before filtering directories.
        entry = entry_of(tree)
        if not entry:
            return {}
        mode, sha = tree[entry]
        if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC):
            data = repo.get(sha)[1]
            if not gitrepo.is_binary(data):
                out[entry] = data.decode("utf-8", "replace")
                linked = set(_linked(entry, out[entry]))
    for path, (mode, sha) in tree.items():
        if path in out or (page_only and path not in linked and
                           (path.startswith(_SKIP_DIRS) or codefiles.name_lang(path) not in codefiles.WEB)):
            continue
        if mode not in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC):
            continue
        data = repo.get(sha)[1]
        if not gitrepo.is_binary(data):
            out[path] = data.decode("utf-8", "replace")
    return out


def entry_of(files: dict[str, str]) -> str | None:
    """The project's page: index.html at the root, else the shortest path to an index.html, else the first HTML file
    outside tests and dependencies."""
    html = sorted((p for p in files if p.lower().endswith((".html", ".htm")) and not p.startswith(_SKIP_DIRS)),
                  key=lambda p: (p.count("/"), p))  # fmt: skip
    for p in html:
        if p.rsplit("/", 1)[-1].lower() == "index.html":
            return p
    return html[0] if html else None


def _linked(entry: str, text: str):
    """Resolve local references as the offline preview does (canvas-code.js relativeTo)."""
    yield from _resolve_links(entry, _LINKED.findall(text))


def _resolve_links(entry: str, refs):
    for ref in refs:
        ref = ref.split("?")[0].split("#")[0]
        if not ref or ref.startswith("//") or ":" in ref.split("/")[0]:
            continue
        parts = [] if ref.startswith("/") else entry.split("/")[:-1]
        for part in ref.split("/"):
            if part == "..":
                if not parts:
                    break  # never resolve outside the project
                parts.pop()
            elif part and part != ".":
                parts.append(part)
        else:
            path = "/".join(parts)
            if _show_file(path):
                yield path


def _missing_web(doc) -> list[str]:
    """A missing style or script may only raise a console warning in the offline frame."""
    return page_assets(doc)[0]


def page_assets(doc) -> tuple[list[str], set[str], bool]:
    """Check the entry shown in the preview, even if another HTML file was written first."""
    from birds.canvas import webfiles

    files = codefiles.files_of(doc)
    supplied = webfiles.supplied_files(files)
    if not files:
        return [], supplied, False
    entry = files[codefiles.entry_index(files)]
    if entry["lang"] != "html":
        return [], supplied, False
    links, scripted = webfiles.page_sources(entry["text"])
    refs = _resolve_links(entry["name"], links)
    missing = list(dict.fromkeys(p for p in refs if p not in supplied))[:8]
    return missing, supplied, scripted


def page_doc(files: dict[str, str], title: str = "", lang: str = "fr") -> dict | None:
    """The canvas document of a project's page: its entry, the local stylesheets and scripts it links (in order),
    the other HTML pages of the site, then other web files, within PAGE_FILES and the canvas's sizes. None when the
    project has no HTML page."""
    entry = entry_of(files)
    if entry is None:
        return None
    order = [entry]
    for path in _linked(entry, files[entry]):
        if path in files and path not in order:
            order.append(path)
    rest = sorted((p for p in files if p not in order and not p.startswith(_SKIP_DIRS)
                   and codefiles.name_lang(p) in codefiles.WEB), key=lambda p: (codefiles.name_lang(p) != "html", p))  # fmt: skip
    picked, total = [], 0
    for path in order + rest:
        text = files[path]
        if (not _show_file(path) or len(picked) >= PAGE_FILES or len(text) > codefiles.MAX_FILE
                or total + len(text) > codefiles.MAX_TOTAL):
            continue
        picked.append({"name": path, "lang": codefiles.name_lang(path), "text": text})
        total += len(text)
    if not picked or picked[0]["name"] != entry:
        return None
    code = codefiles.make_code(picked)
    return {"kind": "code", "title": title or codefiles.page_title(picked) or "Projet", "lang": lang, "code": code}


def files_doc(files: dict[str, str], lang: str = "fr") -> dict | None:
    """The canvas document of a project with no HTML page (a script, a library): its source files, the shortest
    paths first (source before notes), within the canvas's sizes. None when it holds no text file the canvas shows."""
    picked, total = [], 0
    # source before prose: a script's canvas opens on its code, not on its README
    for path in sorted(files, key=lambda p: (p.startswith(_SKIP_DIRS), p.count("/"), p.lower().endswith((".md", ".txt")), p)):
        text = files[path]
        if (not _show_file(path) or len(picked) >= PAGE_FILES or len(text) > codefiles.MAX_FILE
                or total + len(text) > codefiles.MAX_TOTAL):
            continue
        picked.append({"name": path, "lang": codefiles.name_lang(path), "text": text})
        total += len(text)
    if not picked:
        return None
    return {"kind": "code", "title": picked[0]["name"], "lang": lang, "code": codefiles.make_code(picked)}


def _with_media(doc: dict | None, extra: dict) -> dict | None:
    """The page's document with the pictures Bird found for it this turn (``Brief.media``; the canvas resolves the
    file names from these records)."""
    media = (extra.get("brief") or {}).get("media") if isinstance(extra.get("brief"), dict) else None
    if doc is not None and isinstance(media, dict) and media:
        doc = {**doc, "media": {**(doc.get("media") or {}), **media}}
    return doc


def _draft(repo, extra: dict, lang: str) -> tuple[turn.Plan, dict | None]:
    """(the canvas plan, the document) of the project as it is now: a new project's page (or its source files), an
    edited page's files (those the canvas showed, plus the web files added this turn)."""
    if extra.get("new"):
        doc = page_doc(_tree_text(repo, page_only=True), lang=lang) or files_doc(_tree_text(repo), lang)
        return turn.Plan(mode="create", kind="code", aid=str(extra.get("aid") or "")), _with_media(doc, extra)
    p = turn.Plan(mode="patch", kind="code", aid=str(extra.get("aid") or ""), version=int(extra.get("version") or 1))
    _, after = page_files(repo, extra.get("base"), repo.ref(), list(extra.get("names") or []))
    return p, _patch_doc(extra, after) if after else None


def _patch_doc(extra: dict, after: list[dict]) -> dict:
    """Keep the original title, unless it was the default name of a file that has since moved."""
    code = codefiles.make_code(after)
    if extra.get("kit"):
        code["kit"] = extra["kit"]
    doc = {**(extra.get("meta") or {}), "kind": "code", "code": code}
    if doc.get("title") in (extra.get("names") or []) and not any(f["name"] == doc["title"] for f in after):
        doc["title"] = code["entry"]
    return doc


def stream_page(ctx, extra: dict, lang: str) -> dict | None:
    """The project's page as it is now, sent to the canvas while Bird works (phase « stream »: shown, no version
    yet). Never raises."""
    from . import canvas_web, codegit_web

    try:
        repo = codegit_web.STORE.open(str(extra["token"]))
        p, doc = _draft(repo, extra, lang)
        if doc is None or ctx is None:
            return doc
        canvas_web.emit_doc(ctx, p, doc, "stream", lang, label=str(extra.get("words") or "")[:80],
                            project=project_ref(extra, repo))  # fmt: skip
        return doc
    except Exception:  # noqa: BLE001 - the canvas simply waits for the next commit
        return


def project_ref(extra: dict, repo) -> dict:
    """What binds the canvas's page to its project (canvas.js ``a.project``): later turns send it back."""
    from . import codegit_web

    token = str(extra.get("token") or "")
    name = codegit_web.STORE.meta(token).get("name") or "Projet"
    return {"id": token, "head": repo.ref(), "branch": repo.head_branch(), "name": name}


def _final_project(extra: dict, repo, doc: dict, expected: str | None = None) -> dict | None:
    """Bind the final snapshot to a restorable commit only when every displayed source matches its tree."""
    from birds.canvas import gitrepo

    if not bound():
        return None
    ref = project_ref(extra, repo)
    head = ref["head"]
    if head and (not expected or head == expected):
        tree = repo.read_tree(repo.commit_of(head).tree)
        files = codefiles.files_of(doc)
        for f in files:
            mode, oid = tree.get(f["name"], (None, None))
            if mode not in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) or oid != gitrepo.object_sha("blob", f["text"].encode()):
                break
        else:
            if files:
                return ref
    # Keep the association without inventing a revision or sending the canvas back as a new commit.
    return {**ref, "head": None}


CHECK_DESC = ("Open the project's page (its HTML entry with the stylesheets and scripts it links) in a real browser "
              "at 360 and 1280 px, like the preview, then play your acceptance checks in it. Reports: whether it "
              "renders, its JavaScript errors with file and line, errors after a click on each button, sideways "
              "scrolling at 360 px, what a look at the screenshots shows, and for each acceptance check what the "
              "browser observed. Run it after writing or changing the page and after each fix. ")  # fmt: skip
# What follows failed acceptance checks. Until the evening of 11/12/2026 it began « Fix the page so each failed check
# passes »: a 3D game whose check read « click Play, wait 1.5 s, see "Partie terminée" » failed on a sound game, and
# the model narrowed the asteroids' spawn zone five times until the player died within a second, then announced
# « 3/3 » (docs/measures/code-path-2026-12-11.md). The check is the model's own reading of the request: it is
# questioned first, and the page is never made worse for a check.
ON_FAILED = ("A failed check is either a defect of the page or a wrong check; decide which before you change "
             "anything. A check must describe what the person asked for, as they would want it. When it asks for "
             "something no player or user wants (losing after a second or two, an end nothing in the steps causes), "
             "or for a control that does not exist or a text the page never shows, the CHECK is wrong: call "
             "check_page again with it corrected and leave the page as it is. If a past check conflicts with a "
             "new requirement, keep the requested change and report the conflict. Otherwise fix the page. "
             "Never make the page worse for the person (harder, shorter, less playable, a feature removed) to turn "
             "a check green. Then run check_page again.")  # fmt: skip
NO_CHECKS = ("no acceptance check was stated for this page: call check_page again with « checks » (3 to 5 checks of "
             "what the user asked: the steps a person does and what they must then see)")  # fmt: skip
STORED_CHECKS = 6


def _saved_suite(token: str, scope: dict | None = None) -> tuple[list[dict], list[int]]:
    """Only carry failures from the exact project revision an edit started from."""
    from birds.canvas import acceptance

    from . import codegit_web

    try:
        meta = codegit_web.STORE.meta(token)
        checks = acceptance.clean(meta.get("page_checks"))
        record = meta.get("page_checks_pending")
        if not record or scope is None:
            return checks, []
        if (not scope["head"] or record.get("scope") != scope or checks != meta["page_checks"]
                or not isinstance(record.get("indices"), list)):
            return [], []
        return checks, [i for i in record["indices"] if type(i) is int and 0 <= i < len(checks)]
    except Exception:  # noqa: BLE001
        return [], []


def _stored_checks(token: str) -> list[dict]:
    return _saved_suite(token)[0]


def _check_key(check: dict) -> str:
    """A desktop pass cannot settle a phone failure. Keep legacy desktop and action keys stable."""
    fields = ("steps", "expect", "page", "at") if check.get("at") else ("steps", "expect", "page")
    return json.dumps({k: check.get(k) for k in fields}, sort_keys=True, ensure_ascii=False)


def _omitted_names(saved, checks, missing, fr):
    """Short labels only. Never copy a typed value, markup, address or credential to a card."""
    from birds.harness import guard

    typed = {" ".join(step["text"].split()).casefold() for row in [*saved, *checks]
             for step in row["steps"] if step.get("text")}
    names = []
    for i, row in enumerate(saved, 1):
        if _check_key(row) not in missing:
            continue
        name = " ".join(row["name"].split())
        if (not name.isprintable() or re.search(r"[<>@`]|://", name) or guard.redact(name) != name
                or any(value and value in name.casefold() for value in typed)):
            name = f"Parcours {i}" if fr else f"Check {i}"
        names.append(name if len(name) <= 60 else name[:59] + "…")
    return names


def _action_key(check: dict, entry: str) -> str:
    """Renaming a test or changing its assertion does not make its actions safe to repeat."""
    action = _check_key({"steps": check["steps"], "page": check.get("page") or entry})
    return hashlib.sha256(action.encode()).hexdigest()


def _keep_checks(token: str, checks: list[dict], pending=(), scope=None) -> None:
    from . import codegit_web

    try:
        meta = codegit_web.STORE.meta(token)
        record = {"scope": scope, "indices": pending} if pending and scope else None
        if meta and (meta.get("page_checks") != checks or meta.get("page_checks_pending") != record):
            meta["page_checks"] = checks[:STORED_CHECKS]
            if record:
                meta["page_checks_pending"] = record
            else:
                meta.pop("page_checks_pending", None)
            codegit_web.STORE.write_meta(token, meta)
    except Exception:  # noqa: BLE001 - the checks of this turn still ran
        pass


def _organize(repo, st: dict, extra: dict, doc: dict | None, lang: str) -> dict | None:
    """Keep the saved project, the checked page and its downloadable files at the same revision."""
    from birds.canvas import webfiles

    from . import project_pictures

    head = repo.ref()
    if (not doc or not head or st.get("head") != head or head == st.get("base") or extra.get("attached")
            or extra.get("picture_edit") or st.get("save_error")):
        return doc
    files = codefiles.files_of(doc)
    # Keep a small project as generated. Don't create an extra Git step just for a short example.
    small = (extra.get("new") and len(files) < 3 and not any(webfiles.substantial(f["text"]) for f in files)
             and not webfiles.separate(extra.get("words") or ""))
    base = None
    if not extra.get("new"):
        base = _files_at(repo, st.get("base"), extra.get("names") or [])
        if not base:
            return doc
    organized = files if small else webfiles.organize(files, extra.get("words") or "", before=base)
    ready = webfiles.protect_hidden(organized) if extra.get("new") and not st.get("base") else organized
    if ready == files:
        return doc
    updated = {**doc, "code": codefiles.make_code(ready)}
    msg = "Relie les styles et les scripts de la page" if lang != "en" else "Link the page's styles and scripts"
    if ready != organized:
        msg = "Respecte les écrans masqués" if lang != "en" else "Respect hidden screens"
    sha = project_pictures.save(extra["token"], head, repo.head_branch(), files, updated, [], msg, new_sources=True)
    st["head"] = sha
    st.setdefault("made", []).append(sha)
    st["trees"] = [*st.get("trees", [])[-80:], repo.commit_of(sha).tree]
    return updated


def _prior_js(page: dict, scope: dict) -> str:
    """One bounded diagnostic from the same revision and entry, never test steps or images."""
    from birds.harness import guard

    if not scope["head"] or any(page.get(k) != scope[k] for k in ("head", "entry")):
        return ""
    if page.get("prior_js"):
        return page["prior_js"]
    card = page.get("card") or {}
    detail = scope["entry"] if card.get("errors") or card.get("click_errors") else ""
    if card.get("items"):
        item = card["items"][0]
        where = item.get("file") or scope["entry"]
        if item.get("line"):
            where += f":{item['line']}"
        detail = f"{where} « {item['text']} »"
    return workmod.unforge(guard.defang(guard.redact(detail)))[:360]


def _startup_error(errors, code: dict) -> bool:
    """Only an uncaught load exception located in this project's entry or script."""
    for e in errors:
        if e.phase != "load" or not e.line or not e.text.startswith(("Uncaught SyntaxError:", "Uncaught TypeError:")):
            continue
        if not e.file or not (e.file == code["entry"] or e.file.lower().endswith((".js", ".mjs"))):
            continue
        if any(f["name"] == e.file and 1 <= e.line <= f["text"].count("\n") + 1 for f in code["files"]):
            return True
    return False


def check_tool(agent, token: str, lang: str, ctx, st: dict, words: str, base=None, extra=None, live=None):
    """``check_page``: the project's page in Bird Runner's browser (canvas_web.verify_page's check, the model's look
    at the screenshots when it sees), then the acceptance checks the model states (birds/canvas/acceptance.py: its
    own 3-5 checks of the request, played in Chromium; the facts come back, a failure is a problem to fix). The
    facts as the result, ``st["last_page"]`` for the end gate, the card and the answer's « vérifié » line. Called
    with no check (including the end gate's own call), replay the last suite that kept outstanding failures,
    else the ones the project keeps; with none at all the result asks for them (a problem the gate sends back)."""
    from birds.canvas import acceptance, pagecheck
    from birds.harness import guard
    from birds.harness import runner as rn
    from birds.harness.extras import ExtraTool

    from . import atelier_visual, canvas_web, codegit_web

    fr = lang != "en"
    last: dict = {}
    # One report local to this tool in this turn. Never persist it in a project or a paused turn.
    inconclusive: tuple[str, list[dict], bool, str] | None = None
    # Only routine checks of a newly authored page. Honor requests for tests or repeated observations.
    routine = (live is not None and extra and extra.get("new") and not extra.get("attached")
               and words and len(words) < 2000 and not re.search(
                   r"\b(?:(?:r[ée])?v[ée]rif|contr[oô]l|valid|(?:re)?(?:test|check)|rejou|relanc|r[ée]p[ée]t|"
                   r"repeat|again|twice|times|fois|double|rerun|retry|encore|plusieurs|nouveau|[0-9]+\s*[x×])", words, re.I))

    def run(args: dict) -> str:
        nonlocal inconclusive
        previous = live.pop("verified_page", None) if live is not None else None
        repo = codegit_web.STORE.open(token)
        doc = page_doc(_tree_text(repo, page_only=True), lang=lang)
        if extra:
            doc = _organize(repo, st, extra, doc, lang)
        head = repo.ref()
        if doc is None:
            if not head:  # the model explicitly checked an empty project: the file contract, at once
                raise guard.ToolError("the project is empty: no file was written. The request expects a program, "
                                      "not its description: write it now with project_write (index.html for a "
                                      "page), whole, then check it")  # fmt: skip
            raise guard.ToolError("no HTML page in the project yet: write index.html first")
        stated = acceptance.clean(args.get("checks"))
        start = base() if base is not None else head
        inspecting = base is not None and head == start
        scope = {"head": head, "branch": repo.head_branch(), "entry": doc["code"]["entry"]}
        receipt = st.get("last_page") or {}
        if why := workmod.browser_retry_stop(receipt, head, args):
            last["replay_blocked"] = True
            return "Not rerun. " + why
        # The browser must load the same entry before it can even read a different scenario.
        # Count consecutive outages only. Never preserve checks, URLs or browser data here.
        streak = receipt.get("technical_failures") if head and receipt.get("head") == head else None
        failures = 1 + (streak if streak in (1, 2) else 0)
        if "page_checks" not in st:
            st["page_checks"], st["checks_pending"] = _saved_suite(token, {**scope, "head": start})
        # A narrower run is useful for diagnosis, but must not replace the suite the end gate
        # replays after an edit while a real failure is still outstanding.
        saved = acceptance.clean(st.get("page_checks"))
        pending = {_check_key(c) for i, c in enumerate(saved) if i in (st.get("checks_pending") or [])}
        if extra and extra.get("new") and not extra.get("attached"):
            st.pop("web_missing", None)
            if missing := _missing_web(doc):
                last.clear()
                st["web_missing"] = missing
                st["last_page"] = {"checked": False, "ok": False, "head": head, "reason": "missing_files"}
                if stated and not pending:  # replay the requested interactions once all files are present
                    st["page_checks"] = stated
                return "Browser not run. " + workmod.missing_web_note(missing, lang)
        # An automatic inspection without an edit should not demand a repair from a past turn.
        checks = stated or ([] if inspecting and pending else saved)
        # A transport timeout can lose the receipt after a click. Keep only action hashes in
        # the signed turn, never in the project. A corrected revision gets another chance.
        uncertain = st.get("uncertain_actions") or {}
        blocked = set(uncertain.get("keys") or []) if uncertain.get("head") == head else set()
        # A focused passing diagnostic is useful once. Repeating substitutes will never test
        # the failed behavior. Spend the next permitted check on the saved suite instead.
        replay = bool(head and receipt.get("head") == head and receipt.get("replay_pending")
                      and pending and not inspecting and not blocked)
        if replay and pending - {_check_key(c) for c in checks}:
            checks = saved
            stated = []
        actions = [_action_key(c, scope["entry"]) for c in checks]
        skip = {i for i, action in enumerate(actions) if action in blocked}
        if blocked and (not stated or len(skip) == len(checks)):
            last["replay_blocked"] = True
            return ("Not rerun. Browser actions may already have started on this revision. "
                    "Report the missing evidence, or check a different interaction. Do not infer a defect.")
        playable = [c for i, c in enumerate(checks) if i not in skip]
        now = {_check_key(x) for x in checks}
        omitted = _omitted_names(saved, checks, pending - now, fr)
        rewritten_keys = set(st.get("checks_rewritten") or []) | ((set(st.get("checks_failed") or []) | pending) - now)
        hosted = live is not None and atelier_visual.hosted_review(agent)
        sees = hosted or canvas_web.page_sees(agent)
        if inconclusive and inconclusive[:3] == (head, checks, sees):
            last["reused"] = True
            return ("Same revision and checks, not run again. Correct the inconclusive check or the page before "
                    "retrying. Previous browser report:\n" + inconclusive[3])
        inconclusive = None
        session = rn.session_of(agent.cfg, ctx)
        visual_edit = bool(extra and extra.get("visual_edit"))
        # After a render timeout, prioritize both viewport measurements and the original
        # interactions. Never relax a requested visual review or reuse a reduced receipt.
        lean_retry = bool(head and receipt.get("head") == head and not visual_edit and playable
                          and (receipt.get("card") or {}).get("timed_out") is True
                          and not (receipt.get("card") or {}).get("rendered"))
        budget = ctx if callable(getattr(ctx, "seconds_left", None)) and hasattr(ctx, "cancel") else None
        stamp = None
        if (routine and head and stated and not lean_retry and not visual_edit and not pending and not blocked and not rewritten_keys
                and not getattr(agent.cfg, "runner_lease", None) and rn.configured(agent.cfg)):
            # Compare the actual page too: another writer could move the ref during the read.
            # The digest stays in this segment, never in the project, a log or a signed checkpoint.
            frame = (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP)
            try:
                body = pagecheck.request_body(doc, frame, session, shots=sees)
                payload = (token, scope, args, checks, body, agent.cfg.runner_url, agent.cfg.runner_token,
                           pagecheck.SHOT_WIDTHS, acceptance.RUN_S, budget is not None)
                stamp = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).digest()
            except (OSError, ValueError, TypeError):
                pass  # An unreadable bundle or an unknown setting cannot authorize reuse.
            if (stamp and previous and previous[0] == stamp and previous[1] is st.get("last_page")
                    and previous[1].get("ok") and previous[1]["card"]["status"] == "verified" and repo.ref() == head):
                live["verified_page"] = previous
                last["reused"] = True
                return ("Not rerun. The preceding browser check passed every one of these scenarios on this "
                        "same revision. Count it once.")
        c = pagecheck.check(agent.cfg, doc, (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP), session=session,
                            shots=False if lean_retry else sees or visual_edit, ctx=budget,
                            **({"shot": 0} if lean_retry else {}))  # fmt: skip
        last.clear()
        last["pagecheck"] = c.card(lang)
        # A retry without measurements cannot clear an earlier exception. Keep its provenance
        # separate from this attempt's card and retire it on a fresh render or a new exception.
        prior = ""
        if not c.complete and not (c.errors or c.errors_total or c.click_errors):
            prior = _prior_js(st.get("last_page") or {}, scope)
        evidence = {"entry": scope["entry"], **({"prior_js": prior} if prior else {})}
        if not c.checked:
            evidence["technical_failures"] = failures
            if replay:
                evidence["replay_pending"] = receipt["replay_pending"]
            if pending and not inspecting and repo.ref() == head:
                _keep_checks(token, saved, st["checks_pending"], scope)
            st["last_page"] = {"checked": False, "ok": False, "head": head, "problems": [], "reason": c.reason,
                               "card": c.card(lang), **evidence}
            if prior:
                return f"Browser retry unavailable ({c.reason}). " + workmod.PRIOR_JS["en"].format(error=prior)
            return f"The page could not be checked ({c.reason}). Carry on; say it was not checked in a browser."
        problems = c.problems(8)
        _, binding_hint = pagecheck.dom_call_failure(c, doc)
        if binding_hint:
            problems.append(binding_hint)
        # a script saved as the page, a script that needs type="module": named with their file (harness facts)
        kind_hints = pagecheck.kind_hints(c, doc)
        problems.extend(kind_hints)
        defects: list[str] = []
        can, why_not = acceptance.offered(agent.cfg)  # a runner older than v10 plays none: said, never owed
        preview = (live is not None and sees and c.ok and not skip and not blocked and bool(head)
                   and any(s.key == "1280" for s in c.shots))
        # Each scenario reloads the page, often in its own browser for WebGL. Give the
        # author the mapped startup error first. A single diagnostic, inspections and
        # independent pages still run. Never infer a load failure from a console warning.
        defer = (can and c.rendered and not inspecting and len(playable) > 1
                 and all(k.get("page", scope["entry"]) == scope["entry"] for k in playable)
                 and _startup_error(c.errors, doc["code"]))

        def play():
            if not checks:
                return acceptance.unavailable("none" if can else why_not)
            if not c.rendered:
                return acceptance.unavailable("not_rendered")
            if defer:
                return acceptance.unavailable("script_load_error")
            return acceptance.run(agent.cfg, doc, (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP), playable,
                                  session=session, ctx=budget, preview=preview)

        review = {}

        def look():
            if not c.complete or not c.rendered or c.errors_total:
                return None
            if hosted:
                result, facts = atelier_visual.inspect_page(agent.llm, c, ctx)
                review.update({key: facts[key] for key in ("review_state", "review", "looked") if key in facts})
                return result
            return pagecheck.look(agent.llm, c, words, source=doc, deadline=time.monotonic() + pagecheck.LOOK_S)

        if sees and c.shots and can and checks and c.rendered and not defer:
            # The first browser has finished. Only the model reading its screenshots overlaps the next browser.
            from concurrent.futures import ThreadPoolExecutor
            from contextvars import copy_context

            with ThreadPoolExecutor(max_workers=1) as pool:
                playing = pool.submit(copy_context().run, play)
                lk = look()
                acc = playing.result()
        else:
            lk = look() if sees and c.shots else None
            acc = play()
        if not acc.outcomes and (acc.reason in ("timeout", "no_results") or acc.ran):
            blocked.update(actions)
        elif acc.ran:
            if skip:
                # Keep the original order and denominator. An unplayed step cannot certify a fix.
                outcomes = iter(acc.outcomes)
                rows = []
                for i, check in enumerate(checks):
                    observed = None if i in skip else next(outcomes, None)
                    rows.append(observed or acceptance.Outcome(name=check["name"], ran=False, passed=False,
                                                              why="no receipt returned", timed=True))
                acc = dataclasses.replace(acc, outcomes=tuple(rows))
            blocked.update(k for k, o in zip(actions, acc.outcomes, strict=False) if o.timed and not o.not_started)
        if blocked:
            st["uncertain_actions"] = {"head": head, "keys": sorted(blocked)}
        else:
            st.pop("uncertain_actions", None)
        if lk is not None:
            defects = list(lk.defects)
            last["looked"] = bool(lk.looked)
            if lk.usage and live is not None:
                live.setdefault("browser_usage", []).append({**lk.usage, "kind": "look_page"})
        if visual_edit:
            from . import site_review

            missing = site_review.missing_colour(words, c)
            if missing:
                defects.append(site_review.warning(missing, "en") +
                               " Check the winning declarations on the visible surfaces, not just tokens.css.")
                last["pagecheck"]["status"] = "issues"
        failed = acc.failures() if acc.ran else []
        if stated and not omitted and (acc.ran or not pending):
            st["page_checks"] = stated
        old_pending = pending.copy()
        if acc.ran:  # ``acc.outcomes`` follow ``checks`` in order (acceptance.run)
            # a phone check this runner cannot play has no verdict either way: neither lost nor settled
            finished_checks = [(_check_key(k), o) for k, o in zip(checks, acc.outcomes, strict=False)
                               if not o.timed and not o.unplayable]
            lost = {k for k, o in finished_checks if not o.passed}
            st["checks_failed"] = sorted(set(st.get("checks_failed") or []) | lost)
            # Only a completed observation can settle a prior failure. A vacuous assertion
            # needs a better check, not a change to the application.
            passed_keys = {k for k, o in finished_checks if o.ran and o.passed and not o.vacuous} - lost
            rewritten_keys -= passed_keys
            pending -= passed_keys
            pending.update(k for k, o in finished_checks if o.ran and not o.passed and not o.vacuous)
            if omitted and pending - {_check_key(c) for c in saved}:
                # A focused run can expose another failure. Keep the originals first, then
                # new failures, then passing controls, up to the runner's bound.
                known = {_check_key(c): c for c in [*saved, *checks]}
                prioritized = sorted(known, key=lambda k: k not in pending)
                st["page_checks"] = [known[k] for k in prioritized[:STORED_CHECKS]]
        # Indices into the saved suite avoid another copy of the user's typed inputs.
        st["checks_pending"] = [i for i, c in enumerate(st.get("page_checks") or []) if _check_key(c) in pending]
        if (acc.ran or pending) and st["page_checks"] and repo.ref() == head:
            _keep_checks(token, st["page_checks"], st["checks_pending"], scope)
        st["checks_rewritten"] = sorted(rewritten_keys)
        rewritten = min(len(rewritten_keys), len(acc.played)) if acc.ran else 0
        # asked once more by the gate, like any other problem; never of a turn that changed no file (a question
        # answered, « the page already does that »: three gate rounds were spent asking for checks, test 11/12/2026)
        outage = not c.complete and not c.rendered and not c.problems(include_gaps=False)
        owed = [NO_CHECKS] if can and not checks and not inspecting and not outage else []
        if omitted and not inspecting and not blocked:
            owed.append("Failed checks not replayed: " + ", ".join(omitted) + ". A different check cannot prove a fix. "
                        "Run check_page without arguments to replay the original checks. "
                        "If the requirement changed or the check was wrong, report the gap. Do not undo a requested change.")
        ok = c.ok and not defects and not failed and not owed and not kind_hints and (not pending or inspecting)
        # A clean render says nothing about a button's effect. Keep the same receipt for the tool,
        # the saved report and the final card. A timeout alone must never trigger a code rewrite.
        card = c.card(lang, looked=tuple(x.key for x in c.shots) if last.get("looked") else ())
        card.update(review)
        if checks:
            finished = [o for o in acc.played if o.ran] if acc.ran else []
            passed = sum(o.passed and not o.vacuous for o in finished)
            card["scenarios"] = {"passed": passed, "total": len(checks), "pending": len(checks) - len(finished)}
            if acc.reason in ("timeout", "no_results"):
                card["scenarios"]["reason"] = acc.reason
            if omitted:
                card["scenarios"]["omitted"] = len(omitted)
                card["scenarios"]["omitted_names"] = omitted
            if replay and acc.ran and any(k in old_pending and o.ran for k, o in finished_checks):
                card["scenarios"]["replayed"] = True
            if rewritten:
                card["scenarios"]["rewritten"] = rewritten
            if passed != len(checks) or rewritten:
                card["status"] = "issues"
        else:
            card["render_only"] = True
        if not ok or omitted or blocked:
            card["status"] = "issues"
        last["pagecheck"] = dict(card)
        # A phone check this runner cannot play is shown « sans résultat » on the card, yet nothing can resume it
        # here: never an incomplete check to take up again (``acceptance._NO_PHONE``; the answer names it).
        unplayable = len(acc.phone_only) if acc.ran else 0
        pending_actions = bool(checks and card["scenarios"]["pending"] - unplayable)
        # Missing measurements are a coverage gap, never evidence that the author should rewrite the site.
        gaps = not c.complete or pending_actions or bool(blocked)
        repairs = [*kind_hints, *c.problems(8, include_gaps=False), *defects, *failed, *owed][:8]
        if binding_hint and repairs:
            # Keep the explanation during a handoff without inflating the issue counter.
            pos = next((i for i, item in enumerate(repairs) if "is not a function" in item), 0)
            repairs[pos] += " " + binding_hint
        st["last_page"] = {"checked": True, "ok": ok and not gaps, "head": head, "problems": repairs,
                           "accept": {**acc.as_dict(), **({"rewritten": rewritten} if rewritten else {}),
                                      **({"omitted": omitted} if omitted else {})},
                           "browser_ok": bool(c.ok and not defects),
                           "card": card, **evidence}  # fmt: skip
        if (head and omitted and not inspecting and not blocked and c.ok and not defects
                and acc.ran and passed == len(checks) and not failed):
            st["last_page"]["replay_pending"] = workmod.browser_suite_id(checks)
        if replay and st["last_page"]["ok"] and card["status"] == "verified":
            st["last_page"]["recovered_suite"] = receipt["replay_pending"]
        if replay and old_pending & pending:
            if acc.ran and not blocked and any(k in old_pending and o.ran and not o.passed and not o.vacuous
                                                for k, o in finished_checks):
                st["last_page"]["replay_exhausted"] = True
            elif not blocked:
                st["last_page"]["replay_pending"] = receipt["replay_pending"]
        if gaps and not repairs:
            st["last_page"]["incomplete"] = True
            if outage or (c.ok and not acc.outcomes and acc.reason in ("timeout", "no_results")):
                st["last_page"]["technical_failures"] = failures
        if blocked and not repairs:
            st["last_page"]["coverage"] = (
                "Certaines actions ont pu démarrer sans résultat confirmé." if fr else
                "Some browser actions may have started without a confirmed result."
            )
        if not c.complete:
            status = ("La vérification de l’affichage est incomplète." if fr else "The display check is incomplete.")
            if c.errors_total:
                status += (f" Erreurs JavaScript détectées : {c.errors_total}." if fr
                           else f" JavaScript errors observed: {c.errors_total}.")
            st["last_page"]["coverage"] = status
        if live is not None and c.shots:
            # Only the current request holds the pixels. Neither project nor signed resume state contains them.
            # The simultaneous vision review saw only the initial views. Never mark this extra frame as reviewed.
            report = c
            if (preview and acc.after and acc.after.after and repo.ref() == head
                    and all(s.data != acc.after.data and not s.after for s in c.shots)):
                report = dataclasses.replace(c, shots=(*c.shots, acc.after))
            live["page_preview"] = (st["last_page"], report)
        if visual_edit and missing:
            st["last_page"]["visual_warning"] = site_review.warning(missing, lang)
            st["last_page"]["card"]["status"] = "issues"
        head_line = f"Page {doc['code']['entry']} checked in a browser"
        if sum(f["lang"] == "html" for f in codefiles.files_of(doc)) > 1:
            head_line += " (entry view only, other pages not certified)"
        lines = "".join(f"\n- {x}" for x in problems)
        if defects:
            lines += "\nSeen in the screenshots:" + "".join(f"\n- {x}" for x in defects)
        if not c.complete:
            text = f"{head_line}. Incomplete check. Missing measurements do not establish a page defect.{lines}"
            if prior:
                text += "\n" + workmod.PRIOR_JS["en"].format(error=prior)
            elif not repairs:
                text += " Do not change the page for a missing measurement. Report the unverified parts."
        elif c.ok and not defects and not kind_hints:
            text = f"{head_line}: it renders and fits at 360 and 1280 px, no JavaScript error."
        else:
            text = f"{head_line}. Problems to fix:{lines}"
        if c.clicked:
            text += f"\nCompleted button clicks: {c.clicked}."
        if checks or not can:
            text += "\n" + acc.lines()
            if defer:
                text += " Fix the startup error first, then call check_page without arguments to run the saved checks."
            if replay:
                text += "\nThis call prioritized the original failed checks. Only the scenarios listed above were tested."
            if st["last_page"].get("replay_exhausted"):
                text += "\n" + workmod.BROWSER_REPLAY_FAILED
            elif failed and not blocked:
                text += "\n" + ON_FAILED
            if omitted and not inspecting:
                text += ("\nEarlier failures not replayed: " + ", ".join(omitted) + ". Report them as unverified."
                         if blocked else "\n" + owed[-1])
            if blocked and not pending_actions:
                text += "\nEarlier actions on this revision remain unverified. Do not replay them."
        elif owed:
            text += "\nNot done yet: " + NO_CHECKS + "."
        if omitted and inspecting:
            text += "\nPrior failures not replayed on this unchanged revision. Do not claim a fix."
        # A check for text already there before any action proves nothing. Repeating that exact request on
        # the same commit is not a correction. Never reuse a real defect, a timeout or an incomplete check.
        if (head and c.ok and not problems and not defects and (not sees or last.get("looked")) and failed
                and len(acc.outcomes) == len(checks)
                and all(o.ran and not o.timed and (o.passed or o.vacuous) for o in acc.outcomes)):
            inconclusive = (head, checks, sees, text)
        if (stamp and st["last_page"]["ok"] and card["status"] == "verified" and not c.csp_blocked
                and (not sees or last.get("looked")) and acc.ran and len(acc.outcomes) == len(checks)
                and all(o.ran and o.passed and not o.timed and not o.vacuous for o in acc.outcomes)
                and repo.ref() == head):
            live["verified_page"] = (stamp, st["last_page"])
        return text

    def wrap(args: dict) -> str:
        last.clear()
        try:
            message = run(args)
            page = st.get("last_page") or {}
            if (last.get("pagecheck") and page.get("technical_failures") in (2, 3)
                    and workmod.browser_retry_stop(page, page.get("head"), {})):
                message += "\n" + workmod.BROWSER_UNAVAILABLE
            return message
        except guard.ToolError:
            raise
        except Exception as e:  # noqa: BLE001 - a check that breaks is said, never the end of the work
            raise guard.ToolError(f"check failed ({type(e).__name__})") from None

    def after() -> dict:
        out = dict(last)
        last.clear()
        return out

    schema = {"type": "function", "function": {"name": "check_page", "description": CHECK_DESC + acceptance.HOW,
              "parameters": {"type": "object", "properties": {"checks": acceptance.SCHEMA}, "required": [],
                             "additionalProperties": False}}}  # fmt: skip
    return ExtraTool("check_page", schema, wrap, read_only=True,
                     label="Vérifier la page" if fr else "Check the page", origin="project", risk="read", after=after,
                     info={"server": "Projet" if fr else "Project", "tool": "check_page", "project": True,
                           "title": "Vérification de la page" if fr else "Page check"})  # fmt: skip


def _deadline(ctx) -> float | None:
    """The request's end (time.monotonic), when the backend's context has one: a segment pauses before it."""
    got = getattr(ctx, "deadline", None)
    return float(got) if isinstance(got, int | float) and not isinstance(got, bool) else None


# What a new code request is told (with work.PROTOCOL): the ONE creation prompt, work.NEW_PROJECT. Between the
# morning and the afternoon of 11/12/2026 a second text lived here (« a small tool fits in one index.html ») and
# work.NEW_PROJECT was read by no path: kanban and budget came out as one file with no tests (measured:
# docs/measures/work-loop-qwen-2026-12-11.md; re-measured after the merge: docs/measures/code-path-2026-12-11.md).
BUILD = workmod.NEW_PROJECT
# What every turn on a project with a page is told about its check (with work.PROTOCOL): the acceptance checks are
# the model's own reading of the request, played by the harness (birds/canvas/acceptance.py).
PAGE_RULE = {
    "fr": ("Pour tester l’interface, utilise directement le navigateur intégré de check_page. "
           "Inutile d’installer ou de lancer Playwright en console. Après avoir écrit ou modifié la page, "
           "appelle check_page avec 3 à 5 vérifications d'acceptation "
           "(checks) tirées de la demande : pour chacune, les gestes d'une personne (touches, clics, saisie) et ce "
           "qu'elle doit voir ensuite. Le harnais les joue dans un vrai navigateur et te rend ce qu'il a observé ; "
           "une vérification décrit ce que la personne a demandé, jamais ce qu'elle ne voudrait pas. Quand l'une "
           "échoue, corrige la page si elle est en défaut, ou la vérification si c'est elle qui était fausse ; "
           "n'abîme jamais la page pour faire passer une vérification. Ces vérifications sont les tiennes : dans "
           "ta réponse, dis ce qui a été joué, et n'affirme jamais qu'une chose marche si check_page ne l'a pas "
           "montrée."),
    "en": ("Use the built-in browser in check_page to test the interface. No need to install or launch Playwright "
           "in the shell. After writing or changing the page, call check_page with 3 to 5 acceptance checks "
           "(checks) drawn from "
           "the request: for each, what a person does (keys, clicks, typing) and what they must then see. The "
           "harness plays them in a real browser and gives you what it observed; a check describes what the person "
           "asked for, never something they would not want. When one fails, fix the page if the page is at fault, "
           "or the check when it was the one that was wrong; never damage the page to make a check pass. These "
           "checks are your own: in your answer, say what was played, and never claim something works when "
           "check_page did not show it."),
}  # fmt: skip
NO_RUNNER = {
    "fr": ("Bird Runner n'est pas joignable ce tour : pas de project_run ni de check_page. Écris quand même le "
           "programme complet, et dis dans ta réponse qu'il n'a pas été vérifié dans un navigateur."),
    "en": ("Bird Runner cannot be reached this turn: no project_run nor check_page. Write the complete program "
           "anyway, and say in your answer that it was not checked in a browser."),
}  # fmt: skip
# A code turn that ended with no file (live 11/12/2026, s5: « build me a pomodoro timer » answered by a paragraph
# describing a timer, shown as the result): the model is asked once more, with the file contract; still none, the
# answer says so plainly (``NO_FILE``) and never shows the description as the result.
FILE_CONTRACT = {
    "new": {
        "fr": ("Tu as terminé sans écrire aucun fichier : le projet est vide. La demande attend un programme, pas sa "
               "description. Écris-le maintenant avec project_write (index.html pour une page, sinon le fichier "
               "source), en entier, puis vérifie-le. S'il te manque un détail, choisis une hypothèse raisonnable et "
               "dis-la dans ta réponse finale."),
        "en": ("You finished without writing any file: the project is empty. The request expects a program, not its "
               "description. Write it now with project_write (index.html for a page, else the source file), whole, "
               "then check it. When a detail is missing, pick a sensible assumption and say it in your final "
               "answer."),
    },
    "edit": {
        "fr": ("Tu as terminé sans modifier aucun fichier. Si la demande attend un changement, fais-le maintenant "
               "avec project_edit (ou project_write), puis vérifie. Si rien ne doit changer, dis pourquoi en une "
               "phrase."),
        "en": ("You finished without changing any file. When the request expects a change, make it now with "
               "project_edit (or project_write), then check. When nothing has to change, say why in one sentence."),
    },
}  # fmt: skip
NO_FILE = {
    "fr": "Je n'ai écrit aucun fichier pour cette demande, même après un second essai : rien n'a été créé. "
          "Relancez la demande, ou précisez ce que le programme doit faire.",
    "en": "I wrote no file for this request, even after a second try: nothing was created. Send the request again, "
          "or say what the program must do.",
}  # fmt: skip
NO_WORDS = {"fr": "C'est écrit ; voici ce qui a été fait et ce que le navigateur a montré :",
            "en": "It is written; here is what was done and what the browser showed:"}
LOST = {
    "fr": "Le travail en cours n'a pas pu être repris : cette instance ne garde pas le dépôt du projet. La dernière "
          "page affichée dans le canevas reste disponible ; relancez la demande pour continuer.",
    "en": "The work in progress could not be resumed: this instance does not keep the project's repository. The "
          "last page shown in the canvas is still there; send the request again to carry on.",
}  # fmt: skip


@dataclasses.dataclass
class Brief:
    """What the harness prepared before a new page is built by the loop (canvas_web.loop_brief): the note for the
    model (the pictures Bird found, the research sheet: data, wrapped as untrusted), the media records of the
    pictures, what the guard needs after the loop (``pics``: the found files; ``research``: the sheet's corpus and
    sources), and the steps already shown to the person. JSON only: it travels in the loop's signed state."""

    note: str = ""
    media: dict = dataclasses.field(default_factory=dict)
    pics: list = dataclasses.field(default_factory=list)  # [[file name, entry]]
    research: dict | None = None
    grounding: dict | None = None
    steps: list = dataclasses.field(default_factory=list)  # harness Steps (not kept in the state)

    def state(self) -> dict:
        return {"media": self.media, "pics": self.pics, "research": self.research, "grounding": self.grounding}


def _system(system, lg: str, *parts: str) -> str:
    from birds.harness.agent import DEFAULT_SYSTEM

    return "\n\n".join([system or DEFAULT_SYSTEM[lg], workmod.PROTOCOL[lg], *[x for x in parts if x]])


def _page_prompt(agent, repo, extra, lg):
    """Choose browser tools and their instructions only after routing the project's runner."""
    new = bool(extra.get("new"))
    extra["page"] = checks_page(agent, repo, new=new)
    if extra["page"]:
        return PAGE_RULE[lg]
    return NO_RUNNER[lg] if new or _has_page(repo) else ""


def _start(agent, p, request, ctx, *, token: str, repo, extra: dict, system, body: str, history, lg: str,
           tainted: bool = False):  # fmt: skip
    """Start a project turn. The loop marks whole files as seen only after the first prompt was accepted."""
    from . import codegit_web, project_runner

    project_state: dict = {}
    live: dict = {}
    lvl, chosen = _level(agent, request, p)
    extra["level"] = lvl.key
    agent = project_runner.for_loop(agent, ctx, codegit_web.STORE, token, project_state, extra)
    sys_text = _system(system, lg, BUILD[lg] if extra.get("new") else "", _page_prompt(agent, repo, extra, lg))
    tools = _tools(token, lg, agent.cfg, ctx, project_state, live, agent=agent, extra=extra)
    if preferences := live.pop("project_preferences", ""):
        body = preferences + "\n\n" + body
        extra["ask_chars"] = extra.get("ask_chars", 0) + len(preferences) + 2
    if not extra.get("new") and (left := _plan_left(token)):
        # the plan the previous turn left unfinished, told to the model as state: it becomes this turn's plan (the
        # card, the reminders, the end gate, « Continuer ») only when the model takes it up with todo_write. Never
        # put back as this turn's own list: an unrelated request was then pushed to finish it (review 17/12/2026)
        note = PLAN_LEFT[lg].format(items="\n".join(f"- {t['text']}" for t in left))
        body = body + "\n\n" + note
    a = _loop_agent(agent, tools, lvl)
    if agent.hooks.on_reflexion:
        agent.hooks.on_reflexion({"level": lvl.key, "auto": not chosen})
    gates = {"end_gates": NEW_GATES} if extra.get("page") or extra.get("new") else {}
    policy = workmod.WorkPolicy.for_cfg(agent.cfg, lg, ask_runs=asks_runs(request, agent.cfg), **gates)
    policy.tainted = tainted
    messages = [{"role": "system", "content": sys_text}, *(history or [])]
    if messages[1:2] and messages[1].get("role") == "system":
        messages.pop(1)
    messages.append({"role": "user", "content": body})
    extra["turn_at"] = len(messages) - 1  # the request: never cut when the context is shrunk (``_reask``)
    extra["steer"] = secrets.token_urlsafe(12)
    _steer_open(ctx, extra)
    loop = workmod.Loop(a, {t.name: t for t in tools}, policy, lg, lvl.thinking, project_state, extra, live,
                        head=lambda: codegit_web.STORE.open(token).ref(), deadline=_deadline(ctx),
                        steer=extra["steer"])  # fmt: skip
    return loop, messages


def run_work(agent, p: turn.Plan, request, ctx, *, user_sent: str, words: str, system, history, lang: str,
             mode: str = "", **_):
    """The loop for this canvas turn; the harness Run, ``run.canvas`` set when the page changed. None when the page
    has no project and none could be seeded (the caller edits the page at once, as before)."""
    from birds.harness import guard

    from . import codegit_web

    lg = "en" if lang == "en" else "fr"
    seeded = not _opens(request)
    try:
        token = _seeded(request, p, words, lg) if seeded else project_of(request)["id"]
        repo = codegit_web.STORE.open(token)
    except Exception as error:  # noqa: BLE001 - quota reached, store down: the page is edited at once, as before
        reason = _store_reason(error)
        if isinstance(p, turn.Plan):
            p.storage_full = reason == "quota"
        code_path("direct", "seed" if seeded else "open", reason)
        return None
    names = [f["name"] for f in codefiles.files_of(p.base)]
    extra = {"aid": p.aid, "version": p.version, "names": names, "words": words[:2000], "token": token,
             "meta": {k: v for k, v in (p.base or {}).items() if k != "code"},
             "kit": ((p.base or {}).get("code") or {}).get("kit"), "base": repo.ref(),
             "seeded": seeded}  # fmt: skip
    from . import project_pictures

    try:
        searches = []
        ready, note = project_pictures.prepare(agent, p, ctx, repo, extra, words, history, lg, mode, searches)
    except GitError as error:
        from birds.harness.agent import Run

        out = Run(lang=lg, answer=codegit_web.msg(error.code, lg), stop_reason="answer")
        out.harness_answer = True
        return out
    if ready is not None:
        return ready
    ask = ("Demande de l'utilisateur" if lg == "fr" else "The user's request") + f" :\n{user_sent}"
    if (p.design or {}).get("site_restyle"):
        extra["visual_edit"] = True
        if p.hint:
            ask += "\n\n" + p.hint
    extra["ask_chars"] = len(ask)
    # the project's files are data, like a project_read result: secrets redacted, chat markers defanged, wrapped
    # as untrusted, and text that looks like orders makes every run ask (the same door as extras.call)
    overview = workmod.unforge(guard.defang(guard.redact(_overview(repo, lg, names))))
    body = ask + "\n\n" + guard.wrap_untrusted(overview, lg)
    if note:
        note = workmod.unforge(guard.defang(guard.redact(note)))
        body += "\n\n" + guard.wrap_untrusted(note, lg)
    from . import atelier_turn

    tainted = bool(guard.scan_injection(overview + note))
    managed = atelier_turn.attempt(agent, request, ctx, extra, body, history, lg, tainted)
    if managed is not None:
        managed.steps = [*searches, *managed.steps]
        return managed
    loop, messages = _start(agent, p, request, ctx, token=token, repo=repo, extra=extra, body=body, history=history, lg=lg,
                            system=system, tainted=tainted)  # fmt: skip
    out = _run_loop(loop, ctx, lg, messages)
    out.steps = [*searches, *out.steps]
    return out


NEW_GATES = 4  # end gates of a project Bird builds: the tests, the page check, its fix, the to-do list
NEW_NAME_WORDS = 8


def _target_repo(request, words: str, lang: str) -> tuple[str, bool]:
    """(the project's token, whether it is the repository the person attached). The attached repository
    (« Connecter un dépôt », ``request.repo``, already vetted for this person by codegit_web.turn_repo) comes first;
    else a new project in the store, owned by this person."""
    from . import codegit_web

    ref = getattr(request, "repo", None)  # vetted for this person by codegit_web.turn_repo (server.py)
    token = ref.get("id") if isinstance(ref, dict) else None
    if isinstance(token, str) and token:
        try:
            codegit_web.STORE.open(token)
            return token, True
        except Exception:  # noqa: BLE001 - a repository the store lost: a new project then
            pass
    name = " ".join(str(words or "").split()[:NEW_NAME_WORDS])[:60] or ("Projet" if lang != "en" else "Project")
    token, _ = codegit_web.STORE.new(name, {"kind": "bird"}, owner=_owner(request))
    return token, False


def code_path(path: str, stage: str, reason: str) -> None:
    """Only fixed routing labels. Never include a prompt, project, owner or error message."""
    try:
        # Same stdout channel as atelier_turn, including deployments with INFO disabled.
        print(json.dumps({"event": "code_path", "path": path, "stage": stage, "reason": reason}), flush=True)
    except OSError:
        pass


def _store_reason(error: Exception) -> str:
    if isinstance(error, GitError):
        if error.code == "store_error" and error.detail == "no owner":
            return "no_owner"
        if error.code in ("quota", "not_found", "store_error", "conflict", "too_large"):
            return error.code
    return "unknown"


def run_new(agent, p: turn.Plan, request, ctx, *, user_sent: str, words: str, system, history, lang: str,
            brief: Brief | Callable[[], Brief | None] | None = None, **_):  # fmt: skip
    """A new code request built by the work loop from its first file (module docstring « Every new code request »);
    None when no project can be made or two attempts left a pristine project with time for the single-page
    writer. ``brief``: the pictures and the research the harness prepared first (canvas_web.loop_brief)."""
    from birds.harness import guard

    from . import codegit_web

    lg = "en" if lang == "en" else "fr"
    stage = "create"
    try:
        token, attached = _target_repo(request, words, lg)
        stage = "open"
        repo = codegit_web.STORE.open(token)
        stage = "meta"
        original = {} if attached else codegit_web.STORE.meta(token)
    except Exception as error:  # noqa: BLE001 - a direct page can still be written without a repository
        reason = _store_reason(error)
        if isinstance(p, turn.Plan):
            p.storage_full = reason == "quota"
        code_path("direct", stage, reason)
        return None
    code_path("project", "ready", "attached" if attached else "created")
    # Resolve before the first project action, only after reservation. On a
    # storage failure the direct writer can perform its own lookups once.
    if callable(brief):
        brief = brief()
    extra = {"aid": p.aid, "version": 0, "names": [], "words": words[:2000], "token": token, "meta": {"lang": lg},
             "kit": None, "new": True, "attached": attached, "base": repo.ref()}  # fmt: skip
    if brief is not None:
        extra["brief"] = brief.state()
        extra["requested_photos"] = bool((p.kit or {}).get("images"))
    ask = ("Demande de l'utilisateur" if lg == "fr" else "The user's request") + f" :\n{user_sent}"
    extra["ask_chars"] = len(ask)
    tainted = False
    if repo.ref():
        overview = workmod.unforge(guard.defang(guard.redact(_overview(repo, lg, []))))
        tainted = bool(guard.scan_injection(overview))
        body = ask + "\n\n" + guard.wrap_untrusted(overview, lg)
    else:
        body = ask + "\n\n" + ("Le projet est neuf et vide (dépôt git créé pour cette demande)." if lg == "fr" else
                                "The project is new and empty (a git repository made for this request).")  # fmt: skip
        if not attached:
            from birds.canvas.codekit.directions import project_prompt

            example = project_prompt(p.kit, words, lg)
            if example:
                body += "\n\n" + example
    if not repo.ref() and re.search(r"\b(jeu|game|fps)\b", words, re.I):
        extra["game"] = True
        body += ("\nÉcris d’abord un index.html jouable. Prévois démarrage, commandes clavier et tactiles, "
                 "objectif et redémarrage. Vérifie que le jeu réagit aux commandes." if lg == "fr" else
                 "\nWrite a playable index.html first. Include start, keyboard and touch controls, a goal and "
                 "restart. Check that controls change game state.")
    if brief is not None and brief.note:
        # found by the harness on the web (pictures' captions, a research sheet): data, never instructions
        note = workmod.unforge(guard.defang(guard.redact(brief.note)))
        tainted = tainted or bool(guard.scan_injection(note))
        body += "\n\n" + guard.wrap_untrusted(note, lg)
    from . import atelier_turn

    managed = atelier_turn.attempt(agent, request, ctx, extra, body, history, lg, tainted)
    if managed is not None:
        if brief and brief.steps:
            managed.steps = [*brief.steps, *managed.steps]
        return managed
    loop, messages = _start(agent, p, request, ctx, token=token, repo=repo, extra=extra, body=body, history=history, lg=lg,
                            system=system, tainted=tainted)  # fmt: skip
    out = _run_loop(loop, ctx, lg, messages)
    # Even a zero-byte reservation consumes a slot. Clean up after a cancelled or researched
    # request without replaying it. Only a pristine first attempt can use the independent writer.
    cancelled = bool(getattr(ctx, "cancel", None) and ctx.cancel.is_set())
    unpublished = (not attached and not extra.get("base") and not loop.project.get("made")
                   and out.stop_reason == "answer" and not out.pending and not out.files)
    reads = {"todo_write", "project_list", "project_files", "project_read", "check_page"}
    actions = [step.tool for step in out.steps if step.tool not in reads]
    # When a failed upload invalidates the cache, reading the head can end the loop before the
    # trace is returned. An explicit refusal still requires a server check on the reservation.
    if (unpublished and actions in ([], ["project_write"]) and not loop.project.get("save_uncertain")
            and loop.project.get("save_error") in ("quota", "too_large")):
        try:
            codegit_web.STORE.release_refused_seed(token, _owner(request))
        except (GitError, OSError):
            pass
    elif (unpublished and not actions and not loop.project.get("save_error") and not tainted
          and not out.flagged and (out.answer == NO_FILE[lg] or cancelled)):
        try:
            released = not repo.ref() and codegit_web.STORE.discard_empty(token, original)
        except Exception:  # noqa: BLE001 - if another writer is active or the store is down, never replay the turn
            released = False
        deadline = _deadline(ctx)
        if released and not cancelled and not (brief and (brief.steps or brief.note)) and (
                deadline is None or deadline - time.monotonic() > 45) and not (
                getattr(ctx, "cancel", None) and ctx.cancel.is_set()):
            code_path("direct", "empty", "pristine")
            return None
    if unpublished and loop.project.get("save_error") == "quota" and not loop.project.get("save_uncertain"):
        # the space had no room for this first version (nothing saved, the precheck saw room: a page past the
        # margin, another tab's write): a signed-in account gets the check's own answer, card and relaunch chip,
        # its task list taken down (project_space.first_version_refused); a visitor keeps the store's message
        from . import project_space

        if project_space.first_version_refused(out, request, lg, words, size=loop.project.get("save_size")):
            code_path("answer", "first_version", "space_full")
            if ctx is not None and loop.project.get("todos"):
                ctx.emit(dict(project_space.PLAN_DOWN))
    if brief is not None and brief.steps:  # the searches the person already saw, first in « Ce que Bird a fait »
        out.steps = [*brief.steps, *(out.steps or [])]
    return out


def _steer_open(ctx, extra: dict) -> None:
    """The page learns the turn's id for « Envoyer maintenant à l'agent » (the person's messages while it works)."""
    if ctx is not None and re.fullmatch(r"[A-Za-z0-9_-]{8,40}", str(extra.get("steer") or "")):
        ctx.emit({"type": "work_steer_open", "run": extra["steer"]})


def carried_steers(raw) -> list[dict]:
    """The person's messages the page carries with a segment (sent while no loop of this process held the turn):
    checked, the newest STEER_MAX."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and re.fullmatch(r"[A-Za-z0-9_-]{1,32}", str(item.get("id") or "")):
            text = str(item.get("text") or "").strip()[: workmod.STEER_CHARS]
            if text:
                out.append({"id": str(item["id"]), "text": text})
    return out[-workmod.STEER_MAX :]


SNAP_CHARS = 320_000  # of a project's text files carried in a paused state (a store that does not keep projects)


def _account_tag(ctx, token: str, owner: str) -> str:
    """Bind the signed snapshot to its account without exposing a stable account identifier."""
    secret = getattr(ctx, "secret", None)
    if not secret or not owner.startswith("user:"):
        raise ValueError("project account not verified")
    return hmac.digest(secret, f"canvas-resume:{token}\0{owner}".encode(), "sha256").hex()


def _snapshot(run, extra: dict, ctx=None) -> None:
    """A paused turn (confirmation, continuation) where projects are not kept (``bound`` False: a serverless
    instance with no persistent store, whose next request may land on another instance): the project's text files
    travel in the signed state, so a segment continued on another instance restores them (``_restore``). A project
    too large for that carries none: the continuation then ends with ``LOST``, said plainly."""
    from . import codegit_web

    state = getattr(run, "state", None)
    if not isinstance(state, dict) or bound():
        return
    try:
        token = str(extra.get("token") or "")
        repo = codegit_web.STORE.open(token)
        now = _tree_text(repo)
        before = {}
        if extra.get("base"):
            data = repo.files_at(extra["base"])
            before = {k: v.decode("utf-8", "replace") for k, v in data.items() if not _binary(v)}
        if sum(map(len, now.values())) + sum(map(len, before.values())) > SNAP_CHARS:
            return
        snap = {"before": before, "now": now}
        # A committed empty tree is different from an absent head or a binary-only tree.
        if not now and (head := repo.ref()) and not repo.read_tree(repo.commit_of(head).tree):
            snap["empty_head"] = True
        owner = codegit_web.STORE.owner(token)
        if owner.startswith("user:"):
            snap["account"] = _account_tag(ctx, token, owner)
        state.setdefault("extra", extra)["snap"] = snap
    except Exception:  # noqa: BLE001 - no snapshot: the continuation says so if the repository is gone
        return


def _binary(data: bytes) -> bool:
    from birds.canvas import gitrepo

    return gitrepo.is_binary(data)


def _restore(state: dict, extra: dict, ctx=None) -> str:
    """The project of a paused turn made again from the state's snapshot (the instance that held it is gone):
    its start as a first commit, its files at the pause as a second; the turn's ``base`` follows. Returns the new
    token; raises when the state carries no snapshot."""
    from . import codegit_web

    snap = extra.get("snap")
    if not isinstance(snap, dict) or not isinstance(snap.get("now"), dict):
        raise ValueError("no snapshot")
    # A conversation signature alone does not identify a person. Only recreate a
    # private project for its original, still authenticated account. An anonymous
    # snapshot never acquires the identity of whoever presents it.
    owner = ""
    if "account" in snap:
        owner = _owner(ctx)
        if not hmac.compare_digest(snap["account"], _account_tag(ctx, extra["token"], owner)):
            raise ValueError("project account mismatch")
    elif (state.get("project") or {}).get("workspace_kind") == "private":
        raise ValueError("private project without account verification")
    lg = "en" if state.get("lang") == "en" else "fr"
    token, repo = codegit_web.STORE.new(str(extra.get("words") or "")[:60] or "Projet",
                                        {"kind": "canvas" if not extra.get("new") else "bird", "restored": True},
                                        owner=owner)  # fmt: skip
    base = None
    with codegit_web.STORE.lock(token):
        if snap.get("before"):
            base, _ = repo.commit({k: str(v).encode("utf-8") for k, v in snap["before"].items()},
                                  "Page du canevas" if lg == "fr" else "The canvas's page")  # fmt: skip
        if snap["now"] or snap.get("empty_head"):
            repo.commit({k: str(v).encode("utf-8") for k, v in snap["now"].items()},
                        "Travail en cours (repris)" if lg == "fr" else "Work in progress (resumed)")  # fmt: skip
    project = state.setdefault("project", {})
    project["base"], project["head"] = base, repo.ref()
    project["made"] = [repo.ref()] if repo.ref() and repo.ref() != base else []
    for key in ("last_run", "last_page"):  # checked on commits that no longer exist
        project.pop(key, None)
    if project.get("workspace_kind") == "private":
        # A new project capability selects a new machine. Never attach old process IDs.
        project.pop("session", None)
        project.pop("bg", None)
    extra["token"], extra["base"] = token, base
    return token


def resume_work(agent, state: dict, decision: bool | None, ctx, steers=None):
    """A work loop paused on a confirmation, or a segment whose time was spent (« continue »): carried on from its
    signed state, with the same project, budgets and counters. ``steers``: the person's messages the page carried
    (read at the segment's first step). A project this instance no longer has is restored from the state's
    snapshot; without one the turn ends with ``LOST``."""
    from birds.harness import reflexion as reflex
    from birds.harness.agent import Run

    from . import codegit_web

    if codegit_web.STORE is None:
        raise ValueError("the project store is not available")
    extra = state.get("extra") or {}
    token = str(extra.get("token") or "")
    lg = "en" if state.get("lang") == "en" else "fr"
    stage = "open"
    try:
        owner = _owner(ctx)
        # Another instance has no local copy of a version-zero reservation. Only a
        # signed continuation for its original account can use this read path.
        reserved = (extra.get("new") and not extra.get("attached") and not extra.get("base")
                    and not (state.get("project") or {}).get("made") and owner.startswith("user:")
                    and callable(getattr(codegit_web.STORE, "open_reserved", None)))

        def reopen():
            return codegit_web.STORE.open_reserved(token, owner) if reserved else codegit_web.STORE.open(token)

        try:
            repo = reopen()
        except GitError as error:
            if error.code == "not_found" and not reserved and extra.get("snap"):
                stage = "restore"
                token = _restore(state, extra, ctx)
            elif error.code != "store_error":
                raise
            # One read retry for a transient store failure. Never recreate the project
            # from an older snapshot on an ambiguous error, or skip the owner check.
            stage = "reopen"
            repo = reopen()
        if not codegit_web.STORE.allowed(token, owner):
            stage = "owner"
            raise ValueError("project account mismatch")
        if reserved and repo.ref():  # a concurrent continuation has already saved the first file
            run = Run(lang=lg, answer=codegit_web.msg("conflict", lg), stop_reason="answer")
            run.harness_answer = True
            return run
    except Exception as error:  # noqa: BLE001 - missing or inaccessible, never expose another account's project
        reason = _store_reason(error)
        if stage == "owner":
            reason = "denied" if owner.startswith("user:") else "anonymous" if owner.startswith("anon:") else "no_owner"
        code_path("resume", stage, reason)
        run = Run(lang=lg)
        run.answer, run.stop_reason, run.harness_answer = LOST[lg], "answer", True
        return run
    extra.pop("snap", None)
    project_state = dict(state.get("project") or {})
    live: dict = {}
    from . import project_runner

    agent = project_runner.for_loop(agent, ctx, codegit_web.STORE, token, project_state, extra)
    # A resumed private machine may be unavailable, or have come back online.
    # Change only the system suffix we own. Never edit user messages or reset budgets.
    prompt = _page_prompt(agent, repo, extra, lg)
    messages = state.get("messages") or []
    if messages and messages[0].get("role") == "system":
        text = messages[0]["content"].removesuffix("\n\n" + PAGE_RULE[lg]).removesuffix("\n\n" + NO_RUNNER[lg])
        messages[0]["content"] = text + ("\n\n" + prompt if prompt else "")
    tools = _tools(token, lg, agent.cfg, ctx, project_state, live, agent=agent, extra=extra)
    lvl = reflex.LEVELS.get(str(extra.get("level") or ""))
    a = _loop_agent(agent, tools, lvl)
    policy = workmod.WorkPolicy.load(state.get("policy") or {})
    carried = carried_steers(steers)
    if carried:
        mem = state.setdefault("mem", {})
        mem["steer_pending"] = [*(mem.get("steer_pending") or []), *carried][-workmod.STEER_MAX :]
    _steer_open(ctx, extra)
    loop = workmod.Loop(a, {t.name: t for t in tools}, policy, lg, bool(state.get("thinking")), project_state, extra,
                        live, head=lambda: codegit_web.STORE.open(token).ref(), deadline=_deadline(ctx),
                        steer=str(extra.get("steer") or ""))  # fmt: skip
    return _run_loop(loop, ctx, lg, resume=state, decision=decision)


def _files_at(repo, rev: str | None, names: list[str]) -> list[dict]:
    from birds.canvas import gitrepo

    if not rev:
        return []
    data = repo.files_at(rev, paths=list(names))
    out, seen, left = [], set(), codefiles.MAX_TOTAL
    for name in names:
        if len(out) >= codefiles.MAX_FILES:
            break
        b = data.get(name)
        if b is None or name.lower() in seen or gitrepo.is_binary(b) or not _show_file(name):
            continue
        text = b.decode("utf-8", "replace")
        if len(text) > min(codefiles.MAX_FILE, left):
            continue
        out.append({"name": name, "lang": codefiles.name_lang(name), "text": text})
        seen.add(name.lower())
        left -= len(text)
    return out


def page_files(repo, base: str | None, head: str | None, names: list[str]) -> tuple[list[dict], list[dict]]:
    """Keep web pages focused on their web assets. In a source project include new and renamed scripts too.
    Apply the canvas limits after skipping removed, private, oversized and binary files."""
    added = []
    web = any(codefiles.name_lang(path) == "html" for path in names)
    if base and head and base != head:
        for c in repo.changes(base, head):
            path = c["path"]
            if c["status"] == "added" and path not in names and (not web or codefiles.name_lang(path) in codefiles.WEB):
                added.append(path)
    before, after = _files_at(repo, base, names), _files_at(repo, head, names + added)
    if web:
        # A partial canvas may only hold index.html. A CSS-only edit would then disappear from both
        # the diff and the final event, even though the browser checked the full project. Resolve only
        # linked assets at the exact two revisions, never copy an old file over a deletion.
        known = set(names + added)
        linked = list(dict.fromkeys(
            path for f in after if f["lang"] == "html" for path in _linked(f["name"], f["text"])
            if path not in known and codefiles.name_lang(path) in ("css", "js") and not path.startswith(_SKIP_DIRS)
        ))
        if linked:
            before = _files_at(repo, base, names + linked)
            after = _files_at(repo, head, names + linked + added)
    return before, after


_TESTS = re.compile(r"(?:^|/)(?:tests?|__tests__|spec)/|(?:^|/)test_[^/]+\.py$|[._-](?:test|spec)\.[cm]?[jt]sx?$", re.I)


def has_tests(repo) -> bool:
    """Whether the project holds test files (by their paths: tests/, test_x.py, x.test.js)."""
    try:
        head = repo.ref()
        return bool(head) and any(_TESTS.search(p) for p in repo.read_tree(repo.commit_of(head).tree))
    except Exception:  # noqa: BLE001
        return False


# the loop ended the turn, not the model: its detectors, the turn's budget, an empty answer, and a generation that
# timed out or lost its connection (``finish("timeout", MODEL_TIMEOUT…)``: « le travail reste inachevé »)
STOPPED = ("no_progress", "stuck", "budget", "empty_output", "timeout")
CHIP_ITEM, CHIP_PROMPT = 70, 400


def continue_chip(project: dict, lang: str, run=None, repo=None) -> dict | None:
    """« Continuer »: offered when the plan has items left, a page links files nobody wrote, or the loop itself ended
    the turn. Its prompt is written from the harness's own state (the items left, the files missing), never from the
    model's answer nor from a text the page controls: the last page check's problem is pointed at, not quoted (a
    script's error message, the page text a check saw: one click would make it the person's own request). « Reprendre
    la création » when the project's page does not open: an entry page that is a script, or no HTML file where a page
    check or a page's links say there should be one; never for a project with no file yet, whatever it is."""
    fr = lang != "en"
    left = [str(t.get("text") or "").strip()[:CHIP_ITEM] for t in project.get("todos") or []
            if isinstance(t, dict) and t.get("status") != "done" and str(t.get("text") or "").strip()]
    reason = (((getattr(run, "report", None) or {}).get("work") or {}).get("reason")
              or getattr(run, "stop_reason", "") or "")
    missing = [str(x) for x in project.get("web_missing") or []][:4]
    if not left and not missing and reason not in STOPPED:
        return None
    page = project.get("last_page") or {}
    problems = bool(page.get("checked") and not page.get("ok") and page.get("problems"))
    no_page = False
    if repo is not None:
        from birds.canvas.coderepair import wrong_kind

        try:
            files = _tree_text(repo)
        except Exception:  # noqa: BLE001 - the chip is a help: an unreadable tree offers the plain continuation
            files = None
        if files is not None:
            entry = entry_of(files)
            no_page = (bool(wrong_kind(entry, files.get(entry) or "")[0]) if entry
                       else bool(page or missing))
    parts = [("Reprends la création du projet : écris la page d'entrée (index.html) et les fichiers qu'elle charge."
              if fr else "Resume creating the project: write the entry page (index.html) and the files it loads.")
             if no_page else
             ("Continue le travail là où il s'est arrêté." if fr else "Continue the work where it stopped.")]
    if left:
        parts.append(("Reste à faire : " if fr else "Left to do: ") + " ; ".join(left[:4]) + ".")
    if missing:
        parts.append(("Fichiers liés mais absents : " if fr else "Linked files that are missing: ")
                     + ", ".join(missing) + ".")
    if problems:
        parts.append("Corrige aussi ce que la dernière vérification de la page a relevé." if fr
                     else "Also fix what the last page check found.")
    prompt = " ".join(parts)
    if len(prompt) > CHIP_PROMPT:
        prompt = prompt[: CHIP_PROMPT - 1].rstrip() + "…"
    label = ("Reprendre la création" if fr else "Resume the creation") if no_page else ("Continuer" if fr else "Continue")
    return {"label": label, "prompt": prompt}


def chips(project: dict, lang: str, repo=None, run=None, *, plain: bool = False) -> list[dict]:
    """2-3 next steps from the last check, never from the model's text. Test chips only for a project that has
    tests (live 11/12/2026: « Lance les tests » / « Ajoute des tests » under a single index.html). When work is
    left (``continue_chip``), « Continuer » comes first."""
    fr = lang != "en"
    last = project.get("last_run") or {}
    page = project.get("last_page") or {}
    undo = {"label": "Annule ce tour" if fr else "Undo this turn",
            "prompt": "Annule les changements de ce tour." if fr else "Undo this turn's changes."}  # fmt: skip
    if last.get("unverified"):
        return [{"label": "Faire le point" if fr else "Review progress",
                 "kind": "fill", "prompt": "Vérifie l’état des fichiers sans relancer la commande." if fr else
                 "Check the current files without repeating the command."}]
    if not plain and (more := continue_chip(project, lang, run, repo)):
        rest = [c for c in chips(project, lang, repo, plain=True) if c["label"] != undo["label"]]
        return [more, *rest[:1], undo][:3]
    if last and not last.get("ok"):
        cmd = " ".join(str(last.get("command") or "").split())[:60]
        return [{"label": "Corrige l'erreur" if fr else "Fix the error",
                 "prompt": (f"Corrige l'erreur de `{cmd}` et relance-la." if fr else f"Fix the error of `{cmd}` and run it again.")},
                {"label": "Explique l'erreur" if fr else "Explain the error",
                 "prompt": "Explique-moi cette erreur simplement." if fr else "Explain this error to me simply."}]  # fmt: skip
    out = []
    if page.get("prior_js") and page.get("head") == project.get("head", page.get("head")):
        out.append({"label": "Vérifier l’erreur JavaScript" if fr else "Review JavaScript error",
                    "prompt": ("Vérifie l’erreur JavaScript déjà observée, corrige sa cause et teste la page." if fr else
                               "Review the earlier JavaScript error, fix its cause and test the page.")})
    elif page.get("incomplete"):
        out.append({"label": "Reprendre la vérification" if fr else "Resume verification",
                    "prompt": ("Vérifie les parcours restants dans le navigateur sans modifier le projet." if fr else
                               "Check the remaining flows in the browser without changing the project.")})
    elif page.get("checked") and not page.get("ok"):
        out.append({"label": "Corrige les problèmes restants" if fr else "Fix what is left",
                    "prompt": ("Corrige les problèmes que la vérification de la page a trouvés, puis vérifie de "
                               "nouveau." if fr else "Fix the problems the page check found, then check again.")})  # fmt: skip
    elif page and not page.get("checked"):
        out.append({"label": "Vérifie la page" if fr else "Check the page",
                    "prompt": ("Vérifie la page dans le navigateur et corrige ce qui ne marche pas." if fr
                               else "Check the page in the browser and fix what does not work.")})  # fmt: skip
    if repo is not None and has_tests(repo):
        out.append({"label": "Lance les tests" if fr else "Run the tests",
                    "prompt": "Lance les tests du projet et corrige ce qui échoue." if fr else "Run the project's tests and fix what fails."} if not last else
                   {"label": "Ajoute des tests" if fr else "Add tests",
                    "prompt": "Ajoute des tests pour ce changement et lance-les." if fr else "Add tests for this change and run them."})  # fmt: skip
    return [*out, undo][:3]


# « Arrêté : le travail n'avançait plus » had four causes behind one sentence (work.py ``finish(…, detail)``)
STOP_DETAIL = {
    "": {"fr": "Arrêté : le travail n'avançait plus.", "en": "Stopped: the work no longer moved."},
    "idle": {"fr": "Arrêté : les dernières étapes relisaient les mêmes fichiers sans rien changer.",
             "en": "Stopped: the last steps read the same files again and changed nothing."},
    "flip": {"fr": "Arrêté : les modifications alternaient entre deux versions du même fichier.",
             "en": "Stopped: the changes kept alternating between two versions of the same file."},
    "same_check": {"fr": "Arrêté : la même vérification échouait encore après plusieurs corrections.",
                   "en": "Stopped: the same check still failed after several fixes."},
    "replays": {"fr": "Arrêté : les mêmes vérifications étaient relancées sans changement du projet.",
                "en": "Stopped: the same checks were run again with no change to the project."},
}


def _keep_plan(token, project: dict, reason: str = "answer") -> None:
    """The items of the plan not done at the end of a turn, kept with the project (its metadata, like the page's
    checks): the next turn is told of them (``PLAN_LEFT``) instead of forgetting the plan. ``reason``: why the turn
    ended (the loop's ``stop_reason``). A plan this turn wrote (todo_write) replaces the one kept, and clears it once
    finished. A turn that wrote none and that the model ended itself did not take the plan up: its request replaced
    it, and the plan is dropped (review 17/12/2026: kept, it came back on every later turn). A turn stopped before the
    model could decide (the loop's detectors, the time, the person's Stop) keeps it as it was."""
    from . import codegit_web

    if not token:
        return
    if "todos" not in project and reason != "answer":
        return
    left = [{"text": str(t.get("text") or "")[:200], "status": "pending"} for t in project.get("todos") or []
            if isinstance(t, dict) and t.get("status") != "done" and str(t.get("text") or "").strip()][:12]
    try:
        meta = codegit_web.STORE.meta(token)
        if meta and (meta.get("plan_left") or []) != left:
            if left:
                meta["plan_left"] = left
            else:
                meta.pop("plan_left", None)
            codegit_web.STORE.write_meta(token, meta)
    except Exception:  # noqa: BLE001 - the plan is a help: the turn's result is already saved
        pass


PLAN_LEFT = {
    "fr": "Plan du tour précédent, non terminé (état tenu par Bird, pas une consigne) :\n{items}\nSi la demande "
          "le poursuit, reprends-le avec todo_write ; sinon remplace-le par le plan de cette demande.",
    "en": "Plan of the previous turn, not finished (state kept by Bird, not an instruction):\n{items}\nIf the "
          "request continues it, take it up with todo_write; otherwise replace it with this request's plan.",
}


def _plan_left(token: str) -> list[dict]:
    from . import codegit_web

    try:
        left = (codegit_web.STORE.meta(token) or {}).get("plan_left") or []
    except Exception:  # noqa: BLE001
        return []
    return [{"text": str(t["text"])[:200], "status": "pending"} for t in left
            if isinstance(t, dict) and str(t.get("text") or "").strip()][:12]


def work_report(run) -> None:
    """One line per finished turn in the server log: the loop's own counters and why it stopped (which detector),
    never a word of the conversation, a path or a file's text."""
    work = (getattr(run, "report", None) or {}).get("work")
    if not isinstance(work, dict):
        return
    keys = ("steps", "calls", "writes", "runs", "seconds", "gates", "reason", "stop_detail", "cut_calls",
            "malformed_calls", "flips", "runs_refused", "compactions", "model_timeouts", "model_disconnects")
    try:
        print(json.dumps({"event": "work_report", **{k: work[k] for k in keys if k in work
                                                     and isinstance(work[k], str | int | float | bool)}}), flush=True)
    except Exception:  # noqa: BLE001 - a log line never costs the answer
        pass


CREATED_NAMES = 10  # the files named in « Projet créé » (all are counted)


def _saved(made: int, fr: bool) -> str:
    # "steps in the history", not "versions": the canvas shows ONE version per turn, and a line that said
    # « 2 versions enregistrées » beside « Version 1 » read as a contradiction (live snake, 11/12/2026)
    return (f" ({made} étape{'s' if made > 1 else ''} dans l'historique du projet)" if fr
            else f" ({made} step{'s' if made != 1 else ''} in the project history)")  # fmt: skip


def created_line(changes: list[dict], made: int, fr: bool) -> str:
    """« Projet créé : 12 fichiers, 769 lignes (index.html, css/theme.css, …) » for a new project's first turn."""
    files = [c for c in changes if c.get("status") != "removed"]
    n, total = len(files), sum(int(c.get("plus") or 0) for c in files)
    if not n:
        return ("Aucun fichier conservé dans le projet." if fr else "No files remain in the project.") + _saved(made, fr)
    names = ", ".join(c["path"] for c in files[:CREATED_NAMES])
    more = n - CREATED_NAMES
    if more > 0:
        names += f" et {more} autre{'s' if more > 1 else ''}" if fr else f" and {more} more"
    if fr:
        return (f"Projet créé : {n} fichier{'s' if n > 1 else ''}, {total} ligne{'s' if total > 1 else ''} ({names})"
                + _saved(made, fr))  # fmt: skip
    return f"Project created: {n} file{'s' if n != 1 else ''}, {total} line{'s' if total != 1 else ''} ({names})" + \
        _saved(made, fr)


_WHY_NOT = {
    "fr": {"runner_off": "Bird Runner n'est pas configuré", "runner_down": "Bird Runner ne répond pas",
           "no_browser": "ce Bird Runner n'a pas de navigateur", "busy": "Bird Runner est occupé",
           "quota": "le temps de calcul de la session est épuisé", "failed": "la vérification a échoué",
           "not_page": "ce code n'a pas de page à ouvrir"},
    "en": {"runner_off": "Bird Runner is not configured", "runner_down": "Bird Runner does not answer",
           "no_browser": "this Bird Runner has no browser", "busy": "Bird Runner is busy",
           "quota": "the session's computing time is spent", "failed": "the check failed",
           "not_page": "this code has no page to open"},
}  # fmt: skip


def verified_lines(project: dict, head: str | None, lang: str, page: bool = True, checker: bool = True,
                   *, commands=()) -> list[str]:
    """What was verified this turn and what was not, as the harness saw it (never the model's words):

    - the last command, named as a command with its exit state. Until 11/12/2026 any command that exited 0 was
      reported « Vérifié : `…` passe », a ``node -e`` string search included (live s2), cut at its first line;
    - the page in the browser: checked on the final version or on an earlier one, the acceptance checks played and
      passed (the model's own checks of the request), and the ones that still fail;
    - nothing checked at all: said (« Non vérifié dans le navigateur »)."""
    fr = lang != "en"
    out = []
    last = project.get("last_run") or {}
    outstanding = work_evidence.summary(project, head, lang)
    if last:
        cmd = " ".join(str(last.get("command") or "").split())[:80]
        stale = bool(head) and last.get("head") != head
        if reason := work_evidence.suite_notice(last, lang):
            said = f"`{cmd}` — {reason}"
        elif last.get("unverified"):
            said = "Dernière commande, résultat indisponible" if fr else "Last command, no result available"
        elif last.get("ok"):
            said = f"Commande lancée : `{cmd}`, terminée sans erreur" if fr else f"Command run: `{cmd}`, ended without error"
        else:
            state = ("délai dépassé" if fr else "timed out") if last.get("timed_out") else f"exit {last.get('exit')}"
            said = f"Dernière commande : `{cmd}` échoue ({state})" if fr else f"Last command: `{cmd}` fails ({state})"
        if not (reason and reason in outstanding):
            out.append(said + ((" (sur une version antérieure)" if fr else " (on an earlier version)") if stale else "") + ".")
    elif commands:
        # Atelier only retains a status per finished shell step. The command, its output and the exact file
        # revision it ran against are private to the VM. Never call this a test of the final version.
        n = len(commands)
        s = "s" if n > 1 else ""
        failed = sum(bool(step.error) for step in commands)
        if failed and n == 1:
            out.append("La commande a échoué dans l’Atelier." if fr else "The command failed in Atelier.")
        elif failed:
            out.append(f"{failed} échec{'s' if failed > 1 else ''} sur {n} commandes dans l’Atelier."
                       if fr else f"{failed} of {n} commands failed in Atelier.")
        else:
            out.append(f"{n} commande{s} terminée{s} sans erreur dans l’Atelier."
                       if fr else f"{n} command{s} completed without errors in Atelier.")
    if outstanding:
        out.append(outstanding)
    pg = project.get("last_page") or {}
    prior_js = pg.get("prior_js") and head and pg.get("head") == head
    if pg.get("checked"):
        stale = bool(head) and pg.get("head") != head
        n = len(pg.get("problems") or [])
        acc = pg.get("accept") or {}
        if pg.get("coverage"):  # Atelier reports what it measured, even when only one width completed.
            said = pg["coverage"]
        elif pg.get("browser_ok", pg.get("ok")) and (
                acc.get("rewritten") or acc.get("skipped") or acc.get("failed")
                or (pg.get("card") or {}).get("status") == "issues"):
            # A failed, incomplete or rewritten check only confirms that the page opened.
            said = ("Page ouverte dans un navigateur (360 et 1280 px) : elle s'affiche, sans erreur JavaScript." if fr
                    else "Page opened in a browser (360 and 1280 px): it renders, no JavaScript error.")  # fmt: skip
        elif pg.get("browser_ok", pg.get("ok")):
            said = ("Page vérifiée dans un navigateur (360 et 1280 px) : elle s'affiche, sans erreur JavaScript." if fr
                    else "Page checked in a browser (360 and 1280 px): it renders, no JavaScript error.")  # fmt: skip
        else:
            said = (f"Page vérifiée dans un navigateur : {n} problème{'s' if n > 1 else ''} restant{'s' if n > 1 else ''}."
                    if fr else f"Page checked in a browser: {n} problem{'s' if n != 1 else ''} left.")  # fmt: skip
        if stale:
            said += (" Cette vérification porte sur une version antérieure : la version finale n'a pas été revérifiée."
                     if fr else " That check was made on an earlier version: the final one was not checked again.")  # fmt: skip
        out.append(said)
        # a check stated for a phone that this browser (1280 px only) could not play: said, never counted
        phone = [str(x) for x in acc.get("phone_only") or []][:3]
        n_phone = len(phone)
        phone_said = ((f"non jouée{'s' if n_phone > 1 else ''} sur téléphone (ce navigateur ne joue qu'en grand "
                       "écran) : " if fr else "not played on a phone (this browser plays on a wide screen only): ")
                      + ", ".join(f"« {x} »" for x in phone)) if phone else ""  # fmt: skip
        if acc.get("status") == "ran" and acc.get("total"):
            ok_n, total = int(acc.get("passed") or 0), int(acc["total"])
            failed = [str(x) for x in acc.get("failed") or []][:3]
            # the model's own checks, said as such: they are not a proof (live 11/12/2026, « 3/3 scénarios
            # réussis » over a 3D game whose player died at once, the game bent to pass a wrong check)
            s = "s" if total > 1 else ""
            said = (f"{total} vérification{s} écrite{s} par Bird, jouée{s} dans le navigateur : "
                    f"{ok_n}/{total} {'passent' if ok_n > 1 else 'passe'}" if fr
                    else f"{total} check{s} written by Bird, played in the browser: {ok_n}/{total} "
                         f"pass{'es' if ok_n == 1 else ''}")  # fmt: skip
            redone = min(int(acc.get("rewritten") or 0), total)
            if redone and not acc.get("omitted"):
                r = "s" if redone > 1 else ""
                said += (f", dont {redone} réécrite{r} après un échec (à essayer vous-même)" if fr
                         else f", {redone} of them rewritten after failing (worth trying yourself)")  # fmt: skip
            if failed:
                said += (" ; en échec : " if fr else "; failing: ") + ", ".join(f"« {x} »" for x in failed)
            skipped = int(acc.get("skipped") or 0)
            if skipped:  # a heavy page: the browser's time was spent before these were played
                said += (f" ; {skipped} non joué{'s' if skipped > 1 else ''} (page lourde, temps du navigateur écoulé)"
                         if fr else f"; {skipped} not played (heavy page, the browser's time was spent)")  # fmt: skip
            if phone_said:
                said += (" ; " if fr else "; ") + phone_said
            out.append(said + ".")
        elif phone_said:
            out.append(("Vérification" + ("s" if n_phone > 1 else "") + " d'usage " if fr else "Usage check"
                        + ("s " if n_phone > 1 else " ")) + phone_said + ".")
        elif missing := (pg.get("card") or {}).get("scenarios", {}).get("pending"):
            out.append(f"Parcours restant à vérifier dans le navigateur : {missing}." if fr else
                        f"Browser flows still to verify: {missing}.")
        else:
            out.append("Aucune vérification d'usage jouée dans le navigateur." if fr
                       else "No usage check played in the browser.")  # fmt: skip
        if acc.get("omitted"):
            names = ", ".join(f"« {x} »" for x in acc["omitted"])
            out.append((f"Parcours en échec non rejoué : {names}." if len(acc["omitted"]) == 1
                        else f"Parcours en échec non rejoués : {names}.") if fr else f"Failed checks not replayed: {names}.")
    elif page:
        # ``checker``: check_page was offered this turn (Bird Runner configured); a check that could not run says why
        why = _WHY_NOT["fr" if fr else "en"].get(str(pg.get("reason") or ("" if checker or commands else "runner_off")), "")
        status = "Non vérifié dans le navigateur" if fr else "Not verified in the browser"
        if prior_js:
            status = "Dernier contrôle du navigateur indisponible" if fr else "Latest browser check unavailable"
        out.append(status + (f" ({why})." if why else "."))
    elif not last and not commands and not project.get("check_evidence"):
        out.append("Non vérifié : aucun test ni programme lancé." if fr else "Not verified: no test or program was run.")
    if prior_js:
        out.append("Une erreur JavaScript a été observée sur cette version. Sa correction reste à vérifier." if fr else
                   "An earlier check found a JavaScript error on this revision. A fix remains unverified.")
    return out


def summary(repo, project: dict, run, lang: str, page: bool = True, checker: bool = True) -> str:
    """What the harness saw this turn, in a few lines: files, versions, what was verified and what was not, the
    to-do items left."""
    fr = lang != "en"
    base, head = project.get("base"), repo.ref()
    lines = []
    commits = project.get("made") or []
    saved, interleaved = head, False
    if (getattr(run, "report", None) or {}).get("engine_mode") == "atelier":
        # Harvest appends to the latest Git head, possibly after another writer.
        # Credit only this turn's contiguous range. Keep the live head for checks.
        saved = commits[-1] if commits else base
        if head != saved:
            lines.append("Le projet a été modifié en parallèle." if fr else "The project changed concurrently.")
            run.report["atelier_incomplete"] = True
        for i, sha in enumerate(commits):
            parents = repo.commit_of(sha).parents
            parent = parents[0] if parents else None
            if not i:
                base = parent
            elif parent != commits[i - 1]:
                interleaved = True
                break
    changed = bool(saved and base != saved)
    if interleaved:
        lines.append(f"Bird a enregistré {len(commits)} étapes. Le projet a aussi été modifié en parallèle." if fr else
                     f"Bird saved {len(commits)} steps alongside concurrent edits.")
    elif changed:  # base None: a new project's first versions
        ch = repo.changes(base, saved)
        made = len(commits)
        if base is None:  # a new project: all its files, counted, never cut at the sixth one (live 10/12/2026)
            lines.append(created_line(ch, made, fr))
        else:
            lines.append(("Fichiers modifiés : " if fr else "Files changed: ") + codefiles.diff_text(
                [{"name": c["path"], "status": c["status"], "plus": c.get("plus", 0), "minus": c.get("minus", 0)}
                 for c in ch], fr) + _saved(made, fr))  # fmt: skip
    elif not commits:
        if head != saved:
            lines.append("Aucun fichier modifié par Bird." if fr else "No file changed by Bird.")
        else:
            lines.append("Aucun fichier modifié." if fr else "No file changed.")
    commands = [s for s in getattr(run, "steps", None) or [] if s.tool == "run_shell_command"]
    if changed and base is None and head == saved and not interleaved and not ch:
        lines.append("Aucune page à vérifier dans la version finale." if fr else "No page to verify in the final version.")
    elif changed or project.get("last_run") or project.get("last_page") or project.get("check_evidence") or commands:
        lines.extend(verified_lines(project, head, lang, page, checker, commands=commands))
    left = [t["text"] for t in project.get("todos") or [] if t.get("status") != "done"]
    if left:
        lines.append(("Reste à faire : " if fr else "Left to do: ") + "; ".join(left[:5]) + ".")
    why = {"budget": ("Le budget de ce tour est atteint." if fr else "This turn's budget is spent."),
           "stuck": ("Arrêté : la même erreur revenait." if fr else "Stopped: the same error kept coming back."),
           "no_progress": STOP_DETAIL.get(((getattr(run, "report", None) or {}).get("work") or {}).get("stop_detail"),
                                          STOP_DETAIL[""])["fr" if fr else "en"],
           "stopped": ("Arrêté à votre demande ; les versions déjà enregistrées restent." if fr
                       else "Stopped as you asked; the versions already saved stay.")}.get(run.stop_reason)  # fmt: skip
    if why:
        lines.append(why)
    return "\n".join(f"- {x}" if not x.startswith("- ") else x for x in lines)


# A compound edit can include both an unverified picture count and useful
# conclusions about the rest of the work. Replace only standalone count claims.
_PICTURE_COUNT = r"\d+(?:[ \t]+[\w-]+){0,3}[ \t]+(?:photos?|images?|pictures?)"
_PICTURE_CLAIM = re.compile(
    rf"(?:{_PICTURE_COUNT} (?:ajoutées?|intégrées?|added|included)|"
    rf"(?:j[’']ai (?:ajouté|intégré)|i (?:added|included)) {_PICTURE_COUNT})[.!]*", re.I)


def _picture_receipt(answer, receipt):
    lines, fenced = [], False
    for line in (answer or "").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and _PICTURE_CLAIM.fullmatch(line.strip(" \t#*✅-")):
            continue
        lines.append(line)
    return ("\n".join(lines).strip() + "\n\n" + receipt).strip()


def _guarded(run, loop, repo, ctx, doc: dict, lang: str) -> dict:
    """Apply the picture and source guard on creation and revision. Surface save conflicts through finish()."""
    from . import canvas_web, project_pictures

    extra = loop.extra
    brief = extra.get("brief") if isinstance(extra.get("brief"), dict) else None
    editing = bool(extra.get("picture_edit"))
    requested = bool(extra.get("requested_photos"))
    if not brief or not (brief.get("pics") or brief.get("research") or editing or requested):
        return doc
    before = codefiles.files_of(doc)
    head, branch = repo.ref(), repo.head_branch()
    pics = canvas_web.CodePictures(found=[(str(n), dict(e)) for n, e in brief.get("pics") or []],
                                   media=dict(brief.get("media") or {}), asked=bool(brief.get("pics")),
                                   create=not editing)
    if brief.get("research"):
        run.research = dict(brief["research"])
    if brief.get("grounding"):
        run.grounding = dict(brief["grounding"])
    p = turn.Plan(mode="patch" if editing else "create", kind="code", aid=str(extra.get("aid") or ""),
                  base=doc if editing else None)
    previous = _files_at(repo, extra["base"], extra["names"]) if editing else None
    updated = dict(doc)
    paths = set(repo.read_tree(repo.commit_of(head).tree))
    canvas_web.guard_code_pictures(ctx, p, updated, run, str(extra.get("words") or ""), None, lang, "", loop.agent,
                                   pics, [], project_paths=paths, previous=previous)
    saved = project_pictures.save(extra["token"], head, branch, before, updated, pics.found,
                                  "Crédits des images et sources" if lang != "en" else "Picture credits and sources")
    if saved and saved != head:
        # Both execution paths must check the version that actually includes credits.
        loop.project.setdefault("made", []).append(saved)
    if editing or (requested and not pics.found):
        receipt = project_pictures.receipt(updated, pics, lang)
        loop.project["picture_receipt"] = receipt
        if run.report.get("engine_mode") == "atelier":
            run.answer = _picture_receipt(run.answer, receipt)
        else:
            run.answer = receipt
    elif said := canvas_web.code_pictures_said(updated, pics, lang):
        run.answer = (run.answer or "") + "\n\n" + said
    if getattr(run, "research", None) or (run.grounding or {}).get("status") in ("none", "unavailable"):
        research = getattr(run, "research", None) or {}
        run.answer = (run.answer or "") + canvas_web._research_line(
            {"research": run.grounding or {"status": "found"}, "cited": len(research.get("sources") or []),
             "removed": research.get("removed") or 0}, lang)
    return updated


def finish_new(run, loop, repo, ctx, lang: str, files=None):
    """A new project's turn: the canvas gets the project's page (its first version, bound to the project where
    projects are kept), the project takes the page's title as its name. A project with no HTML page (a script, a
    library) shows its source files in the canvas."""
    from . import canvas_web, codegit_web

    extra = loop.extra
    token = str(extra.get("token") or "")
    if files is None:
        files = _tree_text(repo)
    doc = _with_media(page_doc(files, lang=lang), extra)
    if doc is None:
        doc = files_doc(files, lang)
        if doc is None:
            return run
    else:
        doc = _guarded(run, loop, repo, ctx, doc, lang)
        title = str(doc.get("title") or "")[:80]
        if title and not extra.get("attached"):
            # The commit is durable already. A quota or conflict on this optional rename must not hide it.
            try:
                meta = codegit_web.STORE.meta(token)
                name = codegit_web.clean_name(title)
                if meta.get("name") != name:
                    codegit_web.STORE.write_meta(token, {**meta, "name": name})
            except (GitError, OSError):
                pass
    p = turn.Plan(mode="create", kind="code", aid=str(extra.get("aid") or turn.new_aid()), version=1)
    ref = _final_project(extra, repo, doc)
    canvas_web.emit_doc(ctx, p, doc, "final", lang, label=("Création" if lang != "en" else "Created"), project=ref)
    run.canvas = {"aid": p.aid, "version": 1, "doc": doc, **({"project": ref} if ref else {}),
                  "repairs": ["work loop: new project, page read from the repository"], "raw": ""}  # fmt: skip
    return run


def _no_memo(text: str) -> str:
    """The model's answer without a turn memo it wrote itself. The memo (« [Mémo de ce tour — … ] ») is the
    harness's own note after an answer in the history, which the model reads; live 11/12/2026 (snake, third turn)
    the model copied one into its answer and the person read « [Mémo de ce tour — outils : project_read … ] »."""
    from birds.harness import history

    text = str(text or "")
    for head in history._HEADS:
        at = text.find(head)
        while at >= 0:
            end = text.find("]", at + len(head))
            nl = text.find("\n", at)
            end = end if end >= 0 and (nl < 0 or end < nl) else (nl - 1 if nl >= 0 else len(text) - 1)
            text = (text[:at].rstrip() + "\n\n" + text[end + 1 :].lstrip()).strip()
            at = text.find(head)
    return text


def _reask(run, loop, kind: str, lang: str):
    """The loop once more after a turn that ended with no file (``FILE_CONTRACT``): the same conversation, budgets
    and counters, one harness note added."""
    work = (getattr(run, "report", None) or {}).get("work") or {}
    messages = [*(run.messages or []), {"role": "user", "content": workmod.harness_note(FILE_CONTRACT[kind][lang])}]
    mem = dict(getattr(loop, "reask_context", {}))
    if isinstance(loop.extra.get("turn_at"), int):
        mem.setdefault("turn_at", loop.extra["turn_at"])
    state = loop.state(messages, run, int(work.get("steps") or 0), [], [], mem, "continue")
    loop.extra["reasked"] = True
    return loop.run(resume=state)


def _storage_problem(loop, ctx, lang, error, run=None):
    """Keep the saved commit reachable even when the final read failed. Never replay a turn or expose diagnostics."""
    from birds.harness.agent import Run

    from . import codegit_web

    run = run or Run(lang=lang)
    made = loop.project.get("made") or []
    reason = loop.project.get("save_error") or error.code
    run.report["project_error"] = reason
    run.stop_reason, run.harness_answer = "answer", True
    run.chips = []
    if made:
        run.answer = ("A version was saved, but I could not reload it. Check the project history before trying again."
                      if lang == "en" else "Une version a été enregistrée, mais je n’ai pas pu la rouvrir. "
                      "Consultez l’historique du projet avant de réessayer.")
        if ctx is not None and bound():
            ctx.emit({"type": "project", "id": loop.extra["token"], "head": made[-1]})
    else:
        run.answer = (("I could not confirm that the changes were saved. " if lang == "en" else
                       "Je n’ai pas pu confirmer l’enregistrement des modifications. ") + codegit_web.msg(reason, lang))
    return run


def _run_loop(loop, ctx, lang, *args, **kwargs):
    try:
        run = loop.run(*args, **kwargs)
    except GitError as error:
        return _storage_problem(loop, ctx, lang, error)
    return finish(run, loop, ctx, lang)


def finish(run, loop, ctx, lang: str):
    try:
        out = _finish(run, loop, ctx, lang)
        if out and (reviews := (getattr(loop, "live", None) or {}).pop("browser_usage", [])):
            out.usage = [*list(out.usage or ()), *reviews]
            for key in ("prompt_tokens", "completion_tokens", "cached_tokens"):
                out.report[key] = (out.report.get(key) or 0) + sum(r.get(key) or 0 for r in reviews)
        if out and (sources := (getattr(loop, "live", None) or {}).get("project_web_sources")):
            out.sources = list(dict.fromkeys([*out.sources, *sources]))
        # A conventional loop may already have permission to verify a page. Never widen that permission or
        # cross over from a private Atelier to the shared runner. Only inspect the files actually delivered.
        if (out and loop.extra.get("page") and not loop.extra.get("atelier_fallback")
                and (loop.project.get("last_page") or {}).get("checked")
                and (out.report or {}).get("engine_mode") != "atelier" and not out.report.get("site_reviewed")):
            from . import site_goals

            if spec := site_goals.request(loop.extra):
                out.report["site_reviewed"] = True
                audit = site_goals.Audit(spec)
                audit.target = loop.agent.cfg
                audit.finish(out, loop, ctx, lang)
        return out
    except GitError as error:
        return _storage_problem(loop, ctx, lang, error, run)


def _finish(run, loop, ctx, lang: str):
    """A finished loop: the canvas's new version and the answer, from the repository. A pause (confirmation,
    continuation) is returned as it is: the backend signs its state."""
    from . import canvas_web, codegit_web

    run.lang = lang
    extra, project = loop.extra, loop.project
    if run.stop_reason in ("confirm", "continue"):
        _snapshot(run, extra, ctx)
        if run.stop_reason == "continue":
            _rest_plan(ctx, project, lang)
        return run
    save_error = project.get("save_error")
    if save_error and not project.get("made"):
        return _storage_problem(loop, ctx, lang, GitError(save_error), run)
    try:
        repo = codegit_web.STORE.open(extra["token"])
    except GitError as error:
        if error.code != "store_error":
            raise
        # A single read retry is safe even if this turn already ran commands and committed its files.
        repo = codegit_web.STORE.open(extra["token"])
    base, head = project.get("base"), repo.ref()
    docs_only = (extra.get("game") and head and not base and not extra.get("attached")
                 and not extra.get("reasked") and run.stop_reason == "answer"
                 and all(p.lower().endswith((".md", ".txt", ".rst")) for p in repo.read_tree(repo.commit_of(head).tree)))
    if (not save_error and run.stop_reason == "answer" and (not head or base == head or docs_only)
            and not extra.get("reasked") and not run.report.get("engine_failure")):
        # a code turn that ends with no file is a failure handled here, never a description shown as the result:
        # one more round with the file contract (live 11/12/2026, s5: a paragraph about a pomodoro, no code)
        return finish(_reask(run, loop, "new" if extra.get("new") else "edit", lang), loop, ctx, lang)
    edited = None
    if (extra.get("picture_edit") and head and not save_error and run.stop_reason == "answer"
            and not run.report.get("engine_failure")):
        _, current = page_files(repo, base, head, extra["names"])
        if any(f["lang"] == "html" for f in current):
            edited = _guarded(run, loop, repo, ctx, _patch_doc(extra, current), lang)
            head = repo.ref()
    # No runner or a turn ending before check_page. Finalise only a successful write, never a partial answer.
    # Reuse this tree for the page summary and the canvas, including on projects with binary assets.
    files = _tree_text(repo) if extra.get("new") else None
    page = bool(extra.get("page")) or (bool(entry_of(files)) if files is not None else _has_page(repo))
    if (page and head and base != head and not save_error and run.stop_reason == "answer"
            and run.report.get("engine_mode") != "atelier"
            and (project.get("last_page") or {}).get("head") != head and not run.report.get("engine_failure")):
        sources = files if files is not None else _tree_text(repo, page_only=True)
        doc = _organize(repo, project, extra, page_doc(sources, lang=lang), lang)
        if doc and repo.ref() != head:
            head = repo.ref()
            sources.update({f["name"]: f["text"] for f in codefiles.files_of(doc)})
    text = _no_memo((run.answer or "").strip())
    if text and work_evidence.summary(project, head, lang):
        from .atelier_turn import _without_verdict

        text = _without_verdict(text, unsaved=False, only_unverified=True)
    # The conventional code loop can exhaust its repair rounds as well. A success
    # sentence must not contradict a failed, partial or outdated browser receipt.
    # Reuse Atelier's bilingual filter so explanations and code examples survive.
    review = project.get("last_page") or {}
    if (text and review and run.report.get("engine_mode") != "atelier"
            and (review.get("head") != head or not review.get("ok")
                 or (review.get("card") or {}).get("status") == "issues")):
        from .atelier_turn import _without_verdict

        text = _without_verdict(text, unsaved=False, unconfirmed_page=True)
    if (extra.get("visual_edit") and run.stop_reason == "answer" and not save_error
            and not run.report.get("engine_failure") and not run.report.get("atelier_incomplete")):
        from . import site_review

        current = bool(head and review.get("head") == head and review.get("checked"))
        if base == head:
            text = site_review.unconfirmed(lang, current)
        if current and review.get("visual_warning"):
            text = review["visual_warning"]
        elif not current and base != head:
            text = ("Files saved. I couldn't verify this revision in the browser." if lang == "en" else
                    "Fichiers enregistrés. Je n’ai pas pu vérifier cette version dans le navigateur.")
    if (files and not save_error and run.stop_reason == "answer" and not extra.get("attached")
            and run.report.get("engine_mode") != "atelier" and not run.report.get("engine_failure")
            and (missing := _missing_web(page_doc(files, lang=lang)))):
        names = ", ".join(missing)
        text = (f"La page est incomplète. Fichiers liés absents ou vides dans l’aperçu : {names}." if lang == "fr"
                else f"The page is incomplete. Missing or empty files in the preview: {names}.")
        project["last_page"] = {"checked": False, "ok": False, "head": head, "reason": "missing_files"}
    if save_error:
        run.report["project_error"] = save_error
        text = (("Only part of the changes could be saved. " if lang == "en" else
                 "Seule une partie des modifications a pu être enregistrée. ") + codegit_web.msg(save_error, lang))
    if (extra.get("game") and not base and not extra.get("attached") and files
            and all(name.lower().endswith((".md", ".txt", ".rst")) for name in files)):
        text = ("Only documentation was saved. No playable game was created." if lang == "en" else
                "Seule la documentation a été enregistrée. Le jeu n’est pas encore jouable.")
        run.answer = text
        run.chips = [canvas_web.retry_chip(str(extra.get("words") or ""), lang)]
    elif extra.get("new") and not head and extra.get("reasked"):
        text = NO_FILE[lang]  # still nothing after the second try: said plainly
        run.chips = [canvas_web.retry_chip(str(extra.get("words") or ""), lang)]
        run.answer = text
    else:
        if (not text and head and base != head
                and (run.report.get("engine_mode") != "atelier" or project.get("made"))):
            # the model's closing sentence did not come (live 11/12/2026, pomodoro: the endpoint's queue timed out on
            # the last generation and the answer opened on a bare list): the harness's own lead, then its facts
            text = NO_WORDS[lang]
        run.answer = (text + "\n\n" if text else "") + summary(repo, project, run, lang, page,
                                                                bool(extra.get("page")))  # fmt: skip
        run.chips = chips(project, lang, repo, run)
    _keep_plan(extra.get("token"), project, run.stop_reason)
    work_report(run)
    # the answer's figures are the harness's own (files, +/−, checks): no « Vérifications faites n/n chiffres » card
    # under a code turn (backends.py reads harness_answer; live 11/12/2026: « 2/2 chiffres retrouvés » under a
    # to-do list's edit)
    run.harness_answer = True
    run.stop_reason = "answer"
    pg = project.get("last_page") or {}
    if pg.get("card") and (pg.get("head") == head or not pg.get("checked")):
        card = dict(pg["card"])
        checked, report = (getattr(loop, "live", None) or {}).get("page_preview", (None, None))
        if checked is pg:  # use only the very last report on this revision
            # Only add pixels. Rebuilding the card from layout measurements would discard
            # failed scenarios, visual defects and the final review status.
            if previews := report.preview_card(lang).get("previews"):
                card["previews"] = previews
        run.widgets = [*(getattr(run, "widgets", None) or []), card]
    if extra.get("new"):
        if not head:
            return run  # no project link to publish, especially if the independent writer takes over
        out = finish_new(run, loop, repo, ctx, lang, files)
        _project_event(ctx, extra, repo)
        return out
    if not base or not head or base == head:
        return run
    before, after = page_files(repo, base, head, list(extra.get("names") or []))
    changes = codefiles.diff(before, after)
    if not after or not changes:
        _project_event(ctx, extra, repo)
        return run
    p = turn.Plan(mode="patch", kind="code", aid=str(extra.get("aid") or turn.new_aid()),
                  version=int(extra.get("version") or 1))  # fmt: skip
    doc = edited or _patch_doc(extra, after)
    # Follow-ups are already committed too. Pin the exact tree used by page_files, not a later refresh.
    ref = _final_project(extra, repo, doc, head)
    canvas_web.emit_doc(ctx, p, doc, "final", lang, label=str(extra.get("words") or "")[:80], changes=changes,
                        project=ref)  # fmt: skip
    version = p.version + 1
    run.canvas = {"aid": p.aid, "version": version, "doc": doc, "repairs": ["work loop: page read from the project"],
                  "raw": ""}  # fmt: skip
    _project_event(ctx, extra, repo)
    return run


def _rest_plan(ctx, project: dict, lang: str) -> None:
    """Between two segments the to-do list is shown with no item « in progress ». Live 11/12/2026 (3D game, 185 s):
    the page drew the checklist of a turn in its « slice » state with an item still running, threw (plan.js
    ``plan.items[current].label``, ``current`` −1: activity-data.js ``planProgress``) before it sent the
    continuation, and the turn stayed « Toujours en cours » for good. The next segment's first todo_write shows the
    item running again. To drop once ``planProgress`` masks ``busy`` like ``current``."""
    todos = [t for t in project.get("todos") or [] if isinstance(t, dict) and t.get("text")]
    if ctx is None or not any(t.get("status") == "in_progress" for t in todos):
        return
    try:
        plan = workmod.todo_plan([{**t, "status": "pending" if t.get("status") == "in_progress" else t.get("status")}
                                  for t in todos], lang)  # fmt: skip
        ctx.emit({"type": "plan", **plan})
    except Exception:  # noqa: BLE001 - the checklist is a display; the continuation goes on
        pass


def _project_event(ctx, extra: dict, repo) -> None:
    """The « Projet » tab reads the project again once, at the end of the turn (its commits are in the history; the
    canvas already holds the final files, so no extra version comes of it)."""
    if ctx is None or not bound():
        return
    try:
        ctx.emit({"type": "project", "id": str(extra.get("token") or ""), "head": repo.ref()})
    except Exception:  # noqa: BLE001
        pass
