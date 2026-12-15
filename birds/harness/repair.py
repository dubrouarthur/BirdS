"""Repairs between the model's output and a tool call, for the mistakes a 4B model makes in multi-step tasks.

Three layers, all deterministic, none calls the model:

* ``salvage_calls``: a call the trained parser (birds.parse) cannot read. The JSON form a small model falls back to
  (``<tool_call>{"name": …, "arguments": …}</tool_call>``, sometimes followed by text), a bare JSON call or a
  fenced one, or a Python-style ``read_file(path="x")`` line, when the output is essentially that call (never a
  code example in an answer, never when the request asks for code). Only names of tools offered on this turn are
  taken, so a sentence that merely mentions a tool is never run.
* ``resolve_tool``: an invented tool name with an obvious meaning (``google_search``, ``send_email``,
  ``create_presentation``) becomes the offered tool; anything else stays unknown and is refused as before.
* ``repair_args``: argument names a model uses instead of the trained ones (``q``, ``link``, ``file``, ``recipient``,
  ``headers``…), a wrapper object (``{"arguments": {...}}``), a French tone (« formel »), and defaults the request
  makes obvious (an empty search query is the user's own words; a mail with no subject gets its first line).
  ``read_file`` on a name that is not in the workspace is matched to the one attached file it clearly means.

Every repair is a note on the step (``Step.repairs``), as for birds.harness.coerce; validation still runs after.
"""

from __future__ import annotations

import ast
import difflib
import json
import re
from pathlib import Path

from birds.harness.coerce import parse_json_like

# ---------------------------------------------------------------- tool names

# invented names seen on small models (and in other agent frameworks a model may have read about)
TOOL_ALIASES = {
    "web_search": "search google_search bing_search search_web websearch internet_search browse_search "
    "search_internet duckduckgo_search recherche recherche_web chercher",
    "read_page": "fetch fetch_url open_url browse read_url get_page read_webpage open_page visit_page scrape "
    "read_web_page browse_page lire_page",
    "read_file": "open_file read_document file_read read lire_fichier load_file get_file read_pdf read_attachment",
    "draft_email": "send_email email write_email compose_email create_email draft_mail send_mail mail "
    "create_draft envoyer_mail rediger_mail",
    "make_slides": "create_presentation make_presentation create_slides slides make_deck create_deck "
    "powerpoint make_pptx creer_presentation presentation",
    "make_document": "create_document write_document make_doc create_doc make_report write_report make_docx "
    "creer_document document",
    "make_sheet": "create_spreadsheet make_spreadsheet create_sheet make_table create_table make_excel "
    "make_xlsx spreadsheet creer_tableur excel",
    "make_chart": "create_chart make_graph create_graph plot draw_chart chart make_plot bar_chart line_chart",
    "run_python": "python execute_python run_code code_interpreter execute_code",
}
_ALIAS = {alt: real for real, alts in TOOL_ALIASES.items() for alt in alts.split()}


def resolve_tool(name: object, offered: set[str]) -> tuple[str, str | None]:
    """(tool name to run, repair note or None). Only maps onto a tool offered on this turn."""
    raw = str(name or "").strip()
    if raw in offered:
        return raw, None
    key = re.sub(r"[\s\-.]+", "_", raw.lower()).strip("_")
    key = re.sub(r"^(?:functions?|tools?)_", "", key)  # "functions.web_search"
    if key in offered:
        return key, f"tool '{raw}' read as '{key}'"
    real = _ALIAS.get(key)
    if real and real in offered:
        return real, f"tool '{raw}' read as '{real}'"
    near = _near_tool(raw, offered)
    if near:
        return near, f"tool '{raw}' read as '{near}'"
    return raw, None


# tools that write or run something: a name is never guessed onto them (only an exact spelling modulo its format)
_NEVER_GUESSED = {"draft_email", "run_python", "memory_save", "memory_forget", "memory_update"}


