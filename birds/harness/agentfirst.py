"""« L'agent a la main » (owner, 10/12/2026: « il faut que l'agent ait plus la main, comme dans Kimi Code »).

For Bird 35B, one agent loop per chat turn: the model gets the tool catalogue (its trained, native tool calls), picks
a tool, reads the result, picks the next, and goes on until it decides it is done. Nothing is pre-decided by the
words of the request:

- no module is called before the model (no « prefill »), no tool is withdrawn because a word matched (« tableau »
  no longer hides get_statistics), no router call decides the modules, the canvas or the team;
- the rule parsers (intents.py, opendata_intents.py …) give at most ONE line, « outil probable : get_statistics »,
  that the model may ignore (``hint``);
- the hard rules that stay are guards only: injection scan, egress, private data of a person (person.py), a
  rejected answer never replayed (correction.py), confirmations of side effects (guard.gate);
- the model keeps its own to-do list (``todo_write``, shown live as the plan card), lists what it can work with
  (``list_environment``), loads more tools when the catalogue is too long for one prompt (``search_tools``: the
  deferred tools of Claude Code / Kimi CLI), writes and edits text files by exact replacement (``write_file``,
  ``edit_file``) and opens a deck, document, sheet or web app in the canvas (``create_in_canvas``);
- a give-up while relevant tools were never tried is sent back once or twice with the list of those tools: the
  model decides what to try (a guard on the answer, never a call made for it);
- the person can steer mid-run (« Envoyer maintenant à l'agent »): their message is read between two steps.

The working method is in the system prompt (``METHOD``), like Kimi CLI's and Claude Code's, never in regexes. The
4B never runs this (``Autonomy.agent_first`` is off for it: its prompt stays byte for byte the trained one).

Ideas from Kimi CLI (MoonshotAI, Apache-2.0: SetTodoList, the steer between two steps) and Claude Code (deferred
tools loaded by a search); no code taken.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

LANGS = ("fr", "en")

# generations of one agent turn: a safety budget only (the turn's own time limit ends it first); the model decides
# when it is done
AGENT_STEPS = 40
# give-ups sent back with the tools never tried, per turn
GIVEUP_ROUNDS = 2
# the catalogue is shown whole up to this many characters of schemas; past it, the core tools are shown and the others
# are loaded by search_tools (BIRD_AGENT_DEFER=0|1 forces it off or on)
DEFER_CHARS = 24_000

# always shown: the tools most turns need (a search, data, a computation, a file, a chart, a mail)
CORE = ("web_search", "read_page", "read_file", "get_statistics", "make_chart", "run_python", "run_command",
        "make_document", "make_slides", "make_sheet", "draft_email", "get_weather", "convert_currency",
        "lookup_entity", "search_knowledge", "recall", "memory_lookup", "file_job")  # fmt: skip

# what an information give-up is sent back to try, in this order (after the hinted tools)
FALLBACKS = ("get_statistics", "web_search", "read_page", "lookup_entity", "run_python", "search_tools")

TEXT_EXT = (".md", ".txt", ".csv", ".tsv", ".json", ".html", ".htm", ".css", ".js", ".py", ".xml", ".yaml", ".yml",
            ".svg", ".ics", ".sql", ".sh")  # fmt: skip
FILE_CHARS = 400_000  # one text file written or edited
TODO_MAX = 20

METHOD = {
    "fr": (
        "Méthode de travail : tu as la main sur tes outils, comme un agent. Pour une demande en plusieurs étapes (chercher "
        "puis produire, ou plusieurs livrables), appelle d'abord todo_write avec ta liste de tâches, et mets-la à "
        "jour à chaque étape faite : la personne la voit en direct. Puis agis avec tes outils : appelle-en "
        "un, lis son résultat, choisis le suivant, et continue jusqu'à ce que la demande soit faite ; combine-les "
        "librement (données officielles, recherche web, lecture de page, calcul en Python, document, diapos, "
        "tableur, graphique, mail, canevas). Les chiffres viennent des résultats de tes outils, jamais de ta "
        "mémoire. Si un outil échoue ou ne trouve rien, essaie un autre outil pertinent (par exemple "
        "get_statistics pour des statistiques officielles après une recherche web qui échoue) ; ne dis « je ne peux "
        "pas » que lorsqu'aucun outil ne peut aider. Un modèle à remplir (budget, planning, suivi) demandé sans "
        "chiffres : remplis-le de valeurs d'exemple annoncées comme telles, avec ses formules (total), plutôt que de "
        "refuser. list_environment montre les fichiers, livrables et "
        "connecteurs de la conversation ; search_tools charge les autres outils de Bird. Une conversation simple, "
        "une traduction ou une question que tu sais traiter seul se répondent directement, sans outil. Avant de "
        "conclure, vérifie que tout ce qui est demandé est fait, puis réponds brièvement en disant ce que tu as fait."
    ),
    "en": (
        "Working method: you are in charge of your tools, like an agent. For a request with several steps (find then "
        "produce, or several deliverables), first call todo_write with your to-do list, and update it as each step "
        "is done: the person sees it live. Then act with your tools: call one, read its "
        "result, choose the next, and go on until the request is done; combine them freely (official data, web "
        "search, reading a page, Python, a document, slides, a spreadsheet, a chart, a mail, the canvas). Figures "
        "come from your tools' results, never from memory. When a tool fails or finds nothing, try another "
        "relevant tool (for instance get_statistics for official statistics after a failed web search); say « I "
        "cannot » only when no tool can help. A template to fill (budget, schedule, tracker) asked for without "
        "figures: fill it with example values labelled as such, with its formulas (total), rather than refuse. list_environment shows the conversation's files, deliverables and "
        "connectors; search_tools loads Bird's other tools. Small talk, a translation or a question you can handle "
        "alone are answered directly, with no tool. Before you finish, check that everything asked is done, then "
        "answer briefly and say what you did."
    ),
}

HINT = {
    "fr": "\n\n(Indice du harnais, à ignorer s'il ne convient pas : outil probable {tools}.)",
    "en": "\n\n(Harness hint, ignore it if it does not fit: likely tool {tools}.)",
}

GIVEUP_NOTE = {
    "fr": ("Avant de conclure que ce n'est pas possible : ces outils n'ont pas encore été essayés pour cette demande : "
           "{tools}. Essaie celui qui convient. Si aucun ne peut aider, réponds avec ce que tu as obtenu et dis "
           "d'où ça vient ; n'invente aucun chiffre."),
    "en": ("Before you conclude it cannot be done: these tools were not tried yet for this request: {tools}. Try the "
           "one that fits. If none can help, answer with what you got and say where it comes from; never make up a "
           "figure."),
}  # fmt: skip


GO_ON = {
    "fr": "Ta dernière réponse était vide. Continue : appelle l'outil suivant, ou réponds à la personne.",
    "en": "Your last reply was empty. Go on: call the next tool, or answer the person.",
}

FAILURE = {
    "fr": ("Erreur ({code}) : {what} {cause}. Si un autre outil peut donner cette information (une autre source "
           "officielle, la recherche web, une page à lire), essaie-le ; sinon dis-le en une phrase. N'invente "
           "aucune donnée de mémoire : ni chiffre, ni prévision, ni prix, ni adresse, ni date."),
    "en": ("Error ({code}): {what} {cause}. If another tool can give this information (another official source, the "
           "web search, a page to read), try it; otherwise say so in one sentence. Invent no data from memory: no "
           "figure, forecast, price, address or date."),
}  # fmt: skip


def failure_text(tool: str, code: str, lang: str) -> str:
    """What the model reads after a provider failure in agent-first mode (toolerrors.model_text's facts, without
    its « say it in one or two sentences »): try another tool, invent nothing. The card still offers « Réessayer »."""
    from birds.harness import toolerrors

    lg = "en" if lang == "en" else "fr"
    (cfr, _afr), (cen, _aen) = toolerrors._CAUSE[code]
    return FAILURE[lg].format(code=code, what=toolerrors.what(tool, lg), cause=cen if lg == "en" else cfr)


def enabled(cfg) -> bool:
    """The model's profile (``Config.agent_first``, Bird 35B), or BIRD_AGENT_FIRST=0|1 for an A/B arm. Never on a
    canvas generation (``canvas_sink``: the canvas's own pipeline)."""
    if getattr(cfg, "canvas_sink", None) is not None:
        return False
    forced = os.environ.get("BIRD_AGENT_FIRST", "").strip()
    if forced in ("0", "1"):
        return forced == "1"
    return bool(getattr(cfg, "agent_first", False))


def defer_on(tools: list[dict]) -> bool:
    forced = os.environ.get("BIRD_AGENT_DEFER", "").strip()
    if forced in ("0", "1"):
        return forced == "1"
    return sum(len(json.dumps(t, ensure_ascii=False)) for t in tools) > DEFER_CHARS


def _fn(name: str, description: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": props, "required": required, "additionalProperties": False}}}  # fmt: skip


def _short(desc: str, n: int = 70) -> str:
    first = re.split(r"(?<=[.:;])\s", str(desc or "").strip(), maxsplit=1)[0].rstrip(".:;")
    return first if len(first) <= n else first[: n - 1].rstrip() + "…"


def schemas(deferred: list[dict], canvas: bool) -> list[dict]:
    """The agent's own tools (META), after the product tools. ``deferred``: the schemas search_tools can load (their
    names and one line each are in its description); ``canvas``: create_in_canvas is offered (the web app)."""
    out = [
        _fn("todo_write", "Keep your to-do list for this request, shown live to the person as your plan: the whole "
                          "list each time, each item with a status pending | in_progress | done. Use it for work "
                          "of 3 steps or more and tick items as you go.",
            {"todos": {"type": "array", "maxItems": TODO_MAX, "items": {
                "type": "object", "additionalProperties": False, "required": ["text", "status"], "properties": {
                    "text": {"type": "string", "minLength": 1, "maxLength": 120},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "done"]}}}}}, ["todos"]),
        _fn("list_environment", "List what you can work with in this conversation, with ids: the files the person "
                                "attached, the files and deliverables Bird made, the deliverable open in the canvas, "
                                "the email draft shown, the person's connectors and knowledge bases, Bird's computer, "
                                "and the tools that can be loaded.", {}, []),
        _fn("write_file", "Write a text file (Markdown, CSV, HTML, JSON, code…) and hand it to the person as a "
                          "download. For a Word report, slides or a spreadsheet use make_document, make_slides or "
                          "make_sheet instead.",
            {"name": {"type": "string", "minLength": 1, "maxLength": 80, "description": "File name with its "
                                                                                       "extension, e.g. notes.md"},
             "content": {"type": "string", "maxLength": FILE_CHARS}}, ["name", "content"]),
        _fn("edit_file", "Change a text file by exact replacement: `old` must appear in the file exactly once (or "
                         "set replace_all). Works on the files you wrote and on the person's attached text files "
                         "(an edited copy is handed over). Read the file first (read_file).",
            {"path": {"type": "string", "minLength": 1, "maxLength": 200},
             "old": {"type": "string", "minLength": 1, "maxLength": 20_000},
             "new": {"type": "string", "maxLength": 60_000},
             "replace_all": {"type": "boolean"}}, ["path", "old", "new"]),
    ]  # fmt: skip
    if deferred:
        index = "; ".join(f"{t['function']['name']} ({_short(t['function'].get('description', ''))})"
                          for t in deferred)  # fmt: skip
        out.append(_fn("search_tools", "Load more of Bird's tools by keywords or exact names; once loaded you can "
                                       "call them. Tools you can load: " + index + ".",
                       {"query": {"type": "string", "maxLength": 200, "description": "Keywords (e.g. « carte "
                                  "restaurants », « entreprise SIREN ») or tool names, comma separated."}},
                       ["query"]))  # fmt: skip
    if canvas:
        out.append(_fn("create_in_canvas", "Open a new deliverable in Bird's canvas, beside the chat, where the "
                                           "person sees it built and edits it: a deck (slides), a document "
                                           "(report, letter, CV, course), a sheet (spreadsheet) or code (a web "
                                           "page, an app, a game). Give the request in full, with every fact and "
                                           "figure you gathered and its source. Your turn ends there: the canvas "
                                           "writes it.",
                       {"kind": {"type": "string", "enum": ["deck", "doc", "sheet", "code"]},
                        "request": {"type": "string", "minLength": 3, "maxLength": 12_000}},
                       ["kind", "request"]))  # fmt: skip
    return out


