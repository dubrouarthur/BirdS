"""Bird's engine on the project's Atelier machine: one headless turn, its events turned into Bird's (docs/ENGINE.md).

The engine (Bird's own build of an Apache-2.0 coding agent, ``engine/``; its notice stays in the repository and the
machine image only) runs INSIDE the session's jail on the person's machine, never on Bird's server. It reaches the
model through Bird's relay only (``birds/workshop/relay.py``): it holds a token minted for this turn, never the
model's key. Its files come back through the Atelier's sync (``Workspace.harvest``: one commit per turn, paths and
bytes checked by the server), never by trusting a path written in its stream.

    turn = EngineTurn(ws, relay_url=…, token=relay.mint(…), turn_id=…, lang="fr", state=conv_state["engine"])
    turn.start("crée un fichier hello.py qui affiche bonjour et exécute-le", system_prompt=voice.compose("atelier"))
    while not turn.done:
        for ev in turn.poll(wait_s=5):     # Bird's own events: step, step_output, widget, plan, thought, answer
            emit(ev)
    result = turn.finish()                 # answer, commit, usage read at the relay, failure in calm words

How it runs (the machine image, ``deploy/atelier/engine``): ``bird-engine-turn <file>`` reads the turn's JSON file
the driver put in the session's folder (prompt, Bird's system prompt, settings, the relay's address and the token),
removes it, writes the settings where the engine reads them, and starts the engine headless with a machine-readable
stream (``stream-json``) on its output. The driver starts it as a runner BACKGROUND task (``/v1/bg``): the turn
outlives one serverless segment, its output is read by offset (``poll``), stop is the runner's (the whole process
group). The image's launcher checks that the engine is the one whose manifest was verified at boot (sha256).

Continuity: the engine keeps its own session on the machine (``--session-id`` the first time, ``--resume`` after):
a second message continues the same work. A new machine (the old one put away), or a session the engine no longer
finds, starts a new one with the conversation's recent exchanges in the prompt (``history``).

Context: take the smallest of the model server's per-slot capacity, the configured model context and
``BIRD_ENGINE_CONTEXT``. Compaction at 70% leaves space for the reply (at most 20%) and tool responses.

Switch: the engine's mode « atelier » (``birds.engine.modes``; the older ``BIRD_ATELIER_ENGINE=upstream``). Off:
Bird's own work loop runs the turn (the fallback, always there).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field

from . import relay as relay_mod
from .workspace import Workspace, WorkspaceError

LAUNCHER = "/usr/local/bin/bird-engine-turn"  # the image's launcher (deploy/atelier/engine/bird-engine-turn)
MANIFEST = "/opt/bird-engine/manifest.json"  # what the image installed (version, sha256), read once per machine
SEAL = "/opt/bird-engine/.verified"  # written at boot (verify.sh, root) when the installed tree matches the manifest
RELAY_PATH = "/api/atelier/relay/v1"  # the relay's base on Bird's server (birds/web/engine_relay_web.py)
TURN_FILE = "bird_engine_turn.json"  # put in the session's folder by the driver, removed by the launcher at once
ALIAS = relay_mod.ALIAS
COMPACT_AT = 0.7  # of the window: the engine summarises its history there (spike § 2.3: 0.85 left ~1 900 tokens)
PROPS_TTL_S = 300.0
PROPS_RETRY_S = 30.0
EXIT_BUDGET = (53, 55)  # the engine's own exits: session turns, tool calls / wall time
NO_SESSION = "No saved session found"
PROMPT_MAX = 100_000  # characters of one turn's prompt (an argument: the kernel takes 128 KiB)
HISTORY_MAX = 12_000
ARG_MAX = 20_000  # characters of a tool argument kept in an event (a whole file's content is not a step's label)
STREAM_LINE_MAX = 512_000  # characters per JSON event, including when it spans many runner pages
PREVIEW = 200
MACHINE_TOOLS = ("run_shell_command", "read_file", "write_file", "edit", "glob", "grep_search", "list_directory",
                 "read_many_files", "todo_write", "task_stop")  # fmt: skip
WRITE_TOOLS = ("write_file", "edit")
_PROPS: dict[tuple[str, str, str], tuple[float, int | None]] = {}


# ------------------------------------------------------------------ switch, context, settings


def enabled(*, owner: bool = False, env=None) -> bool:
    """Does an Atelier code turn go to the engine? Its mode « atelier » (``BIRD_ENGINE_MODES``, or the older
    ``BIRD_ATELIER_ENGINE=upstream``); ``owner``: the turn is the owner's (a mode opened ``:owner``)."""
    from birds.engine import modes

    return modes.on("atelier", owner=owner, env=env)


def _bounded(value, cap):
    return min(value, cap) if value and cap else value or cap


def served_context(env=None, *, client=None, now=time.monotonic) -> int | None:
    """The model server's window per request (tokens), read at run time: ``/props`` (llama.cpp:
    ``default_generation_settings.n_ctx``, per slot) or ``/v1/models`` (vLLM: ``max_model_len``), kept
    ``PROPS_TTL_S``. Apply the deployment's cap even to a cached answer. None when nothing says it."""
    from birds.harness import capacity

    env = os.environ if env is None else env
    profile, ep = relay_mod.deployment(env)
    if ep is None:
        return None
    base = ep.base_url.rstrip("/")
    key = (profile, base, ep.model)
    hit = _PROPS.get(key)
    if hit is not None and now() - hit[0] < (PROPS_TTL_S if hit[1] else PROPS_RETRY_S):
        return _bounded(hit[1], ep.context)
    got = None
    try:
        import httpx

        root = base.removesuffix("/v1")
        headers = {"Authorization": f"Bearer {ep.api_key}"} if ep.api_key else {}
        http = client or httpx.Client(timeout=6.0, follow_redirects=False)

        def metadata(url):
            try:
                r = http.get(url, headers=headers)
                return r.json() if r.status_code == 200 else None
            except ValueError:  # malformed response; transport errors must not incur another timeout
                return None

        try:
            # Full normally runs vLLM. Skip llama.cpp's /props only when the
            # selected model explicitly confirms both the engine and its limit.
            full = profile == "bird-35b"
            models = metadata(base + "/models") if full else None
            cards = models.get("data") if isinstance(models, dict) else None
            if isinstance(cards, list):
                matches = [c for c in cards if isinstance(c, dict) and c.get("id") == ep.model]
                if len(matches) == 1 and matches[0].get("owned_by") == "vllm":
                    got, _ = capacity.read_context(models, None, ep.model)
            if got is None:
                got, _ = capacity.read_context(None, metadata(root + "/props"), ep.model)
            if got is None:
                if not full:
                    models = metadata(base + "/models")
                got, _ = capacity.read_context(models, None, ep.model)
        finally:
            if client is None:
                http.close()
    except Exception:  # noqa: BLE001 - unreachable or odd: the configured value, else nothing
        got = None
    # Store only the measurement. A smaller configured cap must apply without waiting for a refresh.
    _PROPS[key] = (now(), got)
    return _bounded(got, ep.context)


