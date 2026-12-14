"""BirdAgent CLI. One user-selected chat server, a small local tool set and no hosted fallback."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

import httpx

from birds.harness import Config, chatroute, models
from birds.harness.llm import CompletionsClient, EndpointError, normalize_base_url

LOCAL = {"127.0.0.1", "::1", "localhost"}
SERVERS = {"vllm": "http://127.0.0.1:8000/v1", "ollama": "http://127.0.0.1:11434/v1", "openai": None,
           "hf": models.FACTORY_BASE_URL}
OFFICE = ("read_file", "draft_email", "make_slides", "make_document", "make_sheet", "edit_office_file")
TOOLS = {"none": (), "read": ("read_file",), "office": OFFICE}


class CliError(Exception):
    """User-facing text only. Never copy errors returned by the endpoint or credentials."""


def _endpoint(value: str) -> str:
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL:
        raise CliError("Invalid model URL.") from None
    if (not url.host or url.userinfo or "?" in value or "#" in value or "\\" in value
            or not (url.scheme == "https" or (url.scheme == "http" and url.host in LOCAL))):
        raise CliError("Use HTTP on localhost or HTTPS on a trusted host, without credentials, query or fragment.")
    return normalize_base_url(str(url))


def _credential(base: str, selected: str | None) -> str | None:
    """Only send a key pinned to this API root or explicitly chosen for this invocation."""
    name = "BIRD_AGENT_KEY" if selected is None else selected
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", name):
        raise CliError("--key-env expects an environment variable name, never a secret.")
    if name.upper() == "HF_TOKEN" and base != models.FACTORY_BASE_URL:
        raise CliError("HF_TOKEN is restricted to Hugging Face Inference Providers.")
    binding = os.getenv(name + "_URL")
    if binding is not None and _endpoint(binding) != base:
        if selected is not None:
            raise CliError("The selected key is bound to another API URL.")
        return None
    key = os.getenv(name)
    if selected is None and binding is None:
        if key:
            print("Ignoring unbound BIRD_AGENT_KEY. Set BIRD_AGENT_KEY_URL or pass --key-env BIRD_AGENT_KEY.",
                  file=sys.stderr)
        return None
    if not key or not re.fullmatch(r"[!-~]+", key):
        if name == "HF_TOKEN":
            raise CliError("Set HF_TOKEN in the environment with Inference Providers permission.")
        raise CliError("The selected API key is missing or invalid.")
    return key


def _hf_route(model: str | None) -> bool:
    """Only explicit Hub repositories and providers. Never request an automatic routing policy."""
    return bool(model and re.fullmatch(r"[\w-]+/[\w.-]+:[a-z0-9][a-z0-9-]*", model, re.ASCII)
                and model.rsplit(":", 1)[1] not in {"auto", "fastest", "cheapest", "preferred"})


def _hf_catalogue() -> dict[str, dict]:
    """The public catalogue needs no token. Its metadata can restrict, never redirect, the selected route."""
    try:
        # Only this constant public GET may traverse a system proxy. No key, model name or user data.
        with httpx.Client(trust_env=True, follow_redirects=False) as client:
            response = client.get(models.FACTORY_BASE_URL + "/models", timeout=10)
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, ImportError):
        raise CliError("Cannot read the public Hugging Face model catalogue. Check the network or proxy.") from None
    rows = payload.get("data") if isinstance(payload, dict) else None
    available = {}
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict) or not isinstance(row.get("providers"), list):
            continue
        name = row.get("id")
        if not isinstance(name, str):
            continue
        for info in row["providers"]:
            if not isinstance(info, dict) or info.get("status") != "live" or not isinstance(info.get("provider"), str):
                continue
            route = name + ":" + info["provider"]
            if _hf_route(route):
                available[route] = info
    if not available:
        raise CliError("No live Hugging Face provider routes listed.")
    return available


def _models(client: httpx.Client, base: str) -> dict[str, int]:
    """Discovery is always read-only. Server metadata never supplies another URL."""
    response = client.get(base + "/models", timeout=10)
    response.raise_for_status()
    payload = response.json()
    available = {}
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        for row in payload["data"]:
            name = row.get("id") if isinstance(row, dict) else None
            if isinstance(name, str) and name.isprintable() and name.strip():
                size = row.get("max_model_len")
                available[name] = size if type(size) is int and size > 0 else 0
    if not available:
        raise CliError("No model listed by /v1/models. For a chat-only server use run --model NAME.")
    return available


def _check_reply(payload: dict, model: str, *, hf=False) -> None:
    # Some local servers omit the id. A server explicitly reporting a different model must
    # never have its tool calls executed on the user's behalf.
    if not isinstance(payload, dict) or payload.get("error"):
        raise CliError("The server did not return a valid chat completion.")
    if hf:
        # A router may return the exact Hub ID without the routing suffix.
        repo, provider = model.rsplit(":", 1)
        if payload.get("model") not in (model, repo) or payload.get("provider", provider) != provider:
            raise CliError("The provider did not confirm the requested model. Check bird-agent models --provider hf.")
    elif payload.get("model", model) != model:
        raise CliError("The server answered with a different model. Check bird-agent models.")


def _check_local_model(base: str, model: str) -> None:
    # Ollama may forward an explicitly cloud-tagged model even via 127.0.0.1.
    # Custom aliases and gateways must also be restricted on the server itself.
    if httpx.URL(base).host in LOCAL and model.strip().lower().removesuffix(":latest").endswith((":cloud", "-cloud")):
        raise CliError("This model is marked for cloud inference. Choose local weights with --model.")


def _check_tools(client: httpx.Client, base: str, model: str) -> None:
    """One local synthetic generation. Nothing returned by the server can be executed."""
    if httpx.URL(base).host not in LOCAL:
        raise CliError("The optional tool check runs on localhost only.")
    fn = {
        "name": "report_code", "description": "Report a code.",
        "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]},
    }
    res = client.post(base + "/chat/completions", timeout=60, json={
        "model": model, "messages": [{"role": "user", "content": "Call report_code with code BIRD-42."}],
        "tools": [{"type": "function", "function": fn}], "tool_choice": "auto",
        "max_tokens": 128, "temperature": 0, "stream": False,
    })
    res.raise_for_status()
    try:
        data = res.json()
        _check_reply(data, model)
        choice = data["choices"][0]
        call, = choice["message"]["tool_calls"]
        function = call["function"]
        args = function["arguments"]
        valid = (choice.get("finish_reason") != "length" and call.get("type") == "function"
                 and function["name"] == fn["name"]
                 and (json.loads(args) if isinstance(args, str) else args) == {"code": "BIRD-42"})
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        valid = False
    if not valid:
        raise CliError("No valid structured tool call. Try run --text-only or check the server tool parser.")
    print("Structured tool call received. No action executed.")


class _Reply(chatroute.ChatDeltas):
    def __init__(self, model: str, *, hf=False):
        super().__init__(False)
        self.model = model
        self.hf = hf

    def feed(self, obj: dict) -> str:
        _check_reply(obj, self.model, hf=self.hf)
        try:
            return super().feed(obj)
        except (AttributeError, IndexError, TypeError, KeyError):
            raise CliError("Invalid chat response. Check your model server.") from None


class _ChatClient(CompletionsClient):
    """Keep the harness's context repair, tool parsing and loop detection on chat-only servers."""

    allow_model_alias = False
    router_structured = ""  # Portable requests omit provider extensions. Don't probe them during edit checks.
    RETRIES = 0
    WAKE_SHARE = 0.0

    def __init__(self, base: str, model: str, key: str | None, context: int, *, hf=False):
        # An explicit transport disables HTTP(S)_PROXY routing, even for an authenticated local endpoint.
        super().__init__(base, model, key, stream=False, transport=httpx.HTTPTransport(trust_env=False))
        self.chat_url = base + "/chat/completions"
        self.hf = hf
        self.model_spec = replace(models.BIRD_S_4B, label="BirdAgent", served=model, route="chat")
        self.context_limit = context
        self.route = "chat"

    def generate(self, prompt, max_tokens, stop, *, _body=None, _url=None, **kw):
        if _url and _url != self.chat_url:
            raise EndpointError("blocked", "Unexpected model destination")
        if _body is None:
            chat = getattr(prompt, "chat", None) or {"messages": [{"role": "user", "content": str(prompt)}]}
            _body = chatroute.body(self.model, chat, max_tokens, self.temperature, self.stream, None)
        # Portable OpenAI subset. No raw /completions retry, provider fields or model aliases.
        body = {k: _body[k] for k in ("messages", "tools", "tool_choice", "temperature") if k in _body}
        body.update(model=self.model, stream=False, max_tokens=max_tokens)
        kw.pop("extra", None)
        return super().generate("", max_tokens, stop, _body=body, _url=self.chat_url,
                                _chars=chatroute.chars(body), _convert=lambda: _Reply(self.model, hf=self.hf), **kw)


