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
"""

from __future__ import annotations

import itertools
import json
import re

TEXT_CLOSE = "</think>"
_RESERVED_TAG = re.compile(r"<(?:/?(?:tool_call|function|parameter|think)\b|\|im_end\|>)")


def call_text(name: str, arguments) -> str:
    """One call in the model's own format (the chat template's ``render_tool_calls``): what ``parse_output`` reads."""
    # A name the native parser can't represent would silently disappear in a batch.
    if not isinstance(name, str) or not name.strip() or not re.fullmatch(r"[\w. -]+", name):
        raise ValueError("invalid tool name")
    if isinstance(arguments, str):
        arguments = json.loads(arguments) if arguments.strip() else {}
    if not isinstance(arguments, dict) or any(not re.fullmatch(r"[\w-]+", k) for k in arguments):
        raise ValueError("expected a tool arguments object")
    out = [f"<tool_call>\n<function={name}>\n"]
    for k, v in arguments.items():
        raw = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        if _RESERVED_TAG.search(raw):
            # A literal parser marker in HTML, JS or XML is data. Escape at
            # the JSON boundary so parse._value restores it without splitting the call.
            raw = json.dumps(v, ensure_ascii=False).replace("<", r"\u003c")
        out.append(f"<parameter={k}>\n{raw}\n</parameter>\n")
    out.append("</function>\n</tool_call>")
    return "".join(out)


_CUT_PATH = re.compile(r'"(?:path|file_path)"\s*:\s*("(?:[^"\\]|\\.)*")')


def unclosed_json(text: str) -> bool:
    """A JSON text that stops before its end: inside a string, or with an object or an array still open. What the
    output limit leaves of a call's arguments; a closed but broken text (a bad escape, a stray bracket) is not."""
    depth, in_str, esc = 0, False, False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth < 0:
                return False
    return in_str or depth > 0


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
        self.incomplete_calls = False
        self.cut: dict | None = None  # {name, path} of the call the output limit cut (never executed)
        self.finish: str | None = None
        self.at_limit = False  # the provider's usage says the output used all of max_tokens (llm.py sets it)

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
        calls = d.get("tool_calls") or []
        if not isinstance(calls, list):
            self.incomplete_calls = True
            return out
        indices = set()
        for k, tc in enumerate(calls):
            if not isinstance(tc, dict) or not isinstance(tc.get("function", {}), dict):
                self.incomplete_calls = True
                continue
            index = tc.get("index") if tc.get("index") is not None else k
            if type(index) is not int or index < 0 or index in indices:
                self.incomplete_calls = True
                continue
            indices.add(index)
            slot = self.calls.setdefault(index, {"name": "", "arguments": None})
            fn = tc.get("function") or {}
            if fn.get("name"):
                if slot["name"] and slot["name"] != fn["name"]:
                    self.incomplete_calls = True
                slot["name"] = fn["name"]
            args = fn.get("arguments")
            if isinstance(args, dict | str) and slot["arguments"] is None:
                slot["arguments"] = args
            elif isinstance(args, str) and isinstance(slot["arguments"], str):
                slot["arguments"] += args
            elif args is not None:
                self.incomplete_calls = True
        return out

    def _limit_cut(self) -> bool:
        """The last call's arguments are a JSON text that stops before its end (``unclosed_json``), or do not parse
        while the usage says every output token was spent: the output limit cut the call."""
        args = self.calls[max(self.calls)].get("arguments")
        if not isinstance(args, str) or not args.strip():
            return False
        try:
            json.loads(args)
        except ValueError:
            return unclosed_json(args) or self.at_limit
        return False

    def flush(self) -> str:
        """What is left at the end of the generation: held content, the reasoning closed when the model finished
        (never when the length limit cut it: the harness's own budget forcing handles that), then the calls."""
        return "".join(self.flush_parts())

    def flush_parts(self) -> tuple[str, str]:
        """Keep provider-validated calls apart from held prose, including on the last chunk."""
        out = calls = ""
        if self.finish != "length" and self.calls and self._limit_cut():
            # The output limit cut the last call, whatever the provider says: on the HF router, primeintellect,
            # deepinfra and nextbit end it with « tool_calls » and the JSON prefix of its arguments (featherless-ai
            # says « length »; measured 17/12/2026). Read as « tool_calls », it was a malformed call: the model sent
            # the same long file again, three times, then nothing (production, the lawnmower game, « La génération
            # s'est interrompue sans réponse exploitable »). As a cut, the loop asks for the file in parts.
            self.finish = "length"
        ended = self.finish not in ("length",)
        if self.held:
            out += (TEXT_CLOSE if ended else "") + self.held
            self.held, self.closed = "", ended
        if not self.closed and ended and (self.calls or self.reasoned):
            out += TEXT_CLOSE
            self.closed = True
        # A native parser may return only the prefix of a parallel call at the
        # token limit. Never turn that prefix into a complete, executable batch.
        if self.calls and not ended:
            self.incomplete_calls = True
            # which call was cut, for the loop's own answer (« write the file in parts »): the last one, its name and,
            # when the argument prefix already holds it whole, its path; anything unsure stays empty
            last = self.calls[max(self.calls)]
            args = last.get("arguments")
            path = args.get("path") if isinstance(args, dict) else None
            if isinstance(args, str):
                m = _CUT_PATH.search(args)
                try:
                    path = json.loads(m.group(1)) if m else None
                except ValueError:
                    path = None
            self.cut = {"name": str(last.get("name") or ""), "path": path if isinstance(path, str) else ""}
        if not self.incomplete_calls:
            try:
                if len(self.calls) == 1:  # some servers omit the argument object of a no-argument tool
                    call = next(iter(self.calls.values()))
                    if call["arguments"] is None:
                        call["arguments"] = {}
                calls = "".join(call_text(c["name"], c["arguments"]) for _, c in sorted(self.calls.items()))
            except (ValueError, RecursionError):
                self.incomplete_calls = True
        self.calls = {}
        return out, calls


