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
    "search_repositories", "get_file_contents", "list_branches", "list_pull_requests", "pull_request_read",
    "issue_read", "list_issues", "search_code", "list_commits", "actions_list", "actions_get",
    "search_pull_requests", "search_issues", "get_commit", "get_me", "get_issue", "get_pull_request",
    "get_pull_request_files", "get_pull_request_status", "list_workflow_runs", "list_check_runs",
)
WRITES = ("create_repository", "create_branch", "push_files", "create_or_update_file", "create_pull_request",
          "create_issue", "add_issue_comment", "merge_pull_request", "delete_file", "fork_repository")  # fmt: skip
ROWS = 8
_LINK = re.compile(r"https://github\.com/[\w.-]+(?:/[\w.%/#?=&-]*)?", re.ASCII)
_BAD_TEXT = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")
_MAX_JSON = 1_000_000
_MAX_ITEMS = 500


def is_github(url: object) -> bool:
    return isinstance(url, str) and url.rstrip("/").lower() in (GITHUB_MCP.rstrip("/"),
                                                                 "https://api.githubcopilot.com/mcp/readonly")


def rank(names: list[str]) -> list[str]:
    """Tool names, GitHub's useful read tools first (``PREFERRED`` order), then the rest as given."""
    pos = {n: i for i, n in enumerate(PREFERRED)}
    return sorted(names, key=lambda n: pos.get(n, len(PREFERRED)))


def ordered(tools: list[dict]) -> list[dict]:
    """A menu order only. Neither turn a tool into a read nor change its schema."""
    pos = {n: i for i, n in enumerate(PREFERRED)}

    def priority(t):
        if (t.get("supported") and t.get("read_only") is True
                and not (t.get("suspicious") or t.get("destructive"))):
            return pos.get(t.get("name"), len(pos))
        return len(pos) + 1

    return sorted(tools, key=priority)


def interest(name: str, words: str) -> int:
    """Small bilingual bonus for the keyword fallback, after the model's picker failed."""
    text = words[:600].casefold()
    pr = bool(re.search(r"\b(?:prs?|pull requests?|demandes? de fusion)\b", text))
    if pr and name in ("pull_request_read", "get_pull_request", "get_pull_request_files", "get_pull_request_status"):
        return 2
    if name in ("issue_read", "get_issue") and re.search(r"\b(?:tickets?|issues?|bogues?)\b", text):
        return 2
    if name == "list_branches" and re.search(r"\bbranch(?:es|e)?\b", text):
        return 2
    if name in ("actions_list", "actions_get", "list_check_runs", "list_workflow_runs", "pull_request_read"):
        return 2 if re.search(r"\b(?:ci|actions|workflows?|pipelines?|checks?|contrôles?)\b", text) else 0
    return 0


def _s(v, n: int = 140) -> str:
    if not isinstance(v, str):
        return ""
    return " ".join(_BAD_TEXT.sub(" ", v[:4*n]).split())[:n]


def _obj(v):
    return v if isinstance(v, dict) else {}


def _number(v):
    return v if type(v) is int and 0 <= v <= 2**53 - 1 else None


def _link(v) -> str:
    if not isinstance(v, str) or len(v) > 300 or not _LINK.fullmatch(v):
        return ""
    if re.search(r"(?:^|/)\.{1,2}(?:/|$)|%(?:0[ad]|2e|2f|5c)|[?&](?:access_token|token|key)=", v, re.I):
        return ""
    return v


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


def _unwrap(text):
    """Recognize bounded MCP, REST and GraphQL envelopes. Never parse a file body or a patch."""
    if not isinstance(text, str) or len(text) > _MAX_JSON:
        return None
    data = text
    for _ in range(8):
        if isinstance(data, str):
            if not data.lstrip().startswith(("{", "[")):
                return None
            try:
                data = json.loads(data)
            except (ValueError, RecursionError):
                return None
            continue
        if not isinstance(data, dict):
            return data
        if data.get("isError") or data.get("errors"):
            return None
        if any(k in data for k in ("path", "filename", "full_name", "title", "body", "sha", "patch", "name")):
            return data
        content = data.get("content")
        if "structuredContent" in data:
            data = data["structuredContent"]
        elif isinstance(content, list) and len(content) == 1 and _obj(content[0]).get("type") == "text":
            data = content[0].get("text")
        else:
            for k in ("result", "data", "repository", "pullRequest", "pull_request", "issue"):
                if isinstance(data.get(k), dict | list):
                    data = data[k]
                    break
            else:
                return data
    return None


def _detail(r, fields, limit=140):
    return next((v for key in fields if (v := _s(r.get(key), limit))), "")


