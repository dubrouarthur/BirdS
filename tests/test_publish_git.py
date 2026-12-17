"""« Publier » through the person's GitHub repository (birds/web/publish_git.py, docs/PUBLISH.md § Par le dépôt
GitHub), against a fake Vercel and a fake GitHub MCP server (tests/publish_fakes.py): the version is pushed to the
linked repository and Vercel deploys from it when it can read it; otherwise the files are uploaded as before and the
person is told why. Nothing is ever forced or overwritten on GitHub, and a failure there never stops a publication."""

from __future__ import annotations

import httpx
import pytest

from birds.web import codegit_account, publish_git, publish_web
from birds.web import codegit_github as gh
from birds.web import publish_vercel as pv
from tests import publish_fakes as fk
from tests import test_codegit_web as web
from tests.test_publish_web import ADA, API, PAGE, connect, project, publish, run, site  # noqa: F401 - site: fixture

REPO = "ines/invites"


def github_connect(site):  # noqa: F811
    """The GitHub connection of the account, as the OAuth return saves it (codegit_web.github_oauth_callback)."""
    cfg = site.client.app.state.connectors
    codegit_account.save(ADA, cfg, gh.seal_token(fk.GH_TOKEN, ADA.owner, cfg.key))


def link(site, pid, repo=REPO, branch="main"):  # noqa: F811
    """As « Connecter un dépôt » leaves a project: the repository's branch is at the commit Bird holds."""
    r = site.store.open(pid)
    head = r.ref()
    site.github.seed(repo, branch, r.files_at(head), sha=head)
    with site.store.lock(pid):
        m = site.store.meta(pid)
        m["github"] = {"full_name": repo, "branch": branch, "head": head, "sha": head, "at": 1,
                       "url": f"https://github.com/{repo}/tree/{branch}"}
        site.store.write_meta(pid, m)
    return head


def commit(site, pid, text, path="index.html"):  # noqa: F811
    r = site.client.post("/api/code/project/commit", json={"project": pid, "files": [{"path": path, "text": text}]})
    assert r.status_code == 200, r.text
    return site.store.open(pid).ref()


def linked_project(site, files=None):  # noqa: F811
    """Vercel and GitHub connected, a project copied from ines/invites, and one version made in Bird since."""
    connect(site)
    github_connect(site)
    pid = project(site, files)
    link(site, pid)
    head = commit(site, pid, PAGE + "<p>v2</p>")
    site.hosts.clear()
    return pid, head


def steps(events):
    return [(e["step"], e["state"]) for e in events if "step" in e and e["state"] != "run"]


def notes(events):
    return [e["note"]["code"] for e in events if "note" in e]


def uploads(site):  # noqa: F811
    return [c for c in site.fake.calls if c == ("POST", "api.vercel.com/v2/files")]


# ---------------------------------------------------------------- linked and readable: through the repository


def test_a_linked_repository_vercel_can_read_gets_the_push_then_the_deployment_from_it(site):  # noqa: F811
    pid, head = linked_project(site)
    site.fake.git_access = {REPO}
    before = site.github.branches[(REPO, "main")]
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["route"] == {"kind": "git", "repo": REPO, "branch": "main", "also": [], "push": True}
    assert card["steps"] == ["github", "project", "deploy", "verify"]
    assert site.github.pushes() == [] and site.fake.projects == {}  # the card reads the branch, writes nothing
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 200 and events[-1]["done"] is True and events[-1]["route"] == "git", events
    assert steps(events) == [("github", "done"), ("project", "done"), ("deploy", "done"), ("verify", "done")]
    assert notes(events) == [] and uploads(site) == []  # no file was uploaded to Vercel: it read the repository
    # one commit on top of the branch (never a forced one: the tool has no such thing), with the version's files
    (push,) = site.github.pushes()
    assert (push["owner"], push["repo"], push["branch"]) == ("ines", "invites", "main")
    assert {f["path"]: f["content"] for f in push["files"]}["index.html"] == PAGE + "<p>v2</p>"
    pushed = site.github.branches[(REPO, "main")]
    assert pushed != before and site.github.trees[pushed]["index.html"] == (PAGE + "<p>v2</p>").encode()
    # Vercel: a project NOT linked to the repository (Vercel would deploy every later push by itself, past any card),
    # and a deployment of exactly the commit Bird pushed
    (proj,) = site.fake.projects.values()
    assert "link" not in proj
    assert site.fake.git_deploys == [{"type": "github", "org": "ines", "repo": "invites", "ref": "main", "sha": pushed}]
    assert site.fake.sites["ma-page.vercel.app"]["index.html"] == (PAGE + "<p>v2</p>").encode()
    # the record remembers the commit pushed and the route; the project's own record knows the branch's new commit
    pub = events[-1]["publication"]
    assert pub["state"] == "live" and pub["github"] == {
        "repo": REPO, "branch": "main", "commit": pushed[:7], "linked": True,
        "url": f"https://github.com/{REPO}/commit/{pushed}"}
    assert pub["versions"][0]["route"] == "git" and pub["versions"][0]["commit"] == pushed[:7]
    meta = site.store.meta(pid)
    assert meta["publish"]["versions"][-1]["commit"] == pushed and meta["publish"]["github"]["commit"] == pushed
    assert meta["github"]["sha"] == pushed and meta["github"]["head"] == head and meta["github"]["exact"] is True
    assert set(site.hosts) == {fk.GH_HOST, "api.vercel.com", "ma-page.vercel.app"}
    assert fk.GH_TOKEN not in r.text and pushed not in r.text.replace(f"/commit/{pushed}", "")


