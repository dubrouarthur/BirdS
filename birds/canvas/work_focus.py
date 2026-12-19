"""Model-only projection of ageing command output, opt-in and turn-local.

Keep the chronological ledger intact. Never infer success from output, request
a replay, or claim a result is recoverable from a file on the worker.
"""

from __future__ import annotations

import hashlib
import re

MAX_RESULTS = 8
MIN_CHARS = 4096
MAX_CHARS = 65536
KEEP_GENERATIONS = 2
# Preserve the whole output if even a middle line could be diagnostic. The
# receipt, not any pattern in untrusted text, establishes foreground success.
_PROTECT = re.compile(
    r"(?im)\b(?:[\w.]{0,80}error[s]?|failure[s]?|fail(?:ed)?|exception|traceback|warning[s]?|"
    r"timeout|timed out|panic|unexpected|denied|incomplete|bytes omitted|characters cut|truncated|erreur[s]?|échec|project_output)\b"
    r"|^[ \t]*(?:not ok\b|(?:def|class|function|const|export|import)\s|#include\b|diff --git\b|@@ )"
    r"|\[(?:stderr|diagnostic excerpt)\]")
_MARK = "[Earlier output shortened"
_CHECK = re.compile(r"(?:^|[\s;&|/])(?:pytest|unittest|jest|vitest|mocha|test|--test|check\.py)(?:\s|$)")


def _stamp(text):
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def remember(mem, index, gen, args, receipt, text):
    """Mark a candidate, storing only its location, generation and digest."""
    rows = mem.get("focus_runs", [])
    if (len(rows) >= MAX_RESULTS or not MIN_CHARS <= len(text) <= MAX_CHARS
            or args.get("background") or receipt.get("background") or not receipt.get("head")
            or receipt.get("complete") is not True or receipt.get("ok") is not True
            or type(receipt.get("exit")) is not int or receipt["exit"] != 0
            or any(receipt.get(k) for k in ("timed_out", "unverified", "error", "failed_checks", "empty_suite"))
            or (receipt.get("directory") or "") != (args.get("directory") or "")):
        return
    command = str(args.get("command") or "").strip()
    if not command or receipt.get("command") != command or _CHECK.search(command):
        return
    if _MARK in text or _PROTECT.search(text):
        return
    mem["focus_runs"] = [*rows, [index, gen, _stamp(text), False]]


def _excerpt(text):
    # Preserve complete lines. A large unbroken value is not a suitable excerpt.
    start = text.find("\n", 768, 1152)
    end = text.rfind("\n", len(text) - 1536, len(text) - 1024)
    if start < 0 or end < 0 or end - start < 1536:
        return text
    lines = text.count("\n", start + 1, end + 1)
    return (text[:start + 1] + f"{_MARK}: {lines} middle lines omitted. "
            "Only an excerpt is shown. No command was repeated.]\n" + text[end + 1:])


def project(rows, mem, gen, *, cached):
    """Keep the original prompt prefix stable after a fold. A detected cache
    vetoes new folds. A moved or changed row (handoff, microcompact) is stale."""
    view = rows
    for entry in mem.get("focus_runs", ()):
        index, seen, digest, folded = entry
        if not folded and (cached or gen - seen < KEEP_GENERATIONS):
            continue
        if not 0 <= index < len(rows) or rows[index].get("role") != "tool":
            continue
        text = rows[index].get("content")
        if not isinstance(text, str) or _stamp(text) != digest:
            continue
        excerpt = _excerpt(text)
        if excerpt is text:
            continue
        if view is rows:
            view = list(rows)
        view[index] = {**rows[index], "content": excerpt}
        entry[3] = True
    return view
