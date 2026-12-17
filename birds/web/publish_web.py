"""« Publier » an app of the code canvas (docs/PUBLISH.md): the routes behind the one button and its dialog.

The contract is the GitHub one (``codegit_web.py``): ``prepare`` answers the card « Ce qui sera publié » with a
confirmation signed for ten minutes over exactly what it shows (project, version, files, address, Vercel team,
warnings to tick); ``run`` re-reads the project and refuses on any difference (409 ``confirm_stale``) or a missing
tick (409 ``ack_required``). ``run`` then streams its real steps (files sent, build, verification) and Bird says
« En ligne » only after its own server fetched the public page.

Rules this module holds:

- **Dormant by default.** Without ``BIRD_VERCEL_CLIENT_ID`` and ``BIRD_VERCEL_CLIENT_SECRET`` every route answers
  404 and nothing else in Bird changes.
- **A Bird account.** The connection is one sealed record in the account's connector store (never a browser copy,
  never an MCP connector of the chat: ``chat_store.PUBLISH_IDS``).
- **The model never publishes.** No tool reaches these routes: they want a same-origin request of the signed-in
  person and, for every write, a confirmation this server signed for that person's click.
- **Nothing secret on a public page.** A file that looks like a key blocks the publication (no tick box).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets as pysecrets
import threading
import time
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from birds.canvas import gitrepo
from birds.canvas.gitrepo import GitError

from . import codegit_account, publish_data_web, tokens
from . import codegit_github as gh
from . import publish_data as pdata
from . import publish_git as pg
from . import publish_vercel as pv
from .studio import seal

_LOG = logging.getLogger("birds.publish")
CONFIRM_TTL = 600
MAX_VERSIONS = 30
HELD = ("live", "unverified", "pending")  # Bird has a project at Vercel for this app (pending: created, not online yet)
ABOUT_BYTES = 3000  # the connector record's « about » column is capped (4000 bytes): the list stays under it
MAX_APPS = 40  # the « Créé par Bird » list kept beside the connection
COOKIE = "bird_vc_oauth"
OAUTH_PATH = "/api/publish/vercel/oauth"
_PROJECT = r"^cp_[0-9a-f]{32}$"
_SHA = re.compile(r"^[0-9a-f]{40}$")

MESSAGES = {
    "publish_off": {"fr": "La publication n'est pas activée sur ce Bird.", "en": "Publishing is not set up on this Bird."},
    "account_required": {"fr": "Créez un compte Bird pour publier : vos accès y sont gardés chiffrés.",
                         "en": "Create a Bird account to publish: your access is kept encrypted there."},
    "vercel_required": {"fr": "Connectez Vercel pour mettre l'app en ligne.", "en": "Connect Vercel to put the app online."},
    "vercel_lost": {"fr": "La connexion a expiré.", "en": "The connection has expired."},
    "vercel_scope": {"fr": "Bird n'a pas le droit de créer un projet dans cet espace Vercel. Autorisez « Tous les projets ».",
                     "en": "Bird is not allowed to create a project in this Vercel team. Allow “All projects”."},
    "vercel_forbidden": {"fr": "Vercel a refusé cette action dans cet espace. Rien n'a été modifié. Réessayez ; si le refus continue, reconnectez Vercel dans Réglages › Connecteurs.",
                         "en": "Vercel refused this action in this team. Nothing was changed. Try again; if it keeps being refused, reconnect Vercel in Settings › Connectors."},
    "vercel_name_taken": {"fr": "Cette adresse est déjà utilisée. Essayez {hint}.",
                          "en": "This address is already in use. Try {hint}."},
    "vercel_rate": {"fr": "L'hébergeur demande d'attendre un peu avant de réessayer.",
                    "en": "The host asks to wait a little before trying again."},
    "vercel_plan": {"fr": "Votre offre chez l'hébergeur ne permet pas cette publication.",
                    "en": "Your plan at the host does not allow this publication."},
    "vercel_upload": {"fr": "L'hébergeur a refusé l'envoi. La version précédente reste en ligne.",
                      "en": "The host refused the upload. The previous version stays live."},
    "vercel_refused": {"fr": "L'hébergeur a refusé l'envoi. La version précédente reste en ligne.",
                       "en": "The host refused the upload. The previous version stays live."},
    "vercel_build": {"fr": "L'hébergeur n'a pas pu mettre cette version en ligne. La version précédente reste en ligne.",
                     "en": "The host could not put this version online. The previous version stays live."},
    "vercel_slow": {"fr": "L'hébergeur met plus de temps que prévu. Réessayez dans un instant.",
                    "en": "The host is taking longer than expected. Try again in a moment."},
    "vercel_unreachable": {"fr": "L'hébergeur ne répond pas. Rien n'a été modifié.",
                           "en": "The host is not responding. Nothing was changed."},
    "vercel_egress": {"fr": "Cette adresse n'est pas autorisée.", "en": "This address is not allowed."},
    "vercel_not_found": {"fr": "Ce projet n'existe plus chez l'hébergeur. Publiez à nouveau pour le recréer.",
                         "en": "This project no longer exists at the host. Publish again to recreate it."},
    "verify_failed": {"fr": "L'app est en ligne mais ne répond pas comme prévu.",
                      "en": "The app is live but does not respond as expected."},
    "verify_protected": {"fr": "L'adresse demande une connexion à l'hébergeur : vos visiteurs ne la verraient pas. "
                               "Désactivez la protection des déploiements du projet chez Vercel.",
                         "en": "The address asks to sign in at the host: your visitors would not see it. Turn off "
                               "the project's deployment protection at Vercel."},
    "secret_found": {"fr": "Un fichier semble contenir une clé. Publier la rendrait lisible par tous : retirez-la pour publier.",
                     "en": "A file seems to contain a key. Publishing would make it readable by anyone: remove it to publish."},
    "no_index": {"fr": "Cette app n'a pas de page d'accueil (index.html) : il n'y a rien à mettre en ligne.",
                 "en": "This app has no home page (index.html): there is nothing to put online."},
    "too_large": {"fr": "Cette app dépasse la taille qu'une publication accepte.",
                  "en": "This app is larger than a publication accepts."},
    "bad_name": {"fr": "Utilisez des lettres minuscules, des chiffres et des tirets.",
                 "en": "Use lower-case letters, digits and hyphens."},
    "limit_apps": {"fr": "Vous avez atteint le nombre d'apps en ligne de votre compte. Retirez-en une pour publier celle-ci.",
                   "en": "You reached your account's number of live apps. Take one offline to publish this one."},
    "confirm_invalid": {"fr": "Cette carte a expiré.", "en": "This card has expired."},
    "confirm_stale": {"fr": "Le projet a changé depuis cette carte.", "en": "The project changed since this card."},
    "ack_required": {"fr": "Cochez les avertissements d'abord.", "en": "Tick the warnings first."},
    "not_published": {"fr": "Cette app n'est pas en ligne.", "en": "This app is not online."},
    "bad_version": {"fr": "Cette version n'a jamais été publiée.", "en": "This version was never published."},
    "store": {"fr": "Vos connexions sont momentanément indisponibles.", "en": "Your connections are temporarily unavailable."},
    "not_found": {"fr": "Ce projet est introuvable.", "en": "This project was not found."},
    "rate_limited": {"fr": "Trop de demandes. Réessayez dans un instant.", "en": "Too many requests. Try again in a moment."},
    "confirm_required": {"fr": "Confirmez d'abord.", "en": "Confirm first."},
    "other_connection": {"fr": "Cette app a été publiée avec une autre connexion Vercel. Reconnectez ce compte Vercel pour la retirer du web, ou retirez-la depuis Vercel.",
                         "en": "This app was published with another Vercel connection. Reconnect that Vercel account to take it offline, or remove it from Vercel."},
    "vercel_gone": {"fr": "Le projet de cette app n'existe plus chez l'hébergeur. Rien n'a été publié : préparez une nouvelle publication.",
                    "en": "This app's project no longer exists at the hosting service. Nothing was published: prepare a new publication."},
    "vercel_alias": {"fr": "L'hébergeur n'a pas pu attribuer l'adresse. La version précédente reste en ligne.",
                     "en": "The hosting service could not assign the address. The previous version stays online."},
    "vercel_settings": {"fr": "L'hébergeur a refusé de servir ces fichiers tels quels (dossier public/ ou package.json). Rien n'a été publié.",
                        "en": "The hosting service refused to serve these files as they are (a public/ folder or a package.json). Nothing was published."},
    "busy": {"fr": "Une publication est déjà en cours pour cette app.", "en": "A publication is already running for this app."},
    # the route through the person's repository (publish_git.py): each one says what happened and what did not
    "git_diverged": {"fr": "Le dépôt {repo} contient des commits que Bird ne connaît pas : rien n'y est envoyé, l'app est mise en ligne par envoi direct.",
                     "en": "The repository {repo} has commits Bird does not know: nothing is sent there, the app goes online by direct upload."},
    "git_branch": {"fr": "Bird n'a pas trouvé la branche {branch} de {repo} : rien n'y est envoyé, l'app est mise en ligne par envoi direct.",
                   "en": "Bird did not find the branch {branch} of {repo}: nothing is sent there, the app goes online by direct upload."},
    "git_lost": {"fr": "La connexion GitHub est à refaire : rien n'est envoyé dans {repo}, l'app est mise en ligne par envoi direct.",
                 "en": "The GitHub connection must be made again: nothing is sent to {repo}, the app goes online by direct upload."},
    "git_unreachable": {"fr": "GitHub ne répond pas : rien n'est envoyé dans {repo}, l'app est mise en ligne par envoi direct.",
                        "en": "GitHub is not responding: nothing is sent to {repo}, the app goes online by direct upload."},
    "git_push": {"fr": "GitHub a refusé l'envoi dans {repo} : rien n'y a été modifié, l'app est mise en ligne par envoi direct.",
                 "en": "GitHub refused the push to {repo}: nothing was changed there, the app goes online by direct upload."},
    "git_unsure": {"fr": "GitHub n'a pas confirmé l'envoi dans {repo}, dont la branche a changé : vérifiez-la sur GitHub. L'app est mise en ligne par envoi direct.",
                   "en": "GitHub did not confirm the push to {repo}, whose branch changed: check it on GitHub. The app goes online by direct upload."},
    "git_moved": {"fr": "La version est enregistrée dans {repo}, mais Bird n'a pas pu vérifier que rien d'autre n'y est arrivé pendant l'envoi : l'app est mise en ligne par envoi direct.",
                  "en": "The version is saved to {repo}, but Bird could not check that nothing else arrived there during the push: the app goes online by direct upload."},
    "git_repo_secret": {"fr": "La version est enregistrée dans {repo}, qui contient déjà un fichier qui ressemble à une clé : l'app est mise en ligne par envoi direct, sans ce fichier.",
                        "en": "The version is saved to {repo}, which already holds a file that looks like a key: the app goes online by direct upload, without that file."},
    "git_legacy": {"fr": "Bird ne reconnaît pas le dernier commit de {repo} : rien n'y est envoyé d'ici, l'app est mise en ligne par envoi direct.",
                   "en": "Bird does not recognise the last commit of {repo}: nothing is sent there from here, the app goes online by direct upload."},
    "git_secret": {"fr": "Un fichier caché ressemble à une clé : rien n'est envoyé dans {repo}, l'app est mise en ligne par envoi direct.",
                   "en": "A hidden file looks like a key: nothing is sent to {repo}, the app goes online by direct upload."},
    "git_large": {"fr": "Cette version dépasse ce qu'un envoi vers GitHub accepte : rien n'est envoyé dans {repo}, l'app est mise en ligne par envoi direct.",
                  "en": "This version is larger than a push to GitHub accepts: nothing is sent to {repo}, the app goes online by direct upload."},
    "git_inexact": {"fr": "Cette version est enregistrée dans {repo}, qui ne la contient pas à l'identique ou contient trop d'autres fichiers (un fichier binaire, un dépôt que Bird n'a pas créé…) : l'app est mise en ligne par envoi direct.",
                    "en": "This version is saved to {repo}, which does not hold it exactly or holds too many other files (a binary file, a repository Bird did not create…): the app goes online by direct upload."},
    "git_vercel": {"fr": "Vercel n'a pas pu mettre l'app en ligne depuis le dépôt {repo} : la version y est enregistrée et l'app est mise en ligne par envoi direct. Si l'application GitHub de Vercel n'a pas accès à ce dépôt, autorisez-la, puis publiez à nouveau.",
                   "en": "Vercel could not put the app online from the repository {repo}: the version is saved there and the app goes online by direct upload. If Vercel's GitHub app has no access to this repository, allow it, then publish again."},
    "git_refused": {"fr": "Vercel a refusé de mettre l'app en ligne depuis le dépôt {repo} : la version y est enregistrée et l'app est mise en ligne par envoi direct.",
                    "en": "Vercel refused to put the app online from the repository {repo}: the version is saved there and the app goes online by direct upload."},
}
MESSAGES.update(publish_data_web.MESSAGES)  # the data step's own sentences (Supabase)


def lang_of(v) -> str:
    return "en" if v == "en" else "fr"


def msg(code: str, lang: str, **kw) -> str:
    text = (MESSAGES.get(code) or MESSAGES["vercel_refused"])[lang_of(lang)]
    return text.format(**kw) if kw else text


def steps_of(kind: str, data: bool = False) -> list[str]:
    """The steps the page shows for a route: the data first when the app keeps some, then the repository when the
    version goes there, no file upload when Vercel deploys from the repository."""
    return ((["data"] if data else []) + (["github"] if kind in ("git", "push") else []) + ["project"]
            + ([] if kind == "git" else ["upload"]) + ["deploy", "verify"])  # fmt: skip


def fail(status: int, code: str, lang: str = "fr", **extra) -> HTTPException:
    fmt = {k: v for k, v in extra.items() if k == "hint"}
    if code == "vercel_name_taken" and "hint" not in fmt:
        fmt["hint"] = "…"
    return HTTPException(status, {"code": code, "message": msg(code, lang, **fmt), **extra})


class Ref(BaseModel):
    project: str = Field(pattern=_PROJECT)
    lang: str = "fr"


class PrepareBody(Ref):
    name: str = Field(default="", max_length=60)  # the address wanted for a first publication
    head: str = Field(default="", max_length=40)  # « Revenir à cette version »: a head already published
    action: str = Field(default="publish", pattern=r"^(publish|unpublish)$")
    # « Enregistrer chaque version publiée dans … »: ticked (True) or not (False); None: the person's last choice for
    # this project (kept with the publication), ticked when there is none
    code: bool | None = None
    data: publish_data_web.DataTarget | None = None  # where the app's data goes (only read when it has a data plan)


class StatusBody(Ref):
    head: str = Field(default="", max_length=40)  # the version the dialog is about (« Revenir à cette version »)


class RunBody(PrepareBody):
    confirm: str = Field(max_length=4000)
    ack: list[str] = Field(default_factory=list, max_length=8)


class DisconnectBody(BaseModel):
    confirm: bool = False
    lang: str = "fr"


def enabled() -> bool:
    return pv.enabled()


def public_view(pub: dict | None) -> dict | None:
    """A project's publication for the page: the address, the state, the versions. No Vercel id."""
    if not isinstance(pub, dict) or not isinstance(pub.get("versions"), list):
        return None
    versions = [{"n": v.get("n"), "head": v.get("head"), "short": str(v.get("head") or "")[:7],
                 "subject": str(v.get("subject") or "")[:200], "at": v.get("at"), "files": v.get("files"),
                 "bytes": v.get("bytes"), "verified": bool(v.get("verified")),
                 "route": "git" if v.get("route") == "git" else "direct",
                 **({"commit": v["commit"][:7]} if isinstance(v.get("commit"), str) and _SHA.match(v["commit"]) else {}),
                 **({"of": v["of"]} if isinstance(v.get("of"), int) else {})}
                for v in pub["versions"] if isinstance(v, dict)]  # fmt: skip
    data = publish_data_web.view(pub.get("data"))
    if data is not None:
        # the project the app's data lives in stays known (line 2 offers it again); ``used``: the version online
        # reads it (a version without bird.data.json gets no bird.supabase.json)
        now = next((v for v in pub["versions"] if isinstance(v, dict) and v.get("n") == pub.get("current")), None)
        data["used"] = bool(now and now.get("data") is True)
    return {"url": pub.get("url") or None, "host": pub.get("host") or None, "name": pub.get("name") or "",
            "state": pub.get("state") or "offline", "current": pub.get("current"), "at": pub.get("at"),
            "head": pub.get("head"), "team": pub.get("team") or "", "versions": versions[::-1],
            "github": _code_view(pub.get("github")), "data": data, "code": pub.get("code") is not False}  # fmt: skip


