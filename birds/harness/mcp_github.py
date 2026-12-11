"""GitHub through its MCP server (``https://api.githubcopilot.com/mcp/``): what Bird knows about it, kept apart from
the generic MCP code so it can be read, tested and changed alone.

- ``is_github(url)``: the server is GitHub's.
- ``PREFERRED``: the read tools worth offering first when a person connects GitHub (repositories, files, issues,
  pull requests), in that order; the write tools stay visible and ask before each call.
- ``view(tool, text)``: a result card built from the tool's own JSON (repositories, issues, pull requests, a file,
  a commit list), each row with its link on github.com and the source said (« GitHub · owner/repo »); None when the
  result is not one of those (the generic card is used).
- ``explain(text, lang)``: an error of GitHub's (bad credentials, missing scope, rate limit, not found, validation)
  as a sentence the person and the model can act on.

Pure: no network. Every string of a result is untrusted data: cut, never interpreted; links are kept only when they
point to github.com.
"""

from __future__ import annotations

import json
import re

GITHUB_MCP = "https://api.githubcopilot.com/mcp/"
PREFERRED = (
    "search_repositories", "get_file_contents", "list_issues", "get_issue", "list_pull_requests",
    "get_pull_request", "list_commits", "search_code", "get_me", "list_branches",
)  # fmt: skip
WRITES = ("create_repository", "create_branch", "push_files", "create_or_update_file", "create_pull_request",
          "create_issue", "add_issue_comment", "merge_pull_request", "delete_file", "fork_repository")  # fmt: skip
ROWS = 8
_LINK = re.compile(r"^https://github\.com/[\w.-]+(?:/[\w.%/#?=&-]*)?$")


def is_github(url: object) -> bool:
    return isinstance(url, str) and url.rstrip("/").lower() in (GITHUB_MCP.rstrip("/"),
                                                                 "https://api.githubcopilot.com/mcp/readonly")


def rank(names: list[str]) -> list[str]:
    """Tool names, GitHub's useful read tools first (``PREFERRED`` order), then the rest as given."""
    pos = {n: i for i, n in enumerate(PREFERRED)}
    return sorted(names, key=lambda n: (pos.get(n, len(PREFERRED)), names.index(n)))


def _s(v, n: int = 140) -> str:
    return " ".join(str(v or "").split())[:n]


def _link(v) -> str:
    v = str(v or "")
    return v if _LINK.match(v) and len(v) <= 300 else ""


def _repo_of(url: str) -> str:
    m = re.match(r"^https://github\.com/([\w.-]+/[\w.-]+)", url or "")
    return m.group(1) if m else ""


def _items(data) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("items", "repositories", "issues", "pull_requests", "commits", "branches"):
            if isinstance(data.get(k), list):
                return data[k]
    return []


