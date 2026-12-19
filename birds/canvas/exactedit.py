"""Exact text edits of one file, all or nothing (the work loop's ``project_edit``, docs/CODE_PROJECTS.md).

Each edit replaces ``old`` by ``new``. Every ``old`` is looked up in the file *before* any edit is applied; each must
match exactly once (or ``replace_all``), two edits may not touch the same lines, and if one edit fails nothing is
applied. The error names the edit and the reason, with line numbers, so the model can fix its call instead of
guessing:

- « edit 2: `old` matches 3 times (lines 40, 88, 131) » followed by each match with the line before and after it,
  numbered, and the one argument that settles it: ``"line": 88`` (the line of the match to change), or replace_all;
- « edit 3: not found. Nearest lines 52-58: » followed by those lines, numbered.

An error is written so that the next call can be right without reading the file again (the file has not changed):
it shows the lines themselves. Owner's report, 11/12/2026 (production, « Mini GTA 3D »): the same one-line edit of
a `for` loop failed three times in six seconds, the file read again in between; the error named line numbers but
showed no line, or said « this change looks done already » because the replacement's text stood somewhere else in
the file (docs/measures/edit-failures-2026-12-11.md).

When `old` is found several times, two things settle it without a guess: the edit's ``line`` (the match that
covers that line of the file, as project_read numbers it), or `old` being a whole line of the file in exactly one
place while its other occurrences are parts of longer lines (« x = 1 » against « max = 10 »).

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

import dataclasses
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
    """An edit that cannot be applied: the message is meant for the model (what failed, where, what to do).
    ``near``: on a miss, the line ranges (0-based, end excluded) of the file closest to `old`."""

    def __init__(self, message: str, near: list[tuple[int, int]] | None = None, *, missing: int | None = None):
        super().__init__(message)
        self.near = near or []
        self.missing = missing  # 1-based edit whose old text is absent, never an ambiguous match


@dataclass
class Span:
    start: int  # first line (0-based) of the match in the file
    end: int  # one past its last line
    how: str  # exact | rstrip | strip | ascii
    exact_at: int = -1  # character offset when ``how == "exact"`` and the match is not on whole lines
    note: str = ""  # how one of several matches was chosen (``line``, the only whole line), said in the result


def _lead(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def reindent(found: list[str], old: list[str], new: list[str]) -> list[str]:
    """``new`` with the indentation the file has where ``old`` was found ignoring indentation. The shift is read on
    the first non-blank line pair: the file's indentation is the model's plus a prefix (added to every non-blank
    replacement line) or minus one (taken from the lines that start with it). When ``new`` already carries the
    file's indentation (the model quoted ``old`` flush left but wrote ``new`` in place), it is written as is: never
    indented twice. When the two indentations are of different kinds (a tab against spaces) and ``new`` carries the
    model's own, that prefix is swapped for the file's. Anything else: ``new`` as written."""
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
    if gave and all(ln.startswith(gave) for ln in new if ln.strip()):
        # another kind of indentation altogether (the file has a tab, the model typed spaces in `old` and in `new`
        # alike): the model's prefix is swapped for the file's, what follows it is kept
        return [have + ln[len(gave):] if ln.strip() else ln for ln in new]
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


def _whole_lines(lines: list[str], want: list[str]) -> list[int]:
    """Start lines where ``want`` is whole lines of the file, leading and trailing spaces set aside."""
    n, w = len(want), [x.strip() for x in want]
    if not n or n > len(lines):
        return []
    norm = [x.strip() for x in lines]
    return [i for i in range(len(lines) - n + 1) if norm[i] == w[0] and norm[i : i + n] == w]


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


MANY_SHOWN = 6  # matches shown with their context when `old` is found several times


def _many(lines: list[str], spans: list[tuple[int, int]], idx: int, count: int, what: str, line: int | None) -> EditError:
    """`old` found ``count`` times and nothing settles which: every match (the first MANY_SHOWN) with the line
    before and after it, and the one argument to add. The first line keeps « matches N times (lines …) »: the page
    reads the count and the lines from it (birds/web/project_errors.py)."""
    where = ", ".join(str(a + 1) for a, _ in spans[:8]) + (", …" if count > 8 else "")
    shown = "\n...\n".join(numbered(lines, max(0, a - 1), min(len(lines), b + 1)) for a, b in spans[:MANY_SHOWN])
    first = spans[0][0] + 1
    if line and sum(a <= line - 1 < b for a, b in spans) > 1:
        return EditError(f"edit {idx}: `old` matches {count} {what} (lines {where}): "
                         f"Multiple matches cover line {line}. Quote a longer unique `old`. No change was saved.")
    miss = f" No match covers line {line}." if line else ""
    return EditError(
        f"edit {idx}: `old` matches {count} {what} (lines {where}):{miss}\n{shown}\n"
        f"To change one of them, send this same edit with \"line\": the number of the line where that match starts "
        f"(for the first one: \"line\": {first}); to change all {count}, set \"replace_all\": true. The file has not "
        "changed: do not read it again.")  # fmt: skip


def _pick(spans: list[Span], line: int | None) -> Span | None:
    """The one match that covers ``line`` (1-based, as project_read numbers it), when exactly one does."""
    if not line:
        return None
    got = [s for s in spans if s.start <= line - 1 < s.end]
    return dataclasses.replace(got[0], note=f"the match at line {got[0].start + 1} was changed (\"line\": {line})") \
        if len(got) == 1 else None  # fmt: skip


def _find(text: str, lines: list[str], old: str, idx: int, replace_all: bool, line: int | None = None) -> list[Span]:
    count = text.count(old)
    if count > MAX_MATCHES:
        raise EditError(f"edit {idx}: `old` matches {count} times: more than {MAX_MATCHES} at once is refused. "
                        "Quote a longer `old`, or rewrite the file with project_write.")  # fmt: skip
    height = old.count("\n") + (0 if old.endswith("\n") else 1)
    want = old.removesuffix("\n").split("\n")
    if count:
        spans, at, row, seen = [], 0, 0, 0
        for _ in range(count):
            pos = text.index(old, at)
            row += text.count("\n", seen, pos)  # counted from the previous match: linear in the file
            seen = pos
            # the lines ``old`` touches: a final newline ends its last line, it does not reach into the next one
            spans.append(Span(row, row + height, "exact", pos))
            at = pos + len(old)
        if count == 1 or replace_all:
            return spans
        one = _pick(spans, line)
        if one is not None:
            return [one]
        # A supplied line selects a repeated occurrence. Never silently choose a different
        # line on the strength of the whole-line heuristic when this selector is stale.
        if line is not None:
            raise _many(lines, [(s.start, s.end) for s in spans], idx, count, "times", line)
        # `old` is a whole line (or whole lines) of the file in exactly one place, its other occurrences are parts
        # of longer lines: that place is the one quoted (« x = 1 » against « max = 10 »). Counted with the
        # indentation set aside: « x = 1 » at the top and « ····x = 1 » in a function are two whole lines, and
        # which one a flush-left quote meant is a guess (review 12/12/2026), so the error lists both
        whole, how = _line_matches(lines, want)
        if len(whole) == 1 and how in ("rstrip", "strip") and len(_whole_lines(lines, want)) == 1:
            return [Span(whole[0], whole[0] + len(want), how, note=(
                f"`old` is also part of {count - 1} longer line{'s' if count > 2 else ''}; the one place where it "
                f"is the whole line (line {whole[0] + 1}) was changed"))]  # fmt: skip
        raise _many(lines, [(s.start, s.end) for s in spans], idx, count, "times", line)
    starts, how = _line_matches(lines, want)
    if len(starts) > MAX_MATCHES:
        raise EditError(f"edit {idx}: `old` matches {len(starts)} places: more than {MAX_MATCHES} at once is "
                        "refused. Quote a longer `old`.")  # fmt: skip
    found = [Span(s, s + len(want), how) for s in starts]
    if len(found) == 1 or (found and replace_all):
        return found
    if found:
        one = _pick(found, line)
        if one is not None:
            return [one]
        raise _many(lines, [(s.start, s.end) for s in found], idx, len(found), "places once spacing is set aside", line)
    near = _nearest(lines, old)
    if not near:
        raise EditError(f"edit {idx}: `old` is not in the file, and nothing in it is close. Read the file again "
                        "(project_read) and quote its lines exactly.", missing=idx)  # fmt: skip
    shown = "\n...\n".join(f"lines {a + 1}-{b}:\n{numbered(lines, a, b)}" for a, b in near)
    raise EditError(f"edit {idx}: `old` is not in the file. The nearest lines are:\n{shown}\nQuote the lines exactly "
                    "as they are (without the line numbers), then call project_edit again. The file has not "
                    "changed: do not read it again.", near, missing=idx)  # fmt: skip


def _done(text: str, lines: list[str], new: str, idx: int, err: EditError) -> EditError:
    """`old` is not in the file and the text of `new` is. Either the change was made already (this same edit sent
    twice), or `old` was misquoted and `new` happens to stand somewhere else (a common line: another loop with the
    same bounds). The file alone cannot tell which, so the error shows where `new` is and the other lines close to
    `old`: the model sees which of the two it is, without reading the file again. (Until 11/12/2026 it said « this
    change looks done already. Read the file to check », whatever the place: a wrong diagnosis in the second case,
    and the nearest lines were withheld.)"""
    at = text.index(new)
    a = text.count("\n", 0, at)
    b = min(len(lines), a + new.removesuffix("\n").count("\n") + 1)
    more = text.count(new) - 1
    here = numbered(lines, a, min(b, a + 8)) + ("\n..." if b > a + 8 else "")
    others = [(x, y) for x, y in err.near if y <= a or x >= b]
    close = "\n...\n".join(f"lines {x + 1}-{y}:\n{numbered(lines, x, y)}" for x, y in others)
    return EditError(
        f"edit {idx}: `old` is not in the file, but `new` already is (line{'s' if b - a > 1 else ''} "
        f"{a + 1}{f'-{b}' if b - a > 1 else ''}{f', and {more} more place' + ('s' if more > 1 else '') if more else ''}):\n"
        f"{here}\nIf that is the place you meant to change, the change is already made: do not send it again, go on. "
        + (f"If you meant another place, these are the other lines closest to `old`:\n{close}\nQuote the lines of "
           "that place exactly as they are (without the line numbers)." if close else
           "If you meant another place, `old` is not written like that anywhere: quote that place's lines exactly "
           "as they are.")
        + " The file has not changed: do not read it again.", err.near)  # fmt: skip


@dataclass
class Result:
    text: str
    changed: list[tuple[int, int]]  # line ranges of the new text that each edit wrote (0-based, end excluded)
    notes: list[str]  # how edits matched when not exactly (« edit 1: matched with the indentation set aside »)

    # Per replacement: original line, saved line (both 1-based), start/end in text.
    # Character offsets, not whole lines. Adjacent content need not be disclosed.
    placements: list[tuple[int, int, int, int]] = dataclasses.field(default_factory=list, repr=False, compare=False)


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
        at_line = e.get("line")
        at_line = at_line if isinstance(at_line, int) and not isinstance(at_line, bool) and at_line > 0 else None
        try:
            found = _find(text, lines, old, n, bool(e.get("replace_all")), at_line)
        except EditError as err:
            if new.strip() and new in text and err.missing is not None:
                raise _done(text, lines, new, n, err) from None
            raise
        total += len(found)
        if total > MAX_MATCHES:
            raise EditError(f"more than {MAX_MATCHES} replacements in one call: split the change.")
        for span in found:
            if span.note:
                notes.append(f"edit {n}: {span.note}")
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
            if span.note and span.how == "rstrip":
                continue  # the whole line, as quoted: nothing was set aside worth a second note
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
    placements = []
    shift, prev, line_at, delta = 0, 0, 0, 0
    for a, b, repl, _n, _line, _span in plan:
        line_at += text.count("\n", prev, a)
        prev = a
        start = a + delta
        placements.append((_line + 1, line_at + shift + 1, start, start + len(repl)))
        delta += len(repl) - (b - a)
        piece = repl.removesuffix("\n")
        if piece:
            first = line_at + shift
            changed.append((first, first + piece.count("\n") + 1))
        shift += repl.count("\n") - text.count("\n", a, b)
    return Result(out, changed, notes, placements)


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


def feedback(result: Result, redact, *, show_indent: bool = False) -> str:
    """Preview replacement fragments. Optionally reproduce the leading spaces, never neighbouring code."""
    count = len(result.placements)
    title = f"Saved {count} replacement{'s' if count != 1 else ''}. Fragments by new line number"
    if result.notes:
        title += " (matching or spacing adjusted)"
    output = title + ":"
    for old_line, line, start, end in result.placements:
        if start == end:
            output += f"\n- original line {old_line}: deletion"
        else:
            # Redact before clipping. Extra input gives the redactor lookahead
            # around the output boundary. Omit an entire sensitive fragment.
            piece = result.text[start:min(start + 2048, end)]
            if redact(piece) != piece:
                output += f"\n+ {line}: [redacted]"
            else:
                for offset, row in enumerate(piece.removesuffix("\n").split("\n")):
                    row = row.removesuffix("\r")
                    safe = "".join(c if c.isprintable() else ascii(c)[1:-1] for c in row[:180])
                    # For an indented whole-line edit, use project_read columns
                    # on the web. Never copy text from the untouched prefix.
                    indent = 0
                    if show_indent and offset == 0:
                        bound = max(0, start - 65)
                        bol = result.text.rfind("\n", bound, start) + 1
                        if 0 < start - bol <= 64 and result.text[bol:start].strip(" ") == "":
                            indent = start - bol
                    marker = "  " + " " * indent if indent else ": "
                    output += f"\n+ {line + offset}" + marker + safe
                    if len(row) > 180:
                        output += " [line clipped]"
                    if len(output) > 740:
                        break
                if end - start > len(piece) and len(output) <= 740:
                    output += "\n[fragment clipped]"
        if len(output) > 740:
            return output[:740] + "\n[preview clipped, use project_read for more]"
    return output
