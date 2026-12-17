"""One inference attempt can recover a live Bird turn, never replay a tool or change permissions."""
from __future__ import annotations

import json
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import Agent, Config, models
from birds.harness.factory import FactoryClient
from birds.harness.llm import CompletionsClient, EndpointError, FakeClient
from birds.harness.template import TemplateTokenizer
from birds.web import models_web
from birds.web.model_switch import ModelSwitch
from tests.test_accounts import events, make, sign_in
from tests.test_birdcloud_metering import DB
from tests.test_models import _backend, _Up

HF = models_web.FACTORY
FULL = models.BIRD_35B.key
FAST = models.BIRD_35B_FAST.key
PRICE = dict(enabled=True, input_micros=100, output_micros=160, cached_input_micros=20)
OFFER = dict(remaining_micros=50, month="2026-12", version=3, plan_id="plus", uid="A",
             rates={"bird-factory": PRICE, "bird35": PRICE})
# the hosted model's routes, in order (factory.FactoryClient._routes): a 429 or a 503 moves to the next one at once
ROUTES = [f"{models.BIRD_35B_FACTORY.served}:{p}" for p in models.BIRD_35B_FACTORY.providers]
ROUTES.append(models.BIRD_35B_FACTORY.served)


def _route(key, handler):
    spec = models.spec(key)
    transport = httpx.MockTransport(handler)
    if key == HF:
        client = FactoryClient("synthetic", transport=transport)
    else:
        client = CompletionsClient("https://simulation.invalid", key, transport=transport)
        client.model_spec = spec
        client.route = "chat"
    client.served_context = spec.context_tokens
    backend = _backend(client, key, models.tokenizer_for(TemplateTokenizer(), spec, own=models.template_of(spec)))
    backend.config.update({**spec.config(), **models.energy_config(spec)})
    return backend


def _reply(**fields):
    choice = dict(message=fields, finish_reason="tool_calls" if "tool_calls" in fields else "stop")
    return httpx.Response(200, json=dict(choices=[choice], usage=dict(prompt_tokens=64, completion_tokens=7)))


def _turn(hosted, key, receipts, *, offer=OFFER, refresh=None, cancel=None, pinned=False):
    return hosted.with_recovery(hosted.for_turn(key, allow_fallback=False), key, offer,
                                refresh or (lambda: offer), receipts.append, cancel or threading.Event(), pinned=pinned)


def _hosted(**backends):
    hosted = models_web.Hosted(_backend(FakeClient([]), models.DEFAULT), backends, choice=True)
    hosted.switch.set(backends)
    hosted.status.update({key: _Up() for key in backends})
    return hosted


@pytest.mark.parametrize("backup", [FULL, FAST])
@pytest.mark.parametrize("thinking", [True, False])
def test_agent_preserves_file_receipt_tools_and_context_after_outage(tmp_path, backup, thinking):
    sent, secondary, receipts = [], [], []

    def provider(request):
        sent.append(json.loads(request.content))
        if len(sent) == 1:
            return _reply(tool_calls=[dict(type="function", function=dict(name="write_file",
                          arguments=json.dumps(dict(name="bilan.txt", content="BILAN-42"))))])
        return httpx.Response(503, text="PRIVATE_TRACE")

    def replica(request):
        secondary.append(json.loads(request.content))
        return _reply(content="Le fichier bilan.txt est prêt.")

    hosted = _hosted(**{HF: _route(HF, provider), backup: _route(backup, replica)})
    turn = _turn(hosted, HF, receipts)
    cfg = Config(workspace=tmp_path, router="regex", context_tokens=32768, max_tokens=8192,
                 agent_first=True, allowed_tools=(), audit_file=None)
    agent = Agent(turn.llm, turn.tok, cfg)
    question = "Écris BILAN-42 dans le fichier bilan.txt."
    run = agent.run(question, lang="fr", thinking=thinking)
    assert run.stop_reason == "answer" and len(run.steps) == len(run.files) == 1
    assert (tmp_path / run.files[0]).read_text() == "BILAN-42"
    # the outage answered 503 on every route of the hosted model before the turn moved to the backup
    assert len(sent) == 1 + len(ROUTES) and len(secondary) == 1
    assert [s["model"] for s in sent[1:]] == ROUTES
    assert sent[-1]["tools"] == secondary[0]["tools"]
    assert models.BIRD_35B_FACTORY.identity["fr"] in sent[-1]["messages"][0]["content"]
    assert models.BIRD_35B.identity["fr"] in secondary[0]["messages"][0]["content"]
    assert secondary[0]["chat_template_kwargs"]["enable_thinking"] is thinking
    assert sent[-1]["messages"][1:] == secondary[0]["messages"][1:]
    assert question in str(secondary[0]) and secondary[0]["messages"][-1]["role"] == "tool"
    assert turn.llm.answered_by == backup and len(receipts) == 1
    assert receipts[0]["code"] == "model_fallback" and receipts[0]["model_id"] == backup
    assert "PRIVATE_TRACE" not in str(receipts) + run.answer and "synthetic" not in str(receipts)
    turn.llm.chat([dict(role="user", content="suite")], 20)
    assert len(sent) == 1 + len(ROUTES) and len(secondary) == 2 and len(receipts) == 1