# The image budget of one request (pictures cost the model's context: a 640 x 1400 screenshot is about a thousand
# tokens). The turn's own images come first (vision.prepare sized them, models.ModelSpec.image_limits counted them);
# the pictures tool results carry (toolresult.ToolResult) are kept newest first within what is left, at most
# TOOL_IMAGES of them and TOOL_IMAGE_BYTES of data URLs in all; an older one left out is said in its message.
MAX_IMAGES = 8
TOOL_IMAGES = 4
TOOL_IMAGE_BYTES = 1_500_000
LEFT_OUT = "\n(Picture left out of this result: image budget of the request.)"


def tool_image_budget(messages: list[dict], turn_images: int = 0) -> dict[int, list[str]]:
    """{index of a tool message: the pictures it keeps}, newest results first, under the budget above."""
    from birds.harness.toolresult import is_data_image

    room = max(0, min(TOOL_IMAGES, MAX_IMAGES - turn_images))
    size, keep = 0, {}
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m.get("role") != "tool" or not m.get("images"):
            continue
        kept = []
        for u in m["images"]:
            if room and is_data_image(u) and size + len(u) <= TOOL_IMAGE_BYTES:
                kept.append(u)
                room, size = room - 1, size + len(u)
        keep[i] = kept
    return keep


def openai_messages(messages: list[dict], images: list[str] | None = None) -> list[dict]:
    """The harness's messages in the OpenAI shape the servers validate: tool calls with ids and JSON-string
    arguments, each tool result with the id of its call (a harness note with no call gets an id of its own: the
    template then keeps the order), reasoning kept as ``reasoning_content`` when there is one, the turn's images
    (data URLs) as ``image_url`` parts of the LAST user message, and the pictures a tool result carries (``images``
    of a tool message) as ``image_url`` parts of that tool message, under the image budget (``tool_image_budget``)."""
    out, pending, ids, notes = [], [], itertools.count(1), itertools.count(1)
    last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
    shown = tool_image_budget(messages, len(images or []))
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
            text = _text(m.get("content"))
            if i in shown:
                kept = shown[i]
                text += LEFT_OUT if len(kept) < len(m["images"]) else ""
                content = [{"type": "text", "text": text}, *({"type": "image_url", "image_url": {"url": u}}
                                                              for u in kept)] if kept else text  # fmt: skip
            else:
                content = text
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


def carries_images(chat: dict) -> bool:
    """The generation carries pictures: the turn's own, or a tool result's."""
    return bool(chat.get("images")) or any(m.get("role") == "tool" and m.get("images")
                                           for m in chat.get("messages") or [])  # fmt: skip


def chars(chat: dict) -> int:
    # A native call keeps a script or file in tool_calls, often with empty content.
    # Include that input when learning chars/token, never the bytes of a picture.
    total = len(json.dumps(chat.get("tools") or [], ensure_ascii=False))
    for m in chat.get("messages") or []:
        total += len(_text(m.get("content")))
        if m.get("role") == "assistant" and m.get("tool_calls"):
            total += len(json.dumps(m["tool_calls"], ensure_ascii=False))
    return total
