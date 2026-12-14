"""Private work-loop web access, with a simulated runner, search service and HTTP server."""
from contextlib import ExitStack

import httpx
import pytest

from birds.envs import public_web
from birds.harness import guard
from birds.harness.tools import search
from birds.web import atelier_sources, canvas_web, canvas_work, project_runner, workspace_access
from tests.test_atelier_access import UID, private_rollout  # noqa: F401
from tests.test_project_runner import Settings, machine  # noqa: F401
from tests.test_work_loop import call
from tests.test_work_new_project import Req, agent_for, plan, store  # noqa: F401

DOC = "https://docs.python.org/api"
ASK = "Cherche en ligne la documentation de Python."
PAID = workspace_access.Grant(UID, "plus")


def setting(projects, token, mode):
    hosts = ["docs.python.org"] if mode == "hosts" else []
    projects.write_meta(token, {**projects.meta(token), public_web.KEY: {"mode": mode, "hosts": hosts}})


@pytest.fixture
def project(store, tmp_path, machine, monkeypatch):  # noqa: F811
    web, _, ctx, _, _ = machine
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "1")
    monkeypatch.setattr(guard, "resolve", lambda _: ["1.1.1.1"])
    token, repo = store.new("Mon dépôt", {"kind": "github"}, owner="user:" + UID)
    repo.commit({"README.md": b"projectonly\n"}, "Import")
    request = Req({"id": token})
    request.code_owner = lambda: "user:" + UID
    request.public_web = "auto"  # not a grant
    with ExitStack() as stack:
        def bind(words=ASK, mode="hosts", grant=PAID, *, script=(), fetch=None):
            setting(store, token, mode)
            request.messages = [{"role": "user", "content": words}]
            ctx.project_runner = project_runner.bind(web, Settings, grant, "ext-test", stack, chat=request)
            agent = agent_for(tmp_path, list(script))
            agent.search = object()
            transport = httpx.MockTransport(fetch or (lambda _: pytest.fail("unexpected GET")))
            monkeypatch.setattr(atelier_sources, "_project_http", lambda cfg: httpx.Client(transport=transport))
            agent.http.headers["authorization"] = "Bearer must-not-leave"
            agent.http.cookies.set("session", "must-not-leave")
            return agent

        yield store, token, request, ctx, bind


def readers(project, agent):
    projects, token, _, ctx, _ = project
    state, live = {}, {}
    routed = project_runner.for_loop(agent, ctx, projects, token, state, {})
    tools = canvas_work._tools(token, "fr", routed.cfg, ctx, state, live, agent=routed)
    return {t.name: t for t in tools if t.name in {"read_page", "web_search"}}


def test_real_project_loop_scopes_search_and_cites_only_the_opened_page(project, monkeypatch):
    _, token, request, ctx, bind = project
    sent, requests = [], []

    def lookup(_, queries, *args, **kwargs):
        sent.extend(q for q in queries if q)
        return [{"url": url, "title": "Python", "snippet": "Documentation Python"}
                for url in (DOC, DOC + "?token=hidden", "https://outside.org/", DOC + "/unread")], {}

    def fetch(req):
        requests.append(req.headers["host"])
        assert not {"authorization", "cookie"} & req.headers.keys()
        return httpx.Response(200, text="<p>" + "Python documentation example. " * 45 + "</p>",
                              headers={"content-type": "text/html"})

    monkeypatch.setattr(search, "search_many", lookup)
    agent = bind(fetch=fetch, script=[
        call("web_search", query="projectonly"),
        call("web_search", query="Python"),
        call("read_page", url=DOC),
        call("project_write", path="test.py", content="assert 42 > 0\n", message="Vérifie"),
        "</think>Test terminé.",
    ])
    result = canvas_work.run_new(agent, plan(), request, ctx, user_sent=ASK, words=ASK, system="Bird",
                                 history=[], lang="fr")
    assert sent == ["python site:docs.python.org"]
    assert requests == ["docs.python.org"]
    assert result.canvas["project"]["id"] == token
    assert result.sources == [DOC]
    assert "outside.org" not in str(result.messages) and "?token=hidden" not in str(result.messages)
    assert "hidden-machine-auth" not in str(ctx.events)


@pytest.mark.parametrize(("words", "mode", "expected"), [
    (ASK, "off", set()),
    ("Corrige Python.", "ask", set()),
    ("Corrige Python sans Internet.", "auto", set()),
    ("Corrige Python.", "auto", {"web_search", "read_page"}),
    (DOC, "hosts", {"read_page"}),
    ("https://outside.org/", "hosts", set()),
    (ASK, "ask", {"web_search", "read_page"}),
])
def test_only_owner_setting_and_current_user_determine_readers(project, words, mode, expected):
    assert set(readers(project, project[-1](words, mode))) == expected


