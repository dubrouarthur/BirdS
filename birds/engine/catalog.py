"""Bird's tools as the engine sees them: the MCP ``tools/list`` of one turn (DESIGN § 3.2, M1).

Generated from Bird's own catalogue, never rewritten by hand: the schemas and the descriptions are the very ones the
model reads in Bird's loop (``agent.tools`` after ``agentfirst.adapt``, and Bird's native document tools of
``agentfirst.schemas``), under the names the model was trained on (no ``mcp__bird__`` prefix, M1). What changes:

- **the turn's allowlist**: only the tools this person may use for this request (``session.tools``), minus what the
  deployment switched off (``Agent._allowed``);
- **what the engine does itself**: its shell, files and to-do list replace ``run_python``, ``run_command`` and
  Bird's agent tools (``write_file``, ``edit_file``, ``todo_write``…); a deliverable is a file (``make_*``), never a
  canvas generation started inside a tool call (``create_in_canvas``);
- **the web**: every web request (search and page reading) is made by the person's sandbox, never by Bird's
  central server (owner, 12/12/2026). With ``web`` « engine » (default) the engine's own ``web_search`` /
  ``web_fetch`` do it and Bird's server-side readers are not offered; « bird » offers them (a turn whose sandbox
  cannot search); « off » (the machine's internet cut by the person or an admin) offers none;
- **collisions**: when the engine registers a tool of the same name, the engine keeps its name and Bird's is
  renamed (``RENAMES``), in its own description and in every other description that names it.

Each tool carries its MCP annotations (``readOnlyHint``: the engine may run reads side by side, M8; an acting tool
runs alone), a title in French and English (what Bird shows people for it), ``_meta["bird/tool"]`` and
``_meta["bird/defer"]`` (a connector's tool, served on the deferred endpoint: ``PARTS``).
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

from birds.harness import agentfirst, guard

# the engine's own tools that replace Bird's for an engine turn
NOT_EXPOSED = frozenset({"run_python", "run_command", "connect_mcp", "todo_write", "list_environment", "write_file",
                         "edit_file", "search_tools", "create_in_canvas"})  # fmt: skip
# Bird's agent tools offered to the engine: a calculator card, native Word / Excel / PowerPoint, office edits
META_EXPOSED = ("calculate", "make_deck", "make_word", "make_excel", "edit_office_file", "run_office_script",
                "edit_workbook")  # fmt: skip
# the product tool whose permission opens each of them (a Studio agent with no document tool gets no make_word)
PARENT = {"make_deck": "make_slides", "make_word": "make_document", "make_excel": "make_sheet",
          "edit_office_file": "read_file", "run_office_script": "read_file", "edit_workbook": "read_file"}  # fmt: skip
# web requests from Bird's central server: offered only when the turn's sandbox does not read the web itself
CENTRAL_WEB = ("web_search", "read_page", "look_at_site", "find_recipe")
# the engine keeps its name; Bird's tool takes this one (DESIGN § 3.2: read_file reads the workspace in the engine)
RENAMES = {"read_file": "read_attachment", "web_search": "bird_web_search", "read_page": "bird_read_page"}
# what the engine registers by itself, per profile, when the driver does not say (the hardened fork's set)
ENGINE_TOOLS = {
    "machine": ("read_file", "write_file", "edit", "glob", "grep_search", "list_directory", "run_shell_command",
                "todo_write", "web_search", "web_fetch", "skill", "tool_search", "task_stop"),
    "chat": ("web_search", "web_fetch", "todo_write", "skill", "tool_search"),
}  # fmt: skip
# tools that act on the turn (a file, a draft, a version of a card, a memory): one at a time (store.effect_lock)
ACTS = frozenset(guard.SIDE_EFFECT_TOOLS | agentfirst.PRODUCERS | {"memory_forget", "generate_image"}) - {
    "calculate", "make_qr", "plot_function"}  # fmt: skip
DESTRUCTIVE = frozenset({"memory_forget"})


@dataclass(frozen=True)
class Tool:
    name: str  # as the engine calls it
    bird: str  # Bird's own name (Agent._call)
    description: str
    schema: dict = field(hash=False, compare=False)
    title: dict = field(hash=False, compare=False)  # {"fr", "en"}
    read_only: bool = True
    open_world: bool = False
    destructive: bool = False
    # served on the deferred endpoint (``PARTS``): the engine's own tool search finds it when the request needs it
    defer: bool = False

    def mcp(self, lang: str = "fr") -> dict:
        """The tool as MCP's ``tools/list`` gives it (protocol 2025-06-18)."""
        lg = "en" if lang == "en" else "fr"
        return {
            "name": self.name,
            "title": self.title.get(lg) or self.name,
            "description": self.description,
            "inputSchema": self.schema,
            "annotations": {"title": self.title.get(lg) or self.name, "readOnlyHint": self.read_only,
                            "destructiveHint": self.destructive, "idempotentHint": self.read_only,
                            "openWorldHint": self.open_world},
            "_meta": {"bird/tool": self.bird, "bird/label": dict(self.title), "bird/defer": self.defer},
        }  # fmt: skip


