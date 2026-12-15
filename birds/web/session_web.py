"""The Session panel's snapshot and private per-project public Web setting.

``POST /api/session/state`` answers what the server alone knows about the work of a conversation: the environment
that serves it (its policy, and the runner's own statement read from ``/healthz``) and, for a code project, its
versions and what is not published. Same origin, behind the access code and the app's limiter; the project's
capability travels in the body, never in a URL; a project of a signed-in person opens for that person only (the
rule of ``codegit_web``). The page holds the rest (context, connectors, outputs, tasks of the conversation):
``static/session-panel-data.js``.

Switch: ``BIRD_SESSION_PANEL`` = ``0`` (404, no chip) / ``owner`` (the owner's accounts) / ``1`` (default).
"""

from __future__ import annotations

import hashlib
import hmac

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from birds.canvas.gitrepo import GitError
from birds.envs import model, public_web, route, snapshot
from birds.workshop.policy import PROJECT_PACKAGES, project_policy

SWITCH = "BIRD_SESSION_PANEL"


class _PanelRegistry:
    """One read per snapshot. A dormant or starting VM is not a failed execution."""

    def __init__(self, manager):
        self.manager = manager
        self.issue = ""

    def target(self, owner, project_key):
        machine = self.manager.peek(owner, project_key)
        if machine.ready:
            return machine.url, machine.token
        # Provider details, identifiers and free-form errors stay on the server.
        state = getattr(machine, "state", "")
        reason = getattr(machine, "reason", "")
        if reason in ("cap", "fleet"):
            self.issue = reason
        elif state in ("preparing", "queued") or reason == "timeout":
            self.issue = "starting"
        elif state in ("none", "stored") and not reason:
            self.issue = "idle"
        else:
            self.issue = "not_ready"
        return None


def mode() -> str:
    """What ``/api/health`` tells the page: "0", "owner" or "1"."""
    return route.switch(SWITCH)


class StateBody(BaseModel):
    project: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=64)
    lang: str = Field(default="fr", max_length=8)
    have: dict[str, str] | None = None


class AccountVMBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    packages: StrictBool | None = None
    previous: StrictBool | None = None


class PublicWebBody(BaseModel):
    project: str = Field(max_length=80)
    mode: str | None = None
    hosts: list = Field(default_factory=list)
    packages: StrictBool | None = None


class EnvironmentBody(PublicWebBody):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    revision: str | None = Field(default=None, max_length=64)
    variables: dict | None = Field(default=None, repr=False)
    secrets: dict | None = Field(default=None, repr=False)
    ports: list | None = None
    setup: str | None = Field(default=None, repr=False)
    instructions: str | None = Field(default=None, repr=False)


