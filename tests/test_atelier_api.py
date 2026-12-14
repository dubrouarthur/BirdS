"""Public JSON follows the same project access, citations and tool loop as public pages."""
import json

import httpx
import pytest

from birds.envs import public_web
from birds.harness import guard
from birds.harness.tools import public_json
from birds.web import canvas_work
from tests.test_engine_execute import Backend, fresh, world
from tests.test_project_web import machine, private_rollout, project, readers, setting, store  # noqa: F401
from tests.test_work_loop import call
from tests.test_work_new_project import plan

HOST = "docs.python.org"
URL = f"https://{HOST}/v2/series?zone=France&limit=2"
WORDS = "Interroge cette API JSON et utilise les ventes pour le rapport " + URL
POLICY = {public_web.KEY: {"mode": "hosts", "hosts": [HOST]}}


def test_project_api_results_reach_the_next_model_step_with_source_and_unchanged_parameters(project):  # noqa: F811
    _, token, request, ctx, bind = project
    sent = []

    def fetch(req):
        sent.append((req.method, req.headers["host"], req.url.raw_path))
        assert req.headers["accept"].startswith("application/json")
        assert not {"cookie", "authorization", "referer"} & req.headers.keys()
        return httpx.Response(200, json={"results": [{"region": "Bretagne", "ventes": 87143.28}], "unit": "EUR"})

    agent = bind(WORDS, fetch=fetch, script=[
        call("read_page", url=URL),
        call("project_write", path="sales.py", content="print(87143.28)\n", message="Ventes"),
        "</think>Rapport créé [1].",
    ])
    result = canvas_work.run_new(agent, plan(), request, ctx, user_sent=WORDS, words=WORDS, system="Bird",
                                 history=[], lang="fr")
    assert result.canvas["project"]["id"] == token
    assert sent == [("GET", HOST, b"/v2/series?zone=France&limit=2")]
    assert "87143.28" not in agent.llm.prompts[0]
    assert all(v in agent.llm.prompts[1] for v in ("Bretagne", "87143.28", "EUR", "JSON", "[1]"))
    assert result.sources == [URL]
    step = next(s for s in result.steps if s.tool == "read_page")
    assert step.info["page"]["url"] == URL and "JSON" in step.info["page"]["title"]


@pytest.mark.parametrize("pin", [True, False])
def test_mcp_no_ambient_auth_partial_rows_and_auditable_source(monkeypatch, pin):
    sent = []
    items = [{"ville": "Orléans", "rang": i, "unit": "EUR"} for i in range(600)]

    def fetch(req):
        assert not {"cookie", "authorization", "x-api-key"} & req.headers.keys()
        assert req.url.query == b"zone=France&limit=2"
        sent.append((req.method, req.url.host, req.headers["host"]))
        return httpx.Response(200, json={"results": items, "total_count": 700},
                              headers={"content-type": "application/vnd.test+json; charset=UTF-8"})

    monkeypatch.setattr(guard, "resolve", lambda _: ["1.1.1.1"])
    monkeypatch.setattr(Backend, "config", {"pin_dns": pin, "max_result_chars": 1300})
    with httpx.Client(transport=httpx.MockTransport(fetch), auth=("a", "secret"), params={"key": "hidden"},
                      headers={"X-Api-Key": "private"}, cookies={"session": "cookie"}) as client:
        monkeypatch.setattr(Backend, "http", client)
        db, executor, token, rec = world(["read_page"], WORDS, mode="atelier", web="bird", context=POLICY)
        outcome = executor.call(rec, "read_page", {"url": URL}, "read")
        assert not outcome.is_error and "Partial response" in outcome.text and "of 600" in outcome.text
        assert len(outcome.text) <= 1300 and "[1]" in outcome.text
        data = json.loads(outcome.text.split("\n\n", 1)[1])
        assert data["total_count"] == 700
        assert 0 < len(data["results"]) < 600 and data["results"] == items[:len(data["results"])]
        saved = fresh(db, token)["state"]
        assert saved["sources"] == [URL] and saved["tainted"]
        trace = db.get_call(rec["owner"], rec["tid"], "read")
        assert trace["pages"][0]["url"] == URL and trace["sources"] == [URL]
        assert "hidden" not in repr(trace) and "private" not in repr(trace)
        monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "0")
        assert executor.call(rec, "read_page", {"url": URL}, "revoked").is_error
    assert sent == [("GET", "1.1.1.1" if pin else HOST, HOST)]


