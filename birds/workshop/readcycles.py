"""Advisory only for Qwen Code, separate from the local runner's harness.repeats.Ladder.

The relay is stateless. Look back at most 16 completed, serial, read-only calls in the
current request. Keep only digests for comparison, never log or persist the history.
Unlike Gemini CLI's loop recovery, a second detection cannot stop a turn here. The
model keeps every tool, decides the next action and decides when its work is complete.
"""

from __future__ import annotations

import hashlib
import json

_READS = frozenset({
    "read_file", "read_many_files", "glob", "grep_search", "list_directory",
    "web_search", "web_fetch", "read_attachment", "bird_web_search", "bird_read_page",
    "mcp__bird__read_attachment", "mcp__bird__web_search", "mcp__bird__read_page",
    "mcp__bird__bird_web_search", "mcp__bird__bird_read_page",
})
_MAX_PERIOD = 5
_CYCLES = 3
_NOTE = (
    "The latest sequence of read-only checks returned the same results several times. "
    "Consider using those results or trying a different check for any unresolved point. "
    "Decide what remains to be done from the user's request."
)


def _digest(obj) -> bytes:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).digest()


def _pair(assistant, result) -> tuple[bytes, bytes] | None:
    if not isinstance(assistant, dict) or assistant.get("role") != "assistant":
        return None
    if not isinstance(result, dict) or result.get("role") != "tool":
        return None
    content = result.get("content")
    # Qwen Code 0.29.9 sends OpenAI text parts. Ignore media and incomplete blocks.
    if isinstance(content, list):
        if not content or not all(isinstance(p, dict) and p.get("type") == "text"
                                  and isinstance(p.get("text"), str) for p in content):
            return None
    elif not isinstance(content, str):
        return None
    calls = assistant.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        return None
    call = calls[0]
    cid = call.get("id")
    if not isinstance(cid, str) or not cid or result.get("tool_call_id") != cid:
        return None
    fn = call.get("function")
    if call.get("type") != "function" or not isinstance(fn, dict):
        return None
    name = fn.get("name")
    if not isinstance(name, str) or name not in _READS or result.get("name", name) != name:
        return None
    args = fn.get("arguments")
    try:
        if isinstance(args, str) and len(args) <= 8192:
            args = json.loads(args)
        if not isinstance(args, dict):
            return None
        # A fresh call id is normal. A different status, error or result is progress.
        return _digest([name, args]), _digest({k: v for k, v in result.items() if k != "tool_call_id"})
    except (ValueError, TypeError, RecursionError):
        return None  # optional hint, never a reason to reject the request


def advise(messages: list) -> tuple[list, int]:
    """Return a copy with one transient system hint at the exact threshold, plus the cycle length."""
    if len(messages) < 10:
        return messages, 0
    recent = []
    for i in range(1, min(len(messages) // 2, _MAX_PERIOD * _CYCLES + 1) + 1):
        pair = _pair(messages[-2 * i], messages[-2 * i + 1])
        if pair is None:
            break
        recent.append(pair)
    for width in range(1, _MAX_PERIOD + 1):
        rounds = 5 if width == 1 else _CYCLES
        size = width * rounds
        cycle = recent[:width]
        if len(recent) < size or recent[:size] != cycle * rounds:
            continue
        # Check the first earlier call too, to avoid reminding at each rotation (ABABABA…).
        # A single query with alternating responses is not a cycle of distinct reads.
        if (len(recent) > size and recent[size] == cycle[0]) or len({key for key, _ in cycle}) < width:
            break
        first = messages[0]
        if isinstance(first, dict) and first.get("role") == "system":
            content = first.get("content")
            if not isinstance(content, str) or content.endswith(_NOTE):
                break
            return [dict(first, content=content + "\n\n" + _NOTE), *messages[1:]], width
        return [{"role": "system", "content": _NOTE}, *messages], width
    return messages, 0
