"""Office files really edited by the agent (Bird 35B): « everything as code », and typed operations by id.

Live 11/12/2026 (docs/measures/documents-2026-12-11.md, « before »): no tool edited an uploaded .pptx / .docx /
.xlsx. The model read a lossy text dump (468 characters for a 6-slide deck) and made a NEW Bird-styled file with
make_slides / make_document: table, picture, notes, master and theme lost, and an answer that claimed changes that
never happened. The in-place editors existed (birds/canvas/officemap.py, officecode.py) and were measured good on
10/12/2026, but only scripts imported them. This module wires them to the agent loop (agentfirst.py):

- ``read_file`` on an office file gives the structural map with ids (``read_map``), by pages for a big file;
- ``edit_office_file``: typed operations by id on the REAL file (officemap.apply), always available;
- ``run_office_script``: the model writes a Python script (python-pptx / python-docx / openpyxl) that the Bird
  Runner runs on the REAL file (« in.<ext> » → « out.<ext> »), reads the errors, fixes and runs again
  (officecode.check_code / validate); offered when a runner is configured.

Both end in ``deliver``: the HARNESS opens the result again and builds the change report (officemap.report: what
changed per slide / paragraph / cell, what was refused and why, what was preserved), writes the edited file as the
next VERSION of the person's file (« rapport-v2.docx »: the original and every earlier version stay, so any of them
can be restored), shows the report as a card (widget « officeedit ») and keeps the report on the turn. The final
answer is then built from those reports (``grounded_answer``): a sentence of the model that claims a change the
reports do not show is removed, and what was refused is always said.

Nothing here decides what the person wants: the model chooses the tool and writes the operations or the script."""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from birds.canvas import officecode, officemap
from birds.harness import guard

OFFICE_EXT = (".docx", ".pptx", ".xlsx")
MAX_BYTES = 20 * 1024 * 1024
MAX_VERSIONS = 99
SCRIPT_SECONDS = 60.0
CARD_CHANGES = 10  # lines of changes on the card (the file itself holds the rest)
ANSWER_CHANGES = 8  # and in the answer's own statement
CHECK_TOKENS = 200
CHECK_S = 8.0  # the claims check: one short structured call (BIRD_OFFICE_CHECK_S)
_VERSION = re.compile(r"^(?P<stem>.+?)-v(?P<n>[1-9]\d{0,1})$")
# made-data.js sends a sanitized 110-character stem, optionally followed by -vNN.
_REVIEW = re.compile(r"^(?:Modifie|Edit) « (\w[\w. -]{0,113}\.(?:docx|pptx)) »\.[ \t]*\r?$", re.M | re.I)
_REVIEW_END = ("Conserve le reste et fournis une nouvelle version modifiable.",
               "Preserve the rest and return a new editable version.")
_WHERE = (("bird_out",), (".bird_made",), ("",), ("pieces-jointes",))


# ---------------------------------------------------------------- the conversation's office files and their versions


def family(name: str) -> tuple[str, str, int]:
    """("rapport", ".docx", 3) of « rapport-v3.docx »; version 1 is the file as the person gave it (or as Bird first
    made it)."""
    p = Path(str(name))
    m = _VERSION.match(p.stem)
    return (m.group("stem"), p.suffix.lower(), int(m.group("n"))) if m else (p.stem, p.suffix.lower(), 1)


def _candidates(workspace: Path):
    """Every office file at hand, the newest place first: this turn's results (bird_out), the files Bird delivered
    in earlier turns as the browser sent them back (.bird_made/<turn>/, the newest turn first), the attachments."""
    from birds.harness.tools.actions import MADE_DIR
    from birds.harness.tools.files import OUT_DIR

    root = Path(workspace).resolve()
    dirs = [root / OUT_DIR]
    made = root / MADE_DIR
    if made.is_dir() and not made.is_symlink():
        dirs += sorted((d for d in made.iterdir() if d.is_dir()), key=lambda d: d.name, reverse=True)
    dirs += [root, root / "pieces-jointes"]
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            files = sorted(f for f in d.iterdir() if f.is_file() and not f.is_symlink()
                           and f.suffix.lower() in OFFICE_EXT and not f.name.startswith((".", "~$")))[:200]  # fmt: skip
        except OSError:
            continue
        for f in files:
            if root in f.resolve().parents:
                yield f


def versions(workspace: Path, name: str) -> dict[int, Path]:
    """{version: path} of the family of ``name`` (case aside), the newest copy of each version."""
    stem, ext, _ = family(name)
    out: dict[int, Path] = {}
    for f in _candidates(workspace):
        s, e, n = family(f.name)
        if s.lower() == stem.lower() and e == ext and n not in out:
            out[n] = f
    return out


def families(workspace: Path) -> list[dict]:
    """The office files of the conversation: [{"name" (the first version's), "latest" (its newest version's name),
    "versions": [1, 2, …]}]."""
    seen: dict[tuple, dict[int, Path]] = {}
    for f in _candidates(workspace):
        s, e, n = family(f.name)
        seen.setdefault((s.lower(), e), {}).setdefault(n, f)
    out = []
    for got in seen.values():
        first, last = got[min(got)], got[max(got)]
        out.append({"name": first.name, "latest": last.name, "versions": sorted(got)})
    return sorted(out, key=lambda x: x["name"].lower())


def has_office(workspace) -> bool:
    try:
        return next(_candidates(Path(workspace)), None) is not None
    except OSError:
        return False


def resolve(workspace: Path, asked: str) -> tuple[Path, int, dict[int, Path]] | None:
    """The file ``asked`` means: (path, its version, every version of its family). A name WITHOUT a version (the
    person's own file name) means its newest version, so that a follow-up edits what the last turn made and never
    silently starts again from the original; a name WITH one (« rapport-v2.docx ») means exactly that version (this is
    how an earlier version is restored). None when no office file of the conversation has that name."""
    name = re.split(r"[\\/]", str(asked or "").strip())[-1]
    if not name.lower().endswith(OFFICE_EXT):
        return None
    got = versions(workspace, name)
    if not got:
        return None
    _, _, n = family(name)
    explicit = bool(_VERSION.match(Path(name).stem))
    v = n if explicit and n in got else max(got) if not explicit else None
    return (got[v], v, got) if v is not None else None


def review_request(ctx) -> str:
    """Only the card's explicit FR/EN header in this user's turn, never an old message or a tool result."""
    text = (getattr(ctx, "request", "") or "").strip().replace("\r\n", "\n")
    match = _REVIEW.match(text)
    if not match and text.endswith(_REVIEW_END):
        # An existing composer draft is preserved before two newlines and the complete review block.
        match = _REVIEW.search(text)
        if match and not text[:match.start()].endswith("\n\n"):
            return ""
    return match[1] if match and len(family(match[1])[0]) <= 110 else ""


def _review_source(ctx, name: str) -> Path | None:
    """The selected card travels in .bird_made. It wins even over a stale homonym in bird_out."""
    from birds.harness.tools.actions import MADE_DIR

    made = Path(ctx.workspace).resolve() / MADE_DIR
    fallback = None
    for path in _candidates(ctx.workspace):
        if path.name.lower() != name.lower():
            continue
        if path.parent.parent == made:
            return path
        if fallback is None:
            fallback = path
    # A browser review never falls back to a project's attachment or a previous runner output.
    return None if made.is_dir() else fallback


def review_target(ctx) -> str:
    """The exact original selected in the editor, or '' when absent or not a review."""
    name = review_request(ctx)
    if name and (source := _review_source(ctx, name)):
        return source.name
    return ""


def review_error(name: str) -> guard.ToolError:
    return guard.ToolError(
        f"This review targets « {name} ». Use read_file and edit that original with path=\"{name}\" "
        "or a revision written from it in this turn. Do not create another file from scratch."
    )


def resolve_for(ctx, asked: str, *, write: bool = False) -> tuple[Path, int, dict[int, Path]] | None:
    """For an editor review a bare family name follows only the selected branch.

    Other files and earlier versions remain readable as references. All versions
    stay in the numbering map so a revision of v1 never overwrites an existing v2.
    """
    from birds.harness.tools.files import OUT_DIR

    selected = review_request(ctx)
    if not selected:
        got = resolve(ctx.workspace, asked)
        if got and got[0].suffix.lower() in OFFICE_EXT:
            # A kept workspace can still contain the original Bird delivery.
            # A browser edit reuses its name. Only an output from THIS turn wins.
            path, version, family_paths = got
            root = Path(ctx.workspace).resolve()
            outputs = getattr(ctx, "files", None) or []
            if (path.parent == root / OUT_DIR and path.relative_to(root).as_posix() not in outputs
                    and (source := _review_source(ctx, path.name))):
                family_paths[version] = source
                return source, version, family_paths
        return got
    name = re.split(r"[\\/]", str(asked or "").strip())[-1]
    stem, ext, original = family(selected)
    base, suffix, wanted = family(name)
    if (stem.lower(), ext) != (base.lower(), suffix):
        if write:
            raise review_error(selected)
        return resolve(ctx.workspace, asked)
    explicit = bool(_VERSION.match(Path(name).stem))
    if explicit and wanted != original and not write:
        return resolve(ctx.workspace, asked)
    source = _review_source(ctx, selected)
    if not source:
        raise guard.ToolError(f"The selected original « {selected} » is unavailable. Ask to reopen the exact file.")
    got = versions(ctx.workspace, selected)
    got[original] = source
    made = set(getattr(ctx, "files", None) or [])
    root = Path(ctx.workspace).resolve()
    allowed = {original}
    for version, path in got.items():
        if version > original and path.parent == root / OUT_DIR and path.relative_to(root).as_posix() in made:
            allowed.add(version)
    # The editor names the original in every request. Following the same path for
    # a second write must not discard the first correction. Explicit reads still
    # let the model compare against the original. Never pick an older turn's v2.
    if write and wanted == original and max(allowed) >= MAX_VERSIONS:
        raise guard.ToolError("this file already has 99 versions")
    v = wanted if explicit and not (write and wanted == original) else max(allowed)
    if v not in allowed:
        raise review_error(selected)
    return got[v], v, got


