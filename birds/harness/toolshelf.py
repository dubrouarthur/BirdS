"""Outils à la demande (deferred tool loading): rarely used tools are announced by name and one line, and the model
loads a tool's whole description with ``select_tools`` when it decides it needs it (docs/HARNESS.md, « Outils à la
demande »; measures: docs/measures/kimi-deferred-tools-2026-12-10.md).

Idea from Kimi Code (MoonshotAI, MIT, ``features/toolSelect``; docs/THIRD_PARTY.md): only the idea, no code or text.

What goes on the shelf (``Config.defer_tools``, on for Bird 35B, off for Bird S 4B whose trained tool block stays
byte for byte the same):

- the trained file tools an ordinary turn rarely calls (``RARE``): the canvas writes decks, documents and sheets on
  its own path (birds/canvas/turn.py), and Bird's computer is for what no other tool does (turnchecks.native_first);
- a Studio agent's connector tools when there are more than ``MCP_EAGER`` of them (one line each instead of their
  whole schemas);
- the modules the turn did not route in (``dormant``): before, they were hidden; now the model sees their names and
  may load one the router missed. A module the router's veto set aside (known false triggers) is never announced,
  and the veto is checked again when a loaded module is called (``Agent.run``).

Never shelved: what the router or the parsers chose for this turn, what is withheld for a reason (privacy, the web on a
file job, the console), and the tools a turn with nothing on the shelf has: then the block is the one of before.
The harness executes ``select_tools`` itself (no network, no side effect) and every call still goes through the same
validation, gate and audit (Agent._call). Pure data and pure functions, no I/O.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

SELECT = "select_tools"
# trained tools an ordinary turn of the 35B rarely calls (docs/measures/kimi-deferred-tools-2026-12-10.md § choice)
RARE = ("make_slides", "make_document", "make_sheet", "run_python")
MCP_EAGER = 4  # a Studio agent with more connector tools than this: they are announced, not described
LINE_CHARS = 90  # one line of the shelf: the description's first sentence, cut at a word
# modules never announced: an edit of the element shown needs that element (the harness routes it in), the console
# and the file jobs are offered by their own checks (turnchecks.console_wanted, intents.file_job_hint)
NEVER = frozenset({"edit_chart", "run_command", "file_job"})
MAX_LOAD = 4  # tools one select_tools call loads


def one_line(schema: dict) -> str:
    """The first sentence of a tool's description, at most LINE_CHARS characters, cut at a word."""
    text = " ".join(str((schema.get("function") or {}).get("description") or "").split())
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0].rstrip(".")
    if len(first) <= LINE_CHARS:
        return first
    return first[:LINE_CHARS].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def _name(schema: dict) -> str:
    return str((schema.get("function") or {}).get("name") or "")


