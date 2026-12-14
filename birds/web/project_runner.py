"""Route a project's tools independently of the model that writes the code.

Only the HTTP handler creates this capability, once per authenticated segment.
No inference key, relay token, machine URL or VM credential goes into a signed checkpoint.
"""
from __future__ import annotations

import copy
from dataclasses import replace

from birds.envs import model, route
from birds.harness import runner
from birds.workshop import store
from birds.workshop.lifecycle import serving
from birds.workshop.workspace import WorkspaceError, manager_connect

from . import atelier_turn


def report(ctx, kind, state, *, fallback=False):
    if callable(getattr(ctx, "emit", None)):
        ctx.emit({"type": "workspace", "kind": kind, "state": state, **({"fallback": True} if fallback else {})})


def bind(request, settings, grant, key, stack):
    """Reuse the VM manager's authorisation. Never substitute its native inference profile."""
    from .studio import identity

    authorised = None
    if grant and atelier_turn.project_tools_supported(request, key, grant.uid):
        authorised = atelier_turn.bind(request, settings, grant=grant)
    owner = "user:" + grant.uid if authorised else ""
    admin = bool(authorised and (identity.current(request).email or "").lower() in settings.admin_emails)

    def select(ctx, cfg, projects, token, state, extra):
        ctx.check()
        previous = state.get("workspace_kind")
        attempted = bool(extra.get("atelier_fallback"))
        dedicated = previous == "private" or bool(grant and grant.required)
        reported = False
        if authorised and previous != "shared" and store.account_id(owner) and projects.owner(token) == owner:
            default = model.select(project=True, signed_in=True, atelier=True)
            env = (model.from_meta(projects.meta(token).get("env"), default)
                   if route.allowed("BIRD_ENVIRONMENTS", owner=admin) else model.BUILTINS[default])
            if env.kind == "dedicated":
                attempted = True
                project = atelier_turn.project_key(settings.signing_secret, token)
                report(ctx, "private", "preparing")
                try:
                    manager = authorised.manager()
                    target = _target(manager, owner, project, ctx)
                except (WorkspaceError, OSError, TimeoutError, ValueError):
                    target = None
                ctx.check()
                if target is not None:
                    stack.enter_context(manager.heartbeat(owner, project))
                    state["workspace_kind"] = "private"
                    report(ctx, "private", "ready")
                    atelier_turn._trace("project_tools", "ready", "private")
                    return replace(cfg, runner_url=target.runner_url, runner_token=target.runner_token)
                report(ctx, "private", "unavailable")
                reported = True
                atelier_turn._trace("project_tools", "unavailable" if dedicated else "fallback", "unavailable")
        if dedicated:
            # Never migrate active processes or replay an uncertain command on a different runner.
            # The Git tree can still be edited and recovered. Tests are unavailable for this segment.
            if not reported:
                report(ctx, "private", "unavailable")
            state["workspace_kind"] = "private"
            return replace(cfg, runner_url=None, runner_token=None)
        state["workspace_kind"] = "shared"
        if runner.configured(cfg):
            health = runner.health(cfg)
            ctx.check()
            if health is None and ctx.seconds_left() > 45:
                # Retry only the read-only readiness probe. Never repeat a command to test availability.
                health = runner.health(cfg)
                ctx.check()
            ready = serving(health)
            report(ctx, "shared", "ready" if ready else "unavailable", fallback=attempted and ready)
            if not ready:
                return replace(cfg, runner_url=None, runner_token=None)
        else:
            report(ctx, "shared", "unavailable")
        return cfg

    return select


def _target(manager, owner, project, ctx):
    """At most one replacement before execution. Leave time to write and checkpoint the project."""
    if manager is None or ctx.seconds_left() < 45:
        return None
    for attempt in range(2):
        wait = min(getattr(manager, "wait_s", 60), max(0, ctx.seconds_left() - 45))
        target = manager_connect(manager, owner, project, wait_s=wait)()
        ctx.check()
        health = runner.health(target)
        if not atelier_turn.runner_issue(health):
            return target
        if health is not None or attempt or ctx.seconds_left() < 50:
            break
        manager.doubt(owner, project)
    return None


def for_loop(agent, ctx, projects, token, state, extra):
    """Use one pinned address for shell, file sync, background tasks, Chromium and final checks."""
    select = getattr(ctx, "project_runner", None)
    if select is None:
        return agent
    routed = copy.copy(agent)
    routed.cfg = select(ctx, agent.cfg, projects, token, state, extra)
    return routed
