"""The conversation's workbook, edited by the agent loop: ``edit_workbook`` (continuity of the element).

Owner's report, 11/12/2026 (production, Bird 35B Fast): « je voudrais apprendre le piano trouve moi des app » gave a
table (Application / Point fort / Prix indicatif, 5 rows), opened in Bird's spreadsheet beside the chat
(« Apprendre-le-piano », « v1 — Fichier d'origine », « 1 document en contexte »). « ajoute une ligne » then made
ANOTHER element: a new canvas « Tableau » (v1, 6 rows) while the spreadsheet still showed the 5 original rows.

Cause, read in the code (the live endpoint was paused that afternoon, so the two turns could not be replayed): a
table opened in the spreadsheet is a CSV kept with the conversation's documents (app.js « bird:table-workbook »).
On the next message the workbook planner (one short structured call, 4 s) is the only thing that can change it. When
that call answers « none », times out on the shared slot, or hands the turn over (``hooks.ToAgent``), the turn is
the agent loop's — and the loop was told nothing about the workbook and had no tool that changes it: its only ways to
« add a row » were create_in_canvas(kind=sheet), make_sheet or a table written as text. Hence a second element of
another kind, at version 1.

Fix at the root: the agent loop is told which workbook the conversation holds (``context_line``: its map, in A1) and
gets ``edit_workbook``, the workbook module's own typed operations (``ops.apply`` through ``hooks._do``). The result
is the workbook card with the applied patch: the page appends it to the SAME file's patch log (workbook.js), so the
grid beside the chat shows the next version of the same element, with its history (« Fichier d'origine », then
each change, each restorable) and its next-step chips. A refused patch is the tool's result, with the reason: the
model corrects and calls again. A new table of another kind is still the model's to make when the person asks for
one: ``no_new_table`` only sends the first such call of the turn back, once, with the facts.

Nothing here reads the person's words: the model chooses the tool and writes the operations."""

from __future__ import annotations

import copy
import json
import logging
import re
import threading
from pathlib import Path

from birds.harness import guard
from birds.harness.workbook.hooks import MAX_PATCHES
from birds.harness.workbook.model import TABULAR_EXT

log = logging.getLogger("bird.workbook")

_STATE: dict[str, dict[str, list]] = {}  # {workspace: {file: patch log}}, this process, newest last
_LOCK = threading.Lock()
MAX_STATES = 256
MAP_CHARS = 1500
NAME = "edit_workbook"

DESC = (
    "Change the table or workbook of the conversation that is open in Bird's spreadsheet (the context names it), in "
    "place: the SAME element gets its next version, the person sees the change on the grid and can undo it. Use it "
    "for any change of that table (a row, a column, a value, a formula, a sort, a format, a chart); never make "
    "another table for a change. For .xlsx files use the Office editor instead. Operations: add_rows "
    "{rows: [[cell, …], …]} (new rows under the table, one cell per column, in the columns' order); set_values "
    "{range, values: [[…]]}; set_formula {range, formula}; add_column {region, header, formula | values}; "
    "insert_rows / delete_rows {sheet, at, count}; insert_cols / delete_cols; sort_range {region, by: [{col, dir}]}; "
    "dedupe {region}; number_format {range, format}; style {range, bold, color, fill…}; cond_format; clear {range}; "
    "add_chart {data: \"A1:B5\" (ONE range as text: the label column then the number columns, header row "
    "included), type, title}; move_chart {sheet, index, from, at} (index and source cell from the map, destination in A1); "
    "add_sheet {name}; rename_sheet {name, new_name}; to_table; freeze; col_width. To hand the table over as a "
    "file (« exporte en Excel », with its charts and formulas), pass export: \"xlsx\" (or \"csv\") instead of "
    "operations: Bird writes the current version as that file. Ranges "
    "in A1 (A7:C7, with the sheet when there are several); formulas in English with commas, in A1 (=SUM(C2:C6)), "
    "written for the first row. Write real content in the cells you add (never a placeholder). The result is what "
    "Bird applied: tell the person only that."
)

