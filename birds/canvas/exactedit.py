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
import re
from dataclasses import dataclass

MAX_EDITS = 20
MAX_MATCHES = 2000  # replacements of one call (a replace_all over a huge file is refused, not run)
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
    replacement line) or minus one (taken from the lines that start with it). When ``new`` already carries the
    file's indentation (the model quoted ``old`` flush left but wrote ``new`` in place), it is written as is: never
    indented twice. Anything else: ``new`` as written."""
    pair = next(((f, o) for f, o in zip(found, old, strict=False) if f.strip() and o.strip()), None)
    if pair is None:
        return new
    have, gave = _lead(pair[0]), _lead(pair[1])
    if have == gave:
        return new
    first = next((ln for ln in new if ln.strip()), None)
    if first is None:
        return new
    wrote = _lead(first)
    if have and wrote != gave and wrote.startswith(have):
        return new  # ``new`` is already at the file's indentation (or deeper, from it)
    if have.endswith(gave):  # also the block quoted flush left (gave == ""): the file's prefix is carried over
        add = have[: len(have) - len(gave)]
        return [add + ln if ln.strip() else ln for ln in new]
    if gave.endswith(have):
        drop = gave[: len(gave) - len(have)]
        return [ln[len(drop):] if ln.startswith(drop) else ln for ln in new]
    return new


def _norms(line: str) -> tuple[str, str, str]:
    return line.rstrip(), line.strip(), " ".join(line.translate(_ASCII).split())


def _line_matches(lines: list[str], want: list[str]) -> tuple[list[int], str]:
    """(start lines where ``want`` matches, how), from the strictest rule that finds any. Each line is normalised
    once; a window is compared only where its first line already matches (linear in the file for a real edit)."""
    n = len(want)
    if not n or n > len(lines):
        return [], ""
    for k, how in ((0, "rstrip"), (1, "strip"), (2, "ascii")):
        w = [_norms(x)[k] for x in want]
        norm = [_norms(x)[k] for x in lines]
        got = [i for i in range(len(lines) - n + 1) if norm[i] == w[0] and norm[i : i + n] == w]
        if got:
            return got, how
    return [], ""


_WORD = re.compile(r"\w+")
NEAR_CANDIDATES = 8  # windows scored closely on a miss, after a cheap first pass over the whole file
NEAR_CHARS = 400  # of one line compared character by character


def _nearest(lines: list[str], old: str, k: int = WINDOW) -> list[tuple[int, int]]:
    """The ``k`` windows of the file closest to ``old`` (same number of lines), as (start, end) line ranges.

    Two passes, so a miss costs about the file's size, never its size times ``old``'s squared: every window gets a
    cheap score (its lines found in ``old``, else the share of their words that ``old`` has), summed with a sliding
    window; only the best few are then compared line by line, character by character, each line capped."""
    want = old.removesuffix("\n").split("\n")
    n = max(1, len(want))
    if not lines:
        return []
    exact = {x.strip() for x in want if x.strip()}
    words = set(_WORD.findall(old))
    per = []
    for ln in lines:
        st = ln.strip()
        if st and st in exact:
            per.append(1.0)
        else:
            toks = _WORD.findall(ln)
            per.append(0.9 * sum(t in words for t in toks) / len(toks) if toks else 0.0)
    windows = max(1, len(lines) - n + 1)
    acc = sum(per[:n])
    cheap = [(acc, 0)]
    for i in range(1, windows):
        acc += per[i + n - 1] - per[i - 1]
        cheap.append((acc, i))
    cheap.sort(key=lambda x: (-x[0], x[1]))
    pick: list[int] = []
    for score, i in cheap:
        if score <= 0 or len(pick) >= NEAR_CANDIDATES:
            break
        if all(abs(i - j) >= n for j in pick):
            pick.append(i)
    scored = []
    for i in pick:
        got = lines[i : i + n]
        ratio = sum(difflib.SequenceMatcher(None, a.strip()[:NEAR_CHARS], b.strip()[:NEAR_CHARS], autojunk=False)
                    .ratio() for a, b in zip(got, want, strict=False)) / n  # fmt: skip
        scored.append((ratio, i))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(i, min(len(lines), i + n)) for ratio, i in scored if ratio >= 0.35][:k]


def numbered(lines: list[str], a: int, b: int) -> str:
    """Lines ``a``..``b`` (0-based, end excluded) numbered from 1, as ``project_read`` shows them."""
    return "\n".join(f"{i + 1:>5}  {lines[i]}" for i in range(a, b))


def _find(text: str, lines: list[str], old: str, idx: int, replace_all: bool) -> list[Span]:
    count = text.count(old)
    if count > MAX_MATCHES:
        raise EditError(f"edit {idx}: `old` matches {count} times: more than {MAX_MATCHES} at once is refused. "
                        "Quote a longer `old`, or rewrite the file with project_write.")  # fmt: skip
    if count == 1 or (count > 1 and replace_all):
        spans, at, line, seen = [], 0, 0, 0
        for _ in range(count):
            pos = text.index(old, at)
            line += text.count("\n", seen, pos)  # counted from the previous match: linear in the file
            seen = pos
            # the lines ``old`` touches: a final newline ends its last line, it does not reach into the next one
            spans.append(Span(line, line + old.count("\n") + (0 if old.endswith("\n") else 1), "exact", pos))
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
    if len(starts) > MAX_MATCHES:
        raise EditError(f"edit {idx}: `old` matches {len(starts)} places: more than {MAX_MATCHES} at once is "
                        "refused. Quote a longer `old`.")  # fmt: skip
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


def _line_starts(text: str) -> list[int]:
    """Character offset of each line's start (``text.split("\n")`` lines)."""
    out, at = [0], text.find("\n")
    while at >= 0:
        out.append(at + 1)
        at = text.find("\n", at + 1)
    return out