def _code_view(g) -> dict | None:
    """Where the published version's code is: the repository, the branch, the commit and its page on github.com."""
    if not isinstance(g, dict) or not isinstance(g.get("repo"), str) or not pg._REPO.match(g["repo"]):
        return None
    commit = g["commit"] if isinstance(g.get("commit"), str) and _SHA.match(g["commit"]) else ""
    return {"repo": g["repo"], "branch": str(g.get("branch") or "")[:100], "commit": commit[:7],
            "url": f"https://github.com/{g['repo']}/commit/{commit}" if commit else f"https://github.com/{g['repo']}",
            "linked": g.get("linked") is True}  # fmt: skip


def behind(repo, pub: dict | None, limit: int = 50) -> int:
    """How many versions of the project are not online (0: up to date; ``limit``: at least that many)."""
    head = repo.ref()
    live = (pub or {}).get("head")
    if not head or not live or head == live:
        return 0
    n = 0
    for c in repo.log(limit=limit):
        if c.sha == live:
            return n
        n += 1
    return max(1, n)


def register(app: FastAPI, settings, *, guard_request, check_access, rate_allow, store, who, egress_cfg=None,
             http_factory=None, github_http=None) -> None:  # fmt: skip
    """``store``: the code projects (``codegit_web.register``'s). ``who(request)``: the owner of what a request
    makes. ``http_factory()``: a fresh httpx client (tests and the local demo: a fake Vercel). ``github_http()``:
    the same for GitHub's MCP server (tests and the demo: a fake GitHub)."""
    secret = settings.signing_secret
    running: set[str] = set()
    running_lock = threading.Lock()

    def reserve(token: str) -> bool:
        """One publication at a time per project (in this process), taken before any network call."""
        with running_lock:
            if token in running:
                return False
            running.add(token)
            return True

    def release(token: str) -> None:
        with running_lock:
            running.discard(token)

    def fingerprint(cred: dict) -> str:
        """Which Vercel installation: on the signed card and kept with the publication (never the id itself)."""
        return hashlib.sha256(cred["i"].encode()).hexdigest()[:16]

    if egress_cfg is None:
        from pathlib import Path

        from birds.harness import Config

        egress_cfg = Config(workspace=Path("."), audit_file=None, pin_dns=getattr(settings, "pin_dns", True))

    def http():
        import httpx

        made = http_factory() if http_factory else None  # tests and the local demo: a fake Vercel
        return made or httpx.Client(trust_env=False)

    def on(request: Request, lang: str = "fr") -> dict:
        """The settings, or 404: switched off, or (BIRD_PUBLISH_BETA_EMAILS) a person outside the beta: the same
        answer either way, so nothing tells an outsider the feature exists."""
        cfg = pv.settings()
        if cfg is None or not pv.open_to(request):
            raise fail(404, "publish_off", lang)
        return cfg

    def gate(request: Request, lang: str = "fr") -> dict:
        cfg = on(request, lang)
        guard_request(request)
        check_access(request)
        return cfg

    def member(request: Request, lang: str):
        me, account = codegit_account.current(request)
        if account is None:
            raise fail(401, "account_required", lang)
        return me, account

    def project_key(token: str) -> str:
        return hmac.new(secret, ("publish-project:" + token).encode(), hashlib.sha256).hexdigest()[:24]

    def opened(token: str, lang: str, request: Request):
        try:
            repo = store.open(token)
        except GitError:
            raise fail(404, "not_found", lang) from None
        if not store.allowed(token, who(request)):
            raise fail(404, "not_found", lang)
        return repo

    # ---- the account's sealed connection

    def record_of(me, account) -> dict | None:
        try:
            records = account.store.call("list", me.user_id, {})["connectors"]
        except Exception:  # noqa: BLE001 - never a database error to the page
            raise fail(503, "store") from None
        return next((r for r in records if r.get("id") == pv.RECORD_ID and r.get("url") == pv.RECORD_URL
                     and r.get("has_secret") is True), None)  # fmt: skip

    def connection(me, account) -> dict | None:
        rec = record_of(me, account)
        if rec is None:
            return None
        about = rec.get("about") if isinstance(rec.get("about"), dict) else {}
        apps = [a for a in about.get("apps") or [] if isinstance(a, dict)]
        return {"connected": True, "team": str(about.get("team") or ""), "apps": apps[:MAX_APPS]}

    def sealed_of(me, account) -> tuple[dict, str]:
        rec = record_of(me, account)
        if rec is None:
            raise fail(409, "vercel_required")
        try:
            sealed = account.store.call("secrets", me.user_id, {"ids": [pv.RECORD_ID]})["secrets"].get(pv.RECORD_ID)
        except Exception:  # noqa: BLE001
            raise fail(503, "store") from None
        if not sealed:
            raise fail(409, "vercel_required")
        return rec, sealed

    def credential(me, account, lang: str) -> tuple[dict, dict, str]:
        rec, sealed = sealed_of(me, account)
        try:
            return rec, pv.unpack(seal.open_sealed(account.key, sealed, owner=me.owner, url=pv.RECORD_URL)), sealed
        except (seal.SealError, pv.VercelError):
            raise fail(401, "vercel_lost", lang) from None

    def client(cfg: dict, cred: dict) -> pv.Vercel:
        h = http()
        try:
            token = pv.fresh_token(cfg, cred, h, egress_cfg)
        except pv.VercelError:
            h.close()
            raise
        return pv.Vercel(token, cred.get("t"), h, egress_cfg)

    def github_client(me, account, lang: str) -> gh.Github | None:
        """The person's GitHub connection of their Bird account (the one « Publier sur GitHub » uses), opened for
        the calls of one request; None when the account has none. Raises ``pg.Skip`` when it cannot be read."""
        from . import codegit_web

        try:
            sealed = codegit_account.credential(me, account)
        except Exception:  # noqa: BLE001 - a store outage is not « no connection »
            raise pg.Skip("git_unreachable") from None
        if not sealed:
            return None
        try:
            token = gh.token_of(sealed, me.owner, account.key)
        except gh.GithubError:
            raise pg.Skip("git_lost") from None
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,4096}", token):  # never an MCP bundle as a bearer (codegit_web)
            raise pg.Skip("git_lost")
        return gh.Github(token, policy=codegit_web._policy(), lang=lang, http=github_http() if github_http else None)

    def wants_code(body: PrepareBody, meta: dict) -> bool:
        """« Enregistrer chaque version publiée dans … »: what the person chose now, else their last choice for this
        project (a dialog that goes straight to the card keeps it), ticked by default."""
        if body.code is not None:
            return body.code
        pub = meta.get("publish") if isinstance(meta.get("publish"), dict) else {}
        return pub.get("code") is not False

    def route_of(body: PrepareBody, repo, meta: dict, p: dict, me, account, lang: str) -> dict:
        """The route of this publication, for the card: through the person's repository when the project is
        linked to one and everything Bird can read says it will work, else a direct upload (with the reason when a
        repository is linked). Reads GitHub (the branch's last commit); writes nothing. ``exec``: files Vercel would
        serve from the repository that look like programs (the card asks for the tick); ``off``: the person
        unticked the box (the card offers it again)."""
        link = pg.linked(meta)
        if link is None or p["rollback"] is not None or body.head:
            return {"kind": "direct"}
        client = None
        try:
            client = github_client(me, account, lang)
            if client is None:
                return {"kind": "direct"}  # no GitHub connection on the account: line 3 of the dialog offers it
            if not wants_code(body, meta):
                return {"kind": "direct", **link, "off": True}
            o = pg.look(client, repo, meta, link, p["head"])
        except pg.Skip as e:
            if e.code == "git_legacy":
                # a link made before Bird kept the commit it pushed: not taken in charge here, the dialog keeps its
                # own « Garder le code » push, as before
                return {"kind": "direct"}
            return {"kind": "direct", **link, "why": e.code}
        except Exception:  # noqa: BLE001 - the card is never refused for the optional route
            _LOG.exception("publish: the repository route could not be read")
            return {"kind": "direct", **link, "why": "git_unreachable"}
        finally:
            if client is not None:
                client.close()
        sent = {"hidden": o["hidden"][:20], **({"hidden_more": len(o["hidden"]) - 20} if len(o["hidden"]) > 20 else {})}
        if pg.deployable(o):
            # everything online besides the published files is named (at most pg.MAX_EXTRA: deployable)
            return {"kind": "git", **link, "also": o["beside"], "exec": o["executables"], **sent}
        return {"kind": "push", **link, "why": pg.why_not(o), **sent}

    def known(e: pv.VercelError, api, cred: dict) -> pv.VercelError:
        """A 403 said for what it is: « autorisez tous les projets » only when the installation really is limited
        to selected projects (Vercel says so); otherwise a refusal whose reason Bird does not know, and does not
        invent."""
        if e.code != "scope" or api.selection(cred["i"]) == "selected":
            return e
        return pv.VercelError("forbidden", 403)

    def vfail(e: pv.VercelError, lang: str, **extra) -> HTTPException:
        status = (401 if e.code == "lost" else 404 if e.code == "gone" else 403 if e.code in ("scope", "forbidden") else 409 if e.code == "name_taken"
                  else 429 if e.code == "rate" else 402 if e.code == "plan" else 404 if e.code == "not_found"
                  else 502)  # fmt: skip
        return fail(status, "vercel_" + e.code, lang, **extra)

    def app_rows(rec: dict | None) -> list[dict]:
        return [a for a in ((rec or {}).get("about") or {}).get("apps") or [] if isinstance(a, dict)]

    def counted(rec: dict | None, but: str = "") -> int:
        """Apps that hold a place in the account's limit: everything Bird has at Vercel (online, to check, or a
        project created whose first publication did not finish), except the project being published."""
        return sum(1 for a in app_rows(rec) if a.get("state") != "offline" and a.get("k") != but)

    def remember_app(me, account, sealed: str, app_row: dict | None, key: str) -> None:
        """The « Créé par Bird » line of the connection (name, address, state: nothing secret). Written on the
        record as it is NOW: when the connection was removed or replaced meanwhile (« Déconnecter » during a
        publication), nothing is written, so a credential that was deleted never comes back."""
        try:
            rec = record_of(me, account)
            now = account.store.call("secrets", me.user_id, {"ids": [pv.RECORD_ID]})["secrets"].get(pv.RECORD_ID)
            if rec is None or not now or now != sealed:
                return
            about = dict(rec.get("about") or {})
            apps = [a for a in app_rows(rec) if a.get("k") != key]
            if app_row:
                apps.insert(0, {"k": key, **{f: str(app_row.get(f) or "")[:80] for f in ("name", "host", "state", "title")}})
            apps = apps[:MAX_APPS]
            # the record's « about » is a small column: the oldest lines go first, a line that counts is never cut
            while len(apps) > 1 and len(json.dumps({**about, "apps": apps}, ensure_ascii=False).encode()) > ABOUT_BYTES:
                gone = next((n for n in range(len(apps) - 1, 0, -1) if apps[n].get("state") == "offline"), None)
                if gone is None:
                    break
                apps.pop(gone)
            about["apps"] = apps
            spec = {"id": pv.RECORD_ID, "url": pv.RECORD_URL, "label": "Vercel", "auth": {"kind": "oauth"}, "tools": [],
                    "about": about}  # fmt: skip
            account.store.call("save", me.user_id, {"connector": spec, "token_sealed": now})
        except Exception:  # noqa: BLE001 - the app is online all the same: only the list is behind
            _LOG.warning("publish: the connection's app list was not updated")

    def limit() -> int:
        try:
            return max(1, min(200, int(os.environ.get("BIRD_PUBLISH_LIMIT") or 10)))
        except ValueError:
            return 10

    # « Garder les données »: the Supabase connection and the data step (publish_data_web.py), dormant without
    # its own two settings
    dk = publish_data_web.register(app, SimpleNamespace(
        secret=secret, on=on, gate=gate, member=member, http=http, egress=egress_cfg, guard_request=guard_request,
        rate_allow=rate_allow, fail=fail, msg=msg, lang_of=lang_of, page=_page, store=store))  # fmt: skip

    def plan_at(repo, head: str | None) -> dict | None:
        """The app's data plan at a version (its ``bird.data.json``, validated), when the data step exists here."""
        if not head or not dk.offered():
            return None
        try:
            tree = repo.read_tree(repo.commit_of(head).tree)
            entry = tree.get(pdata.FILE)
            return pdata.parse(repo.get(entry[1])[1]) if entry and entry[0] in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) else None
        except (GitError, ValueError, KeyError):
            return None

    # ---- config and state

    @app.get("/api/publish/config")
    def publish_config(request: Request, response: Response) -> dict:
        """What the canvas and Réglages need to draw: the feature is on (else 404), whether the person has an
        account, and their Vercel connection (the team's name and what Bird put online there)."""
        on(request)
        guard_request(request)
        response.headers["Cache-Control"] = "private, no-store"
        me, account = codegit_account.current(request)
        if account is None:
            return {"enabled": True, "signed": False}
        return {"enabled": True, "signed": True, "vercel": connection(me, account) or {"connected": False},
                **({"supabase": dk.connection(me, account)} if dk.offered() else {})}  # fmt: skip

    @app.post("/api/publish/status")
    def publish_status(body: StatusBody, request: Request) -> dict:
        """One project's publication: online or not, how far behind, the versions (for the chip, the chat card,
        the Session panel and « Gérer »). ``head``: the version the dialog is about (« Revenir à cette version »):
        whether it keeps data is read from that version, as the card does."""
        lang = lang_of(body.lang)
        gate(request, lang)
        repo = opened(body.project, lang, request)
        pub = store.meta(body.project).get("publish")
        me, account = codegit_account.current(request)
        out = {"signed": account is not None, "publication": public_view(pub), "behind": behind(repo, pub),
               "head": repo.ref(), "name": store.meta(body.project).get("name") or ""}  # fmt: skip
        if account is not None:
            out["vercel"] = connection(me, account) or {"connected": False}
        dplan = plan_at(repo, body.head if _SHA.match(body.head) and repo.has(body.head) else out["head"])
        if dplan is not None:
            # the app keeps data (its validated plan): the dialog shows the « Données » line
            out["data"] = {"tables": pdata.summary(dplan)}
            if account is not None:
                out["supabase"] = dk.connection(me, account)
        return out

    # ---- OAuth: the person installs Bird's integration on their Vercel team, in a tab they opened

    def binding(nonce: str, owner: str) -> str:
        return hmac.new(secret, f"vc_oauth:{nonce}:{owner}".encode(), hashlib.sha256).hexdigest()

    def callback_url(request: Request) -> str:
        base = (os.environ.get("BIRD_PUBLIC_URL") or str(request.base_url)).rstrip("/")
        return base + OAUTH_PATH + "/callback"

    @app.get(OAUTH_PATH + "/start")
    def vercel_oauth_start(request: Request):
        cfg = on(request)
        guard_request(request)
        # Only Bird's own page may start a connection: a link or a frame on another site cannot plant the cookie
        # (browsers say where a navigation comes from; « none » is an address typed by the person).
        if (request.headers.get("sec-fetch-site") or "same-origin").lower() not in ("same-origin", "none"):
            return _page("", "origin")
        me, account = codegit_account.current(request)
        if account is None:
            return _page("", "account")  # said on the page of the tab, which tells the dialog (never raw JSON)
        nonce = pysecrets.token_urlsafe(18)
        state = tokens.sign({"k": "vc_oauth", "n": binding(nonce, me.owner)}, secret, 600)
        r = RedirectResponse(pv.install_url(cfg, state), status_code=302)
        r.set_cookie(COOKIE, nonce, max_age=600, httponly=True, samesite="lax",
                     secure=request.url.scheme == "https", path=OAUTH_PATH)  # fmt: skip
        return r

    @app.get(OAUTH_PATH + "/callback")
    async def vercel_oauth_callback(request: Request, code: str = "", state: str = "", error: str = ""):
        cfg = await asyncio.to_thread(on, request)
        if not rate_allow(request):
            return _page("", "rate")
        nonce = request.cookies.get(COOKIE) or ""
        me, account = await asyncio.to_thread(codegit_account.current, request)
        if error or not code:
            return _page("", "declined")
        if account is None or not nonce:
            return _page("", "state")
        if state:
            try:
                st = tokens.verify(state, secret)
            except tokens.TokenError:
                return _page("", "state")
            if st.get("k") != "vc_oauth" or not hmac.compare_digest(str(st.get("n") or ""), binding(nonce, me.owner)):
                return _page("", "state")
        elif not cfg["state_optional"]:
            # Vercel did not send the state back: refused unless the owner knowingly relies on the cookie alone
            # (BIRD_VERCEL_STATE_OPTIONAL=1, docs/PUBLISH.md).
            return _page("", "state")
        if not re.fullmatch(r"[A-Za-z0-9_.~-]{8,200}", code):
            return _page("", "code")

        def work() -> str:
            h = http()
            try:
                got = pv.exchange(cfg, code, callback_url(request), h, egress_cfg)
                first = got.get("access_token") or pv.fresh_token(cfg, pv.unpack(pv.pack(got)), h, egress_cfg)
                team = pv.Vercel(first, got.get("team_id"), h, egress_cfg).label()
            finally:
                h.close()
            old = record_of(me, account)
            about = {"publisher": "Vercel", "source": "bird", "publish": "vercel", "team": team,
                     "apps": ((old or {}).get("about") or {}).get("apps") or []}  # fmt: skip
            sealed = seal.seal(account.key, pv.pack(got), owner=me.owner, url=pv.RECORD_URL)
            spec = {"id": pv.RECORD_ID, "url": pv.RECORD_URL, "label": "Vercel", "auth": {"kind": "oauth"},
                    "tools": [], "about": about}  # fmt: skip
            if account.store.call("save", me.user_id, {"connector": spec, "token_sealed": sealed}).get("ok") is not True:
                raise RuntimeError("save failed")
            return team

        try:
            team = await asyncio.to_thread(work)
        except pv.VercelError:
            return _page("", "exchange")
        except Exception:  # noqa: BLE001 - the store refused or is away: the page says so, no detail
            return _page("", "store")
        _LOG.info("publish: a Vercel connection was saved")  # no name, no id
        return _page(team, "")

    @app.post("/api/publish/vercel/disconnect")
    async def vercel_disconnect(body: DisconnectBody, request: Request) -> dict:
        """« Déconnecter »: Bird's access is removed at Vercel (best effort) and the sealed record deleted. The
        apps stay online on the person's account; Bird can no longer update them."""
        lang = lang_of(body.lang)
        cfg = await asyncio.to_thread(gate, request, lang)
        me, account = await asyncio.to_thread(member, request, lang)
        if body.confirm is not True:
            raise fail(422, "confirm_required", lang)

        def work() -> bool:
            revoked = False
            try:
                _, cred, _ = credential(me, account, lang)
                c = client(cfg, cred)
                try:
                    revoked = c.remove_installation(cred["i"])
                finally:
                    c.close()
            except (HTTPException, pv.VercelError):
                pass  # nothing to revoke, or Vercel is away: the record goes all the same
            try:
                account.store.call("delete", me.user_id, {"id": pv.RECORD_ID})
            except Exception:  # noqa: BLE001
                raise fail(503, "store", lang) from None
            return revoked

        revoked = await asyncio.to_thread(work)
        return {"ok": True, "revoked": revoked}

    # ---- the card and the publication

    def plan(body: PrepareBody, repo, meta: dict, lang: str, inst: str) -> dict:
        pub = meta.get("publish") if isinstance(meta.get("publish"), dict) else {}
        tip = repo.ref()
        if not tip:
            raise fail(422, "no_index", lang)
        head = tip
        rollback = None
        if body.head:
            match = next((v for v in pub.get("versions") or [] if isinstance(v, dict) and v.get("head") == body.head), None)
            if not _SHA.match(body.head) or match is None or not repo.has(body.head):
                raise fail(422, "bad_version", lang)
            head, rollback = body.head, match.get("n")
        commit = repo.commit_of(head)
        tree = repo.read_tree(commit.tree)
        hidden = sorted(p for p in tree if pg.hidden(p))
        files = {p: (m, repo.get(s)[1]) for p, (m, s) in tree.items()
                 if m in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC) and p not in hidden}  # fmt: skip
        if "index.html" not in files:
            raise fail(422, "no_index", lang)
        report = gh.scan(files)
        if len(files) > pv.MAX_FILES or report["bytes"] > pv.MAX_BYTES or any(len(d) > pv.MAX_FILE for _, d in files.values()):
            raise fail(413, "too_large", lang)
        blobs = {p: d for p, (_, d) in files.items()}
        hard = pv.hard_secrets(blobs)
        blocked = report["secrets"] + [{"path": p, "why": "supabase_secret"} for p in hard
                                       if not any(s["path"] == p for s in report["secrets"])]  # fmt: skip
        held = pub.get("state") in HELD and isinstance(pub.get("project"), str) and bool(pub.get("project"))
        # published with another Vercel connection: this one cannot update that project, so it is a new publication
        # (a publication made before the fingerprint was kept counts as this connection's)
        other = held and bool(pub.get("inst")) and pub.get("inst") != inst
        if held and not other:
            target = {"mode": "update", "name": pub.get("name") or "", "project": pub["project"]}
        else:
            name = (body.name or "").strip().lower() or pv.slug_of(meta.get("name"))
            if not pv.valid_slug(name):
                raise fail(422, "bad_name", lang)
            target = {"mode": "new", "name": name, "project": "", **({"other": True} if other else {})}
        digest = hashlib.sha256("\n".join(f"{p}:{tree[p][1]}" for p in sorted(files)).encode()).hexdigest()[:32]
        return {"head": head, "tip": tip, "subject": commit.subject, "files": blobs, "report": report,
                "blocked": blocked[:20], "hidden": hidden[:20], "target": target, "digest": digest,
                "ack": ["executables"] if report["executables"] else [], "rollback": rollback, "hidden_all": hidden,
                "next": int(pub.get("seq") or 0) + 1}  # fmt: skip

    @app.post("/api/publish/prepare")
    async def publish_prepare(body: PrepareBody, request: Request) -> dict:
        """« Ce qui sera publié »: the address, the files and their size, the last changes, what blocks or needs a
        tick, and a confirmation signed for ten minutes over exactly that. Nothing is sent anywhere yet."""
        lang = lang_of(body.lang)
        await asyncio.to_thread(gate, request, lang)  # the session is read off the event loop
        me, account = await asyncio.to_thread(member, request, lang)
        repo = opened(body.project, lang, request)

        def work() -> dict:
            meta = store.meta(body.project)
            rec, cred, _ = credential(me, account, lang)
            team = str((rec.get("about") or {}).get("team") or "")
            inst = fingerprint(cred)
            if body.action == "unpublish":
                pub = meta.get("publish") if isinstance(meta.get("publish"), dict) else {}
                if pub.get("state") not in HELD or not pub.get("project"):
                    raise fail(409, "not_published", lang)
                if pub.get("inst") and pub["inst"] != inst:
                    raise fail(409, "other_connection", lang)
                confirm = tokens.sign({"k": "unpublish", "p": project_key(body.project), "v": pub["project"],
                                       "inst": inst}, secret, CONFIRM_TTL)  # fmt: skip
                return {"action": "unpublish", "host": pub.get("host"), "confirm": confirm, "expires_in": CONFIRM_TTL}
            p = plan(body, repo, meta, lang, inst)
            t = p["target"]
            if t["mode"] == "new" and counted(rec, project_key(body.project)) >= limit():
                raise fail(409, "limit_apps", lang, limit=limit())
            last = repo.log(p["head"], limit=1)
            parent = last[0].parents[0] if last and last[0].parents and repo.has(last[0].parents[0]) else None
            pub = meta.get("publish") if isinstance(meta.get("publish"), dict) else {}
            since = pub.get("head") if pub.get("head") and repo.has(pub["head"]) and pub["head"] != p["head"] else parent
            changes = repo.changes(since, p["head"])
            out = {"action": "publish", "mode": t["mode"], "name": t["name"],
                   "address": (pub.get("host") if t["mode"] == "update" else None) or f"{t['name']}.vercel.app",
                   "address_final": t["mode"] == "update" and bool(pub.get("host")), "other": bool(t.get("other")), "team": team, "head": p["head"][:7],
                   "message": p["subject"][:200], "version": p["next"], "rollback": p["rollback"],
                   "count": len(p["files"]), "bytes": p["report"]["bytes"], "files": sorted(p["files"])[:200],
                   "report": {"executables": p["report"]["executables"], "large": p["report"]["large"]},
                   "hidden": p["hidden"], "blocked": p["blocked"], "ack": p["ack"],
                   "changes": changes[:30], "changed": len(changes), "expires_in": CONFIRM_TTL}  # fmt: skip
            dplan = pdata.plan_of(p["files"]) if dk.offered() and not p["blocked"] else None
            signed_data = None
            if dplan is not None:
                # the app keeps data: where it goes and exactly which tables will be made (reads Supabase)
                out["data"], signed_data = dk.card(body.data, meta, dplan, t["name"], me, account, lang)
            if not p["blocked"] and (dplan is None or signed_data is not None):
                route = route_of(body, repo, meta, p, me, account, lang)
                if dplan is not None and route["kind"] == "git":
                    # the generated configuration file is not in the repository: Vercel is sent the files
                    route = {"kind": "push", "repo": route["repo"], "branch": route["branch"], "why": "git_data",
                             **{k: route[k] for k in ("hidden", "hidden_more") if k in route}}  # fmt: skip
                kind = route["kind"]
                names = {"repo": route.get("repo", ""), "branch": route.get("branch", "")}
                shown = {k: route[k] for k in ("kind", "repo", "branch", "why", "off") if k in route}
                if kind == "git":
                    shown["also"] = route["also"]  # every file online besides the published ones, hidden ones too
                elif kind == "push":
                    # the hidden files go to the repository with the version: said there, never « stay with you »
                    shown.update({k: route[k] for k in ("hidden", "hidden_more") if k in route})
                out["route"] = {**shown, "push": kind in ("git", "push"),
                                **({"message": msg(route["why"], lang, **names)} if route.get("why") else {})}
                out["steps"] = steps_of(kind, dplan is not None)
                ack = list(p["ack"])
                if kind in ("git", "push"):
                    out["hidden"] = []  # named on the route's line: in the repository (and online, for « git »)
                if kind == "git" and route.get("exec"):
                    # programs Vercel would serve from the repository: the same tick as for the published ones
                    seen = {x["path"] for x in out["report"]["executables"]}
                    out["report"]["executables"] = out["report"]["executables"] + [x for x in route["exec"] if x["path"] not in seen]
                    ack = sorted(set(ack) | {"executables"})
                out["ack"] = ack
                out["confirm"] = tokens.sign({"k": "publish", "p": project_key(body.project), "head": p["head"],
                                              "t": t, "d": p["digest"], "inst": inst, "ack": ack,
                                              "r": {"k": kind, **names},
                                              **({"data": signed_data} if signed_data else {})}, secret, CONFIRM_TTL)  # fmt: skip
            return out

        return await asyncio.to_thread(work)

    def checked(body: RunBody, request: Request, kind: str, lang: str):
        me, account = member(request, lang)
        repo = opened(body.project, lang, request)
        try:
            card = tokens.verify(body.confirm, secret)
        except tokens.TokenError:
            raise fail(400, "confirm_invalid", lang) from None
        if card.get("k") != kind or card.get("p") != project_key(body.project):
            raise fail(409, "confirm_stale", lang)
        rec, cred, sealed = credential(me, account, lang)
        if card.get("inst") != fingerprint(cred):
            raise fail(409, "confirm_stale", lang)  # another Vercel connection than the one the card showed
        return me, account, repo, card, rec, cred, sealed

    @app.post("/api/publish/run")
    def publish_run(body: RunBody, request: Request):
        """The publication the person confirmed. Checked first against the project as it is now (409 on any
        difference); then a stream of JSON lines, one per real step, ending with the result or the failure."""
        lang = lang_of(body.lang)
        cfg = gate(request, lang)
        me, account, repo, card, rec, cred, sealed = checked(body, request, "publish", lang)
        meta = store.meta(body.project)
        inst = fingerprint(cred)
        p = plan(body, repo, meta, lang, inst)
        if p["blocked"]:
            raise fail(422, "secret_found", lang, files=[b["path"] for b in p["blocked"]])
        if card.get("head") != p["head"] or card.get("t") != p["target"] or card.get("d") != p["digest"]:
            raise fail(409, "confirm_stale", lang)
        missing = [k for k in card.get("ack") or [] if k not in body.ack]
        if missing:
            raise fail(409, "ack_required", lang, missing=missing)
        dplan = pdata.plan_of(p["files"]) if dk.offered() else None
        signed_data = card["data"] if isinstance(card.get("data"), dict) else None
        if (dplan is None) != (signed_data is None):
            raise fail(409, "confirm_stale", lang)  # the data step the card showed is not the one this version needs
        key = project_key(body.project)
        t = p["target"]
        if not reserve(body.project):
            raise fail(409, "busy", lang)
        try:
            # the limit again, on the record as it is now (two cards prepared side by side)
            if t["mode"] == "new" and counted(record_of(me, account), key) >= limit():
                raise fail(409, "limit_apps", lang, limit=limit())
            api = client(cfg, cred)
        except pv.VercelError as e:
            release(body.project)
            raise vfail(e, lang) from None
        except BaseException:
            release(body.project)
            raise
        files = dict(p["files"])
        cur_pub = meta.get("publish") if isinstance(meta.get("publish"), dict) else {}
        online = cur_pub.get("state") in ("live", "unverified")  # a version of this app answers at its address now
        route = card.get("r") if isinstance(card.get("r"), dict) and card["r"].get("k") in ("git", "push") else {"k": "direct"}
        if route["k"] != "direct" and pg.linked(meta) != {"repo": route.get("repo"), "branch": route.get("branch")}:
            release(body.project)
            api.close()
            raise fail(409, "confirm_stale", lang)  # the project goes to another repository than the card showed

        def line(**event) -> bytes:
            return (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode()

        def stream():
            step = "project"
            project = None
            code = None  # {"repo", "branch", "commit"} once this version is in the person's repository
            via_git = False  # Vercel deploys from the repository (else Bird uploads the files)
            names = {"repo": route.get("repo", ""), "branch": route.get("branch", "")}

            def note(why: str) -> bytes:
                """Something optional did not happen: said now, kept for the last screen; the publication goes on."""
                return line(note={"code": why, "message": msg(why, lang, **names)})

            def direct(why: str):
                yield note(why)
                yield line(reroute="direct")  # the page adds the « Envoi des fichiers » step back

            dres = {}  # the data step's outcome: {"ok", "file", "name"}

            def kept():
                """The publication stops after the data step succeeded: said, so nothing is half-done in silence."""
                if dres.get("ok"):
                    why = "data_kept_live" if online else "data_kept"
                    yield line(note={"code": why, "message": msg(why, lang, name=dres["name"])})

            try:
                if signed_data is not None:
                    # the data first: the tables in the person's Supabase project, then the file the app reads. A
                    # failure stops here: nothing is put online, and the last line says what exists now.
                    step = "data"
                    yield from dk.step(signed_data, dplan, body.project, t["name"], me, account, lang, line, dres,
                                       live=online and t["mode"] == "update")  # fmt: skip
                    if not dres.get("ok"):
                        return
                    files[pdata.CONFIG_FILE] = dres["file"]
                if route["k"] in ("git", "push"):
                    step = "github"
                    yield line(step="github", state="run")
                    link = {"repo": route["repo"], "branch": route["branch"]}
                    client = None
                    try:
                        client = github_client(me, account, lang)
                        if client is None:
                            raise pg.Skip("git_lost")
                        got = pg.push(client, store, body.project, repo, link, p["head"])
                    except pg.Skip as e:
                        yield line(step="github", state="skipped")
                        yield from direct(e.code) if route["k"] == "git" else (note(e.code),)
                    except (gh.GithubError, GitError):  # anything else GitHub or the project refused: same outcome
                        _LOG.warning("publish: the repository step failed")
                        yield line(step="github", state="skipped")
                        yield from direct("git_push") if route["k"] == "git" else (note("git_push"),)
                    else:
                        code = {**link, "commit": got["commit"]}
                        via_git = route["k"] == "git" and pg.deployable(got)
                        yield line(step="github", state="done")
                        if route["k"] == "git" and not via_git:
                            yield from direct(pg.why_not(got))
                    finally:
                        if client is not None:
                            client.close()
                step = "project"
                yield line(step="project", state="run")
                if t["mode"] == "update":
                    project = api.project(t["project"])
                    if project is None:
                        # the card said « update »: never a new project in silence. The record is cleared so that
                        # the next card is a new publication, with its own address and the limit checked.
                        with store.lock(body.project):
                            m = store.meta(body.project)
                            cur = m.get("publish") if isinstance(m.get("publish"), dict) else {}
                            m["publish"] = {**cur, "state": "offline", "project": "", "current": None, "head": None}
                            store.write_meta(body.project, m)
                        remember_app(me, account, sealed, None, key)
                        raise pv.VercelError("gone", 404)
                else:
                    # never linked to the repository (publish_vercel.create_project): only Bird deploys this project
                    project = api.create_project(t["name"])
                    # kept at once: if anything fails after this, the retry updates this project (no orphan, no
                    # name taken by ourselves) and it holds its place in the account's limit
                    with store.lock(body.project):
                        m = store.meta(body.project)
                        cur = m.get("publish") if isinstance(m.get("publish"), dict) else {}
                        m["publish"] = {**cur, "provider": "vercel", "project": project["id"], "name": project["name"],
                                        "state": "pending", "inst": inst, "host": None, "url": None, "current": None,
                                        "head": None, "versions": [v for v in cur.get("versions") or [] if isinstance(v, dict)]}  # fmt: skip
                        store.write_meta(body.project, m)
                    remember_app(me, account, sealed, {"name": project["name"], "state": "pending",
                                                       "title": str(m.get("name") or "")}, key)  # fmt: skip
                yield line(step="project", state="done")
                dep = None
                if via_git:
                    step = "deploy"
                    yield line(step="deploy", state="run")
                    try:
                        dep = api.wait(api.deploy_git(project, route["repo"], route["branch"], code["commit"]))
                    except pv.VercelError as e:
                        if e.code not in pv.GIT_REFUSALS:
                            raise
                        via_git = False  # refused, or the build from the repository failed: the files are sent
                        # a 403 may be the team as well as the repository: no advice the upload could contradict
                        yield from direct("git_refused" if e.code in pv.GIT_UNSAID else "git_vercel")
                if dep is None:
                    step = "upload"
                    total = len(files)
                    yield line(step="upload", state="run", done=0, total=total)
                    for i, (_, data) in enumerate(sorted(files.items()), 1):
                        api.upload(data)
                        yield line(step="upload", state="run", done=i, total=total)
                    yield line(step="upload", state="done", done=total, total=total)
                    step = "deploy"
                    yield line(step="deploy", state="run")
                    dep = api.wait(api.deploy(project, pv.file_entries(files)))
                yield line(step="deploy", state="done")
                step = "verify"
                yield line(step="verify", state="run")
                host = pv.address(dep, project["name"])
                check = pv.verify(host or "", files["index.html"], api.http, egress_cfg)
                now = int(time.time())
                state = "live" if check["ok"] else "unverified"
                with store.lock(body.project):
                    m = store.meta(body.project)
                    pub = m.get("publish") if isinstance(m.get("publish"), dict) else {}
                    n = int(pub.get("seq") or 0) + 1
                    version = {"n": n, "head": p["head"], "at": now, "subject": p["subject"][:200],
                               "files": len(files), "bytes": p["report"]["bytes"], "deployment": dep["id"],
                               "verified": bool(check["ok"]), "route": "git" if via_git else "direct",
                               **({"commit": code["commit"]} if code else {}),
                               **({"data": True} if signed_data is not None else {}),
                               **({"of": p["rollback"]} if p["rollback"] else {})}  # fmt: skip
                    # the person's choice of « Enregistrer chaque version publiée dans … », for the next dialog
                    choice = {"code": body.code} if body.code is not None and pg.linked(m) else {}
                    m["publish"] = {**pub, "provider": "vercel", "project": project["id"], "name": project["name"], "inst": inst,
                                    "host": host or pub.get("host"), "url": f"https://{host}" if host else pub.get("url"),
                                    "state": state, "seq": n, "current": n, "head": p["head"], "at": now,
                                    "team": str((rec.get("about") or {}).get("team") or ""),
                                    # where this version's code is (None: it was not sent to a repository)
                                    "github": {**code, "linked": via_git or project.get("link") == code["repo"].lower()} if code else None,
                                    "versions": ([v for v in pub.get("versions") or [] if isinstance(v, dict)]
                                                 + [version])[-MAX_VERSIONS:], **choice}  # fmt: skip
                    store.write_meta(body.project, m)
                view = public_view(m["publish"])
                remember_app(me, account, sealed, {"name": project["name"], "host": view["host"], "state": state,
                                                   "title": str(m.get("name") or "")}, key)  # fmt: skip
                _LOG.info("publish: %d files online, verified=%s, from_repository=%s", len(files), bool(check["ok"]), via_git)  # no name, no URL
                if not check["ok"]:
                    code_ = "verify_protected" if check.get("why") == "protected" else "verify_failed"
                    yield line(step="verify", state="failed")
                    yield line(error={"code": code_, "message": msg(code_, lang), "step": "verify"}, publication=view)
                    return
                yield line(step="verify", state="done")
                yield line(done=True, publication=view, exact=bool(check.get("exact")), version=n,
                           route="git" if via_git else "direct")
            except pv.VercelError as e:
                e = known(e, api, cred)
                code = "vercel_" + e.code
                hint = f"{t['name']}-2"[:52] if e.code == "name_taken" else ""
                yield line(step=step, state="failed")
                yield from kept()
                yield line(error={"code": code, "step": step, "message": msg(code, lang, **({"hint": hint} if hint else {})),
                                  **({"hint": hint} if hint else {})})  # fmt: skip
            except GitError:
                yield line(step=step, state="failed")
                yield from kept()
                yield line(error={"code": "busy", "step": step, "message": msg("busy", lang)})
            except Exception:  # noqa: BLE001 - never a stack or a provider message on the page
                _LOG.exception("publish: unexpected failure at step %s", step)
                yield line(step=step, state="failed")
                yield from kept()
                yield line(error={"code": "vercel_refused", "step": step, "message": msg("vercel_refused", lang)})
            finally:
                release(body.project)
                api.close()

        def end() -> None:  # the stream was never read (the person left at once): the place is given back all the same
            release(body.project)
            api.close()

        return StreamingResponse(stream(), media_type="application/x-ndjson", background=BackgroundTask(end),
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})  # fmt: skip

    @app.post("/api/publish/unpublish")
    async def publish_unpublish(body: RunBody, request: Request) -> dict:
        """« Retirer du web »: the project is deleted at Vercel (the address stops answering). The Bird project,
        its versions and the list of what was published are kept."""
        lang = lang_of(body.lang)
        cfg = await asyncio.to_thread(gate, request, lang)
        me, account, repo, card, rec, cred, sealed = await asyncio.to_thread(checked, body, request, "unpublish", lang)

        def work() -> dict:
            meta = store.meta(body.project)
            pub = meta.get("publish") if isinstance(meta.get("publish"), dict) else {}
            if pub.get("project") != card.get("v") or pub.get("state") not in HELD:
                raise fail(409, "confirm_stale", lang)
            if pub.get("inst") and pub["inst"] != fingerprint(cred):
                # another Vercel account than the one that holds the project: a 404 there would not mean « removed »
                raise fail(409, "other_connection", lang)
            try:
                api = client(cfg, cred)
                try:
                    api.delete_project(pub["project"])
                except pv.VercelError as e:
                    raise known(e, api, cred) from None
                finally:
                    api.close()
            except pv.VercelError as e:
                raise vfail(e, lang) from None
            try:
                with store.lock(body.project):
                    m = store.meta(body.project)
                    cur = m.get("publish") if isinstance(m.get("publish"), dict) else {}
                    m["publish"] = {**cur, "state": "offline", "project": "", "current": None, "head": None,
                                    "at": int(time.time())}  # fmt: skip
                    store.write_meta(body.project, m)
            except GitError:
                raise fail(409, "busy", lang) from None
            remember_app(me, account, sealed, None, project_key(body.project))
            return {"ok": True, "publication": public_view(m["publish"])}

        return await asyncio.to_thread(work)


def _page(team: str, error: str, provider: str = "vercel", cookies=((COOKIE, OAUTH_PATH),)) -> HTMLResponse:
    """Bird's own page in the tab the person opened (no inline script, CSP unchanged): it tells the tab that asked
    and says the tab can be closed. Never a token, never an id. ``provider``: ``vercel`` or ``supabase`` (the
    account that was being connected); ``cookies``: the ones of that connection, removed here."""
    import html

    name = "Supabase" if provider == "supabase" else "Vercel"
    page = (f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>{name} · Bird</title>'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light dark">'
            f'<meta name="bird-publish" content="{"supabase" if provider == "supabase" else "vercel"}" data-team="{html.escape(team)}" '
            f'data-error="{html.escape(error)}">'
            '<link rel="stylesheet" href="/static/publish-done.css">'
            '<script type="module" src="/static/publish-done.js"></script></head><body>'
            '<main class="pd"><span class="pd-mark" aria-hidden="true"></span>'
            f'<h1 class="pd-title" role="status">Connexion à {name}… / Connecting to {name}…</h1>'
            '<p class="pd-text"></p></main></body></html>')  # fmt: skip
    response = HTMLResponse(page, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    for cookie, path in cookies:
        response.delete_cookie(cookie, path=path)
    return response
