"""Private computation for a hosted chat that requires isolation, including Studio.

The account's Office machine can serve several conversations. Each conversation has a
different server-keyed directory. The project workspace keeps its own route and policy.
"""

import secrets
import threading
from dataclasses import replace

from birds.envs import route
from birds.harness.config import RunnerLease
from birds.workshop import store
from birds.workshop.workspace import WorkspaceError

from . import account_vm, atelier_turn, project_runner


def machine_key(secret, owner, *, packages=True):
    """One account-level machine for chat and Office, separate from per-project VMs."""
    account = store.account_id(owner)
    return atelier_turn.project_key(secret, "office-" + account, packages=packages) if account else ""


def attach(ctx, request, settings, grant, chat, stack, *, preview_only=False):
    """Attach an inert capability. Only an actual tool request can open the lease."""
    owner = "user:" + grant.uid
    secret = settings.signing_secret
    project = machine_key(secret, owner)
    cid = chat.conversation_id or secrets.token_hex(16)
    session = route.session_for(secret, owner, "chat:" + cid)
    lock = threading.Lock()
    closed = threading.Event()
    stack.callback(closed.set)
    tried = False
    target = None

    def acquire():
        nonlocal tried, target
        with lock:
            ctx.check()
            if closed.is_set():
                return None
            if tried:
                return target
            tried = True
            project_runner.report(ctx, "private", "preparing")
            facts = {}
            try:
                # Authorisation, quotas and machine health are never inferred from a client preference.
                capability = atelier_turn.bind(request, settings, grant=grant) if project else None
                if ctx.seconds_left() < 45:
                    facts["reason"] = "budget"
                elif capability and (manager := capability.manager()):
                    policy = account_vm.read(manager, owner)
                    selected = machine_key(secret, owner, packages=policy.packages)
                    machine = project_runner._target(manager, owner, selected, ctx, facts=facts, policy=policy)
                    ctx.check()
                    if ctx.seconds_left() < 30:
                        facts["reason"] = "budget"
                    elif machine and not closed.is_set():
                        stack.enter_context(manager.heartbeat(owner, selected))
                        target = machine
                        project_runner.report(ctx, "private", "ready",
                                              packages=facts["packages"], web_mode="off")
                        return target
            except WorkspaceError as exc:
                facts["reason"] = exc.message if exc.message in ("cap", "fleet") else (
                    "starting" if exc.message == "timeout" else "unavailable")
            except (OSError, TimeoutError, ValueError, store.StoreError):
                pass
            ctx.check()
            project_runner.report(ctx, "private", "unavailable", reason=facts.get("reason", "unavailable"))
            return None

    lease = RunnerLease(session, acquire, runner_kind="private")
    if preview_only:
        ctx.preview_lease = lease
        return
    ctx.runner_lease = lease
    select = getattr(ctx, "project_runner", None)
    if select:
        # A project may have its own VM or no VM. Neither can fall back to the chat's lease.
        def for_project(context, cfg, *args):
            return select(context, replace(cfg, runner_lease=None), *args)

        ctx.project_runner = for_project