def _row(r, title, sub="", state="", number=None):
    url = next((v for field in ("html_url", "htmlUrl", "blob_url", "url", "target_url", "details_url")
                if (v := _link(r.get(field)))), "")
    return {"title": _s(title), "sub": _s(sub, 200), "state": _s(state, 20), "n": _number(number), "url": url}


def _issue(r, single):
    author = _obj(r.get("user")) or _obj(r.get("author"))
    head = _s(_obj(r.get("head")).get("ref"), 70) or _s(r.get("headRefName"), 70)
    base = _s(_obj(r.get("base")).get("ref"), 70) or _s(r.get("baseRefName"), 70)
    sub = f"{head} → {base}" if head and base else (_s(r.get("body"), 200) if single else "")
    sub = sub or _s(author.get("login"), 60)
    state = _s(r.get("state"), 20)
    if r.get("merged") is True:
        state = "merged"
    elif state.lower() == "open":
        if r.get("mergeable_state") == "dirty" or r.get("mergeable") == "CONFLICTING":
            state = "conflict"
        elif r.get("draft") is True or r.get("isDraft") is True:
            state = "draft"
    return _row(r, r.get("title"), sub, state, r.get("number"))


def _file(r):
    changes = []
    for key, prefix in (("additions", "+"), ("deletions", "−")):
        if (n := _number(r.get(key))) is not None:
            changes.append(f"{prefix}{n}")
    if old := _detail(r, ("previous_filename", "previousFilename")):
        changes.append(f"← {old}")
    if not changes:
        changes.append(_s(r.get("type"), 20))
        if (size := _number(r.get("size"))) is not None:
            changes.append(f"{size} B")
    return _row(r, _detail(r, ("filename", "path", "name")), " ".join(changes),
                _detail(r, ("status", "changeType")))


def _row_for(kind, r, single):
    if kind == "repos":
        return _row(r, _detail(r, ("full_name", "name")), r.get("description"),
                    "private" if r.get("private") is True else "", r.get("stargazers_count"))
    if kind == "branches":
        commit = _obj(r.get("commit"))
        row = _row(r, r.get("name"), _s(commit.get("sha"), 7), "protected" if r.get("protected") is True else "")
        row["url"] = row["url"] or _link(commit.get("html_url"))
        return row
    if kind == "commits":
        raw = _obj(r.get("commit")).get("message") or r.get("message")
        message = _s(raw[:200].split("\n", 1)[0]) if isinstance(raw, str) else ""
        return _row(r, message, _s(r.get("sha"), 7))
    if kind == "file":
        return _file(r)
    if kind == "checks":
        state = _detail(r, ("conclusion", "state", "status"))
        label = _detail(r, ("context", "name", "display_title", "workflow_name"))
        sub = _detail(r, ("description", "head_branch", "path")) or _s(_obj(r.get("output")).get("title"))
        return _row(r, label or ("CI" if state else ""), sub, state)
    return _issue(r, single)


def _category(tool, data):
    root = _obj(data)
    if tool in ("search_repositories", "list_repositories"):
        return "repos", _items(data)
    if tool == "list_branches":
        return "branches", _items(data)
    if tool in ("list_commits", "get_commit"):
        return "commits", _items(data) or [root]
    if tool in ("search_code", "get_file_contents"):
        return "file", _items(data) or [root]
    issue = tool in ("get_issue", "issue_read", "list_issues", "search_issues")
    pull = tool in ("pull_request_read", "get_pull_request", "get_pull_request_files", "get_pull_request_status",
                    "list_pull_requests", "search_pull_requests")
    ci = tool in ("actions_list", "actions_get", "list_workflow_runs", "list_check_runs", "get_pull_request_status")
    if not (issue or pull or ci):
        return "", []
    keys = ("statuses", "check_runs", "checkRuns", "workflow_runs", "jobs", "files", "nodes", "items")
    for k in keys:
        v = root.get(k)
        if isinstance(v, list) or isinstance(_obj(v).get("nodes"), list):
            items = v if isinstance(v, list) else v["nodes"]
            if k not in ("nodes", "items"):
                if k == "files":
                    return "file", items
                return "checks", items or [root]
            break
    else:
        items = _items(data) or [root]
    row = next((r for r in items[:ROWS] if isinstance(r, dict)), {})
    if tool == "get_pull_request_files" or (pull and "filename" in row):
        return "file", items
    if ci or (pull and "title" not in row and any(k in row for k in ("context", "conclusion", "status"))):
        return "checks", items
    return ("issues" if issue else "pulls"), items


