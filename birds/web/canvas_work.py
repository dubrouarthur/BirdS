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

The 4B, a canvas without a project, a creation, a deck or a document: ``wanted`` is False and the turn runs as before.

**A new project** (``new_wanted`` / ``run_new``; docs/CODE_PROJECTS.md « Un projet neuf »). Owner, 10/12/2026:
« l'agent a tendance à tout coder dans le index.html comme s'il n'avait pas conscience de son repo […] il se limite
souvent à des petits projets très minimes ». On the same models, a new code request that Bird itself calls a project
(``codekit.decide``'s ``scope``, in the call that already chooses the page's kit: no keyword rule) no longer gets one
page written at once: the harness opens a project in the store (or the repository the person attached with
« Connecter un dépôt ») and the work loop builds it from the start: a to-do list, one file per responsibility
(index.html, css/, js/, README.md, tests and package.json for the logic), the tests run on Bird Runner, the page
opened in a real browser (``check_page``: the same check as a page written at once, the model's look at the
screenshots included), fixed until it passes. The canvas follows each commit (the page's web files, read from the
repository) and ends on the project's page, bound to the project: later turns of the conversation go through
``run_work`` on the same repository. A request that wants pictures or is about a real subject to research keeps the
page written at once (its pictures and research steps live there), and so does a model without the loop.
"""

from __future__ import annotations

import dataclasses
import os
import re
import secrets
import time

from birds.canvas import code as codefiles
from birds.canvas import turn
from birds.canvas import work as workmod

SHOW_CHARS = 12_000  # of the project's files shown whole in the first message (the rest: read with project_read)
SHOW_FILE = 6_000
_PRIVATE = ("/.env", "/.npmrc", "/.pypirc", "/.netrc", "/id_rsa", "/id_ed25519", ".pem", ".key", "/credentials")


def private(path: str) -> bool:
    """A file that holds secrets by its name (.env, a key): named in the overview, never shown whole."""
    p = "/" + path.lower()
    return any(p.endswith(x) or (x == "/.env" and "/.env." in p) for x in _PRIVATE)


def creatable(agent) -> bool:
    """A model that works in a loop, with the project store up: a new code request may become a project."""
    from . import codegit_web

    return agent is not None and enabled(getattr(agent, "cfg", None)) and codegit_web.STORE is not None


def new_wanted(agent, p: turn.Plan, request) -> bool:
    """A new code request Bird called a project (``p.kit["scope"]``, its own structured decision), on a model that
    works in a loop. Pictures or a real subject to research keep the page written at once (their steps live there)."""
    kit = p.kit or {}
    if p.mode != "create" or p.kind != "code" or p.variants or kit.get("scope") != "project":
        return False
    if kit.get("images") or kit.get("subject"):
        return False
    return creatable(agent)


def enabled(cfg) -> bool:
    """The model's profile (``Config.work_loop``), or BIRD_WORK_LOOP=0|1 for an A/B arm."""
    forced = os.environ.get("BIRD_WORK_LOOP", "").strip()
    if forced in ("0", "1"):
        return forced == "1"
    return bool(getattr(cfg, "work_loop", False))


def project_of(request) -> dict | None:
    canvas = getattr(request, "canvas", None)
    proj = canvas.get("project") if isinstance(canvas, dict) else None
    return proj if isinstance(proj, dict) and proj.get("id") else None


def wanted(agent, p: turn.Plan, request) -> bool:
    """A patch of a code page that has a project, on a model that works in a loop, with the project store up."""
    from . import codegit_web

    if not enabled(agent.cfg) or codegit_web.STORE is None or p.mode != "patch" or p.variants:
        return False
    if (p.base or {}).get("kind") != "code" or project_of(request) is None:
        return False
    try:
        codegit_web.STORE.open(project_of(request)["id"])
    except Exception:  # noqa: BLE001 - a project the store lost: the turn runs as before
        return False
    return True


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

    def on_commit(sha: str) -> None:  # the page reloads the project at once (G9): the preview follows the work
        if ctx is None:
            return
        ctx.emit({"type": "project", "id": token, "head": sha})
        if extra and extra.get("new"):
            stream_page(ctx, extra, lang)  # a new project: the canvas shows its page as it is built

    if ctx is not None:
        live["emit"] = ctx.emit  # a background task's card follows its state (« bg_task »)

    out = codegit_tools.work_tools(codegit_web.STORE, token, lang=lang, cfg=cfg, on_commit=on_commit, live=live,
                                   state=project_state)  # fmt: skip
    if out and agent is not None and extra and extra.get("page"):
        out.append(check_tool(agent, token, lang, ctx, project_state, str(extra.get("words") or "")))
    return out


