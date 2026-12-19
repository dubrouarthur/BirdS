"""GitHub read methods with local fixtures only. No account or network is needed."""
import json
from types import SimpleNamespace

import pytest

from birds.harness import mcp_github as gh
from birds.web.studio import chat_connectors, mcp, runner

REPO = "https://github.com/octo/repo"


def card(name, data):
    panel = gh.view(name, json.dumps(data))
    assert panel["kind"] == "github" and panel["what"] in {"repos", "issues", "pulls", "file", "commits"}
    assert 0 < len(panel["rows"]) <= 8
    return panel


@pytest.mark.parametrize("tool", ["get_pull_request", "pull_request_read"])
def test_open_pull_author_paths_and_no_inferred_conflict(tool):
    pr = {"title": "Fix", "number": 45, "state": "open", "html_url": f"{REPO}/pull/45",
          "head": {"ref": "fix"}, "base": {"ref": "main"}, "mergeable": None, "draft": True}
    result = card(tool, {"result": {"structuredContent": {"pull_request": pr}}})
    row = result["rows"][0]
    assert result["what"] == "pulls" and result["source"] == "GitHub · octo/repo"
    assert row == {"title": "Fix", "sub": "fix → main", "state": "draft", "n": 45, "url": pr["html_url"]}
    assert card(tool, dict(pr, mergeable_state="dirty"))["rows"][0]["state"] == "conflict"
    assert card(tool, dict(pr, merged=True))["rows"][0]["state"] == "merged"


def test_graphql_issue_and_mcp_text():
    issue = {"title": "A", "number": 18, "url": f"{REPO}/issues/18", "author": {"login": "octo"}}
    payload = {"data": {"repository": {"issue": issue}}}
    got = card("issue_read", {"content": [{"type": "text", "text": json.dumps(payload)}]})
    assert got["what"] == "issues" and got["rows"][0]["n"] == 18 and got["rows"][0]["sub"] == "octo"


def test_branches_and_file_sizes_do_not_render_as_issue_numbers():
    result = card("list_branches", {"branches": [{"name": "main", "commit": {"sha": "abc123456"}, "protected": True}]})
    assert result["what"] == "commits"
    row = result["rows"][0]
    assert (row["title"], row["state"], row["sub"], row["n"]) == ("main", "protected", "abc1234", None)
    row = card("get_file_contents", {"path": "docs/x", "type": "file", "size": 20})["rows"][0]
    assert row["n"] is None and "20 B" in row["sub"]


@pytest.mark.parametrize("tool", ["get_pull_request_files", "pull_request_read"])
def test_file_deltas_zeroes_and_renames_no_raw_diff(tool):
    files = [{"filename": "new.js", "previous_filename": "old.js", "additions": 0, "deletions": 4,
              "patch": "SECRET", "blob_url": f"{REPO}/blob/dev/new.js", "status": "renamed"}]
    result = card(tool, files)
    assert result["what"] == "file" and "SECRET" not in json.dumps(result)
    row = result["rows"][0]
    assert (row["title"], row["sub"], row["state"]) == ("new.js", "+0 −4 ← old.js", "renamed")
    assert row["url"] == files[0]["blob_url"]


@pytest.mark.parametrize("key,method", [
    ("statuses", "pull_request_read"), ("check_runs", "list_check_runs"), ("workflow_runs", "actions_list"),
    ("jobs", "actions_get"), ("statuses", "get_pull_request_status"),
])
def test_failed_checks_are_not_hidden_after_successes(key, method):
    checks = [{"context": "build", "state": "success"} for _ in range(10)]
    checks += [{"name": "docs", "status": "in_progress"},
               {"name": "unit", "status": "completed", "conclusion": "failure", "logs": "SECRET",
                "details_url": "https://other.invalid/private", "html_url": f"{REPO}/actions/runs/10"}]
    got = card(method, {"total_count": 12, key: checks})
    first, second = got["rows"][:2]
    assert first["title"] == "unit" and first["url"] == f"{REPO}/actions/runs/10"
    assert first["state"] == "failure" and second["state"] == "in_progress"
    assert got["more"] == 4 and got["total"] == 12 and "SECRET" not in str(got)


@pytest.mark.parametrize("value", [None, -42, 2**53, False, {"title": ["private"]}, ["private"], 1.0, True])
def test_untrusted_fields_are_never_stringified_or_treated_as_integer_ids(value):
    got = card("issue_read", {"title": "A\u202eB", "number": value, "user": value, "html_url": value,
                               "body": value, "total_count": value})
    row = got["rows"][0]
    assert row["n"] is None and got["total"] is None and not row["url"] and not row["sub"]
    assert row["title"] == "A B"