def test_shared_runner_and_disabled_tools_never_inherit_private_grant(project, monkeypatch):
    bind = project[-1]
    assert readers(project, bind())
    assert not readers(project, bind(grant=None))
    agent = bind()
    agent.cfg.allowed_tools = ()
    assert not readers(project, agent)
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "0")
    assert not readers(project, bind())


def test_exact_url_redirects_and_revocation_on_the_live_project(project):
    projects, token, _, _, bind = project
    calls = []

    def redirect(req):
        calls.append(req.headers["host"])
        return httpx.Response(302, headers={"location": "https://outside.org/"})

    read = readers(project, bind(DOC, fetch=redirect))["read_page"].run
    with pytest.raises(guard.Blocked, match="untrusted content"):
        read({"url": DOC + "/projectonly"})
    assert not calls
    with pytest.raises(guard.Blocked, match="outside"):
        read({"url": DOC})
    setting(projects, token, "off")
    with pytest.raises(guard.Blocked, match="permission"):
        read({"url": DOC})
    assert calls == ["docs.python.org"]


def test_restored_files_are_not_a_grant(project):
    projects, token, _, ctx, bind = project
    agent = bind()
    ctx.secret, ctx.code_owner = b"secret", lambda: "user:" + UID
    extra = {"token": token, "snap": {"now": {"README.md": "example"},
                                     "account": canvas_work._account_tag(ctx, token, ctx.code_owner())}}
    new = canvas_work._restore({"project": {"workspace_kind": "private"}}, extra, ctx)
    recovered = projects, new, None, ctx, bind
    assert not readers(recovered, agent)
    setting(projects, new, "ask")
    assert readers(recovered, agent)


def test_no_cross_project_grant_or_live_owner_change(project):
    projects, token, _, ctx, bind = project
    agent = bind(DOC)
    read = readers(project, agent)["read_page"].run
    other, _ = projects.new("Autre", {"kind": "github"}, owner="user:other")
    setting(projects, other, "hosts")
    tools = canvas_work._tools(other, "fr", agent.cfg, ctx, {"workspace_kind": "private"}, {}, agent=agent)
    assert "read_page" not in {tool.name for tool in tools}
    projects.write_meta(token, {**projects.meta(token), "owner": "user:other"})
    with pytest.raises(guard.Blocked, match="permission"):
        read({"url": DOC})


@pytest.mark.parametrize("mode", ["off", "hosts"])
def test_unscoped_site_research_is_not_run_before_readers_are_bound(project, monkeypatch, mode):
    _, _, request, ctx, bind = project
    agent = bind(mode=mode)
    done = object()
    monkeypatch.setattr(canvas_web, "pick_kit", lambda *_: {"images": True, "subject": "Python"})
    monkeypatch.setattr(canvas_web, "loop_brief", lambda *_: pytest.fail("unscoped Web lookup"))
    monkeypatch.setattr(canvas_work, "run_new", lambda *_, **kw: done if kw["brief"] is None else None)
    assert canvas_web.run_canvas(agent, plan(), request, ctx, user_sent=ASK, words=ASK, system="Bird", history=[],
                                 lang="fr", mode="hybrid") is done


@pytest.mark.parametrize("mode", ["off", "hosts"])
def test_site_photo_action_cannot_bypass_restricted_project_policy(project, monkeypatch, mode):
    from birds.canvas import code, turn

    projects, token, request, ctx, bind = project
    words = "Ajoute des images libres de droits à la page."
    agent = bind(words, mode)
    html = "<html><title>Paris</title><body><h1>Paris</h1></body></html>"
    repo = projects.open(token)
    repo.commit({"index.html": html.encode()}, "Page")
    head = repo.ref()
    request.canvas = {"project": {"id": token}}
    base = {"kind": "code", "code": code.make_code([{"name": "index.html", "lang": "html", "text": html}])}
    p = turn.Plan(mode="patch", kind="code", aid="a0123456789ab", base=base, version=2)
    monkeypatch.setattr(canvas_web, "plan_code_pictures", lambda *a, **k: pytest.fail("unscoped picture lookup"))
    out = canvas_work.run_work(agent, p, request, ctx, user_sent=words, words=words, system="Bird", history=[],
                               lang="fr")
    assert repo.ref() == head and not getattr(out, "canvas", None)
    assert "limitée" in out.answer and "inchangée" in out.answer