def context_families(ctx) -> list[dict]:
    """Do not show the model a newer, unrelated script as the basis for this revision."""
    if not review_request(ctx):
        return families(ctx.workspace)
    name = review_target(ctx)
    return [{"name": name, "latest": name, "versions": [family(name)[2]]}] if name else []


def original_context(ctx, path: Path, lang: str) -> str:
    """A previous delivery with no matching generator must be revised from its actual Office bytes."""
    from birds.harness.tools.actions import MADE_DIR

    if path.parent.parent != Path(ctx.workspace).resolve() / MADE_DIR:
        return ""
    if review_request(ctx) and getattr(ctx, "office", None):
        # Reuse the native writer's fingerprint check for the focused tool list.
        ctx.office["edit_original"] = path.name
    name = " ".join(re.sub(r"[«»\"()\[\]<>{}]", " ", path.name).split())[:120]
    tool = "make_word" if path.suffix.lower() == ".docx" else "make_deck"
    if lang == "en":
        return (f"To revise {name}, preserve manual edits. No matching source script. Read the actual file "
                f"with read_file and change it with edit_office_file. Do not regenerate it with {tool}.")
    return (f"Pour réviser {name}, conserve les retouches manuelles. Aucun script à jour. Lis le fichier réel "
            f"avec read_file et modifie-le avec edit_office_file. Ne le recrée pas avec {tool}.")


def _read(path: Path) -> bytes:
    if path.stat().st_size > MAX_BYTES:
        raise guard.ToolError("this file is larger than 20 MB")
    return path.read_bytes()


def _not_found(ctx, asked: str) -> guard.ToolError:
    names = [f["latest"] for f in families(ctx.workspace)]
    return guard.ToolError(f"no office file named « {asked} » in this conversation"
                           + (f" (office files here: {', '.join(names)})" if names else ""))  # fmt: skip


# ---------------------------------------------------------------- reading: the map


def _revision(version: int, data: bytes) -> str:
    # MCP calls can use different workspaces. Neither an mtime nor a path pins the bytes read.
    return f"v{version}-{hashlib.sha256(data).hexdigest()}"


_STALE = ("The Office file changed since the map was read. Nothing was saved. Read the current file again "
          "and review the requested changes against its new map before retrying with its base_revision.")


def _read_for_edit(src: Path, version: int, args: dict) -> bytes:
    data = _read(src)
    if "base_revision" in args and args["base_revision"] != _revision(version, data):
        raise guard.ToolError(_STALE)
    return data  # The exact bytes passed to officemap.apply or the runner.


def read_map(ctx, path: Path, version: int, got: dict[int, Path], start: int = 0, *, focus: dict | None = None) -> str:
    """What read_file gives for an office file: its map with ids (officemap.outline), one page of it."""
    head = f"{path.name} — version {version}" + (f" of {max(got)} (the newest is {got[max(got)].name})"
                                                 if version != max(got) else
                                                 f", the newest ({len(got)} version(s) kept)" if len(got) > 1 else "")
    if version == max(got) and version > 1 and 1 in got:
        # the person's own file stays in the conversation next to the versions made from it (audit MT-2,
        # 16/12/2026): a bare name reads the newest, so the model is told how to reach the original
        stem, ext, _ = family(path.name)
        head += (f". This is not the file as it was first attached or made: that one is version 1, read it with "
                 f"path=\"{stem}-v1{ext}\" when the person means their original file")
    how = ("Map of the real file, ids in brackets. To change it: edit_office_file (operations by id)"
           + (" or run_office_script (a Python script run on the file)" if _runner_on(ctx) else "")
           + "; never rebuild it with make_slides / make_document / make_sheet.")
    if path.suffix.lower() == ".xlsx":
        how += (" Preserve occupied cells when adding columns. For a percentage change over time, follow the "
                "time axis. Compare each requested series to its own previous value. Use 0.0% and leave an "
                "undefined base blank. Check the first result for each series.")
    try:
        data = _read(path)
        prefix = f"{head}\nbase_revision={_revision(version, data)}\n{how} Pass this base_revision with the edit.\n"
        # The transport truncates at max_result_chars. Page by complete map items
        # *before* that cut, reserving room for the untrusted-data note and cursor.
        cap = int(ctx.config.max_result_chars or 6000)
        room = cap - len(guard.wrap_untrusted(prefix, ctx.lang)) - 128
        if not focus:
            o = officemap.outline(data, path.name, start=start, max_chars=room)
        elif focus.keys() == {"slide"} and path.suffix.lower() == ".pptx":
            slide = focus["slide"]
            if type(slide) is not int or slide < 1:
                raise ValueError("use an integer slide number starting at 1")
            o = officemap.outline(data, path.name, start=start, max_chars=room, slide=slide)
        elif focus.keys() == {"sheet", "range"} and path.suffix.lower() == ".xlsx":
            from birds.canvas import office_range

            sheet, address = focus["sheet"], focus["range"]
            if not (isinstance(sheet, str) and 1 <= len(sheet) <= 31
                    and isinstance(address, str) and 2 <= len(address) <= 32):
                raise ValueError("provide a worksheet name and an A1 range such as B2:F12")
            o = office_range.outline(data, sheet, address, start=start, max_chars=room)
        else:
            raise ValueError("use slide for .pptx or sheet and range together for .xlsx")
    except ValueError as e:
        raise guard.ToolError(str(e)) from None
    if not start and focus and "slide" in focus and getattr(ctx, "vision", False) is True:
        from birds.harness import office_capture

        return office_capture.focused_read(ctx, data, focus["slide"], prefix + o["text"])
    return prefix + o["text"]


def _runner_on(ctx) -> bool:
    from birds.harness import runner

    return runner.configured(ctx.config)


# ---------------------------------------------------------------- the tools' schemas (agentfirst.schemas)

EDIT_DESC = (
    "Change the person's REAL Word / PowerPoint / Excel file in place, by operations on the ids of its map "
    "(read_file gives the map): the file keeps its template, styles, pictures, notes and formulas, and the result "
    "is a new version of the same file (the earlier ones stay). Use it for any change of an existing .docx, .pptx "
    "or .xlsx (attached, or made earlier); never rebuild such a file with make_slides / make_document / make_sheet. "
    "Operations: set_text {id, text} (a paragraph, a shape, a table cell such as t1.r2.c3, notes; lines split by "
    "\\n in a slide's text; an EXISTING row or cell, empty or not, is filled this way, never by adding a row); replace_text {find, replace, id?} "
    "(omit id only for the whole file; s2 targets visible slide 2 text, s2.notes targets only its notes, "
    "s2.3 targets one shape; use an explicit id per change in a multi-slide review; formatting kept); insert_after {id, "
    "text, style?} (.docx: a new paragraph after a paragraph or a table); insert_image {id, image, text?} "
    "(.docx: insert after p1 or t1, text is a caption. .pptx: place on the existing slide s2 in free space, "
    "text is alt text. Use the exact chat picture name, 'generated' for the latest generation or img1 for the "
    "first available picture. Never invent a photo or add a slide to change its style); delete {id} (a paragraph, a table row, a "
    "slide, a shape); insert_chart {id, table, kind: column|bar|line|stacked|pie|doughnut, title, columns?, "
    "first_row?, last_row?} (.docx: after p1 or t1; .pptx: NEW slide after s2). Supply the real source table id "
    "(t1 or s2.3). Row 1 headers, 1–12 data rows, columns [1,2,3] = labels then two series. Use only existing "
    "numbers. Exclude totals. Separate call after edits. Editable snapshot, not linked to future changes. "
    "For an existing .pptx chart use set_value {id: « s2.4!B3 » from read_file, value: number} for each "
    "changed point in the same call as text edits. This updates both the chart and its embedded workbook. "
    "add_slide {id: the slide it follows, title, bullets, notes?, layout?}; move_slide {id: « s3 »,"
    "position: its new number, 1 = first} (the slide and everything on it moves, the others keep their order); "
    "format_text {id: a paragraph « p1 » or a shape « s2.3 », bold?, italic?, align?: left|center|right|justify} "
    "(PowerPoint also accepts font, e.g. Georgia, and id s2 for all visible text on slide 2, excluding notes); "
    "set_theme {id: s2, background: RRGGBB} changes only slide 2. Always specify its id for a targeted edit. "
    "add_rows {id: a table "
    "or « Sheet! », rows: [[cells]]}; set_value {id: « Sheet!A1 » or a range « Sheet!F2:F41 », value, format?} (a "
    "formula is written for the FIRST cell with real A1 references, =AVERAGE(Ventes!B2:B4), and is filled down the "
    "range, its references shifting by themselves: never a template such as B{r}; format is an Excel number "
    "format: a share is the ratio =B2/$B$6 with format « 0.0% », an amount « #,##0 € »); set_format {id: a cell or "
    "a range, format}; add_chart {id: « Sheet!H2 » (where it is drawn), chart: column|bar (vertical)|hbar "
    "(horizontal)|line|pie|doughnut|area|stacked|stacked_area|percent_area|stacked_bar|percent_bar|percent_column|"
    "radar|radar_filled|combo (last series a line on the same scale)|scatter|bubble, values: one range "
    "(scatter: numeric X then Y column(s), bubble: numeric X, Y, positive sizes, include headers) "
    "« Ventes!B1:E13 » (one series per column) or several separated by commas, categories?: « Ventes!A2:A13 », "
    "title?} (Bird reads the cells: a header cell names its series and is never plotted, the labels beside the "
    "values become the categories; the report says the exact ranges used; a computed series such as a moving "
    "average or a trend is first a COLUMN of formulas, one per row, written with set_value on a range, and the "
    "chart then plots that column); add_sheet {id: « Name! »}; set_theme "
    "{colors: {accent1: RRGGBB, …}, background?: RRGGBB} (the theme of the file's template), or {theme: corporate "
    "(navy, vivid blue) | modern (slate grey, teal) | warm (brown, orange) | forest (greens)} for a deck Bird made "
    "(its map says « a deck made by Bird »: its slides and charts are painted again in that look). Each operation is applied or refused on its own: a "
    "refused one comes back with its reason while the others are done, so call again in the same turn with ONLY "
    "the corrected operations. The result is a report verified by Bird: tell the person only what it shows. An "
    "empty list of operations on « name-v2.ext » restores that version as the newest."
)
SCRIPT_DESC = (
    "« Everything as code »: write a complete Python script (python-pptx, python-docx or openpyxl; matplotlib and "
    "PIL for pictures) that Bird runs on its computer on the person's REAL file. The file is « in.<ext> » in the "
    "current folder; the script opens it, changes it and saves « out.<ext> » (same extension). Use it when the "
    "change needs logic or a layout the typed operations of edit_office_file do not have (a chart, shapes and "
    "arrows, a loop over many slides or rows, a computed table, conditional formatting, recolouring a template). "
    "In a workbook, a total, a share, an average or a forecast is written as a FORMULA in its cell (ws['B2'] = "
    "'=SUM(Ventes!B2:B13)'), never as a number computed by the script: the person's file must recalculate. "
    "No network, no other file. An error comes back with its last lines: fix the script and call again. The result "
    "is a new version of the same file with a report verified by Bird: tell the person only what it shows."
)