def test_the_versions_to_publish_stay_right_and_an_update_deploys_the_new_commit(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    status = lambda: site.client.post(API + "status", json={"project": pid}).json()  # noqa: E731
    publish(site, pid)
    assert status()["behind"] == 0  # a push to GitHub makes no version in Bird
    commit(site, pid, PAGE + "<p>v3</p>")
    commit(site, pid, PAGE + "<p>v4</p>")
    assert status()["behind"] == 2
    card, events = publish(site, pid)
    assert card["mode"] == "update" and card["route"]["kind"] == "git" and events[-1]["route"] == "git"
    assert status()["behind"] == 0 and uploads(site) == []
    assert len(site.github.pushes()) == 2 and len(site.fake.projects) == 1
    assert site.fake.git_deploys[-1]["sha"] == site.github.branches[(REPO, "main")]
    assert site.fake.sites["ma-page.vercel.app"]["index.html"] == (PAGE + "<p>v4</p>").encode()
    # publishing the same version again pushes nothing more: the repository already holds it
    site.client.post("/api/code/project/commit", json={"project": pid, "files": [{"path": "notes.txt", "text": "x"}]})
    publish(site, pid)
    _, events = publish(site, pid)
    assert events[-1]["done"] is True and len(site.github.pushes()) == 3


def test_what_the_repository_holds_besides_the_version_is_named_on_the_card(site):  # noqa: F811
    """A file deleted in Bird stays in the repository (push_files deletes nothing): Vercel would serve it, so the
    card says so; a hidden file is in the repository too."""
    connect(site)
    github_connect(site)
    pid = project(site, [{"path": "index.html", "text": PAGE}, {"path": "old.html", "text": "<p>old</p>"},
                         {"path": ".gitignore", "text": "node_modules\n"}])
    link(site, pid)
    r = site.client.post("/api/code/project/commit", json={"project": pid, "files": [{"path": "index.html", "text": PAGE + "2"}],
                                                           "remove": ["old.html"]})
    assert r.status_code == 200, r.text
    assert "old.html" not in site.store.open(pid).files_at()
    site.fake.git_access = {REPO}
    card, events = publish(site, pid)
    assert card["route"]["kind"] == "git" and card["route"]["also"] == [".gitignore", "old.html"]
    assert card["hidden"] == [] and events[-1]["route"] == "git"
    assert site.store.meta(pid)["github"]["extra"] == ["old.html"]


# ---------------------------------------------------------------- linked, Vercel cannot read it: direct upload, said


def test_when_vercel_cannot_read_the_repository_the_files_are_uploaded_and_the_person_is_told_how_to_link(site):  # noqa: F811
    pid, _ = linked_project(site)  # git_access is empty: Vercel's GitHub app does not see ines/invites
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["route"]["kind"] == "git"  # Bird cannot know before asking Vercel
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["done"] is True and events[-1]["route"] == "direct", events
    assert notes(events) == ["git_vercel"] and {"reroute": "direct"} in events
    said = next(e["note"]["message"] for e in events if "note" in e)
    assert REPO in said and "envoi direct" in said and "Si l'application GitHub de Vercel n'a pas accès" in said
    assert steps(events) == [("github", "done"), ("project", "done"), ("upload", "done"), ("deploy", "done"), ("verify", "done")]
    assert len(site.github.pushes()) == 1 and len(uploads(site)) == 2  # still pushed; then index.html and app.js sent
    (proj,) = site.fake.projects.values()
    assert "link" not in proj and len(site.fake.git_deploys) == 1  # asked once, refused: the files were sent
    pub = events[-1]["publication"]
    assert pub["state"] == "live" and pub["versions"][0]["route"] == "direct"
    assert pub["github"]["commit"] == site.github.branches[(REPO, "main")][:7] and pub["github"]["linked"] is False
    assert "secret detail" not in r.text and fk.TOKEN not in r.text
    commit(site, pid, PAGE + "3")
    en = site.client.post(API + "prepare", json={"project": pid, "lang": "en"}).json()
    _, events = run(site, {"project": pid, "lang": "en", "confirm": en["confirm"]})
    assert "If Vercel's GitHub app has no access" in next(e["note"]["message"] for e in events if "note" in e)


@pytest.mark.parametrize("what", ["git_deploy", "git_build"])
def test_a_refused_or_failed_deployment_from_the_repository_falls_back_to_the_upload(site, what):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    site.fake.fail = {what}
    card, events = publish(site, pid)
    assert events[-1]["done"] is True and events[-1]["route"] == "direct" and notes(events) == ["git_vercel"]
    assert len(site.fake.git_deploys) == 1 and len(uploads(site)) == 2
    assert site.fake.sites["ma-page.vercel.app"]["index.html"] == (PAGE + "<p>v2</p>").encode()
    assert events[-1]["publication"]["github"]["linked"] is False  # this version was uploaded


def test_a_lost_vercel_connection_is_never_taken_for_an_unreadable_repository(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    site.fake.fail = {"auth"}
    site.fake.short_lived = False
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["error"]["code"] == "vercel_lost" and uploads(site) == []
    # never said as « Vercel cannot read the repository », and no fallback to an upload was tried
    assert notes(events) == [] and {"reroute": "direct"} not in events and site.fake.git_deploys == []


# ---------------------------------------------------------------- the push is refused: nothing overwritten


def test_a_repository_with_commits_bird_does_not_know_gets_nothing_and_the_card_says_direct(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    theirs = site.github.seed(REPO, "main", {"index.html": b"<p>changed on GitHub</p>"})
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["route"]["kind"] == "direct" and card["route"]["why"] == "git_diverged" and card["route"]["push"] is False
    assert REPO in card["route"]["message"] and "ne connaît pas" in card["route"]["message"]
    assert card["steps"] == ["project", "upload", "deploy", "verify"]
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["done"] is True and events[-1]["route"] == "direct"
    assert site.github.pushes() == [] and site.github.branches[(REPO, "main")] == theirs
    assert site.github.trees[theirs] == {"index.html": b"<p>changed on GitHub</p>"}
    assert events[-1]["publication"]["github"] is None and events[-1]["publication"]["state"] == "live"


def test_a_commit_made_on_github_after_the_card_stops_the_push_and_the_publication_goes_on(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["route"]["kind"] == "git"
    theirs = site.github.seed(REPO, "main", {"index.html": b"<p>changed on GitHub</p>"})
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["done"] is True and events[-1]["route"] == "direct", events
    assert steps(events) == [("github", "skipped"), ("project", "done"), ("upload", "done"), ("deploy", "done"), ("verify", "done")]
    assert notes(events) == ["git_diverged"] and {"reroute": "direct"} in events
    assert "rien n'y est envoyé" in next(e["note"]["message"] for e in events if "note" in e)
    assert site.github.pushes() == [] and site.github.branches[(REPO, "main")] == theirs  # nothing overwritten
    assert site.fake.git_deploys == [] and len(uploads(site)) == 2
    assert site.fake.sites["ma-page.vercel.app"]["index.html"] == (PAGE + "<p>v2</p>").encode()


@pytest.mark.parametrize("tool,text,code", [
    ("push_files", "403 Resource not accessible by personal access token", "git_push"),
    ("push_files", '{"object": {"sha": "abc"}}', "git_push"),
    ("list_branches", "401 Bad credentials", "git_lost"),
])
def test_a_push_github_refuses_never_stops_the_publication(site, tool, text, code):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    before = dict(site.github.branches)
    site.github.fail[tool] = text
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["done"] is True and events[-1]["route"] == "direct", events
    assert notes(events) == [code] and steps(events)[0] == ("github", "skipped")
    assert site.github.branches == before and len(uploads(site)) == 2
    assert text not in r.text  # GitHub's own words never reach the page


def test_an_unreadable_connection_or_a_missing_branch_is_said_on_the_card(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.github.fail["list_branches"] = "401 Bad credentials"
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["route"]["kind"] == "direct" and card["route"]["why"] == "git_lost" and "confirm" in card
    del site.github.fail["list_branches"]
    with site.store.lock(pid):
        m = site.store.meta(pid)
        m["github"]["branch"] = "prod"
        site.store.write_meta(pid, m)
    site.github.seed(REPO + "-x", "prod", {})
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["route"]["why"] == "git_branch" and "prod" in card["route"]["message"]


def test_a_hidden_file_that_looks_like_a_key_is_never_pushed_from_here(site):  # noqa: F811
    connect(site)
    github_connect(site)
    pid = project(site)
    link(site, pid)
    commit(site, pid, "API_TOKEN=abcdefgh12345678\n", path=".env")
    site.fake.git_access = {REPO}
    card, events = publish(site, pid)
    assert card["route"]["why"] == "git_secret" and card["hidden"] == [".env"]
    assert events[-1]["route"] == "direct" and site.github.pushes() == [] and site.fake.git_deploys == []
    assert ".env" not in site.fake.sites["ma-page.vercel.app"]


def test_a_binary_file_is_pushed_around_and_the_app_goes_online_by_upload(site):  # noqa: F811
    """push_files carries text only: the repository would not hold the version as it is, so Vercel does not deploy
    from it. The rest of the code is still saved there."""
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    r = site.store.open(pid)
    with site.store.lock(pid):
        r.commit({**r.files_at(), "logo.png": b"\x89PNG\r\n\x00\x00binary"}, "Ajoute le logo", author=("Bird", "bird@askbird.io"))
    card, events = publish(site, pid)
    assert card["route"]["kind"] == "push" and card["route"]["why"] == "git_inexact" and card["route"]["push"] is True
    assert card["steps"] == ["github", "project", "upload", "deploy", "verify"]
    assert events[-1]["route"] == "direct" and notes(events) == []  # the card already said it
    assert len(site.github.pushes()) == 1 and site.fake.git_deploys == [] and len(uploads(site)) == 3
    assert site.store.meta(pid)["github"]["exact"] is False
    assert site.fake.sites["ma-page.vercel.app"]["logo.png"].startswith(b"\x89PNG")


# ---------------------------------------------------------------- no repository, or not wanted: unchanged


def test_without_a_linked_repository_nothing_changes_and_github_is_never_called(site):  # noqa: F811
    connect(site)
    github_connect(site)
    pid = project(site)
    site.hosts.clear()
    card, events = publish(site, pid)
    assert card["route"] == {"kind": "direct", "push": False} and card["steps"] == ["project", "upload", "deploy", "verify"]
    assert steps(events) == [("project", "done"), ("upload", "done"), ("deploy", "done"), ("verify", "done")]
    assert events[-1]["route"] == "direct" and events[-1]["publication"]["github"] is None
    assert fk.GH_HOST not in site.hosts and site.github.calls == []
    assert "gitRepository" not in str(site.fake.projects) and site.fake.git_deploys == []


def test_a_linked_project_without_a_github_connection_or_with_the_box_unticked_is_a_direct_upload(site):  # noqa: F811
    connect(site)
    pid = project(site)
    link(site, pid)
    commit(site, pid, PAGE + "2")
    card, events = publish(site, pid)  # no GitHub connection on the account
    assert card["route"] == {"kind": "direct", "push": False} and site.github.calls == []
    github_connect(site)
    commit(site, pid, PAGE + "3")
    card, events = publish(site, pid, code=False)  # « Enregistrer chaque version publiée dans … » unticked
    assert card["route"] == {"kind": "direct", "repo": REPO, "branch": "main", "off": True, "push": False}
    assert site.github.calls == [] and events[-1]["route"] == "direct"


def test_going_back_to_a_version_does_not_write_to_the_repository(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    publish(site, pid)
    commit(site, pid, PAGE + "3")
    publish(site, pid)
    old = site.store.meta(pid)["publish"]["versions"][0]["head"]
    n = len(site.github.pushes())
    card, events = publish(site, pid, head=old)
    assert card["rollback"] == 1 and card["route"] == {"kind": "direct", "push": False}
    assert events[-1]["route"] == "direct" and len(site.github.pushes()) == n


def test_a_card_for_another_repository_than_the_projects_is_stale(site):  # noqa: F811
    pid, _ = linked_project(site)
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    with site.store.lock(pid):
        m = site.store.meta(pid)
        m["github"]["full_name"] = "ines/autre"
        site.store.write_meta(pid, m)
    r, _ = run(site, {"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_stale"
    assert site.github.pushes() == [] and site.fake.projects == {}
    # and the place is given back: the next publication is not « busy »
    card, events = publish(site, pid, code=False)
    assert events[-1]["done"] is True


# ---------------------------------------------------------------- a repository Bird created (« Garder le code »)


def test_a_repository_made_by_publier_sur_github_is_then_published_through(site):  # noqa: F811
    connect(site)
    github_connect(site)
    pid = project(site)
    ask = {"project": pid, "sealed": "account", "mode": "new", "repo": "ma-page", "private": True}
    card = site.client.post("/api/code/github/prepare", json=ask)
    assert card.status_code == 200, card.text
    got = site.client.post("/api/code/github/publish", json={**ask, "confirm": card.json()["confirm"], "ack": []})
    assert got.status_code == 200, got.text
    g = site.store.meta(pid)["github"]
    assert g["full_name"] == "ines/ma-page" and g["sha"] == got.json()["sha"] and g["exact"] is True
    assert g["extra"] == ["README.md"]  # GitHub's own README, made with the repository
    site.fake.git_access = {"ines/ma-page"}
    card, events = publish(site, pid)  # the same version: the repository holds it, nothing more is pushed
    assert card["route"]["kind"] == "git" and card["route"]["also"] == ["README.md"]
    assert events[-1]["route"] == "git" and len(site.github.pushes()) == 1
    assert site.fake.git_deploys[-1]["sha"] == g["sha"]
    assert set(site.fake.sites["ma-page.vercel.app"]) == {"index.html", "app.js", "README.md"}
    commit(site, pid, PAGE + "2")
    card, events = publish(site, pid)
    assert events[-1]["route"] == "git" and len(site.github.pushes()) == 2


def test_a_push_to_a_repository_bird_did_not_read_keeps_the_upload(site):  # noqa: F811
    """« Publier sur GitHub » on an existing repository pushes on top of a commit Bird never read: Bird knows the
    commit it made, not what else the repository holds, so Vercel does not deploy from it."""
    connect(site)
    github_connect(site)
    pid = project(site)
    site.github.seed("ines/site", "main", {"LICENSE": b"MIT", "index.html": b"old"})
    ask = {"project": pid, "sealed": "account", "mode": "existing", "repo": "ines/site", "branch": "main", "base": "main"}
    card = site.client.post("/api/code/github/prepare", json=ask).json()
    site.client.post("/api/code/github/publish", json={**ask, "confirm": card["confirm"], "ack": []})
    assert site.store.meta(pid)["github"]["exact"] is False
    site.fake.git_access = {"ines/site"}
    commit(site, pid, PAGE + "2")
    card, events = publish(site, pid)
    assert card["route"]["kind"] == "push" and events[-1]["route"] == "direct"
    assert len(site.github.pushes()) == 2 and site.fake.git_deploys == []


# ---------------------------------------------------------------- the pieces


def test_outlook_knows_only_the_commits_bird_copied_or_pushed(tmp_path):
    _, store = web.make_app(tmp_path, fake=lambda r: httpx.Response(500))
    token, repo = store.new("x", {"kind": "canvas"}, owner="user:1")
    a, _ = repo.commit({"index.html": b"1", "old.txt": b"o", "pic.bin": b"\x00\x01"}, "a", author=("B", "b@x"))
    b, _ = repo.commit({"index.html": b"2", "pic.bin": b"\x00\x01", "public/x.txt": b"p"}, "b", author=("B", "b@x"))
    assert publish_git.outlook(repo, {}, "f" * 40, b) == {"known": False, "legacy": True}  # a record without « sha »
    assert publish_git.outlook(repo, {"sha": "e" * 40}, "f" * 40, b) == {"known": False, "legacy": False}
    o = publish_git.outlook(repo, {}, a, b)  # the branch is at a commit Bird holds
    assert (o["known"], o["push"], o["exact"], o["extra"]) == (True, True, True, ["old.txt"])
    assert set(o["texts"]) == {"index.html", "public/x.txt"}  # the unchanged binary is already there
    assert publish_git.deployable(o) is True
    assert publish_git.outlook(repo, {}, b, b)["push"] is False
    # Bird's own last push: what it left there is what the record says
    g = {"sha": "c" * 40, "head": a, "exact": True, "extra": ["README.md", "package.json"]}
    o = publish_git.outlook(repo, g, "c" * 40, b)
    assert o["exact"] is True and o["extra"] == ["README.md", "old.txt", "package.json"]
    assert publish_git.deployable(o) is False  # a package.json there would make Vercel build
    assert publish_git.outlook(repo, {**g, "exact": False}, "c" * 40, b)["exact"] is False
    c, _ = repo.commit({"index.html": b"3", "pic.bin": b"\x00\x02"}, "c", author=("B", "b@x"))
    assert publish_git.outlook(repo, {}, b, c)["exact"] is False  # a changed binary cannot be pushed
    assert publish_git.linked({"github": {"full_name": "a/b", "branch": "main"}}) == {"repo": "a/b", "branch": "main"}
    for bad in ({}, {"github": {"full_name": "a/.."}}, {"github": {"full_name": "a/b/c"}}, {"github": {"full_name": "a/b", "branch": "x..y"}}):
        assert publish_git.linked(bad) is None


def test_the_vercel_calls_of_the_repository_route_follow_the_documentation(monkeypatch):
    fake = fk.FakeVercel()
    fake.github = fk.FakeGithub()
    sha = fake.github.seed("Ines/Invites", "main", {"index.html": b"<h1>x</h1>"})
    monkeypatch.setattr("birds.harness.guard.resolve", lambda host: ["76.76.21.21"])
    api = pv.Vercel(fk.TOKEN, fk.TEAM, httpx.Client(transport=httpx.MockTransport(fake)), web.Cfg())
    proj = api.create_project("invites")  # never linked (the fake asserts no gitRepository is ever sent)
    assert proj["link"] == "" and api.project(proj["id"])["link"] == ""
    with pytest.raises(pv.VercelError) as e:
        api.deploy_git(proj, "Ines/Invites", "main", sha)  # Vercel's GitHub app does not see the repository
    assert e.value.code in pv.GIT_REFUSALS and "lost" not in pv.GIT_REFUSALS and "rate" not in pv.GIT_REFUSALS
    fake.links["linked-by-hand"] = {"type": "github", "org": "Ines", "repo": "Invites"}
    assert api.project(api.create_project("linked-by-hand")["id"])["link"] == "ines/invites"  # read, never made
    fake.git_access = {"ines/invites"}
    dep = api.deploy_git(proj, "Ines/Invites", "main", sha)
    assert dep["state"] == "QUEUED" and fake.git_deploys[-1] == {"type": "github", "org": "Ines", "repo": "Invites", "ref": "main", "sha": sha}
    assert fake.settings_seen[-1] == pv.STATIC_SETTINGS


def test_the_route_sentences_are_bilingual_say_what_happened_and_name_no_hardware():
    codes = [k for k in publish_web.MESSAGES if k.startswith("git_")]
    assert len(codes) == 15  # fourteen of the repository route, and « git_data » (an app that keeps data)
    for k in codes:
        fr, en = (publish_web.msg(k, lang, repo="a/b", branch="main") for lang in ("fr", "en"))
        assert "a/b" in fr and "a/b" in en and "{" not in fr + en
        assert "envoi direct" in fr and "direct upload" in en  # every one ends on what happens to the publication
    assert publish_web.steps_of("git") == ["github", "project", "deploy", "verify"]
    assert publish_web.steps_of("direct") == ["project", "upload", "deploy", "verify"]


# ---------------------------------------------------------------- review: what goes to the repository and online


def put(site, pid, files: dict, message="Bird"):  # noqa: F811
    """A version with files the JSON route cannot carry (binary ones, an executable bit)."""
    r = site.store.open(pid)
    with site.store.lock(pid):
        r.commit({**r.files_at(), **files}, message, author=("Bird", "bird@askbird.io"))
    return r.ref()


def test_hidden_files_sent_to_the_repository_are_named_as_such_never_as_staying_here(site):  # noqa: F811
    """The push route sends the whole version, hidden files included: the card says « Aussi dans votre dépôt, non
    publiés » with their names, never « Restent chez vous »."""
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    workflow = "on: push\njobs: {}\n"
    put(site, pid, {"logo.png": b"\x89PNG\r\n\x00\x00binary", ".github/workflows/x.yml": workflow.encode(),
                    ".notes/private.md": b"mes notes\n"})
    card, events = publish(site, pid)
    assert card["route"]["kind"] == "push" and card["route"]["why"] == "git_inexact"
    assert card["hidden"] == [] and card["route"]["hidden"] == [".github/workflows/x.yml", ".notes/private.md"]
    (push,) = site.github.pushes()
    assert {f["path"] for f in push["files"]} >= {".github/workflows/x.yml", ".notes/private.md"}  # as the card said
    assert ".notes/private.md" not in site.fake.sites["ma-page.vercel.app"]  # and none of them online
    # the direct route keeps the other sentence: nothing leaves Bird there
    commit(site, pid, PAGE + "3")
    card = site.client.post(API + "prepare", json={"project": pid, "code": False}).json()
    assert card["route"]["kind"] == "direct" and card["hidden"] == [".github/workflows/x.yml", ".notes/private.md"]


def test_a_key_the_repository_already_holds_is_never_deployed_from_it(site):  # noqa: F811
    """A file deleted in Bird stays in the repository (push_files deletes nothing): it is checked like a published
    file, and a key there means the version is pushed but put online by direct upload, without it."""
    connect(site)
    github_connect(site)
    pid = project(site, [{"path": "index.html", "text": PAGE}, {"path": "config.js", "text": "const k = 'sk_live_" + "a" * 24 + "';\n"}])
    assert site.client.post(API + "prepare", json={"project": pid}).json()["blocked"][0]["path"] == "config.js"
    link(site, pid)
    r = site.client.post("/api/code/project/commit", json={"project": pid, "files": [{"path": "index.html", "text": PAGE + "2"}],
                                                           "remove": ["config.js"]})
    assert r.status_code == 200, r.text
    site.fake.git_access = {REPO}
    card, events = publish(site, pid)
    assert card["route"]["kind"] == "push" and card["route"]["why"] == "git_repo_secret" and "confirm" in card
    assert "ressemble à une clé" in card["route"]["message"] and "envoi direct" in card["route"]["message"]
    assert events[-1]["route"] == "direct" and site.fake.git_deploys == [] and len(site.github.pushes()) == 1
    assert "config.js" not in site.fake.sites["ma-page.vercel.app"]


def test_a_hidden_supabase_secret_key_or_program_gets_the_checks_of_a_published_file(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    commit(site, pid, "const k = 'sb_secret_" + "a" * 26 + "';\n", path=".well-known/k.js")
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["route"]["kind"] == "direct" and card["route"]["why"] == "git_secret" and site.github.pushes() == []
    # a program among the hidden files Vercel would serve: the card lists it and asks for the same tick
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    put(site, pid, {".tools/run.exe": b"echo hi\n"})
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["route"]["kind"] == "git" and ".tools/run.exe" in card["route"]["also"]
    assert card["ack"] == ["executables"] and {"path": ".tools/run.exe", "why": "extension"} in card["report"]["executables"]
    r, _ = run(site, {"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ack_required" and site.github.pushes() == []
    r, events = run(site, {"project": pid, "confirm": card["confirm"], "ack": ["executables"]})
    assert events[-1]["done"] is True and events[-1]["route"] == "git"


def test_every_file_online_beside_the_version_is_named_or_vercel_does_not_deploy_from_the_repository(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    put(site, pid, {f".data/{i:02d}.txt": b"x\n" for i in range(25)})
    card, events = publish(site, pid)
    assert card["route"]["kind"] == "push" and card["route"]["why"] == "git_inexact"
    assert len(card["route"]["hidden"]) == 20 and card["route"]["hidden_more"] == 5
    assert events[-1]["route"] == "direct" and site.fake.git_deploys == []
    pid2, _ = linked_project(site)
    put(site, pid2, {f".data/{i:02d}.txt": b"x\n" for i in range(20)})
    card = site.client.post(API + "prepare", json={"project": pid2}).json()
    assert card["route"]["kind"] == "git" and len(card["route"]["also"]) == 20  # all of them, on the card


def test_a_commit_that_lands_during_the_push_is_never_taken_for_known(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["route"]["kind"] == "git"
    site.github.before_push = lambda: site.github.seed(REPO, "main", {**site.github.trees[site.github.branches[(REPO, "main")]],
                                                                       "vercel.json": b'{"buildCommand": "x"}'})
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["done"] is True and events[-1]["route"] == "direct" and notes(events) == ["git_moved"]
    assert site.fake.git_deploys == [] and "vercel.json" not in site.fake.sites["ma-page.vercel.app"]
    g = site.store.meta(pid)["github"]
    assert g["sha"] == site.github.branches[(REPO, "main")] and g["exact"] is False
    site.github.before_push = None
    commit(site, pid, PAGE + "3")
    assert site.client.post(API + "prepare", json={"project": pid}).json()["route"]["kind"] == "push"  # for good
    # GitHub's long form of a commit (with ``parents``) is read the same way
    pid, _ = linked_project(site)
    site.github.full_commits = True
    _, events = publish(site, pid, name="autre-page")
    assert events[-1]["route"] == "git" and site.store.meta(pid)["github"]["exact"] is True


def test_a_push_whose_answer_is_lost_is_checked_on_the_branch(site):  # noqa: F811
    pid, head = linked_project(site)
    site.fake.git_access = {REPO}
    site.github.lose_answer = True  # GitHub made the commit; its answer never came
    card, events = publish(site, pid)
    assert events[-1]["done"] is True and events[-1]["route"] == "git" and notes(events) == []
    tip = site.github.branches[(REPO, "main")]
    assert site.store.meta(pid)["github"]["sha"] == tip and site.fake.git_deploys[-1]["sha"] == tip
    site.github.lose_answer = False
    commit(site, pid, PAGE + "3")
    assert site.client.post(API + "prepare", json={"project": pid}).json()["route"]["kind"] == "git"  # still known
    # someone else's commit got in first and the answer is lost: never taken for Bird's, never said « unchanged »
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    before = site.store.meta(pid)["github"]["sha"]
    site.github.before_push = lambda: site.github.seed(REPO, "main", {"index.html": b"theirs"})
    site.github.lose_answer = True
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["done"] is True and notes(events) == ["git_unsure"]
    said = next(e["note"]["message"] for e in events if "note" in e)
    assert "n'a pas confirmé" in said and "rien n'y a été modifié" not in said
    assert site.store.meta(pid)["github"]["sha"] == before
    # nothing written at all (the branch did not move): then, and only then, « rien n'y a été modifié »
    site.github.before_push, site.github.lose_answer = None, False
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    card = site.client.post(API + "prepare", json={"project": pid, "name": "autre-page"}).json()
    site.github.fail["push_files"] = "502 Bad Gateway"
    _, events = run(site, {"project": pid, "name": "autre-page", "confirm": card["confirm"]})
    assert events[-1]["done"] is True and notes(events) == ["git_push"]


def test_a_link_made_before_bird_kept_its_commit_keeps_the_dialogs_own_push(site):  # noqa: F811
    """A project « Publier sur GitHub » sent to a repository before Bird kept the commit it made (no ``sha``): the
    branch's last commit is Bird's, but Bird cannot know it. The card is the one of before (no route, no reason),
    so the dialog pushes with its own card; that push records the commit, and the next one goes through here."""
    connect(site)
    github_connect(site)
    pid = project(site)
    r = site.store.open(pid)
    site.github.seed("ines/ma-page", "main", {**r.files_at(), "README.md": b"# ma-page\n"})
    with site.store.lock(pid):
        m = site.store.meta(pid)
        m["github"] = {"full_name": "ines/ma-page", "branch": "main", "url": "https://github.com/ines/ma-page/tree/main",
                       "at": 1, "head": r.ref()}
        site.store.write_meta(pid, m)
    commit(site, pid, PAGE + "2")
    site.fake.git_access = {"ines/ma-page"}
    card, events = publish(site, pid)
    assert card["route"] == {"kind": "direct", "push": False} and site.github.pushes() == []
    ask = {"project": pid, "sealed": "account", "mode": "existing", "repo": "ines/ma-page", "branch": "main", "base": "main"}
    code = site.client.post("/api/code/github/prepare", json=ask).json()
    assert site.client.post("/api/code/github/publish", json={**ask, "confirm": code["confirm"], "ack": []}).status_code == 200
    commit(site, pid, PAGE + "3")
    card, events = publish(site, pid)
    assert card["route"]["kind"] == "push" and len(site.github.pushes()) == 2


def test_the_choice_to_keep_the_code_or_not_is_remembered_when_the_dialog_goes_straight_to_the_card(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    card, events = publish(site, pid, code=False)
    assert card["route"]["off"] is True and site.github.pushes() == []
    assert events[-1]["publication"]["code"] is False
    commit(site, pid, PAGE + "3")
    card, events = publish(site, pid)  # the chip: straight to the card, no ``code`` sent
    assert card["route"] == {"kind": "direct", "repo": REPO, "branch": "main", "off": True, "push": False}
    assert site.github.pushes() == [] and site.github.calls == []
    card, events = publish(site, pid, code=True)  # ticked again on the card
    assert card["route"]["kind"] == "git" and len(site.github.pushes()) == 1
    assert events[-1]["publication"]["code"] is True


def test_a_403_from_the_deployment_from_the_repository_gives_no_advice_the_upload_could_contradict(site):  # noqa: F811
    pid, _ = linked_project(site)
    site.fake.git_access = {REPO}
    site.fake.fail = {"git_deploy"}
    site.fake.git_refusal = (403, "forbidden")
    card, events = publish(site, pid)
    assert events[-1]["done"] is True and notes(events) == ["git_refused"]
    said = next(e["note"]["message"] for e in events if "note" in e)
    assert "application GitHub" not in said and "envoi direct" in said