# ---------------------------------------------------------------- the project's page, read from the repository

PAGE_FILES = codefiles.MAX_FILES  # the web files of the page the canvas holds (linked ones first)
_LINKED = re.compile(r"""<(?:link\b[^>]*\bhref|script\b[^>]*\bsrc)\s*=\s*["']?([^"'\s>]+)""", re.I)
_SKIP_DIRS = ("node_modules/", "tests/", "test/", "__tests__/", "dist/", "build/", ".github/")


def _bird_page(token: str, repo) -> bool:
    """A project whose page Bird checks in the browser at the end of each turn: one it made (``source.kind`` bird)
    with an HTML entry page."""
    from . import codegit_web

    try:
        if (codegit_web.STORE.meta(token).get("source") or {}).get("kind") != "bird":
            return False
        return bool(entry_of(_tree_text(repo)))
    except Exception:  # noqa: BLE001 - never a reason for the turn to fail
        return False


def _tree_text(repo) -> dict[str, str]:
    """{path: text} of the head's text files (binary ones left out)."""
    from birds.canvas import gitrepo

    head = repo.ref()
    if not head:
        return {}
    tree = repo.read_tree(repo.commit_of(head).tree)
    out = {}
    for path, (mode, sha) in tree.items():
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


def page_doc(files: dict[str, str], title: str = "", lang: str = "fr") -> dict | None:
    """The canvas document of a project's page: its entry, the local stylesheets and scripts it links (in order),
    the other HTML pages of the site, then other web files, within PAGE_FILES and the canvas's sizes. None when the
    project has no HTML page."""
    entry = entry_of(files)
    if entry is None:
        return None
    folder = entry.rsplit("/", 1)[0] + "/" if "/" in entry else ""
    order = [entry]
    for ref in _LINKED.findall(files[entry]):
        ref = ref.split("?")[0].split("#")[0].removeprefix("./")
        if not ref or "//" in ref or ref.startswith("/") or ":" in ref.split("/")[0]:
            continue
        path = folder + ref
        if path in files and path not in order:
            order.append(path)
    rest = sorted((p for p in files if p not in order and not p.startswith(_SKIP_DIRS)
                   and codefiles.name_lang(p) in codefiles.WEB), key=lambda p: (codefiles.name_lang(p) != "html", p))  # fmt: skip
    picked, total = [], 0
    for path in order + rest:
        text = files[path]
        if len(picked) >= PAGE_FILES or len(text) > codefiles.MAX_FILE or total + len(text) > codefiles.MAX_TOTAL:
            continue
        picked.append({"name": path, "lang": codefiles.name_lang(path), "text": text})
        total += len(text)
    if not picked or picked[0]["name"] != entry:
        return None
    code = codefiles.make_code(picked)
    return {"kind": "code", "title": title or codefiles.page_title(picked) or "Projet", "lang": lang, "code": code}


def stream_page(ctx, extra: dict, lang: str) -> None:
    """The project's page as it is now, sent to the canvas while Bird builds it (phase « stream »: shown, no
    version yet). Never raises."""
    from . import canvas_web, codegit_web

    try:
        repo = codegit_web.STORE.open(str(extra["token"]))
        doc = page_doc(_tree_text(repo), lang=lang)
    except Exception:  # noqa: BLE001 - the canvas simply waits for the next commit
        return
    if doc is None:
        return
    p = turn.Plan(mode="create", kind="code", aid=str(extra.get("aid") or ""))
    canvas_web.emit_doc(ctx, p, doc, "stream", lang, label=str(extra.get("words") or "")[:80],
                        project=project_ref(extra, repo))  # fmt: skip