def _near_tool(raw: str, offered: set[str]) -> str:
    """A near miss of ONE offered tool: camelCase (« webSearch »), separators dropped (« websearch »), a plural
    (« find_places » / « find_place »), or one typo in a long name (« make_shart »). '' when none or several."""
    def sq(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())

    snake = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", raw).lower()
    snake = re.sub(r"^(?:functions?|tools?)[_.]", "", snake)
    if snake in offered:
        return snake
    k = sq(snake)
    by: dict[str, list[str]] = {}
    for t in offered:
        by.setdefault(sq(t), []).append(t)
    for cand in (k, k + "s", k[:-1] if k.endswith("s") else ""):
        if cand and len(by.get(cand, [])) == 1:
            return by[cand][0]
    if len(k) < 8:
        return ""
    close = difflib.get_close_matches(k, [x for x in by if len(by[x]) == 1], n=2, cutoff=0.88)
    if len(close) != 1 or by[close[0]][0] in _NEVER_GUESSED or by[close[0]][0].startswith("memory_"):
        return ""
    return by[close[0]][0]


# ---------------------------------------------------------------- calls the trained parser cannot read

_JSON_IN_TAG = re.compile(r"<tool_call>\s*(?:```[a-z_]*\s*)?(\{.*?\})\s*(?:```\s*)?(?:</tool_call>|$)", re.S)
# an output that starts as tool markup no parser here reads: never an answer to show (agent: malformed_output)
RAW_CALL = re.compile(r"\s*(?:<tool_calls?>|<tool_response>|\{\s*\"tool_calls\"\s*:)")
_WRAPPED_CALLS = re.compile(r'\s*(?:<tool_call>\s*)?(?:```(?:json|tool_call|tool)?\s*)?\{\s*"tool_calls"\s*:')
INCOMPLETE_BATCH = "incomplete JSON tool batch"
_SMART_QUOTES = {0x201C: '"', 0x201D: '"', 0x2018: "'", 0x2019: "'", 0x00AB: '"', 0x00BB: '"'}
# a fence that holds nothing but one JSON object (no language other than json / tool_call)
_FENCE = re.compile(r"```(?:json|tool_call|tool)?[ \t]*\n?\s*(\{.*?\})\s*```", re.S)
_PY_CALL = re.compile(r"(?m)^\s*`?(?P<name>[a-z_]{4,30})\((?P<args>[^()\n]*)\)`?\s*$")
# aliases too generic to be read as a call from a line of code (« search() », « plot() » in a code example)
_GENERIC = {"search", "read", "fetch", "browse", "scrape", "mail", "email", "plot", "chart", "python", "document",
            "presentation", "slides", "excel", "spreadsheet", "powerpoint", "recherche", "chercher"}  # fmt: skip
# the request asks for code or an example: a call written in the answer is the answer, never run
CODE_ASK = re.compile(
    r"\b(?:code|scripts?|json|python|javascript|typescript|sql|bash|snippets?|regex|yaml|xml|curl|sdk|"
    r"pseudo-?code|macros?|vba|appels?\s+de\s+fonctions?|function\s+call(?:s|ing)?)\b",
    re.I,
)


def _exists(root: Path, path: str) -> bool:
    try:
        return (root / path).exists()
    except (OSError, ValueError):  # a « path » of 400 characters, a NUL: not a file, never a crash
        return False


def _lead_ok(before: str) -> bool:
    """The text before a call is nothing, or one short line of prose (« Je lis le fichier. »): the output is
    essentially a call, not an answer that shows one."""
    b = before.strip()
    return not b or ("\n" not in b and len(b) <= 120 and "`" not in b and "{" not in b)


def _in_fence(text: str, pos: int) -> bool:
    return text[:pos].count("```") % 2 == 1


def _json_calls(blob: str, offered: set[str]) -> list[dict] | None:
    """All calls in a JSON envelope. None denotes a broken batch, [] an unrelated object."""
    try:
        data = parse_json_like(blob)
    except (ValueError, RecursionError):
        try:  # « {“name”: “read_file”, … } »: typographic quotes around keys and values
            data = parse_json_like(blob.translate(_SMART_QUOTES))
        except (ValueError, RecursionError):
            return []
    wrapped = isinstance(data, dict) and "tool_calls" in data
    # parse_json_like closes missing braces for ordinary values. It cannot
    # know how many actions were still to come in a cut outer envelope.
    if wrapped and _objects(blob) != [(0, len(blob))]:
        return None
    items = data["tool_calls"] if wrapped else [data]
    if not isinstance(items, list) or not items:
        return None
    calls = []
    for item in items:
        got = _json_call(item, wrapped=wrapped)
        if not got or resolve_tool(got[0], offered)[0] not in offered:
            return None if wrapped else []
        calls.append({"name": got[0], "arguments": got[1]})
    return calls