@dataclass(frozen=True)
class _Attachment:
    name: str
    source: Path
    info: os.stat_result

    def check(self, current: os.stat_result) -> None:
        if (not os.path.samestat(self.info, current) or current.st_size != self.info.st_size
                or current.st_mtime_ns != self.info.st_mtime_ns):
            raise CliError("An attachment changed during preparation. Check the files and try again.")


def _manifest(paths: list[Path]) -> list[_Attachment]:
    """Metadata only. Reject invalid inputs before credentials, discovery or inference."""
    from birds.harness.tools.files import READERS, TEXT_SUFFIXES

    files = []
    names = set()
    for path in paths:
        try:
            source = path.resolve(strict=True)
            info = source.stat()
        except (OSError, RuntimeError):
            raise CliError("Check attachment paths and permissions.") from None
        if not stat.S_ISREG(info.st_mode) or info.st_size > Config.max_file_bytes:
            raise CliError(f"Provide regular files up to {Config.max_file_bytes} bytes each.")
        if path.suffix.lower() not in set(READERS) | TEXT_SUFFIXES or not path.name.isprintable():
            raise CliError("Unsupported attachment. Use a text, PDF or Office file.")
        key = os.path.normcase(path.name)
        if key in names:
            raise CliError("Use distinct file names for the attachments.")
        names.add(key)
        files.append(_Attachment(path.name, source, info))
    return files