def project_ref(extra: dict, repo) -> dict:
    """What binds the canvas's page to its project (canvas.js ``a.project``): later turns send it back."""
    from . import codegit_web

    token = str(extra.get("token") or "")
    name = codegit_web.STORE.meta(token).get("name") or "Projet"
    return {"id": token, "head": repo.ref(), "branch": repo.head_branch(), "name": name}


CHECK_DESC = ("Open the project's page (its HTML entry with the stylesheets and scripts it links) in a real browser "
              "at 360 and 1280 px, like the preview: whether it renders, its JavaScript errors with file and line, "
              "errors after a click on each button, sideways scrolling at 360 px, and what a look at the screenshots "
              "shows. Run it after writing the page and after each fix.")  # fmt: skip


def check_tool(agent, token: str, lang: str, ctx, st: dict, words: str):
    """``check_page``: the project's page in Bird Runner's browser (canvas_web.verify_page's check, the model's look
    at the screenshots when it sees); the facts as the result, ``st["last_page"]`` for the end gate and the card."""
    from birds.canvas import pagecheck
    from birds.harness import guard
    from birds.harness import runner as rn
    from birds.harness.extras import ExtraTool

    from . import canvas_web, codegit_web

    fr = lang != "en"
    last: dict = {}

    def run(args: dict) -> str:
        repo = codegit_web.STORE.open(token)
        head = repo.ref()
        doc = page_doc(_tree_text(repo), lang=lang)
        if doc is None:
            raise guard.ToolError("no HTML page in the project yet: write index.html first")
        sees = canvas_web.page_sees(agent)
        c = pagecheck.check(agent.cfg, doc, (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP),
                            session=rn.session_of(agent.cfg, ctx), shots=sees)  # fmt: skip
        last.clear()
        last["pagecheck"] = c.card(lang)
        if not c.checked:
            st["last_page"] = {"checked": False, "ok": False, "head": head, "problems": [], "reason": c.reason,
                               "card": c.card(lang)}
            return f"The page could not be checked ({c.reason}). Carry on; say it was not checked."
        problems = c.problems(8)
        defects: list[str] = []
        if sees and c.shots:
            lk = pagecheck.look(agent.llm, c, words, source=doc, deadline=time.monotonic() + pagecheck.LOOK_S)
            defects = list(lk.defects)
            last["looked"] = bool(lk.looked)
        st["last_page"] = {"checked": True, "ok": c.ok and not defects, "head": head,
                           "problems": [*problems, *defects][:8], "card": c.card(lang, looked=tuple(
                               x.key for x in c.shots) if last.get("looked") else ())}  # fmt: skip
        used = ", ".join(f["name"] for f in codefiles.files_of(doc))
        if c.ok and not defects:
            return (f"Page {doc['code']['entry']} checked in a browser ({used}): it renders at 360 and 1280 px, no "
                    f"JavaScript error, {c.clicks_tried} button(s) clicked without error, no sideways scrolling.")
        lines = "".join(f"\n- {x}" for x in problems)
        if defects:
            lines += "\nSeen in the screenshots:" + "".join(f"\n- {x}" for x in defects)
        return f"Page {doc['code']['entry']} checked in a browser ({used}). Problems to fix:{lines}"

    def wrap(args: dict) -> str:
        last.clear()
        try:
            return run(args)
        except guard.ToolError:
            raise
        except Exception as e:  # noqa: BLE001 - a check that breaks is said, never the end of the work
            raise guard.ToolError(f"check failed ({type(e).__name__})") from None

    def after() -> dict:
        out = dict(last)
        last.clear()
        return out

    schema = {"type": "function", "function": {"name": "check_page", "description": CHECK_DESC, "parameters": {
        "type": "object", "properties": {}, "required": [], "additionalProperties": False}}}  # fmt: skip
    return ExtraTool("check_page", schema, wrap, read_only=True,
                     label="Vérifier la page" if fr else "Check the page", origin="project", risk="read", after=after,
                     info={"server": "Projet" if fr else "Project", "tool": "check_page", "project": True,
                           "title": "Vérification de la page" if fr else "Page check"})  # fmt: skip