def schemas(runner_on: bool) -> list[dict]:
    """The office tools offered while the conversation holds an office file."""

    def fn(name, desc, props, required):
        return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
            "type": "object", "properties": props, "required": required, "additionalProperties": False}}}  # fmt: skip

    path = {"type": "string", "minLength": 1, "maxLength": 200,
            "description": "The file's name as list_environment and read_file give it."}  # fmt: skip
    revision = {"type": "string", "pattern": r"^v[1-9][0-9]?-[a-f0-9]{64}$",
                "description": "Copy base_revision from the file map. If it changed, reread the map before editing."}
    ops = {**officemap.OP_SCHEMA, "minItems": 0}
    out = [fn("edit_office_file", EDIT_DESC, {"path": path, "base_revision": revision, "operations": ops},
              ["path", "operations"])]
    if runner_on:
        out.append(fn("run_office_script", SCRIPT_DESC,
                      {"path": path, "base_revision": revision,
                       "code": {"type": "string", "minLength": 10, "maxLength": officecode.MAX_CODE}},
                      ["path", "code"]))  # fmt: skip
    return out


NAMES = ("edit_office_file", "run_office_script")

CONTEXT = {
    "fr": ("fichiers Office de la conversation : {files}. Pour en modifier un, lis son plan (read_file) puis "
           "edit_office_file{script} : le fichier réel est modifié sur place, une nouvelle version est rendue. Ne le "
           "refais jamais avec make_slides / make_document / make_sheet"),
    "en": ("Office files of the conversation: {files}. To change one, read its map (read_file) then "
           "edit_office_file{script}: the real file is changed in place and a new version is handed over. Never "
           "rebuild it with make_slides / make_document / make_sheet"),
}


def context_line(ctx, lang: str) -> str:
    """One fact for the turn's context note (agentfirst.context_note): which office files the conversation holds and
    which version is the newest. The model decides whether the message is about them."""
    fams = context_families(ctx)[:6]
    if not fams:
        return ""
    lg = "en" if lang == "en" else "fr"

    def one(f: dict) -> str:
        name = " ".join(re.sub(r"[«»\"()\[\]<>{}]", " ", f["name"]).split())[:120]
        if len(f["versions"]) == 1:
            return name
        first = ""
        if min(f["versions"]) == 1:
            # the bare name reads the newest version: say how the file as first given is read (audit MT-2)
            stem, ext, _ = family(f["name"])
            first = (f" ; le fichier d'origine, tel que joint ou créé en premier, se lit avec {stem}-v1{ext}"
                     if lg == "fr" else f"; the original file, as first attached or made, reads as {stem}-v1{ext}")
        return f"{name} (version {max(f['versions'])}, {len(f['versions'])} versions{first})"

    return CONTEXT[lg].format(files=", ".join(one(f) for f in fams),
                              script=(" ou run_office_script" if lg == "fr" else " or run_office_script")
                              if _runner_on(ctx) else "")  # fmt: skip


# ---------------------------------------------------------------- delivering a new version, with the harness's report


def _next_path(ctx, src: Path, got: dict[int, Path]) -> tuple[Path, int]:
    from birds.harness.tools.files import OUT_DIR

    stem, ext, current = family(src.name)
    n = max(got) + 1
    if ext == ".xlsx":
        # the person's workbook already changed in the Classeur (its card said « version 2, 3… »: the browser's
        # patch log, replayed on this copy by workbook/hooks._as_seen): the file's next version comes after those,
        # never a second « version 2 » (journey MB, 11/12/2026)
        from birds.harness.workbook import agenttool

        n = max(n, current + agenttool.patch_count(ctx.workspace, src.name) + 1)
    if n > MAX_VERSIONS:
        raise guard.ToolError("this file already has 99 versions")
    out = Path(ctx.workspace).resolve() / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    limit = 110 if review_request(ctx) else 80
    safe = re.sub(r"[^\w.\- ]+", "", stem, flags=re.UNICODE).strip()[:limit] or "document"
    return out / f"{safe}-v{n}{ext}", n


def deliver(ctx, src: Path, version: int, got: dict[int, Path], before: bytes, after: bytes, log: list[str],
            how: str, lang: str, script: str = "", *, asked: str | None = None) -> tuple[dict, str]:  # fmt: skip
    """The edited file written as the next version, opened again and compared with the version it came from: (the
    report entry kept on the turn, the text the model reads)."""
    if how == "script" and src.suffix.lower() == ".pptx":
        from birds.canvas import pptx_charts

        try:
            after = pptx_charts.reconcile(before, after)
        except ValueError as exc:
            raise guard.ToolError(f"The script's chart data could not be verified ({exc}). Nothing saved. "
                                  "Use read_file and edit_office_file with set_value on the chart point ids.") from None
    if how != "restore" and src.suffix.lower() == ".pptx" and before != after:
        from birds.canvas.mirror_notes import sync_notes

        after = sync_notes(before, after)
    rep = officemap.report(before, after, src.name, log)
    restored = how == "restore"
    if rep["same"] and not restored:
        entry = {"file": src.name, "name": got[min(got)].name, "version": version, "from": version, "how": how,
                 "report": rep, "delivered": False}  # fmt: skip
        _keep(ctx, entry)
        return entry, model_text(entry)
    path, n = _next_path(ctx, src, got)
    if asked is not None:
        # Also protect older clients and scripts that run without first requesting a map.
        # A restore copies the selected source into "after" and compares it to the latest file.
        current = resolve_for(ctx, asked, write=True)
        if current != (src, version, got) or _read(src) != (after if restored else before):
            raise guard.ToolError(_STALE)
    try:
        with path.open("xb") as target:
            target.write(after)
    except FileExistsError:
        raise guard.ToolError(_STALE) from None
    rel = path.relative_to(Path(ctx.workspace).resolve()).as_posix()
    if rel not in ctx.files:
        ctx.files.append(rel)
    entry = {"file": path.name, "name": got[min(got)].name, "version": n, "from": version, "how": how,
             "report": rep, "delivered": True, "path": rel, "versions": sorted([*got, n])}  # fmt: skip
    if script:
        # the script stays with the file (a later turn reads it, changes it and runs it again): a text file beside
        # the new version, travelling with the conversation's files like any deliverable
        sp = path.with_name(f"{path.stem}.script.txt")
        sp.write_text(guard.redact(script), encoding="utf-8")
        srel = sp.relative_to(Path(ctx.workspace).resolve()).as_posix()
        if srel not in ctx.files:
            ctx.files.append(srel)
        entry["script"] = sp.name
    _keep(ctx, entry)
    ctx.widgets.append(card(entry, lang))
    ctx.step_info = {**(getattr(ctx, "step_info", None) or {}),
                     "office": {"file": path.name, "version": n, "how": how, **rep["counts"],
                                "refused": len(rep["refused"])}}  # fmt: skip
    text = model_text(entry)
    if rep["kind"] == "pptx" and rep["facts"].get("charts") and not restored and not any(
        item["type"] == "chart" for item in rep["changes"]
    ):
        text += ("\nNo chart change verified. If values must change too, read_file on this version, "
                 "then edit_office_file with set_value on the chart point ids. Text and notes do not change a chart.")
    return entry, text