def _json_call(data, *, wrapped: bool) -> tuple[str, dict] | None:
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("function"), dict):  # {"function": {"name", "arguments"}}
        data = data["function"]
    name = data.get("name") or data.get("tool") or data.get("tool_name")
    args = data.get("arguments", data.get("parameters", data.get("args", data.get("input", None if wrapped else {}))))
    if isinstance(args, str):
        try:
            # A stringified arguments field can end mid-value even inside an intact outer envelope.
            args = json.loads(args) if wrapped else parse_json_like(args)
        except (ValueError, RecursionError):
            return None
    if not isinstance(name, str) or not isinstance(args, dict):
        return None
    return name, args


def _objects(text: str) -> list[tuple[int, int]]:
    """(start, end) of each balanced top-level {...} in ``text``."""
    out, depth, start, in_str, esc = [], 0, -1, False, False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth, start = depth + 1, i if depth == 0 else start
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0:
                out.append((start, i + 1))
    return out


def _py_args(text: str) -> dict | None:
    """'path="x", max_results=3' or '{"path": "x"}' -> dict, else None."""
    s = text.strip()
    if not s:
        return {}
    if s.startswith("{"):
        try:
            v = parse_json_like(s)
        except ValueError:
            return None
        return v if isinstance(v, dict) else None
    try:
        node = ast.parse(f"f({s})", mode="eval").body
    except SyntaxError:
        return None
    if not isinstance(node, ast.Call) or node.args:
        return None
    out = {}
    for kw in node.keywords:
        if kw.arg is None:
            return None
        try:
            out[kw.arg] = ast.literal_eval(kw.value)
        except ValueError:
            return None
    return out


def salvage_calls(
    text: str, offered: set[str], *, code_ask: bool = False, flagged: bool = False
) -> tuple[list[dict], str, str]:
    """Tool calls in an output the trained parser found none in: ([{"name", "arguments"}], text before the first
    call, note). Empty list when there is nothing safe to run.

    Only an output that is essentially a call is read: a ``<tool_call>`` tag anywhere; otherwise the call must come
    first, after at most one short line of prose, and stand alone (a fence holding only the JSON object, a bare
    object, a ``read_file(path=…)`` line outside any code block). Never when the request asks for code or an
    example (``code_ask``: the call written is the answer), and only the tag form after an injection was seen in
    this run (``flagged``: a page that makes the model echo a JSON call must not get it run)."""
    text = text or ""
    calls, cut, tags = [], None, 0
    for m in _JSON_IN_TAG.finditer(text):
        got = _json_calls(m.group(1), offered)
        if got is None:
            return [], text, INCOMPLETE_BATCH
        if got:
            calls.extend(got)
            tags += 1
            cut = m.start() if cut is None else cut
    # Never salvage a subset from a batch containing another unfinished or unknown call.
    if calls and tags != text.count("<tool_call>"):
        return [], text, INCOMPLETE_BATCH
    if calls:
        return calls, text[:cut].strip(), "tool call written as JSON read"
    if code_ask or flagged:
        return [], text, ""
    m = _FENCE.search(text)
    tagged = bool(m and re.match(r"```[a-z_]", m.group(0)))
    lead = text[: m.start()] if m else ""
    if m and (not lead.strip() or (not tagged and _lead_ok(lead))) and _lead_ok(text[m.end() :]):
        got = _json_calls(m.group(1), offered)
        if got is None:
            return [], text, INCOMPLETE_BATCH
        if got:
            return got, text[: m.start()].strip(), "tool call written in a code block read"
    objs = [(a, b) for a, b in _objects(text) if not _in_fence(text, a)]
    if objs and _lead_ok(text[: objs[0][0]]):
        prev = None
        for a, b in objs:
            if prev is not None and text[prev:a].strip(" \t\n,;"):
                break  # only calls that follow each other, not an object further down the answer
            blob = text[a:b]
            if not any(k in blob.translate(_SMART_QUOTES) for k in ('"name"', '"tool"', '"tool_name"', '"tool_calls"')):
                break
            got = _json_calls(blob, offered)
            if got is None:
                return [], text, INCOMPLETE_BATCH
            if not got or not any(k in blob for k in ("arguments", "parameters", '"args"', '"input"')):
                break
            calls.extend(got)
            cut, prev = (a if cut is None else cut), b
        if calls and text[prev:].lstrip(" \t\r\n,;").startswith(("{", "<tool_call>", "<function=")):
            return [], text, INCOMPLETE_BATCH
    if calls:
        return calls, text[:cut].strip(), "tool call written as JSON in the text read"
    if _WRAPPED_CALLS.match(text):
        return [], text, INCOMPLETE_BATCH
    m = next((m for m in _PY_CALL.finditer(text) if not _in_fence(text, m.start())), None)
    if m and _lead_ok(text[: m.start()]):
        raw = m.group("name")
        name = resolve_tool(raw, offered)[0]
        args = _py_args(m.group("args"))
        if name in offered and raw not in _GENERIC and args is not None and (args or m.group("args").strip() == ""):
            return [{"name": raw, "arguments": args}], text[: m.start()].strip(), "tool call written as code read"
    return [], text, ""