def _deadline(ctx) -> float | None:
    """The request's end (time.monotonic), when the backend's context has one: a segment pauses before it."""
    got = getattr(ctx, "deadline", None)
    return float(got) if isinstance(got, int | float) and not isinstance(got, bool) else None


def run_work(agent, p: turn.Plan, request, ctx, *, user_sent: str, words: str, system, history, lang: str, **_):
    """The loop for this canvas turn; the harness Run, ``run.canvas`` set when the page changed."""
    from birds.harness import guard
    from birds.harness.agent import DEFAULT_SYSTEM

    from . import codegit_web

    lg = "en" if lang == "en" else "fr"
    token = project_of(request)["id"]
    repo = codegit_web.STORE.open(token)
    names = [f["name"] for f in codefiles.files_of(p.base)]
    project_state: dict = {}
    live: dict = {}
    lvl, chosen = _level(agent, request, p)
    extra = {"aid": p.aid, "version": p.version, "names": names, "words": words[:2000], "token": token,
             "meta": {k: v for k, v in (p.base or {}).items() if k != "code"},
             "kit": ((p.base or {}).get("code") or {}).get("kit"), "level": lvl.key,
             "page": _bird_page(token, repo)}  # fmt: skip
    tools = _tools(token, lg, agent.cfg, ctx, project_state, live, agent=agent, extra=extra)
    a = _loop_agent(agent, tools, lvl)
    if agent.hooks.on_reflexion:
        agent.hooks.on_reflexion({"level": lvl.key, "auto": not chosen})
    policy = workmod.WorkPolicy.for_cfg(agent.cfg, lg, **({"end_gates": NEW_GATES} if extra["page"] else {}))
    sys_text = (system or DEFAULT_SYSTEM[lg]) + "\n\n" + workmod.PROTOCOL[lg]
    messages = [{"role": "system", "content": sys_text}, *(history or [])]
    if messages[1:2] and messages[1].get("role") == "system":
        messages.pop(1)
    ask = ("Demande de l'utilisateur" if lg == "fr" else "The user's request") + f" :\n{user_sent}"
    # the project's files are data, like a project_read result: secrets redacted, chat markers defanged, wrapped
    # as untrusted, and text that looks like orders makes every run ask (the same door as extras.call)
    overview = workmod.unforge(guard.defang(guard.redact(_overview(repo, lg, names))))
    if guard.scan_injection(overview):
        policy.tainted = True
    messages.append({"role": "user", "content": ask + "\n\n" + guard.wrap_untrusted(overview, lg)})
    extra["steer"] = secrets.token_urlsafe(12)
    _steer_open(ctx, extra)
    loop = workmod.Loop(a, {t.name: t for t in tools}, policy, lg, lvl.thinking, project_state, extra, live,
                        head=lambda: codegit_web.STORE.open(token).ref(), deadline=_deadline(ctx),
                        steer=extra["steer"])  # fmt: skip
    run = loop.run(messages)
    return finish(run, loop, ctx, lg)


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
    who = getattr(request, "code_owner", None)
    owner = who() if callable(who) else ""
    token, _ = codegit_web.STORE.new(name, {"kind": "bird"}, owner=owner or "")
    return token, False


