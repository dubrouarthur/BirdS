"""Publishing an app of the code canvas on the person's own Vercel account (docs/PUBLISH.md).

Bird hosts nothing and holds no Vercel token of its own for anyone's account: the person installs Bird's Vercel
integration (OAuth, in a tab they open), Vercel returns a code, this server exchanges it and keeps one **sealed**
record (``studio/seal.py``, bound to the account and to ``https://api.vercel.com``) holding the installation id, the
team id and the access token Vercel returned. A one-hour token is asked again for every operation when the
integration uses short-lived tokens. Nothing of it reaches the browser, the model or a log.

Every call goes through the egress guard (``birds/harness/guard.py``) to an exact host: ``api.vercel.com`` for the
API, and the published address itself (``<name>.vercel.app``, as Vercel returned it) for the verification that
decides whether Bird may say « En ligne ».

The request and response shapes come from Vercel's documentation (each function names its page). None of them was
exercised against the real service from this repository: ``scripts/publish_probe.py`` walks the real chain once the
owner has registered the integration (docs/PUBLISH.md § Ce qui est vérifié).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from urllib.parse import quote, urlencode

API_HOST = "api.vercel.com"
API = "https://" + API_HOST
INSTALL_HOST = "vercel.com"
RECORD_ID = "publish-vercel"  # the account's sealed record (studio.chat_connectors); never an MCP connector
RECORD_URL = API  # the sealed value's associated data: it opens for this account and this host only
MAX_FILES = 300
MAX_BYTES = 10_000_000
MAX_FILE = 4_000_000
POLL_S = 2.0
DEPLOY_WAIT_S = 240.0
VERIFY_TRIES = 5
_DOMAIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.vercel\.app$")
_ID = re.compile(r"^[A-Za-z0-9_-]{4,80}$")
_TOKEN = re.compile(r"^[A-Za-z0-9_.~+/=-]{16,4096}$")
_SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,50}[a-z0-9])?$")
# A key that must never be on a public page, whatever the person ticks: Supabase's secret key (new and legacy form).
_HARD_SECRET = re.compile(rb"\bsb_secret_[A-Za-z0-9_-]{10,}|\"role\"\s*:\s*\"service_role\"|"
                          rb"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]*c2VydmljZV9yb2xl")  # fmt: skip


def _pause(seconds: float) -> None:
    time.sleep(seconds)


class VercelError(Exception):
    """A failure with a code for the page (``code``); never Vercel's raw text, which may quote a token."""

    def __init__(self, code: str, status: int = 0):
        super().__init__(code)
        self.code, self.status = code, status


def settings() -> dict | None:
    """The integration's client id, secret and slug: the environment first, else the sealed console. None while any
    of the first two is missing: the whole feature is then dormant (no route, no button, no catalogue module)."""
    from . import vault

    cid, sec = vault.setting("BIRD_VERCEL_CLIENT_ID"), vault.setting("BIRD_VERCEL_CLIENT_SECRET")
    if not cid or not sec:
        return None
    slug = (vault.setting("BIRD_VERCEL_INTEGRATION_SLUG") or "askbird").strip().lower()
    return {"id": cid, "secret": sec, "slug": slug if re.fullmatch(r"[a-z0-9-]{1,60}", slug) else "askbird",
            "state_optional": (os.environ.get("BIRD_VERCEL_STATE_OPTIONAL") or "") == "1"}  # fmt: skip


def enabled() -> bool:
    return settings() is not None


def beta_emails() -> frozenset[str]:
    """``BIRD_PUBLISH_BETA_EMAILS`` (comma-separated, case-insensitive): while it is set, only these signed-in
    accounts see « Publier »; for everyone else the feature answers exactly as when it is switched off."""
    raw = os.environ.get("BIRD_PUBLISH_BETA_EMAILS") or ""
    return frozenset(e for e in (x.strip().lower() for x in raw.split(",")) if e)


def open_to(request) -> bool:
    """The feature exists for this request: its settings are present and, during a beta, the person is on the list."""
    if settings() is None:
        return False
    beta = beta_emails()
    if not beta:
        return True
    from .studio import identity

    try:
        email = identity.current(request).email
    except Exception:  # noqa: BLE001 - an accounts failure never opens the beta
        return False
    return bool(email and email.strip().lower() in beta)