META = ("todo_write", "list_environment", "write_file", "edit_file", "search_tools", "create_in_canvas")


def split(tools: list[dict]) -> tuple[list[str], list[dict]]:
    """(names shown, schemas deferred) of the product tools offered this turn."""
    if not defer_on(tools):
        return [t["function"]["name"] for t in tools], []
    shown = [t["function"]["name"] for t in tools if t["function"]["name"] in CORE]
    rest = [t for t in tools if t["function"]["name"] not in CORE]
    return shown, rest


def hint(req: str, attached: bool, lang: str, allowed: set[str]) -> tuple[str, list[str]]:
    """One line naming the tool(s) the rule parsers would have chosen, as a hint the model may ignore; and those
    names. Never an argument, never a call, never a tool withdrawn."""
    names: list[str] = []
    try:
        from birds.harness import intents, opendata_intents

        found = opendata_intents.merge(intents.detect(req, attached, lang), req, attached, lang)
        for i in found:
            if i.tool in allowed and i.tool not in names:
                names.append(i.tool)
    except Exception:  # noqa: BLE001 - a hint never breaks a turn
        names = []
    names = names[:2]
    if not names:
        return "", []
    lg = "en" if lang == "en" else "fr"
    return HINT[lg].format(tools=", ".join(names)), names