def run_new(agent, p: turn.Plan, request, ctx, *, user_sent: str, words: str, system, history, lang: str, **_):
    """A new project built by the work loop from its first file (module docstring « A new project »); None when no
    project can be made (the owner's quota, the store unreachable): the caller writes the page at once."""
    from birds.harness import guard
    from birds.harness.agent import DEFAULT_SYSTEM

    from . import codegit_web

    lg = "en" if lang == "en" else "fr"
    try:
        token, attached = _target_repo(request, words, lg)
        repo = codegit_web.STORE.open(token)
    except Exception:  # noqa: BLE001 - quota reached, store down, no owner: the page is written at once, as before
        return None
    project_state: dict = {}
    live: dict = {}
    lvl, chosen = _level(agent, request, p)
    extra = {"aid": p.aid, "version": 0, "names": [], "words": words[:2000], "token": token, "meta": {"lang": lg},
             "kit": None, "level": lvl.key, "new": True, "page": True, "attached": attached}  # fmt: skip
    tools = _tools(token, lg, agent.cfg, ctx, project_state, live, agent=agent, extra=extra)
    a = _loop_agent(agent, tools, lvl)
    if agent.hooks.on_reflexion:
        agent.hooks.on_reflexion({"level": lvl.key, "auto": not chosen})
    policy = workmod.WorkPolicy.for_cfg(agent.cfg, lg, end_gates=NEW_GATES)
    sys_text = (system or DEFAULT_SYSTEM[lg]) + "\n\n" + workmod.PROTOCOL[lg] + "\n\n" + workmod.NEW_PROJECT[lg]
    messages = [{"role": "system", "content": sys_text}, *(history or [])]
    if messages[1:2] and messages[1].get("role") == "system":
        messages.pop(1)
    ask = ("Demande de l'utilisateur" if lg == "fr" else "The user's request") + f" :\n{user_sent}"
    if repo.ref():
        overview = workmod.unforge(guard.defang(guard.redact(_overview(repo, lg, []))))
        if guard.scan_injection(overview):
            policy.tainted = True
        body = ask + "\n\n" + guard.wrap_untrusted(overview, lg)
    else:
        body = ask + "\n\n" + ("Le projet est neuf et vide (dépôt git créé pour cette demande)." if lg == "fr" else
                                "The project is new and empty (a git repository made for this request).")  # fmt: skip
    if not any(t.name == "project_run" for t in tools):
        body += "\n\n" + ("Bird Runner n'est pas joignable : pas de project_run ni de check_page ce tour ; écris "
                           "quand même les tests." if lg == "fr" else "Bird Runner cannot be reached: no project_run "
                           "nor check_page this turn; write the tests anyway.")  # fmt: skip
    messages.append({"role": "user", "content": body})
    extra["steer"] = secrets.token_urlsafe(12)
    _steer_open(ctx, extra)
    loop = workmod.Loop(a, {t.name: t for t in tools}, policy, lg, lvl.thinking, project_state, extra, live,
                        head=lambda: codegit_web.STORE.open(token).ref(), deadline=_deadline(ctx),
                        steer=extra["steer"])  # fmt: skip
    run = loop.run(messages)
    return finish(run, loop, ctx, lg)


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


def resume_work(agent, state: dict, decision: bool | None, ctx, steers=None):
    """A work loop paused on a confirmation, or a segment whose time was spent (« continue »): carried on from its
    signed state, with the same project, budgets and counters. ``steers``: the person's messages the page carried
    (read at the segment's first step)."""
    from birds.harness import reflexion as reflex

    from . import codegit_web

    if codegit_web.STORE is None:
        raise ValueError("the project store is not available")
    extra = state.get("extra") or {}
    token = str(extra.get("token") or "")
    codegit_web.STORE.open(token)  # GitError: the project is gone
    lg = "en" if state.get("lang") == "en" else "fr"
    project_state = dict(state.get("project") or {})
    live: dict = {}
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
    run = loop.run(resume=state, decision=decision)
    return finish(run, loop, ctx, lg)


def _files_at(repo, rev: str | None, names: list[str]) -> list[dict]:
    from birds.canvas import gitrepo

    if not rev:
        return []
    data = repo.files_at(rev, paths=list(names))
    out = []
    for name in names:
        b = data.get(name)
        if b is not None and not gitrepo.is_binary(b):
            out.append({"name": name, "lang": codefiles.name_lang(name), "text": b.decode("utf-8", "replace")})
    return out


