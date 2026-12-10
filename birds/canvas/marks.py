"""The inline marks of a document's text, as the editor writes them: « **gras** », « *italique* » / « _italique_ »,
« ++souligné++ », « `code` », « [libellé](https://…) », and the footnote call « [^clé] » as its own run.

The twin of ``birds/web/static/canvas-marks.js`` (the same cases: ``tests/fixtures/canvas_marks.json``), so the
page, the editor and the .docx draw the same text the same way.
"""

from __future__ import annotations

import re

_FN = re.compile(r"\[\^([\w-]{1,40})\]")
_CODE = re.compile(r"`([^`\n]+)`")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+|mailto:[^)\s]+)\)")
_PAIRS = (("b", "**"), ("b", "__"), ("u", "++"), ("i", "*"), ("i", "_"))
_ORDER = ("b", "u", "i", "code")
_WORD = re.compile(r"\w")
_OPEN = {"b": "**", "u": "++", "i": "*"}


def _is_word(ch: str) -> bool:
    return bool(ch) and bool(_WORD.match(ch))


def _close_at(s: str, i: int, mark: str) -> int:
    start = i + len(mark)
    if start >= len(s) or s[start].isspace():
        return -1
    j = s.find(mark, start + 1)
    while j != -1:
        while len(mark) == 2 and s[j + 2 : j + 3] == mark[0]:  # « ***a*** »: the bold closes on the last stars
            j += 1
        inside = s[start:j]
        after = s[j + 1 : j + 2]
        ok = (inside and not inside[-1].isspace() and "\n" not in inside
              and (len(mark) != 1 or (after != mark and not _is_word(after)))
              and (mark != "++" or s[j + 2 : j + 3] != "+"))  # fmt: skip
        if ok:
            return j
        j = s.find(mark, j + 1)
    return -1


def _opens(s: str, i: int, mark: str) -> bool:
    if not s.startswith(mark, i):
        return False
    before = s[i - 1] if i > 0 else ""
    if len(mark) == 1 and (_is_word(before) or s[i + 1 : i + 2] == mark):
        return False
    if mark in ("++", "__") and _is_word(before):  # « C++ », « snake__case »
        return False
    return True


def _sort(marks) -> list[str]:
    return [k for k in _ORDER if k in marks]


def _run(text: str, marks, href: str | None) -> dict:
    r = {"text": text, "marks": _sort(marks)}
    if href:
        r["href"] = href
    return r


def _merge(runs: list[dict]) -> list[dict]:
    out: list[dict] = []
    for r in runs:
        last = out[-1] if out else None
        if (last and "fn" not in last and "fn" not in r and last["marks"] == _sort(r["marks"])
                and last.get("href", "") == r.get("href", "")):  # fmt: skip
            last["text"] += r["text"]
        else:
            out.append({**r, "marks": _sort(r["marks"])})
    return out


def mark_runs(text: str, outer: tuple[str, ...] = (), href: str | None = None) -> list[dict]:
    """[{text, marks: ['b','i','u','code'], href?, fn?}]: the runs of an inline text, in order, with their marks."""
    s = str(text or "")
    out: list[dict] = []
    buf = ""

    def flush() -> None:
        nonlocal buf
        if buf:
            out.append(_run(buf, outer, href))
        buf = ""

    i = 0
    while i < len(s):
        m = _FN.match(s, i) if s[i] == "[" else None
        if m:
            flush()
            fn = {"text": "", "marks": list(outer), "fn": m.group(1)}
            if href:
                fn["href"] = href
            out.append(fn)
            i = m.end()
            continue
        m = _CODE.match(s, i) if s[i] == "`" else None
        if m:
            flush()
            out.append(_run(m.group(1), (*outer, "code"), href))
            i = m.end()
            continue
        m = _LINK.match(s, i) if s[i] == "[" and not href else None
        if m:
            flush()
            out.extend(mark_runs(m.group(1), outer, m.group(2)))
            i = m.end()
            continue
        done = False
        for k, mark in _PAIRS:
            if k in outer or not _opens(s, i, mark):
                continue
            j = _close_at(s, i, mark)
            if j < 0:
                continue
            flush()
            out.extend(mark_runs(s[i + len(mark) : j], (*outer, k), href))
            i = j + len(mark)
            done = True
            break
        if done:
            continue
        buf += s[i]
        i += 1
    flush()
    return _merge(out)


def _styled(runs: list[dict]) -> str:
    s, opened = "", []
    for r in runs:
        want = [k for k in r["marks"] if k != "code"]
        keep = 0
        while keep < len(opened) and keep < len(want) and opened[keep] == want[keep]:
            keep += 1
        for k in reversed(opened[keep:]):
            s += _OPEN[k]
        opened = opened[:keep]
        for k in want[keep:]:
            s += _OPEN[k]
            opened.append(k)
        if "fn" in r:
            s += f"[^{r['fn']}]"
        else:
            s += f"`{r['text']}`" if "code" in r["marks"] else r["text"]
    for k in reversed(opened):
        s += _OPEN[k]
    return s


def to_markdown(runs: list[dict]) -> str:
    """The Markdown of runs (``mark_runs``' inverse): a link outermost, then bold, underline, italic; code inside."""
    out, runs, i = "", _merge(list(runs or [])), 0
    while i < len(runs):
        href = runs[i].get("href")
        j = i
        while j < len(runs) and runs[j].get("href") == href:
            j += 1
        inner = _styled(runs[i:j])
        out += f"[{inner}]({href})" if href else inner
        i = j
    return out


def has_rich_marks(text: str) -> bool:
    """True when a text holds a mark the plain inline writer (bold, code) would not draw: italic, underline, a link."""
    return any(r.get("href") or "i" in r["marks"] or "u" in r["marks"] for r in mark_runs(text))
