"""Exact text edits of one file, all or nothing (the work loop's ``project_edit``, docs/CODE_PROJECTS.md).

Each edit replaces ``old`` by ``new``. Every ``old`` is looked up in the file *before* any edit is applied; each must
match exactly once (or ``replace_all``), two edits may not touch the same lines, and if one edit fails nothing is
applied. The error names the edit and the reason, with line numbers, so the model can fix its call instead of
guessing:

- « edit 2: 3 matches (lines 40, 88, 131): add a line of context to `old`, or set replace_all »;
- « edit 3: not found. Nearest lines 52-58: » followed by those lines, numbered.

Matching is a cascade, deterministic and never a guess (the order of Codex's ``seek_sequence`` and OpenCode's
``edit``): the exact text; then the same lines with trailing spaces set aside; then with leading and trailing spaces
set aside; then with typographic quotes, dashes and non-breaking spaces read as their ASCII form (a French model
often writes « ’ » or an espace insécable where the file has « ' » or a space). When a match needed the indentation
to be set aside, the replacement lines get the indentation the file really has (``reindent``, Aider's
``replace_part_with_missing_leading_whitespace``): a Python block the model quoted without its indentation is never
written back dedented.

Pure functions: no I/O, no git. ``birds/canvas/code.py`` keeps the SEARCH/REPLACE text format of the one-shot path.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass

MAX_EDITS = 20
WINDOW = 3  # nearest windows shown on a miss
CONTEXT = 4  # lines shown around a change after success

_ASCII = str.maketrans({"’": "'", "‘": "'", "‚": "'", "“": '"', "”": '"', "„": '"', "«": '"', "»": '"',
                        "–": "-", "—": "-", "−": "-", " ": " ", " ": " ", " ": " ", "…": "..."})  # fmt: skip


class EditError(ValueError):
    """An edit that cannot be applied: the message is meant for the model (what failed, where, what to do)."""


@dataclass
class Span:
    start: int  # first line (0-based) of the match in the file
    end: int  # one past its last line
    how: str  # exact | rstrip | strip | ascii
    exact_at: int = -1  # character offset when ``how == "exact"`` and the match is not on whole lines


def _lead(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def reindent(found: list[str], old: list[str], new: list[str]) -> list[str]:
    """``new`` with the indentation the file has where ``old`` was found ignoring indentation. The shift is read on
    the first non-blank line pair: the file's indentation is the model's plus a prefix (added to every non-blank
    replacement line) or minus one (taken from the lines that start with it). Anything else: ``new`` as written."""
    pair = next(((f, o) for f, o in zip(found, old, strict=False) if f.strip() and o.strip()), None)
    if pair is None:
        return new
    have, gave = _lead(pair[0]), _lead(pair[1])
    if have == gave:
        return new
    if have.endswith(gave):
        add = have[: len(have) - len(gave)]
        return [add + ln if ln.strip() else ln for ln in new]
    if gave.endswith(have):
        drop = gave[: len(gave) - len(have)]
        return [ln[len(drop):] if ln.startswith(drop) else ln for ln in new]
    if not gave:  # the model quoted the block flush left, the file has its own indentation: carry it over
        return [have + ln if ln.strip() else ln for ln in new]
    return new


def _norms(line: str) -> tuple[str, str, str]:
    return line.rstrip(), line.strip(), " ".join(line.translate(_ASCII).split())


def _line_matches(lines: list[str], want: list[str]) -> tuple[list[int], str]:
    """(start lines where ``want`` matches, how), from the strictest rule that finds any."""
    n = len(want)
    if not n or n > len(lines):
        return [], ""
    for k, how in ((0, "rstrip"), (1, "strip"), (2, "ascii")):
        w = [_norms(x)[k] for x in want]
        got = [i for i in range(len(lines) - n + 1) if [_norms(x)[k] for x in lines[i : i + n]] == w]
        if got:
            return got, how
    return [], ""


def _nearest(lines: list[str], old: str, k: int = WINDOW) -> list[tuple[int, int]]:
    """The ``k`` windows of the file closest to ``old`` (same number of lines), as (start, end) line ranges."""
    want = old.split("\n")
    n = max(1, len(want))
    scored = []
    for i in range(0, max(1, len(lines) - n + 1)):
        ratio = difflib.SequenceMatcher(None, "\n".join(lines[i : i + n]), old, autojunk=False).ratio()
        scored.append((ratio, i))
    scored.sort(key=lambda x: (-x[0], x[1]))
    out: list[tuple[int, int]] = []
    for ratio, i in scored:
        if ratio < 0.35 or len(out) >= k:
            break
        if all(abs(i - j) >= n for j, _ in out):
            out.append((i, min(len(lines), i + n)))
    return out


def numbered(lines: list[str], a: int, b: int) -> str:
    """Lines ``a``..``b`` (0-based, end excluded) numbered from 1, as ``project_read`` shows them."""
    return "\n".join(f"{i + 1:>5}  {lines[i]}" for i in range(a, b))


def _find(text: str, lines: list[str], old: str, idx: int, replace_all: bool) -> list[Span]:
    count = text.count(old)
    if count == 1 or (count > 1 and replace_all):
        spans, at = [], 0
        for _ in range(count):
            pos = text.index(old, at)
            first = text.count("\n", 0, pos)
            spans.append(Span(first, first + old.count("\n") + 1, "exact", pos))
            at = pos + len(old)
        return spans
    if count > 1:
        starts, at = [], 0
        for _ in range(min(count, 8)):
            pos = text.index(old, at)
            starts.append(text.count("\n", 0, pos) + 1)
            at = pos + len(old)
        where = ", ".join(map(str, starts)) + (", …" if count > 8 else "")
        raise EditError(f"edit {idx}: `old` matches {count} times (lines {where}): add a line of context to `old` "
                        "so it matches once, or set replace_all to change every match.")  # fmt: skip
    want = old.removesuffix("\n").split("\n")
    starts, how = _line_matches(lines, want)
    if len(starts) == 1 or (starts and replace_all):
        return [Span(s, s + len(want), how) for s in starts]
    if starts:
        where = ", ".join(str(s + 1) for s in starts[:8])
        raise EditError(f"edit {idx}: `old` matches {len(starts)} places once spacing is set aside (lines {where}): "
                        "quote it exactly, with a line of context, or set replace_all.")  # fmt: skip
    near = _nearest(lines, old)
    if not near:
        raise EditError(f"edit {idx}: `old` is not in the file, and nothing in it is close. Read the file again "
                        "(project_read) and quote its lines exactly.")  # fmt: skip
    shown = "\n...\n".join(f"lines {a + 1}-{b}:\n{numbered(lines, a, b)}" for a, b in near)
    raise EditError(f"edit {idx}: `old` is not in the file. The nearest lines are:\n{shown}\nQuote the lines exactly "
                    "as they are (without the line numbers), then call project_edit again.")  # fmt: skip


@dataclass
class Result:
    text: str
    changed: list[tuple[int, int]]  # line ranges of the new text that each edit wrote (0-based, end excluded)
    notes: list[str]  # how edits matched when not exactly (« edit 1: matched with the indentation set aside »)


def apply(text: str, edits: list[dict]) -> Result:
    """All ``edits`` ({old, new, replace_all?}) applied to ``text``, or EditError and nothing applied."""
    if not isinstance(edits, list) or not edits:
        raise EditError("give at least one edit: {old, new}.")
    if len(edits) > MAX_EDITS:
        raise EditError(f"at most {MAX_EDITS} edits in one call: split the change.")
    lines = text.split("\n")
    plan: list[tuple[Span, dict, int]] = []
    for n, e in enumerate(edits, 1):
        old, new = str(e.get("old") or ""), str(e.get("new") if e.get("new") is not None else "")
        if not old.strip():
            raise EditError(f"edit {n}: `old` is empty. To create or replace a whole file use project_write.")
        if old == new:
            raise EditError(f"edit {n}: `old` and `new` are the same: nothing would change.")
        try:
            found = _find(text, lines, old, n, bool(e.get("replace_all")))
        except EditError as err:
            if new.strip() and new in text and "not in the file" in str(err):
                raise EditError(f"edit {n}: `old` is not in the file, but `new` already is: this change looks done "
                                "already. Read the file (project_read) to check before editing again.") from None  # fmt: skip
            raise
        for span in found:
            plan.append((span, {"old": old, "new": new}, n))
    plan.sort(key=lambda x: (x[0].start, x[0].exact_at))
    for i, (a, ea, na) in enumerate(plan):
        for b, eb, nb in plan[i + 1 :]:
            if a.how == b.how == "exact":
                clash = a.exact_at < b.exact_at + len(eb["old"]) and b.exact_at < a.exact_at + len(ea["old"])
            else:
                clash = a.start < b.end and b.start < a.end
            if clash:
                raise EditError(f"edits {na} and {nb} touch the same text (line {b.start + 1}): merge them into one "
                                "edit." if na != nb else f"edit {na}: its matches overlap; quote a longer `old`.")  # fmt: skip
    out, notes, changed = text, [], []
    # applied from the end of the file, so the line numbers of the earlier spans stay right
    for span, e, n in sorted(plan, key=lambda x: (x[0].start, x[0].exact_at), reverse=True):
        if span.how == "exact":
            out = out[: span.exact_at] + e["new"] + out[span.exact_at + len(e["old"]):]
            continue
        cur = out.split("\n")
        want = e["old"].removesuffix("\n").split("\n")
        found = cur[span.start : span.end]
        new_lines = e["new"].removesuffix("\n").split("\n") if e["new"].strip() else []
        if span.how in ("strip", "ascii"):
            new_lines = reindent(found, want, new_lines)
        cur[span.start : span.end] = new_lines
        out = "\n".join(cur)
        notes.append(f"edit {n}: matched with {'trailing spaces' if span.how == 'rstrip' else 'spacing'} set aside"
                     + (" and typographic quotes read as ASCII" if span.how == "ascii" else "")
                     + ("; the new lines got the file's indentation" if span.how != "rstrip" else ""))  # fmt: skip
    # where each edit landed in the new text, for the snippet shown back
    new_lines_all = out.split("\n")
    for _, e, _ in plan:
        piece = e["new"].removesuffix("\n")
        if piece:
            first = piece.split("\n")[0]
            hit = next((i for i, ln in enumerate(new_lines_all) if first.strip() and first.strip() in ln), None)
            if hit is not None:
                changed.append((hit, min(len(new_lines_all), hit + piece.count("\n") + 1)))
    return Result(out, changed, notes)


def snippet(text: str, spans: list[tuple[int, int]], context: int = CONTEXT, max_lines: int = 60) -> str:
    """The lines around each change, numbered (OpenHands' « review the changes »)."""
    lines = text.split("\n")
    parts, used = [], 0
    for a, b in sorted(spans)[:6]:
        lo, hi = max(0, a - context), min(len(lines), b + context)
        if used + (hi - lo) > max_lines:
            break
        used += hi - lo
        parts.append(numbered(lines, lo, hi))
    return "\n...\n".join(parts)