@pytest.mark.parametrize("failure", ["read", "write", "partial", "tool", 302, 401, 402, 403, 404, 422, 504])
def test_no_ambiguous_request_transfer_or_replay(failure):
    sent, receipts = [], []
    def provider(request):
        sent.append(request)
        if failure == "read":
            raise httpx.ReadTimeout("PRIVATE_TRACE")
        if failure == "write":
            raise httpx.WriteTimeout("PRIVATE_TRACE")
        if failure in ("partial", "tool"):
            delta = {"content": "Une partie du texte a déjà été reçue."} if failure == "partial" else {"tool_calls": [{"function": {
                "name": "write_file", "arguments": '{"name": "a'}}]}
            first = json.dumps({"choices": [{"delta": delta}]})
            stream = 'data: ' + first + '\n\ndata: {"error": {"message": "PRIVATE_TRACE"}}\n\n'
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=stream)
        return httpx.Response(failure, text="PRIVATE_TRACE")
    hosted = _hosted(**{HF: _route(HF, provider), FULL: _route(FULL, lambda _: pytest.fail("unwanted replay"))})
    turn = _turn(hosted, HF, receipts)
    with pytest.raises(EndpointError) as err:
        turn.llm.generate("Hello", 10, [], on_token=lambda _: None)
    assert not receipts and turn.llm.answered_by == HF
    assert "PRIVATE_TRACE" not in str(err.value)
    # The existing 422 conservative body fallback stays on its one authorised route.
    assert len(sent) == (2 if failure == 422 else 1)


@pytest.mark.parametrize("issue", ["off", "plan", "version", "balance", "account", "window", "warming",
                                   "pinned", "cancel", "deadline", "cache", "chat", "anonymous", "stale"])
def test_no_switch_on_incompatible_or_stale_route(issue):
    cancel = threading.Event()
    calls, receipts = [], []
    def denied(request):
        calls.append(request)
        if issue == "cancel":
            cancel.set()
        if issue == "off":
            hosted.switch.set([HF])
        return httpx.Response(503, headers={"Retry-After": "120"})

    hosted = _hosted(**{HF: _route(HF, denied), FULL: _route(FULL, lambda _: pytest.fail("ineligible"))})
    patches = {"account": {"uid": "B"}, "version": {"version": 4}, "balance": {"remaining_micros": 0}}
    offer = OFFER
    if issue == "stale":
        hosted.switch.rpc = lambda *_: {}
    if issue == "plan":
        offer = dict(OFFER, rates={"bird-factory": PRICE})
    if issue == "anonymous":
        offer = None
    if issue == "cache":
        offer = dict(OFFER, rates={"bird-factory": PRICE, "bird35": dict(PRICE, cached_input_micros=10)})
    if issue == "window":
        hosted.extra[FULL].llm.context_limit = 8192
    if issue == "chat":
        hosted.extra[FULL].llm.chat_ok = False
    if issue == "warming":
        hosted.status[FULL].note("waking")
    turn = _turn(hosted, HF, receipts, offer=offer, refresh=lambda: {**offer, **patches.get(issue, {})},
                 cancel=cancel, pinned=issue == "pinned")
    with pytest.raises(EndpointError):
        turn.llm.generate("hello", 20, [], deadline=time.monotonic() + (1 if issue == "deadline" else 60))
    # every route of the hosted model refused (503) before any transfer was considered; none was allowed
    assert len(calls) == (0 if issue == "deadline" else len(ROUTES)) and not receipts