# « je ne peux pas remplir le tableau », « la recherche est indisponible », "I was unable to": the answer says the work
# could not be done. A hint only: the guard below sends the model back with the tools it never tried, it decides
_CANNOT = re.compile(
    r"\bje\s+ne\s+(?:peux|parviens|r[ée]ussis|suis\s+pas\s+en\s+mesure)\b|\bje\s+n['’]arrive\s+pas\b|"
    r"\bimpossible\s+(?:de|d['’])\b|\bje\s+n['’]ai\s+pas\s+(?:pu|acc[eè]s|r[ée]ussi)\b|"
    r"\b(?:est|sont)\s+(?:actuellement\s+|momentan[ée]ment\s+)?(?:indisponibles?|inaccessibles?)\b|"
    r"\bi\s+(?:can(?:no|['’])t|cannot|could(?:\s+not|n['’]t)|was\s+unable|am\s+unable)\b|\bunable\s+to\b|"
    r"\b(?:is|are)\s+(?:currently\s+|temporarily\s+)?(?:unavailable|unreachable)\b|"
    # work announced and not done (« je réessaie dans un instant », "I'll try again"): the turn ends with the answer
    r"\bje\s+(?:r[ée]essaie|relance|reviens|vais\s+(?:r[ée]essayer|relancer|revenir|chercher|v[ée]rifier))\b|"
    r"\b(?:i['’]ll|i\s+will|let\s+me)\s+(?:try\s+again|retry|get\s+back|check\s+again)\b",
    re.I,
)


