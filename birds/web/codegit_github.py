"""Publishing a code project on GitHub with the person's own GitHub connection, through GitHub's MCP server.

Bird holds no GitHub token of its own for anyone's repositories: the token is the one the person gave (a personal
access token typed in « Connecter GitHub », or the OAuth sign-in when the operator set up a GitHub OAuth app), sealed
by the server (``studio/seal.py``, bound to its owner and to GitHub's MCP address) and opened only in memory for the
calls of one request. It never reaches the browser in clear, never the model, never a log.

Before anything is pushed, ``scan`` lists what deserves a second look: files that look like secrets (``.env``, keys,
tokens inside a file), executables (an executable bit, a program's magic bytes, ``.exe`` / ``.dll`` / ``.so``…),
binary files the GitHub MCP server cannot carry (left out, said), and very large files. The page shows them on the
confirmation card; the push is refused until the person ticks the matching box (``ack``).
"""

from __future__ import annotations

import json
import re

from birds.harness import mcp_github

from .studio import mcp, seal

GITHUB_MCP = mcp_github.GITHUB_MCP
MAX_PUSH_FILES = 300
MAX_PUSH_BYTES = 4_000_000
LARGE = 1_000_000

_SECRET_NAMES = re.compile(
    r"(?i)(?:^|/)(?:\.env(?:\.(?!example$|sample$|template$|dist$)[\w.-]+)?|id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?|"
    r"[^/]*\.(?:pem|key|p12|pfx|jks|keystore|kdbx|ppk)|\.npmrc|\.pypirc|\.netrc|\.git-credentials|"
    r"credentials(?:\.json)?|secrets?\.(?:json|ya?ml|toml)|service[-_]account[^/]*\.json)$"
)
_SECRET_TEXT = (
    ("private_key", re.compile(rb"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY")),
    ("aws_key", re.compile(rb"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("api_key", re.compile(rb"\b(?:hf_[A-Za-z0-9]{28,}|sk-[A-Za-z0-9_-]{24,}|sk_live_[A-Za-z0-9]{20,}|xox[abpr]-[A-Za-z0-9-]{10,}|"
                           rb"AIza[0-9A-Za-z_-]{35})")),
    ("password", re.compile(rb"(?im)^\s*(?:export\s+)?[A-Z0-9_]*(?:PASSWORD|SECRET|TOKEN|API_KEY)[A-Z0-9_]*\s*[=:]\s*"
                            rb"['\"]?[^\s'\"$<{]{8,}")),
)  # fmt: skip
_EXEC_EXT = re.compile(r"(?i)\.(?:exe|dll|so|dylib|bin|msi|com|scr|jar|apk|app|dmg|deb|rpm|elf|o|a|class|pyc)$")
_MAGIC = (b"\x7fELF", b"MZ", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa")


def scan(files: dict[str, tuple[str, bytes]]) -> dict:
    """{"secrets": [{path, why}], "executables": [{path, why}], "binary": [path], "large": [path], "count",
    "bytes"}: what the confirmation card shows before a push."""
    secrets, execs, binary, large, total = [], [], [], [], 0
    for path, (mode, data) in sorted(files.items()):
        total += len(data)
        if _SECRET_NAMES.search(path):
            secrets.append({"path": path, "why": "name"})
        else:
            hit = next((why for why, rx in _SECRET_TEXT if rx.search(data)), None)
            if hit:
                secrets.append({"path": path, "why": hit})
        if mode == "100755":
            execs.append({"path": path, "why": "mode"})
        elif data[:4].startswith(_MAGIC) and (data[:2] != b"MZ" or b"PE\0\0" in data[:1024]):
            execs.append({"path": path, "why": "magic"})
        elif _EXEC_EXT.search(path):
            execs.append({"path": path, "why": "extension"})
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            binary.append(path)
            continue
        if b"\0" in data:
            binary.append(path)
        elif len(data) > LARGE:
            large.append(path)
    return {"secrets": secrets[:50], "executables": execs[:50], "binary": binary, "large": large[:50],
            "count": len(files), "bytes": total}  # fmt: skip


def needs_ack(report: dict) -> list[str]:
    return [k for k in ("secrets", "executables") if report.get(k)]


class GithubError(Exception):
    """A failure with a code for the page (``code``) and Bird's own sentence (``hint``), never GitHub's raw text."""

    def __init__(self, code: str, hint: str = ""):
        super().__init__(code)
        self.code, self.hint = code, hint


def _text(result: dict) -> str:
    parts = [str(i.get("text") or "") for i in result.get("content") or [] if isinstance(i, dict)
             and i.get("type") == "text"]  # fmt: skip
    if not any(p.strip() for p in parts) and result.get("structuredContent") is not None:
        parts = [json.dumps(result["structuredContent"])]
    return "\n".join(parts)


class Github:
    """The calls of one request, on one MCP session. ``http``: tests pass a mock transport."""

    def __init__(self, token: str, *, policy: mcp.Policy | None = None, http=None, lang: str = "fr"):
        self.lang = "en" if lang == "en" else "fr"
        self.client = mcp.McpClient(GITHUB_MCP, mcp.auth_headers("bearer", token), policy=policy, http=http,
                                    timeout=30.0)  # fmt: skip
        self.calls: list[str] = []

    def close(self) -> None:
        self.client.close()

    def call(self, tool: str, args: dict):
        self.calls.append(tool)
        try:
            result = self.client.call_tool(tool, args)
        except mcp.McpError as e:
            code = mcp.public_code(e.code)
            hint = mcp_github.explain(e.detail, self.lang) if e.code == "tool_error" else None
            raise GithubError(mcp_github.explain_code(e.detail) or code if e.code == "tool_error" else code,
                              hint or mcp.message(code, self.lang)) from None  # fmt: skip
        text = _text(result)
        if result.get("isError") is True:
            raise GithubError(mcp_github.explain_code(text) or "tool_error",
                              mcp_github.explain(text, self.lang) or mcp.message("tool_error", self.lang))  # fmt: skip
        try:
            return json.loads(text)
        except ValueError:
            return text

    def me(self) -> dict:
        got = self.call("get_me", {})
        if not isinstance(got, dict) or not isinstance(got.get("login"), str):
            raise GithubError("bad_answer", mcp.message("rpc_error", self.lang))
        return {"login": got["login"][:60], "name": str(got.get("name") or "")[:80],
                "url": mcp_github._link(got.get("html_url"))}  # fmt: skip

    def repos(self, login: str, query: str = "") -> list[dict]:
        q = f"user:{login} {query}".strip() if not query or "/" not in query else query
        got = self.call("search_repositories", {"query": q[:200], "perPage": 30})
        out = []
        for r in mcp_github._items(got):
            if isinstance(r, dict) and isinstance(r.get("full_name"), str):
                out.append({"full_name": r["full_name"][:120], "private": bool(r.get("private")),
                            "default_branch": str(r.get("default_branch") or "main")[:100],
                            "url": mcp_github._link(r.get("html_url")),
                            "description": str(r.get("description") or "")[:200]})  # fmt: skip
        return out

    def branches(self, owner: str, repo: str) -> list[str]:
        """The repository's branch names (the first 100), for the branch picker of « Connecter un dépôt »."""
        got = self.call("list_branches", {"owner": owner, "repo": repo, "perPage": 100})
        out = []
        for b in mcp_github._items(got):
            name = b.get("name") if isinstance(b, dict) else None
            if isinstance(name, str) and 0 < len(name) <= 100 and name not in out:
                out.append(name)
        return out

    def tip(self, owner: str, repo: str, branch: str) -> str | None:
        """The last commit of ``branch`` as GitHub lists it (``list_branches``), or None when the branch is not in
        the list or comes without a commit: what « Publier » compares with the commits Bird knows before it pushes."""
        got = self.call("list_branches", {"owner": owner, "repo": repo, "perPage": 100})
        for b in mcp_github._items(got):
            if isinstance(b, dict) and b.get("name") == branch:
                sha = (b.get("commit") or {}).get("sha") if isinstance(b.get("commit"), dict) else None
                return sha.lower() if isinstance(sha, str) and re.fullmatch(r"[0-9a-fA-F]{40}", sha) else None
        return None

    def history(self, owner: str, repo: str, sha: str, n: int = 2) -> list[dict]:
        """The last ``n`` commits from ``sha`` as GitHub lists them (``list_commits``): [{"sha", "message",
        "parents"}], ``parents`` None when GitHub's answer does not carry them (its short form of a commit). What
        « Publier » reads after a push, to know the commit it made sits on the one it read."""
        got = self.call("list_commits", {"owner": owner, "repo": repo, "sha": sha, "perPage": max(1, min(n, 10))})
        out = []
        for c in mcp_github._items(got):
            s = c.get("sha") if isinstance(c, dict) else None
            if not isinstance(s, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", s):
                continue
            info = c.get("commit") if isinstance(c.get("commit"), dict) else {}
            raw = c.get("parents")
            parents = [p["sha"].lower() for p in raw if isinstance(p, dict) and isinstance(p.get("sha"), str)
                       and re.fullmatch(r"[0-9a-fA-F]{40}", p["sha"])] if isinstance(raw, list) else None  # fmt: skip
            out.append({"sha": s.lower(), "message": str(info.get("message") or "")[:8000], "parents": parents})
        return out

    def create_repo(self, owner: str, name: str, private: bool, description: str = "") -> None:
        got = self.call("create_repository", {"name": name, "description": description[:200], "private": private,
                                              "autoInit": True})  # fmt: skip
        # Some GitHub MCP versions only return a URL. Never follow it as a new destination.
        full = f"{owner}/{name}".lower()
        data = got if isinstance(got, dict) else {}
        proof = data.get("full_name") or data.get("html_url") or data.get("url")
        if (not isinstance(proof, str) or not proof.isascii()
                or proof.lower() not in (full, f"https://github.com/{full}", f"https://api.github.com/repos/{full}")
                or data.get("private", private) is not private):
            raise GithubError("unconfirmed", (
                "Dépôt GitHub non confirmé. Aucun fichier envoyé. Vérifiez le dépôt avant de réessayer."
                if self.lang == "fr" else
                "GitHub repository not confirmed. No files sent. Check the repository before retrying."
            ))

    def review_refs(self, owner: str, repo: str, branch: str, base: str) -> dict:
        """Pin the remote reviewed by the user. An unknown ref is never treated as an empty one."""
        found = {}
        for page in range(1, 6):
            args = {"owner": owner, "repo": repo, "perPage": 100, "page": page}
            rows = mcp_github._items(self.call("list_branches", args))
            for row in rows:
                if not isinstance(row, dict) or row.get("name") not in (base, branch):
                    continue
                obj = row.get("commit")
                sha = obj.get("sha") if isinstance(obj, dict) else None
                if not isinstance(sha, str) or not re.fullmatch(r"[a-fA-F0-9]{40}", sha) or sha == "0" * 40:
                    raise GithubError("unconfirmed", mcp.message("rpc_error", self.lang))
                found[row["name"]] = sha.lower()
            if branch in found and base in found:
                break
            if len(rows) < 100:
                break
        else:
            raise GithubError("unconfirmed", "Branche non vérifiée." if self.lang == "fr" else "Branch unverified.")
        if base not in found:
            raise GithubError("not_found", mcp_github.explain("404", self.lang))
        return {"base": found[base], "branch": found.get(branch)}

    def create_branch(self, owner: str, repo: str, branch: str, base: str, expected: str) -> None:
        # A concurrent creation must never authorize a push to someone else's new branch.
        got = self.call("create_branch", {"owner": owner, "repo": repo, "branch": branch, "from_branch": base})
        ref = got.get("ref") if isinstance(got, dict) else None
        obj = got.get("object") if isinstance(got, dict) else None
        if ref not in (None, branch, f"refs/heads/{branch}") or (
                isinstance(obj, dict) and obj.get("sha") and obj["sha"] != expected):
            raise GithubError("conflict", mcp_github.explain("merge conflict", self.lang))
        if not ref or not isinstance(obj, dict) or not obj.get("sha"):
            if self.tip(owner, repo, branch) != expected:
                raise GithubError("unconfirmed", mcp.message("rpc_error", self.lang))

    def push(self, owner: str, repo: str, branch: str, files: dict[str, bytes], message: str) -> dict:
        got = self.call("push_files", {"owner": owner, "repo": repo, "branch": branch, "message": message[:4000],
                                       "files": [{"path": p, "content": d.decode("utf-8")}
                                                 for p, d in sorted(files.items())]})  # fmt: skip
        data = got if isinstance(got, dict) else {}
        obj = data.get("object", data)
        sha = obj.get("sha") if isinstance(obj, dict) else None
        if (not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", sha) or sha == "0" * 40
                or obj.get("type", "commit") != "commit"
                or data.get("ref", branch) not in (branch, f"refs/heads/{branch}")):
            raise GithubError("unconfirmed", (
                "GitHub n’a pas confirmé le commit. Vérifiez la branche avant de réessayer pour éviter un doublon."
                if self.lang == "fr" else
                "GitHub did not confirm the commit. Check the branch before retrying to avoid a duplicate."
            ))
        return {"sha": sha.lower()}

    def open_pr(self, owner: str, repo: str, head: str, base: str, title: str, body: str) -> dict:
        got = self.call("create_pull_request", {"owner": owner, "repo": repo, "head": head, "base": base,
                                                "title": title[:250], "body": body[:4000]})  # fmt: skip
        data = got if isinstance(got, dict) else {}
        raw = data.get("html_url") or data.get("url") or (got if isinstance(got, str) else "")
        prefix = re.escape(f"{owner}/{repo}")
        match = re.fullmatch(rf"https://(?:github\.com/{prefix}/pull|api\.github\.com/repos/{prefix}/pulls)"
                             r"/([1-9][0-9]{0,11})/?", str(raw).strip(), re.I | re.ASCII)
        if not match or data.get("number", int(match[1])) != int(match[1]):
            raise GithubError("unconfirmed")
        return {"url": f"https://github.com/{owner}/{repo}/pull/{match[1]}", "number": int(match[1])}


def token_of(sealed: str, owner: str, key: bytes) -> str:
    """The person's GitHub token, opened from the sealed value the browser kept (or the Studio's store gave)."""
    try:
        return seal.open_sealed(key, sealed, owner=owner, url=GITHUB_MCP)
    except seal.SealError:
        raise GithubError("token_lost", "") from None


def seal_token(token: str, owner: str, key: bytes) -> str:
    return seal.seal(key, token, owner=owner, url=GITHUB_MCP)