def _keep(ctx, entry: dict) -> None:
    reports = getattr(ctx, "office_reports", None)
    if reports is None:
        reports = ctx.office_reports = []
    reports.append(entry)


def _lost(rep: dict) -> list[dict]:
    return [p for p in rep["preserved"] if not p["kept"]]


def model_text(entry: dict) -> str:
    """The verified report as the model reads it (English, like every tool result)."""
    rep = entry["report"]
    lines = []
    if entry["delivered"]:
        lines.append(f"New version written and shown to the person as a download card: {entry['file']} (version "
                     f"{entry['version']}, made from version {entry['from']}; the earlier versions are kept).")
    else:
        lines.append(f"Nothing changed in {entry['file']}: no new version was written.")
    c = rep["counts"]
    lines.append(f"Verified by Bird by opening the result again: {c['changed']} item(s) changed, {c['added']} "
                 f"added, {c['removed']} removed.")
    for ch in rep["changes"][:20]:
        if ch["what"] == "changed":
            lines.append(f"- changed [{ch['id']}] ({ch['where']}): « {ch['before']} » -> « {ch['after']} »")
        elif ch["what"] == "added":
            lines.append(f"- added [{ch['id']}] ({ch['where']}, {ch['type']}): « {ch['after']} »")
        else:
            lines.append(f"- removed ({ch['where']}, {ch['type']}): « {ch['before']} »")
    more = sum(c.values()) - min(len(rep["changes"]), 20)
    if more > 0:
        lines.append(f"- … and {more} more")
    if rep["applied"]:
        lines.append("Applied: " + "; ".join(rep["applied"][:20]))
    if rep["refused"]:
        lines.append("REFUSED (not done): " + "; ".join(rep["refused"][:20]))
    if rep.get("values"):
        lines.append("Values of the formulas written, computed by Bird: " + "; ".join(
            x.removeprefix("values ") for x in rep["values"][:8]))  # fmt: skip
    if rep.get("warnings"):
        # (live 11/12/2026, second lot: a total filled down read B3:B14, B4:B15… and the summary was wrong without
        # a word; the model now reads what its formulas give and fixes them in the same turn)
        lines.append("CHECK THESE FORMULAS (written, but their values may not be what was asked; fix them now with "
                     "set_value if so): " + "; ".join(x.removeprefix("warning ") for x in rep["warnings"][:6]))
    kept = ", ".join(f"{p['what']} {p['after']}" for p in rep["preserved"] if p["kept"])
    lines.append(f"Preserved: {kept}." if kept else "")
    lost = _lost(rep)
    if lost:
        lines.append("LOST or changed: " + ", ".join(f"{p['what']} {p['before']} -> {p['after']}" for p in lost))
    if rep["refused"] and entry["delivered"]:
        # (live 11/12/2026: an edit refused for one formula ended the turn on « je corrige l'opération », no file)
        lines.append(f"The other operations ARE in {entry['file']}. Now, in this same turn, call edit_office_file "
                     "again with ONLY the refused operations, corrected as their reasons say (do not send the "
                     "applied ones again: they would be done twice). Never answer that you will correct it later: "
                     "the person only gets what this turn writes.")
    lines.append("Tell the person only what this report shows: never claim a change that is not listed, and say "
                 "plainly what was refused or lost.")
    return "\n".join(x for x in lines if x)


# ---------------------------------------------------------------- the tools


_MAKERS = {"make_slides": ".pptx", "make_deck": ".pptx", "make_document": ".docx", "make_sheet": ".xlsx"}


def no_rebuild(ctx, tool: str) -> None:
    """A file of this kind was edited in place in this turn: the tool that builds a NEW one is refused, with what to
    do instead. Live 11/12/2026 (Bird 35B, plan_strategique_verger.pptx): after edit_office_file had changed the
    title and added the slide, the model called make_slides « for the blue theme » — a second deck in Bird's own
    template, without the person's table, picture, notes or master, and the turn went to the canvas. A fact of the
    turn (what was edited), never the person's words."""
    ext = _MAKERS.get(tool)
    if ext in (".docx", ".pptx") and (selected := review_request(ctx)):
        raise review_error(selected)
    if not ext or not getattr(ctx, "agent_first", False):
        return
    name = next((e["name"] for e in getattr(ctx, "office_reports", None) or []
                 if str(e.get("name") or "").lower().endswith(ext)), "")  # fmt: skip
    if name:
        raise guard.ToolError(
            f"« {name} » is being edited in place in this turn (edit_office_file / run_office_script): {tool} "
            "would build a NEW file in Bird's own template and lose the person's. Make what is left on the real "
            "file (set_theme for colours and background, add_slide, add_rows, set_text, a script…), or tell the "
            "person plainly what could not be done.")


def third_party(run, ctx) -> bool:
    """Something else than the person's own attachments was read this turn, or an injection was flagged."""
    return bool(getattr(run, "flagged", False)) or len(getattr(ctx, "fetched", None) or []) > int(
        getattr(ctx, "own_reads", 0) or 0)


_AGAIN = ("Correct the operations as these reasons say and call edit_office_file again now, in this same turn: the "
          "person gets no file until a version is written, and « I will correct it » is not an answer.")


_SLIDE_NOTE = re.compile(r"^(?:Slide|Diapositive) ([1-9]\d{0,3}) — ", re.M)
# The editor's numbered instruction may mention notes simply to protect them.
# Remove only explicit preservation clauses, never an instruction concerning their contents.
_KEEP_NOTES = re.compile(
    r"\b(?:(?:sans (?:modifier|changer|toucher à)|ne (?:modifie[rz]?|change[rz]?) pas|"
    r"(?:conserve|garde|préserve)(?:r|z)?) les notes(?: (?:du présentateur|de présentation|de l['’]orateur))?"
    r"(?: (?:inchangées|intactes))?|"
    r"(?:without (?:changing|editing|modifying)|(?:do not|don['’]t) (?:change|edit|modify)|keep|leave|preserve) "
    r"(?:the )?(?:speaker )?notes(?: (?:unchanged|untouched|as is|intact))?)(?=\s*(?:[.,;!?]|\n|$))",
    re.I,
)


def _review_replacements(ctx, ops: list) -> list:
    """A missing replace_text id normally means the entire file, including speaker notes.
    In an editor request the numbered notes supply an explicit scope. Never apply
    an ambiguous list of replacements to every slide or pair it by operation order.
    """
    if not review_request(ctx).lower().endswith(".pptx"):
        return ops
    request = ctx.request.strip().replace("\r\n", "\n")
    # Ignore any draft left in the composer before the generated review block.
    headings = list(_SLIDE_NOTE.finditer(request, _REVIEW.search(request).end()))
    if not headings:
        return ops
    # A note can span several lines. Its scope ends at the next numbered one.
    ends = [h.start() for h in headings[1:]] + [len(request)]
    notes = [(h[1], request[h.end():end]) for h, end in zip(headings, ends, strict=True)]
    scoped = []
    for op in ops:
        if not isinstance(op, dict) or op.get("op") != "replace_text" or op.get("id"):
            scoped.append(op)
            continue
        targets = notes
        if len(notes) > 1:
            find, replacement = op.get("find"), op.get("replace")
            targets = [
                (n, text) for n, text in notes
                if all(isinstance(t, str) and t and t in text and re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", text)
                       for t in (find, replacement))
            ]
        if len(targets) != 1:
            raise guard.ToolError("Multiple slides were selected. Give each replace_text an explicit id from "
                                  "read_file (e.g. s2, s2.3 or s2.notes). No edit made.")
        n, text = targets[0]
        if re.search(r"\bnotes?\b", _KEEP_NOTES.sub("", text), re.I):
            raise guard.ToolError(f"Specify id=s{n}.notes for speaker notes or id=s{n} for visible text. No edit made.")
        scoped.append({**op, "id": "s" + n})
    return scoped


