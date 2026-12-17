"""Private computation for a hosted chat that requires isolation, including Studio.

The account's Office machine can serve several conversations. Each conversation has a
different server-keyed directory. The project workspace keeps its own route and policy.
"""

import secrets
import threading
from dataclasses import replace

from birds.envs import route
from birds.harness import runner
from birds.harness.config import RunnerLease
from birds.workshop import store
from birds.workshop.workspace import WorkspaceError

from . import account_vm, atelier_turn, project_runner

MAX_OPENS = 3  # attempts to open the account's machine in one segment while it is only « still starting »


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
    tried = 0  # attempts to open the machine in this segment
    target = None  # only a machine that answered is kept
    why = ""  # the reason of the last failed attempt
    suspect = False  # a call on the leased machine got no answer
    rechecked = False  # the one re-ensure of a machine that died mid-turn was spent
    beating = set()

    def open_machine():
        """One bounded attempt: the machine that answered, or None with ``why`` set. Read-only for the account: the
        claim exists after the first attempt, so a later one creates nothing new."""
        nonlocal why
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
                if suspect:
                    manager.doubt(owner, selected)  # ask the machine again before it is handed out
                machine = project_runner._target(manager, owner, selected, ctx, facts=facts, policy=policy)
                ctx.check()
                if ctx.seconds_left() < 30:
                    facts["reason"] = "budget"
                elif machine and not closed.is_set():
                    if selected not in beating:
                        beating.add(selected)
                        stack.enter_context(manager.heartbeat(owner, selected))
                    why = ""
                    project_runner.report(ctx, "private", "ready",
                                          packages=facts["packages"], web_mode="off")
                    return machine
        except WorkspaceError as exc:
            facts["reason"] = exc.message if exc.message in ("cap", "fleet") else (
                "starting" if exc.message == "timeout" else "unavailable")
        except (OSError, TimeoutError, ValueError, store.StoreError):
            pass
        ctx.check()
        why = facts.get("reason", "unavailable")
        project_runner.report(ctx, "private", "unavailable", reason=why)
        return None

    def acquire():
        nonlocal tried, target, suspect, rechecked
        with lock:
            ctx.check()
            if closed.is_set():
                return None
            if target is not None and suspect:
                # The previous call got no answer. Check this machine once, and prepare its replacement once if it
                # is gone; the failed command itself is never replayed.
                if not atelier_turn.runner_issue(runner.health(target)):
                    suspect = False  # it answers: only that reply was lost
                    return target
                if rechecked:
                    target, suspect = None, False
                    project_runner.report(ctx, "private", "unavailable", reason="health")
                    return None
                rechecked = True
                target = open_machine()
                suspect = False
                return target
            if target is not None:
                return target
            # A machine that was only still starting is asked again by a later tool call (bounded); any other
            # refusal (account limit, provider, time left) stands for the segment.
            if tried and (why != "starting" or tried >= MAX_OPENS):
                return None
            tried += 1
            target = open_machine()
            return target

    def doubt():
        nonlocal suspect
        suspect = True

    lease = RunnerLease(session, acquire, runner_kind="private", doubt=doubt)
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
