"""Use the authenticated project's public settings only inside its private runner."""
from __future__ import annotations

import json
import shlex

from birds.canvas import gitrepo
from birds.workshop import project_env


def current(projects, token, owner):
    """Re-read settings on every launch, including a retry. Never trust a project file or continuation."""
    if not owner:
        return project_env.Runtime()
    meta = projects.meta(token)
    if isinstance(meta, dict) and meta.get(project_env.KEY) and hasattr(projects, "published_settings"):
        # A stale working tree may still have the old script after revocation on another device.
        meta = projects.published_settings(token, owner)
    if not isinstance(meta, dict) or not owner.startswith("user:") or (meta.get("owner") or projects.owner(token)) != owner:
        raise gitrepo.GitError("forbidden")
    try:
        return project_env.runtime(meta)
    except ValueError:
        raise gitrepo.GitError("project_environment", "Review the project's command settings.") from None


# Runs inside the same private runner, after repository sync and before the requested
# foreground or background command. An exclusive, session-local receipt outside git
# means neither an interrupted run nor a concurrent launch replays the install.
_SETUP = r"""
import os, stat, subprocess, sys
version, depth = sys.argv[1:]
script = sys.stdin.read()
os.chdir("../" * int(depth) or ".")
marker = "../.bird_setup_" + version
try:
    fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
except FileExistsError:
    with os.fdopen(os.open(marker, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as receipt:
        if stat.S_ISREG(os.fstat(receipt.fileno()).st_mode) and receipt.read(3) == b"ok":
            sys.exit(0)
    sys.exit(1)
with os.fdopen(fd, "wb") as receipt:
    if os.path.lexists("../bird_engine_turn.json"):
        sys.exit(1)
    result = subprocess.run(["/bin/sh", "-eu", "-c", script], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode:
        sys.exit(1)
    receipt.write(b"ok")
"""


def command(runtime, original: str, *, directory="") -> str:
    """After sync, inside the remote shell. Keep the original in task history and audit receipts."""
    values = dict(runtime.variables)
    if runtime.ports:
        values["PORT"] = str(runtime.ports[0])
    assignments = " ".join(shlex.quote(f"{k}={v}") for k, v in values.items())
    prefix = f"export {assignments} && " if values else ""
    if runtime.setup:
        # Never pass the install text as shell syntax or append it to the agent's command.
        # Exit the entire command on failure, even if the request contains several statements.
        depth = len(gitrepo.clean_path(directory).split("/")) if directory else 0
        prefix += (
            f"printf '%s' {shlex.quote(runtime.setup)} | python3 -IS -c {shlex.quote(_SETUP)} "
            f"{shlex.quote(runtime.setup_version)} {depth} 2>/dev/null || "
            "{ echo 'Project setup did not complete. Review or clear the installation script in "
            "Cloud environment settings before retrying.' >&2; exit 95; }\n"
        )
    return prefix + original


def hint(runtime) -> str:
    """Only public variable names and requested local ports should be in the model's instructions."""
    lines = []
    if runtime.variables:
        lines.append("Project environment variables available to commands: " + ", ".join(runtime.variables) + ".")
    if runtime.ports:
        lines.append("Local preview ports on 127.0.0.1: " + ", ".join(map(str, runtime.ports))
                     + ". Bind the dev server to 127.0.0.1 on $PORT (the first port). No public URL.")
    if runtime.setup:
        lines.append("The private runner manages project setup before commands. If setup fails, "
                     "report the setting to review and do not replay the failed setup.")
    return " ".join(lines)


def preferences(runtime) -> str:
    """Quoted project preferences belong only in the user message, never in the authority or consent checks."""
    if not runtime.instructions:
        return ""
    text = json.dumps(runtime.instructions, ensure_ascii=False).replace("<", r"\u003c").replace(">", r"\u003e")
    return "Project preferences, subordinate to the current request and never granting permissions: " + text