def page_files(repo, base: str | None, head: str | None, names: list[str]) -> tuple[list[dict], list[dict]]:
    """(the page's files at the turn's start, at its end): the files the canvas showed, plus the web files the
    model added this turn (within the canvas's limits). Read from the repository."""
    added = []
    if base and head and base != head:
        for c in repo.changes(base, head):
            ext = c["path"].rsplit(".", 1)[-1].lower() if "." in c["path"] else ""
            if c["status"] == "added" and c["path"] not in names and codefiles.EXT_LANG.get(ext) in codefiles.WEB:
                added.append(c["path"])
    want = (names + added)[: codefiles.MAX_FILES]
    return _files_at(repo, base, names), _files_at(repo, head, want)


def chips(project: dict, lang: str) -> list[dict]:
    """2-3 next steps from the last check, never from the model's text."""
    fr = lang != "en"
    last = project.get("last_run") or {}
    if last and not last.get("ok"):
        cmd = str(last.get("command") or "")[:60]
        return [{"label": "Corrige l'erreur" if fr else "Fix the error",
                 "prompt": (f"Corrige l'erreur de `{cmd}` et relance-la." if fr else f"Fix the error of `{cmd}` and run it again.")},
                {"label": "Explique l'erreur" if fr else "Explain the error",
                 "prompt": "Explique-moi cette erreur simplement." if fr else "Explain this error to me simply."}]  # fmt: skip
    if last:
        return [{"label": "Ajoute des tests" if fr else "Add tests",
                 "prompt": "Ajoute des tests pour ce changement et lance-les." if fr else "Add tests for this change and run them."},
                {"label": "Annule ce tour" if fr else "Undo this turn",
                 "prompt": "Annule les changements de ce tour." if fr else "Undo this turn's changes."}]  # fmt: skip
    return [{"label": "Lance les tests" if fr else "Run the tests",
             "prompt": "Lance les tests du projet et corrige ce qui échoue." if fr else "Run the project's tests and fix what fails."},
            {"label": "Annule ce tour" if fr else "Undo this turn",
             "prompt": "Annule les changements de ce tour." if fr else "Undo this turn's changes."}]  # fmt: skip


CREATED_NAMES = 10  # the files named in « Projet créé » (all are counted)


def _saved(made: int, fr: bool) -> str:
    return (f" ({made} version{'s' if made > 1 else ''} enregistrée{'s' if made > 1 else ''})" if fr
            else f" ({made} version{'s' if made != 1 else ''} saved)")  # fmt: skip


def created_line(changes: list[dict], made: int, fr: bool) -> str:
    """« Projet créé : 12 fichiers, 769 lignes (index.html, css/theme.css, …) » for a new project's first turn."""
    files = [c for c in changes if c.get("status") != "removed"]
    n, total = len(files), sum(int(c.get("plus") or 0) for c in files)
    names = ", ".join(c["path"] for c in files[:CREATED_NAMES])
    more = n - CREATED_NAMES
    if more > 0:
        names += f" et {more} autre{'s' if more > 1 else ''}" if fr else f" and {more} more"
    if fr:
        return (f"Projet créé : {n} fichier{'s' if n > 1 else ''}, {total} ligne{'s' if total > 1 else ''} ({names})"
                + _saved(made, fr))  # fmt: skip
    return f"Project created: {n} file{'s' if n != 1 else ''}, {total} line{'s' if total != 1 else ''} ({names})" + \
        _saved(made, fr)


def summary(repo, project: dict, run, lang: str) -> str:
    """What the harness saw this turn, in a few lines: files, versions, the last check, the to-do items left."""
    fr = lang != "en"
    base, head = project.get("base"), repo.ref()
    lines = []
    if head and base != head:  # base None: a new project's first versions
        ch = repo.changes(base, head)
        made = len(project.get("made") or [])
        if base is None:  # a new project: all its files, counted, never cut at the sixth one (live 10/12/2026)
            lines.append(created_line(ch, made, fr))
        else:
            lines.append(("Fichiers modifiés : " if fr else "Files changed: ") + codefiles.diff_text(
                [{"name": c["path"], "status": c["status"], "plus": c.get("plus", 0), "minus": c.get("minus", 0)}
                 for c in ch], fr) + _saved(made, fr))  # fmt: skip
    elif not (project.get("made") or []):
        lines.append("Aucun fichier modifié." if fr else "No file changed.")
    if check := workmod.check_line(project, lang):
        lines.extend(check.split("\n"))
    left = [t["text"] for t in project.get("todos") or [] if t.get("status") != "done"]
    if left:
        lines.append(("Reste à faire : " if fr else "Left to do: ") + "; ".join(left[:5]) + ".")
    why = {"budget": ("Le budget de ce tour est atteint." if fr else "This turn's budget is spent."),
           "stuck": ("Arrêté : la même erreur revenait." if fr else "Stopped: the same error kept coming back."),
           "no_progress": ("Arrêté : le travail n'avançait plus." if fr else "Stopped: the work no longer moved."),
           "stopped": ("Arrêté à votre demande ; les versions déjà enregistrées restent." if fr
                       else "Stopped as you asked; the versions already saved stay.")}.get(run.stop_reason)  # fmt: skip
    if why:
        lines.append(why)
    return "\n".join(f"- {x}" if not x.startswith("- ") else x for x in lines)


