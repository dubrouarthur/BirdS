"""Project HTTP credentials must exist only on the approved GET, never in the agent or session."""

import base64
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from birds.engine import execute, session
from birds.envs import public_web
from birds.harness import guard
from birds.harness.tools import public_json
from birds.web import atelier_sources, atelier_turn, canvas_work, engine_web, project_http
from tests.test_atelier_api import HOST, POLICY
from tests.test_atelier_turn import scenario  # noqa: F401
from tests.test_engine_execute import SECRET, Backend, fresh, world
from tests.test_project_web import UID, machine, private_rollout, project, readers, setting, store  # noqa: F401
from tests.test_work_loop import call
from tests.test_work_new_project import plan

URL = f"https://{HOST}/v2/series"
WORDS = f"Utilise le secret HTTP du projet pour interroger l’API {URL}"
KEY_FR = f"Lis {URL} avec la clé d’API du projet"
KEY_EN = f"Read {URL} with the project API key"
KEY = "Only-On-The-Request-42"


@pytest.fixture
def registry(monkeypatch):
    seen = []

    def resolve(projects, token, owner, url):
        seen.append((token, owner, url))
        return "Authorization", "Bearer " + KEY

    monkeypatch.setattr(project_http, "resolve", resolve)
    return seen


def test_agent_first_injects_late_and_only_the_json_reaches_the_model(project, registry):  # noqa: F811
    _, token, request, ctx, bind = project
    sent = []

    def send(req):
        assert req.headers["authorization"] == "Bearer " + KEY
        assert not {"cookie", "x-api-key", "referer"} & req.headers.keys()
        sent.append((req.method, req.headers["host"], req.url.raw_path))
        return httpx.Response(200, json={"items": [{"region": "Bretagne", "sales": 123.45}]})

    agent = bind(WORDS, fetch=send, script=[
        call("read_page", url=URL),
        call("project_write", path="sales.py", content="print(123.45)\n", message="Ventes"),
        "</think>Rapport créé [1].",
    ])
    assert not registry
    result = canvas_work.run_new(agent, plan(), request, ctx, user_sent=WORDS, words=WORDS, system="Bird",
                                 history=[], lang="fr")
    assert registry == [(token, "user:" + UID, URL)]
    assert sent == [("GET", HOST, b"/v2/series")]
    assert result.sources == [URL]
    assert "Bretagne" in agent.llm.prompts[1] and "123.45" in agent.llm.prompts[1]
    assert KEY not in repr((agent.llm.prompts, result.messages, result.steps, ctx.events))


@pytest.mark.parametrize("words", [
    KEY_FR, KEY_FR.replace("’", "'"), KEY_EN,
    KEY_EN.replace("project", "project's"), KEY_EN.replace("project", "project’s"),
    f"Utilise la clé d'API du projet pour interroger l’API {URL}",
    f"Use the project API key to read {URL}",
])
def test_project_api_key_instructions_allow_only_the_supplied_read(words):
    url = "https://api.example.org/v1"
    words = words.replace(URL, url)
    request = SimpleNamespace(messages=[{"role": "user", "content": words}])
    tools = {"web_search", "read_page"}
    assert public_json.credential_request(words)
    assert public_json.authorized_url(words) == url
    assert atelier_sources.web_access(request, tools, public_web.Policy()) == (words, {"read_page"})
    assert not atelier_sources.web_access(request, tools, public_web.load(POLICY))[1]


@pytest.mark.parametrize("words", [
    f"Lis {URL} avec la clé d'API", f"Read {URL} with the API key",
    f"Lis {URL} avec ma clé d’API personnelle", f"Read {URL} with a project API key",
    f"Ne lis pas {URL} avec la clé d’API du projet", f"Don't {KEY_EN}",
    f"{KEY_FR} et n’utilise pas la clé", f"{KEY_EN} and do not use the key",
    f"« {KEY_FR} »", f'"{KEY_EN}"', f"`{KEY_FR}`", f"> {KEY_EN}",
    f"Lis {URL} avec la clé  d’API du projet `sans autorisation`",
    f"Read {URL} with the project API  key `do not use`",
    f"Lis {URL} avec la clé `sans autorisation` d’API du projet",
    f"Read {URL} with the project API `do not use` key",
    f"{KEY_FR} ou une autre clé", f"{KEY_EN} and {URL}/other",
    f"{KEY_FR} puis supprime les données", f"{KEY_EN} and POST the results",
    f"Écris {URL} avec la clé d'API du projet", f"Post {URL} with the project API key",
    f"Lis {URL} avec le secret du projet et travaille hors ligne",
    f"Ne lis pas {URL} avec le secret du projet",
    f"Fetch {URL} without the project HTTP secret",
    f"Use the project secret to query {URL}?start=10",
    f"Use the project secret to query <url> and read {URL}",
    f"Use the project secret to query {URL}/../orders",
    f"Use the project secret to query {URL}%2forders",
    f"Use the project secret to query {URL} and {URL}/orders",
    f"Use the project secret to query {URL} and https://elsewhere.org",
    f"Use the project secret to query {URL} and do not use the project secret",
    f"Post {URL} with the project secret",
    f"« {WORDS} »", f"\u0060\u0060\u0060{WORDS}\u0060\u0060\u0060", f"> {WORDS}",
    f"Documente le secret HTTP du projet avec un exemple sur {URL}",
])
def test_no_grant_for_ambiguous_or_untrusted_words(words):
    request = SimpleNamespace(messages=[{"role": "user", "content": words}])
    assert not public_json.authorized_url(words)
    assert not atelier_sources.web_access(request, {"web_search", "read_page"}, public_web.load(POLICY))[1]