def _titles() -> dict:
    try:  # the settings panel's line per tool, FR and EN (birds/web/server.py TOOL_TEXT)
        from birds.web.server import TOOL_TEXT

        return TOOL_TEXT
    except Exception:  # noqa: BLE001 - a title is a convenience, never a failed tools/list
        return {}


def engine_tools(session: dict) -> set[str]:
    named = set(session.get("engine_tools") or ())
    if named:
        return named
    base = set(ENGINE_TOOLS["chat" if session.get("mode") == "chat" else "machine"])
    if session.get("web") != "engine":  # « off »: the internet cut; « bird »: Bird's readers instead of the engine's
        base -= {"web_search", "web_fetch"}
    return base


def offered(agent, session: dict) -> set[str]:
    """Bird's product tools this turn may call: the session's allowlist within what the deployment offers."""
    names = set(agent._allowed()) & set(session.get("tools") or ()) - NOT_EXPOSED
    if session.get("web") != "bird":
        names -= set(CENTRAL_WEB)
    return names


def _schema(t: dict) -> dict:
    s = copy.deepcopy(t["function"].get("parameters") or {"type": "object", "properties": {}})
    s.setdefault("type", "object")
    s.setdefault("properties", {})
    return s


def build(agent, ctx, session: dict) -> list[Tool]:
    """The turn's tools, in Bird's order: the product tools, then Bird's agent tools (native documents, calculator).
    ``agent`` and ``ctx`` are the turn's (``execute.Turn``): the descriptions follow the conversation exactly as in
    Bird's loop (an office file held, a draft shown, native documents available)."""
    names = offered(agent, session)
    docs = bool(getattr(ctx, "docs_native", False))
    product = [t for t in agent.tools if t["function"]["name"] in names]
    if docs:  # one spreadsheet (owner 12/12/2026): a new table is make_excel, never also the one-table template
        product = [t for t in product if t["function"]["name"] != "make_sheet" or "make_excel" not in
                   {m["function"]["name"] for m in getattr(agent, "_meta", [])}]  # fmt: skip
    product = agentfirst.adapt(product, ctx)
    allowed = set(session.get("tools") or ())
    meta = [t for t in getattr(agent, "_meta", []) if t["function"]["name"] in META_EXPOSED
            and (t["function"]["name"] not in PARENT or PARENT[t["function"]["name"]] in allowed)]  # fmt: skip
    theirs = engine_tools(session)
    rename = {b: RENAMES[b] for b in RENAMES if b in theirs}
    titles = _titles()
    out: list[Tool] = []
    for t in [*product, *meta]:
        bird = t["function"]["name"]
        name = rename.get(bird, bird)
        if name in theirs:  # a collision no rename resolves: the engine's tool stays, Bird's is not offered
            continue
        desc = str(t["function"].get("description") or "")
        for old, new in rename.items():
            desc = re.sub(rf"\b{re.escape(old)}\b", new, desc)
        fr, en = titles.get(bird, (bird, bird))
        out.append(Tool(name=name, bird=bird, description=desc, schema=_schema(t), title={"fr": fr, "en": en},
                        read_only=bird not in ACTS, open_world=bird in guard.EXTERNAL_TOOLS,
                        destructive=bird in DESTRUCTIVE))  # fmt: skip
    return out


def find(tools: list[Tool], name: str) -> Tool | None:
    return next((t for t in tools if t.name == name), None)


# The two MCP servers of one turn (the engine's settings, ``session.mcp_settings``): « core » is always loaded (Bird's
# tools, a Studio agent's own tools); « more » holds the person's connectors, deferred behind the engine's tool search
# (``alwaysLoadTools`` off): the model finds a connector's tool by its name and description when the request needs
# it, whatever the number of tools (orchestrator 12/12/2026, decision 2). No list is cut by a rule of Bird's.
PARTS = ("core", "more")


def part(tools: list[Tool], which: str) -> list[Tool]:
    if which == "all":
        return list(tools)
    return [t for t in tools if t.defer == (which == "more")]