def _preview(files: list[_Attachment], model: str | None, output: Path) -> None:
    print("Model ·", model or "automatic (discovery skipped)")
    print(f"Attachments · {len(files)} · {sum(f.info.st_size for f in files)} bytes")
    for f in files:
        print(f"  {f.name!r} · {f.info.st_size} bytes · {str(f.source)!r}")
    print(f"Output directory (if needed) · {os.path.abspath(output)!r}")
    if files:
        print("A live run can share file names and extracted content with the model server.")
    print("Dry run only. No model request, file content read or output created.")


def _attachments(files: list[_Attachment], workspace: Path) -> str:
    """Only these copies appear in the model's temporary workspace, never the source directories."""
    names = []
    for f in files:
        target = workspace / f.name
        try:
            f.check(f.source.stat())
            with f.source.open("rb") as source, target.open("xb") as dest:
                f.check(os.fstat(source.fileno()))
                shutil.copyfileobj(source, dest)
                f.check(os.fstat(source.fileno()))
                if dest.tell() != f.info.st_size:
                    raise CliError("Incomplete attachment copy. Check the file and try again.")
        except FileExistsError:
            raise CliError("Use distinct file names for the attachments.") from None
        names.append(f.name)
    return "\n\nAttachments: " + json.dumps(names, ensure_ascii=False) if names else ""


def _deliver(workspace: Path, relative: str, output: Path) -> Path:
    from birds.harness.tools.files import OUT_DIR, safe_path

    source = safe_path(workspace, relative)
    if source.parent != workspace / OUT_DIR or source.suffix.lower() not in {".docx", ".pptx", ".xlsx"}:
        raise CliError("Unexpected output path.")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    if output.is_symlink():
        raise CliError("Use a regular directory for output files.")
    target = output / source.name
    with source.open("rb") as inp:
        for i in range(1, sys.maxsize):
            try:
                fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                target = output / f"{source.stem}-{i}{source.suffix}"
                continue
            try:
                with os.fdopen(fd, "wb") as dest:
                    shutil.copyfileobj(inp, dest)
            except BaseException:
                # This invocation just created the entry exclusively. Never leave a truncated
                # document under a normal Office filename, even on Ctrl+C or a full disk.
                target.unlink(missing_ok=True)
                raise
            return target
    raise CliError("Could not allocate an output file.")