def gives_up(content: str, request: str) -> bool:
    """The answer gives up on the work (the harness's give-up and refusal checks, or ``_CANNOT``); never a decline
    for a reason of its own (refusal.declines), nor a question back."""
    from birds.harness import persist, refusal

    text = str(content or "").strip()
    if not text or text.endswith("?") or refusal.declines(text):
        return False
    return bool(persist.gives_up(text) or refusal.refuses(text, request) or refusal.insufficient(text)
                or _CANNOT.search(text[:1500]))  # fmt: skip


def untried(steps, available: set[str], hinted: list[str]) -> list[str]:
    tried = {s.tool for s in steps}
    out = []
    for name in (*hinted, *FALLBACKS):
        if name in available and name not in tried and name not in out:
            out.append(name)
    return out[:5]


def giveup_note(names: list[str], lang: str) -> str:
    return GIVEUP_NOTE["en" if lang == "en" else "fr"].format(tools=", ".join(names))


def steered(box, emit=None) -> list[str]:
    """The person's messages sent while Bird works (birds/canvas/work.py ``SteerBox``), each once, as their own words;
    the page is told which were read (« work_steer_seen »), so they never go back to its queue."""
    from birds.canvas.work import STEER_CHARS, unforge

    out, ids = [], []
    for item in box.take():
        sid = str(item.get("id") or "")
        text = unforge(str(item.get("text") or "")[:STEER_CHARS]).strip()
        if sid and text:
            ids.append(sid)
            out.append(text)
    if ids and callable(emit):
        try:
            emit({"type": "work_steer_seen", "ids": ids})
        except Exception:  # noqa: BLE001 - the page's view never breaks the turn
            pass
    return out