CONTEXT = {
    "fr": ("le tableau « {name} » de la conversation est ouvert dans le tableur de Bird (version {v}) — {map}. Si ce "
           "message le change (ajouter une ligne ou une colonne, corriger, trier, formule, mise en forme), appelle "
           "edit_workbook avec son nom pour enregistrer une nouvelle version du même tableau. Pour le remettre en "
           "fichier Excel (graphiques compris), appelle edit_workbook avec export. Utilise {writer} "
           "uniquement si la personne demande un classeur Excel séparé"),
    "en": ("the table \"{name}\" of the conversation is open in Bird's spreadsheet (version {v}) — {map}. If this "
           "message changes it (add a row or a column, fix, sort, formula, format), call edit_workbook with its "
           "name to save the next version of the same table. To hand it over as an Excel file (charts included), "
           "call edit_workbook with export. Use {writer} only if the person requests a separate Excel workbook"),
}


# ---------------------------------------------------------------- what the conversation's workbook is, this turn


def note_state(workspace: Path, names: list[str], patches: dict | None) -> None:
    """Called by ``hooks.prepare`` for every turn whose conversation holds a tabular file: the files and the patch
    logs the browser sent are kept for the agent loop of the same request (which only has the workspace), so that
    it works on the workbook as the person sees it. In memory, keyed by the workspace (a web request has its own
    temporary one): nothing is written beside the person's files. Never raises."""
    try:
        files = {}
        for n in names:
            p = Path(workspace) / n
            if str(n).lower().endswith(TABULAR_EXT) and p.is_file():
                got = (patches or {}).get(n) or (patches or {}).get(p.name) or []
                # Preserve one overflow entry so replay can reject an overlong log.
                files[str(n)] = json.loads(json.dumps(got[:MAX_PATCHES + 1], default=str)) if isinstance(got, list) else []
        key = str(Path(workspace).resolve())
        with _LOCK:
            _STATE.pop(key, None)
            if files:
                _STATE[key] = files
                while len(_STATE) > MAX_STATES:
                    _STATE.pop(next(iter(_STATE)))
    except Exception:  # noqa: BLE001 - a note that cannot be kept: the turn goes on without the tool
        log.debug("workbook state not kept", exc_info=True)


def patch_count(workspace, name: str) -> int:
    """How many changes of the browser's patch log the person's workbook ``name`` carries this turn (its Classeur
    versions are 1 + that): the office tools number the next version of the same file after them. 0 when none."""
    try:
        with _LOCK:
            raw = dict(_STATE.get(str(Path(workspace).resolve())) or {})
        got = next((v for k, v in raw.items() if Path(str(k)).name.lower() == Path(str(name)).name.lower()), [])
        return len(got) if isinstance(got, list) else 0
    except Exception:  # noqa: BLE001
        return 0


def _files(workspace) -> dict[str, list]:
    try:
        root = Path(workspace).resolve()
        with _LOCK:
            raw = dict(_STATE.get(str(root)) or {})
        out = {}
        for n, patches in raw.items():
            p = (root / str(n)).resolve()
            # an .xlsx is the office tools' (officetools.py: the real file edited, a new version of the file);
            # this tool is for the tables the spreadsheet opened as text (CSV, TSV) and for .xlsm
            if root in p.parents and p.is_file() and str(n).lower().endswith(TABULAR_EXT) \
                    and not str(n).lower().endswith(".xlsx"):
                out[str(n)] = patches if isinstance(patches, list) else []
        return out
    except Exception:  # noqa: BLE001
        return {}


def on(ctx) -> dict | None:
    """{"name"} when the conversation holds a workbook the agent loop can change; None otherwise (the turn's
    catalogue is then byte for byte what it was)."""
    files = _files(getattr(ctx, "workspace", "") or "")
    if not files:
        return None
    return {"name": next(iter(files))}


