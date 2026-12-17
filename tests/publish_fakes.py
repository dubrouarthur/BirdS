"""A fake of the Vercel HTTP API, one of GitHub's MCP server and one of Supabase's Management API, for « Publier »
(tests/test_publish_web.py, tests/test_publish_git.py, tests/test_publish_data.py, scripts/publish_demo.py).

Request and response shapes follow Vercel's documentation (the pages are named in birds/web/publish_vercel.py). It is
a fake: passing against it proves Bird's side of the contract, never the real service's behaviour.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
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
SB_HOST = "api.supabase.com"
SB_CLIENT_ID = "7673bde9-be72-4d75-bd5e-b0dba2c49b38"
SB_CLIENT_SECRET = "sba_test_secret_000000000000"
SB_SECRET_KEY = "sb_secret_" + "X" * 30  # a project's secret key: must never leave this fake towards a page
SB_DB_PASSWORDS: list[str] = []  # every db_pass a test run sent (asserted absent from every answer)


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
        # Deployments from a GitHub repository (create deployment with ``gitSource``: documented; Bird never creates
        # a project linked with ``gitRepository``). What Vercel answers when its GitHub app cannot read the
        # repository is NOT documented: the 400 and its code below are this fake's guess of « a 4xx ».
        self.git_access: set[str] = set()  # « owner/name » (lower case) Vercel's GitHub app can read
        self.github = None  # a FakeGithub: where the commits of a repository are read
        self.git_deploys: list[dict] = []  # every gitSource received
        self.links: dict[str, dict] = {}  # project name -> a ``link`` the person made themselves at Vercel
        self.git_refusal = (400, "repo_not_found")  # what a refused gitSource answers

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
        # Bird never links a project to a repository: Vercel would then deploy every push to it by itself
        assert "gitRepository" not in body, body
        if any(p["name"] == name for p in self.projects.values()):
            return self._err(409, "conflict")
        pid = "prj_" + hashlib.sha1(name.encode()).hexdigest()[:20]
        self.projects[pid] = {"name": name, **({"link": self.links[name]} if name in self.links else {})}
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
        if "gitSource" in body:
            assert "files" not in body  # doc: « cannot be used in combination with files »
            git = body["gitSource"]
            assert set(git) == {"type", "org", "repo", "ref", "sha"} and git["type"] == "github", git
            self.git_deploys.append(git)
            tree = self.github.trees.get(git["sha"]) if self.github else None
            if f"{git['org']}/{git['repo']}".lower() not in self.git_access or tree is None or "git_deploy" in self.fail:
                return self._err(*self.git_refusal)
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
    get_me, list_branches, list_commits (its short form, without ``parents``, unless ``full_commits``), push_files,
    create_repository, search_repositories. A branch has a last commit, a commit
    has a tree; ``push_files`` adds a commit on top (it changes and adds files, deletes none), as the real tool does.
    A fake: passing against it proves Bird's side, never GitHub's behaviour."""

    def __init__(self, login: str = "ines"):
        self.login = login
        self.branches: dict[tuple[str, str], str] = {}  # (« owner/name », branch) -> last commit
        self.trees: dict[str, dict[str, bytes]] = {}  # commit -> files
        self.calls: list[tuple[str, dict]] = []
        self.auth: list[str | None] = []
        self.fail: dict[str, str] = {}  # tool -> the error text GitHub would answer
        self.parents: dict[str, str] = {}  # commit -> the commit it was made on
        self.messages: dict[str, str] = {}  # commit -> its message
        self.before_push = None  # called just before push_files applies (someone commits meanwhile)
        self.lose_answer = False  # push_files applies, then its answer never comes (a timeout)
        self.full_commits = False  # list_commits answers with ``parents`` (else GitHub MCP's short form)

    def seed(self, repo: str, branch: str, files: dict[str, bytes], sha: str | None = None) -> str:
        """A commit on ``branch`` that Bird did not make (``sha``: the commit Bird copied, or someone's push)."""
        sha = sha or hashlib.sha1(json.dumps(sorted((p, d.hex()) for p, d in files.items())).encode()
                                  + str(len(self.trees)).encode()).hexdigest()  # fmt: skip
        if (repo, branch) in self.branches and sha not in self.parents:
            self.parents[sha] = self.branches[(repo, branch)]
        self.branches[(repo, branch)] = sha
        self.trees[sha] = dict(files)
        self.messages.setdefault(sha, "Commit made outside Bird")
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
            if self.before_push:
                self.before_push()
            parent = self.branches.get((full, args["branch"]))
            if parent is None:
                return self._reply(msg, "404 Not Found", error=True)
            tree = {**self.trees[parent], **{f["path"]: f["content"].encode() for f in args["files"]}}
            sha = hashlib.sha1((parent + json.dumps(args, sort_keys=True)).encode()).hexdigest()
            self.branches[(full, args["branch"])] = sha
            self.trees[sha] = tree
            self.parents[sha], self.messages[sha] = parent, args["message"]
            if self.lose_answer:
                raise httpx.ReadTimeout("the answer never came")
            return self._reply(msg, {"ref": f"refs/heads/{args['branch']}", "object": {"sha": sha, "type": "commit"}})
        if name == "list_commits":
            at = self.branches.get((full, args["sha"]), args["sha"])
            out = []
            while at in self.trees and len(out) < args.get("perPage", 30):
                out.append({"sha": at, "html_url": f"https://github.com/{full}/commit/{at}",
                            "commit": {"message": self.messages.get(at, "")},
                            **({"parents": [{"sha": self.parents[at]}] if at in self.parents else []} if self.full_commits else {})})
                at = self.parents.get(at)
            return self._reply(msg, out) if out else self._reply(msg, "404 Not Found", error=True)
        return self._reply(msg, f"unknown tool {name}", error=True)

    @staticmethod
    def _reply(msg, data, error: bool = False) -> httpx.Response:
        text = data if isinstance(data, str) else json.dumps(data)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"],
                                         "result": {"content": [{"type": "text", "text": text}], "isError": error}})