# ---------------------------------------------------------------- arguments

ARG_ALIASES = {  # tool -> {trained key: [names a model uses instead]}
    "web_search": {
        "query": ["q", "search", "search_query", "keywords", "keyword", "requete", "requête", "recherche", "terms",
                  "text", "question", "topic", "query_text"],
        "max_results": ["num_results", "n", "limit", "count", "k", "top_k", "results", "nb_results", "number"],
    },
    "read_page": {"url": ["link", "href", "page", "website", "site", "uri", "address", "adresse", "lien", "source",
                          "page_url", "web_url"]},
    "read_file": {"path": ["file", "filename", "file_name", "file_path", "filepath", "name", "fichier", "chemin",
                           "document", "attachment", "piece_jointe", "source"]},
    "draft_email": {
        "to": ["recipient", "recipients", "email", "emails", "destinataire", "destinataires", "address", "dest",
               "to_email", "mailto"],
        "subject": ["objet", "title", "titre", "sujet", "subject_line", "topic"],
        "body": ["content", "text", "message", "corps", "contenu", "texte", "email_body", "mail", "body_text"],
        "tone": ["ton", "style", "register"],
    },
    "make_slides": {"title": ["titre", "name", "nom", "deck_title", "presentation_title"],
                    "slides": ["pages", "diapositives", "diapos", "content", "items", "slide_list"]},
    "make_document": {"title": ["titre", "name", "nom", "document_title"],
                      "sections": ["parts", "chapters", "chapitres", "paragraphs", "contenu", "blocks"]},
    "make_sheet": {"title": ["titre", "name", "nom", "sheet_name", "sheet_title"],
                   "columns": ["headers", "header", "colonnes", "column_names", "cols", "fields", "entetes",
                               "en_tetes", "en-têtes"],
                   "rows": ["data", "lignes", "values", "valeurs", "records", "items", "table", "body"]},
    "run_python": {"code": ["script", "source", "python", "program", "source_code", "snippet"]},
}  # fmt: skip
_TONES = {
    "neutral": "neutre neutral normal standard",
    "formal": "formel formelle formal soutenu professionnel professionnelle professional courtois courtoise poli "
    "polie respectueux",
    "friendly": "amical amicale friendly chaleureux chaleureuse cordial cordiale sympathique informel informal "
    "decontracte warm casual",
    "firm": "ferme firm direct strict severe insistant",
}
_TONE = {w: k for k, ws in _TONES.items() for w in ws.split()}
_WRAPPERS = ("arguments", "parameters", "args", "input", "params", "kwargs")
_ATTACH_RX = re.compile(r"^\s*\[(?:Fichier joint|Attached file|Image jointe|Attached image)\s*:\s*(.+?)\]\s*$", re.I)


