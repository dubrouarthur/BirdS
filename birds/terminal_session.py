"""One interactive process, one offline Docker workspace. No saved credentials or transcripts."""
from __future__ import annotations

import getpass
import re
import subprocess
import sys
import time
import warnings

import httpx

from birds import standalone


def interactive():
    return sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty()


def prepare():
    """Only offer to pull a known missing image, never on a silent/noninteractive start."""
    from birds import terminal

    try:
        terminal._docker("info", "--format", "{{.ServerVersion}}")
    except FileNotFoundError:
        return terminal._failure("Install Docker Desktop or Docker Engine. Try 'bird demo' offline.")
    except (OSError, subprocess.SubprocessError):
        return terminal._failure("Start Docker, then run 'bird setup' again.")
    try:
        terminal._docker("image", "inspect", "--format", "{{.Id}}", terminal.IMAGE)
    except subprocess.CalledProcessError:
        if not interactive():
            return terminal._failure(f"Run 'docker pull {terminal.IMAGE}' or open 'bird setup' in a terminal.")
        if input(f"Download {terminal.IMAGE} from Docker Hub? [y/N] ").strip().lower() not in ("y", "yes", "o", "oui"):
            return terminal._failure("No download. Run 'bird setup' when ready.")
        print("Preparing the sandbox image…", flush=True)
        try:
            subprocess.run(["docker", "pull", terminal.IMAGE], check=True, timeout=300,
                           stdin=subprocess.DEVNULL, capture_output=True)
            terminal._docker("image", "inspect", "--format", "{{.Id}}", terminal.IMAGE)
        except (OSError, subprocess.SubprocessError):
            return terminal._failure(f"Image unavailable. Check 'docker pull {terminal.IMAGE}'.")
    except (OSError, subprocess.SubprocessError):
        return terminal._failure("Could not inspect the image. Check 'docker info'.")
    return 0


def key():
    """Do not put a prompted key into the process environment or command line."""
    from birds import terminal

    if terminal._ready():
        return standalone._resolve_auth(standalone.HF_ROUTER, isolated=False)[1]
    if not interactive():
        raise ValueError
    print("Use a Hugging Face token with Inference Providers access.\n"
          "https://huggingface.co/settings/tokens  ·  This session only.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        token = getpass.getpass("HF token (hidden, Enter cancels) › ").strip()
    if token and not re.fullmatch(r"[!-~]+", token):
        raise ValueError
    return token


def _remember(text):
    if len(text) > 2500:
        return text[:1250] + "\n[Earlier message shortened]\n" + text[-1250:]
    return text


def _next(folder, token, plain):
    from birds import terminal
    from birds.terminal_welcome import _sensitive

    print("\nSame sandbox  ·  /diff  ·  /help  ·  Enter to finish")
    while True:
        try:
            line = input(terminal._accent("› ", plain)).strip()
        except EOFError:
            return ""
        if line in ("", "/quit", "/exit"):
            return ""
        if line in ("/diff", "/diff --patch"):
            if folder:
                terminal._diff([folder.name] + (["--patch"] if line.endswith("--patch") else []))
            else:
                print("There were no files in the latest export.")
        elif line == "/help":
            print("Type a follow-up to continue with the same files. Inference may incur charges.\n"
                  "/diff          Compare the latest export with this folder\n"
                  "/diff --patch  Inspect changes locally\n"
                  "/quit          End the session and remove the sandbox\n"
                  "Start a new session to change the model or attach other files.")
        elif line.startswith("/"):
            print("Unknown command. See /help.")
        elif token in line or _sensitive(line):
            print("Remove possible keys before sending a task.")
        else:
            return line


def run(worker, task, model, token, plain, *, chat, started):
    """Keep approved files in the worker across turns. Export after each explicit request."""
    from birds import terminal
    from birds.harness.guard import ToolError

    prefix = ["docker", "exec", "-i", worker]
    state = {"worker": tuple(prefix), "model": model, "history": []}
    with httpx.Client(headers={"Authorization": "Bearer " + token}, trust_env=False, follow_redirects=False) as http:
        def transport(payload, timeout):
            return standalone._post_completion(http, standalone.HF_ROUTER + "/chat/completions", payload, timeout)

        while True:
            # Leave time for an export before the worker's fixed 30-minute lifetime.
            remaining = int(started + 1750 - time.monotonic())
            if remaining < 30:
                return terminal._failure("Sandbox expired. Start a new session with the files you exported.")
            print(terminal._accent("Bird", plain) + "  Working…", file=sys.stderr, flush=True)
            try:
                result = standalone.session(task, model=model, effort="default", transport=transport,
                                            prefix=prefix, seconds=min(1200, remaining), verbose=sys.stderr.isatty(),
                                            conversation=state if chat else None)
            except ToolError:
                return terminal._failure("Sandbox unavailable. Check 'bird doctor --sandbox'.")
            text = terminal._clean(result["answer"], token)
            print(text)
            code = int(result["stop"] != "answer" or bool(result["outstanding"]))
            if code:
                print("Task incomplete. Review any exported files.", file=sys.stderr)
            try:
                folder = terminal._save(terminal._docker("exec", worker, "python3", "-IB", "-c", terminal._COLLECT))
            except (OSError, ValueError, TypeError, AttributeError, RecursionError, subprocess.SubprocessError):
                return terminal._failure("Export incomplete. Check free space, folder permissions and Docker.")
            if not chat:
                return code
            state["history"].extend([{"role": "user", "content": _remember(task)},
                                     {"role": "assistant", "content": _remember(text or "Incomplete.")}])
            state["history"] = state["history"][-8:]
            task = _next(folder, token, plain)
            if not task:
                return code