def _clean(text: str) -> str:
    # Never interpret terminal controls embedded in model responses.
    return "".join(c for c in text if c.isprintable() or c in "\t\n" or c == "\u00a0")


def _saved_names(text: str, renamed: dict[str, str]) -> str:
    """Translate exact session names for display only. Never change tool paths or the model's history."""
    from birds.harness.tools.files import OUT_DIR

    if not renamed:
        return text
    names = "|".join(re.escape(name) for name in sorted(renamed, key=len, reverse=True))
    # A single pass avoids renaming twice when a later session name matches an earlier export.
    pattern = rf"(?<![\w./\\-])(?:\.[/\\])?(?:{re.escape(OUT_DIR)}[/\\])?({names})(?![\w-]|\.\w)"
    return re.sub(pattern, lambda match: renamed[match.group(1)], text)


def _failed_edits(steps) -> bool:
    """A later corrected version clears the edit refusal only for that same file family."""
    failed = set()
    for step in steps:
        if step.tool != "edit_office_file":
            continue
        from birds.harness.officetools import family

        report = step.info.get("office") or {}
        name = str(step.arguments.get("path") or report.get("file") or "").replace("\\", "/")
        key = family(name.lower())[:2]
        if step.error or step.decision not in ("allow", "confirmed") or report.get("refused"):
            failed.add(key)
        elif report.get("file"):
            failed.discard(key)
    return bool(failed)