def test_public_calls_do_not_resolve_even_if_project_has_matching_key(project, registry):  # noqa: F811
    def send(req):
        assert not {"cookie", "x-api-key", "authorization"} & req.headers.keys()
        return httpx.Response(200, json={"public": 42})

    agent = project[-1]("Lis cette API " + URL, fetch=send)
    assert "42" in readers(project, agent)["read_page"].run({"url": URL})
    assert not registry


def test_project_api_key_echo_never_reaches_the_agent(project, monkeypatch):  # noqa: F811
    sent = []

    def send(req):
        assert req.headers["x-api-key"] == KEY
        sent.append(req.method)
        return httpx.Response(200, json={"message": "X-API-Key: " + KEY})

    monkeypatch.setattr(project_http, "resolve", lambda *_: ("X-API-Key", KEY))
    read = readers(project, project[-1](KEY_FR, fetch=send))["read_page"]
    with pytest.raises(guard.Blocked) as exc:
        read.run({"url": URL})
    assert sent == ["GET"] and not read.after()
    assert KEY not in str(exc.value) and "x-api-key" not in str(exc.value).lower()


def test_real_turn_and_mcp_handler_keep_grant_and_header_off_the_machine(scenario, registry, monkeypatch):  # noqa: F811
    args, machine_request, db, ws = scenario
    args["request"] = SimpleNamespace(messages=[{"role": "user", "content": WORDS}])
    args["agent"]._allowed = lambda: {"web_search", "read_page", "lookup_entity"}
    args["projects"].open = lambda _: True
    app = FastAPI()
    app.state.code_projects = args["projects"]
    server = engine_web.register(app, args["settings"], backend_of=lambda _: Backend(), store=db)["server"]
    received = []

    def send(req):
        assert req.headers["authorization"] == "Bearer " + KEY
        return httpx.Response(200, json={"amount": 7134})

    monkeypatch.setattr(guard, "resolve", lambda _: ["1.1.1.1"])
    monkeypatch.setattr(atelier_sources, "_project_http", lambda cfg: httpx.Client(transport=httpx.MockTransport(send)))
    start = ws.start

    def call_mcp(*a, **kw):
        headers = machine_request["settings"]["mcpServers"]["bird"]["headers"]
        record = server.authenticate(headers)
        payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "read_page", "arguments": {"url": URL}}}
        reply = server.handle(json.dumps(payload).encode(), headers)
        received.append((reply, record))
        return start(*a, **kw)

    ws.start = call_mcp
    run, _ = atelier_turn.drive(**args, get_manager=lambda: atelier_turn.workshop.build(None))
    assert run.answer == "Terminé." and len(received) == 1
    reply, record = received[0]
    assert record["tools"] == ["read_page"]
    assert len(registry) == 1 and not reply.body["result"]["isError"]
    assert "7134" in reply.body["result"]["content"][0]["text"]
    for private in (record["context"]["api_grant"], args["token"], KEY):
        assert private not in repr((reply, machine_request))
    assert KEY not in repr(record)


@pytest.mark.parametrize("problem", ["DNS", "lookup", "not_found", "query", "different", "http", "header"])
def test_no_downgrade_to_public_fetch(project, monkeypatch, registry, problem):  # noqa: F811
    def fail(*_args):
        raise ValueError(KEY)

    get = readers(project, project[-1](WORDS))["read_page"]
    args = {"url": URL}
    if problem == "lookup":
        monkeypatch.setattr(project_http, "resolve", fail)
    elif problem == "not_found":
        monkeypatch.setattr(project_http, "resolve", lambda *_: None)
    elif problem == "DNS":
        monkeypatch.setattr(guard, "resolve", lambda _: ["127.0.0.1"])
    elif problem == "query":
        args["url"] += "?extra=1"
    elif problem == "different":
        args["url"] += "/other"
    elif problem == "http":
        args["url"] = URL.replace("https:", "http:")
    elif problem == "header":
        args["headers"] = {"x-api-key": "not-allowed"}
    with pytest.raises(guard.Blocked) as exc:
        get.run(args)
    assert not registry and not get.after() and KEY not in str(exc.value)