def edit(agent, args: dict, run, ctx) -> str:
    got = resolve_for(ctx, args.get("path", ""), write=True)
    if got is None:
        raise _not_found(ctx, args["path"])
    src, version, fam = got
    ops = list(args.get("operations") or [])
    before = _read_for_edit(src, version, args)
    if not ops:
        if review_request(ctx):
            raise guard.ToolError(f"Give operations on « {src.name} ». An empty review would restore an older file.")
        if version == max(fam):
            raise guard.ToolError("no operation given: nothing to change (give operations, or name an earlier "
                                  "version such as « name-v2.ext » to restore it)")  # fmt: skip
        entry, text = deliver(ctx, src, version, fam, _read(fam[max(fam)]), before, [f"restored version {version}"],
                              "restore", run.lang, asked=args["path"])  # fmt: skip
        return text
    ops = _review_replacements(ctx, ops)
    images = None
    if src.suffix.lower() in (".docx", ".pptx") and any(
        isinstance(op, dict) and op.get("op") == "insert_image" for op in ops
    ):
        from birds.harness import doccode

        images = doccode.insertion_images(ctx, ops)
    checks = [] if getattr(ctx, "agent_first", False) and src.suffix.lower() == ".xlsx" else None
    after, log = officemap.apply(before, src.name, ops, images=images, formula_checks=checks)
    if after is not None and checks:
        # A first review happens before publishing any part of the batch. Allow an intentional
        # blank input on an explicit repeat, never silently publish a broken reference.
        key = hashlib.sha256(before + json.dumps(ops, sort_keys=True).encode()).digest()
        broken = any(invalid for _, _, invalid in checks)
        if broken or getattr(ctx, "_ratio_review", None) != key:
            ctx._ratio_review = key
            after = None
            log = [f"refused {cell}: {why}" for cell, why, _ in checks]
            # Keep retry guidance in the tool error, not in the person's change report.
            log[-1] += (". How: No part of this batch was applied. Preserve the source columns. "
                        "For time series compare each series to its own previous value, not another column.")
            if not broken:
                log[-1] += " Only if the blank is an intentional future input, repeat the same operations."
    if after is None:
        # nothing was written: the reasons stay on the turn (the answer says what was not done, never a silence)
        _keep(ctx, {"file": src.name, "name": fam[min(fam)].name, "version": version, "from": version,
                    "how": "operations", "delivered": False,
                    "report": officemap.report(before, before, src.name, [x if x.startswith("refused") else
                                                                          f"refused {x}" for x in log])})  # fmt: skip
        raise guard.ToolError("nothing changed: " + "; ".join(log)[:900] + ". " + _AGAIN)
    if log and all(x.startswith("refused") for x in log):
        # (« name »: the family's first file, as for a delivered version, so that a refused attempt and the version
        # delivered after it are told as one file; live 11/12/2026: two statements, « -v2 n'a pas été modifié » then -v3)
        entry = {"file": src.name, "name": fam[min(fam)].name, "version": version, "from": version,
                 "how": "operations", "report": officemap.report(before, before, src.name, log), "delivered": False}  # fmt: skip
        _keep(ctx, entry)
        raise guard.ToolError("every operation was refused, nothing changed: " + "; ".join(log)[:900]
                              + ". The ids are those of the file's map (read_file). " + _AGAIN)  # fmt: skip
    _entry, text = deliver(ctx, src, version, fam, before, after, log, "operations", run.lang, asked=args["path"])
    return text


def script(agent, args: dict, run, ctx) -> str:
    """run_office_script: the model's script, checked (officecode.check_code), run on the Bird Runner on a copy of the
    real file, the result validated (officecode.validate) and compared with the original by the harness. An error
    is the tool's result: the model reads it, fixes its script and calls again (the loop is the model's)."""
    from birds.harness import runner

    if not runner.configured(ctx.config):
        raise guard.ToolError("Bird's computer is not available here: use edit_office_file (operations by id)")
    if third_party(run, ctx):
        # Security: a script is code. Once text from outside the conversation was read this turn (a web page, a
        # connector, a deliverable built from them) or an injection was flagged, the model may be repeating someone
        # else's instructions: the typed operations stay (they can only change the file's content by id), code does
        # not. The person's own attachments do not count (Agent._read_untrusted explains why).
        raise guard.ToolError("content from outside the conversation was read this turn: scripts are not run after "
                              "it. Use edit_office_file (operations by id) for this change.")  # fmt: skip
    got = resolve_for(ctx, args.get("path", ""), write=True)
    if got is None:
        raise _not_found(ctx, args["path"])
    src, version, fam = got
    ext = src.suffix.lower().lstrip(".")
    code = str(args["code"])
    problems = officecode.check_code(code)
    if problems:
        raise guard.ToolError("the script may not run: " + "; ".join(problems)[:600]
                              + f". Only {officecode.LIB[ext]}, the standard library and drawing modules; the "
                              f"file is in.{ext}, the result out.{ext}.")  # fmt: skip
    before = _read_for_edit(src, version, args)
    session = runner.session_of(ctx.config, ctx)
    t0 = time.monotonic()
    try:
        runner.put_file(ctx.config, session, f"in.{ext}", before)
        # a result of an earlier run must never be taken for this one's: the script itself removes nothing, so the
        # harness removes the output first (a missing file fails validation if the script saves nothing)
        runner.execute(ctx.config, f"import os\nif os.path.exists('out.{ext}'):\n    os.remove('out.{ext}')\n",
                       timeout=10.0, session=session)
        res = runner.execute(ctx.config, code, timeout=SCRIPT_SECONDS, session=session)
    except runner.RunnerError as e:
        raise guard.ToolError(f"Bird's computer could not run the script ({e}): use edit_office_file") from None
    out = guard.redact(str(res.get("stdout") or ""))[-600:]
    if res.get("exit_code") != 0 or res.get("timed_out"):
        err = guard.redact(str(res.get("stderr") or ""))[-1500:]
        raise guard.ToolError(("the script timed out" if res.get("timed_out") else "the script failed")
                              + f":\n{err}\nFix the script and call run_office_script again (the file is unchanged).")
    try:
        after = runner.get_file(ctx.config, session, f"out.{ext}")
    except runner.RunnerError:
        after = None
    bad = officecode.validate(after, ext)
    if bad:
        raise guard.ToolError(f"the script ran but its result is refused: {'; '.join(bad)[:400]}. It must save the "
                              f"changed file as out.{ext} in the current folder.")  # fmt: skip
    log = [f"script run in {time.monotonic() - t0:.1f} s"]
    entry, text = deliver(ctx, src, version, fam, before, after, log, "script", run.lang, script=code, asked=args["path"])
    if entry["delivered"] and out.strip():
        text += "\nThe script printed:\n" + out
    return text


RUN = {"edit_office_file": edit, "run_office_script": script}


# ---------------------------------------------------------------- the report in the person's words (FR / EN)

_W = {
    "fr": {"slide": "diapo", "sheet": "feuille", "table": "tableau", "body": "", "header": "en-tête",
           "footer": "pied de page", "deck": "présentation", "workbook": "classeur",
           "t.title": "titre", "t.text": "texte", "t.notes": "notes", "t.row": "ligne", "t.paragraph": "paragraphe",
           "t.picture": "image", "t.table": "tableau", "t.slide": "diapo", "t.group": "groupe", "t.chart": "graphique",
           "t.sheet": "feuille", "t.header": "en-tête", "t.footer": "pied de page", "t.shape": "forme",
           "t.deck": "thème", "t.theme": "thème", "t.workbook": "classeur",
           "added": "— ajout", "removed": "— suppression", "more": "… et {n} autre(s) changement(s)", "sep": " : ",
           "layout": "disposition « {name} »",
           "rows": "{n} lignes modifiées", "rows_added": "{n} lignes ajoutées",
           "p.slides": "diapos", "p.masters": "masque(s)", "p.layouts": "dispositions", "p.pictures": "image(s)",
           "p.tables": "tableau(x)", "p.groups": "groupe(s)", "p.charts": "graphique(s)", "p.notes": "notes",
           "p.paragraphs": "paragraphes", "p.headers": "en-tête(s)", "p.footers": "pied(s) de page",
           "p.sections": "section(s)", "p.styles": "styles", "p.headings": "titres", "p.sheets": "feuille(s)",
           "p.formulas": "formules", "p.merged": "fusion(s)", "p.names": "nom(s)", "p.rows": "lignes",
           "p.media": "média(s)", "p.theme": "thème", "p.background": "fond"},
    "en": {"slide": "slide", "sheet": "sheet", "table": "table", "body": "", "header": "header", "footer": "footer",
           "deck": "deck", "workbook": "workbook",
           "t.title": "title", "t.text": "text", "t.notes": "notes", "t.row": "row", "t.paragraph": "paragraph",
           "t.picture": "picture", "t.table": "table", "t.slide": "slide", "t.group": "group", "t.chart": "chart",
           "t.sheet": "sheet", "t.header": "header", "t.footer": "footer", "t.shape": "shape", "t.deck": "theme", "t.theme": "theme",
           "t.workbook": "workbook",
           "added": "— added", "removed": "— removed", "more": "… and {n} more change(s)", "sep": ": ",
           "layout": "layout « {name} »",
           "rows": "{n} rows changed", "rows_added": "{n} rows added",
           "p.slides": "slides", "p.masters": "master(s)", "p.layouts": "layouts", "p.pictures": "picture(s)",
           "p.tables": "table(s)", "p.groups": "group(s)", "p.charts": "chart(s)", "p.notes": "notes",
           "p.paragraphs": "paragraphs", "p.headers": "header(s)", "p.footers": "footer(s)",
           "p.sections": "section(s)", "p.styles": "styles", "p.headings": "headings", "p.sheets": "sheet(s)",
           "p.formulas": "formulas", "p.merged": "merged range(s)", "p.names": "name(s)", "p.rows": "rows",
           "p.media": "media", "p.theme": "theme", "p.background": "background"},
}  # fmt: skip
_SAID = {
    "fr": {"head": "**{file}** — version {version}, vérifiée par Bird en rouvrant le fichier (l'original et les "
                   "versions précédentes sont conservés) :",
           "restored": "**{file}** — la version {from_} est rétablie comme version {version}.",
           "same": "**{file}** n'a pas été modifié.",
           "refused": "Non fait :", "kept": "Conservé : {list}.", "lost": "Perdu ou modifié : {list}.",
           "script": "Script conservé : {name}.", "none": "aucun changement constaté dans le fichier"},
    "en": {"head": "**{file}** — version {version}, verified by Bird by opening the file again (the original and "
                   "the earlier versions are kept):",
           "restored": "**{file}** — version {from_} is restored as version {version}.",
           "same": "**{file}** was not changed.",
           "refused": "Not done:", "kept": "Preserved: {list}.", "lost": "Lost or changed: {list}.",
           "script": "Script kept: {name}.", "none": "no change found in the file"},
}  # fmt: skip
_REFUSED = re.compile(r"^refused (?P<what>.*?)(?:: (?P<why>.*))?$", re.S)