def _session(args, llm: _ChatClient, workspace: Path, files: list[_Attachment]) -> int:
    from birds.harness import Agent, deliveries, history
    from birds.harness.agent import detect_lang
    from birds.harness.template import TemplateTokenizer
    from birds.harness.tools.files import OUT_DIR

    cfg = Config(workspace=workspace, allowed_tools=TOOLS[args.tools],
                 agent_first=args.tools == "office", compact_office=args.tools == "office",
                 search_default="none", widgets=False, router="regex", prefill_chart=False,
                 audit_file=None, context_tokens=llm.context_limit, max_tokens=args.max_tokens)
    attachment = _attachments(files, workspace)
    tok = models.ModelTemplate(TemplateTokenizer(), llm.model_spec)
    conversation = []
    status = 0
    completed = set()
    renamed = {}

    def remember_file(_index, step):
        # If the next generation raises, Agent.run cannot return run.files. Keep only the
        # harness's confirmed outputs from this turn, never scan for unfinished writes.
        if not step.error and step.decision in ("allow", "confirmed"):
            name = step.info.get("preview_file") or (step.info.get("office") or {}).get("file")
            if name and Path(name).name == name:
                completed.add(f"{OUT_DIR}/{name}")

    # All tool traffic is disabled independently of routing and the allowlist.
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(403))) as offline, \
            open(os.devnull, "w") as quiet:
        agent = Agent(llm, tok, cfg, http=offline)
        agent.audit.stream = quiet
        agent.hooks.on_step_end = remember_file
        while True:
            if args.command == "run":
                question = (sys.stdin.read() if args.message == "-" else args.message).strip()
                if not question:
                    raise CliError("The request is empty.")
            else:
                try:
                    question = input("BirdAgent > ").strip()
                except EOFError:
                    return status
                if not question:
                    return status
            budget = max(256, (llm.context_limit or 8192) // 3)
            kept, note, _ = history.window(conversation, budget, lang=detect_lang(question),
                                           msg_cap_tokens=min(3168, budget // 2))
            if note:
                kept.insert(0, {"role": "user", "content": note})
            completed.clear()
            # A user can refer to a collision-safe export on a later turn. Only expose basenames
            # they mentioned, never the output directory or the names of other files on disk.
            aliases = {saved: name for name, saved in renamed.items() if saved in question
                       and not (workspace / saved).exists() and not (workspace / OUT_DIR / saved).exists()}
            hint = ("\n\nSaved name to session filename for tools: " + json.dumps(aliases, ensure_ascii=False)
                    if aliases else "")
            try:
                run = agent.run(question + attachment + hint, history=kept, attached=bool(attachment), request_text=question)
            except (Exception, KeyboardInterrupt):
                if completed:
                    print("Turn interrupted. Saving completed files only.", file=sys.stderr)
                    for relative in sorted(completed):
                        print(_deliver(workspace, relative, args.output_dir))
                raise
            for relative in run.files:
                target = _deliver(workspace, relative, args.output_dir)
                print(target)
                name = Path(relative).name
                if target.name != name:
                    renamed[name] = target.name
                else:
                    renamed.pop(name, None)
            for draft in run.drafts:
                print(_clean(f"Draft · {', '.join(draft['to'])}\n{draft['subject']}\n{draft['body']}"))
            print(_clean(_saved_names(run.answer, renamed)))
            status = 0
            if run.stop_reason != "answer":
                print(f"Turn interrupted ({run.stop_reason}).", file=sys.stderr)
                status = 1
            elif deliveries.Batch(run.steps).evidence(run.files).failed or _failed_edits(run.steps):
                print("One or more Office operations failed.", file=sys.stderr)
                status = 1
            if args.command == "run":
                return status
            if run.stop_reason == "answer" or run.files or run.drafts:
                memo = history.memo(run.lang, [], [], run.files, run.drafts[-1] if run.drafts else None)
                conversation += [{"role": "user", "content": question},
                                 {"role": "assistant", "content": run.answer, "memo": memo}]


def _run(args) -> int:
    hf = args.provider == "hf"
    if hf and (args.base_url is not None or args.key_env not in (None, "HF_TOKEN")):
        raise CliError("The hf provider uses the fixed Hugging Face router and HF_TOKEN only.")
    address = args.base_url if args.base_url is not None else SERVERS[args.provider]
    if not address:
        raise CliError("Provide --base-url for your OpenAI-compatible chat server.")
    base = _endpoint(address)
    url = httpx.URL(base)
    local = url.host in LOCAL
    if args.local_only and not local:
        raise CliError("--local-only requires a loopback model server.")
    if args.command == "doctor" and args.check_tools and not local:
        raise CliError("The optional tool check runs on localhost only.")
    model, context = getattr(args, "model", None), 0
    if model is not None and (not model.isprintable() or not model.strip()):
        raise CliError("Provide a model identifier.")
    if hf and (model or args.command in ("run", "chat")) and not _hf_route(model):
        raise CliError("Select an explicit --model owner/repository:provider from bird-agent models --provider hf.")
    dry_run = getattr(args, "dry_run", False)
    files = _manifest(args.file) if getattr(args, "file", None) else []
    if args.command == "doctor" or dry_run:
        # A reverse proxy's path can contain confidential tenant information.
        route = "local" if local else "remote"
        print(f"Model server ({route}) · {url.scheme}://{url.netloc.decode('ascii')}")
    if dry_run:
        if model:
            _check_local_model(base, model)
        print("Tools ·", args.tools)
        if hf:
            print("A live run sends requests to Hugging Face and the selected provider. Charges may apply.")
        _preview(files, model, args.output_dir)
        return 0
    if hf:
        key = _credential(base, "HF_TOKEN") if args.command in ("run", "chat") else None
        routes = _hf_catalogue()
        if model and model not in routes:
            raise CliError("This route is unavailable. Check bird-agent models --provider hf.")
        if not model:
            print("\n".join(sorted(routes)))
            return 0
        info = routes[model]
        supports_tools = info.get("supports_tools") is True
        size = info.get("context_length")
        context = size if type(size) is int and size > 0 else 0
        if args.command == "doctor":
            print("Public catalogue only · no authentication or inference")
            print("Route ·", model)
            print("Tools ·", "advertised" if supports_tools else "not confirmed")
            print("Context ·", context or "unknown")
            return 0
        if args.tools != "none" and not supports_tools:
            raise CliError("The selected provider does not advertise tools. Choose another route or use --text-only.")
        limit = info.get("max_completion_tokens")
        if type(limit) is int and limit > 0 and args.max_tokens > limit:
            raise CliError("Reduce --max-tokens to the selected provider's advertised completion limit.")
        if context and (args.context or 0) > context:
            raise CliError("Reduce --context to the selected provider's advertised context length.")
    else:
        key = _credential(base, args.key_env)
        if args.command == "doctor":
            print("Authentication · bearer key" if key else "Authentication · none")
    if not hf and (not model or args.command == "doctor"):
        with httpx.Client(trust_env=False, follow_redirects=False,
                          headers={"Authorization": f"Bearer {key}"} if key else {}) as client:
            available = _models(client, base)
            if args.command == "models":
                print("\n".join(available))
                return 0
            if args.command == "doctor":
                print("Available models:", ", ".join(available))
            if model and model not in available:
                raise CliError("The requested model is unavailable. Check --model.")
            if not model and len(available) != 1:
                if args.command == "doctor" and not args.check_tools:
                    return 0
                raise CliError("Several models available. Select one with --model.")
            model = model or next(iter(available))
            context = available[model]
            if args.command == "doctor":
                _check_local_model(base, model)
                if args.check_tools:
                    _check_tools(client, base, model)
                return 0
    _check_local_model(base, model)
    llm = _ChatClient(base, model, key, args.context or context, hf=hf)
    with llm.http, tempfile.TemporaryDirectory(prefix="bird-agent-") as directory:
        return _session(args, llm, Path(directory).resolve(), files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bird-agent", description="BirdAgent for an OpenAI-compatible chat server.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, description in (
        ("models", "List served model identifiers, one per line"),
        ("doctor", "Check the model catalogue without inference by default"),
        ("run", "Run one request with optional local files"),
        ("chat", "Start a conversation in memory"),
    ):
        p = sub.add_parser(name, help=description)
        p.add_argument("--provider", choices=SERVERS, default="vllm",
                       help="vllm (8000), ollama (11434), openai (--base-url) or hf (HF_TOKEN for inference)")
        p.add_argument("--base-url", help="Override the local default with a local server or trusted HTTPS endpoint")
        p.add_argument("--local-only", action="store_true", help="Refuse non-loopback model servers before connecting")
        p.add_argument("--key-env", metavar="NAME", help="Use a key from this environment variable for this request")
        if name == "models":
            continue
        p.add_argument("--model", help="Exact model identifier. For hf, specify owner/repository:provider")
        if name == "doctor":
            p.add_argument("--check-tools", action="store_true", help="Request a single synthetic tool call on localhost")
        else:
            p.add_argument("--file", type=Path, action="append", default=[], help="Attach a local file (repeatable)")
            p.add_argument("--dry-run", action="store_true",
                           help="Preview the server and file metadata offline without sending anything")
            p.add_argument("--output-dir", type=Path, default=Path("bird_out"))
            tools = p.add_mutually_exclusive_group()
            tools.add_argument("--text-only", dest="tools", action="store_const", const="none", help="Do not offer tools")
            tools.add_argument("--tools", choices=TOOLS, help="Local tool set (default: none for hf, office otherwise)")
            p.add_argument("--context", type=int, help="Model context window in tokens")
            p.add_argument("--max-tokens", type=int, default=1024, help="Output budget per generation")
            if name == "run":
                p.add_argument("message", nargs="?", help="Question or - for stdin (optional with --dry-run)")
    args = parser.parse_args(argv)
    if args.command in ("run", "chat"):
        if args.command == "run" and not args.dry_run and args.message is None:
            parser.error("Provide a question or - to read standard input.")
        if args.max_tokens <= 0 or (args.context is not None and args.context <= 0):
            parser.error("Token budgets must be positive.")
        args.tools = args.tools or ("none" if args.provider == "hf" else "office")
        if args.file and args.tools == "none":
            parser.error("Attachments require --tools read or --tools office.")
    try:
        return _run(args)
    except KeyboardInterrupt:
        return 130
    except CliError as exc:
        print(exc, file=sys.stderr)
    except EndpointError as exc:
        if args.provider == "hf":
            print(f"Hugging Face request failed ({exc.kind}). Check HF_TOKEN, credits and direct HTTPS access.",
                  file=sys.stderr)
        else:
            print(f"Model request failed ({exc.kind}). Check bird-agent doctor or try --text-only.", file=sys.stderr)
    except httpx.HTTPStatusError as exc:
        print(f"Model server returned HTTP {exc.response.status_code}. Check the model, key and API.", file=sys.stderr)
    except (httpx.HTTPError, ValueError):
        print("Check the server URL, its response and the API key.", file=sys.stderr)
    except OSError:
        print("Check permissions and available space for attachments and generated files.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