def todo_plan(todos: list[dict], lang: str, final: bool = False) -> dict:
    from birds.canvas.work import todo_plan as _plan

    return {**_plan(todos, lang), "final": bool(final)}


# ---------------------------------------------------------------- the agent's own tools


def call(agent, name: str, raw_args, gen: int, run, ctx):
    """Validate and run one of the agent's own tools: (Step, text for the model). Same record as ``Agent._call``."""
    from jsonschema import Draft202012Validator

    from birds.harness import guard
    from birds.harness.agent import Step

    t0 = time.monotonic()
    step = Step(generation=gen, tool=name, arguments=raw_args if isinstance(raw_args, dict) else {})
    hooks = agent.hooks
    schema = next((t["function"]["parameters"] for t in getattr(agent, "_meta", []) if t["function"]["name"] == name),
                  None)  # fmt: skip
    args = raw_args if isinstance(raw_args, dict) else {}
    err = None
    if schema is None:
        err = f"unknown tool '{name}'"
    else:
        errors = sorted(Draft202012Validator(schema).iter_errors(args), key=lambda e: len(list(e.absolute_path)))
        if errors:
            where = "/".join(str(p) for p in errors[0].absolute_path) or "arguments"
            err = f"invalid arguments for {name} ({where}): {errors[0].message[:160]}"
    if hooks.on_step_start:
        hooks.on_step_start(len(run.steps), name, args)
    if err:
        step.decision, step.error, result = "rejected", err, f"Error: {err}. Correct the call."
    else:
        try:
            result = _RUN[name](agent, args, run, ctx)
        except guard.ToolError as e:
            step.error, result = str(e), f"Error: {e}"
        except guard.Blocked as e:
            step.decision, step.error, result = "blocked", str(e), f"Error: blocked by the security policy ({e})."
        except Exception as e:  # noqa: BLE001 - a bug never crashes the run
            step.error = f"{type(e).__name__}: {guard.redact(str(e))[:200]}"
            result = f"Error: the tool failed ({type(e).__name__})."
    if ctx.step_info:
        step.info, ctx.step_info = {**dict(ctx.step_info), **(step.info or {})}, None
    step.seconds = round(time.monotonic() - t0, 3)
    agent.audit.log("tool_call", tool=name, arguments=guard.short_args(step.arguments), seconds=step.seconds,
                    chars=len(result), decision=step.decision, error=step.error)  # fmt: skip
    return step, result