def _state(ctx, asked: str = "", *, lang: str | None = None, writing: bool = False):
    """Replay the requested file. Reading a default map never authorizes writing an ambiguous target."""
    from birds.harness.workbook import audit as A
    from birds.harness.workbook import hooks

    files = _files(ctx.workspace)
    if not files:
        raise guard.ToolError("no workbook is open in this conversation")
    want = re.split(r"[\\/]", str(asked or "").strip())[-1].lower()
    # .xlsx belongs to the Office tools and was filtered out of files. A lone CSV is never a substitute.
    if want.endswith(".xlsx"):
        office = getattr(ctx, "office", None) or {}
        hint = ("Use read_file then edit_office_file on that .xlsx." if office.get("files")
                else "Check list_environment for the available files.")
        raise guard.ToolError("edit_workbook cannot edit an .xlsx. Nothing changed. " + hint)
    matches = [n for n in files if not want or Path(n).name.lower() == want]
    if not matches or (writing and len(matches) != 1):
        raise guard.ToolError("Supply the name of exactly one workbook. Nothing changed. Available files: "
                              + ", ".join(Path(n).name for n in files))
    rel = matches[0]
    lang = "en" if (lang or getattr(ctx, "lang", "fr")) == "en" else "fr"
    done = (getattr(ctx, "workbook_done", None) or {}).get(rel, [])
    patches = [*files[rel], *done]
    if len(patches) > MAX_PATCHES:
        raise guard.ToolError(hooks.HISTORY_FULL[lang])
    st, err = hooks.load(Path(ctx.workspace) / rel, Path(rel).name, patches, lang)
    if err:
        raise guard.ToolError(hooks.HISTORY_ERROR[lang])
    return st, A.run(st.book, st.map, lang), rel


def _writer(ctx) -> str:
    return "make_excel" if getattr(ctx, "docs_native", False) else "make_sheet"


def context_line(ctx, lang: str) -> str:
    """One fact for the turn's context note (agentfirst.context_note): the workbook open beside the chat and its
    map in A1. The model decides whether the message is about it."""
    from birds.harness.workbook.model import map_text

    try:
        st, findings, _rel = _state(ctx)
    except Exception:  # noqa: BLE001 - a workbook that cannot be read: no line, no tool misuse
        return ""
    lg = "en" if lang == "en" else "fr"
    name = " ".join(re.sub(r"[«»\"()\[\]<>{}]", " ", st.name).split())[:80]
    text = " ".join(map_text(st.map, findings, lg, max_chars=MAP_CHARS, a1=True).split())
    from .hooks import import_info

    notice = import_info(st, lg).get("import_notice", "")
    return (CONTEXT[lg].format(name=name, v=st.version, map=text[:MAP_CHARS], writer=_writer(ctx)) + " " + notice).rstrip()


def schema() -> dict:
    from birds.harness.workbook.ops import OPS

    op = {"type": "object", "required": ["op"], "additionalProperties": True,
          "properties": {"op": {"type": "string", "enum": ["add_rows", *OPS]},
                         "rows": {"type": "array", "minItems": 1, "maxItems": 200,
                                  "items": {"type": "array", "maxItems": 60}}}}  # fmt: skip
    return {"type": "function", "function": {"name": NAME, "description": DESC, "parameters": {
        "type": "object", "additionalProperties": False, "required": [], "properties": {
            "export": {"type": "string", "enum": ["xlsx", "csv"], "description": "Deliver the current version of "
                       "the table as a file (charts and formulas included in xlsx), without changing it."},
            "name": {"type": "string", "maxLength": 200, "description": "The workbook's file name (optional when "
                                                                        "the conversation holds one)."},
            "title": {"type": "string", "maxLength": 80, "description": "A few words naming the change."},
            "operations": {"type": "array", "minItems": 1, "maxItems": 20, "items": op}}}}}  # fmt: skip


