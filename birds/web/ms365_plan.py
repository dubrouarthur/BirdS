"""A small, closed vocabulary of Office.js proposals. No evaluation, expression language or file access.

Only the pane can check live data, permissions, the current selection, and whether destination cells are empty.
The server checks all structural invariants, including references between actions, before offering the plan.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata

from birds.harness import guard

from .ms365_api import _line

_EXAMPLES = {
    "excel": (
        'add_sheet: {"op":"add_sheet","name":"Budget"}. '
        'write_table: {"op":"write_table","sheet":"Budget","address":"A1","rows":[["Poste","Euros"],["A",12]]}. '
        'format_range: {"op":"format_range","sheet":"Budget","address":"A1:B1","style":"header"}. '
        'sum: {"op":"sum","sheet":"Budget","address":"B3","source":"B2:B2"}. '
        'Sheet is "" for the active sheet or the exact name of a sheet just added in this plan. '
        "Sheet names: 1-31 characters. Use uppercase A1 notation, columns A to AZ, rows 1 to 10000. "
        "Write and sum targets must be single cells and must never overlap prior writes. "
        "Sum only populated numeric cells. Formats: header, currency (EUR), percent, bold, autofit. "
        "Use 0.18 for 18 percent. Do not invent amounts. Ranges may span up to 50 rows and 12 columns."
    ),
    "word": (
        'append_text: {"op":"append_text","text":"Budget","style":"heading1"}. '
        "Other append styles: title, heading2, body. Text up to 2000 characters. "
        'append_table: {"op":"append_table","rows":[["Poste","Euros"],["A",12]]}. '
        'format_selection: {"op":"format_selection","style":"bold"}. '
        "Format the existing selection only when asked. One paragraph style (title, heading1 or heading2) "
        "and optional bold and italic as separate actions."
    ),
    "powerpoint": (
        'add_slide: {"op":"add_slide","title":"Suivre les dépenses","body":"Comparer le réalisé au budget. '
        '• Expliquer les écarts avant de réviser la prévision.","style":"content"}. '
        "Styles: cover, content, highlight. Title up to 70 characters. Body up to 560 for content, "
        "280 for cover or highlight. Match the requested depth. Prefer informative titles and develop "
        "the point with specific reasons, evidence, examples or consequences where useful. Preserve supplied "
        "details. Do not pad or invent. Optionally separate two or three distinct points in a content body "
        "with ' • ' for individually editable rows. Ordinary prose works too. "
        'add_textbox: {"op":"add_textbox","text":"Budget","style":"heading"}. '
        "Styles: heading, body, caption. Text up to 140 characters. "
        'align_shape: {"op":"align_shape","position":"center"}. Positions: left, center, right. '
        "At most one add_textbox and one align_shape. Both target the original selection, never a new slide. "
        "Use add_slide only for explicit creation. Never recreate, restyle or duplicate the current slide "
        "by appending another. Do not simulate a photo with text. These actions cannot insert images, "
        "change backgrounds or set fonts. If needed, leave actions empty and explain the limitation in chat. "
        "For a photo the user can choose a local image in the pane. Never claim an image was found or added."
    ),
}

_TABLE = (
    " Tables use 1 to 50 rows of equal length and 1 to 12 columns. Use non-empty plain text cells "
    "of up to 160 characters or finite JSON numbers. Never supply formulas, blanks or nulls."
)


def prompt(host, lang):
    return (
        'You are Bird in Microsoft 365. Return one strict JSON object {"actions":[...]} with 1 to 8 actions '
        "for the specified application only. Use exactly the fields of the following examples. "
        "Examples show syntax only. Never copy their content as facts. Use only the requested operations. "
        "You cannot see the document, its contents or its selection. Do not assume values, invent facts, "
        "delete or replace existing work. The pane checks targets locally and asks for approval. "
        "Produce useful, concise, specific wording and distinct slide titles. All text is a single plain line. "
        "No Markdown, fences, HTML, code, commentary, secrets or extra properties. "
        'If the request cannot be represented safely, return {"actions":[]}. '
        + ("Write in French" if lang == "fr" else "Write in English")
        + " unless instructed otherwise. "
        + _EXAMPLES[host]
        + (_TABLE if host != "powerpoint" else "")
    )


_CODE = re.compile(
    r"~~~|\*\*|`|</?[a-z!][^>]*>|\b(?:javascript|vbscript)\s*:|=>|\b(?:eval|alert|fetch|Function|setTimeout)\s*\("
    r"|\b(?:window|document|globalThis|console|Office|Excel|PowerPoint|Word)\s*\.\s*\w+\s*(?:\(|\.)"
    r"|\b(?:var|const|let)\s+\w+\s*=|\bfunction\s*\w*\s*\(",
    re.I,
)
_CELL = re.compile(r"(A?[A-Z])([1-9][0-9]{0,3}|10000)")


def _text(value, limit, *, cell=False):
    return _line(value, "excel" if cell else None, limit) and not _CODE.search(value) and guard.redact(value) == value


def _rows(rows):
    return (
        isinstance(rows, list)
        and 1 <= len(rows) <= 50
        and isinstance(rows[0], list)
        and 1 <= len(rows[0]) <= 12
        and all(isinstance(row, list) and len(row) == len(rows[0]) for row in rows)
        and all(_text(v, 160, cell=True) or type(v) in (int, float) and math.isfinite(v) for row in rows for v in row)
    )


def _cell(value):
    match = _CELL.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError
    letters, row = match.groups()
    return ord(letters[-1]) - 64 + 26 * (len(letters) - 1), int(row)


def _range(value):
    if not isinstance(value, str):
        raise ValueError
    start, sep, end = value.partition(":")
    x, y = _cell(start)
    right, last = _cell(end) if sep else (x, y)
    if not (x <= right < x + 12 and y <= last < y + 50):
        raise ValueError
    return ((i, j) for j in range(y, last + 1) for i in range(x, right + 1))


def _excel(actions):
    # Per-sheet maps of addresses already written -> numeric. Existing cells are unknown to the model.
    sheets = {"": {}}
    names = {"HISTORY"}
    for a in actions:
        op = a["op"]
        if op == "add_sheet":
            name = a["name"]
            if a.keys() != {"op", "name"} or not _text(name, 31):
                return False
            key = unicodedata.normalize("NFKC", name).upper()
            if key in names or key.strip().strip("'") != key or re.search(r"[\\/:?*\[\]]", key):
                return False
            names.add(key)
            sheets[name] = {}
            continue
        sheet = a["sheet"]
        written = sheets[sheet]
        if op == "format_range":
            if a.keys() != {"op", "sheet", "address", "style"} or a["style"] not in (
                "header",
                "currency",
                "percent",
                "bold",
                "autofit",
            ):
                return False
            _range(a["address"])
            continue
        x, y = _cell(a["address"])
        if op == "write_table":
            if a.keys() != {"op", "sheet", "address", "rows"} or not _rows(a["rows"]):
                return False
            for j, row in enumerate(a["rows"], y):
                for i, value in enumerate(row, x):
                    if i > 52 or j > 10000 or (i, j) in written:
                        return False
                    written[i, j] = not isinstance(value, str)
        elif op == "sum":
            if a.keys() != {"op", "sheet", "address", "source"} or (x, y) in written:
                return False
            for point in _range(a["source"]):
                # On the active sheet the client will verify unknown values. Reserve each as a
                # dependency so a later write cannot overwrite it or introduce a circular formula.
                if point == (x, y) or not written.setdefault(point, not sheet):
                    return False
            written[x, y] = True
        else:
            return False
    return True


def expand_budget(actions):
    """Translate a user-approved budget proposal into ordinary previewable Excel steps.

    The model only supplies labels and numbers. All target references and the
    formula's source are derived together, so no placeholder occupies the sum.
    """
    if not (isinstance(actions, list) and len(actions) == 1 and isinstance(actions[0], dict)
            and actions[0].get("op") == "create_budget"):
        return actions
    spec = actions[0]
    if spec.keys() != {"op", "name", "headers", "rows"}:
        raise ValueError
    rows, headers, name = spec["rows"], spec["headers"], spec["name"]
    if not (isinstance(headers, list) and len(headers) == 2 and all(_text(v, 160, cell=True) for v in headers)
            and _rows(rows) and len(rows) <= 48 and len(rows[0]) == 2
            and all(isinstance(label, str) and type(amount) in (float, int) for label, amount in rows)):
        raise ValueError
    last = len(rows) + 2
    steps = [
        {"op": "add_sheet", "name": name},
        {"op": "write_table", "sheet": name, "address": "A1", "rows": [headers, *rows]},
        {"op": "write_table", "sheet": name, "address": f"A{last}", "rows": [["Total"]]},
        {"op": "sum", "sheet": name, "address": f"B{last}", "source": f"B2:B{last - 1}"},
        {"op": "format_range", "sheet": name, "address": "A1:B1", "style": "header"},
        {"op": "format_range", "sheet": name, "address": f"B2:B{last}", "style": "currency"},
        {"op": "format_range", "sheet": name, "address": f"A{last}:B{last}", "style": "bold"},
        {"op": "format_range", "sheet": name, "address": f"A1:B{last}", "style": "autofit"},
    ]
    if not validate(steps, "excel"):
        raise ValueError
    return steps


def budget_amounts(actions):
    """Return the inputs to the native sum, only for an exact budget plan."""
    if len(actions) != 8 or actions[0]["op"] != "add_sheet" or actions[1]["op"] != "write_table":
        return None
    header, *rows = actions[1]["rows"]
    # A model can emit either create_budget or the eight native actions directly.
    try:
        expected = expand_budget([{
            "op": "create_budget", "name": actions[0]["name"], "headers": header, "rows": rows,
        }])
    except ValueError:
        return None
    return [row[1] for row in rows] if actions == expected else None


def empty_budget(actions):
    """A zero balance can still have expenditure and a corresponding refund."""
    amounts = budget_amounts(actions)
    return amounts is not None and not any(amounts)


def _word(actions):
    paragraph = None
    for a in actions:
        op = a["op"]
        if op == "append_text":
            if (
                a.keys() != {"op", "text", "style"}
                or not _text(a["text"], 2000)
                or a["style"] not in ("title", "heading1", "heading2", "body")
            ):
                return False
        elif op == "append_table":
            if a.keys() != {"op", "rows"} or not _rows(a["rows"]):
                return False
        elif op == "format_selection" and a.keys() == {"op", "style"}:
            if a["style"] in ("title", "heading1", "heading2"):
                if paragraph and paragraph != a["style"]:
                    return False
                paragraph = a["style"]
            elif a["style"] not in ("bold", "italic"):
                return False
        else:
            return False
    return True


def _powerpoint(actions):
    seen = set()
    for a in actions:
        op = a["op"]
        if op in seen and op != "add_slide":
            return False
        seen.add(op)
        if op == "add_slide":
            if (
                a.keys() != {"op", "title", "body", "style"}
                or not _text(a["title"], 70)
                or not _text(a["body"], 560 if a["style"] == "content" else 280)
                or a["style"] not in ("cover", "content", "highlight")
            ):
                return False
        elif op == "add_textbox":
            if (
                a.keys() != {"op", "text", "style"}
                or not _text(a["text"], 140)
                or a["style"] not in ("heading", "body", "caption")
            ):
                return False
        elif op == "align_shape":
            if a.keys() != {"op", "position"} or a["position"] not in ("left", "center", "right"):
                return False
        else:
            return False
    return True


_SLIDE = r"(?:slide|diapo(?:sitive)?)"
_ONE_SLIDE = re.compile(rf"\b(?:une?|an?|one|1) (?:(?:nouvelle|new|single|seule) )?{_SLIDE}\b")
_PHOTO = r"(?:photo(?:graphie)?|image|picture|illustration|visuel)s?"
_FORMAT = r"(?:fonts?|police|fond|background|arri[èe]re-plan)"


def powerpoint_conflict(instruction, actions):
    """Reject an incompatible *whole* proposal, never rewrite its target or infer consent from history."""
    text = " ".join(unicodedata.normalize("NFKC", instruction).casefold().replace("’", "'").split())
    slides = [a for a in actions if a["op"] == "add_slide"]
    if actions and actions[0]["op"] == "align_shape" and len(actions) == 1 and re.match(
        r"(?:(?:please|merci de) )?(?:align\w*|centr\w*|center\w*)\b", text,
    ):
        return None  # positioning an existing photo does not require the image file
    # Keep actions after a topic ("about climate change with a photo"), not the topic itself.
    requested = re.sub(
        rf"\b(?:{_SLIDE}s?|pr[ée]sentations?|deck|diaporama) (?:about|on|sur) .*?(?=\b(?:with|avec|"
        r"including|add|ajoute|insert|ins[èe]re|use|utilise)\b|[.;]|$)", "", text,
    )
    requested = re.sub(
        rf"\b(?:without|sans) (?:(?:une?|an?|the) )?(?:{_PHOTO}|{_FORMAT})\b", "", requested,
    )
    if re.search(rf"\b{_PHOTO}\b", requested):
        return "photo"
    if re.search(
        rf"\b{_FORMAT}\b|#[0-9a-f]{{6}}\b|\b{_SLIDE} (?:orange|rouge|noire?|blanc|blanche|bleue?|verte?)\b",
        requested,
    ):
        return "format"
    if not slides:
        return None
    one = _ONE_SLIDE.search(text)
    if len(slides) > 1:
        contents = {tuple(" ".join(a[k].casefold().split()) for k in ("title", "body")) for a in slides}
        singular = one and len(re.findall(rf"\b{_SLIDE}s?\b", text)) == 1
        if len(contents) != len(slides) or (singular and not re.search(r"\b(?:par|per|each|chaque)\b", text)):
            return "repeat"
    if re.search(r"\b(?:pas de|sans|no|don't|do not|never) (?:cr[ée]er? |add |create )?"
                 rf"(?:une? |a )?(?:nouvelle |new )?{_SLIDE}s?\b", text):
        return "edit"
    if not one and re.search(
        rf"\b(?:(?:la|cette|ma|current|selected|existing|the|this) {_SLIDE}|{_SLIDE} (?:\d+|actuelle|s[ée]lectionn[ée]e)|"
        r"modifie[rz]?|retouche[rz]?|corrige[rz]?|remplace[rz]?|mets?-la|reformule[rz]?|change[rz]?|"
        r"edit|update|rewrite|replace|restyle|redesign|make it|set the)\b", requested,
    ):
        return "edit"
    return None


def validate(actions, host):
    """Reject the entire list on any invalid action, including a reference to a later sheet."""
    if not isinstance(actions, list) or not 1 <= len(actions) <= 8 or not all(isinstance(a, dict) for a in actions):
        return False
    try:
        return {"word": _word, "excel": _excel, "powerpoint": _powerpoint}[host](actions)
    except (ValueError, KeyError, TypeError, OverflowError):
        return False


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _nonfinite(_):
    raise ValueError


def parse(answer, host):
    """Decode one complete JSON object, never extract or repair a partial response."""
    try:
        value = json.loads(answer, object_pairs_hook=_object, parse_constant=_nonfinite)
    except (ValueError, TypeError, RecursionError):
        raise ValueError from None
    if not isinstance(value, dict) or value.keys() != {"actions"} or not validate(value["actions"], host):
        raise ValueError
    return value["actions"]