def apply(text: str, edits: list[dict]) -> Result:
    """All ``edits`` ({old, new, replace_all?}) applied to ``text``, or EditError and nothing applied.

    Every edit becomes a character range of the original text (an exact match: its characters; a match by lines:
    those whole lines) and its replacement; ranges that overlap are refused, then the text is rebuilt in one pass.
    Linear in the file and the number of matches (a ``replace_all`` of many matches never rebuilds the file per
    match). Where each edit landed in the new text is counted, never searched for."""
    if not isinstance(edits, list) or not edits:
        raise EditError("give at least one edit: {old, new}.")
    if len(edits) > MAX_EDITS:
        raise EditError(f"at most {MAX_EDITS} edits in one call: split the change.")
    lines = text.split("\n")
    starts = _line_starts(text)
    crlf = text.count("\r\n") * 2 > text.count("\n") > 0  # a Windows-style file: replaced lines keep their \r
    plan: list[tuple[int, int, str, int, int, Span]] = []  # (char start, char end, replacement, edit, line, span)
    notes: list[str] = []
    total = 0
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
        total += len(found)
        if total > MAX_MATCHES:
            raise EditError(f"more than {MAX_MATCHES} replacements in one call: split the change.")
        for span in found:
            if span.how == "exact":
                lead = text[starts[span.start] : span.exact_at]
                if lead and not lead.strip() and old == old.lstrip() and new.startswith(lead):
                    # `old` quoted from its first character, `new` written with the line's indentation: the
                    # indentation is already in the file, never doubled
                    new_at = new[len(lead) :]
                    notes.append(f"edit {n}: `new` repeated the line's indentation; it was written once")
                else:
                    new_at = new
                plan.append((span.exact_at, span.exact_at + len(old), new_at, n, span.start, span))
                continue
            want = old.removesuffix("\n").split("\n")
            got = lines[span.start : span.end]
            new_lines = new.removesuffix("\n").split("\n") if new.strip() else []
            if span.how in ("strip", "ascii"):
                new_lines = reindent(got, want, new_lines)
            if crlf and got and all(x.endswith("\r") for x in got[:-1] or got):
                new_lines = [x if x.endswith("\r") else x + "\r" for x in new_lines]
            a = starts[span.start]
            b = starts[span.end] - 1 if span.end < len(starts) else len(text)  # the last line, without its newline
            repl = "\n".join(new_lines)
            if not new_lines:  # the lines go, with one of their newlines
                if span.end < len(starts):
                    b += 1
                elif a > 0:
                    a -= 1
            plan.append((a, b, repl, n, span.start, span))
            notes.append(f"edit {n}: matched with {'trailing spaces' if span.how == 'rstrip' else 'spacing'} set aside"
                         + (" and typographic quotes read as ASCII" if span.how == "ascii" else "")
                         + ("; the new lines got the file's indentation" if span.how != "rstrip" else ""))  # fmt: skip
    plan.sort(key=lambda x: (x[0], x[1]))
    reach, reach_n = -1, 0
    for a, b, _, n, line, _span in plan:
        if a < reach:
            raise EditError(f"edits {reach_n} and {n} touch the same text (line {line + 1}): merge them into one "
                            "edit." if reach_n != n else f"edit {n}: its matches overlap; quote a longer `old`.")  # fmt: skip
        if b > reach:
            reach, reach_n = b, n
    parts, changed, at = [], [], 0
    for a, b, repl, _n, _line, _span in plan:
        parts += [text[at:a], repl]
        at = b
    out = "".join(parts) + text[at:]
    # where each edit landed in the new text: the lines before it, plus the lines the earlier edits added
    shift, prev, line_at = 0, 0, 0
    for a, b, repl, _n, _line, _span in plan:
        line_at += text.count("\n", prev, a)
        prev = a
        piece = repl.removesuffix("\n")
        if piece:
            first = line_at + shift
            changed.append((first, first + piece.count("\n") + 1))
        shift += repl.count("\n") - text.count("\n", a, b)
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