# ---------------------------------------------------------------- the tool


def _expand_rows(st, ops: list) -> list:
    """add_rows {rows, region?} written as the workbook's own operations: the rows go right under the table's last
    data row (above its total row when it has one, which keeps summing them). A notation, not a decision."""
    from birds.harness.workbook.ops import PatchError, region_of
    from birds.harness.workbook.refs import cell_name

    out = []
    for op in ops:
        if not isinstance(op, dict) or op.get("op") != "add_rows":
            out.append(op)
            continue
        rows = [list(r) for r in op.get("rows") or [] if isinstance(r, list)]
        if not rows:
            raise guard.ToolError("add_rows needs rows: [[cell, …], …], one cell per column of the table")
        try:
            g = region_of(st, op["region"]) if op.get("region") else st.map.main_region()
        except PatchError as e:
            raise guard.ToolError(f"add_rows: {e}") from None
        if g is None:
            raise guard.ToolError("add_rows: the sheet has no table yet; use set_values {range, values} instead")
        width = g.c1 - g.c0 + 1
        if any(len(r) > width for r in rows):
            raise guard.ToolError(f"add_rows: the table has {width} columns ({', '.join(c.header for c in g.columns)}"
                                  "); give at most one cell per column")  # fmt: skip
        rows = [r + [""] * (width - len(r)) for r in rows]
        sheet = f"'{g.sheet}'!"
        first = g.r1 + 1
        if g.total_row and g.total_row > g.r1:
            first = g.total_row
            out.append({"op": "insert_rows", "sheet": g.sheet, "at": first, "count": len(rows)})
        rng = f"{sheet}{cell_name(first, g.c0)}:{cell_name(first + len(rows) - 1, g.c1)}"
        out.append({"op": "set_values", "range": rng, "values": rows})
    return out


def run(agent, args: dict, run_, ctx) -> str:
    from birds.harness.workbook import hooks, planner
    from birds.harness.workbook.model import map_text

    lang = "en" if getattr(run_, "lang", getattr(ctx, "lang", "fr")) == "en" else "fr"
    st, findings, rel = _state(ctx, args.get("name") or "", lang=lang, writing=True)
    if args.get("export") and not args.get("operations"):
        return _export(st, findings, str(args["export"]), lang, ctx)
    if not args.get("operations"):
        raise guard.ToolError("edit_workbook needs operations (a change) or export (\"xlsx\" or \"csv\"). "
                              "Nothing changed.")
    if len(st.history) >= MAX_PATCHES:
        raise guard.ToolError(hooks.HISTORY_FULL[lang])
    obj = {"intent": "edit", "patch": {"title": str(args.get("title") or "")[:80],
                                       "ops": _expand_rows(st, copy.deepcopy(list(args["operations"])))}}  # fmt: skip
    planner.a1_formulas(st, obj)
    plan, why = planner.check(st, obj)
    if not why:
        why = planner.dry_run(st, plan)
    if why:
        raise guard.ToolError(f"{why}. Nothing changed. The workbook: "
                              + " ".join(map_text(st.map, findings, lang, max_chars=MAP_CHARS, a1=True).split())
                              + ". Correct the operations and call edit_workbook again.")  # fmt: skip
    got = hooks._do(st, plan, findings, str(getattr(ctx, "request", "") or ""), lang, {"source": "agent"})
    card = got.card
    if card.get("error"):
        raise guard.ToolError(f"the change was refused: {card['error']}. Nothing changed; correct the operations.")
    if card.get("unchanged"):
        return f"Nothing to change: {card['unchanged']} is already as asked. The workbook was not modified."
    patch = card.get("patch") or {}
    ctx.widgets.append(card)
    if not patch.get("applied"):
        # a deletion or a large overwrite: the card shows the preview and the person says yes (never silently)
        return ("Not applied yet: this change removes or overwrites data, the card shows it and asks the person to "
                "confirm. Tell them so in one sentence.")
    done = getattr(ctx, "workbook_done", None)
    if done is None:
        done = ctx.workbook_done = {}
    done.setdefault(rel, []).append({**patch["ops"], "id": patch.get("id")})
    ctx.step_info = {**(getattr(ctx, "step_info", None) or {}),
                     "workbook": {"name": st.name, "version": st.version, "ops": len(plan["patch"]["ops"])}}  # fmt: skip
    return (f"Applied to « {st.name} », now version {st.version} (the same table, shown updated on the grid beside "
            "the chat with « Annuler »):\n" + "\n".join(f"- {x}" for x in patch.get("lines") or [])
            + "\nThe workbook now: " + " ".join(map_text(st.map, None, lang, max_chars=MAP_CHARS, a1=True).split())
            + "\nSay in one or two sentences what changed (these facts only); do not write the table again in the "
            "answer and make no other file.")  # fmt: skip