class FakeSupabase:
    """Supabase's Management API with a memory (``httpx.MockTransport(FakeSupabase())``), as far as « Publier » uses
    it: the OAuth token endpoint (authorization code with PKCE, refresh with rotation, revoke), organizations,
    projects (list, read, create, available regions), a project's API keys and ``database/query``.

    Shapes follow the published OpenAPI document (https://api.supabase.com/api/v1-json). The database is NOT a
    Postgres: ``_sql`` understands exactly the statements ``birds/web/publish_data.py`` writes (the ``do`` block of
    one table and the read-only look), and refuses anything else, which is itself a check that Bird sends nothing
    but those. A fake: passing against it proves Bird's side, never Supabase's behaviour."""

    def __init__(self):
        self.orgs = [{"id": "org_1", "slug": "ines-org", "name": "Inès Martin"}]
        self.projects: dict[str, dict] = {}  # ref -> {name, org, region, status, tables, polls}
        self.codes: dict[str, str] = {}  # authorization code -> the PKCE challenge it was issued for
        self.access: dict[str, bool] = {}  # access token -> still valid
        self.refresh_tokens: set[str] = set()
        self.n = 0
        self.calls: list[tuple[str, str]] = []
        self.sql: list[tuple[str, str, bool]] = []  # (ref, query, read_only)
        self.fail: set[str] = set()
        self.ready_after = 1  # polls before a new project is ACTIVE_HEALTHY
        self.legacy_keys = False  # a project that only has the legacy anon / service_role keys
        self.mask_all = False  # without ``reveal=true``, no key value at all (else only the secret ones are hidden)
        self.key_reads: list[bool] = []  # each read of a project's keys: was ``reveal=true`` asked
        self.revoked: list[str] = []
        self.bodies: list[bytes] = []  # every response body (asserted free of secrets by the tests)
        self.add_project("Fête", ref="abcdefghijklmnopqrst")

    # -- what a test prepares

    def add_project(self, name: str, ref: str | None = None, status: str = "ACTIVE_HEALTHY", org: str = "ines-org") -> str:
        ref = ref or "".join(chr(97 + (b % 26)) for b in hashlib.sha256(f"{name}{len(self.projects)}".encode()).digest()[:20])
        self.projects[ref] = {"name": name, "org": org, "region": "eu-west-3", "status": status, "tables": {}, "polls": 0}
        return ref

    def foreign_table(self, ref: str, name: str, columns=("id", "title")) -> None:
        """A table the person made themselves (no Bird comment, no row level security)."""
        self.projects[ref]["tables"][name] = {"note": "", "rls": False, "columns": list(columns), "policies": []}

    def authorize(self, query: dict) -> str:
        """What the consent screen does when the person allows: a code bound to the PKCE challenge of the request."""
        assert query["client_id"] == [SB_CLIENT_ID] and query["response_type"] == ["code"], query
        assert query["code_challenge_method"] == ["S256"] and len(query["code_challenge"][0]) == 43, query
        assert query["redirect_uri"][0].endswith("/api/publish/supabase/oauth/callback"), query
        self.n += 1
        code = f"sbcode_{self.n:04d}_abcdefgh"
        self.codes[code] = query["code_challenge"][0]
        return code

    def expire(self) -> None:
        """Every access token issued so far stops working (as after its hour)."""
        for t in self.access:
            self.access[t] = False

    # -- the HTTP side

    def __call__(self, request: httpx.Request) -> httpx.Response:
        r = self._serve(request)
        self.bodies.append(r.content)
        return r

    @staticmethod
    def _j(status: int, body) -> httpx.Response:
        return httpx.Response(status, json=body)

    def _issue(self) -> dict:
        self.n += 1
        access, refresh = f"sbp_oauth_{self.n:04d}_" + "A" * 24, f"sbr_{self.n:04d}_" + "R" * 24
        self.access[access] = True
        self.refresh_tokens.add(refresh)
        return {"access_token": access, "refresh_token": refresh, "expires_in": 3600, "token_type": "Bearer", "project_refs": None}

    def _serve(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == SB_HOST, request.url.host
        path, method = request.url.path, request.method
        self.calls.append((method, path))
        if "down" in self.fail:
            return self._j(503, {"message": "unavailable"})
        if path == "/v1/oauth/token" and method == "POST":
            return self._token(request)
        if path == "/v1/oauth/revoke" and method == "POST":
            body = json.loads(request.content)
            assert set(body) == {"client_id", "client_secret", "refresh_token"}
            if body["client_id"] != SB_CLIENT_ID or body["client_secret"] != SB_CLIENT_SECRET:
                return self._j(401, {"message": "Unauthorized"})
            self.revoked.append(body["refresh_token"])
            self.refresh_tokens.discard(body["refresh_token"])
            return httpx.Response(204)
        auth = request.headers.get("authorization") or ""
        if not self.access.get(auth.removeprefix("Bearer ")):
            return self._j(401, {"message": "Unauthorized"})
        q = parse_qs(request.url.query.decode())
        if path == "/v1/organizations" and method == "GET":
            return self._j(200, self.orgs)
        if path == "/v1/projects/available-regions" and method == "GET":
            assert q.get("organization_slug") and any(o["slug"] == q["organization_slug"][0] for o in self.orgs)
            if "regions" in self.fail:  # the endpoint is beta: it may well answer an error
                return self._j(503, {"message": "Service Unavailable"})
            groups = [{"name": "Europe", "code": "emea", "type": "smartGroup"}, {"name": "Americas", "code": "americas", "type": "smartGroup"},
                      {"name": "Asia-Pacific", "code": "apac", "type": "smartGroup"}]
            return self._j(200, {"recommendations": {"smartGroup": groups[0], "specific": []}, "all": {"smartGroup": groups, "specific": []}})
        if path == "/v1/projects" and method == "GET":
            return self._j(200, [self._project(ref) for ref in self.projects])
        if path == "/v1/projects" and method == "POST":
            return self._create(json.loads(request.content))
        m = re.fullmatch(r"/v1/projects/([a-z]{20})(/.*)?", path)
        if not m or m.group(1) not in self.projects:
            return self._j(404, {"message": "Project not found"})
        ref, rest = m.group(1), m.group(2) or ""
        p = self.projects[ref]
        if rest == "" and method == "GET":
            p["polls"] += 1
            if p["status"] == "COMING_UP" and p["polls"] > self.ready_after and "init" not in self.fail:
                p["status"] = "ACTIVE_HEALTHY"
            if p["status"] == "COMING_UP" and "init" in self.fail:
                p["status"] = "INIT_FAILED"
            return self._j(200, self._project(ref))
        if rest == "/api-keys" and method == "GET":
            reveal = q.get("reveal") == ["true"]
            assert q.get("reveal") in (None, ["true"]), q
            self.key_reads.append(reveal)
            if "keys" in self.fail:
                return self._j(200, [{"name": "secret", "type": "secret", "api_key": SB_SECRET_KEY if reveal else None}])
            anon = _jwt({"role": "anon", "ref": ref})
            legacy = [{"name": "anon", "type": "legacy", "api_key": anon},
                      {"name": "service_role", "type": "legacy", "api_key": _jwt({"role": "service_role", "ref": ref})}]
            new = [{"name": "default", "type": "publishable", "api_key": "sb_publishable_" + ref[:10] + "0123456789"},
                   {"name": "default", "type": "secret", "api_key": SB_SECRET_KEY}]
            keys = legacy if self.legacy_keys else legacy + new
            if not reveal:
                # the documentation: ``reveal=true`` is what shows the secret values. Whether a publishable value
                # comes without it is not stated: ``mask_all`` plays the stricter reading (every value hidden)
                keys = [{**k, "api_key": None} if self.mask_all or k["type"] == "secret" or k["name"] == "service_role" else k
                        for k in keys]  # fmt: skip
            return self._j(200, keys)
        if rest == "/database/query" and method == "POST":
            body = json.loads(request.content)
            assert set(body) == {"query", "read_only"} and isinstance(body["read_only"], bool), body
            self.sql.append((ref, body["query"], body["read_only"]))
            if p["status"] != "ACTIVE_HEALTHY":
                return self._j(400, {"message": "project is not ready"})
            return self._sql(p, body["query"], body["read_only"])
        return self._j(404, {"message": "Not found"})

    def _token(self, request) -> httpx.Response:
        assert request.headers["content-type"].startswith("application/x-www-form-urlencoded")
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        basic = "Basic " + base64.b64encode(f"{SB_CLIENT_ID}:{SB_CLIENT_SECRET}".encode()).decode()
        if request.headers.get("authorization") != basic:  # the guide: the client id and secret as HTTP Basic
            return self._j(401, {"message": "Unauthorized"})
        assert "client_secret" not in form
        if form.get("grant_type") == "authorization_code":
            challenge = self.codes.pop(form.get("code", ""), None)  # a code is used once
            made = base64.urlsafe_b64encode(hashlib.sha256(form.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
            if challenge is None or made != challenge or not form.get("redirect_uri", "").endswith("/api/publish/supabase/oauth/callback"):
                return self._j(400, {"error": "invalid_grant"})
            return self._j(201, self._issue())
        if form.get("grant_type") == "refresh_token":
            if "token_busy" in self.fail:
                return self._j(503, {"message": "unavailable"})
            if form.get("refresh_token") not in self.refresh_tokens:
                return self._j(400, {"error": "invalid_grant"})
            self.refresh_tokens.discard(form["refresh_token"])  # rotation: a refresh token is used once
            return self._j(201, self._issue())
        return self._j(400, {"error": "unsupported_grant_type"})

    def _project(self, ref: str) -> dict:
        p = self.projects[ref]
        return {"id": ref, "ref": ref, "organization_id": "org_1", "organization_slug": p["org"], "name": p["name"],
                "region": p["region"], "created_at": "2026-12-17T10:00:00Z", "status": p["status"],
                "database": {"host": f"db.{ref}.supabase.co", "version": "17", "postgres_engine": "17", "release_channel": "ga"}}

    def _create(self, body: dict) -> httpx.Response:
        assert set(body) == {"name", "organization_slug", "db_pass", "region_selection"}, sorted(body)
        assert body["region_selection"]["type"] == "smartGroup" and len(body["db_pass"]) >= 32
        SB_DB_PASSWORDS.append(body["db_pass"])
        if "plan" in self.fail:
            return self._j(402, {"message": "The organization has reached its project limit"})
        if not any(o["slug"] == body["organization_slug"] for o in self.orgs):
            return self._j(403, {"message": "Forbidden"})
        ref = self.add_project(body["name"], status="COMING_UP", org=body["organization_slug"])
        self.projects[ref]["region"] = {"emea": "eu-west-3", "americas": "us-east-1", "apac": "ap-southeast-1"}[body["region_selection"]["code"]]
        out = self._project(ref)
        out.pop("database")
        return self._j(201, out)

    # -- the « database »: exactly the statements publish_data.py writes

    _LOOK = re.compile(r"select c\.relname as name, .* where n\.nspname = 'public' and c\.relname in \(([a-z0-9_', ]+)\)", re.S)
    _DO = re.compile(r"do \$bird\$\nbegin\n(.*)end\n\$bird\$;", re.S)

    def _sql(self, p: dict, query: str, read_only: bool) -> httpx.Response:
        look = self._LOOK.fullmatch(query)
        if look:
            names = re.findall(r"'([a-z][a-z0-9_]*)'", look.group(1))
            # ``reader``: Bird's read policy as Postgres keeps it (pg_policies.roles and .qual), null when absent
            return self._j(201, [{"name": n, "note": t["note"], "rls": t["rls"], "columns": list(t["columns"]),
                                  "reader": t.get("reader")} for n, t in p["tables"].items() if n in names])
        do = self._DO.fullmatch(query)
        if read_only or not do:
            return self._j(400, {"message": "syntax error"})
        work = json.loads(json.dumps(p["tables"]))  # the block is applied whole or not at all
        existed = False  # the policy the last « if not exists » looked for was already there (its « else » runs)
        for stmt in [x.strip() for x in re.split(r";\n", do.group(1)) if x.strip()]:
            if stmt == "end if":
                continue
            name = (re.search(r'public\."([a-z][a-z0-9_]*)"', stmt) or [None, None])[1]
            if name is None:
                return self._j(400, {"message": "syntax error"})
            if "sql:" + name in self.fail:
                return self._j(400, {"message": f"permission denied for table {name}"})
            if stmt.startswith("create table if not exists"):
                cols = re.findall(r'^\s+"([a-z][a-z0-9_]*)" ', stmt, re.M)
                work.setdefault(name, {"note": "", "rls": False, "columns": cols, "policies": []})
            elif stmt.startswith("alter table") and "add column if not exists" in stmt:
                col = re.search(r'add column if not exists "([a-z][a-z0-9_]*)" ', stmt)[1]
                if col not in work[name]["columns"]:
                    work[name]["columns"].append(col)
            elif stmt.startswith("alter table") and stmt.endswith("enable row level security"):
                work[name]["rls"] = True
            elif stmt.startswith("if not exists (select 1 from pg_policies"):
                pol = re.search(r'create policy "([a-z_]+)" on', stmt)[1]
                existed = pol in work[name]["policies"]
                if not existed:
                    work[name]["policies"].append(pol)
                    if pol == "bird_read":
                        work[name]["reader"] = self._reader(stmt)
            elif stmt.startswith("else\n") and "alter policy" in stmt:
                pol = re.search(r'alter policy "([a-z_]+)" on', stmt)[1]
                assert pol == "bird_read", stmt  # the only policy Bird sets back in place
                if existed and "noalter" not in self.fail:  # « noalter »: the change silently does not hold
                    work[name]["reader"] = self._reader(stmt)
            elif stmt.startswith("grant "):
                continue
            elif stmt.startswith("comment on table"):
                work[name]["note"] = re.search(r"is '([a-z0-9:]+)'", stmt)[1]
            else:
                return self._j(400, {"message": "statement not understood by the fake: " + stmt[:60]})
        p["tables"] = work
        return self._j(201, [])

    @staticmethod
    def _reader(stmt: str) -> dict:
        """pg_policies' roles and condition of a read policy, as Postgres would show them."""
        m = re.search(r" to ([a-z, ]+?) using \((.*)\)$", stmt, re.S)
        qual = m[2].strip()
        return {"roles": [r.strip() for r in m[1].split(",")],
                "qual": "true" if qual == "true" else "(( SELECT auth.uid() AS uid) = user_id)" if "auth.uid()" in qual else qual}


def _jwt(payload: dict) -> str:
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{part({'alg': 'HS256', 'typ': 'JWT'})}.{part(payload)}.{'s' * 43}"
