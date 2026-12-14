"""Parse model output: reasoning, answer text and tool calls in Qwen3.5's native format.

<tool_call>
<function=name>
<parameter=key>
value
</parameter>
</function>
</tool_call>

A small model does not always close what it opens. A call whose content is whole is read even when a closing tag
is missing or misspelt (``</tool_call>`` or ``</function>`` absent, ``</function=name>``), when the outer
``<tool_call>`` is absent, when names are written ``<function name="x">`` / ``<parameter name="k">``, when a value
lacks its ``</parameter>``, or when the arguments are a JSON object inside ``<function=…>``. A call cut in the
middle of a value (``max_tokens``) is never read: nothing runs on half an argument. A call shown between
backticks in a sentence is an example, not a call.
"""

from __future__ import annotations

import json
import re

_OPEN = re.compile(r"(?:<tool_call>\s*)?<function(?:=|\s+name=)\s*[\"']?([\w.\- ]+?)[\"']?\s*>")
# A source file may contain real </parameters> and </functions> tags. They
# are not protocol delimiters. Keep the model's alternate </function=name>.
_END = re.compile(r"</function(?=[\s=>])[^>]*>(?:\s*</tool_call>)?|</tool_call>")
_PARAM = re.compile(
    r"<parameter(?:=|\s+name=)\s*[\"']?([\w\-]+)[\"']?\s*>\n?(.*?)\n?"
    r"(?:</parameter(?=[\s=>])[^>]*>|(?=<parameter[=\s])|\Z)", re.S
)
_PARAM_END = re.compile(r"</parameter(?=[\s=>])[^>]*>\s*\Z")
_THINK = re.compile(r"<think>(.*?)</think>", re.S)
_CALL_START = re.compile(r"\s*(?:<function\b|[{\[]|\Z)")
_CALL_MARKER = re.compile(r"<tool_call>\s*(?:<function\b)?|<function\b")
TOOL_OPEN = "<tool_call>"
_FILE_CHANGES = frozenset(("write_file", "project_write", "edit_file", "project_edit", "edit"))


def _value(raw: str):
    try:
        v = json.loads(raw)
    except (ValueError, TypeError):
        return raw
    if isinstance(v, (int, float)) and not isinstance(v, bool) and json.dumps(v) != raw.strip():
        return raw  # « 3.10 », « 1e3 », « 007 »: decoding would rewrite what the model wrote (a version, a code)
    return v


def _inline_example(text: str, pos: int) -> bool:
    """The tag at ``pos`` sits between single backticks on its line: the answer shows a call, it does not make one."""
    line = text[text.rfind("\n", 0, pos) + 1 : pos]
    return line.replace("```", "").count("`") % 2 == 1


def _json_args(body: str):
    from birds.harness.coerce import parse_json_like  # standard library only; imported late (no cycle at import)

    try:
        v = parse_json_like(body.strip())
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def _calls(text: str, truncated: bool) -> tuple[list[dict], int | None, bool]:
    """Keep offsets through the *last* call. A valid prefix is not a valid batch."""
    calls, first, pos, through = [], None, 0, 0
    while m := _OPEN.search(text, pos):
        pos = m.end()
        if _inline_example(text, m.start()):
            continue
        end, nxt = _END.search(text, m.end()), _OPEN.search(text, m.end())
        if end and (nxt is None or end.start() <= nxt.start()):
            body, pos = text[m.end() : end.start()], end.end()
        else:  # never closed: whole only if its last value was closed
            body = text[m.end() : nxt.start() if nxt else len(text)]
            if not _PARAM_END.search(body) or (truncated and not nxt):
                return [], None, True
            pos = nxt.start() if nxt else len(text)
        name = m.group(1).strip()
        strict = name.casefold() in _FILE_CHANGES
        params = [] if strict and body.lstrip().startswith("{") else list(_PARAM.finditer(body))
        if params:
            args = {}
            consumed = 0
            for param in params:
                key, raw = param.groups()
                # Never execute part of a write. Duplicate keys used to overwrite
                # a complete body, and HTML outside a parameter vanished silently.
                if strict and (key in args or body[consumed:param.start()].strip()):
                    return [], None, True
                args[key] = _value(raw)
                consumed = param.end()
            if strict and (body[consumed:].strip() or not _PARAM_END.search(body)):
                return [], None, True
        elif body.strip().startswith("{"):
            args = _json_args(body)
            if args is None:
                return [], None, True
        elif body.strip():
            return [], None, True
        else:
            args = {}
        if dangling_call(text[through:m.start()]) is not None:
            return [], None, True
        calls.append({"name": name, "arguments": args})
        through = pos
        first = m.start() if first is None else first
    if calls:
        rest = text[through:]
        if dangling_call(rest) is not None or (truncated and rest.strip()):
            return [], None, True
    return calls, first, False


def dangling_call(content: str) -> int | None:
    """Where ``content`` opens a tool call it never finishes (cut, or unreadable), else None. « entre <tool_call> et
    </tool_call> » in a sentence and a call shown between backticks are text, not a call."""
    pos = 0
    while (i := content.find(TOOL_OPEN, pos)) >= 0:
        pos = i + len(TOOL_OPEN)
        if not _inline_example(content, i) and _CALL_START.match(content, pos):
            return i
    m = next((m for m in _OPEN.finditer(content) if not _inline_example(content, m.start())), None)
    return m.start() if m else None


def multiple_calls(content: str) -> bool:
    """Include malformed calls and bare function tags, but not inline examples."""
    starts = (m for m in _CALL_MARKER.finditer(content) if not _inline_example(content, m.start()))
    return next(starts, None) is not None and next(starts, None) is not None


def parse_output(text: str) -> dict:
    """{'reasoning': str, 'content': str, 'tool_calls': [{'name', 'arguments'}]} from raw generated text."""
    return parse_step(text)[0]


def parse_step(text: str, *, truncated: bool = False) -> tuple[dict, bool]:
    """Also tell the chat loop whether any native call failed, before attempting alternative syntaxes."""
    text = text.replace("<|im_end|>", "")
    reasoning = ""
    if "</think>" in text:
        reasoning, text = text.split("</think>", 1)
        reasoning = reasoning.replace("<think>", "").strip()
        more = [m.strip() for m in _THINK.findall(text)]  # a second reasoning block after the first
        if more:
            reasoning, text = "\n\n".join([reasoning, *more]).strip(), _THINK.sub("", text)
        if not text.strip() and _OPEN.search(reasoning):  # the call was written inside the reasoning block
            cut = _OPEN.search(reasoning).start()
            reasoning, text = reasoning[:cut].strip(), reasoning[cut:]
    elif text.lstrip().startswith("<think>"):  # opened, never closed: the tag itself is never part of an answer
        text = text.lstrip()[len("<think>") :]
    calls, first, broken = _calls(text, truncated)
    content = text[:first].strip() if calls else text.strip()
    return {"reasoning": reasoning, "content": content, "tool_calls": calls}, broken