@pytest.mark.parametrize("url", [f"{REPO}/../x", f"{REPO}/foo\n", f"{REPO}?token=foo", "https://github.com.evil/a"])
def test_reject_unsafe_urls(url):
    assert not card("get_issue", {"title": "a", "html_url": url})["rows"][0]["url"]


def test_bad_envelopes_do_not_break_the_step_or_interpret_file_bodies():
    for value in ("[" * 4000 + "]" * 4000, "not json", " " * 1_000_001, None, {},
                  '{"content":[7]}', '{"result":{"isError":true,"title":"fake"}}'):
        assert gh.view("pull_request_read", value) is None
    assert gh.view("get_file_contents", '{"content":"{\\"filename\\":\\"fake\\"}"}') is None
    assert gh.view("pull_request_read", '{"title":42}') is None
    assert gh.view("issue_write", '{"title":"x"}') is None


@pytest.mark.parametrize("error,code", [
    ("HTTP 409 Conflict", "conflict"), ("Not Fast-Forward", "conflict"),
    ("sha does not match", "conflict"), ("Required status check pending", "checks"),
    ("CI failed", "checks"), ("issue #14291", None), ("HTTP 403 Resource not accessible", "scope"),
])
def test_failure_hints_do_not_echo_the_server(error, code):
    assert gh.explain_code(error) == code
    if code:
        fr, en = (gh.explain(error + " SECRET", lang) for lang in ("fr", "en"))
        assert "SECRET" not in fr + en and fr != en


def test_github_priorities_only_reorder_supported_reads():
    records = [
        {"name": "push_files", "read_only": False}, {"name": "list_branches", "read_only": True, "suspicious": True},
        {"name": "issue_read", "read_only": True}, {"name": "pull_request_read", "read_only": True},
        {"name": "search_repositories", "read_only": False},
    ]
    for record in records:
        record["supported"] = True
    menu = gh.ordered(records)
    assert [t["name"] for t in menu[:2]] == ["pull_request_read", "issue_read"]
    assert all(any(row is old for old in records) for row in menu)
    assert not records[-1]["read_only"] and not set(gh.PREFERRED).intersection(gh.WRITES)


def test_real_listing_with_fake_response_reorders_github_only():
    rows = [{"name": name, "annotations": {"readOnlyHint": name != "push_files"}}
            for name in ("push_files", "issue_read", "pull_request_read")]
    def listing(url):
        fake = SimpleNamespace(url=url, initialize=lambda: None, _rpc=lambda *_: {"tools": rows})
        return mcp.McpClient.list_tools(fake)
    github = listing(gh.GITHUB_MCP + "readonly")
    assert github[0]["name"] == "pull_request_read" and not github[-1]["read_only"]
    assert listing("https://example.org/mcp")[0]["name"] == "push_files"


def test_fallback_picker_uses_french_and_english_without_promoting_writes():
    def tool(name, ro=True):
        return SimpleNamespace(info={"github": True, "tool": name}, name=name, schema={}, read_only=ro)
    tools = [tool("pull_request_read", False), tool("get_me"), tool("issue_read"), tool("list_branches"),
             tool("actions_list")]
    for prompt, expected in (("lis le ticket", "issue_read"), ("branches", "list_branches"), ("CI", "actions_list")):
        assert chat_connectors.hint(prompt, tools, 1) == [expected]


def test_preview_survives_large_payload_model_limit_and_secret_masking():
    files = [{"filename": "old.py", "patch": "X" * 7000}, {"filename": "session-credit.py", "additions": 3}]
    payload = {"structuredContent": files}
    fake = SimpleNamespace(url=gh.GITHUB_MCP, call_tool=lambda *_: payload)
    hooks = runner._callbacks(fake, "pull_request_read", ("session-credit",))
    text = hooks["run"]({})
    assert len(text) <= mcp.MAX_RESULT_CHARS
    preview = hooks["after"]()["view"]
    assert len(preview["rows"]) == 2 and "session-credit" not in str(preview) and "XXX" not in str(preview)
    assert hooks["after"]() == {}
    fake.url = "https://example.org/mcp"
    assert "after" not in runner._callbacks(fake, "pull_request_read", ())