@dataclass
class Shelf:
    """The shelf of one run. ``rare``: offered tools whose schema waits on the shelf; ``dormant``: module tools that
    were withheld and are only named; ``lines``: name → one line; ``loaded``: what the model loaded (or called)."""

    rare: list[str] = field(default_factory=list)
    dormant: list[str] = field(default_factory=list)
    lines: dict[str, str] = field(default_factory=dict)
    loaded: list[str] = field(default_factory=list)

    @classmethod
    def make(cls, tools: list[dict], offered: set[str], dormant: set[str], *, extras: set[str] = frozenset(),
             keep: set[str] = frozenset()) -> Shelf:  # fmt: skip
        """``tools``: every schema the agent holds, in its fixed order (the shelf keeps it: a stable prefix);
        ``offered``: the names offered this turn; ``dormant``: module tools withheld this turn that may be announced;
        ``extras``: the Studio agent's connector tools; ``keep``: names chosen for this turn (never shelved)."""
        names = [_name(t) for t in tools]
        rare = [n for n in names if n in RARE and n in offered and n not in keep]
        mcp = [n for n in names if n in extras and n in offered and n not in keep]
        if len(mcp) > MCP_EAGER:
            rare += mcp
        sleeping = [n for n in names if n in dormant and n not in offered and n not in keep and n not in NEVER]
        by = {_name(t): t for t in tools}
        return cls(rare=rare, dormant=sleeping, lines={n: one_line(by[n]) for n in rare + sleeping})

    @classmethod
    def restore(cls, st: dict | None) -> Shelf | None:
        if not isinstance(st, dict):
            return None
        pick = lambda k: [str(x) for x in st.get(k) or [] if isinstance(x, str)]  # noqa: E731
        lines = {str(k): str(v) for k, v in (st.get("lines") or {}).items()}
        return cls(rare=pick("rare"), dormant=pick("dormant"), lines=lines, loaded=pick("loaded"))

    def state(self) -> dict:
        return {"rare": list(self.rare), "dormant": list(self.dormant), "lines": dict(self.lines),
                "loaded": list(self.loaded)}  # fmt: skip

    def waiting(self) -> list[str]:
        """Names still on the shelf, in the block's order."""
        return [n for n in self.rare + self.dormant if n not in self.loaded]

    def __bool__(self) -> bool:
        return bool(self.rare or self.dormant)

    def callable_names(self) -> set[str]:
        """Names a call may use this step: select_tools and everything on the shelf (a direct call loads it)."""
        return ({SELECT} | set(self.waiting())) if self.waiting() else set()

    def block(self, offered: list[dict]) -> list[dict]:
        """The tool block shown to the model: the offered schemas minus the ones on the shelf, then select_tools.
        Nothing waiting: ``offered`` itself (the block of before, byte for byte)."""
        wait = self.waiting()
        if not wait:
            return offered
        held = set(wait)
        return [t for t in offered if _name(t) not in held] + [self.schema()]

    def schema(self) -> dict:
        wait = self.waiting()
        lines = [f"- {n}: {self.lines.get(n, '')}".rstrip(": ") for n in wait if n in self.rare]
        named = [n for n in wait if n in self.dormant]
        parts = ["Load tools that are listed here by name only, then call them in your next step. Load one only when "
                 "the request needs it."]  # fmt: skip
        if lines:
            parts.append("On demand:\n" + "\n".join(lines))
        if named:
            parts.append("Modules on demand: " + ", ".join(named) + ".")
        return {
            "type": "function",
            "function": {
                "name": SELECT,
                "description": "\n".join(parts),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "names": {"type": "array", "items": {"type": "string"},
                                  "description": f"Names of the tools to load (at most {MAX_LOAD})."},
                    },
                    "required": ["names"],
                },
            },
        }  # fmt: skip

    def load(self, raw) -> tuple[list[str], str]:
        """(names loaded now, the result given to the model). Unknown names are named back with what can be loaded;
        a name already loaded or always offered is said to be callable."""
        asked = raw if isinstance(raw, list) else [raw] if isinstance(raw, str) else []
        asked = [str(x).strip() for x in asked if str(x).strip()][: MAX_LOAD * 2]
        wait, got, ready, unknown = self.waiting(), [], [], []
        for n in dict.fromkeys(asked):
            key = re.sub(r"[\s\-.]+", "_", n.lower()).strip("_")
            if key in wait and len(got) < MAX_LOAD:
                got.append(key)
            elif key in self.loaded:
                ready.append(key)
            else:
                unknown.append(n[:60])
        self.loaded += [n for n in got if n not in self.loaded]
        out = []
        if got:
            out.append(f"Loaded: {', '.join(got)}. Their descriptions are in your tools now: call them directly.")
        if ready:
            out.append(f"Already loaded: {', '.join(ready)}. Call it directly.")
        if unknown:
            left = self.waiting()
            out.append(f"Not on the shelf: {', '.join(unknown)}."
                       + (f" Loadable: {', '.join(left)}." if left else "")
                       + " A tool you already have is called directly.")  # fmt: skip
        if not out:
            out.append("Nothing to load: give the names of the tools listed in select_tools.")
        return got, " ".join(out)

    def take(self, name: str) -> bool:
        """A direct call of a tool on the shelf (no select_tools first): it is loaded by that call. True if it was
        on the shelf."""
        if name in self.waiting():
            self.loaded.append(name)
            return True
        return False

    def meta(self) -> dict:
        """What the run log and the page keep: counts and names only."""
        return {"rare": len(self.rare), "dormant": len(self.dormant), "loaded": list(self.loaded)}
