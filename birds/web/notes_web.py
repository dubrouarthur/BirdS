"""The notepad on the web side (birds/harness/tools/notes.py): what the page sends, what a turn is given, what the
page gets back.

The page keeps the notes with the conversation (or its project) in the person's browser, exactly like the canvas
document or the connectors' sealed records: it sends them with each /api/chat request (``notes``: {"scope",
"items"}), a turn works on its own copy, and every change is streamed back as ONE event the page stores:

    {"type": "notes", "scope": "conversation" | "project", "notes": {name: text}}

Nothing is written on the server, no network call is made, and a temporary chat has no notepad (the page sends
none; ``bind`` refuses one anyway).

THE HOOK (three places, not made by this module's author on 11/12/2026: server.py and backends.py belong to other
work packages; see docs/measures/chat-ux-2026-12-11.md § « À brancher »):

1. birds/web/server.py, ``ChatBody``:        ``notes: NotesIn | None = None``  (from birds.web.notes_web)
   and where the ChatRequest is built:       ``notes=None if body.temp or body.temporary else
                                               (body.notes.plain() if body.notes else None)``
2. birds/web/backends.py, ``ChatRequest``:   ``notes: dict | None = None``
3. birds/web/backends.py, where the Agent of a turn is made (``extras=`` …) and birds/web/canvas_work.py where the
   work loop's tools are listed:
       bound = notes_web.bind(request.notes, lang=lang, emit=ctx.emit, temporary=bool(request.temporary))
       extras += bound.extras                 # the ``notes`` function, chosen by the model
       system note += bound.reminder          # one line, only when notes exist
   ``bind`` returns an empty Bound (no tool, no line) when the page sent no notepad.

``attach(request, ctx, lang)`` does step 3 in one call for a backend that keeps a list of extras.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from birds.harness.tools import notes as notes_tool

EVENT = "notes"


class NotesIn(BaseModel):
    """The conversation's notepad as the page sends it: untrusted, cleaned again by ``notes.clean``. ``items`` may
    be empty: the page then says « this conversation may keep notes » (not a temporary chat) and the tool is offered."""

    model_config = ConfigDict(extra="ignore")

    scope: Literal["conversation", "project"] = "conversation"
    # the caps are loose here (a note cut by the page's own limit must not fail the whole request); notes.clean is
    # the real gate: names made path-safe, MAX_NOTES, MAX_NOTE_CHARS, MAX_TOTAL_CHARS
    items: dict[str, str] = Field(default_factory=dict, max_length=32)

    def plain(self) -> dict:
        return {"scope": self.scope, "items": notes_tool.clean(self.items)}


def notes_event(scope: str, notes: dict[str, str]) -> dict:
    """The event that carries the whole notepad back to the page after a change (small by construction: at most
    notes.MAX_TOTAL_CHARS characters)."""
    return {"type": EVENT, "scope": scope if scope in notes_tool.SCOPES else "conversation", "notes": dict(notes)}


@dataclass
class Bound:
    """What one turn gets: the tool (as extras), the reminder line, the notebook itself (tests, the work loop)."""

    book: notes_tool.Notebook | None = None
    extras: list = field(default_factory=list)
    reminder: str = ""

    def system_note(self, loop: bool = False) -> str:
        """The line for the turn's system note (notes.turn_note): the reminder; for a model that works in a loop
        of tools (``loop``), also how to reach the tool, and one line while the notepad is empty."""
        return notes_tool.turn_note(self.book, loop)


def bind(raw, *, lang: str = "fr", emit: Callable[[dict], None] | None = None, temporary: bool = False) -> Bound:
    """The notepad of a turn from the request's ``notes`` ({"scope", "items"}, already ``plain()``-ed or not).
    No notepad (None, malformed) or a temporary chat: an empty Bound, the turn is exactly as before."""
    if temporary or not isinstance(raw, dict):
        return Bound()
    scope = raw.get("scope") if raw.get("scope") in notes_tool.SCOPES else "conversation"
    book = notes_tool.Notebook(raw.get("items"), scope=scope)
    if emit is not None:
        book.on_change = lambda notes: emit(notes_event(scope, notes))
    return Bound(book=book, extras=[notes_tool.extra_tool(book, lang)], reminder=notes_tool.reminder(book))


def attach(request, ctx, lang: str = "fr") -> Bound:
    """``bind`` from a ChatRequest and its run context (duck-typed: ``request.notes``, ``request.temporary``,
    ``ctx.emit``); an older request object without the field gives an empty Bound."""
    return bind(getattr(request, "notes", None), lang=lang, emit=getattr(ctx, "emit", None),
                temporary=bool(getattr(request, "temporary", False)))  # fmt: skip
