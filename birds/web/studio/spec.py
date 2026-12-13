"""The shapes of Bird AI Studio, validated on the server for every save, import and run.

An **agent**: a name, a short description, instructions, starter prompts, a default reasoning level, a choice of
Bird's built-in tools, skills (by id), MCP servers (by id, with the tools enabled on each) and documentary sources
(``knowledge``: references {id, name} to knowledge bases, docs/KNOWLEDGE.md). The documents themselves never leave
the person's device: the agent holds only which bases it searches, the page sends their passages with each turn.
A **skill**: a SKILL.md file (``skills.py``). An **MCP server**: a URL, how it authenticates, the tools it listed.
Nothing the browser sends is trusted as is: every field is checked, cut or refused here.
"""

from __future__ import annotations

import re
import unicodedata

import httpx

from birds.tools import PRODUCT_TOOL_NAMES

from . import mcp, skills

ID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
COLORS = ("cobalt", "teal", "amber", "rose", "violet", "slate")
REFLEXION = ("auto", "colibri", "hirondelle", "faucon", "chouette", "albatros")
# Bird's own tools a Studio agent may use. Never the two that run on Bird's remote computer (run_python, file_job):
# an agent's instructions are another person's text, and nothing it says may start a program on the files of a chat
BUILTIN = tuple(n for n in PRODUCT_TOOL_NAMES if n not in ("run_python", "file_job"))
DEFAULT_TOOLS = ("web_search", "read_page", "read_file", "make_chart")
MAX_NAME, MAX_DESCRIPTION, MAX_INSTRUCTIONS = 60, 200, 8000
MAX_STARTERS, MAX_STARTER = 4, 160
MAX_SERVERS_PER_AGENT = 4
MAX_ENABLED_TOOLS = 8  # MCP tools enabled on one agent (birds.harness.extras.MAX_EXTRA_TOOLS)
MAX_AGENTS, MAX_SKILLS, MAX_SERVERS = 50, 100, 20  # per person (also enforced by the SQL functions)
MAX_SOURCES = 3  # knowledge bases one agent carries as its sources (« Sources » in the editor)
SOURCE_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")  # a base's id, as birds/web/knowledge_api checks it
MAX_SOURCE_NAME = 60
MAX_PAYLOAD = 200_000  # characters of one Studio payload sent with a chat request
AUTH_KINDS = ("none", "bearer", "header")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")
_TEMPLATE = re.compile(r"<\|[^|<>\n]{1,40}\|>|</?(?:tool_call|tool_response|think)>", re.I)


class SpecError(ValueError):
    def __init__(self, code: str, field: str = ""):
        super().__init__(f"{code}: {field}" if field else code)
        self.code, self.field = code, field


def _text(v, limit: int, field: str, *, required=False, multiline=False) -> str:
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise SpecError("type", field)
    v = unicodedata.normalize("NFC", v).strip()
    if not multiline:
        v = " ".join(v.split())
    if _CONTROL.search(v):
        raise SpecError("control", field)
    if _TEMPLATE.search(v):
        raise SpecError("template", field)
    if required and not v:
        raise SpecError("required", field)
    if len(v) > limit:
        raise SpecError("too_long", field)
    return v


def check_id(v, field: str = "id") -> str:
    if not isinstance(v, str) or not ID.match(v):
        raise SpecError("bad_id", field)
    return v