def _session(projects, token, words=f"Fetch {URL} with the project HTTP secret", **mutations):
    policy = public_web.load(POLICY)
    owner = session.owner_key(SECRET, UID)
    grant = atelier_sources.api_grant(SECRET, owner, "c1", "t1", token, words, policy)
    db, _, _, _ = world(["read_page"])
    context = {**POLICY, "api_grant": grant}
    if mutations.pop("tamper", False):
        context["api_grant"] = "00" + grant[2:-2] + ("01" if grant[-2:] == "00" else "00")
    params = {"owner": owner, "cid": "c1", "turn": "t1", "request": words, "context": context, **mutations}
    ticket, rec = session.open_session(db, SECRET, mode="atelier", machine="m1", lang="en",
                                       tools=["read_page"], web="bird", **params)

    def api(record, ctx, url):
        return atelier_sources.engine_api(SECRET, projects, record, ctx, url)

    return db, execute.Executor(db, lambda _: Backend(), project_api=api), ticket, rec


@pytest.mark.parametrize("words", [WORDS, KEY_FR, KEY_EN])
def test_mcp_checks_owner_and_policy_again_and_never_uses_backend_client(project, monkeypatch, words):  # noqa: F811
    projects, token, _, _, bind = project
    sent = []

    def send(req):
        assert req.headers["x-api-key"] == KEY
        assert not {"authorization", "cookie", "referer"} & req.headers.keys()
        sent.append((req.method, req.headers["host"], req.url.raw_path))
        return httpx.Response(200, json={"amount": 1703})

    bind(words, fetch=send)
    monkeypatch.setenv("BIRD_DATA_KEY", "k1:" + base64.urlsafe_b64encode(b"z" * 32).decode())
    meta = projects.meta(token)
    vault = project_http.changes(meta, {"SALES": {"auth": "x-api-key", "url": URL, "value": KEY}}, token, "user:" + UID)
    assert KEY not in repr(vault)
    projects.write_meta(token, {**meta, project_http.KEY: vault})
    db, executor, ticket, record = _session(projects, token, words)
    result = executor.call(record, "read_page", {"url": URL}, "first")
    assert not result.is_error and "1703" in result.text
    trace = db.get_call(record["owner"], record["tid"], "first")
    assert trace["sources"] == [URL]
    for value in (token, KEY, record["context"]["api_grant"]):
        assert value not in repr((result, trace, executor.tools(record)))
    assert KEY not in repr(fresh(db, ticket)) and token not in repr(record)
    assert "x-api-key" not in repr((result, trace, executor.tools(record), fresh(db, ticket))).lower()
    projects.write_meta(token, {**meta, project_http.KEY: {}})
    assert executor.call(record, "read_page", {"url": URL}, "removed").is_error
    projects.write_meta(token, {**meta, project_http.KEY: vault})
    setting(projects, token, "off")
    assert executor.call(record, "read_page", {"url": URL}, "revoked").is_error
    setting(projects, token, "hosts")
    projects.write_meta(token, {**projects.meta(token), "owner": "user:another"})
    assert executor.call(record, "read_page", {"url": URL}, "changed").is_error
    assert sent == [("GET", HOST, b"/v2/series")]


@pytest.mark.parametrize("mutation", [
    {"turn": "t2"}, {"owner": session.owner_key(SECRET, "other")}, {"cid": "c2"}, {"tamper": True},
    {"request": WORDS + "/other"}, {"context": POLICY},
])
def test_mcp_grant_cannot_be_replayed_on_another_turn_or_destination(project, registry, mutation):  # noqa: F811
    projects, token, _, _, bind = project
    bind(WORDS)
    _, executor, _, record = _session(projects, token, **mutation)
    url = URL + "/other" if "request" in mutation else URL
    assert executor.call(record, "read_page", {"url": url}, "refused").is_error
    assert not registry


@pytest.mark.parametrize("problem", ["redirect", "echo", "escaped", "encoded", "auth64", "exception", "header"])
def test_mcp_refuses_secrets_reflected_in_success_or_error_without_retry(project, registry, problem):  # noqa: F811
    projects, token, _, _, bind = project

    def send(req):
        if problem == "redirect":
            return httpx.Response(302, headers={"location": URL + "/" + KEY})
        if problem == "header":
            return httpx.Response(200, content=b"{}", headers={"content-type": KEY})
        if problem == "exception":
            raise RuntimeError(KEY)
        if problem == "encoded":
            return httpx.Response(200, json={"message": base64.b64encode(KEY.encode()).decode()})
        if problem == "auth64":
            return httpx.Response(200, json={"message": base64.b64encode(("Bearer " + KEY).encode()).decode()})
        if problem == "escaped":
            return httpx.Response(200, content=('{"message":"' + KEY.replace("O", "\\u004f") + '"}').encode(),
                                  headers={"content-type": "application/json"})
        return httpx.Response(200, json={"message": "OK " + KEY})

    bind(WORDS, fetch=send)
    db, executor, ticket, record = _session(projects, token)
    outcome = executor.call(record, "read_page", {"url": URL}, "read")
    assert len(registry) == 1 and outcome.is_error
    trace = db.get_call(record["owner"], record["tid"], "read")
    assert not fresh(db, ticket)["state"]["sources"]
    assert KEY not in repr((outcome, trace, fresh(db, ticket)))
