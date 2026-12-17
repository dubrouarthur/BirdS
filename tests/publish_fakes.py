"""A fake of the Vercel HTTP API for « Publier » (tests/test_publish_web.py, scripts/publish_demo.py).

Request and response shapes follow Vercel's documentation (the pages are named in birds/web/publish_vercel.py). It is
a fake: passing against it proves Bird's side of the contract, never the real service's behaviour.
"""

from __future__ import annotations

import hashlib
import json
from urllib.parse import parse_qs

import httpx

CLIENT_ID = "oac_testclient0000000000"
CLIENT_SECRET = "test_vercel_secret_0000"
CODE = "code_abcdefgh12345678"
TOKEN = "vca_" + "T" * 40
SHORT = "vca_" + "S" * 40
INSTALL = "icfg_test0000000000000001"
TEAM = "team_test000000000001"


class FakeVercel:
    """``httpx.MockTransport(FakeVercel())``. ``fail``: a set of step names to refuse (see ``__call__``)."""

    def __init__(self, team: str | None = TEAM, slug: str = "ines-martin"):
        self.team, self.slug = team, slug
        self.projects: dict[str, dict] = {}
        self.blobs: dict[str, bytes] = {}
        self.deployments: dict[str, dict] = {}
        self.sites: dict[str, dict[str, bytes]] = {}  # host -> files served
        self.calls: list[tuple[str, str]] = []
        self.auth: list[str] = []
        self.fail: set[str] = set()
        self.short_lived = True
        self.exchanges = 0
        self.removed: list[str] = []
        self.taken: set[str] = set()  # <name>.vercel.app already used by someone else
        self.polls_before_ready = 1
        self.protected = False
        self.alias_polls = 1  # polls where the build is READY and the address not assigned yet
        self.selection = "all"  # what the person chose at install: "all" or "selected" projects
        self.no_sso = False  # the account may not set the protection through an integration
        self.refuse_pinned = False  # Vercel answers 400 to the pinned project settings
        self.settings_seen: list[dict] = []
        self.no_long_token = False  # an integration set to short-lived tokens only

    # -- helpers

    @staticmethod
    def _j(status: int, body) -> httpx.Response:
        return httpx.Response(status, json=body)

    def _err(self, status: int, code: str) -> httpx.Response:
        return self._j(status, {"error": {"code": code, "message": f"secret detail that must not leak {TOKEN}"}})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host, path, method = request.url.host, request.url.path, request.method
        self.calls.append((method, f"{host}{path}"))
        if host.endswith(".vercel.app"):
            return self._site(host, path)
        assert host == "api.vercel.com", host
        if path == "/v2/oauth/access_token":
            return self._oauth(request)
        auth = request.headers.get("authorization") or ""
        self.auth.append(auth)
        if auth not in ("Bearer " + TOKEN, "Bearer " + SHORT) or "auth" in self.fail:
            return self._err(401, "invalid_token")
        q = parse_qs(request.url.query.decode())
        if self.team and q.get("teamId") != [self.team]:
            return self._err(403, "forbidden")
        if path == f"/v2/teams/{self.team}" and method == "GET":
            return self._j(200, {"id": self.team, "slug": self.slug, "name": "Inès Martin"})
        if path == "/v2/user" and method == "GET":
            return self._j(200, {"user": {"username": self.slug}})
        if path == "/v11/projects" and method == "POST":
            return self._create(json.loads(request.content))
        if path.startswith("/v9/projects/"):
            pid = path.rsplit("/", 1)[1]
            if pid not in self.projects:
                return self._err(404, "not_found")
            if method == "DELETE":
                proj = self.projects.pop(pid)
                self.sites.pop(proj.get("host", ""), None)
                return httpx.Response(204)
            return self._j(200, {"id": pid, "name": self.projects[pid]["name"]})
        if path == "/v2/files" and method == "POST":
            return self._upload(request)
        if path == "/v13/deployments" and method == "POST":
            return self._deploy(json.loads(request.content), q)
        if path.startswith("/v13/deployments/") and method == "GET":
            return self._poll(path.rsplit("/", 1)[1])
        if path.startswith("/v1/integrations/configuration/") and method == "GET":
            return self._j(200, {"id": path.rsplit("/", 1)[1], "projectSelection": self.selection,
                                 "scopes": ["read-write:project", "read-write:deployment"]})
        if path.startswith("/v1/integrations/configuration/") and method == "DELETE":
            self.removed.append(path.rsplit("/", 1)[1])
            return httpx.Response(204)
        return self._err(404, "not_found")

    def _oauth(self, request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        assert request.headers["content-type"].startswith("application/x-www-form-urlencoded")
        if form.get("client_id") != CLIENT_ID or form.get("client_secret") != CLIENT_SECRET:
            return self._j(401, {"error": "invalid_client"})
        if form.get("grant_type") == "client_credentials":
            if "token_busy" in self.fail:
                return self._j(503, {"error": "temporarily_unavailable"})
            if not self.short_lived:
                return self._j(400, {"error": "unsupported_grant_type"})
            if form.get("installation_id") != INSTALL or "token" in self.fail:
                return self._j(400, {"error": "invalid_grant"})
            return self._j(200, {"access_token": SHORT, "token_type": "Bearer", "expires_in": 3600,
                                 "installation_id": INSTALL, "user_id": "usr_1", "team_id": self.team,
                                 "scope": "read-write:project read-write:deployment"})
        if form.get("code") != CODE or not form.get("redirect_uri", "").endswith("/api/publish/vercel/oauth/callback"):
            return self._j(400, {"error": "invalid_grant"})
        self.exchanges += 1
        return self._j(200, {"token_type": "Bearer", **({} if self.no_long_token else {"access_token": TOKEN}),
                             "installation_id": INSTALL, "user_id": "usr_1", "team_id": self.team})

    def _create(self, body: dict) -> httpx.Response:
        if "scope" in self.fail:
            return self._err(403, "forbidden")
        if self.no_sso and "ssoProtection" in body:
            return self._err(403, "forbidden")
        assert body["framework"] is None and body.get("ssoProtection") is None
        name = body["name"]
        if any(p["name"] == name for p in self.projects.values()):
            return self._err(409, "conflict")
        pid = "prj_" + hashlib.sha1(name.encode()).hexdigest()[:20]
        self.projects[pid] = {"name": name}
        return self._j(200, {"id": pid, "name": name, "framework": None})

    def _upload(self, request) -> httpx.Response:
        data = request.content
        sha = request.headers.get("x-vercel-digest")
        assert request.headers["content-type"] == "application/octet-stream"
        assert request.headers["content-length"] == str(len(data))
        if "upload" in self.fail or sha != hashlib.sha1(data).hexdigest():
            return self._err(400, "bad_request")
        self.blobs[sha] = data
        return self._j(200, {"urls": []})

    def _deploy(self, body: dict, q: dict) -> httpx.Response:
        assert q.get("skipAutoDetectionConfirmation") == ["1"]
        assert body["target"] == "production"
        self.settings_seen.append(body["projectSettings"])
        pinned = {"framework": None, "buildCommand": "", "installCommand": "", "outputDirectory": "."}
        if body["projectSettings"] == pinned:
            if self.refuse_pinned:
                return self._err(400, "bad_request")
        else:
            assert body["projectSettings"] == {"framework": None}
        proj = self.projects.get(body["project"])
        if proj is None or "deploy" in self.fail:
            return self._err(400, "bad_request")
        files = {}
        for f in body["files"]:
            if f["sha"] not in self.blobs or len(self.blobs[f["sha"]]) != f["size"]:
                return self._j(400, {"error": {"code": "missing_files", "missing": [f["sha"]]}})
            files[f["file"]] = self.blobs[f["sha"]]
        name = proj["name"]
        host = proj.get("host") or (f"{name}-ines.vercel.app" if f"{name}.vercel.app" in self.taken else f"{name}.vercel.app")
        proj["host"] = host
        did = "dpl_" + hashlib.sha1(json.dumps(body, sort_keys=True).encode() + str(len(self.deployments)).encode()).hexdigest()[:24]
        self.deployments[did] = {"id": did, "host": host, "files": files, "polls": 0, "name": name}
        return self._j(200, {"id": did, "url": f"{name}-abc123.vercel.app", "readyState": "QUEUED", "alias": []})

    def _poll(self, did: str) -> httpx.Response:
        d = self.deployments.get(did)
        if d is None:
            return self._err(404, "not_found")
        d["polls"] += 1
        if "build" in self.fail:
            return self._j(200, {"id": did, "readyState": "ERROR", "alias": []})
        if d["polls"] < self.polls_before_ready:
            return self._j(200, {"id": did, "readyState": "BUILDING", "alias": []})
        ready = {"id": did, "readyState": "READY", "url": f"{d['name']}-abc123.vercel.app",
                 "alias": [d["host"], f"{d['name']}-git-main.vercel.app"]}
        if "alias" in self.fail:
            return self._j(200, {**ready, "aliasAssigned": False, "aliasError": {"code": "x", "message": "y"}})
        if d["polls"] < self.polls_before_ready + self.alias_polls:
            return self._j(200, {**ready, "aliasAssigned": False, "aliasError": None})  # built, not served yet
        self.sites[d["host"]] = d["files"]
        return self._j(200, {**ready, "aliasAssigned": True, "aliasError": None})

    def _site(self, host: str, path: str) -> httpx.Response:
        if self.protected:
            return httpx.Response(401, text="Authentication Required", headers={"content-type": "text/html"})
        files = self.sites.get(host)
        if files is None:
            return httpx.Response(404, text="DEPLOYMENT_NOT_FOUND")
        if "verify" in self.fail:
            return httpx.Response(500, text="oops")
        name = path.lstrip("/") or "index.html"
        if name not in files:
            return httpx.Response(404, text="not found")
        ctype = "text/html; charset=utf-8" if name.endswith(".html") else "text/plain"
        return httpx.Response(200, content=files[name], headers={"content-type": ctype})