def _where(ch: dict, w: dict) -> str:
    kind, _, rest = str(ch["where"]).partition(" ")
    word = w.get(kind, kind)
    return f"{word} {rest}".strip() if word else ""


def change_items(rep: dict, lang: str, limit: int) -> list[dict]:
    """The report's changes as short items in the person's language: {"what": changed / added / removed / note,
    "lead" (where and what kind), "before", "after"}. A long run of rows changed in one sheet or table (a column
    filled down) is one item with one example; what does not fit is counted in a last « note » item."""
    w = _W["en" if lang == "en" else "fr"]
    out: list[dict] = []
    groups: dict[tuple, list[dict]] = {}
    for ch in rep["changes"]:
        groups.setdefault((ch["where"], ch["what"], ch["type"]), []).append(ch)
    for (_where_key, what, typ), chs in groups.items():
        t = w.get(f"t.{typ}", typ)
        if typ == "row" and len(chs) > 3:
            ex = chs[0]
            label = (w["rows_added"] if what == "added" else w["rows"]).format(n=len(chs))
            out.append({"what": "note", "lead": _where(ex, w), "before": "",
                        "after": f"{label} (ex. « {ex['after'] or ex['before']} »)"})  # fmt: skip
            continue
        for ch in chs:
            where = _where(ch, w)
            lead = f"{where}, {t}" if where and where.split(" ")[0] != t else where or t
            if what == "changed" and typ == "theme":
                out.append({"what": "note", "lead": t, "before": "", "after": _theme_delta(ch["before"], ch["after"], lang)})
            elif what == "changed" and typ in ("deck", "workbook"):
                continue  # the file's own line (its number of slides or sheets): the items below say what changed
            elif typ == "slide" and what != "changed":
                # a slide that came or went: its layout's name is what the map holds for it
                name = w["layout"].format(name=ch["after"] or ch["before"])
                out.append({"what": what, "lead": where, "before": name if what == "removed" else "",
                            "after": name if what == "added" else ""})  # fmt: skip
            elif what == "changed":
                before, after = _window(ch["before"], ch["after"])
                out.append({"what": what, "lead": lead, "before": before, "after": after})
            else:
                out.append({"what": what, "lead": lead, "before": ch["before"] if what != "added" else "",
                            "after": ch["after"] if what != "removed" else ""})  # fmt: skip
    if lang != "en":  # the map's word for an empty cell, in the person's language
        for it in out:
            it["before"], it["after"] = it["before"].replace("(empty)", "(vide)"), it["after"].replace("(empty)", "(vide)")
    total = sum(rep["counts"].values())
    shown_changes = len(rep["changes"])
    if len(out) > limit:
        hidden = len(out) - limit
        out = out[:limit] + [{"what": "more", "lead": "", "before": "",
                              "after": w["more"].format(n=hidden + max(0, total - shown_changes))}]  # fmt: skip
    elif total > shown_changes:
        out.append({"what": "more", "lead": "", "before": "", "after": w["more"].format(n=total - shown_changes)})
    return out


def _window(before: str, after: str, around: int = 28, short: int = 90) -> tuple[str, str]:
    """A long text changed in one place, shown as the place: what differs with a few words around it (« … Les
    équipes d'Acme comptent … » → « … Les équipes d'Orion comptent … »). Short texts are shown whole. Live
    11/12/2026: one « Acme → Orion » replacement filled the answer with eight whole paragraphs, twice each."""
    if max(len(before), len(after)) <= short:
        return before, after
    n = min(len(before), len(after))
    i = next((k for k in range(n) if before[k] != after[k]), n)
    j = next((k for k in range(n - i) if before[-1 - k] != after[-1 - k]), n - i)
    a0 = max(0, i - around)
    while a0 > 0 and not before[a0 - 1].isspace():  # start on a word
        a0 -= 1
        if i - a0 > around + 16:
            break

    def cut(t: str) -> str:
        end = min(len(t), len(t) - j + around)
        while end < len(t) and not t[end].isspace() and end - (len(t) - j) < around + 16:
            end += 1
        return ("… " if a0 > 0 else "") + t[a0:end].strip() + (" …" if end < len(t) else "")

    def first(t: str) -> str:  # several places changed: the first one stands for them
        end = min(len(t), i + around)
        while end < len(t) and not t[end].isspace() and end - i < around + 16:
            end += 1
        return ("… " if a0 > 0 else "") + t[a0:end].strip() + (" …" if end < len(t) else "")

    got = cut(before), cut(after)
    return got if max(map(len, got)) <= short else (first(before), first(after))


def change_lines(rep: dict, lang: str, limit: int) -> list[str]:
    """``change_items`` as lines of text (the answer's statement)."""
    w = _W["en" if lang == "en" else "fr"]
    out, sep = [], w["sep"]
    for it in change_items(rep, lang, limit):
        if it["what"] == "changed":
            out.append(f"{it['lead']}{sep}« {it['before']} » → « {it['after']} »")
        elif it["what"] == "added":
            out.append(f"{it['lead']} {w['added']}{sep}« {it['after']} »")
        elif it["what"] == "removed":
            out.append(f"{it['lead']} {w['removed']}{sep}« {it['before']} »")
        else:
            out.append(f"{it['lead']}{sep}{it['after']}" if it["lead"] else it["after"])
    return out


_SLOT = {"fr": {"accent": "couleur d'accent", "background": "fond", "dk": "couleur sombre", "lt": "couleur claire",
                "hlink": "couleur des liens", "folHlink": "couleur des liens visités"},
         "en": {"accent": "accent colour", "background": "background", "dk": "dark colour", "lt": "light colour",
                "hlink": "link colour", "folHlink": "visited link colour"}}  # fmt: skip


def _theme_delta(before: str, after: str, lang: str = "fr") -> str:
    """« couleur d'accent 1 #0B3D2E → #1F6FEB, fond #FFFFFF → #0B1F3A » from the report's « slot=RRGGBB » lists."""
    a = dict(re.findall(r"(\w+)=([0-9A-Fa-f]{6})?", before))
    b = dict(re.findall(r"(\w+)=([0-9A-Fa-f]{6})?", after))
    names = _SLOT["en" if lang == "en" else "fr"]

    def name(slot: str) -> str:
        m = re.fullmatch(r"(accent|dk|lt)(\d)", slot)
        return f"{names[m.group(1)]} {m.group(2)}" if m else names.get(slot, slot)

    d = [f"{name(k)} {('#' + a[k]) if a.get(k) else '—'} → {('#' + v) if v else '—'}" for k, v in b.items()
         if a.get(k) != v]  # fmt: skip
    return ", ".join(d) if d else f"« {after[:120]} »"