def _export(st, findings, fmt: str, lang: str, ctx) -> str:
    """The table as the person sees it (every change of the conversation, its charts) written as one file of the
    turn; the workbook card is shown again beside it. Live 16/12/2026: after a chart on a CSV, « exporte ce tableau
    en Excel avec le graphique » ended with « aucun de mes outils ne permet de générer un fichier .xlsx »."""
    from birds.harness.tools.files import OUT_DIR
    from birds.harness.workbook import export, hooks

    try:
        data, _mime, name, report = export.save(st, "csv" if fmt == "csv" else "xlsx", lang=lang)
    except Exception as e:  # noqa: BLE001 - a workbook that cannot be written: said, never a broken file
        raise guard.ToolError(f"the file could not be written ({type(e).__name__}). Nothing delivered.") from None
    out = Path(ctx.workspace).resolve() / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    path = out / name
    path.write_bytes(data)
    rel = path.relative_to(Path(ctx.workspace).resolve()).as_posix()
    if rel not in ctx.files:
        ctx.files.append(rel)
    card = hooks.base_card(st, findings, lang)
    if not any(isinstance(w, dict) and w.get("id") == card["id"] for w in ctx.widgets):
        ctx.widgets.append(card)
    charts = sum(len(getattr(ws, "_charts", []) or []) for ws in st.wb.worksheets) if fmt != "csv" else 0
    ctx.step_info = {**(getattr(ctx, "step_info", None) or {}),
                     "workbook": {"name": st.name, "version": st.version, "export": path.name, "charts": charts}}
    lost = ", ".join(sorted((report or {}).get("lost") or {}))
    return (f"File delivered: « {path.name} » (version {st.version} of « {st.name} », {len(st.book.sheets)} sheet(s)"
            + (f", {charts} chart(s) included" if charts else "") + (f"; not kept: {lost}" if lost else "")
            + "). The table itself is unchanged. Say so in one sentence; make no other file.")


def no_new_table(ctx, tool: str) -> None:
    """The first call of the turn that would build ANOTHER table (make_sheet) while a
    workbook is open and untouched is sent back once, with the facts; the model's second call stands (the person
    did ask for a new table or another format). A fact of the conversation, never the person's words."""
    if not getattr(ctx, "agent_first", False) or getattr(ctx, "workbook_warned", False):
        return
    if getattr(ctx, "workbook_done", None):
        return
    got = on(ctx)
    if not got:
        return
    ctx.workbook_warned = True
    raise guard.ToolError(
        f"the table « {Path(got['name']).name} » is already open in Bird's spreadsheet: {tool} would make a SECOND "
        "table of another kind and leave that one unchanged. If the person asks to change their table (a row, a "
        "column, a value, a formula), call edit_workbook: the same table gets its next version. If they ask "
        f"for a new, separate Excel workbook, call {_writer(ctx)}.")