def clean_agent(raw) -> dict:
    if not isinstance(raw, dict):
        raise SpecError("type", "agent")
    tools = raw.get("tools", list(DEFAULT_TOOLS))
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        raise SpecError("type", "tools")
    starters = raw.get("starters") or []
    if not isinstance(starters, list) or len(starters) > MAX_STARTERS:
        raise SpecError("too_many", "starters")
    skill_ids = raw.get("skills") or []
    if not isinstance(skill_ids, list) or len(skill_ids) > skills.MAX_SKILLS_PER_AGENT:
        raise SpecError("too_many", "skills")
    links = raw.get("mcp") or []
    if not isinstance(links, list) or len(links) > MAX_SERVERS_PER_AGENT:
        raise SpecError("too_many", "mcp")
    mcp_out, enabled = [], 0
    for link in links:
        if not isinstance(link, dict):
            raise SpecError("type", "mcp")
        names = link.get("tools") or []
        if not isinstance(names, list) or not all(isinstance(n, str) and len(n) <= 128 for n in names):
            raise SpecError("type", "mcp.tools")
        names = list(dict.fromkeys(names))
        enabled += len(names)
        mcp_out.append({"server": check_id(link.get("server"), "mcp.server"), "tools": names})
    if enabled > MAX_ENABLED_TOOLS:
        raise SpecError("too_many", "mcp.tools")
    reflexion = raw.get("reflexion") or "auto"
    color = raw.get("color") or "cobalt"
    sources = clean_sources(raw.get("knowledge"))
    return {
        "id": check_id(raw.get("id")),
        "name": _text(raw.get("name"), MAX_NAME, "name", required=True),
        "description": _text(raw.get("description"), MAX_DESCRIPTION, "description"),
        "instructions": _text(raw.get("instructions"), MAX_INSTRUCTIONS, "instructions", multiline=True),
        "starters": [s for s in (_text(x, MAX_STARTER, "starters") for x in starters) if s],
        "reflexion": reflexion if reflexion in REFLEXION else "auto",
        "color": color if color in COLORS else "cobalt",
        "tools": [t for t in BUILTIN if t in set(tools)],
        "skills": list(dict.fromkeys(check_id(s, "skills") for s in skill_ids)),
        "mcp": mcp_out,
        "knowledge": sources,
    }