@pytest.mark.parametrize("failure", ["connect", "dns", 503, 429])
def test_only_one_router_retry_per_turn_with_identical_destination_and_body(failure):
    sent, receipts = [], []
    def provider(request):
        sent.append((str(request.url), json.loads(request.content)))
        if len(sent) == 2:
            return _reply(content="ok")
        if failure == "connect":
            raise httpx.ConnectTimeout("private")
        if failure == "dns":
            raise httpx.ConnectError("private")
        return httpx.Response(failure)

    hosted = _hosted(**{HF: _route(HF, provider)})
    turn = _turn(hosted, HF, receipts)
    assert turn.llm.generate("hello", 20, [])["text"] == "ok"
    with pytest.raises(EndpointError):
        turn.llm.generate("next", 20, [])
    assert all(url == sent[0][0] for url, _ in sent)  # always the same fixed router
    if failure in ("connect", "dns"):  # the router itself was not reached: the turn asks it again, once
        assert len(sent) == 3 and sent[0] == sent[1]
    else:
        # a refusal of one provider (429, 503): the next measured provider answers the same body at once; then a
        # refusal everywhere is asked again once, route by route, and no more
        same = [{k: v for k, v in body.items() if k != "model"} for _, body in sent]
        assert [body["model"] for _, body in sent] == ROUTES[:2] + ROUTES + ROUTES and same[0] == same[1]
    assert len(receipts) == 1 and receipts[0]["code"] == "model_retry"


@pytest.mark.parametrize("managed", [True, False])
def test_api_keeps_one_metered_receipt_and_sse_resume_does_not_repeat(monkeypatch, managed):
    monkeypatch.setenv("BIRD_NEXTSTEPS", "off")
    db, calls = DB(), []
    app, _ = make(db, monthly_tracking=True, cloud_metering=managed, model_choice=managed, accounts=True)
    hosted = app.state.hosted
    def provider(request):
        calls.append("HF")
        if not managed:
            hosted.switch.set({HF, FAST})  # it recovered while the turn was running
        return httpx.Response(503, text="PRIVATE_TRACE")

    def backup(request):
        calls.append("backup")
        return _reply(content="Le relais fonctionne.")

    hosted.switch = ModelSwitch(frozenset({HF, FAST} if managed else {HF}))
    hosted.extra.update({HF: _route(HF, provider), FAST: _route(FAST, backup)})
    hosted.status.update({HF: _Up(), FAST: _Up()})
    with TestClient(app) as c:
        sign_in(c)
        headers = {"X-Bird-Displayed-Model": HF, "X-Bird-Price-Version": "2"}
        body = {"messages": [{"role": "user", "content": "Écris deux mots de bienvenue."}], "model": HF}
        response = c.post("/api/chat", json=body, headers=headers)
        assert response.status_code == 200 and db.sent.wait(2)
        assert "PRIVATE_TRACE" not in response.text
        actual = events(response)
        assert [e["code"] for e in actual if e["type"] == "notice"] == ["model_fallback"]
        assert [e["model_id"] for e in actual if e["type"] == "usage"][-1] == FAST
        assert calls == ["HF"] * len(ROUTES) + ["backup"]
        c.get("/api/chat/resume", params={"turn": response.headers["x-bird-turn"]})
        assert calls == ["HF"] * len(ROUTES) + ["backup"]
        receipt, = db.records
        assert receipt["model_id"] == "bird-factory"
        assert receipt["prompt_tokens"] == 64 and receipt["completion_tokens"] == 7
