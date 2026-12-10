"""The chat route of a model's generations: ``/v1/chat/completions`` with the messages and the tools (the OpenAI tools
API, as vLLM, llama.cpp's llama-server and Hugging Face TGI serve it), read back into the one text shape the harness
parses (``birds.parse.parse_output``).

Why a second route. The raw route (``/v1/completions`` with the prompt rendered by the harness, ``llm.py``) is
byte-identical to the training format and stays the default. The chat route is what a model needs when the turn
carries images (they travel only as ``image_url`` content parts), and what an engine offers when it parses the
model's tool calls and reasoning itself (vLLM ``--enable-auto-tool-choice --tool-call-parser … --reasoning-parser …``,
llama-server ``--jinja``). Either way the agent reads the same text back:

    <reasoning>      (thinking on: the prompt opened it; the server's ``reasoning_content`` / ``reasoning``)
    </think>         (written here when the server split the reasoning off; a server that did not leaves it in)
    answer text      (``content``)
    <tool_call>…     (the server's parsed ``tool_calls``, written in the model's own tool-call format)

so parsing, repair, validation by schema, streaming of the answer and the reasoning panel stay the same code for
both routes. Nothing here decides anything: it only converts.

Images in tool results. A harness message may carry ``images`` (data URLs) next to its text: the screenshot of a
page Bird checked, a picture a tool made. On the chat route a tool message then goes out as a content list, its text
first, then one ``image_url`` part per picture (the shape llama-server accepts for a tool result, checked live on
Bird 35B Fast); on the raw route the text alone (the prompt the harness renders has no place for pixels), and the
``auto`` route takes the chat route for such a generation (llm.py). Only data URLs of PNG, JPEG or WebP pass, in
base64, each under ``MAX_IMAGE_BYTES`` and starting with its format's own bytes: never a remote URL (the server would
fetch it), never an SVG (a document, not pixels). Idea from kimi-code's tool-result images (MIT, ideas only, no code
copied).
"""

from __future__ import annotations

import base64
import binascii
import itertools
import json
import re

TEXT_CLOSE = "</think>"
MAX_IMAGE_BYTES = 5_000_000  # one image once decoded (models.ModelSpec.image_limits « bytes » of Bird 35B)
MAX_TOOL_IMAGES = 4  # images one tool result carries
_DATA_URL = re.compile(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/]+={0,2})")
_MAGIC = {"png": lambda b: b[:8] == b"\x89PNG\r\n\x1a\n", "jpeg": lambda b: b[:3] == b"\xff\xd8\xff",
          "webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP"}  # fmt: skip


def safe_image(url, max_bytes: int = MAX_IMAGE_BYTES) -> str | None:
    """``url`` when it is a data URL of a PNG, JPEG or WebP picture, in base64, at most ``max_bytes`` once decoded,
    whose bytes start as that format's do; None otherwise (a remote URL, an SVG, broken base64, too large)."""
    if not isinstance(url, str) or len(url) > 40 + (max_bytes * 4) // 3 + 4:
        return None
    m = _DATA_URL.fullmatch(url)
    if not m:
        return None
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except (binascii.Error, ValueError):
        return None
    return url if 0 < len(raw) <= max_bytes and _MAGIC[m.group(1)](raw) else None


def safe_images(urls, limit: int = MAX_TOOL_IMAGES) -> list[str]:
    """The data URLs of ``urls`` that ``safe_image`` accepts, ``limit`` at most."""
    if not isinstance(urls, list | tuple):
        return []
    return [u for u in (safe_image(x) for x in urls[: limit * 4]) if u][:limit]


def carries_images(chat: dict) -> bool:
    """This generation sends pixels: the turn's images, or a message (a tool result) that carries some."""
    return bool(chat.get("images")) or any(
        safe_images(m.get("images")) for m in chat.get("messages") or [] if isinstance(m, dict))