def clean_sources(raw) -> list[dict]:
    """The agent's documentary sources: [{id, name}] (3 at most, one per base), references only, never a document's
    text. A name is the person's own label: one line, no control character, no template marker."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_SOURCES:
        raise SpecError("too_many" if isinstance(raw, list) else "type", "knowledge")
    out, seen = [], set()
    for item in raw:
        if not isinstance(item, dict):
            raise SpecError("type", "knowledge")
        bid = item.get("id")
        if not isinstance(bid, str) or not SOURCE_ID.match(bid):
            raise SpecError("bad_id", "knowledge.id")
        name = _text(item.get("name"), MAX_SOURCE_NAME, "knowledge.name", required=True)
        if bid not in seen:
            seen.add(bid)
            out.append({"id": bid, "name": name})
    return out


def clean_skill(raw) -> dict:
    """{id, name, description, body, size} from {id, text} or {id, name, description, body}."""
    if not isinstance(raw, dict):
        raise SpecError("type", "skill")
    check_id(raw.get("id"), "skill.id")
    try:
        return skills.from_record(raw)
    except skills.SkillError as e:
        raise SpecError("skill_" + e.code, "skill") from None


def clean_import(raw: dict) -> dict:
    """Only published agent specs and their exact skill closure can leave the browser.

    Unlike a draft, a transfer must not silently discard unsupported fields, instructions or references.
    The server validates every element before forwarding a single write to the account store.
    """
    agents, linked = raw.get("agents"), raw.get("skills")
    if not isinstance(agents, list) or not agents or len(agents) > MAX_AGENTS:
        raise SpecError("invalid_import")
    if not isinstance(linked, list) or len(linked) > MAX_SKILLS:
        raise SpecError("invalid_import")
    clean_agents, clean_skills = [], []
    for a in agents:
        if not isinstance(a, dict) or a.get("mcp", []) != [] or a.get("knowledge", []) != []:
            raise SpecError("invalid_import")
        tools = a.get("tools", [])
        if not isinstance(tools, list) or len(tools) > len(BUILTIN):
            raise SpecError("invalid_import")
        clean = clean_agent(a)
        if not ID.fullmatch(clean["id"]) or a.keys() - clean.keys():
            raise SpecError("invalid_import")
        for field, value in a.items():
            if isinstance(clean[field], list):
                if not isinstance(value, list) or len(value) != len(clean[field]):
                    raise SpecError("invalid_import")
            elif not isinstance(value, str) or (field in ("reflexion", "color") and value != clean[field]):
                raise SpecError("invalid_import")
        clean_agents.append(clean)
    for record in linked:
        if not isinstance(record, dict) or set(record) != {"id", "text"} or not isinstance(record["text"], str):
            raise SpecError("invalid_import")
        clean = clean_skill(record)
        if not ID.fullmatch(clean["id"]):
            raise SpecError("invalid_import")
        clean_skills.append(clean)
    needed = {sid for agent in clean_agents for sid in agent["skills"]}
    if (len({a["id"] for a in clean_agents}) != len(agents) or len(needed) != len(linked)
            or needed != {s["id"] for s in clean_skills}):
        raise SpecError("invalid_import")
    return {"agents": clean_agents, "skills": clean_skills}


def clean_tools_listing(tools) -> list[dict]:
    if not isinstance(tools, list):
        return []
    out = []
    for t in tools[: mcp.MAX_TOOLS]:
        if isinstance(t, dict):
            got = mcp.normalize_tool(
                {"name": t.get("name"), "title": t.get("title"), "description": t.get("description"),
                 "inputSchema": t.get("input_schema"),
                 "annotations": {"readOnlyHint": t.get("read_only") is True,
                                 "destructiveHint": t.get("destructive") is True}}
            )  # fmt: skip
            if got:
                out.append(got)
    return out


def clean_server(raw, policy: mcp.Policy) -> dict:
    """A server record as stored or sent: {id, label, url, auth: {kind, header?}, tools}. Secrets are apart."""
    if not isinstance(raw, dict):
        raise SpecError("type", "server")
    auth = raw.get("auth") if isinstance(raw.get("auth"), dict) else {}
    kind = auth.get("kind") or "none"
    if kind not in AUTH_KINDS:
        raise SpecError("bad_auth", "auth.kind")
    header = None
    if kind == "header":
        try:
            header = mcp.check_header_name(auth.get("header"))
        except mcp.McpError:
            raise SpecError("bad_header", "auth.header") from None
    try:
        url = mcp.normalize_url(raw.get("url"), policy)
    except mcp.McpError as e:
        raise SpecError("mcp_" + e.code, "url") from None
    label = _text(raw.get("label"), 40, "label") or (httpx.URL(url).host or "MCP")[:40]
    return {
        "id": check_id(raw.get("id")),
        "label": label,
        "url": url,
        "auth": {"kind": kind, **({"header": header} if header else {})},
        "tools": clean_tools_listing(raw.get("tools")),
    }


def clean_payload(raw, policy: mcp.Policy) -> dict:
    """What a chat request (or « Tester ») carries: {agent, skills: [...], servers: [...]} with sealed tokens kept
    as they are (opened later, on the server, only for the run). Skills and servers the agent does not use are
    dropped."""
    import json

    if not isinstance(raw, dict):
        raise SpecError("type", "studio")
    if len(json.dumps(raw, ensure_ascii=False)) > MAX_PAYLOAD:
        raise SpecError("too_large", "studio")
    agent = clean_agent(raw.get("agent"))
    want_skills, want_servers = set(agent["skills"]), {m["server"] for m in agent["mcp"]}
    got_skills = []
    for s in raw.get("skills") or []:
        if isinstance(s, dict) and s.get("id") in want_skills and len(got_skills) < skills.MAX_SKILLS_PER_AGENT:
            got_skills.append(clean_skill(s))
    servers = []
    for s in raw.get("servers") or []:
        if isinstance(s, dict) and s.get("id") in want_servers and len(servers) < MAX_SERVERS_PER_AGENT:
            rec = clean_server(s, policy)
            sealed = (s.get("auth") or {}).get("sealed") if isinstance(s.get("auth"), dict) else None
            if isinstance(sealed, str) and len(sealed) < 10_000:
                rec["auth"]["sealed"] = sealed
            servers.append(rec)
    return {"agent": agent, "skills": got_skills, "servers": servers}


def initial(name: str) -> str:
    """The letter on the agent's tile: the first letter or digit of its name."""
    for ch in name or "":
        if ch.isalnum():
            return ch.upper()
    return "A"


def public_server(rec: dict) -> dict:
    """What the browser may see of a stored server: never the token, only that one is saved."""
    auth = dict(rec.get("auth") or {})
    saved = bool(auth.pop("sealed", None) or rec.get("has_secret"))
    return {**{k: v for k, v in rec.items() if k not in ("auth", "has_secret", "token_sealed")},
            "auth": {**auth, "saved": saved}}  # fmt: skip