# the refusals of officemap.apply (the harness's own log lines, in English for the model) said in French to the
# person; a reason not listed here is shown as the log gives it
_REFUSED_FR = tuple((re.compile(rx, re.S), fr) for rx, fr in (
    (r"^\w+ on (?P<id>.+?): no such item in this file$", "{id} : cet élément n'existe pas dans le fichier"),
    (r"^insert_image on (?P<id>.+?): unknown chat picture.*$",
     "Image introuvable dans cette conversation. Joignez-la de nouveau ou précisez son nom."),
    (r"^add_slide after (?P<id>.+?): no such slide in this file$", "nouvelle diapo après {id} : cette diapo n'existe pas"),
    (r"^add_slide: too much text to fit, .*$",
     "Le texte dépasse la place disponible. Raccourcissez le titre ou répartissez les points sur plusieurs diapositives."),
    (r"^add_rows on (?P<id>.+?): choose a row without merged cells as the model$",
     "Pour insérer des lignes dans {id}, choisissez une ligne sans cellules fusionnées comme modèle."),
    (r"^add_rows on (?P<id>.+?): more values than columns in this table$",
     "La ligne à ajouter contient plus de valeurs que le tableau {id} ne compte de colonnes."),
    (r"^add_rows on (?P<id>.+?): the rows exceed Excel's sheet dimensions$",
     "Les lignes à ajouter dépassent les dimensions de la feuille {id}."),
    (r"^add_rows on (?P<id>.+?): the first row would write inside a merged cell$",
     "Sur la feuille {id}, la première ligne contient une cellule fusionnée. Indiquez une seule valeur pour cette cellule."),
    (r"^\w+ on (?P<id>.+?): cell text exceeds 32767 characters$",
     "{id} : le texte d’une cellule dépasse les 32 767 caractères acceptés par Excel."),
    (r"^\w+ on (?P<id>.+?): a cell contains characters Excel cannot store$",
     "{id} : une cellule contient des caractères qu’Excel ne peut pas enregistrer."),
    (r"^\w+ on (?P<id>.+?): a cell needs text, a finite number, true, false or null$",
     "{id} : une cellule doit contenir du texte, un nombre fini, une valeur logique ou rester vide."),
    (r"^replace_text (?P<q>« .*? »): this text is not in the file$", "{q} : ce texte n'est pas dans le fichier"),
    (r"^replace_text (?P<q>« .*? »): this text is in no text cell$", "{q} : ce texte n'est dans aucune cellule de texte"),
    (r"^replace_text (?P<q>« .*? »): this text is not in (?P<id>.+)$", "{q} : ce texte n'est pas dans {id}"),
    (r"^\w+ on (?P<id>.+?): no sheet (?P<s>« .*? ») in this file \(sheets: (?P<l>.*)\)$",
     "{id} : la feuille {s} n'existe pas (feuilles : {l})"),
    (r"^(?P<op>\w+): not an operation for a \.(?P<k>\w+) file$", "{op} : opération impossible sur un fichier .{k}"),
    (r"^\w+ on (?P<id>.+?): this paragraph was deleted by an earlier operation$",
     "{id} : ce paragraphe a été supprimé par une opération précédente"),
    (r"^\w+ on (?P<id>.+?): this paragraph holds a picture.*$", "{id} : ce paragraphe contient une image"),
    (r"^set_theme: this \w+ has no theme part$", "thème : ce fichier n'a pas de thème modifiable"),
    (r"^\w+ on (?P<id>.+?): (?P<f>« .*? ») is a template with .*$",
     "{id} : {f} est un modèle à compléter, pas une formule"),
    (r"^\w+ on (?P<id>.+?): (?P<f>« .*? ») is not a formula Excel can read.*$",
     "{id} : {f} n'est pas une formule lisible par Excel"),
    (r"^\w+ on (?P<id>.+?): (?P<f>« .*? ») has unbalanced parentheses.*$",
     "{id} : {f} a des parenthèses non fermées"),
    (r"^\w+ on (?P<id>.+?): (?P<f>« .*? ») calls (?P<fn>[\w.]+), which reaches outside the file.*$",
     "{id} : {f} appelle {fn}, qui sort du fichier ; Bird n'écrit pas cette formule"),
    (r"^\w+ on (?P<id>.+?): (?P<f>« .*? ») refers to another file or program.*$",
     "{id} : {f} lit un autre fichier ou un autre programme ; une formule ne lit que ce classeur"),
    (r"^format (?P<f>« .*? ») on (?P<id>.+?): not a number format.*$",
     "{id} : {f} n'est pas un format de nombre"),
    (r"^(?P<id>.+?): percentage references empty (?P<source>.+)$",
     "Le pourcentage en {id} utilise la cellule vide {source}."),
    (r"^(?P<id>.+?): percentage references missing worksheet (?P<source>.+)$",
     "Le pourcentage en {id} utilise la feuille {source}, absente du classeur."),
    (r"^(?P<id>.+?): circular reference to its own cell$",
     "La formule en {id} crée une référence circulaire."),
    (r"^add_chart at (?P<id>.+?): (?P<r>« .*? ») is not a range of this file.*$",
     "graphique en {id} : {r} n'est pas une plage du classeur"),
    (r"^add_chart at (?P<id>.+?): no number in (?P<r>.+)$",
     "graphique en {id} : aucune valeur numérique dans {r}"),
    (r"^operation (?P<n>\d+): (?P<why>.*)$", "opération {n} : {why}"),
    (r"^set_theme background.*$", "fond : ce fichier n'a pas de fond de thème modifiable"),
    (r"^set_theme theme=(?P<t>\w+): this look is for Bird presentations only$",
     "Le style « {t} » est réservé aux présentations Bird. Vous pouvez choisir les couleurs du thème."),
    (r"^set_theme theme=(?P<t>\w+): this deck was not made by Bird.*$",
     "style « {t} » : cette présentation n'a pas été faite par Bird (ses couleurs sont celles de son modèle)"),
    (r"^set_theme theme=(?P<t>\w+): a deck goes from a light look to the dark one.*$",
     "style « {t} » : passer d'un style clair au style sombre se fait en refaisant la présentation"),
    (r"^set_theme theme=(?P<t>\w+): the deck already has this look$", "style « {t} » : c'est déjà le style de la présentation"),
    (r"^move_slide (?P<id>.+?) to position (?P<n>\d+): the deck has (?P<k>\d+) slides$",
     "déplacer {id} en position {n} : la présentation n'a que {k} diapos"),
    # workbook/ops._first_row_check, as edit_office_file's set_value logs it (review 12/12/2026: shown in English)
    (r"^set_value on (?P<id>.+?): the formula is written for the first cell (?P<c>\w+) and filled down, but it reads "
     r"row (?P<r>\d+): write (?P<f>.+)$",
     "{id} : la formule est celle de la première cellule {c}, recopiée vers le bas, mais elle lit la ligne {r} "
     "(formule attendue : {f})"),
))  # fmt: skip


def refused_lines(rep: dict, lang: str = "en") -> list[str]:
    """What was refused and why, one line each, in the person's language."""
    out = []
    for r in rep["refused"]:
        # (« How: … » is the harness's advice to the model, not something the person has to read)
        m = _REFUSED.match(re.sub(r"\. How: .*$", "", r, flags=re.S))
        what = (f"{m.group('what')}: {m.group('why')}" if m and m.group("why") else m.group("what") if m else r).strip()
        line = ""
        if lang != "en":
            for rx, fr in _REFUSED_FR:
                got = rx.match(what)
                if got:
                    line = fr.format(**got.groupdict())
                    break
        out.append((line or (f"{m.group('what')} — {m.group('why')}" if m and m.group("why") else
                            re.sub(r"\. How: .*$", "", r, flags=re.S)))[:240])
    return out


def preserved_text(rep: dict, lang: str, kept: bool = True) -> str:
    w = _W["en" if lang == "en" else "fr"]
    bits = []
    for p in rep["preserved"]:
        if p["kept"] != kept or p["what"] in ("styles", "media", "rows", "paragraphs"):
            continue
        label = w.get(f"p.{p['what']}", p["what"])
        if kept:
            if p["after"] in (0, "", None):
                continue
            bits.append(f"{p['after']} {label}" if isinstance(p["after"], int) else f"{label} « {p['after']} »")
        else:
            bits.append(f"{label} {p['before']} → {p['after']}")
    return ", ".join(bits)


def statement(entry: dict, lang: str, limit: int = ANSWER_CHANGES) -> str:
    """What one edit really did, as the answer says it (built from the harness's report only)."""
    lg = "en" if lang == "en" else "fr"
    s, rep = _SAID[lg], entry["report"]
    if not entry["delivered"]:
        lines = [s["same"].format(file=entry["file"])]
    elif entry["how"] == "restore":
        lines = [s["restored"].format(file=entry["file"], from_=entry["from"], version=entry["version"])]
    else:
        lines = [s["head"].format(file=entry["file"], version=entry["version"])]
        changes = change_lines(rep, lg, limit)
        lines += [f"- {x}" for x in changes] or [f"- {s['none']}"]
    refused = refused_lines(rep, lg)
    if refused:
        lines.append("")
        lines.append(s["refused"])
        lines += [f"- {x}" for x in refused[:8]]
    if entry["delivered"] and entry["how"] != "restore":
        kept, lost = preserved_text(rep, lg), preserved_text(rep, lg, kept=False)
        if kept or lost:
            lines.append("")
        if kept:
            lines.append(s["kept"].format(list=kept))
        if lost:
            lines.append(s["lost"].format(list=lost))
    return "\n".join(lines)


def card(entry: dict, lang: str) -> dict:
    """The « officeedit » card (birds/web/static/officeedit.js): every word from the harness's report."""
    lg = "en" if lang == "en" else "fr"
    rep = entry["report"]
    return {"type": "officeedit", "lang": lg, "file": entry["file"], "name": entry["name"], "kind": rep["kind"],
            "version": entry["version"], "from": entry["from"], "how": entry["how"],
            "versions": entry.get("versions") or [], "counts": rep["counts"],
            "changes": [{"what": x["what"], "lead": x["lead"][:80], "before": x["before"][:160],
                         "after": x["after"][:160]} for x in change_items(rep, lg, CARD_CHANGES)],
            "refused": [x[:260] for x in refused_lines(rep, lg)[:6]],
            "kept": preserved_text(rep, lg)[:300], "lost": preserved_text(rep, lg, kept=False)[:300],
            **({"script": entry["script"]} if entry.get("script") else {})}  # fmt: skip


# ---------------------------------------------------------------- the final answer, grounded in the reports

CHECK_SYSTEM = (
    "You check an assistant's answer about a document it edited against the REPORT the system built by opening "
    "the edited file. The answer is given as numbered sentences. List the numbers of the sentences that state, "
    "as done, a change to the file that the report does not show (a change that is absent from the report, that "
    "the report lists as not done, or with figures or names that differ from the report). Sentences that only "
    "repeat what the report shows, give advice, ask a question or offer a next step are fine. Answer with one "
    'JSON object: {"unsupported": [numbers]}.'
)
CHECK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["unsupported"],
                "properties": {"unsupported": {"type": "array", "maxItems": 40,
                                               "items": {"type": "integer", "minimum": 1, "maximum": 60}}}}  # fmt: skip
_SENT = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÀ-ÝÉ«\"(\-*•\d])|\n+")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(str(text or "")) if s and s.strip()][:60]