def _todo(agent, args: dict, run, ctx) -> str:
    items = [{"text": " ".join(str(t.get("text") or "").split())[:120], "status": t.get("status") or "pending"}
             for t in (args.get("todos") or [])[:TODO_MAX] if str(t.get("text") or "").strip()]  # fmt: skip
    ctx.todos = items
    ctx.step_info = {"todo": {"done": sum(i["status"] == "done" for i in items), "total": len(items)}}
    if agent.hooks.on_plan and items:
        agent.hooks.on_plan(todo_plan(items, run.lang))
    left = [i["text"] for i in items if i["status"] != "done"]
    return (f"To-do list saved ({len(items) - len(left)}/{len(items)} done)."
            + (f" Next: {left[0]}." if left else " Everything is done: check, then answer."))  # fmt: skip


def _environment(agent, args: dict, run, ctx) -> str:
    from birds.harness import repair
    from birds.harness.config import python_on

    lines: list[str] = []
    ws = Path(ctx.workspace)
    mine = [f for f in repair.workspace_files(ws)]
    if mine:
        lines.append("Files of the conversation (read_file path): " + ", ".join(f'"{f}"' for f in mine[:40]))
    made = [*list(getattr(agent, "_job_names", None) or []), *ctx.files]
    if made:
        lines.append("Files Bird made: " + ", ".join(f'"{f}"' for f in dict.fromkeys(made)))
    art = getattr(agent, "_open_artifact", None)
    if art and art[0]:
        lines.append(f"Open deliverable: {art[0]}")
    if getattr(ctx, "active_draft", None):
        d = ctx.active_draft
        lines.append(f"Email draft shown: subject « {str(d.get('subject') or '')[:80]} », version "
                     f"{int(d.get('version') or 1)} (draft_email makes its next version)")  # fmt: skip
    if getattr(agent, "_canvas_ok", False):
        lines.append("Canvas: available (create_in_canvas: deck, doc, sheet, code)")
    conns = list(getattr(ctx, "connectors", None) or [])
    if conns:
        lines.append("Connectors: " + ", ".join(str(c.get("label") or c.get("host") or "?") for c in conns[:12]
                                                if isinstance(c, dict)))  # fmt: skip
    extras = list(getattr(agent, "extras", {}) or {})
    if extras:
        lines.append("Connector tools: " + ", ".join(extras[:30]))
    kb = getattr(ctx, "knowledge", None)
    if kb is not None:
        lines.append("Knowledge bases: attached (search_knowledge)")
    if getattr(ctx, "recall", None) is not None:
        lines.append("The person's own past conversations: available (recall)")
    if python_on(agent.cfg):
        lines.append("Bird's computer: available (run_python" + (", run_command" if "run_command" in agent._allowed()
                                                                  else "") + ")")  # fmt: skip
    dset = getattr(ctx, "deferred", None)
    if dset:
        lines.append("Tools to load with search_tools: " + ", ".join(sorted(dset)))
    return "\n".join(lines) if lines else "Nothing attached or made yet in this conversation."


def _clean_name(name: str) -> str:
    from birds.harness.tools.files import OUT_DIR  # noqa: F401 - the folder Bird hands files from

    base = Path(str(name)).name
    base = re.sub(r"[^\w.\- ]+", "", base, flags=re.UNICODE).strip().replace(" ", "-")[:80]
    return base


def _write(agent, args: dict, run, ctx) -> str:
    from birds.harness import guard
    from birds.harness.tools.files import OUT_DIR

    name = _clean_name(args["name"])
    if not name or not name.lower().endswith(TEXT_EXT) or name.startswith("."):
        raise guard.ToolError(f"a text file name with one of these extensions: {', '.join(TEXT_EXT)}")
    out = Path(ctx.workspace).resolve() / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    p = out / name
    text = guard.redact(str(args["content"]))
    p.write_text(text, encoding="utf-8")
    rel = p.relative_to(Path(ctx.workspace).resolve()).as_posix()
    if rel not in ctx.files:
        ctx.files.append(rel)
    ctx.step_info = {"file": {"name": name, "chars": len(text), "lines": text.count("\n") + 1}}
    return (f"File written and shown to the person as a download card: {name} ({text.count(chr(10)) + 1} lines). "
            f"edit_file path: \"{rel}\".")  # fmt: skip