def view(tool: str, text: str) -> dict | None:
    """{"kind": "github", "what": repos | issues | pulls | file | commits, "source", "rows": [{title, sub, url,
    state, n}], "more", "total"} or None."""
    tool = str(tool or "")
    try:
        data = json.loads(text) if str(text or "").strip()[:1] in "[{" else None
    except ValueError:
        data = None
    if data is None:
        return None
    rows: list[dict] = []
    what = ""
    items = _items(data)
    if tool in ("search_repositories", "list_repositories") or (items and isinstance(items[0], dict)
                                                                 and "full_name" in items[0]):  # fmt: skip
        what = "repos"
        for r in items:
            if isinstance(r, dict):
                rows.append({"title": _s(r.get("full_name") or r.get("name"), 100),
                             "sub": _s(r.get("description"), 160),
                             "url": _link(r.get("html_url")),
                             "state": "private" if r.get("private") else "",
                             "n": r.get("stargazers_count") if isinstance(r.get("stargazers_count"), int) else None})
    elif tool in ("list_issues", "search_issues", "list_pull_requests", "search_pull_requests"):
        what = "pulls" if "pull" in tool else "issues"
        for r in items:
            if isinstance(r, dict):
                rows.append({"title": _s(r.get("title"), 140), "sub": _s((r.get("user") or {}).get("login")
                                                                         if isinstance(r.get("user"), dict) else "", 60),
                             "url": _link(r.get("html_url")), "state": _s(r.get("state"), 20),
                             "n": r.get("number") if isinstance(r.get("number"), int) else None})  # fmt: skip
    elif tool in ("get_issue", "get_pull_request") and isinstance(data, dict):
        what = "pulls" if "pull" in tool else "issues"
        rows.append({"title": _s(data.get("title"), 140), "sub": _s(data.get("body"), 300),
                     "url": _link(data.get("html_url")), "state": _s(data.get("state"), 20),
                     "n": data.get("number") if isinstance(data.get("number"), int) else None})  # fmt: skip
    elif tool == "list_commits":
        what = "commits"
        for r in items:
            if isinstance(r, dict):
                c = r.get("commit") if isinstance(r.get("commit"), dict) else {}
                rows.append({"title": _s(str(c.get("message") or "").split("\n", 1)[0], 140),
                             "sub": _s(str(r.get("sha") or "")[:7], 10), "url": _link(r.get("html_url")),
                             "state": "", "n": None})  # fmt: skip
    elif tool == "get_file_contents" and isinstance(data, dict | list):
        what = "file"
        entries = data if isinstance(data, list) else [data]
        for r in entries:
            if isinstance(r, dict):
                rows.append({"title": _s(r.get("path") or r.get("name"), 160), "sub": _s(r.get("type"), 10),
                             "url": _link(r.get("html_url")), "state": "",
                             "n": r.get("size") if isinstance(r.get("size"), int) else None})  # fmt: skip
    if not what or not rows:
        return None
    total = data.get("total_count") if isinstance(data, dict) and isinstance(data.get("total_count"), int) else None
    repos = {_repo_of(r["url"]) for r in rows if r["url"]}
    source = "GitHub" + (f" · {next(iter(repos))}" if len(repos) == 1 and what != "repos" else "")
    return {"kind": "github", "what": what, "source": source, "rows": rows[:ROWS],
            "more": max(0, len(rows) - ROWS), "total": total}  # fmt: skip


EXPLAIN = {
    "credentials": ("GitHub refuse le jeton : il a expiré ou a été révoqué. Reconnectez GitHub.",
                    "GitHub refuses the token: it expired or was revoked. Connect GitHub again."),
    "scope": ("Le jeton GitHub n'a pas le droit demandé (écriture du dépôt, création de dépôt). Reconnectez GitHub "
              "avec ce droit, ou choisissez un dépôt où vous l'avez.",
              "The GitHub token lacks the right asked (repository write, repository creation). Connect GitHub again "
              "with it, or pick a repository where you have it."),
    "rate": ("GitHub limite les appels pour le moment : réessayez dans quelques minutes.",
             "GitHub is limiting calls for now: try again in a few minutes."),
    "not_found": ("Dépôt, branche ou fichier introuvable sur GitHub, ou privé et hors de portée de ce jeton.",
                  "Repository, branch or file not found on GitHub, or private and out of this token's reach."),
    "exists": ("Ce nom est déjà pris sur votre compte GitHub : choisissez-en un autre ou publiez dans ce dépôt.",
               "This name is already taken on your GitHub account: pick another or publish to that repository."),
    "invalid": ("GitHub a refusé la demande (nom, branche ou contenu invalide).",
                "GitHub refused the request (invalid name, branch or content)."),
    "protected": ("La branche est protégée sur GitHub : publiez sur une autre branche et ouvrez une pull request.",
                  "The branch is protected on GitHub: publish to another branch and open a pull request."),
}


def explain_code(text: object) -> str | None:
    s = str(text or "").lower()
    if "bad credentials" in s or "401" in s and "unauthor" in s:
        return "credentials"
    if "rate limit" in s or "secondary rate" in s or "429" in s:
        return "rate"
    if "protected branch" in s or "branch protection" in s:
        return "protected"
    if "name already exists" in s or "already exists on this account" in s:
        return "exists"
    if "resource not accessible" in s or "must have admin" in s or "scope" in s and ("requires" in s or "missing" in s) \
            or "403" in s:  # fmt: skip
        return "scope"
    if "not found" in s or "404" in s:
        return "not_found"
    if "validation failed" in s or "422" in s or "invalid" in s:
        return "invalid"
    return None


def explain(text: object, lang: str = "fr") -> str | None:
    code = explain_code(text)
    if code is None:
        return None
    fr, en = EXPLAIN[code]
    return en if lang == "en" else fr
