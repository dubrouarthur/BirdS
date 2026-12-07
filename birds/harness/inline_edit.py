"""An element that lives in the chat answer (a Markdown table) and is changed by the next message.

Continuity rule: every turn that changes an element shows the whole element again, up to date; never only « c'est
fait », never a version that lost rows nobody asked to remove. The canvas has its own check (``selfcheck.judge_edit``),
mail drafts and charts theirs; this is the net for a table in the answer itself. Deterministic and bounded: what is
measured is the table (its header, the first cell of each row), one reminder per turn, and the model writes the fix.
"""

from __future__ import annotations

import re
import unicodedata

MIN_ROWS = 3  # a smaller table is not worth a reminder
MAX_NAMED = 8  # row labels quoted in the reminder

_SEP = re.compile(r"^\s*\|?[\s:|-]*-[\s:|-]*\|?\s*$")
# the request asks for fewer rows: a shorter table is then the right answer
_SHRINK = re.compile(
    r"(?i)\b(?:supprim\w*|retir\w*|enl[èe]v\w*|[ôo]te\w*|gard\w*|seulement|uniquement|ne\s+garde|filtr\w*|top\s*\d+|"
    r"\d+\s+premi[èe]r\w*|premi[èe]r\w*|derni[èe]r\w*|r[ée]sum\w*|raccourci\w*|fusionn\w*|regroup\w*|d[ée]doublonn\w*|"
    r"sans\s+l[ea]s?|remove\w*|delet\w*|drop\w*|keep\w*|only|filter\w*|first|last|summar\w*|shorten\w*|merge\w*|"
    r"group\w*|dedup\w*|without)\b"
)
# « c'est fait », « j'ai ajouté la colonne » : a change announced
_DONE = re.compile(
    r"(?i)\bc['’]est\s+fait\b|\bvoil[àa]\b|\bj['’]ai\s+(?:bien\s+)?(?:ajout|modifi|mis|tri|renomm|corrig|remplac|chang|"
    r"supprim|retir|actualis)\w*|\b(?:est|a\s+[ée]t[ée])\s+(?:ajout|modifi|mis|tri|renomm|corrig|remplac|chang)\w*|"
    r"\bdone\b|\bi(?:['’]ve|\s+have)\s+(?:added|updated|sorted|renamed|fixed|replaced|changed|removed)\b|"
    r"\b(?:has|have)\s+been\s+(?:added|updated|sorted|renamed|fixed|replaced|changed)\b"
)


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"\[\d{1,2}\]|\*\*|__|`", " ", t)))


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def table(text: str) -> dict | None:
    """The last Markdown table of a text: its header cells and the first cell of each row. None when there is none
    (a table inside a code block is code, not an element)."""
    plain = re.sub(r"```.*?```", "", str(text or ""), flags=re.S)
    lines = plain.splitlines()
    best = None
    i = 0
    while i < len(lines) - 1:
        if lines[i].lstrip().startswith("|") and _SEP.match(lines[i + 1]) and "|" in lines[i + 1]:
            j = i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            rows = [_cells(ln) for ln in lines[i + 2 : j]]
            best = {"header": _cells(lines[i]), "keys": [r[0] for r in rows if r and r[0]], "rows": len(rows)}
            i = j
        else:
            i += 1
    return best


def _same(prev: dict, new: dict) -> bool:
    a, b = {_fold(h) for h in prev["header"] if h}, {_fold(h) for h in new["header"] if h}
    return bool(a) and len(a & b) * 2 >= len(a)


def gap(previous: str, request: str, draft: str) -> str:
    """'' | the reminder. The previous answer showed a table of at least ``MIN_ROWS`` rows and the draft either
    announces a change without showing the table, or shows the same table with rows gone that the request did not
    ask to remove."""
    prev = table(previous)
    if not prev or prev["rows"] < MIN_ROWS or len(str(request or "").split()) > 40:
        return ""
    new = table(draft)
    if new is None:
        if len(str(draft or "")) <= 400 and _DONE.search(draft or "") and not str(draft or "").rstrip().endswith("?"):
            return ("You announced the change but did not show the table. Write the WHOLE table again, up to date: "
                    f"every one of its {prev['rows']} rows, with the change applied. Never only « c'est fait ».")  # fmt: skip
        return ""
    if not _same(prev, new) or _SHRINK.search(request or ""):
        return ""
    have = {_fold(k) for k in new["keys"]}
    lost = [k for k in prev["keys"] if _fold(k) and _fold(k) not in have]
    # a renamed first column changes every key: only rows gone while the others are still there count
    if len(lost) < 2 or len(lost) == len(prev["keys"]) or new["rows"] >= prev["rows"]:
        return ""
    named = " ; ".join(k[:40] for k in lost[:MAX_NAMED]) + (" ; …" if len(lost) > MAX_NAMED else "")
    return (f"The table had {prev['rows']} rows and yours has {new['rows']}: rows are missing that nobody asked to "
            f"remove ({named}). Write the WHOLE table again with every row and the change applied.")  # fmt: skip