def register(app: FastAPI, settings, *, guard_request, check_access, store=None, client_ip=None, admin_emails=(),
             workspaces=None, health=None) -> None:  # fmt: skip
    """``store``: the code projects' store (``app.state.code_projects`` when None). ``health``: the reader of a
    runner's ``/healthz`` (tests). ``workspaces``: the Atelier registry, when provided by the caller."""
    secret = settings.signing_secret
    owners = {str(e).lower() for e in admin_emails or getattr(settings, "admin_emails", ()) or ()}

    def identity_of(request: Request):
        from .studio import identity

        ident = identity.current(request)
        expected = request.headers.get("x-bird-workspace")
        if expected is not None:
            tag = hashlib.sha256(("bird-owner|" + (ident.email or "").strip().lower()).encode()).hexdigest()[:16]
            if not ident.user_id or expected != tag:
                raise HTTPException(412, {"code": "account_changed"})
        return ident

    def who(request: Request) -> str:
        """The owner key of ``codegit_web.register`` (``who``), derived the same way: a project made by a signed-in
        person opens for that person only (tests/test_session_panel_web.py holds the two together)."""
        from . import quota as quota_mod

        ident = identity_of(request)
        if ident.user_id:
            return f"user:{ident.user_id}"
        ip = client_ip(request) if client_ip else (request.client.host if request.client else "")
        return "anon:" + hmac.new(secret, ("code-owner:" + quota_mod.network(ip or "")).encode(),
                                  hashlib.sha256).hexdigest()[:16]  # fmt: skip

    def not_found() -> HTTPException:
        return HTTPException(404, {"code": "not_found", "message": "not found"})

    def private_workspace(request, ident, is_owner, grant=None):
        from . import atelier_turn, workspace_access

        if (not ident.user_id or getattr(app.state, "bird_local", None) is not None
                or not route.allowed(SWITCH, owner=is_owner) or not atelier_turn.allowed(admin=is_owner)):
            return None
        grant = grant or workspace_access.for_panel(request, ident.user_id)
        return atelier_turn.bind(request, settings, grant=grant)

    def can_manage_network(capability, st, token, ident, env):
        return (capability is not None and env.kind == "dedicated"
                and st.owner(token) == "user:" + ident.user_id)

    def execution_issue(request, selected, uid):
        """Check the selected route without probing or waking a model."""
        from birds.harness import models

        from . import atelier_turn

        if request.headers.get("x-bird-mode", "server").strip().lower() != "server":
            return "model"
        # Providers run inference elsewhere. A missing provider grant can never
        # be replaced by a relay, even if it has a matching profile name.
        if selected in models.EXTERNAL_KEYS or (selected or "").startswith("ext-"):
            return "" if atelier_turn.project_tools_supported(request, selected, uid) else "model"
        if selected in ("bird-35b", "bird-35b-fast"):
            if atelier_turn.project_tools_supported(request, selected, uid):
                return ""
            offer = getattr(app.state, "monthly_offer", None)
            if callable(offer) and offer(request) is not None:
                return "model"
        relay, _, issue = atelier_turn.services(app.state)
        if issue:
            return issue
        hosted = getattr(app.state, "hosted", None)
        profile = getattr(app.state, "engine_profile", None) or relay.cfg.profile
        if selected is None and hosted is None:  # standalone panel with a single relay
            selected = profile
        if (not selected or selected != profile or selected != relay.cfg.profile
                or profile in models.EXTERNAL_KEYS or profile.startswith("ext-")):
            return "model"
        if hosted is not None and (not hosted.on(selected) or hosted.backend(selected) is None):
            return "model"
        return ""

    @app.post("/api/session/environment")
    def environment(body: EnvironmentBody, request: Request) -> dict:
        """Read or patch all project controls together. No credential is read back into the browser."""
        from contextlib import nullcontext

        from birds.workshop import project_env

        from . import project_http

        guard_request(request)
        check_access(request)
        ident = identity_of(request)
        is_owner = bool(ident.email and str(ident.email).lower() in owners)
        st = store if store is not None else getattr(app.state, "code_projects", None)
        if not st or not (capability := private_workspace(request, ident, is_owner)):
            raise not_found()
        try:
            editing = bool(body.model_fields_set - {"project", "revision"})
            # Read the acknowledged version while a worker holds the project's write lock.
            # Never merge a concurrent change over a revocation.
            snapshot = not editing and hasattr(st, "published_settings")
            with nullcontext() if snapshot else getattr(st, "recovery_lock", st.lock)(body.project):
                if snapshot:
                    meta = st.published_settings(body.project, who(request))
                else:
                    st.open(body.project)
                    meta = st.meta(body.project)
                env = (model.from_meta(meta.get("env"), "atelier") if route.allowed("BIRD_ENVIRONMENTS", owner=is_owner)
                       else model.BUILTINS["atelier"])
                if not can_manage_network(capability, st, body.project, ident, env):
                    raise not_found()
                before = project_http.view(meta, secret)
                if not editing:
                    return before
                if body.revision != before["revision"]:
                    raise HTTPException(409, {"code": "conflict"})
                updated = dict(meta)
                if body.mode is not None or body.hosts:
                    if not public_web.enabled():
                        raise not_found()
                    try:
                        policy = public_web.validate(body.mode, body.hosts)
                    except (TypeError, ValueError):
                        raise HTTPException(400, {"code": "invalid_web_policy"}) from None
                    updated[public_web.KEY] = {"mode": policy.mode, "hosts": list(policy.hosts)}
                if body.packages is not None:
                    updated[PROJECT_PACKAGES] = body.packages
                if body.model_fields_set & {"ports", "variables", "setup", "instructions"}:
                    updated[project_env.KEY] = project_env.updated(
                        meta, body.variables, body.ports, setup=body.setup, instructions=body.instructions)
                if body.secrets is not None:
                    updated[project_http.KEY] = project_http.changes(meta, body.secrets, body.project, who(request))
                result = project_http.view(updated, secret)
                if updated != meta:
                    st.write_meta(body.project, updated)
                return result
        except GitError as exc:
            if exc.code in ("store_error", "conflict", "quota", "too_large"):
                raise HTTPException(409 if exc.code == "conflict" else 503, {"code": exc.code}) from None
            raise not_found() from None
        except ValueError as exc:
            known = {"invalid_ports", "invalid_secret", "invalid_variable", "secret_storage",
                     "invalid_setup", "invalid_instructions"}
            code = str(exc) if str(exc) in known else "invalid_setting"
            raise HTTPException(400, {"code": code}) from None

    @app.post("/api/session/cloud")
    def cloud(body: AccountVMBody, request: Request) -> dict:
        from birds.workshop.store import StoreError

        from . import account_vm

        guard_request(request)
        check_access(request)
        ident = identity_of(request)
        admin = bool(ident.email and str(ident.email).lower() in owners)
        if not ident.user_id or not route.allowed(SWITCH, owner=admin):
            raise not_found()
        access = private_workspace(request, ident, admin)
        editing = bool(body.model_fields_set)
        if not access or not access.required:
            if editing:
                raise not_found()
            return {"private_chat": False, "projects": bool(access)}
        manager = access.manager()
        if getattr(manager, "store", None) is None:
            raise HTTPException(503, {"code": "unavailable"})
        owner = who(request)
        try:
            packages = account_vm.read(manager, owner).packages
            if editing:
                if body.previous is None or body.packages is None:
                    raise HTTPException(400, {"code": "invalid_setting"})
                if body.previous != packages:
                    raise HTTPException(409, {"code": "conflict"})
                if body.packages != packages:
                    account_vm.save(manager, owner, body.packages)
                    packages = body.packages
            return {"private_chat": True, "projects": True, "packages": packages}
        except (StoreError, ValueError) as exc:
            code = getattr(exc, "code", "")
            if code == "conflict":
                raise HTTPException(409, {"code": code}) from None
            raise HTTPException(503, {"code": "unavailable"}) from None

    @app.post("/api/session/public-web")
    def set_public_web(body: PublicWebBody, request: Request) -> dict:
        # A person's explicit setting only. The project tree, model, tools and chat body cannot write it.
        guard_request(request)
        check_access(request)
        ident = identity_of(request)
        is_owner = bool(ident.email and str(ident.email).lower() in owners)
        st = store if store is not None else getattr(app.state, "code_projects", None)
        if not st or not (capability := private_workspace(request, ident, is_owner)):
            raise not_found()
        if body.mode is not None and not public_web.enabled():
            raise not_found()
        try:
            if body.mode is None and (body.hosts or body.packages is None):
                raise ValueError("no setting")
            policy = public_web.validate(body.mode, body.hosts) if body.mode is not None else None
        except ValueError:
            raise HTTPException(400, {"code": "invalid_web_policy"}) from None
        try:
            with getattr(st, "recovery_lock", st.lock)(body.project):
                st.open(body.project)
                meta = st.meta(body.project)
                env = model.from_meta(meta.get("env"), "atelier") if route.allowed("BIRD_ENVIRONMENTS", owner=is_owner) \
                    else model.BUILTINS["atelier"]
                if not can_manage_network(capability, st, body.project, ident, env):
                    raise not_found()
                updated = dict(meta)
                if policy is not None:
                    updated[public_web.KEY] = {"mode": policy.mode, "hosts": list(policy.hosts)}
                if body.packages is not None:
                    updated[PROJECT_PACKAGES] = body.packages
                st.write_meta(body.project, updated)
        except GitError as e:
            if e.code in ("store_error", "conflict", "quota"):
                raise HTTPException(409 if e.code == "conflict" else 503, {"code": e.code}) from None
            raise not_found() from None
        result = {"package_access": project_policy(updated).packages}
        if public_web.enabled():
            result["public_web"] = public_web.load(updated).public()
        return result

    @app.post("/api/session/state")
    def session_state(body: StateBody, request: Request) -> dict:
        from . import atelier_turn, chat_runner, workspace_access

        guard_request(request)
        check_access(request)
        ident = identity_of(request)
        is_owner = bool(ident.email and str(ident.email).lower() in owners)
        if not route.allowed(SWITCH, owner=is_owner):
            raise not_found()
        lang = "en" if str(body.lang).lower().startswith("en") else "fr"
        local = getattr(app.state, "bird_local", None) is not None
        st = store if store is not None else getattr(app.state, "code_projects", None)
        meta, repo = None, None
        if body.project:
            if st is None:
                raise not_found()
            try:
                repo = st.open(body.project)
            except GitError as e:
                if e.code == "store_error":
                    raise HTTPException(503, {"code": "store_error", "message": "the store did not answer"}) from None
                raise not_found() from None
            if not st.allowed(body.project, who(request)):  # another person's project: as if it did not exist
                raise not_found()
            meta = st.meta(body.project)
        # A link can open an anonymous or legacy project. Only a matching account owns a private VM.
        owns_project = repo is not None and ident.user_id and st.owner(body.project) == f"user:{ident.user_id}"
        # Single-file canvases and ordinary chat have no Git token. Only a required plan routes
        # all their tools privately. An optional preview lease is reported by its live event.
        hosted_chat = repo is None and request.headers.get("x-bird-mode", "server").strip().lower() == "server"
        grant = None
        if ident.user_id and not local and (owns_project or hosted_chat):
            grant = workspace_access.for_panel(request, ident.user_id)
        required = bool(grant and grant.required)
        private_chat = required and hosted_chat
        capability = None
        if grant and (owns_project or hosted_chat):
            capability = private_workspace(request, ident, is_owner, grant)
        # Keep the isolation requirement even when the fleet is off and no capability is issued.
        atelier = capability is not None or required
        default = "atelier" if private_chat else model.select(
            project=repo is not None, signed_in=bool(ident.user_id), atelier=atelier)
        env = model.from_meta((meta or {}).get("env"), default) if route.allowed("BIRD_ENVIRONMENTS", owner=is_owner) \
            else model.BUILTINS[default]  # fmt: skip
        if env.kind == "dedicated" and not atelier:
            # A saved choice predating a downgrade cannot carry its network policy into Calcul.
            env = model.BUILTINS["calcul"]
        packages = private_chat or project_policy(meta).packages
        registry = workspaces if capability is not None else None
        manager = None
        if registry is None and capability is not None and env.kind == "dedicated":
            manager = capability.manager()
            if manager:
                registry = _PanelRegistry(manager)  # no VM creation or renewal on a panel read
        owner = who(request)
        if private_chat and manager:
            from birds.workshop.store import StoreError

            from . import account_vm

            try:
                packages = account_vm.read(manager, owner).packages
            except (StoreError, ValueError):
                raise HTTPException(503, {"code": "unavailable"}) from None
        key = chat_runner.machine_key(secret, owner, packages=packages) if private_chat else ""
        if body.project:
            key = atelier_turn.project_key(secret, body.project, packages=packages)
        target = route.runner_for(settings, env, owner=owner, project_key=key, workspaces=registry)
        issue = registry.issue if isinstance(registry, _PanelRegistry) else ""
        if target.fallback and env.kind == "dedicated" and (required or not packages or issue in ("idle", "starting")):
            # Isolation is mandatory, or private execution has not failed. Do not probe
            # or advertise Compute until there is evidence of an actual fallback.
            target = route.Target(env.id, None, None, asked=env.id)
        private = env.kind == "dedicated" and not target.fallback
        if body.project and env.kind == "shared" and (required or not packages):
            # A legacy shared choice conflicts with the current isolation gate
            # in project_runner. Don't probe Compute or silently widen the policy.
            facts = {"state": "unavailable", "tools": [], "issue": "policy"}
        else:
            facts = snapshot.runner_facts(target, health=health,
                                          atelier_check=atelier_turn.runner_issue if private else None)
        if private and (not target.configured or (not packages and not facts.get("packages_closed"))):
            facts = {**facts, "state": "unavailable", "tools": []}
            facts.setdefault("issue", issue or "not_ready")
        if private and repo is not None and facts["state"] == "ready":
            # Recheck the selected route even on a cached runner snapshot.
            try:
                issue = "model" if local else execution_issue(request, body.model, ident.user_id)
            except Exception:  # noqa: BLE001 - keep project history available when configuration is faulty
                issue = "unavailable"
            if issue:
                facts = {**facts, "state": "unavailable", "tools": [], "issue": issue}
        changes, ahead, project = None, None, None
        if repo is not None:
            try:
                changes, ahead = snapshot.changes_block(meta or {}, repo)
                project = snapshot.project_of(meta or {}, repo, repo.ref(), ahead)
            except GitError:
                changes = None
        blocks = {
            "environment": snapshot.environment_block(env, target, facts, lang=lang, mode="local" if local else "online",
                                                      project=project, private_chat=private_chat),  # fmt: skip
            "changes": changes,
        }
        # A deployment may shorten the idle timeout. Only show it for the machine actually serving the project.
        if private and manager and isinstance(getattr(manager, "idle_min", None), int):
            blocks["environment"]["limits"]["idle_min"] = manager.idle_min
            blocks["environment"]["etag"] = snapshot.etag(blocks["environment"])
        if hosted_chat and capability is not None and st is not None:
            # Settings belong only to an owned project. The account-level chat/Office
            # lease has no editable policy. Recheck ownership and plan at every write.
            blocks["environment"]["can_configure_project"] = True
            blocks["environment"]["etag"] = snapshot.etag(blocks["environment"])
        if body.project and can_manage_network(capability, st, body.project, ident, env):
            blocks["environment"]["package_access"] = packages
            if public_web.enabled():
                blocks["environment"]["public_web"] = public_web.load(meta).public()
            blocks["environment"]["etag"] = snapshot.etag(blocks["environment"])
        return snapshot.build(blocks, have=body.have)
