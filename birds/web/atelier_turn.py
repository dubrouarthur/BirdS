"""One private, bounded Qwen Code invocation for a Bird project. Only the server constructs this capability."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from types import SimpleNamespace

from birds import workshop
from birds.engine import extras, modes, session, skills, voice
from birds.envs import route
from birds.harness import guard, runner
from birds.harness.agent import Run, Step
from birds.workshop import engine, relay, relay_gate, store
from birds.workshop.workspace import Workspace, manager_connect

ORIGIN = "https://www.askbird.io"
ENVIRONMENT = "7c63619a-f7e4-4c9e-8883-63dd4fafd923"


def manager_for(settings):
    manager = workshop.build(settings)
    if manager is not None:
        manager.runner_env = {**manager.runner_env, "RUNNER_BIRD_RELAY": "1"}
    return manager


def bind(request, settings):
    from .studio import identity

    if not engine.enabled(owner=True) or not route.allowed("BIRD_ATELIER", owner=True):
        return None
    ident = identity.current(request)
    admin = bool(ident.email and ident.email.lower() in settings.admin_emails)
    if not ident.user_id or not engine.enabled(owner=admin) or not route.allowed("BIRD_ATELIER", owner=admin):
        return None
    if os.getenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT") != ENVIRONMENT:
        return None
    owner = f"user:{ident.user_id}"
    state = request.app.state

    def execute(**kw):
        return drive(settings=settings, owner=owner, state=state, **kw)

    return execute


def attempt(agent, request, ctx, extra, prompt, history, lang, tainted):
    from . import canvas_web, canvas_work, codegit_web

    execute = getattr(request, "atelier_turn", None)
    if not execute or tainted or canvas_work.asks_runs(request, agent.cfg) or getattr(request, "studio", None):
        return None
    result = execute(agent=agent, request=request, ctx=ctx, projects=codegit_web.STORE,
                     token=extra["token"], prompt=prompt, history=history, lang=lang)
    if result is None:
        return None
    run, commits = result
    receipt = getattr(ctx, "atelier_receipt", None)
    if receipt is not None:
        receipt.end(commits[-1] if commits else None, extra.get("aid"), extra.get("version") or None,
                    bool(run.report.get("engine_failure")))
    if extra.get("new") and not extra.get("base") and not commits:
        # Keep the actual reason (save failure, timeout, etc). A Qwen invocation
        # never ran the classic loop's second attempt.
        if run.report.get("engine_failure") is None:
            run.answer = ("No file was saved in the project." if lang == "en" else
                          "Aucun fichier n’a été enregistré dans le projet.")
        run.chips = [canvas_web.retry_chip(extra["words"], lang)]
        return run
    # Never replay an already started task through the conventional loop.
    loop = SimpleNamespace(agent=agent, extra={**extra, "reasked": True, "page": False},
                           project={"base": extra["base"], "made": commits})
    return canvas_work.finish(run, loop, ctx, lang)


def drive(*, settings, owner, state, agent, request, ctx, projects, token, prompt, history, lang):
    """Only fall back before launch. A new jail per turn avoids stale uploads and concurrent writers
    sharing a token file. Git plus the recent conversation are the continuation across VM replacements."""
    secret = settings.signing_secret
    turn_id = secrets.token_hex(16)
    commits = []
    mcp_id = None
    active = None
    started = False
    run = Run(lang=lang, stop_reason="answer")
    try:
        if not store.account_id(owner) or projects.owner(token) != owner or ctx.seconds_left() < 100:
            return None
        gateway = state.engine_relay()
        db = state.engine["store"]
        if not gateway or not gateway.health()["upstream"] or db is None:
            return None
        manager = manager_for(settings)
        if manager is None:
            return None
        project = hmac.new(secret, ("code-project:" + token).encode(), hashlib.sha256).hexdigest()[:24]
        ws = Workspace(manager_connect(manager, owner, project), store=projects, token=token, state={},
                       session=route.session_for(secret, owner, project + turn_id), on_commit=commits.append, lang=lang)
        target = ws.target()
        health = runner.health(target) or {}
        if not (health.get("ready") and health.get("network") == "isolated" and health.get("sessions") == "separated"
                and health.get("background") and health.get("bird_relay") == relay_gate.VERSION and engine.available(ws)):
            return None
        budget = modes.budget("atelier")
        seconds = min(int(ctx.seconds_left()) - 40, budget.seconds)
        if seconds < 60 or ctx.cancel.is_set():
            return None
        allowed = set(agent._allowed()) & {"calculator", "get_statistics", "lookup_entity"}
        refs = extras.refs(getattr(request, "connectors", None))
        mcp_token, record = session.open_session(
            db, secret, owner=session.owner_key(secret, owner[5:]), cid=project, turn=turn_id, mode="atelier",
            machine=relay.machine_key(target.machine), lang=lang, request=prompt, tools=sorted(allowed),
            model="bird-35b-fast", web="off", engine_tools=engine.MACHINE_TOOLS, extras=refs,
            budget=modes.Budget(budget.generations, budget.calls, seconds))
        mcp_id = record["tid"]
        auth = engine.turn_token(gateway, secret=secret, account=owner, machine_address=target.machine,
                                 turn=turn_id, budget_s=seconds)
        active = engine.EngineTurn(ws, relay_url=engine.relay_base(ORIGIN), token=auth, state={}, turn_id=turn_id,
                                   budget_s=seconds, max_turns=budget.generations, max_tools=budget.calls, lang=lang,
                                   web=False, counters=gateway.counters,
                                   mcp={"url": ORIGIN + "/api/engine/mcp", "token": mcp_token, "more": bool(refs)})
        system = voice.compose("atelier", lang, tools=engine.MACHINE_TOOLS, web="off-admin")
        system += (f"\nBudget: {seconds}s, {budget.generations} turns, {budget.calls} tool calls. "
                   "Inspect the current files before editing. Keep the requested goal and acceptance checks in "
                   "your plan. Test the changed behavior. Never weaken a test to pass. Report unfinished work.")
        offered = (*engine.MACHINE_TOOLS, *sorted(allowed))
        names = voice.resolve(offered, "atelier", True)
        guides = {name: skills.render(name, lang, names) for name in skills.for_turn("atelier", offered)}
        if "bird-code-project" in guides:
            system += "\n" + guides["bird-code-project"].split("---\n")[-1]
        with manager.heartbeat(owner, project):
            receipt = getattr(ctx, "atelier_receipt", None)
            if receipt is not None:
                receipt.begin(token, lang)
            next_stop_check = time.monotonic() + 6
            started = True
            active.start(prompt, history=history, system_prompt=system, voice_settings=voice.settings(), skills=guides)
            end = min(ctx.deadline - 25, time.monotonic() + seconds)
            while not active.done:
                if receipt is not None and time.monotonic() >= next_stop_check:
                    if receipt.stopped():
                        ctx.cancel.set()
                    next_stop_check = time.monotonic() + 6
                if ctx.cancel.is_set() or time.monotonic() >= end:
                    active.cancel(timed_out=not ctx.cancel.is_set())
                    break
                for event in active.poll(wait_s=2):
                    if event["type"] != "step":
                        continue
                    # Tool stdout, arguments and file contents may contain project secrets.
                    label = guard.redact(event["summary"].replace(auth, "***").replace(mcp_token, "***"))[:200]
                    ctx.emit({**event, "arguments": {}, "summary": label, "preview": "", "info": {"engine": True}})
                    if event["status"] != "running":
                        run.steps.append(Step(len(run.steps), event["tool"], {}, result=label,
                                              seconds=event["seconds"], error=event.get("code")))
            result = active.finish(label="Bird Atelier")
        if not result.ok:
            run.report["engine_failure"] = result.reason
        answer = guard.redact(result.answer.replace(auth, "***").replace(mcp_token, "***"))
        run.answer = voice.scrub(answer, lang, prompt)[0]
        if result.saved and (result.saved.skipped or result.saved.conflicts):
            run.answer += "\n" + result.saved.note(lang)
        if result.usage:
            run.usage = [{"prompt_tokens": result.usage.get("prompt", 0),
                          "completion_tokens": result.usage.get("completion", 0)}]
    except Exception:  # noqa: BLE001 - never expose machine or model diagnostics
        if not started:
            return None
        run.report["engine_failure"] = "unavailable"
        run.answer = engine.failure("unavailable", lang)
    finally:
        if active is not None:
            if not active.done:
                active.cancel()
            active._revoke()
        if mcp_id:
            try:
                session.revoke(db, mcp_id)
            except Exception:  # noqa: BLE001 - the session also has a short expiry
                pass
    return run, commits