def call_text(name: str, arguments) -> str:
    """One call in the model's own format (the chat template's ``render_tool_calls``): what ``parse_output`` reads."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except ValueError:
            arguments = {"_raw": arguments}  # never silently dropped: validation by schema says what is wrong
    if not isinstance(arguments, dict):
        arguments = {"_raw": arguments}
    out = [f"<tool_call>\n<function={name}>\n"]
    for k, v in arguments.items():
        out.append(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\n</parameter>\n")
    out.append("</function>\n</tool_call>")
    return "".join(out)


class ChatDeltas:
    """Turns the chunks of a chat completion (streamed deltas, or one whole ``message``) into raw text pieces.

    ``thinking``: the generation was asked to reason (the raw prompt would end with an open ``<think>``). The server
    may split the reasoning off (``reasoning_content``, or ``reasoning`` for newer vLLM and llama-server) or leave it
    in ``content`` ending with ``</think>``: both come out the same. With reasoning asked and none seen, the content
    is held until it shows a ``</think>`` (the server did not split) or the generation ends (an empty reasoning)."""

    def __init__(self, thinking: bool):
        self.thinking = thinking
        self.reasoned = False  # reasoning came in its own field
        self.closed = not thinking  # the reasoning was closed (or there is none to close)
        self.opened = False  # a reasoning nobody asked for was opened with « <think> »
        self.held = ""  # content held while it is unknown whether the server split the reasoning
        self.calls: dict[int, dict] = {}
        self.finish: str | None = None

    def _reasoning(self, text: str) -> str:
        if not text:
            return ""
        self.reasoned = True
        if not self.thinking and not self.opened:
            self.opened, self.closed = True, False
            return "<think>" + text
        return text

    def _content(self, text: str) -> str:
        if not text:
            return ""
        if self.closed:
            return text
        if self.reasoned:
            self.closed = True
            return TEXT_CLOSE + text
        self.held += text  # reasoning asked, none split off: wait for « </think » or the end
        if TEXT_CLOSE in self.held:
            out, self.held, self.closed = self.held, "", True
            return out
        return ""

    def feed(self, obj: dict) -> str:
        choices = obj.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            return ""
        c = choices[0]
        if c.get("finish_reason"):
            self.finish = c["finish_reason"]
        d = c.get("delta") if isinstance(c.get("delta"), dict) else c.get("message") or {}
        if not isinstance(d, dict):
            return ""
        out = self._reasoning(d.get("reasoning_content") or d.get("reasoning") or "")
        out += self._content(d.get("content") if isinstance(d.get("content"), str) else "")
        for k, tc in enumerate(d.get("tool_calls") or []):
            if not isinstance(tc, dict):
                continue
            slot = self.calls.setdefault(tc.get("index", k) if isinstance(tc.get("index", k), int) else k,
                                         {"name": "", "arguments": ""})  # fmt: skip
            fn = tc.get("function") or {}
            if fn.get("name"):
                slot["name"] = fn["name"]
            args = fn.get("arguments")
            if isinstance(args, dict):
                slot["arguments"] = args
            elif isinstance(args, str) and isinstance(slot["arguments"], str):
                slot["arguments"] += args
        return out

    def flush(self) -> str:
        """What is left at the end of the generation: held content, the reasoning closed when the model finished
        (never when the length limit cut it: the harness's own budget forcing handles that), then the calls."""
        out = ""
        ended = self.finish not in ("length",)
        if self.held:
            out += (TEXT_CLOSE if ended else "") + self.held
            self.held, self.closed = "", ended
        calls = [c for _, c in sorted(self.calls.items()) if c.get("name")]
        if not self.closed and ended and (calls or self.reasoned):
            out += TEXT_CLOSE
            self.closed = True
        for c in calls:
            out += call_text(c["name"], c["arguments"])
        self.calls = {}
        return out


def openai_messages(messages: list[dict], images: list[str] | None = None) -> list[dict]:
    """The harness's messages in the OpenAI shape the servers validate: tool calls with ids and JSON-string
    arguments, each tool result with the id of its call (a harness note with no call gets an id of its own: the
    template then keeps the order), reasoning kept as ``reasoning_content`` when there is one, the turn's images
    (data URLs) as ``image_url`` parts of the LAST user message, and a tool result's own ``images`` as
    ``image_url`` parts after its text (``safe_images``: anything else is left out)."""
    out, pending, ids, notes = [], [], itertools.count(1), itertools.count(1)
    last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
    for i, m in enumerate(messages):
        role = m.get("role")
        if role == "assistant":
            msg = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("reasoning_content"):
                msg["reasoning_content"] = m["reasoning_content"]
            calls = []
            for c in m.get("tool_calls") or []:
                fn = c.get("function") if isinstance(c.get("function"), dict) else c
                args = fn.get("arguments")
                cid = c.get("id") or f"call_{next(ids)}"
                calls.append({"id": cid, "type": "function", "function": {
                    "name": fn.get("name", ""),
                    "arguments": args if isinstance(args, str) else json.dumps(args or {}, ensure_ascii=False)}})
                pending.append(cid)
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
        elif role == "tool":
            cid = m.get("tool_call_id") or (pending.pop(0) if pending else f"note_{next(notes)}")
            content = _text(m.get("content"))
            pics = safe_images(m.get("images"))
            if pics:  # [text, image_url…]: what the tool says, then what it saw
                content = [{"type": "text", "text": content},
                           *({"type": "image_url", "image_url": {"url": u}} for u in pics)]  # fmt: skip
            out.append({"role": "tool", "tool_call_id": cid, "content": content})
        else:
            if role == "user":
                pending = []
            content = m.get("content")
            if i == last_user and images:
                parts = [{"type": "image_url", "image_url": {"url": u}} for u in images]
                content = [*parts, {"type": "text", "text": _text(content)}]
            out.append({"role": role, "content": content if isinstance(content, list) else _text(content)})
    return out


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return "" if content is None else json.dumps(content, ensure_ascii=False)


def body(model: str, chat: dict, max_tokens: int, temperature: float, stream: bool, extra: dict | None) -> dict:
    """The request of one chat-route generation (sampling and per-call fields merged by the client)."""
    b = {"model": model, "messages": openai_messages(chat.get("messages") or [], chat.get("images") or []),
         "max_tokens": max_tokens, "temperature": temperature, "stream": stream,
         "chat_template_kwargs": dict(chat.get("kwargs") or {}),
         # keep « </think> » in the text: a server with no reasoning parser would otherwise drop it (a special token)
         # and glue the reasoning to the answer; vLLM honours it, llama-server ignores it
         "skip_special_tokens": False}  # fmt: skip
    if chat.get("tools"):
        b["tools"] = chat["tools"]
        b["tool_choice"] = "auto"
    return {**b, **(extra or {})}


def chars(chat: dict) -> int:
    return sum(len(_text(m.get("content"))) for m in chat.get("messages") or []) + len(
        json.dumps(chat.get("tools") or [], ensure_ascii=False))