def unsupported(agent, answer: str, said: str, deadline: float | None = None) -> list[int] | None:
    """The numbers (from 1) of the answer's sentences that claim a change the reports do not show, as one short
    structured model call decides; None when the call could not decide (then the model's text is not kept)."""
    import os

    from birds.harness.router import parse_raw, structured_extra, structured_kind
    from birds.render import prompt as render_prompt

    sents = sentences(answer)
    if not sents:
        return []
    llm, tok = getattr(agent, "llm", None), getattr(agent, "tok", None)
    if llm is None or tok is None:
        return None
    try:
        budget = float(os.environ.get("BIRD_OFFICE_CHECK_S") or CHECK_S)
    except ValueError:
        budget = CHECK_S
    end = time.monotonic() + budget
    if deadline is not None:
        end = min(end, deadline)
    try:
        kind = structured_kind(llm, deadline=end)
        user = "REPORT:\n" + said[:6000] + "\n\nANSWER:\n" + "\n".join(f"{i}. {s[:400]}" for i, s in enumerate(sents, 1))
        p = render_prompt(tok, [{"role": "system", "content": CHECK_SYSTEM}, {"role": "user", "content": user}], [],
                          False)  # fmt: skip
        prefix = '{"unsupported":'
        if not kind:
            p += prefix
        out = llm.generate(p, CHECK_TOKENS, ["<|im_end|>", "<|endoftext|>"], deadline=end,
                           extra={"temperature": 0, **structured_extra(kind, CHECK_SCHEMA)})  # fmt: skip
        obj = parse_raw(out.get("text") or "", "" if kind else prefix)
    except Exception:  # noqa: BLE001 - no verdict: the caller keeps the harness's statement only
        return None
    got = obj.get("unsupported") if isinstance(obj, dict) else None
    if not isinstance(got, list):
        return None
    return sorted({int(n) for n in got if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(sents)})


def _numeric_edit(change: dict, lang: str) -> tuple[int, str] | None:
    """Prefer a changed input over recalculated totals in a multi-file receipt."""
    before, after = change["before"], change["after"]
    if "…" in before or "…" in after:
        return None  # truncated rows cannot reliably be aligned
    old, new = before.split("|"), after.split("|")
    if len(old) != len(new):
        return None
    for a, b in zip(old, new, strict=True):
        a, b = a.strip(), b.strip()
        if a == b:
            continue
        left, right = a.rpartition(" (= "), b.rpartition(" (= ")
        formula = a.startswith("=") and left[:2] == right[:2] and left[1] and a.endswith(")") and b.endswith(")")
        if formula:
            a, b = left[2][:-1], right[2][:-1]
        if not all(re.fullmatch(r"-?(?:0|[1-9]\d{0,14})(?:\.\d+)?", x) for x in (a, b)):
            return None
        if a == b:
            return None
        key = old[0].strip()
        label = f" · {key}" if old[0] == new[0] and 0 < len(key) <= 24 and not key.startswith("=") else ""
        sheet = change["where"].removeprefix("sheet ")

        def display(value: str) -> str:
            whole, _, digits = value.partition(".")
            grouped = f"{int(whole):,}" if whole != "-0" else whole
            if lang != "en":
                grouped = grouped.replace(",", " ")
            return grouped + (("." if lang == "en" else ",") + digits if digits else "")

        return (2 if formula else 0), f"{sheet}{label} · {display(a)} → {display(b)}"
    return None


def _highlights(entry: dict, lang: str) -> str | None:
    """Give the reader a few concrete examples, retaining full evidence for the claims check."""
    rep = entry["report"]
    if (not entry["delivered"] or entry["how"] == "restore" or rep["refused"]
            or any(not p["kept"] for p in rep["preserved"])
            or rep["counts"]["added"] or rep["counts"]["removed"] or rep["counts"]["changed"] < 4):
        return None
    examples = []
    for change in rep["changes"]:
        typ = change["type"]
        if typ == "row" and rep["kind"] == "xlsx":
            if edited := _numeric_edit(change, lang):
                examples.append(edited)
        elif typ in ("chart", "title", "text") and rep["kind"] == "pptx":
            left, right = _window(change["before"], change["after"], around=16, short=56)
            if left and right and left != right:
                w = _W["en" if lang == "en" else "fr"]
                examples.append((0 if typ == "chart" else 1, f"{_where(change, w)} · {left} → {right}"))
    if not examples:
        return None
    head = f"**{entry['file']}** · version {entry['version']}"
    count = rep["counts"]["changed"]
    note = (f"Highlights from {count} changes found on reopening" if lang == "en"
            else f"Aperçu des {count} modifications relevées à la réouverture")
    lines = [text for _, text in sorted(examples, key=lambda x: x[0])[:3]]
    return "\n".join([head, note, *(f"- {line}" for line in lines)])


def grounded_answer(agent, content: str, ctx, lang: str, deadline: float | None = None) -> tuple[str, dict]:
    """The final answer of a turn that edited office files: the harness's statement of each edit (applied, refused,
    preserved), then the model's own words, each sentence kept only if the reports support it (``unsupported``). No
    verdict (no model, a timeout): the statement alone. Returns (answer, {"kept", "removed", "checked"})."""
    reports = [e for e in getattr(ctx, "office_reports", None) or []]
    if not reports:
        return content, {}
    # One statement per file. A successful retry supersedes earlier attempts, but a failed follow-up
    # cannot be hidden behind the last usable version (including after a pause and resume).
    last: dict[str, dict] = {}
    refused: dict[str, list[str]] = {}
    for e in reports:
        key = e["name"].lower()
        if e["delivered"] or key not in refused:
            refused[key] = []
        if e["delivered"] or key not in last or not last[key]["delivered"]:
            last[key] = e
        refused[key] += [r for r in e["report"]["refused"] if r not in refused[key]]
    blocks, evidence = [], []
    for key, e in last.items():
        rep = {**e["report"], "refused": refused[key]}
        item = _whole_turn(ctx, [x for x in reports if x["name"].lower() == key], {**e, "report": rep})
        full = statement(item, lang)
        evidence.append(full)
        blocks.append((_highlights(item, lang) if len(last) > 1 else None) or full)
    said = "\n\n".join(blocks)
    content = _without_copy(content)
    sents = sentences(content)
    info = {"checked": False, "kept": 0, "removed": 0}
    bad = unsupported(agent, content, "\n\n".join(evidence), deadline) if sents else []
    if bad is None:
        return said, {**info, "removed": len(sents)}
    info["checked"] = True
    keep = [s for i, s in enumerate(sents, 1) if i not in set(bad)]
    info.update(kept=len(keep), removed=len(bad))
    own = _rejoin(content, keep) if bad else content.strip()
    return (said + ("\n\n" + own if own else "")).strip(), info


def _whole_turn(ctx, entries: list[dict], last: dict) -> dict:
    """A file delivered more than once in the turn (a first call, then the corrected operations: versions 3 and 4)
    is told as ONE edit, from the version the turn started with to the last one, by opening both again. Live
    11/12/2026, second lot: the answer told version 4's one cell and said nothing of the two charts of version 3."""
    done = [x for x in entries if x.get("delivered") and x.get("how") != "restore"]
    if len(done) < 2 or not last.get("delivered") or last.get("how") == "restore":
        return last
    try:
        got = versions(ctx.workspace, last["name"])
        first = min(int(x["from"]) for x in done)
        before, after = _read(got[first]), _read(got[int(last["version"])])
        log = [ln for x in done for ln in x["report"]["applied"]] + list(last["report"]["refused"])
        return {**last, "from": first, "report": officemap.report(before, after, last["name"], log)}
    except Exception:  # noqa: BLE001 - a version that cannot be read again: the last edit's own report stands
        return last


_COPY = re.compile(r"^\*\*[^*\n]{1,120}\.(?:pptx|docx|xlsx)\*\* (?:—|n'a pas|was not)|^(?:"
                   + "|".join(re.escape(v[k].split("{")[0].strip()) for v in _SAID.values()
                              for k in ("kept", "lost", "refused", "script")) + ")")


def _without_copy(content: str) -> str:
    """The model's words without its copy of the tool's report (the head line « **file** — version N, vérifiée… »
    with its items, « Conservé : … »): the harness's statement already opens the answer, and the copy said the same
    edit a second time in other words (live 11/12/2026, deck A, turn 2: two reports of one version)."""
    return "\n\n".join(p for p in re.split(r"\n\s*\n", content or "") if not _COPY.match(p.strip())).strip()


def _rejoin(content: str, keep: list[str]) -> str:
    """The kept sentences in their order, a list item on its own line."""
    out = ""
    for s in keep:
        out += ("\n" if s.startswith(("-", "*", "•")) or re.match(r"\d+[.)]\s", s) else " " if out else "") + s
    return out.strip()


def ensure_statement(answer: str, ctx, lang: str) -> str:
    """A turn that did not end on an answer of the model (time, steps): what was really done is still said."""
    if not getattr(ctx, "office_reports", None):
        return answer
    said, _ = grounded_answer(None, "", ctx, lang)
    return (str(answer or "").strip() + "\n\n" + said).strip() if said not in str(answer or "") else answer


def state(ctx) -> list:
    """The turn's reports as plain JSON (a run paused on a confirmation keeps them)."""
    return json.loads(json.dumps(getattr(ctx, "office_reports", None) or [], ensure_ascii=False, default=str))
