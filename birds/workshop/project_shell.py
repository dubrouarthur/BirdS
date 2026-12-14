"""Use the authenticated project's public settings only inside its private runner."""
from __future__ import annotations

import shlex

from birds.canvas import gitrepo
from birds.workshop import project_env


def current(projects, token, owner):
    """Re-read settings on every launch, including a retry. Never trust a project file or continuation."""
    if not owner:
        return project_env.Runtime()
    meta = projects.meta(token)
    if not isinstance(meta, dict) or not owner.startswith("user:") or (meta.get("owner") or projects.owner(token)) != owner:
        raise gitrepo.GitError("forbidden")
    try:
        return project_env.runtime(meta)
    except ValueError:
        raise gitrepo.GitError("project_environment", "Review the project's command settings.") from None


def command(runtime, original: str) -> str:
    """After sync, inside the remote shell. Keep the original in task history and audit receipts."""
    values = dict(runtime.variables)
    if runtime.ports:
        values["PORT"] = str(runtime.ports[0])
    if not values:
        return original
    assignments = " ".join(shlex.quote(f"{k}={v}") for k, v in values.items())
    return f"export {assignments} && {original}"


def hint(runtime) -> str:
    """Only public variable names and requested local ports should be in the model's instructions."""
    lines = []
    if runtime.variables:
        lines.append("Project environment variables available to commands: " + ", ".join(runtime.variables) + ".")
    if runtime.ports:
        lines.append("Local preview ports on 127.0.0.1: " + ", ".join(map(str, runtime.ports))
                     + ". Bind the dev server to 127.0.0.1 on $PORT (the first port). No public URL.")
    return " ".join(lines)
