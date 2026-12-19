"""One real local Git project, a scripted model and a simulated browser check."""
import pytest

from birds.canvas import gitrepo, turn
from birds.web import canvas_work
from tests.test_work_new_project import (  # noqa: F401 - fixtures by name
    Ctx,
    Req,
    agent_for,
    build_texts,
    call,
    checked,
    fake_runner,
    plan,
    script_checks,
    store,
)


@pytest.mark.usefixtures("fake_runner")
def test_final_follow_up_carries_its_own_revision_without_an_extra_commit(store, tmp_path, monkeypatch):  # noqa: F811
    script_checks(monkeypatch, [checked()])
    run = canvas_work.run_new(agent_for(tmp_path, build_texts()), plan(), Req(), Ctx(), user_sent="Un kanban",
                              words="Un kanban", system=None, history=[], lang="fr")
    project, doc = run.canvas["project"], run.canvas["doc"]
    repo = store.open(project["id"])
    initial = len(repo.log())
    request = Req()
    request.canvas = {"project": project, "doc": doc}
    p = turn.Plan(mode="patch", kind="code", aid=run.canvas["aid"], base=doc, version=1)
    agent = agent_for(tmp_path, [call("project_edit", path="css/style.css", message="Plus clair",
                                      edits=[{"old": "margin: 0;", "new": "margin: 0; background: #fafafa;"}]),
                                 "Terminé."])
    ctx = Ctx()
    canvas_work.run_work(agent, p, request, ctx, user_sent="Plus clair", words="Plus clair",
                         system=None, history=[], lang="fr")
    final, = [e for e in ctx.events if e["type"] == "canvas" and e["phase"] == "final"]
    assert final["base"] == 1
    assert final["project"]["id"] == project["id"]
    assert final["project"]["head"] == repo.ref() != project["head"]
    assert len(repo.log()) == initial + 1
    saved = repo.files_at(final["project"]["head"])
    assert all(saved[f["name"]] == f["text"].encode() for f in final["doc"]["code"]["files"])


def test_restorable_revision_must_match_regular_files_not_just_the_project_name(store):  # noqa: F811
    token, repo = store.new("Site", {"kind": "canvas"})
    extra = {"token": token}
    source = "<h1>Château</h1>"
    doc = canvas_work.page_doc({"index.html": source})
    repo.commit({"index.html": source.encode(), "README.md": b"not displayed"}, "Base")
    head = repo.ref()
    assert canvas_work._final_project(extra, repo, doc, head)["head"] == head
    for data in (b"other", (gitrepo.MODE_LINK, source.encode()), source.encode()):
        repo.commit({"index.html": data}, "Changed in another window")
        assert canvas_work._final_project(extra, repo, doc, head)["head"] is None
        ref = canvas_work._final_project(extra, repo, doc, repo.ref())
        assert ref["id"] == token
        assert ref["head"] == (repo.ref() if data == source.encode() else None)
