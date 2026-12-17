"""A fake of the Vercel HTTP API, and one of GitHub's MCP server, for « Publier » (tests/test_publish_web.py,
tests/test_publish_git.py, scripts/publish_demo.py).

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
GH_TOKEN = "gho_" + "G" * 36
GH_HOST = "api.githubcopilot.com"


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
        self.refuse_pinned = False  # Vercel answers 400 to the pinned project settings
        self.settings_seen: list[dict] = []
        self.no_long_token = False  # an integration set to short-lived tokens only
        # Deployments from a GitHub repository (create project with ``gitRepository``, create deployment with
        # ``gitSource``: both documented). What Vercel answers when its GitHub app cannot read the repository is
        # NOT documented: the 400 and its code below are this fake's guess of « a 4xx ».
        self.git_access: set[str] = set()  # « owner/name » (lower case) Vercel's GitHub app can read
        self.github = None  # a FakeGithub: where the commits of a repository are read
        self.git_deploys: list[dict] = []  # every gitSource received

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
            return self._j(200, {"id": pid, "name": self.projects[pid]["name"],
                                 **({"link": self.projects[pid]["link"]} if self.projects[pid].get("link") else {})})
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
        if "ssoProtection" in body:  # as Vercel: « Integrations cannot modify Vercel Authentication settings »
            return self._err(403, "forbidden")
        assert body["framework"] is None
        name = body["name"]
        if any(p["name"] == name for p in self.projects.values()):
            return self._err(409, "conflict")
        link = None
        if "gitRepository" in body:
            git = body["gitRepository"]
            assert set(git) == {"type", "repo"} and git["type"] == "github" and git["repo"].count("/") == 1, git
            if git["repo"].lower() not in self.git_access:
                return self._err(400, "repo_not_found")
            org, repo = git["repo"].split("/")
            link = {"type": "github", "org": org, "repo": repo, "repoId": 1, "productionBranch": "main",
                    "gitCredentialId": "cred_1", "deployHooks": []}
        pid = "prj_" + hashlib.sha1(name.encode()).hexdigest()[:20]
        self.projects[pid] = {"name": name, **({"link": link} if link else {})}
        return self._j(200, {"id": pid, "name": name, "framework": None, **({"link": link} if link else {})})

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
        if "gitSource" in body:
            assert "files" not in body  # doc: « cannot be used in combination with files »
            git = body["gitSource"]
            assert set(git) == {"type", "org", "repo", "ref", "sha"} and git["type"] == "github", git
            self.git_deploys.append(git)
            tree = self.github.trees.get(git["sha"]) if self.github else None
            if f"{git['org']}/{git['repo']}".lower() not in self.git_access or tree is None or "git_deploy" in self.fail:
                return self._err(400, "repo_not_found")
            files = dict(tree)  # the whole repository at that commit is what gets served
        for f in body.get("files") or []:
            if f["sha"] not in self.blobs or len(self.blobs[f["sha"]]) != f["size"]:
                return self._j(400, {"error": {"code": "missing_files", "missing": [f["sha"]]}})
            files[f["file"]] = self.blobs[f["sha"]]
        name = proj["name"]
        host = proj.get("host") or (f"{name}-ines.vercel.app" if f"{name}.vercel.app" in self.taken else f"{name}.vercel.app")
        proj["host"] = host
        did = "dpl_" + hashlib.sha1(json.dumps(body, sort_keys=True).encode() + str(len(self.deployments)).encode()).hexdigest()[:24]
        self.deployments[did] = {"id": did, "host": host, "files": files, "polls": 0, "name": name,
                                 "git": "gitSource" in body}
        return self._j(200, {"id": did, "url": f"{name}-abc123.vercel.app", "readyState": "QUEUED", "alias": []})

    def _poll(self, did: str) -> httpx.Response:
        d = self.deployments.get(did)
        if d is None:
            return self._err(404, "not_found")
        d["polls"] += 1
        if "build" in self.fail or ("git_build" in self.fail and d.get("git")):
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


class FakeGithub:
    """GitHub's MCP server with a memory (``httpx.MockTransport(FakeGithub())``), as far as « Publier » uses it:
    get_me, list_branches, push_files, create_repository, search_repositories. A branch has a last commit, a commit
    has a tree; ``push_files`` adds a commit on top (it changes and adds files, deletes none), as the real tool does.
    A fake: passing against it proves Bird's side, never GitHub's behaviour."""

    def __init__(self, login: str = "ines"):
        self.login = login
        self.branches: dict[tuple[str, str], str] = {}  # (« owner/name », branch) -> last commit
        self.trees: dict[str, dict[str, bytes]] = {}  # commit -> files
        self.calls: list[tuple[str, dict]] = []
        self.auth: list[str | None] = []
        self.fail: dict[str, str] = {}  # tool -> the error text GitHub would answer

    def seed(self, repo: str, branch: str, files: dict[str, bytes], sha: str | None = None) -> str:
        """A commit on ``branch`` that Bird did not make (``sha``: the commit Bird copied, or someone's push)."""
        sha = sha or hashlib.sha1(json.dumps(sorted((p, d.hex()) for p, d in files.items())).encode()
                                  + str(len(self.trees)).encode()).hexdigest()  # fmt: skip
        self.branches[(repo, branch)] = sha
        self.trees[sha] = dict(files)
        return sha

    def pushes(self) -> list[dict]:
        return [a for n, a in self.calls if n == "push_files"]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == GH_HOST, request.url.host
        self.auth.append(request.headers.get("authorization"))
        if request.headers.get("authorization") != "Bearer " + GH_TOKEN:
            return httpx.Response(401, text="Bad credentials")
        msg = json.loads(request.content or b"{}")
        if "id" not in msg:
            return httpx.Response(202)
        if msg["method"] == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": {
                "protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                "serverInfo": {"name": "github-mcp-server", "version": "0.0"}}}, headers={"Mcp-Session-Id": "s1"})
        name, args = msg["params"]["name"], msg["params"]["arguments"]
        self.calls.append((name, args))
        if name in self.fail:
            return self._reply(msg, self.fail[name], error=True)
        full = f"{args.get('owner')}/{args.get('repo')}"
        if name == "get_me":
            return self._reply(msg, {"login": self.login, "name": "Inès", "html_url": f"https://github.com/{self.login}"})
        if name == "search_repositories":
            repos = sorted({r for r, _ in self.branches})
            return self._reply(msg, {"total_count": len(repos), "items": [
                {"full_name": r, "private": True, "default_branch": "main", "html_url": f"https://github.com/{r}"} for r in repos]})
        if name == "list_branches":
            found = [{"name": b, "commit": {"sha": sha}} for (r, b), sha in self.branches.items() if r == full]
            return self._reply(msg, found) if found else self._reply(msg, "404 Not Found", error=True)
        if name == "create_repository":
            full = f"{self.login}/{args['name']}"
            if any(r == full for r, _ in self.branches):
                return self._reply(msg, "422 name already exists on this account", error=True)
            assert args.get("autoInit") is True
            self.seed(full, "main", {"README.md": f"# {args['name']}\n".encode()})
            return self._reply(msg, {"full_name": full, "html_url": f"https://github.com/{full}", "private": args["private"]})
        if name == "push_files":
            parent = self.branches.get((full, args["branch"]))
            if parent is None:
                return self._reply(msg, "404 Not Found", error=True)
            tree = {**self.trees[parent], **{f["path"]: f["content"].encode() for f in args["files"]}}
            sha = hashlib.sha1((parent + json.dumps(args, sort_keys=True)).encode()).hexdigest()
            self.branches[(full, args["branch"])] = sha
            self.trees[sha] = tree
            return self._reply(msg, {"ref": f"refs/heads/{args['branch']}", "object": {"sha": sha, "type": "commit"}})
        return self._reply(msg, f"unknown tool {name}", error=True)

    @staticmethod
    def _reply(msg, data, error: bool = False) -> httpx.Response:
        text = data if isinstance(data, str) else json.dumps(data)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"],
                                         "result": {"content": [{"type": "text", "text": text}], "isError": error}})