def view(tool: str, text: str) -> dict | None:
    """Build only the five GitHub card categories understood by the browser."""
    if not isinstance(tool, str):
        return None
    data = _unwrap(text)
    if not isinstance(data, list | dict):
        return None
    kind, items = _category(tool, data)
    if not kind:
        return None
    rows = []
    for item in items[:_MAX_ITEMS]:
        if isinstance(item, dict):
            row = _row_for(kind, item, len(items) == 1)
            if row["title"]:
                rows.append(row)
    if not rows:
        return None
    if kind == "checks":
        severity = {"failure": 0, "failed": 0, "error": 0, "timed_out": 0, "cancelled": 0, "action_required": 0,
                    "success": 2, "skipped": 2, "neutral": 2}
        rows.sort(key=lambda r: severity.get(r["state"].lower(), 1))
    what = {"branches": "commits", "checks": "pulls" if "pull_request" in tool else "commits"}.get(kind, kind)
    repos = {_repo_of(r["url"]) for r in rows if r["url"]}
    source = "GitHub" + (f" · {next(iter(repos))}" if len(repos) == 1 and what != "repos" else "")
    return {"kind": "github", "what": what, "source": source, "rows": rows[:ROWS],
            "more": max(0, len(rows) - ROWS), "total": _number(_obj(data).get("total_count"))}


EXPLAIN = {
    "conflict": ("La branche ou le fichier a changé sur GitHub. Relisez la version distante et comparez les "
                 "modifications avant de réessayer.",
                 "The branch or file changed on GitHub. Read the current version and compare the changes before retrying."),
    "checks": ("Un contrôle GitHub obligatoire a échoué ou reste en attente. Consultez les résultats de la CI "
               "sur le dernier commit avant de fusionner.",
               "A required GitHub check failed or is still pending. Inspect the latest commit’s checks before merging."),
    "credentials": ("L’autorisation a expiré ou a été révoquée. Reconnectez GitHub.",
                    "Access expired or was revoked. Reconnect GitHub."),
    "scope": ("Votre connexion GitHub ne permet pas cette action. Vérifiez les droits du dépôt et les autorisations "
              "de votre organisation sur GitHub.",
              "Your GitHub connection does not allow this action. Check repository permissions and your "
              "organization’s access settings on GitHub."),
    "rate": ("GitHub limite les appels pour le moment : réessayez dans quelques minutes.",
             "GitHub is limiting calls for now: try again in a few minutes."),
    "not_found": ("Ce dépôt, cette branche ou ce fichier est introuvable ou inaccessible avec votre compte GitHub.",
                  "Your GitHub account cannot find or access this repository, branch or file."),
    "exists": ("Ce nom est déjà pris sur votre compte GitHub : choisissez-en un autre ou publiez dans ce dépôt.",
               "This name is already taken on your GitHub account: pick another or publish to that repository."),
    "invalid": ("GitHub a refusé la demande (nom, branche ou contenu invalide).",
                "GitHub refused the request (invalid name, branch or content)."),
    "protected": ("La branche est protégée sur GitHub : publiez sur une autre branche et ouvrez une pull request.",
                  "The branch is protected on GitHub: publish to another branch and open a pull request."),
}


def explain_code(text: object) -> str | None:
    s = _s(text, 1200).lower()
    if "bad credentials" in s or re.search(r"\b401\b", s) and "unauthor" in s:
        return "credentials"
    if "rate limit" in s or "secondary rate" in s or re.search(r"\b429\b", s):
        return "rate"
    if re.search(r"required (?:status )?check|checks? (?:have |has )?failed|ci (?:failed|failure)", s):
        return "checks"
    if re.search(r"merge conflict|not fast.?forward|non.fast.forward|head branch was modified|sha does not match"
                 r"|does not match the (?:current |expected )?sha|\b409\b.*conflict", s):
        return "conflict"
    if "protected branch" in s or "branch protection" in s:
        return "protected"
    if "name already exists" in s or "already exists on this account" in s:
        return "exists"
    if "resource not accessible" in s or "must have admin" in s or "scope" in s and ("requires" in s or "missing" in s) \
            or re.search(r"\b403\b", s):  # fmt: skip
        return "scope"
    if "not found" in s or re.search(r"\b404\b", s):
        return "not_found"
    if "validation failed" in s or re.search(r"\b422\b", s) or "invalid" in s:
        return "invalid"
    return None


def explain(text: object, lang: str = "fr") -> str | None:
    code = explain_code(text)
    if code is None:
        return None
    fr, en = EXPLAIN[code]
    return en if lang == "en" else fr