def window(served: int | None, env=None) -> int:
    """The engine's context window: the served one, lowered by ``BIRD_ENGINE_CONTEXT`` when set. Unknown: the
    smallest window a tool loop runs in (``agentsystem.LOOP_CONTEXT``), never more than the server might hold."""
    from birds.harness.agentsystem import LOOP_CONTEXT

    env = os.environ if env is None else env
    return relay_mod.context_limit(env, served or LOOP_CONTEXT)


def output_tokens(win: int, env=None) -> int:
    """The engine's output budget per generation: the relay's bound, never more than a fifth of the window."""
    env = os.environ if env is None else env
    return relay_mod.output_limit(env, win)


def settings(win: int, *, web: bool = True, mcp: dict | None = None, profile: str = "code",
             voice_settings: dict | None = None, web_search: bool = False) -> dict:  # fmt: skip
    """The engine's settings for one turn (the session's own file; the image's system file holds what never
    changes: telemetry, updates, providers, ``deploy/atelier/engine/settings.system.json``).

    ``profile``: « code » (shell, files, edits) or « chat » (no shell, no file tool: Bird's tools through MCP, todo,
    skills). ``web``: the machine's « Accès à internet » (the Atelier's switch, read at the turn's start): off, the
    engine's own web_search and web_fetch are not offered. ``mcp``: {"url", "token"} of Bird's MCP gateway for the
    turn (the only MCP server). ``web_search``: the engine on the machine has Bird's search backend (its manifest's
    feature ``web_search_bird``, searches made FROM the machine); without it the engine's web_search stays off
    (its only other backends send the person's queries to its vendor's cloud), web_fetch alone follows ``web``."""
    deny = [] if web else ["web_fetch", "web_search"]
    if web and not web_search:
        deny.append("web_search")
    eager = ["run_shell_command", "read_file", "write_file", "edit", "glob", "grep_search", "todo_write"]
    if profile == "chat":
        eager = []
        deny += ["run_shell_command", "write_file", "edit", "read_file", "glob", "grep_search", "list_directory",
                 "notebook_edit"]  # fmt: skip
    if web:
        eager += ["web_fetch", "web_search"] if web_search else ["web_fetch"]
    out = {
        "security": {"auth": {"selectedType": "openai"}},
        "model": {"name": ALIAS, "catalogRefresh": False,
                  "generationConfig": {"contextWindowSize": int(win), "timeout": 600000, "maxRetries": 2}},
        "context": {"autoCompactThreshold": COMPACT_AT},
        "tools": {"shell": {"enableInteractiveShell": False}, "eager": eager, "toolSearch": {"enabled": False}},
        "permissions": {"deny": deny},
        "privacy": {"usageStatisticsEnabled": False},
        "telemetry": {"enabled": False},
        "general": {"enableAutoUpdate": False},
        "memory": {"enableManagedAutoMemory": False, "enableManagedAutoDream": False, "enableAutoSkill": False},
        "ui": {"enableFollowupSuggestions": False},
        "experimental": {"emitToolUseSummaries": False},
    }  # fmt: skip
    if profile == "code":
        # Qwen keeps long logs in the private session and sends both ends plus a read_file pointer.
        # Limit the combined results of parallel tools as well (200k characters by default).
        out["tools"].update(truncateToolOutputThreshold=min(18_000, win // 2),
                            toolOutputBatchBudget=min(48_000, win))
    if mcp and mcp.get("url") and mcp.get("token"):
        # Bird's tools always loaded; with ``more`` (the turn has connectors) a second, deferred server behind the
        # engine's own tool search (birds/engine/session.mcp_settings)
        from birds.engine.session import mcp_settings

        gw = mcp_settings(str(mcp["url"]), str(mcp["token"]), more=bool(mcp.get("more")))
        out["mcpServers"], out["mcp"] = gw["mcpServers"], gw["mcp"]
        out["tools"]["toolSearch"] = gw["tools"]["toolSearch"]
        if profile == "code" and mcp.get("preview"):
            # Only Bird's server can install this local tool. No new HTTP origin or bearer token.
            out["mcpServers"]["preview"] = mcp["preview"]
            out["mcp"]["allowed"].append("preview")
        # The CLI cannot infer image support from Bird's aliases. Office receives
        # rendered pages from the existing MCP channel, never a browsing capability.
        if ((profile == "code" and mcp.get("preview") and mcp.get("vision") is True)
                or (profile == "chat" and mcp.get("office_visual") is True)):
            out["model"]["generationConfig"].update(modalities={"image": True}, splitToolMedia=True)
    for k, v in (voice_settings or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def relay_base(public_url: str) -> str:
    """The relay's OpenAI-compatible base for the engine: Bird's public address + ``RELAY_PATH``."""
    return str(public_url).rstrip("/") + RELAY_PATH


def turn_token(relay: relay_mod.Relay, *, secret: bytes, account: str, machine_address: str, turn: str,
               mode: str = "atelier", budget_s: int = 1800, now: float | None = None) -> str:  # fmt: skip
    """The token of ONE turn on ONE machine for ONE account (``relay.mint``): it lives the turn's budget plus a
    margin (never more than the relay's ``MAX_TTL``) and is revoked when the turn ends (``EngineTurn.finish``)."""
    return relay_mod.mint(relay.cfg.key, machine=relay_mod.machine_key(machine_address),
                          account=relay_mod.account_key(secret, account), turn=turn, mode=mode,
                          ttl_s=int(budget_s) + 600, now=now)  # fmt: skip


def wall_time(seconds: int) -> str:
    return f"{max(60, int(seconds))}s"


# ------------------------------------------------------------------ the stream → Bird's events


def _rel(path) -> str:
    """A path of the engine's stream as the person reads it: relative to the project (never trusted for a write)."""
    p = str(path or "")
    m = re.search(r"/project/(.*)$", p)
    if m:
        return m.group(1) or "."
    return p.rsplit("/work/", 1)[-1] if "/work/" in p else p


def _clip(v, n: int = ARG_MAX):
    if isinstance(v, str):
        return v if len(v) <= n else v[:n] + "…"
    if isinstance(v, dict):
        return {str(k)[:64]: _clip(x, n) for k, x in list(v.items())[:40]}
    if isinstance(v, list):
        return [_clip(x, n) for x in v[:80]]
    return v


def _lines(text: str) -> int:
    t = str(text or "")
    return t.count("\n") + (1 if t and not t.endswith("\n") else 0)


def _result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _call_id(value) -> str:
    """Bound the saved key without making two long IDs with a common prefix interchangeable."""
    if not isinstance(value, str) or not value.strip():
        return ""
    if len(value) <= 80:
        return value
    return "long-tool-call-id:" + hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()


_EXIT = re.compile(r"^(?:Command exited with code|Exit Code):[ \t]*(-?\d{1,5})\s*$", re.M)
_EMPTY_SUITE = re.compile(
    r"(?:\b(?:ran 0 tests|no test(?:s| files) (?:found|ran|to run)|collected 0 items|0 passing|"
    r"tests:[ \t]+0 total)|(?:#|ℹ) tests 0)\b", re.I)


def empty_suite(text: str) -> bool:
    """Negative evidence only. No count in the output does not prove that tests ran."""
    return bool(_EMPTY_SUITE.search(text))


def shell_outcome(text: str, is_error: bool) -> dict:
    """What a shell step's result says (the engine's own words): exit code, timed out, cancelled, the output."""
    t = str(text or "")
    timed_out = is_error and t.startswith("Command timed out")
    cancelled = is_error and t.startswith(("Command was cancelled", "Command cancelled"))
    # Qwen 0.29.9 gives a failed command's diagnostic and exit code, but only
    # stdout for success. Console output can itself quote a previous exit code.
    matches = _EXIT.findall(t) if is_error else []
    code = int(matches[-1]) if matches else (None if is_error else 0)
    out = t
    if is_error and t.startswith("Command exited with code") and "\n" not in t:
        out = ""
    return {"exit_code": code, "timed_out": timed_out, "cancelled": cancelled, "stdout": out}


def _step(index: int, tool: str, arguments: dict, status: str, summary: str = "", seconds: float = 0.0,
          preview: str = "", info: dict | None = None, code: str | None = None) -> dict:  # fmt: skip
    """A ``step`` event, the shape of ``birds.web.backends.step_event`` (held together by a test)."""
    return {"flagged_excerpt": "", "info": dict(info or {}), "repairs": [], "code": code, "type": "step",
            "index": index, "tool": tool, "arguments": arguments, "status": status, "summary": summary,
            "seconds": round(float(seconds), 2), "flags": [], "preview": preview}  # fmt: skip


SUMMARY = {
    "fr": {"run": "Commande exécutée (code {code})", "run_fail": "La commande a échoué (code {code})",
           "no match": "Aucune correspondance (code 1)", "the files differ": "Les fichiers diffèrent (code 1)",
           "the condition is false": "Condition fausse (code 1)", "compared": "Comparaison effectuée",
           "cancelled": "Commande annulée", "run_error": "La commande a échoué",
           "timeout": "Délai de la commande dépassé", "write": "{path} écrit ({lines} lignes)",
           "write_one": "{path} écrit (1 ligne)",
           "edit": "{path} modifié (+{added} −{removed})", "read": "{path} lu", "search": "Recherche dans le projet",
           "files": "Fichiers du projet listés", "error": "Étape en échec", "web": "Recherche sur le web",
           "fetch": "Page lue", "done": "Étape terminée", "todo": "Plan mis à jour"},
    "en": {"run": "Command ran (exit {code})", "run_fail": "The command failed (exit {code})",
           "no match": "No matches (exit 1)", "the files differ": "Files differ (exit 1)",
           "the condition is false": "Condition is false (exit 1)", "compared": "Comparison complete",
           "cancelled": "Command cancelled", "run_error": "The command failed",
           "timeout": "Command timed out", "write": "{path} written ({lines} lines)",
           "write_one": "{path} written (1 line)",
           "edit": "{path} edited (+{added} −{removed})", "read": "{path} read", "search": "Searched the project",
           "files": "Listed the project's files", "error": "Step failed", "web": "Web search", "fetch": "Page read",
           "done": "Step done", "todo": "Plan updated"},
}  # fmt: skip


class Mapper:
    """The engine's stream-json lines → Bird's events (``feed``). Its whole state is plain JSON (``state``): a turn
    that crosses a serverless segment carries it in the turn's saved state.

    - ``system``/``init``: the engine's session id (kept for the next turn) and its tool count; nothing shown;
    - ``assistant`` ``tool_use``: a ``step`` « running » (the tool's name and its arguments, paths relative to the
      project, a file's content clipped); text before a tool call: a ``thought`` (never the answer);
    - ``user`` ``tool_result``: the step « done » or « error » with Bird's summary; a shell step also gets its
      console card (``terminal`` widget) built from what the machine printed, never from the model's text; a write
      or an edit says its lines (+/−); ``todo_write``: a ``plan``;
    - ``stream_event`` text deltas (``--include-partial-messages``): ``delta`` of the answer in progress;
    - ``result``: the answer (``answer``), the engine's turn count and timings; usage is read at the relay.
    """

    def __init__(self, lang: str = "fr", state: dict | None = None, *, offset: int = 0, clock=time.monotonic):
        self.lang = "en" if lang == "en" else "fr"
        self.st = state if state is not None else {}
        self.st.setdefault("calls", {})  # tool_use id -> {index, name, args, t}
        self.st.setdefault("steps", 0)
        self.st.setdefault("texts", [])
        self.st.setdefault("result", None)
        self.st.setdefault("session", "")
        self.st.setdefault("tools", 0)
        self.st.setdefault("partial", "")
        self.st.setdefault("bad_lines", 0)
        self.offset, self.clock = offset, clock
        self._compacting = False
        # Optional, process-local observer. Never put full arguments or a retry key on a UI event.
        self.on_tool_start = None

    def t(self, key: str, **kw) -> str:
        return SUMMARY[self.lang][key].format(**kw)

    def feed(self, line: str | bytes) -> list[dict]:
        if isinstance(line, bytes):
            line = line.decode("utf-8", "replace")
        line = line.strip()
        if not line:
            return []
        try:
            ev = json.loads(line)
        except (ValueError, RecursionError):
            self.st["bad_lines"] += 1  # a line that is not the stream (a warning): never shown, counted
            if line.startswith("{"):  # broken event: it might have been a failed command
                self.st["incomplete"] = True
            return []
        if not isinstance(ev, dict) or ev.get("parent_tool_use_id"):
            return []
        kind = ev.get("type")
        # A launcher emits one terminal result followed by bird_exit. A second verdict
        # cannot supersede the first one, even across a resumed read of the same stream.
        if kind in ("assistant", "user", "result", "bird_exit"):
            if "exit" in self.st or (self.st["result"] is not None and kind != "bird_exit"):
                self.st["incomplete"] = True
                return []
        if kind in ("assistant", "user"):
            self.st["texts"] = []  # never reuse an earlier promise after another action
            msg = ev.get("message")
            if not isinstance(msg, dict) or not isinstance(msg.get("content"), list):
                self.st["incomplete"] = True
                return []
        if kind == "system":
            return self._system(ev)
        if kind == "assistant":
            return self._assistant(ev)
        if kind == "user":
            return self._user(ev)
        if kind == "stream_event":
            return self._partial(ev)
        if kind == "result":
            return self._result(ev)
        if kind == "bird_exit":
            if type(ev.get("code")) is not int or ev.get("error"):
                self.st["incomplete"] = True
            self.st["exit"] = {"code": ev.get("code"), "error": str(ev.get("error") or "")[:60]}
        return []

    # --- kinds
    def _system(self, ev: dict) -> list[dict]:
        if ev.get("subtype") == "init":
            self.st["init"] = True
            self.st["session"] = str(ev.get("session_id") or "")[:64]
            self.st["tools"] = len(ev["tools"]) if isinstance(ev.get("tools"), list) else 0
            return [{"type": "engine", "state": "started"}]
        subtype = ev.get("subtype")
        if (subtype in ("compact_start", "compaction_start")
                or (subtype == "status" and ev.get("status") == "compacting")
                or (subtype == "compaction" and ev.get("phase") == "start")):
            self._compacting = True
            return [{"type": "engine", "state": "compacting"}]
        if (subtype in ("compact_boundary", "compaction", "compaction_end")
                or (self._compacting and subtype == "status" and ev.get("status") in (None, "idle", "ready"))):
            self._compacting = False
            return [{"type": "engine", "state": "compacted"}]
        return []

    def _assistant(self, ev: dict) -> list[dict]:
        msg = ev.get("message") or {}
        blocks = [b for b in msg.get("content") or [] if isinstance(b, dict)]
        has_tool = any(b.get("type") == "tool_use" for b in blocks)
        out: list[dict] = []
        for b in blocks:
            if b.get("type") == "text" and isinstance(b.get("text"), str) and b["text"].strip():
                if has_tool:  # thinking aloud before acting: a thought, never the answer
                    out.append({"type": "thought", "at": self.st["steps"] + self.offset,
                                "content": str(b["text"]).strip()[:4000], "seconds": 0, "tokens": len(b["text"]) // 4})  # fmt: skip
                else:
                    self.st["texts"].append(str(b["text"]))
            elif b.get("type") == "tool_use":
                out.extend(self._tool_use(b))
        self.st["partial"] = ""
        return out

    def _tool_use(self, b: dict) -> list[dict]:
        cid = _call_id(b.get("id"))
        if not cid or cid in self.st["calls"]:
            self.st["incomplete"] = True
            return []
        name = str(b.get("name") or "tool")[:64]
        if name in ("mcp__bird__web_search", "mcp__bird__read_page"):
            name = name.removeprefix("mcp__bird__")
        elif name == "mcp__preview__check_page":
            name = "check_page"
        args = b.get("input") if isinstance(b.get("input"), dict) else {}
        shown = {k: (_rel(v) if k in ("file_path", "path", "absolute_path", "directory", "dir_path") else v)
                 for k, v in args.items()}  # fmt: skip
        index = self.st["steps"] + self.offset
        if self.on_tool_start is not None:
            self.on_tool_start(index, name, args)
        shown = _clip(shown, 2000 if name in WRITE_TOOLS else ARG_MAX)
        self.st["steps"] += 1
        info: dict = {"engine": True}
        if name == "run_shell_command":
            info["runner"] = {"remote": True}
        self.st["calls"][cid] = {"index": index, "name": name, "args": _clip(args, 200_000), "t": self.clock()}
        return [_step(index, name, shown, "running", info=info)]

    def _user(self, ev: dict) -> list[dict]:
        out: list[dict] = []
        msg = ev.get("message") or {}
        for b in msg.get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_result":
                out.extend(self._tool_result(b))
        return out

    def _tool_result(self, b: dict) -> list[dict]:
        cid = _call_id(b.get("tool_use_id"))
        call = self.st["calls"].pop(cid, None)
        # A missing call or a contradictory second result can hide a failed check. Qwen's
        # headless adapter may omit empty output; its explicit error flag then suffices.
        if (call is None or not isinstance(b.get("is_error", False), bool)
                or ("content" in b and not isinstance(b["content"], (str, list)))
                or ("content" not in b and "is_error" not in b)):
            self.st["incomplete"] = True
            return []
        name, args, index = call["name"], call["args"], call["index"]
        secs = max(0.0, self.clock() - float(call.get("t") or self.clock()))
        text = _result_text(b.get("content"))
        failed = bool(b.get("is_error"))
        shown = {k: (_rel(v) if k in ("file_path", "path", "absolute_path", "directory", "dir_path") else v)
                 for k, v in args.items()}  # fmt: skip
        shown = _clip(shown, 2000 if name in WRITE_TOOLS else ARG_MAX)
        compact = " ".join(text.split())
        preview = compact[:PREVIEW]
        info: dict = {"engine": True}
        events: list[dict] = []
        if name == "run_shell_command":
            from birds.canvas.work import exit_one_answer
            from birds.harness.tools.actions import terminal_card

            got = shell_outcome(text, failed)
            # Qwen 0.29.9 already classifies a negative lookup as a result. With no stdout it emits
            # just this status line. A diff with stdout has no status line, so don't claim exit 0.
            expected = exit_one_answer(args.get("command")) if not failed else None
            if expected and text.strip() == "Command exited with code: 1":
                got["exit_code"] = 1
            exit_code = got["exit_code"]
            card = terminal_card(str(args.get("command") or "")[:4000],
                                 {**got, "exit_code": exit_code if exit_code is not None else 1,
                                  "duration_ms": int(secs * 1000), "network": "isolated"}, [], "sh",
                                 runner_kind="private" if exit_code is not None or got["timed_out"] else None)  # fmt: skip
            info.update(runner={"remote": True}, work={"kind": "run", "ok": not failed, "exit": exit_code})
            if self.on_tool_start is not None and not failed and exit_code == 0:
                # The shortened, whitespace-normalized preview can lose the entire footer.
                # Only a fixed reason code is passed to the private turn observer.
                from birds.canvas.work_evidence import command_issue

                if issue := command_issue(args.get("command"), text):
                    info["work"]["suite_issue"] = issue
            if self.on_tool_start is not None and not failed and len(compact) > PREVIEW:
                # The private Atelier adapter strips work metadata before publishing the step. Never
                # extend its excerpt with the terminal's tail, which can include private project data.
                info["work"]["empty_suite"] = empty_suite(compact)
            code = "engine_tool" if failed else None
            if got["timed_out"] or got["cancelled"]:
                code = "timeout" if got["timed_out"] else "cancelled"
                summary = self.t(code)
            elif failed and not exit_code:
                summary = self.t("run_error")
            elif expected and exit_code == 1:
                summary = self.t(expected)
            elif expected == "the files differ":
                card["exit_code"] = info["work"]["exit"] = None
                summary = self.t("compared")
            else:
                summary = self.t("run_fail" if failed else "run", code=exit_code)
            events.append(_step(index, name, shown, "error" if failed else "done", summary, secs, preview, info, code))
            events.append({"type": "widget", "index": index, "widgets": [card]})
            return events
        path = _rel(args.get("file_path") or args.get("path") or args.get("absolute_path") or "")
        if failed:
            summary = self.t("error")
        elif name == "write_file":
            lines = _lines(args.get("content"))
            info["work"] = {"kind": "write", "path": path, "added": lines, "removed": 0}
            summary = self.t("write_one" if lines == 1 else "write", path=path, lines=lines)
        elif name == "edit":
            added, removed = _lines(args.get("new_string")), _lines(args.get("old_string"))
            info["work"] = {"kind": "edit", "path": path, "added": added, "removed": removed}
            summary = self.t("edit", path=path, added=added, removed=removed)
        elif name in ("read_file", "read_many_files"):
            info["work"] = {"kind": "read", "path": path}
            summary = self.t("read", path=path or "…")
        elif name in ("grep_search", "glob"):
            summary = self.t("search")
        elif name == "list_directory":
            summary = self.t("files")
        elif name == "web_search":
            summary = self.t("web")
        elif name in ("web_fetch", "read_page"):
            summary = self.t("fetch")
        elif name == "check_page":
            summary = "Playwright · 360 / 1 280 px"
            preview = ""
            if not failed:
                # The CLI can append image descriptions after the MCP JSON.
                # Carry only bounded metadata, never tool text or the DOM.
                try:
                    first = text[:8192].partition("\n")[0]
                    data = json.loads(first)
                    count = data.get("open_checks") if isinstance(data, dict) else None
                    if type(count) is int and 0 <= count <= 32:
                        info["open_checks"] = count
                    if isinstance(data, dict) and data.get("flow") == "inconclusive" and data.get("control_note"):
                        info["inconclusive_control"] = True
                except (ValueError, RecursionError):
                    pass
        elif name == "todo_write":
            summary = self.t("todo")
            events.extend(self._plan(args))
        else:
            summary = self.t("done")
        events.insert(0, _step(index, name, shown, "error" if failed else "done", summary, secs, preview, info,
                               code="engine_tool" if failed else None))  # fmt: skip
        return events

    def _plan(self, args: dict) -> list[dict]:
        todos = []
        for t in args.get("todos") or []:
            if isinstance(t, dict) and str(t.get("content") or "").strip():
                todos.append({"text": str(t["content"])[:200], "status": str(t.get("status") or "pending")})
        if not todos:
            return []
        try:
            from birds.harness import agentfirst

            return [{"type": "plan", **agentfirst.todo_plan(todos, self.lang)}]
        except Exception:  # noqa: BLE001 - the plan card is a help, never a failure of the turn
            return []

    def _partial(self, ev: dict) -> list[dict]:
        e = ev.get("event") or {}
        if not isinstance(e, dict):
            return []
        # Optional progress must never stop the reader before the tool verdict or file harvest.
        delta = e.get("delta")
        if e.get("type") == "content_block_delta" and isinstance(delta, dict) and delta.get("type") == "text_delta":
            piece = delta.get("text")
            if not isinstance(piece, str):
                return []
            self.st["partial"] += piece
            return [{"type": "delta", "content": piece}] if piece else []
        if e.get("type") == "tool_progress":
            c = e.get("content")
            call = self.st["calls"].get(_call_id(e.get("tool_use_id")))
            if call and isinstance(c, dict) and c.get("type") == "shell_progress":
                elapsed = c.get("elapsedMs")
                if type(elapsed) is int and elapsed >= 0:
                    return [{"type": "step_progress", "index": call["index"], "elapsed_ms": elapsed}]
        return []

    def _result(self, ev: dict) -> list[dict]:
        if self.st["session"] and ev.get("session_id") != self.st["session"]:
            self.st["incomplete"] = True
        ok = ev.get("subtype") == "success" and ev.get("is_error", False) is False and not ev.get("error")
        text = ""
        if ok:
            # Qwen's result is authoritative. Only the final complete assistant message
            # can fill an empty result, never deltas or pre-tool text.
            raw = ev.get("result", "")
            if isinstance(raw, str):
                text = raw.strip() or "\n".join(self.st["texts"]).strip()
            if not text or not isinstance(ev.get("permission_denials", []), list):
                self.st["incomplete"] = True
        err = ev.get("error")
        if isinstance(err, dict):
            message = str(err.get("message") or "")
            if err.get("code") in (*_QUOTAS, "busy"):
                message = "relay: " + err["code"]
            elif err.get("type") == "rate_limit_error" or any(str(err.get(k)) == "429" for k in ("code", "status")):
                message = "429 " + message
        else:
            message = err if isinstance(err, str) else ""
        denials = ev.get("permission_denials")
        self.st["result"] = {"ok": ok, "subtype": str(ev.get("subtype") or "")[:40], "turns": ev.get("num_turns"),
                             "ms": ev.get("duration_ms"), "api_ms": ev.get("duration_api_ms"), "text": text,
                             "error": message[:400],
                             "denied": len(denials) if isinstance(denials, list) else 0,
                             "usage": _usage(ev.get("usage"))}  # fmt: skip
        return []


def _usage(u) -> dict:
    """The engine's own count of a turn's tokens (its ``result`` event): input, cached, output."""
    u = u if isinstance(u, dict) else {}
    out = {"prompt": u.get("input_tokens"), "cached": u.get("cache_read_input_tokens"), "completion": u.get("output_tokens")}
    return {k: int(v) for k, v in out.items() if isinstance(v, int) and not isinstance(v, bool) and v >= 0}


# ------------------------------------------------------------------ failures in calm words

_QUOTAS = {
    "requests_per_minute": ("L’Atelier a atteint sa limite de requêtes par minute. Réessayez dans une minute.",
                            "The workspace reached its request limit for this minute. Try again in a minute."),
    "tokens_per_hour": ("L’Atelier a atteint sa limite horaire. Réessayez au début de la prochaine heure.",
                        "The workspace reached its hourly limit. Try again at the start of the next hour."),
    "tokens_per_day": ("Votre compte a atteint sa limite quotidienne pour les Ateliers. Réessayez après minuit UTC.",
                       "Your account reached its daily workspace limit. Try again after midnight UTC."),
}

FAILURES = {
    **_QUOTAS,
    "setup": ("Le script d’installation du projet n’a pas abouti. Dans Session, ouvrez Environnement cloud pour "
              "modifier ou effacer le script, puis relancez la demande.",
              "The project setup script did not complete. In Session, open Cloud environment to edit or clear "
              "the script before retrying."),
    # Only the project summary can attest to saved files after a Git commit.
    "relay_down": ("Le modèle de Bird ne répond pas pour le moment. Réessayez dans un instant.",
                   "Bird’s model is not responding. Try again in a moment."),
    "quota": ("La limite d’usage de l’Atelier est atteinte. Réessayez plus tard.",
              "The workspace usage limit has been reached. Try again later."),
    "busy": ("Le modèle de Bird est très demandé en ce moment. Réessayez dans un instant.",
             "Bird’s model is busy. Try again in a moment."),
    "auth": ("L’accès de l’Atelier au modèle a expiré. Relancez votre demande pour le renouveler.",
             "The workspace’s access to the model expired. Send your request again to renew it."),
    "budget": ("J’ai atteint la limite de ce tour (nombre d’étapes ou durée). Dites « continue » pour reprendre.",
               "I reached this turn’s limit on steps or time. Say “continue” to resume."),
    "context": ("Le travail est devenu trop long pour un seul tour. Dites « continue » pour reprendre.",
                "The task was too long for one turn. Say “continue” to resume."),
    "crash": ("Le travail s’est arrêté de façon inattendue. Vous pouvez relancer votre demande.",
              "The task stopped unexpectedly. You can send your request again."),
    "stopped": ("Arrêté à votre demande.", "Stopped at your request."),
    "save": ("Je n’ai pas pu confirmer la sauvegarde. Vérifiez la dernière version du projet.",
             "I could not confirm the save. Check the latest project version."),
    "incomplete": ("Le journal de l’Atelier est incomplet. Je ne peux pas confirmer le résultat de toutes les commandes.",
                   "The workspace log is incomplete. I could not confirm the outcome of every command."),
    "unavailable": ("L’Atelier est indisponible pour le moment. Réessayez dans un instant.",
                    "The workspace is unavailable. Try again in a moment."),
    "timeout": ("Le délai de ce tour est écoulé. La demande reste inachevée.",
                "This turn ran out of time. The request is unfinished."),
}  # fmt: skip


def failure(code: str, lang: str = "fr") -> str:
    fr, en = FAILURES.get(code, FAILURES["crash"])
    return en if lang == "en" else fr


def _diagnostic(result: dict | None, stderr: str) -> str:
    return f"{(result or {}).get('error') or ''}\n{stderr or ''}".lower()


def _relay_refusal(text: str) -> str:
    """Only explicit relay counters attest to a quota. A provider 429 can simply mean saturation."""
    match = re.search(r"\brelay:\s*(requests_per_minute|tokens_per_hour|tokens_per_day|busy)\b", text)
    if match:
        return match.group(1)
    return "busy" if re.search(r"\b(429|rate_limit_error|too many requests)\b", text) else ""


def classify(exit_code: int | None, result: dict | None, stderr: str = "", stopped: bool = False) -> str:
    """The calm reason of a turn that did not end well ('' when it did): stopped | budget | quota | busy | auth |
    timeout | relay_down | context | incomplete | crash. Read from the engine's own exit and words, never shown raw."""
    if stopped:
        return "stopped"
    if result and result.get("ok"):
        if type(exit_code) is not int:
            return "incomplete"
        if exit_code == 0:
            return ""
    text = _diagnostic(result, stderr)
    if exit_code in EXIT_BUDGET or (result or {}).get("subtype") == "error_max_turns":
        return "budget"
    if re.search(r"\brelay:\s*timeout\b", text):
        return "timeout"
    refusal = _relay_refusal(text)
    if refusal:
        return "quota" if refusal in _QUOTAS else refusal
    if re.search(r"relay: (revoked|expired|bad_signature|bad_token|too_long)|\b401\b", text):
        return "auth"
    if re.search(r"context (size|length)|exceeds the available context|context_length", text):
        return "context"
    if re.search(r"econnrefused|enotfound|econnreset|etimedout|fetch failed|socket hang up|\b50[234]\b|"
                 r"upstream_(?:unreachable|incomplete|error|auth)|connection error", text):  # fmt: skip
        return "relay_down"
    return "incomplete" if not result and exit_code == 0 else "crash"


# ------------------------------------------------------------------ one turn


@dataclass
class TurnResult:
    ok: bool
    answer: str
    reason: str = ""  # classify(): '' when it went well
    saved: object = None  # sync.Accepted of the turn's harvest (its commit), or None
    usage: dict = field(default_factory=dict)  # read at the relay: prompt, cached, completion, requests, ms
    steps: int = 0
    turns: int | None = None
    ms: int | None = None
    session: str = ""
    exit_code: int | None = None
    denied: int = 0


def history_prompt(prompt: str, history: list[dict] | None, lang: str = "fr") -> str:
    """The turn's prompt, with the conversation's recent exchanges in front when the engine starts a new session
    (a new machine, a lost session): the newest kept, ``HISTORY_MAX`` characters at most."""
    p = str(prompt or "")[:PROMPT_MAX]
    if not history:
        return p
    keep, size = [], 0
    for h in reversed(history):
        role, text = str(h.get("role") or ""), " ".join(str(h.get("content") or "").split())
        if role not in ("user", "assistant") or not text:
            continue
        line = ("Personne : " if lang != "en" else "Person: ") + text if role == "user" else "Bird : " + text if lang != "en" else "Bird: " + text
        line = line[:3000]
        if size + len(line) > HISTORY_MAX:
            break
        keep.append(line)
        size += len(line)
    if not keep:
        return p
    head = ("Échanges précédents de cette conversation (pour le contexte) :" if lang != "en"
            else "Earlier exchanges of this conversation (for context):")  # fmt: skip
    ask = "Demande actuelle :" if lang != "en" else "Current request:"
    return f"{head}\n" + "\n".join(reversed(keep)) + f"\n\n{ask}\n{p}"


class EngineTurn:
    """One engine turn on the project's machine (see the module's docstring). ``state``: the conversation's engine
    state (plain JSON, saved with the conversation): the engine's session, the machine it lives on, the running
    turn (task id, offset, the mapper's state) when a turn crosses a serverless segment."""

    def __init__(self, ws: Workspace, *, relay_url: str, token: str, turn_id: str, state: dict, lang: str = "fr",
                 mode: str = "atelier", budget_s: int = 1800, max_turns: int = 60, max_tools: int = 120,
                 win: int | None = None, web: bool = True, mcp: dict | None = None, profile: str = "code",
                 web_search: bool = False, partial: bool = False, env=None,
                 counters: relay_mod.Counters | None = None, clock=time.monotonic):  # fmt: skip
        self.ws, self.relay_url, self._token, self.turn_id = ws, str(relay_url).rstrip("/"), token, turn_id
        self.web_search, self.partial = bool(web_search), bool(partial)
        self.lang, self.mode, self.budget_s = ("en" if lang == "en" else "fr"), mode, int(budget_s)
        self.max_turns, self.max_tools, self.web, self.mcp, self.profile = max_turns, max_tools, web, mcp, profile
        self.env = os.environ if env is None else env
        # A caller supplying a known window can skip discovery but cannot exceed the deployment cap.
        served = _bounded(win, getattr(relay_mod.endpoint(self.env), "context", None)) if win else served_context(self.env)
        self.win = window(served, self.env)
        self.counters, self.clock = counters, clock
        self.st = state
        self.run = self.st.setdefault("run", {})  # the running turn: tid, offset, mapper, started
        self.mapper = Mapper(self.lang, self.run.setdefault("mapper", {}), clock=clock)
        self._buf = ""

    def __repr__(self) -> str:  # never the token
        return f"<engine turn {self.turn_id} mode={self.mode} win={self.win}>"

    @property
    def done(self) -> bool:
        return bool(self.run.get("ended"))

    # --- start
    def _args(self, resume: bool) -> dict:
        return {"max_wall": wall_time(self.budget_s), "max_turns": int(self.max_turns), "max_tools": int(self.max_tools),
                "output": output_tokens(self.win, self.env), "resume": resume, "session": self.st["session"]}  # fmt: skip

    def start(self, prompt: str, *, system_prompt: str | None = None, history: list[dict] | None = None,
              voice_settings: dict | None = None, skills: dict | None = None) -> None:  # fmt: skip
        """Put the turn's file on the machine and start the engine in the background. Raises WorkspaceError
        (« unavailable », « down »…) when the machine cannot take it: the caller falls back to Bird's own loop."""
        t = self.ws.target()
        same_machine = self.st.get("machine") == t.machine and self.st.get("session")
        resume = bool(same_machine and self.st.get("turns"))
        if not same_machine:
            self.st["session"] = str(uuid.uuid4())
            self.st["machine"] = t.machine
            self.st["turns"] = 0
        text = history_prompt(prompt, None if resume else history, self.lang)
        self.run.clear()
        self.run.update(mapper={}, offset=0, started=time.time(), prompt=text[:200], resumed=resume)
        self.mapper = Mapper(self.lang, self.run["mapper"], clock=self.clock)
        spec = {"turn": self.turn_id, "prompt": text, "system_prompt": system_prompt or "",
                "settings": settings(self.win, web=self.web, mcp=self.mcp, profile=self.profile,
                                     voice_settings=voice_settings, web_search=self.web_search),
                "relay": self.relay_url, "token": self._token, "model": ALIAS, "lang": self.lang,
                "skills": dict(skills or {}), "partial": self.partial, **self._args(resume)}  # fmt: skip
        from birds.harness import runner

        if isinstance(self.ws, Workspace):
            self.ws.prepare_setup()
        try:
            with self.ws._calling():
                runner.put_file(t, self.ws.session, TURN_FILE, json.dumps(spec).encode(), client=self.ws._client)
        except Exception:
            # Only this failure is safe to retry. Once start is called a lost response is ambiguous.
            self.run["upload_failed"] = True
            raise
        got = self.ws.start(f"exec {LAUNCHER} {TURN_FILE}", timeout_s=min(7200, self.budget_s + 300))
        self.run["tid"] = got["id"]
        self.run["pre_saved"] = bool(got.get("saved") and getattr(got["saved"], "sha", None))
        self.st["turns"] = int(self.st.get("turns") or 0) + 1

    # --- read
    def poll(self, wait_s: float = 5.0) -> list[dict]:
        """Bird's events from what the engine printed since the last call (waits up to ``wait_s`` for something
        new). Marks the turn ended when the engine's task is no longer running."""
        tid = self.run.get("tid")
        if not tid or self.done:
            return []
        offset = int(self.run.get("offset") or 0)
        try:
            got = self.ws.read(tid, offset=offset, wait_s=wait_s, limit=64_000)
        except WorkspaceError as e:
            self.run.update(ended=True, lost=e.code)
            return []
        text = str(got.get("text") or "")
        nxt = int(got.get("next") or 0)
        if int(got.get("dropped") or 0) > offset:
            # The runner retained only the end. Never splice unrelated JSON fragments or certify
            # success based on a final answer when an earlier failed command could be missing.
            self.run.update(dropped=int(got["dropped"]), buf="")
        self.run["offset"] = max(offset, nxt)
        events: list[dict] = []
        buf = self.run.get("buf", "") + text
        *lines, rest = buf.split("\n")
        if self.run.get("skip_line") and lines:
            lines.pop(0)
            self.run.pop("skip_line")
        if len(rest) > STREAM_LINE_MAX:
            self.run.update(oversize=True, skip_line=True)
        self.run["buf"] = "" if self.run.get("skip_line") else rest
        for ln in lines:
            if len(ln) > STREAM_LINE_MAX:
                self.run["oversize"] = True
            else:
                events.extend(self.mapper.feed(ln))
        status = got.get("status")
        size = int(got.get("size") or 0)
        if status != "running" and (nxt >= size or nxt <= offset):
            if nxt < size:
                # The process has ended. Repeating the same page cannot complete its log.
                self.run.update(incomplete=True, buf="")
            if self.run["buf"]:
                events.extend(self.mapper.feed(self.run["buf"]))
                self.run["buf"] = ""
            self.run.update(ended=True, exit=got.get("exit_code"))
            if status in ("timed_out", "stopped"):
                self.run.update(stopped=True, timed_out=status == "timed_out")
            elif status != "done":
                self.run["incomplete"] = True
        return events

    def cancel(self, *, timed_out=False) -> None:
        """The chat's stop: the engine's whole process group stops (the runner), the turn's token is revoked."""
        tid = self.run.get("tid")
        if tid and not self.done:
            try:
                self.ws.stop(tid, harvest=False)
            except WorkspaceError:
                pass
        self.run.update(ended=True, stopped=True, timed_out=timed_out)
        self._revoke()

    def _revoke(self) -> None:
        if self.counters is not None and not self.run.get("revoked"):
            try:
                self.counters.revoke(turn=self.turn_id)
                self.run["revoked"] = True
            except Exception:  # noqa: BLE001 - the token expires anyway
                pass

    def _stderr(self) -> str:
        """The end of the engine's error output (classified, never shown)."""
        try:
            got = self.ws._exec(self.ws.target(),
                                f'tail -c 4000 "$HOME/.bird/engine/{self.turn_id}/stderr.log" 2>/dev/null; true',
                                20.0, None, "")  # fmt: skip
            return str(got.get("stdout") or "")
        except WorkspaceError:
            return ""

    def finish(self, *, label: str = "") -> TurnResult:
        """After ``done``: take the files the engine wrote (one commit), read the turn's usage at the relay, revoke
        the token, say what happened. A lost session (« No saved session found ») is reported as ``reason`` =
        ``no_session`` so the caller can start again fresh."""
        stream = self.mapper.st
        res = stream.get("result") or {}
        exit_code = self.run.get("exit")
        cli_code = (stream.get("exit") or {}).get("code")
        # A nonzero process or CLI exit is decisive. Neither can prove success for
        # the other. Legacy reads without the launcher's init still need a clean
        # Runner exit; a full stream must also have the launcher's terminal line.
        if type(exit_code) is not int:
            exit_code = None
        if type(cli_code) is int and cli_code and exit_code in (None, 0):
            exit_code = cli_code
        stopped = bool(self.run.get("stopped"))
        # _stderr also talks to the machine. A failed diagnostic can discard the workspace's sync mark,
        # so always secure the project first and never reconnect for diagnostics after a failed harvest.
        reason = "" if self.run.get("lost") is None else "unavailable"
        if self.run.get("lost") is None and not self.run.get("harvested"):
            cmd = label or (("Bird : " if self.lang != "en" else "Bird: ") + " ".join(str(self.run.get("prompt") or "").split())[:50])
            try:
                saved = self.ws.harvest(cmd)
            except WorkspaceError as exc:
                # Only a broken runner connection before publication can be recovered
                # from the same task. Never treat a refused or invalid snapshot as a retry.
                if exc.code == "down":
                    self.run["harvest_interrupted"] = True
                reason = "save"
                saved = None
            self.run["harvested"] = True
        else:
            saved = None
        stderr = "" if reason or (res.get("ok") and exit_code in (0, None)) or stopped else self._stderr()
        if not reason:
            reason = "timeout" if self.run.get("timed_out") else classify(exit_code, res, stderr, stopped)
        if not reason and (self.run.get("dropped") or self.run.get("oversize") or self.run.get("incomplete")
                           or stream.get("incomplete") or (stream.get("init") and "exit" not in stream)):
            reason = "incomplete"
        if not res and NO_SESSION.lower() in stderr.lower():
            reason = "no_session"
            self.st["session"], self.st["turns"] = "", 0
        self._revoke()
        usage = {}
        if self.counters is not None:
            try:
                usage = self.counters.usage(self.turn_id)
            except Exception:  # noqa: BLE001
                usage = {}
        if not any(usage.values()) and res.get("usage"):  # the relay's count is the truth; else the engine's own
            usage = {**res["usage"], "source": "engine"}
        answer = res.get("text") or ""
        if reason:
            # Keep the stable quota verdict for callers, but give the person the right reset window.
            message = _relay_refusal(_diagnostic(res, stderr)) if reason == "quota" else reason
            answer = "" if reason == "no_session" else failure(message, self.lang)
        return TurnResult(ok=not reason, answer=answer, reason=reason, saved=saved, usage=usage,
                          steps=int(self.mapper.st.get("steps") or 0), turns=res.get("turns"), ms=res.get("ms"),
                          session=self.st.get("session", ""), exit_code=exit_code, denied=res.get("denied", 0))  # fmt: skip


# ------------------------------------------------------------------ what the machine offers


def available(ws: Workspace) -> dict | None:
    """The engine the machine's image carries and verified at boot ({version, sha256, verified}), or None: then
    Bird's own loop runs the turn. One runner call per machine (kept in the workspace's state)."""
    t = ws.target()
    cached = ws.st.get("engine_facts")
    if cached and cached.get("machine") == t.machine:
        return cached.get("engine")
    try:
        got = ws._exec(t, f"/bin/cat {MANIFEST} 2>/dev/null; echo; echo BIRD-ENGINE-SEAL $(/bin/cat {SEAL} 2>/dev/null); "
                          f"test -x {LAUNCHER} && echo BIRD-ENGINE-LAUNCHER", 20.0, None, "")  # fmt: skip
        out = str(got.get("stdout") or "")
        brace = out.find("{")
        man = json.loads(out[brace : out.rfind("}") + 1]) if brace >= 0 else {}
    except (WorkspaceError, ValueError):
        man, out = {}, ""
    engine = None
    if man and "BIRD-ENGINE-LAUNCHER" in out:
        seal = re.search(r"^BIRD-ENGINE-SEAL ([0-9a-f]{64})\s*$", out, re.M)
        engine = {"version": str(man.get("version") or "")[:40], "sha256": str(man.get("sha256") or "")[:64],
                  "build": str(man.get("build") or "")[:40],
                  "verified": bool(seal and seal.group(1) == str(man.get("sha256") or "")),
                  "features": [str(f)[:40] for f in (man.get("features") or [])[:20] if isinstance(f, str)]}  # fmt: skip
        if not engine["verified"]:
            engine = None
    ws.st["engine_facts"] = {"machine": t.machine, "engine": engine}
    return engine
