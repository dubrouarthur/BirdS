"""A confirmation describes one remote snapshot. A failed PR never undoes a confirmed push."""

import json

import pytest

from birds.web import codegit_github as gh
from tests.test_codegit_web import FakeGithub, make_app, new_project, sealed_for


@pytest.fixture
def remote(tmp_path, monkeypatch):
    fake = FakeGithub()
    overrides = {}

    def serve(request):
        result = fake(request)
        msg = json.loads(request.content)
        tool = msg.get("params", {}).get("name")
        return fake.reply(msg, json.dumps(overrides[tool])) if tool in overrides else result

    c, store = make_app(tmp_path, fake=serve, monkeypatch=monkeypatch)
    project = new_project(c)["project"]
    req = {"project": project, "sealed": sealed_for(), "mode": "existing", "repo": "ada/site",
           "branch": "bird/page", "base": "main", "pr": True}
    return c, store, fake, overrides, req


API = "/api/code/github/"


@pytest.mark.parametrize("changed", ["base", "branch", "appeared", "deleted"])
def test_new_remote_commit_between_prepare_and_publish_never_writes(remote, changed):
    c, _, fake, overrides, req = remote
    rows = [{"name": "main", "commit": {"sha": "a" * 40}}]
    if changed in ("branch", "deleted"):
        rows.append({"name": "bird/page", "commit": {"sha": "b" * 40}})
    overrides["list_branches"] = rows
    card = c.post(API + "prepare", json=req).json()
    assert card["refs"]["base"] == "a" * 40
    if changed == "appeared":
        rows.append({"name": "bird/page", "commit": {"sha": "b" * 40}})
    elif changed == "deleted":
        rows.pop()
    else:
        rows[-1]["commit"]["sha"] = "c" * 40
    r = c.post(API + "publish", json={**req, "confirm": card["confirm"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_stale"
    assert {t for t, _ in fake.calls} == {"get_me", "list_branches"}


@pytest.mark.parametrize("problem", ["timeout", "wrong_repo", "wrong_number"])
def test_commit_durable_when_pr_fails(remote, problem):
    c, store, fake, overrides, req = remote
    if problem == "timeout":
        fake.fail["create_pull_request"] = "rate limit private diagnostic"
    else:
        overrides["create_pull_request"] = {
            "html_url": f"https://github.com/{'ada/site' if problem == 'wrong_number' else 'eve/site'}/pull/7",
            "number": 8 if problem == "wrong_number" else 7,
        }
    card = c.post(API + "prepare", json=req).json()
    result = c.post(API + "publish", json={**req, "confirm": card["confirm"]})
    assert result.status_code == 200 and "private diagnostic" not in result.text
    data = result.json()
    assert data["pr_unconfirmed"] and "pr" not in data
    assert data["compare"] == "https://github.com/ada/site/compare/main...bird/page"
    assert store.meta(req["project"])["github"]["sha"] == data["sha"] == "a" * 40
    assert [n for n, _ in fake.calls].count("push_files") == 1


@pytest.mark.parametrize("failure", ["branch_exists", "wrong_tip", "wrong_target"])
def test_creation_race_or_wrong_ref_stops_the_push(remote, failure):
    c, _, fake, overrides, req = remote
    if failure == "branch_exists":
        fake.fail["create_branch"] = "422 Reference already exists"
    else:
        overrides["create_branch"] = {
            "ref": "refs/heads/another" if failure == "wrong_target" else "refs/heads/bird/page",
            "object": {"sha": "c" * 40 if failure == "wrong_tip" else "a" * 40},
        }
    card = c.post(API + "prepare", json=req).json()
    result = c.post(API + "publish", json={**req, "confirm": card["confirm"]})
    assert result.status_code in (409, 422)
    assert all(n != "push_files" for n, _ in fake.calls)


def test_scan_entire_file_and_non_utf8():
    data = b"x" * 410000 + b"\nhf_" + b"A" * 32
    report = gh.scan({"main.py": ("100644", data), "image": ("100644", b"\xff")})
    assert report["binary"] == ["image"]
    assert report["secrets"] == [{"path": "main.py", "why": "api_key"}]
