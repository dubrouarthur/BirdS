"""GitHub's MCP server in the chat (docs/CODE_PROJECTS.md § MCP): its answers read as repositories, issues, pull
requests with links to github.com only, its errors explained in the person's words, its tools ranked for the
Studio. The harness builds the view (birds/harness/extras.py) from the tool's result, never from the model."""

from __future__ import annotations

import json

from birds.harness import Agent, Config, FakeClient, guard
from birds.harness import mcp_github as gh
from birds.harness.extras import ExtraTool


class _Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"tools": tools or [], "messages": messages}, ensure_ascii=False)


def _call(tool, **args):
    params = "".join(f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in args.items())
    return f"<tool_call>\n<function={tool}>\n{params}</function>\n</tool_call>"


REPOS = {"total_count": 3, "items": [
    {"full_name": "octo/jeu", "description": "Un petit jeu", "html_url": "https://github.com/octo/jeu",
     "private": False, "stargazers_count": 4},
    {"full_name": "octo/notes", "description": None, "html_url": "https://evil.example/notes", "private": True},
]}  # fmt: skip


def test_view_reads_repositories_and_keeps_only_github_links():
    v = gh.view("search_repositories", json.dumps(REPOS))
    assert v["kind"] == "github" and v["what"] == "repos"
    assert [r["title"] for r in v["rows"]] == ["octo/jeu", "octo/notes"]
    assert v["rows"][0]["url"] == "https://github.com/octo/jeu" and v["rows"][1]["url"] == ""
    assert v["rows"][1]["state"] == "private"
    issues = [{"title": "Le score ne monte pas", "number": 7, "state": "open", "user": {"login": "ana"},
               "html_url": "https://github.com/octo/jeu/issues/7"}]  # fmt: skip
    v = gh.view("list_issues", json.dumps(issues))
    assert v["what"] == "issues" and v["rows"][0]["n"] == 7 and v["rows"][0]["sub"] == "ana"
    assert gh.view("list_issues", "not json") is None


def test_errors_are_explained_and_the_read_tools_come_first():
    assert "Reconnectez GitHub" in gh.explain("401 Bad credentials", "fr")
    assert gh.explain("Resource not accessible by personal access token (403)", "en")
    assert gh.explain("tout va bien", "fr") is None
    ranked = gh.rank(["create_repository", "get_file_contents", "search_repositories", "delete_file"])
    assert ranked.index("search_repositories") < ranked.index("create_repository")
    assert gh.is_github("https://api.githubcopilot.com/mcp/") and not gh.is_github("https://example.com/mcp/")


def _agent(tmp_path, tool, outputs):
    cfg = Config(workspace=tmp_path, audit_file=None, allowed_tools=frozenset({tool.name}))
    return Agent(FakeClient(outputs), _Tok(), cfg, extras=[tool])


def _tool(run, read_only=True):
    schema = {"type": "function", "function": {"name": "github_search_repositories", "description": "search",
              "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}}}  # fmt: skip
    return ExtraTool(name="github_search_repositories", schema=schema, run=run, read_only=read_only,
                     label="Search repositories · GitHub", origin="mcp:GitHub",
                     info={"server": "GitHub", "tool": "search_repositories", "title": "Search", "github": True})  # fmt: skip


def test_the_step_of_a_github_tool_carries_the_github_view(tmp_path):
    a = _agent(tmp_path, _tool(lambda args: json.dumps(REPOS)), [_call("github_search_repositories", query="jeu"),
                                                                  "Voici vos dépôts."])  # fmt: skip
    run = a.run("Mes dépôts ?", lang="fr")
    view = run.steps[0].info["studio"]["view"]
    assert view["kind"] == "github" and view["rows"][0]["title"] == "octo/jeu"


def test_a_github_error_says_what_to_do(tmp_path):
    def boom(args):
        raise guard.ToolError("401 Bad credentials")

    a = _agent(tmp_path, _tool(boom), [_call("github_search_repositories", query="jeu"), "Échec."])
    run = a.run("Mes dépôts ?", lang="fr")
    failed = run.steps[0].info["studio"]["failed"]
    assert failed["hint"] and "GitHub" in failed["hint"]
