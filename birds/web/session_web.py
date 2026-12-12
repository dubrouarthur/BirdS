"""The Session panel's server side: one stateless snapshot route (env-DECISION.md § 5.2, § 5.3).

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
from pydantic import BaseModel, Field

from birds.canvas.gitrepo import GitError
from birds.envs import model, route, snapshot

SWITCH = "BIRD_SESSION_PANEL"


def mode() -> str:
    """What ``/api/health`` tells the page: "0", "owner" or "1"."""
    return route.switch(SWITCH)


class StateBody(BaseModel):
    project: str | None = Field(default=None, max_length=80)
    lang: str = Field(default="fr", max_length=8)
    have: dict[str, str] | None = None


def register(app: FastAPI, settings, *, guard_request, check_access, store=None, client_ip=None, admin_emails=(),
             workspaces=None, health=None) -> None:  # fmt: skip
    """``store``: the code projects' store (``app.state.code_projects`` when None). ``health``: the reader of a
    runner's ``/healthz`` (tests). ``workspaces``: the Atelier registry, when provided by the caller."""
    secret = settings.signing_secret
    owners = {str(e).lower() for e in admin_emails or getattr(settings, "admin_emails", ()) or ()}

    def identity_of(request: Request):
        from .studio import identity

        return identity.current(request)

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

    def project_key(token: str) -> str:
        return hmac.new(secret, ("code-project:" + token).encode(), hashlib.sha256).hexdigest()[:24]

    def not_found() -> HTTPException:
        return HTTPException(404, {"code": "not_found", "message": "not found"})

    @app.post("/api/session/state")
    def session_state(body: StateBody, request: Request) -> dict:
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
        atelier = route.allowed("BIRD_ATELIER", owner=is_owner)
        default = model.select(project=repo is not None, signed_in=bool(ident.user_id), atelier=atelier)
        env = model.from_meta((meta or {}).get("env"), default) if route.allowed("BIRD_ENVIRONMENTS", owner=is_owner) \
            else model.BUILTINS[default]  # fmt: skip
        registry = workspaces if atelier else None
        if registry is None and atelier and repo and env.kind == "dedicated" and ident.user_id:
            from birds.workshop.lifecycle import Registry

            from . import atelier_turn

            if atelier_turn.bind(request, settings):
                manager = atelier_turn.manager_for(settings)
                if manager:
                    registry = Registry(manager)  # peek only, no VM creation or renewal on a panel read
        target = route.runner_for(settings, env, owner=who(request),
                                  project_key=project_key(body.project) if body.project else "",
                                  workspaces=registry)  # fmt: skip
        facts = snapshot.runner_facts(target, health=health)
        changes, ahead, project = None, None, None
        if repo is not None:
            try:
                changes, ahead = snapshot.changes_block(meta or {}, repo)
                project = snapshot.project_of(meta or {}, repo, repo.ref(), ahead)
            except GitError:
                changes = None
        blocks = {
            "environment": snapshot.environment_block(env, target, facts, lang=lang, mode="local" if local else "online",
                                                      project=project),  # fmt: skip
            "changes": changes,
        }
        return snapshot.build(blocks, have=body.have)
