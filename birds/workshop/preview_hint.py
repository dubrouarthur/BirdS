"""One transient diagnostic for an Atelier preview. Never infer status from shell stdout."""
from __future__ import annotations

import json

from .preview_stdio import MAX_CALLS, MAX_LINE, WIDTHS, _number, _touch_replay, flow_checks

_NAME = "mcp__preview__check_page"
_PREFIX = "Bird preview observation: "
_JPEG = "\n[Tool 'check_page' provided the following image data with mime-type: image/jpeg]"
_FAILED = ("The last check_page {action} did not produce the expected result. "
           "Inspect the tested control, assertion and implementation. If the user requested changes, "
           "fix the cause within scope. Do not weaken the check.")
_TIME = ("The last check_page timed out. This does not establish a defect. Before concluding, "
         "diagnose what actually ran and distinguish a slow preview from a page issue.")


def _function(tool):
    if isinstance(tool, dict) and tool.get("type") == "function" and isinstance(tool.get("function"), dict):
        return tool["function"]
    return {}


def _diagnostic(data, checks):
    """Keep measured failures distinct from missing evidence. Never quote tool or page text."""
    notes = []
    if data.get("flow") == "failed":
        touch = data.get("touch_360") == "failed" and _touch_replay(checks[1])
        notes.append(_FAILED.format(action="touch action at 360 px" if touch else "action at 1280 px"))
    if data["timed_out"]:
        clicks = data.get("clicks")
        if _number(data.get("errors_total")) or (isinstance(clicks, dict) and _number(clicks.get("errors"))):
            notes.append("The browser recorded a JavaScript error.")
        for width in WIDTHS:
            row = data["widths"][str(width)]
            if row.get("rendered") is True and (_number(row.get("overflow_px")) or 0) > 1:
                notes.append(f"The page showed horizontal overflow at {width} px.")
        if not notes:
            return _TIME
        notes.append("The preview also timed out. Coverage is incomplete. Do not infer further defects from the delay.")
    return " ".join(notes)


def _receipt(assistant, result, media=None):
    """Match one serial CLI call and its exact MCP tool response. Ignore accompanying JPEGs."""
    if not isinstance(result, dict) or result.get("role") != "tool" or result.get("name", _NAME) != _NAME:
        return None
    if not isinstance(assistant, dict) or assistant.get("role") != "assistant" or result.get("is_error"):
        return None
    calls = assistant.get("tool_calls")
    cid = result.get("tool_call_id")
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(cid, str) or not cid:
        return None
    fn = _function(calls[0])
    if fn.get("name") != _NAME or calls[0].get("id") != cid:
        return None
    text = result.get("content")
    if isinstance(text, list) and text:
        if (not isinstance(text[0], dict) or text[0].get("type") != "text"
                or any(not isinstance(p, dict) or p.get("type") != "image_url" for p in text[1:])):
            return None
        text = text[0].get("text")
    raw = fn.get("arguments")
    if not all(isinstance(s, str) and len(s) <= MAX_LINE for s in (text, raw)):
        return None
    if _media(media):
        text = text.removesuffix(_JPEG * (len(media["content"]) - 1))
    try:
        args, data = json.loads(raw), json.loads(text)
        if not isinstance(args, dict) or set(args) - {"entry", "files", "flow"} or not isinstance(data, dict):
            return None
        checks = []
        if "flow" in args:
            checks = flow_checks(args["flow"])
            if data.get("flow_width") != 1280 or data.get("flow") not in (
                "failed", "passed", "inconclusive", "unverified"
            ):
                return None
        elif "flow" in data:
            return None
    except (ValueError, TypeError, RecursionError):
        return None
    remaining = data.get("remaining")
    widths = data.get("widths")
    if (type(remaining) is not int or not 0 <= remaining < MAX_CALLS or type(data.get("timed_out")) is not bool
            or type(data.get("rendered")) is not bool or not isinstance(widths, dict)
            or not all(isinstance(widths.get(str(w)), dict) for w in WIDTHS)):
        return None
    return remaining, _diagnostic(data, checks)


def _media(message):
    """Qwen Code splits a multimodal tool reply into a tool and this synthetic user turn."""
    if not isinstance(message, dict) or message.get("role") != "user":
        return False
    c = message.get("content")
    return (isinstance(c, list) and 2 <= len(c) <= 5
            and c[0] == {"type": "text", "text": "(attached media from previous tool call)"}
            and all(isinstance(p, dict) and p.get("type") == "image_url" for p in c[1:]))


def advise(messages, tools):
    if len(messages) < 3 or not isinstance(tools, list):
        return messages
    last = len(messages) - 1
    if _media(messages[last]):
        last -= 1
    latest = _receipt(messages[last - 1], messages[last], messages[-1])
    if not latest or not latest[1]:
        return messages
    names = [_function(tool).get("name") for tool in tools]
    if names.count(_NAME) != 1 or not ("edit" in names or "write_file" in names):
        return messages
    first = messages[0]
    if not isinstance(first, dict) or first.get("role") != "system":
        return messages
    policy = first.get("content")
    if not isinstance(policy, str) or _PREFIX in policy:
        return messages
    # The preview server counts down. Require every earlier receipt before advising
    # on a later check. A compacted history cannot restart the reminder sequence.
    remaining, note = latest
    expected = remaining + 1
    for i in range(last - 2, max(0, last - 66), -1):
        if _media(messages[i]) and i >= 2 and _receipt(messages[i - 2], messages[i - 1], messages[i]):
            continue
        if not isinstance(messages[i], dict) or messages[i].get("role") == "user":
            break
        prior = _receipt(messages[i - 1], messages[i], messages[i + 1])
        if prior:
            if prior != (expected, ""):
                return messages
            expected += 1
    if expected != MAX_CALLS:
        return messages
    follow = ("Verify the affected interaction within the remaining preview budget if safe."
              if remaining else "The preview budget is exhausted.")
    hint = f"{_PREFIX}{note} {follow} State what remains unverified."
    return [dict(first, content=policy + "\n\n" + hint), *messages[1:]]