def _edit(agent, args: dict, run, ctx) -> str:
    from birds.harness import guard
    from birds.harness.tools.files import OUT_DIR, safe_path

    root = Path(ctx.workspace).resolve()
    asked = str(args["path"]).strip().lstrip("/")
    p = safe_path(root, asked)
    if not p.is_file():
        alt = root / OUT_DIR / Path(asked).name
        if alt.is_file():
            p = alt
        else:
            raise guard.ToolError(f"file not found: {asked}. list_environment names the files.")
    if not p.name.lower().endswith(TEXT_EXT):
        raise guard.ToolError("only text files can be edited here (make_document / make_slides / make_sheet "
                              "write the office files again)")  # fmt: skip
    text = p.read_text(encoding="utf-8", errors="replace")
    old, new = str(args["old"]), str(args["new"])
    n = text.count(old)
    if n == 0:
        raise guard.ToolError("`old` was not found in the file: read it again (read_file) and copy the exact text")
    if n > 1 and not args.get("replace_all"):
        raise guard.ToolError(f"`old` appears {n} times: give more surrounding text, or set replace_all")
    text = text.replace(old, new) if args.get("replace_all") else text.replace(old, new, 1)
    if len(text) > FILE_CHARS:
        raise guard.ToolError("the file would be too long")
    out_dir = root / OUT_DIR
    target = p if out_dir in p.parents else out_dir / p.name  # the person's own file: an edited copy is handed over
    out_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    rel = target.relative_to(root).as_posix()
    if rel not in ctx.files:
        ctx.files.append(rel)
    ctx.step_info = {"file": {"name": target.name, "replaced": n if args.get("replace_all") else 1}}
    return f"Edited {target.name}: {n if args.get('replace_all') else 1} replacement(s); the new version is the " \
           f"download card. Path: \"{rel}\"."  # fmt: skip


def _search(agent, args: dict, run, ctx) -> str:
    dset = getattr(ctx, "deferred", None) or set()
    pool = [t for t in agent.tools if t["function"]["name"] in dset]
    q = str(args.get("query") or "").lower()
    names = {n.strip() for n in re.split(r"[,\s]+", q) if n.strip()}
    exact = [t for t in pool if t["function"]["name"] in names]
    if exact:
        hits = exact
    else:
        words = [w for w in re.findall(r"\w{3,}", q)]

        def score(t: dict) -> int:
            text = (t["function"]["name"] + " " + t["function"].get("description", "")).lower()
            return sum(w in text for w in words)

        ranked = sorted(((score(t), i, t) for i, t in enumerate(pool)), key=lambda x: (-x[0], x[1]))
        hits = [t for s, _, t in ranked if s > 0][:5]
    if not hits:
        return ("No tool matched. Tools you can load: " + ", ".join(sorted(dset))) if dset else \
            "Every tool is already loaded."  # fmt: skip
    out = []
    for t in hits:
        n = t["function"]["name"]
        dset.discard(n)
        props = (t["function"].get("parameters") or {}).get("properties") or {}
        out.append(f"- {n}: {t['function'].get('description', '')} Parameters: {', '.join(props)}.")
    ctx.step_info = {"loaded": [t["function"]["name"] for t in hits]}
    return "Loaded (you can call them now):\n" + "\n".join(out)


def _canvas(agent, args: dict, run, ctx) -> str:
    from birds.harness import guard

    if not getattr(agent, "_canvas_ok", False):
        raise guard.ToolError("the canvas is not available here: use make_document, make_slides or make_sheet")
    run.canvas_ask = {"kind": str(args["kind"]), "request": str(args["request"])[:12_000]}
    return "The canvas opens and builds it now."


_RUN = {"todo_write": _todo, "list_environment": _environment, "write_file": _write, "edit_file": _edit,
        "search_tools": _search, "create_in_canvas": _canvas}  # fmt: skip
