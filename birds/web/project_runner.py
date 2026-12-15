"""Route a project's tools independently of the model that writes the code.

Only the HTTP handler creates this capability, once per authenticated segment.
No inference key, relay token, machine URL or VM credential goes into a signed checkpoint.
"""
from __future__ import annotations

import copy
import hmac
from dataclasses import replace

from birds.envs import model, public_web, route
from birds.harness import runner
from birds.workshop import store
from birds.workshop.lifecycle import serving
from birds.workshop.policy import packages_match, project_policy
from birds.workshop.workspace import WorkspaceError, manager_connect

from . import atelier_turn


def report(ctx, kind, state, *, fallback=False, reason="", packages=False, web_mode="off"):
    if callable(getattr(ctx, "emit", None)):
        event = {"type": "workspace", "kind": kind, "state": state}
        if fallback:
            event["fallback"] = True
        if reason in ("cap", "fleet", "starting", "health", "budget", "unavailable"):
            event["reason"] = reason
        if kind == "private" and state == "ready":
            event["packages"] = packages is True
            event["web_mode"] = web_mode if web_mode in ("ask", "auto", "hosts") else "off"
        ctx.emit(event)


def bind(request, settings, grant, key, stack, *, chat=None):
    """Reuse the VM manager's authorisation. Never substitute its native inference profile."""
    from .studio import identity

    authorised = None
    if grant and atelier_turn.project_tools_supported(request, key, grant.uid):
        authorised = atelier_turn.bind(request, settings, grant=grant)
    owner = "user:" + grant.uid if authorised else ""
    admin = bool(authorised and (identity.current(request).email or "").lower() in settings.admin_emails)

    def select(ctx, cfg, projects, token, state, extra):
        ctx.project_web = None  # never carry a previous project's Web permission to another machine
        ctx.project_environment = None
        ctx.check()
        previous = state.get("workspace_kind")
        reason = state.get("workspace_reason") or extra.get("atelier_fallback") or ""
        attempted = bool(reason)
        meta = projects.meta(token) if projects is not None else {}
        machine_policy = project_policy(meta)
        dedicated = previous == "private" or bool(grant and grant.required) or not machine_policy.packages
        reported = False
        # A continuation is bound to the VM where its processes were started.
        compatible = previous != "private" or state.get("workspace_packages", True) is machine_policy.packages
        if (authorised and compatible and previous != "shared" and projects is not None and store.account_id(owner)
                and projects.owner(token) == owner):
            default = model.select(project=True, signed_in=True, atelier=True)
            env = (model.from_meta((meta or {}).get("env"), default)
                   if route.allowed("BIRD_ENVIRONMENTS", owner=admin) else model.BUILTINS[default])
            if env.kind == "dedicated":
                attempted = True
                project = atelier_turn.project_key(settings.signing_secret, token, packages=machine_policy.packages)
                report(ctx, "private", "preparing")
                facts = {}
                try:
                    manager = authorised.manager()
                    target = _target(manager, owner, project, ctx, facts=facts, policy=machine_policy)
                except WorkspaceError as exc:
                    facts["reason"] = exc.message if exc.message in ("cap", "fleet") else (
                        "starting" if exc.message == "timeout" else "unavailable")
                    target = None
                except (OSError, TimeoutError, ValueError):
                    target = None
                ctx.check()
                if target is not None:
                    stack.enter_context(manager.heartbeat(owner, project))
                    # A replacement can have the same hostname. Bind live handles to the
                    # actual VM without saving its address or credentials in the checkpoint.
                    machine = f"project-runner-v1:{project}\0{target.runner_url}\0{target.runner_token}"
                    binding = hmac.digest(settings.signing_secret, machine.encode(), "sha256").hex()
                    if state.get("workspace_binding") != binding:
                        state.pop("session", None)
                        state.pop("bg", None)
                    state["workspace_binding"] = binding
                    state["workspace_kind"] = "private"
                    state["workspace_packages"] = machine_policy.packages
                    ctx.project_environment = (token, owner)
                    state.pop("workspace_reason", None)
                    policy = public_web.load(projects.meta(token) or None)
                    if chat is not None:
                        ctx.project_web = (chat, policy, token, owner)
                    report(ctx, "private", "ready", packages=facts["packages"], web_mode=policy.mode)
                    atelier_turn._trace("project_tools", "ready", "private")
                    return replace(cfg, runner_url=target.runner_url, runner_token=target.runner_token,
                                   runner_kind="private")
                reason = facts.get("reason", "unavailable")
                state["workspace_reason"] = reason
                report(ctx, "private", "unavailable", reason=reason)
                reported = True
                atelier_turn._trace("project_tools", "unavailable" if dedicated else "fallback", reason)
        if dedicated:
            # Never migrate active processes or replay an uncertain command on a different runner.
            # The Git tree can still be edited and recovered. Tests are unavailable for this segment.
            if not reported:
                report(ctx, "private", "unavailable")
            # A newly mandatory VM cannot adopt an existing shared session, even
            # on the *next* resume. Keep its original binding until this turn ends.
            if previous != "shared":
                state["workspace_kind"] = "private"
                state.setdefault("workspace_packages", machine_policy.packages)
            return replace(cfg, runner_url=None, runner_token=None, runner_kind=None)
        if runner.configured(cfg):
            health = runner.health(cfg)
            ctx.check()
            if health is None and ctx.seconds_left() > 45:
                # Retry only the read-only readiness probe. Never repeat a command to test availability.
                health = runner.health(cfg)
                ctx.check()
            ready = serving(health)
            report(ctx, "shared", "ready" if ready else "unavailable", fallback=attempted and ready, reason=reason)
            if not ready:
                return replace(cfg, runner_url=None, runner_token=None, runner_kind=None)
            # No workspace was opened on a failed fallback. A fresh segment
            # must be allowed to try the project's own VM again in that case.
            state["workspace_kind"] = "shared"
            return replace(cfg, runner_kind="shared")
        else:
            report(ctx, "shared", "unavailable")
        return cfg

    return select


def _target(manager, owner, project, ctx, *, facts=None, policy=None):
    """At most one replacement before execution. Leave time to write and checkpoint the project."""
    if facts is None:
        facts = {}
    if manager is None or ctx.seconds_left() < 45:
        facts["reason"] = "budget" if manager is not None else "unavailable"
        return None
    for attempt in range(2):
        wait = min(getattr(manager, "wait_s", 60), max(0, ctx.seconds_left() - 45))
        target = manager_connect(manager, owner, project, policy, wait_s=wait)()
        ctx.check()
        health = runner.health(target)
        if not atelier_turn.runner_issue(health) and packages_match(policy, health):
            packages = health.get("packages")
            facts["packages"] = isinstance(packages, list) and all(name in packages for name in ("npm", "pypi"))
            return target
        if health is not None or attempt or ctx.seconds_left() < 50:
            break
        manager.doubt(owner, project)
    facts["reason"] = "health"
    return None


def for_loop(agent, ctx, projects, token, state, extra):
    """Use one pinned address for shell, file sync, background tasks, Chromium and final checks."""
    select = getattr(ctx, "project_runner", None)
    if select is None:
        return agent
    routed = copy.copy(agent)
    routed.cfg = select(ctx, agent.cfg, projects, token, state, extra)
    return routed