def install_url(cfg: dict, state: str) -> str:
    """Where « Connecter Vercel » sends the new tab (a top-level navigation, never a fetch from the page).
    Doc: https://vercel.com/docs/integrations/create-integration/vercel-api-integrations (not verified live)."""
    return f"https://{INSTALL_HOST}/integrations/{cfg['slug']}/new?" + urlencode({"state": state})


def slug_of(raw) -> str:
    """A project name Vercel accepts, from the app's title: lower-case ASCII letters, digits and single hyphens."""
    import unicodedata

    text = unicodedata.normalize("NFKD", str(raw or "")).encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", text)).strip("-")[:52].strip("-")
    return text or "app-bird"


def valid_slug(name: str) -> bool:
    return isinstance(name, str) and bool(_SLUG.match(name)) and "--" not in name


def hard_secrets(files: dict[str, bytes]) -> list[str]:
    return sorted(p for p, data in files.items() if _HARD_SECRET.search(data[:400_000]))[:20]


# ------------------------------------------------------------------ the HTTP calls (through the guard, exact hosts)


def _request(http, egress, method: str, url: str, hosts, *, headers=None, content=None, data=None, timeout=20.0,
             max_bytes=400_000) -> tuple[int, bytes, dict]:  # fmt: skip
    """One request to one of ``hosts`` exactly (no redirect is followed): (status, body, headers)."""
    import httpx

    from birds.harness import guard

    u = httpx.URL(url)
    host = (u.host or "").lower()
    if u.scheme != "https" or host not in hosts or u.port not in (None, 443) or u.userinfo:
        raise VercelError("egress")
    try:
        ips = guard.check_url(url, egress)
    except guard.Blocked:
        raise VercelError("egress") from None
    deadline = guard._Deadline(timeout)
    kw = {}
    if content is not None:
        kw["content"] = content
    if data is not None:
        kw["data"] = data
    try:
        with guard.pinned_stream(http, method, u, ips, pin=getattr(egress, "pin_dns", True),
                                 headers={"User-Agent": "Bird", "Accept": "application/json", **(headers or {})},
                                 extensions={"trace": deadline.trace}, timeout=timeout, deadline=deadline, **kw) as r:  # fmt: skip
            body = b""
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > max_bytes:
                    body = body[:max_bytes]
                    break
            return r.status_code, body, dict(r.headers)
    except httpx.HTTPError:
        raise VercelError("unreachable") from None
    finally:
        deadline.cancel()