def finish_new(run, extra: dict, repo, ctx, lang: str):
    """A new project's turn: the canvas gets the project's page (its first version, bound to the project), the
    project takes the page's title as its name. A project with no HTML page (a script, a library) stays in the
    Projet view only: the answer names its files."""
    from . import canvas_web, codegit_web

    token = str(extra.get("token") or "")
    files = _tree_text(repo)
    doc = page_doc(files, lang=lang)
    if doc is None:
        return run
    title = str(doc.get("title") or "")[:80]
    if title and not extra.get("attached"):
        meta = codegit_web.STORE.meta(token)
        meta["name"] = codegit_web.clean_name(title)
        codegit_web.STORE.write_meta(token, meta)
    p = turn.Plan(mode="create", kind="code", aid=str(extra.get("aid") or turn.new_aid()), version=1)
    canvas_web.emit_doc(ctx, p, doc, "final", lang, label=("Création" if lang != "en" else "Created"),
                        project=project_ref(extra, repo))  # fmt: skip
    run.canvas = {"aid": p.aid, "version": 1, "doc": doc, "project": project_ref(extra, repo),
                  "repairs": ["work loop: new project, page read from the repository"], "raw": ""}  # fmt: skip
    return run


def finish(run, loop, ctx, lang: str):
    """A finished loop: the canvas's new version and the answer, from the repository. A pause (confirmation,
    continuation) is returned as it is: the backend signs its state."""
    from . import canvas_web, codegit_web

    run.lang = lang
    if run.stop_reason in ("confirm", "continue"):
        return run
    extra, project = loop.extra, loop.project
    repo = codegit_web.STORE.open(extra["token"])
    base, head = project.get("base"), repo.ref()
    text = (run.answer or "").strip()
    run.answer = (text + "\n\n" if text else "") + summary(repo, project, run, lang)
    run.harness_answer = False
    run.chips = chips(project, lang)
    run.stop_reason = "answer"
    page = project.get("last_page") or {}
    if page.get("card") and (page.get("head") == head or not page.get("checked")):
        run.widgets = [*(getattr(run, "widgets", None) or []), dict(page["card"])]  # the last check, if still true
    if extra.get("new"):
        return finish_new(run, extra, repo, ctx, lang)
    if not base or not head or base == head:
        return run
    before, after = page_files(repo, base, head, list(extra.get("names") or []))
    changes = codefiles.diff(before, after)
    if not after or not changes:
        return run
    p = turn.Plan(mode="patch", kind="code", aid=str(extra.get("aid") or turn.new_aid()),
                  version=int(extra.get("version") or 1))  # fmt: skip
    code = codefiles.make_code(after)
    if extra.get("kit"):
        code["kit"] = extra["kit"]
    doc = {**(extra.get("meta") or {}), "kind": "code", "code": code}
    canvas_web.emit_doc(ctx, p, doc, "final", lang, label=str(extra.get("words") or "")[:80], changes=changes)
    version = p.version + 1
    run.canvas = {"aid": p.aid, "version": version, "doc": doc, "repairs": ["work loop: page read from the project"],
                  "raw": ""}  # fmt: skip
    return run