@pytest.mark.parametrize("suffix", [
    "?api_key=123", "?%2574oken=abc", "?X-Amz-Signature=abc", "?_method=DELETE",
    "/%64elete/123", "/token/short", "?action=send", "?Auth[Key]=x", "?callback=foo", "?op=delete_all",
])
def test_unsafe_user_api_never_reaches_dns(project, monkeypatch, suffix):  # noqa: F811
    url = f"https://{HOST}/api/v1/sales" + suffix
    agent = project[-1]("Lis cette API " + url + " ou consulte " + URL)
    read = readers(project, agent)["read_page"]
    monkeypatch.setattr(guard, "resolve", lambda _: pytest.fail("private or mutating URL reached DNS"))
    with pytest.raises(guard.Blocked):
        read.run({"url": url})


def test_project_cannot_add_query_data_change_host_follow_redirects_or_outrun_revocation(project):  # noqa: F811
    projects, token, _, _, bind = project
    sent = []

    def fetch(req):
        sent.append(req.url)
        return httpx.Response(307, headers={"location": f"https://{HOST}/v2/unauthorised"})

    read = readers(project, bind(WORDS, fetch=fetch))["read_page"]
    for args in ({"url": URL + "&data=projectonly"}, {"url": URL, "method": "POST"},
                 {"url": URL, "headers": {"X-Api-Key": "credential"}}, {"url": URL.replace(HOST, "other.test")},
                 {"url": URL.replace("https:", "http:")}, {"url": URL}):
        with pytest.raises(guard.Blocked):
            read.run(args)
    setting(projects, token, "off")
    with pytest.raises(guard.Blocked):
        read.run({"url": URL})
    assert len(sent) == 1 and not read.after()


@pytest.mark.parametrize(("status", "body", "error"), [
    (200, b'{"a":1,"a":2}', guard.ToolError), (200, b'{"a":NaN}', guard.ToolError),
    (200, b'{"success":false,"error":"usersecret"}', guard.ToolError),
    (200, b'{"sales":123456789.0e123456789012345678901}', guard.ToolError),
    (200, b'{"results":[{"api_key":"usersecret"}]}', guard.Blocked),
    (200, b'{"data":', guard.ToolError), (200, b"[" * 2000, guard.ToolError),
    (200, b" " * (public_json.MAX_BYTES + 1), guard.Blocked),
    (206, b'{"total":2}', guard.ToolError), (401, b"usersecret", guard.ToolError),
    (429, b"usersecret", guard.ToolError),
])
def test_refusals_never_return_partial_values_trace_a_source_or_retry(project, status, body, error):  # noqa: F811
    calls = []

    def fetch(req):
        calls.append(req.url)
        return httpx.Response(status, content=body, headers={"content-type": "application/json"})

    read = readers(project, project[-1](WORDS, fetch=fetch))["read_page"]
    with pytest.raises(error) as failure:
        read.run({"url": URL})
    assert "usersecret" not in str(failure.value)
    assert len(calls) == 1 and not read.after()


def test_refused_or_private_api_stays_offline(project, monkeypatch):  # noqa: F811
    bind = project[-1]
    assert not readers(project, bind("N’appelle pas cette API " + URL))
    assert not readers(project, bind("Do not call the API " + URL))
    assert not readers(project, bind(WORDS, mode="off"))
    monkeypatch.setattr(guard, "resolve", lambda _: ["127.0.0.1"])
    with pytest.raises(guard.Blocked):
        readers(project, bind(WORDS))["read_page"].run({"url": URL})


def test_financial_api_keeps_exact_decimal_places_without_a_float_round_trip(project):  # noqa: F811
    amount = b'[{"unit_cost":0.0012000,"balance":912345678901234.56789}]'
    agent = project[-1](WORDS, fetch=lambda _: httpx.Response(
        200, content=amount, headers={"content-type": "application/json"}))
    result = readers(project, agent)["read_page"].run({"url": URL})
    assert result.split("\n\n", 1)[1] == amount.decode()