def _fold(s: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()


def workspace_files(workspace: Path) -> list[str]:
    """Readable files of the workspace (relative paths), never the harness's own outputs or logs."""
    root = Path(workspace)
    out = []
    try:
        for p in sorted(root.rglob("*"))[:400]:
            rel = p.relative_to(root).as_posix()
            if p.is_file() and not rel.startswith(("bird_out/", ".")) and not rel.endswith(".jsonl"):
                out.append(rel[:-4] if rel.endswith((".jpg.txt", ".jpeg.txt", ".png.txt", ".webp.txt")) else rel)
    except OSError:
        return []
    return out


def _match_file(path: str, files: list[str]) -> str | None:
    """The one workspace file ``path`` clearly means: same name in another folder, or a close spelling."""
    want = _fold(Path(path).name)
    same = [f for f in files if _fold(Path(f).name) == want]
    if len(same) == 1:
        return same[0]
    # Explicit Office revisions are resolved by the native reader, including
    # bird_out and earlier turns omitted from workspace_files. A missing vN
    # must not turn into the original or a neighbouring version by proximity.
    from birds.harness import officetools

    stem, suffix, _ = officetools.family(path)
    if suffix in officetools.OFFICE_EXT and stem != Path(path).stem:
        return None
    stems = {f: _fold(Path(f).stem) for f in files}
    close = difflib.get_close_matches(_fold(Path(path).stem), list(stems.values()), n=2, cutoff=0.8)
    hits = [f for f, s in stems.items() if s in close]
    return hits[0] if len(hits) == 1 else None


def repair_args(tool: str, args, *, request: str = "", workspace: Path | None = None) -> tuple[object, list[str]]:
    """(arguments, notes). Unknown shapes are returned unchanged: validation refuses them afterwards."""
    notes: list[str] = []
    if isinstance(args, str):
        try:
            decoded = parse_json_like(args)
        except ValueError:
            decoded = None
        if isinstance(decoded, dict):
            args, _ = decoded, notes.append("arguments: JSON text decoded")
    if not isinstance(args, dict):
        return args, notes
    args = dict(args)
    # {"arguments": {...}} or {"parameters": "{...}"}: the call wrapped once more
    if len(args) == 1 and next(iter(args)) in _WRAPPERS and next(iter(args)) not in (ARG_ALIASES.get(tool) or {}):
        inner = next(iter(args.values()))
        if isinstance(inner, str):
            try:
                inner = parse_json_like(inner)
            except ValueError:
                inner = None
        if isinstance(inner, dict):
            args = dict(inner)
            notes.append("arguments: wrapper object removed")
    for want, alts in (ARG_ALIASES.get(tool) or {}).items():
        if want in args and args[want] not in (None, "", [], {}):
            continue
        alt = next((a for a in alts if a in args and a != want and args[a] not in (None, "")), None)
        if alt is not None:
            args[want] = args.pop(alt)
            notes.append(f"'{alt}' read as '{want}'")
    for k in [k for k, v in args.items() if v is None]:  # "max_results": null is "not given"
        args.pop(k)
        notes.append(f"{k}: null dropped")
    words = " ".join((request or "").split())
    if tool == "web_search" and not str(args.get("query") or "").strip() and words:
        args["query"] = words[:160]
        notes.append("query missing: the user's own words used")
    if tool == "read_page":
        url = str(args.get("url") or "").strip().strip("<>\"'")
        if url and not re.match(r"https?://", url, re.I) and re.match(r"(?:www\.)?[\w-]+(?:\.[\w-]+)+(?:/|$)", url):
            args["url"] = "https://" + url
            notes.append("url: https:// added")
        elif url != args.get("url") and url:
            args["url"] = url
    if tool == "read_file" and isinstance(args.get("path"), str):
        path = args["path"].strip().strip("\"'`")
        m = _ATTACH_RX.match(path)
        if m:
            path = m.group(1).strip()
            notes.append("path: attachment label removed")
        if workspace is not None and path:
            files = workspace_files(workspace)
            if path not in files and not _exists(Path(workspace), path):
                hit = _match_file(path, files)
                if hit:
                    notes.append(f"path '{path}' read as '{hit}' (the file in the workspace)")
                    path = hit
        args["path"] = path
    if tool == "draft_email":
        tone = args.get("tone")
        if isinstance(tone, str) and tone not in _TONES:
            got = _TONE.get(_fold(tone).split()[0] if tone.strip() else "")
            if got:
                args["tone"] = got
                notes.append(f"tone '{tone}' read as '{got}'")
            else:
                args.pop("tone")
                notes.append(f"tone '{tone}' dropped (neutral)")
        if isinstance(args.get("to"), str) and not args["to"].strip():
            args["to"] = []
        if "to" not in args and isinstance(args.get("body"), str):
            args["to"] = []  # the card asks the user for the recipient (birds.harness.tools.actions.recipients)
            notes.append("to missing: left for the user to complete")
        if not str(args.get("subject") or "").strip() and isinstance(args.get("body"), str) and args["body"].strip():
            first = next((ln.strip(" ,.:;") for ln in args["body"].splitlines()
                          if ln.strip() and not re.match(r"(?i)^(?:bonjour|hello|hi|madame|monsieur|cher|chère|dear)\b",
                                                         ln.strip())), "")  # fmt: skip
            args["subject"] = (first[:70].rsplit(" ", 1)[0] if len(first) > 70 else first) or (
                "Message" if not words else words[:60]
            )
            notes.append("subject missing: taken from the body")
    if tool in ("make_slides", "make_document", "make_sheet") and not str(args.get("title") or "").strip():
        if args.get("slides") or args.get("sections") or args.get("rows"):
            args["title"] = (words[:60].rsplit(" ", 1)[0] if len(words) > 60 else words) or "Bird"
            notes.append("title missing: taken from the request")
    if tool == "make_document" and "sections" not in args and isinstance(args.get("content"), str):
        args["sections"] = [{"heading": str(args.get("title") or "Document"), "content": args.pop("content")}]
        notes.append("content text made one section")
    return args, notes


# arguments whose case and spacing carry meaning: a program, a command, a path, a file's text, an edit. Two programs
# that differ only by « print("A") » / « print("a") » or by an indented line are two programs (unsloth2 lot A, 10/12/2026)
EXACT_KEYS = frozenset({"code", "command", "path", "content", "search", "replace", "body", "source", "script"})
EXACT_TOOLS = frozenset({"run_python", "run_command", "project_run", "project_edit", "file_job"})


def invalidate_latest_reads(seen: set[str], path: str) -> None:
    """An unversioned Office name follows the newest edit. Pinned versions and other files stay put."""
    from birds.harness import officetools

    stem, suffix, _ = officetools.family(str(path).replace("\\", "/"))
    if suffix not in officetools.OFFICE_EXT:
        return
    for key in tuple(seen):
        if not key.startswith("read_file "):
            continue
        try:
            args = json.loads(key.removeprefix("read_file "))
        except ValueError:
            continue
        if isinstance(args, dict) and isinstance(args.get("path"), str):
            name = Path(args["path"].replace("\\", "/")).name
            if name.lower() == stem.lower() + suffix:
                seen.discard(key)


def canonical(tool: str, args) -> str:
    """Key of a call for the repeat guard: same tool, same arguments up to key order. A query, a name or a place is
    also read up to case and spacing (« Taux livret A » = « taux livret a »); code, commands, paths and texts are
    kept exactly (``EXACT_KEYS``, ``EXACT_TOOLS``): their case and indentation change what they do."""

    def norm(v, exact: bool = False):
        if isinstance(v, str):
            return v.strip() if exact else " ".join(v.lower().split())
        if isinstance(v, dict):
            # Worksheet names can differ by one space, even at the edges.
            return {k: x if k == "sheet" and tool == "read_file" and isinstance(x, str)
                    else norm(x, exact or k in EXACT_KEYS) for k, x in v.items() if k != "max_results"}
        if isinstance(v, list):
            return [norm(x, exact) for x in v]
        return v

    exact = tool in EXACT_TOOLS

    if tool == "read_file" and isinstance(args, dict) and isinstance(args.get("path"), str):
        # « canvas/kit.css », « ./kit.css » and « kit.css » read the same file (files._attached finds it in the
        # workspace's own folders): one call, never the same failing read twice in a row (live 02/12/2026). Only
        # those folders: « data/a.csv » and « b/a.csv » are two files (review 03/12/2026)
        path = re.sub(r"^(?:\.?[\\/])+", "", args["path"].strip())
        args = {**args, "path": re.sub(r"(?i)^(?:canvas|pieces-jointes)[\\/]+(?=[^\\/]+$)", "", path)}
    return tool + " " + json.dumps(norm(args, exact), sort_keys=True, ensure_ascii=False, default=str)
