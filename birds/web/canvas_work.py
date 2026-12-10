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
"""

from __future__ import annotations

import dataclasses
import os
import re
import secrets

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


def _tools(token: str, lang: str, cfg, ctx, project_state: dict, live: dict):
    from . import codegit_tools, codegit_web

    def on_commit(sha: str) -> None:  # the page reloads the project at once (G9): the preview follows the work
        if ctx is not None:
            ctx.emit({"type": "project", "id": token, "head": sha})

    if ctx is not None:
        live["emit"] = ctx.emit  # a background task's card follows its state (« bg_task »)

    return codegit_tools.work_tools(codegit_web.STORE, token, lang=lang, cfg=cfg, on_commit=on_commit, live=live,
                                    state=project_state)  # fmt: skip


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
    tools = _tools(token, lg, agent.cfg, ctx, project_state, live)
    a = _loop_agent(agent, tools, lvl)
    if agent.hooks.on_reflexion:
        agent.hooks.on_reflexion({"level": lvl.key, "auto": not chosen})
    policy = workmod.WorkPolicy.for_cfg(agent.cfg, lg)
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
    extra = {"aid": p.aid, "version": p.version, "names": names, "words": words[:2000], "token": token,
             "meta": {k: v for k, v in (p.base or {}).items() if k != "code"},
             "kit": ((p.base or {}).get("code") or {}).get("kit"), "level": lvl.key,
             "steer": secrets.token_urlsafe(12)}  # fmt: skip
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
    tools = _tools(token, lg, agent.cfg, ctx, project_state, live)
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


def summary(repo, project: dict, run, lang: str) -> str:
    """What the harness saw this turn, in a few lines: files, versions, the last check, the to-do items left."""
    fr = lang != "en"
    base, head = project.get("base"), repo.ref()
    lines = []
    if base and head and base != head:
        ch = repo.changes(base, head)
        made = len(project.get("made") or [])
        lines.append(("Fichiers modifiés : " if fr else "Files changed: ") + codefiles.diff_text(
            [{"name": c["path"], "status": c["status"], "plus": c.get("plus", 0), "minus": c.get("minus", 0)}
             for c in ch], fr) + (f" ({made} version{'s' if made > 1 else ''} enregistrée{'s' if made > 1 else ''})"
                                  if fr else f" ({made} version{'s' if made != 1 else ''} saved)"))  # fmt: skip
    elif not (project.get("made") or []):
        lines.append("Aucun fichier modifié." if fr else "No file changed.")
    if check := workmod.check_line(project, lang):
        lines.append(check)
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