def _json(body: bytes) -> dict:
    try:
        got = json.loads(body or b"{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def _oauth(http, egress, form: dict, *, need_token: bool = True) -> dict:
    status, body, _ = _request(http, egress, "POST", API + "/v2/oauth/access_token", {API_HOST}, data=form,
                               headers={"Content-Type": "application/x-www-form-urlencoded"})  # fmt: skip
    got = _json(body)
    tok = got.get("access_token")
    if status == 429:
        raise VercelError("rate", status)
    if status >= 500:
        raise VercelError("unreachable", status)
    if status != 200 or got.get("error"):
        e = VercelError("exchange", status)
        e.word = str(got.get("error") or "")[:40] if isinstance(got.get("error"), str) else ""
        # for the operator: which grant was refused and Vercel's error word; never a code, a secret or a token
        logging.getLogger("birds.publish").warning("publish: Vercel token endpoint refused grant=%s: %s %s",
                                                   form.get("grant_type") or "code", status, re.sub(r"[^a-z_]", "", e.word))  # fmt: skip
        raise e
    if tok is None and not need_token:
        return got
    if not isinstance(tok, str) or not _TOKEN.match(tok):
        raise VercelError("exchange", status)
    return got


def exchange(cfg: dict, code: str, redirect: str, http, egress) -> dict:
    """The installation's code for its identity: {"installation_id", "team_id" | None, "access_token"}.
    Doc: « Exchange code for access token », vercel-api-integrations (once, within 30 minutes). Never logged."""
    got = _oauth(http, egress, {"client_id": cfg["id"], "client_secret": cfg["secret"], "code": code,
                                "redirect_uri": redirect}, need_token=False)  # fmt: skip
    # An integration set to short-lived tokens only may return no long-lived token here (not verified live): the
    # installation id is what Bird keeps, and each operation asks for a one-hour token (fresh_token).
    inst, team = got.get("installation_id"), got.get("team_id")
    if not isinstance(inst, str) or not _ID.match(inst):
        raise VercelError("exchange")
    if team is not None and (not isinstance(team, str) or not _ID.match(team)):
        raise VercelError("exchange")
    return {"installation_id": inst, "team_id": team, "access_token": got.get("access_token")}


def fresh_token(cfg: dict, record: dict, http, egress) -> str:
    """A token for one operation: a one-hour one when the integration uses short-lived tokens (doc: « Short-lived
    access tokens », grant ``client_credentials`` + ``installation_id``), else the one kept sealed at install."""
    try:
        got = _oauth(http, egress, {"grant_type": "client_credentials", "installation_id": record["i"],
                                    "client_id": cfg["id"], "client_secret": cfg["secret"]})  # fmt: skip
        return got["access_token"]
    except VercelError as e:
        # A busy or unreachable token endpoint is said as such, never as an expired connection. A grant Vercel
        # refuses for this installation (``invalid_grant``) means the installation is gone: « lost », and the token
        # kept at install is not tried. Any other refusal (an integration that issues no short-lived token, an
        # error word the documentation does not list) lets the kept token serve; if that one has expired, Vercel
        # answers 401 and the person is asked to reconnect.
        if e.code != "exchange":
            raise
        if getattr(e, "word", "") == "invalid_grant":
            raise VercelError("lost", 401) from None
    kept = record.get("a")
    if not isinstance(kept, str) or not _TOKEN.match(kept):
        raise VercelError("lost", 401)
    return kept


def pack(got: dict) -> str:
    """What is sealed: installation, team, and the token of the install (used when no short-lived one is issued)."""
    return json.dumps({"i": got["installation_id"], "t": got.get("team_id"), "a": got["access_token"]},
                      separators=(",", ":"))  # fmt: skip


def unpack(raw: str) -> dict:
    try:
        rec = json.loads(raw)
    except ValueError:
        raise VercelError("lost", 401) from None
    if not isinstance(rec, dict) or not isinstance(rec.get("i"), str) or not _ID.match(rec["i"]):
        raise VercelError("lost", 401)
    if rec.get("t") is not None and (not isinstance(rec["t"], str) or not _ID.match(rec["t"])):
        raise VercelError("lost", 401)
    return rec


class Vercel:
    """The calls of one operation, with one token, on one team (``team_id`` None: the personal account)."""

    def __init__(self, token: str, team_id: str | None, http, egress):
        self._auth = {"Authorization": "Bearer " + token}
        self.team_id, self.http, self.egress = team_id, http, egress

    def close(self) -> None:
        try:
            self.http.close()
        except Exception:  # noqa: BLE001
            pass

    def _url(self, path: str, **query) -> str:
        q = {k: v for k, v in query.items() if v is not None}
        if self.team_id:
            q["teamId"] = self.team_id
        return API + path + ("?" + urlencode(q) if q else "")

    def _call(self, method: str, path: str, *, body=None, ok=(200,), query=None, timeout=20.0) -> dict:
        headers = dict(self._auth)
        content = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            content = json.dumps(body, separators=(",", ":")).encode()
        status, raw, _ = _request(self.http, self.egress, method, self._url(path, **(query or {})), {API_HOST},
                                  headers=headers, content=content, timeout=timeout)  # fmt: skip
        got = _json(raw)
        if status in ok:
            return got
        err = got.get("error") if isinstance(got.get("error"), dict) else {}
        code = str(err.get("code") or "")[:60]
        # what Vercel answered, for the operator: status, its error code and sentence; never a token, name or id
        logging.getLogger("birds.publish").warning(
            "publish: Vercel refused %s %s: %s %s %s", method, path.split("?")[0][:60], status, code,
            re.sub(r"[A-Za-z0-9_-]{20,}", "…", str(err.get("message") or ""))[:200])
        if status == 401:
            raise VercelError("lost", status)
        if status == 403:
            raise VercelError("scope", status)  # why is not known here: publish_web asks the installation (selection)
        if status == 404:
            raise VercelError("not_found", status)
        if status == 409 or code in ("conflict", "project_name_taken", "name_already_exists"):
            raise VercelError("name_taken", status)
        if status == 429 or code == "rate_limited":
            raise VercelError("rate", status)
        if status == 402:
            raise VercelError("plan", status)
        raise VercelError("refused" if status < 500 else "unreachable", status)

    # -- identity

    def label(self) -> str:
        """The team's (or the account's) name for « Connecté · espace … ». Docs: GET /v2/teams/{teamId}, GET /v2/user.
        A scope that does not allow it leaves the label empty (the connection itself is still good)."""
        try:
            if self.team_id:
                got = self._call("GET", f"/v2/teams/{quote(self.team_id, safe='')}")
                name = got.get("slug") or got.get("name")
            else:
                user = self._call("GET", "/v2/user").get("user")
                name = (user or {}).get("username") if isinstance(user, dict) else None
        except VercelError as e:
            if e.code in ("lost",):
                raise
            return ""
        return re.sub(r"[^\w .@-]", "", str(name or ""))[:60]

    # -- projects

    def create_project(self, name: str) -> dict:
        """Doc: POST /v11/projects (« Create a new project »): ``framework: null`` = the « Other » preset, the
        files are served as they are. Nothing else is sent: Vercel refuses an integration that touches the project's
        protection (« Integrations cannot modify Vercel Authentication settings », seen in production), and the
        production address of a new project is public anyway. The verification of the public page is what tells
        whether visitors really reach it (docs/PUBLISH.md).

        Never ``gitRepository``: a project linked to a repository is deployed by Vercel itself at every push to it
        (production for its branch, previews for the others), so content no signed card showed, and no check of
        Bird's, would go online, and the link would outlive « Déconnecter ». The route through the repository
        deploys one commit, with ``gitSource`` (``deploy_git``)."""
        body = {"name": name, "framework": None}
        got = self._call("POST", "/v11/projects", body=body, ok=(200, 201))
        pid = got.get("id")
        if not isinstance(pid, str) or not _ID.match(pid):
            raise VercelError("refused")
        return {"id": pid, "name": str(got.get("name") or name), "link": _link(got)}

    def project(self, pid: str) -> dict | None:
        try:
            got = self._call("GET", f"/v9/projects/{quote(pid, safe='')}")
        except VercelError as e:
            if e.code == "not_found":
                return None
            raise
        return {"id": pid, "name": str(got.get("name") or ""), "link": _link(got)}

    def delete_project(self, pid: str) -> None:
        """Doc: « Delete project » (multi-project platforms reference): its deployments go with it."""
        try:
            self._call("DELETE", f"/v9/projects/{quote(pid, safe='')}", ok=(200, 204))
        except VercelError as e:
            if e.code != "not_found":  # already gone: the address does not answer any more, which is what was asked
                raise

    # -- a deployment without Git

    def upload(self, data: bytes) -> str:
        """Doc: POST /v2/files (« Upload Deployment Files »): the body is the file, ``x-vercel-digest`` its SHA-1;
        200 whether it was already there or not."""
        sha = hashlib.sha1(data).hexdigest()  # noqa: S324 - Vercel's content address, not a security hash
        status, _, _ = _request(self.http, self.egress, "POST", self._url("/v2/files"), {API_HOST},
                                headers={**self._auth, "Content-Type": "application/octet-stream",
                                         "Content-Length": str(len(data)), "x-vercel-digest": sha},
                                content=data, timeout=60.0)  # fmt: skip
        if status == 401:
            raise VercelError("lost", status)
        if status == 403:
            raise VercelError("scope", status)
        if status == 429:
            raise VercelError("rate", status)
        if status != 200:
            raise VercelError("upload", status)
        return sha

    def deploy(self, project: dict, files: list[dict]) -> dict:
        """Doc: POST /v13/deployments (« Create a new deployment »): files referenced by SHA after upload, the
        production target, no framework and no build. ``skipAutoDetectionConfirmation`` avoids the 400 that asks to
        confirm a detected framework."""
        def send(settings: dict) -> dict:
            return self._call("POST", "/v13/deployments", query={"skipAutoDetectionConfirmation": "1", "forceNew": "1"},
                              body={"name": project["name"], "project": project["id"], "target": "production",
                                    "files": files, "projectSettings": settings},
                              ok=(200, 201), timeout=60.0)  # fmt: skip

        try:
            got = send(STATIC_SETTINGS)
        except VercelError as e:
            if e.status != 400:
                raise
            # Vercel refused the pinned settings (not verified live): the plain « no framework » form is only safe
            # for a tree Vercel would serve as it is; otherwise the publication stops rather than serve other files.
            if needs_pinning([f["file"] for f in files]):
                raise VercelError("settings", 400) from None
            got = send({"framework": None})
        did = got.get("id")
        if not isinstance(did, str) or not _ID.match(did):
            raise VercelError("refused")
        return _deployment(did, got)

    def deploy_git(self, project: dict, repo: str, branch: str, sha: str) -> dict:
        """A production deployment of one commit of a GitHub repository. Doc: POST /v13/deployments, ``gitSource``
        (« cannot be used in combination with files »; the documented example for GitHub is ``{type: "github",
        org, repo, ref}``; ``sha`` is a documented field of gitSource: Bird sends it so that the commit it pushed
        is the one deployed). The same pinned settings as a direct upload: the repository's files are served as
        they are. Not verified live: what Vercel answers when its GitHub app cannot read the repository, and
        whether ``sha`` is honoured with ``org``/``repo`` (the caller falls back to a direct upload on a refusal
        or a failed build, and Bird's own reading of the page decides « En ligne » either way)."""
        org, name = repo.split("/", 1)
        got = self._call("POST", "/v13/deployments", query={"skipAutoDetectionConfirmation": "1", "forceNew": "1"},
                         body={"name": project["name"], "project": project["id"], "target": "production",
                               "gitSource": {"type": "github", "org": org, "repo": name, "ref": branch, "sha": sha},
                               "projectSettings": STATIC_SETTINGS},
                         ok=(200, 201), timeout=60.0)  # fmt: skip
        did = got.get("id")
        if not isinstance(did, str) or not _ID.match(did):
            raise VercelError("refused")
        return _deployment(did, got)

    def deployment(self, did: str) -> dict:
        return _deployment(did, self._call("GET", f"/v13/deployments/{quote(did, safe='')}"))

    def wait(self, dep: dict, *, limit: float = DEPLOY_WAIT_S) -> dict:
        """Until the build is READY **and** its aliases are assigned (doc: ``aliasAssigned``; READY alone does not
        mean the production address serves it). ``aliasError`` or a failed build: an error, never « En ligne »."""
        end = time.monotonic() + limit
        while True:
            if dep["state"] in ("ERROR", "CANCELED"):
                raise VercelError("build")
            if dep.get("alias_error"):
                raise VercelError("alias")
            if dep["state"] == "READY" and dep.get("assigned"):
                return dep
            if time.monotonic() >= end:
                raise VercelError("slow")
            _pause(POLL_S)
            dep = self.deployment(dep["id"])

    def selection(self, installation_id: str) -> str:
        """Which projects the person let the integration reach: ``"all"``, ``"selected"``, or ``""`` when Vercel
        does not say. Doc: GET /v1/integrations/configuration/{id} (« Retrieve an integration configuration »,
        field ``projectSelection``). Read only to word a refusal truthfully."""
        try:
            got = self._call("GET", f"/v1/integrations/configuration/{quote(installation_id, safe='')}")
        except VercelError:
            return ""
        word = got.get("projectSelection")
        return word if word in ("all", "selected") else ""

    def remove_installation(self, installation_id: str) -> bool:
        """« Déconnecter »: Bird's access to the team is removed at Vercel too (best effort: the sealed record is
        deleted whatever Vercel answers). Doc: DELETE /v1/integrations/configuration/{id} (not verified live)."""
        try:
            self._call("DELETE", f"/v1/integrations/configuration/{quote(installation_id, safe='')}", ok=(200, 204))
        except VercelError:
            return False
        return True


# What makes Vercel serve the uploaded files as they are: no framework, no install, no build, the root as the
# output (otherwise a ``public/`` folder or a package.json « build » script changes what is served). Doc: project
# settings overrides (vercel.json buildCommand / outputDirectory); the empty-string form is not verified live.
STATIC_SETTINGS = {"framework": None, "buildCommand": "", "installCommand": "", "outputDirectory": "."}


# A refusal of the deployment from the repository after which the publication goes on by direct upload (Vercel's
# GitHub app does not see the repository, the settings are refused, the clone or the build failed). A lost
# connection, a rate limit, a plan limit or an unreachable service are not in this list. ``scope`` / ``forbidden``
# (a 403) are in it, but Bird does not know whether the repository or the team is refused: the fallback then says
# no reason (``GIT_UNSAID``), so a following refusal of the upload is never contradicted.
GIT_REFUSALS = ("refused", "scope", "forbidden", "not_found", "settings", "build")
GIT_UNSAID = ("scope", "forbidden")


def _link(got: dict) -> str:
    """The GitHub repository a project is linked to (« owner/name », lower case), or "". Doc: the project's
    ``link`` object (``type``, ``org``, ``repo``)."""
    link = got.get("link") if isinstance(got.get("link"), dict) else {}
    if not str(link.get("type") or "").startswith("github") or not link.get("org") or not link.get("repo"):
        return ""
    return f"{link['org']}/{link['repo']}".lower()[:160]


def needs_pinning(paths) -> bool:
    """A tree Vercel's defaults would not serve as it is: a ``public/`` folder, a package.json, its own vercel.json."""
    return any(p in ("package.json", "vercel.json") or p.startswith("public/") for p in paths)


def _deployment(did: str, got: dict) -> dict:
    aliases = _aliases(got)
    # ``aliasAssigned`` (a boolean, or the time it happened) says the production address serves this deployment; an
    # answer without the field at all is read from the alias list, and Bird's own check of the page then decides.
    assigned = bool(got["aliasAssigned"]) if "aliasAssigned" in got else bool(aliases)
    return {"id": did, "state": _state(got), "aliases": aliases, "url": got.get("url"),
            "assigned": assigned, "alias_error": isinstance(got.get("aliasError"), dict)}  # fmt: skip


def _state(got: dict) -> str:
    return str(got.get("readyState") or got.get("status") or "QUEUED").upper()[:20]


def _aliases(got: dict) -> list[str]:
    out = []
    for a in got.get("alias") or []:
        if isinstance(a, str) and _DOMAIN.match(a.lower()):
            out.append(a.lower())
    return out[:20]


def address(dep: dict, name: str) -> str | None:
    """The app's public host: the production alias Vercel gave (the shortest: ``<name>.vercel.app`` when it was
    free, a suffixed one otherwise), never one Bird guessed. None when Vercel returned none."""
    aliases = sorted(dep.get("aliases") or [], key=lambda a: (a != f"{name}.vercel.app", len(a), a))
    return aliases[0] if aliases else None


def file_entries(files: dict[str, bytes]) -> list[dict]:
    return [{"file": p, "sha": hashlib.sha1(d).hexdigest(), "size": len(d)} for p, d in sorted(files.items())]  # noqa: S324


def verify(host: str, expected: bytes, http, egress, *, tries: int = VERIFY_TRIES) -> dict:
    """What decides « En ligne »: Bird's server asks for the public page, as any visitor would (no token, no
    cookie). ``ok`` only for a 200 that is an HTML page; ``exact`` when it is byte for byte the published
    index.html. A login wall (401/403, a redirect) or anything else: not online, with the reason."""
    if not _DOMAIN.match(host or ""):
        return {"ok": False, "why": "address"}
    why = "unreachable"
    seen_other = False
    for i in range(max(1, tries)):
        if i:
            _pause(1.5)
        try:
            status, body, headers = _request(http, egress, "GET", f"https://{host}/", {host},
                                             headers={"Accept": "text/html"}, max_bytes=MAX_FILE)  # fmt: skip
        except VercelError as e:
            why = e.code
            if e.code == "egress":
                break
            continue
        ctype = str(headers.get("content-type") or "").lower()
        if status == 200 and "html" in ctype and body.strip():
            if body != expected and i + 1 < max(1, tries):
                seen_other = True  # the previous version may still be the one served: look again
                continue
            return {"ok": True, "exact": body == expected, "status": 200}
        why = "protected" if status in (401, 403) or 300 <= status < 400 else "not_found" if status == 404 else "status"
        if why == "protected":
            break
    if seen_other and why == "unreachable":
        return {"ok": True, "exact": False, "status": 200}
    return {"ok": False, "why": why}
