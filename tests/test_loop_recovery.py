"""The run survives what a real endpoint does (audit of 09/12/2026): a context that overflows, a tool call cut by
max_tokens, a connection that drops, a gateway page with HTTP 200."""

from __future__ import annotations

import json
import threading
import time

import httpx
import pytest

from birds.harness import Agent, Config, guard
from birds.harness.agent import SHRUNK_RESULT, shrink_messages
from birds.harness.llm import Cancelled, CompletionsClient, EndpointError, _cut
from birds.harness.tools import StaticBackend


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False, add_generation_prompt=False):
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages}, ensure_ascii=False)


def call(name, **args):
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n" for k, v in args.items())
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


class Script:
    """outputs: text | (text, finish_reason) | an exception to raise | a callable(prompt) -> one of those."""

    def __init__(self, outputs):
        self.outputs, self.prompts = list(outputs), []

    def generate(self, prompt, max_tokens, stop, *, on_token=None, **kw):
        self.prompts.append(prompt)
        o = self.outputs.pop(0) if self.outputs else ""
        if callable(o):
            o = o(prompt)
        if isinstance(o, Exception):
            raise o
        text, fin = (o, "stop") if isinstance(o, str) else o
        text = _cut(text, stop)
        if on_token:
            on_token(text)
        return {"text": text, "prompt_tokens": len(prompt) // 4, "completion_tokens": len(text) // 4, "seconds": 0.01,
                "finish_reason": fin}  # fmt: skip


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    page = "<html><body><article><p>" + "Le taux directeur est de 2,5 % depuis juin. " * 200 + "</p></article></body></html>"

    def build(outputs, **cfg):
        llm = Script(outputs)
        search = StaticBackend([{"title": "Key rate", "url": "https://news.test/rates", "snippet": "The rate is 2.5 %."}])
        http = httpx.Client(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, headers={"content-type": "text/html"}, content=page.encode())))  # fmt: skip
        return Agent(llm, Tok(), Config(workspace=tmp_path, **cfg), search=search, http=http), llm

    return build


def test_shrink_cuts_old_results_first_then_the_last_then_earlier_turns_and_keeps_indexes():
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "u" * 3000},
            {"role": "assistant", "content": "a" * 3000}, {"role": "user", "content": "la demande " * 500},
            {"role": "tool", "content": "x" * 6000}, {"role": "tool", "content": "y" * 6000}]  # fmt: skip
    request = msgs[3]["content"]
    assert shrink_messages(msgs, 3) and len(msgs[4]["content"]) < SHRUNK_RESULT + 40 and len(msgs[5]["content"]) == 6000
    assert shrink_messages(msgs, 3) and len(msgs[5]["content"]) < 2 * SHRUNK_RESULT + 40
    assert shrink_messages(msgs, 3) and len(msgs[1]["content"]) < 500 and len(msgs[2]["content"]) < 500
    assert not shrink_messages(msgs, 3)  # nothing left to give up: the caller reports the overflow
    assert len(msgs) == 6 and msgs[3]["content"] == request and msgs[0]["content"] == "S"


def test_a_context_overflow_mid_run_is_shrunk_and_answered_not_an_error_card(make):
    full = EndpointError("context_full", "the conversation alone fills the model's context", 400, context=16384)
    agent, llm = make([call("read_page", url="https://news.test/a"), call("read_page", url="https://news.test/b"),
                       full, "Le taux est de 2,5 %."])  # fmt: skip
    run = agent.run("Lis https://news.test/a et https://news.test/b puis donne le taux")
    assert run.stop_reason == "answer" and "2,5" in run.answer and run.shrunk == 1 and len(run.steps) == 2
    assert len(llm.prompts[3]) < len(llm.prompts[2])  # asked again, smaller


def test_an_overflow_with_nothing_to_give_up_is_still_reported(make):
    full = EndpointError("context_full", "the conversation alone fills the model's context", 400, context=16384)
    agent, _ = make([full])
    with pytest.raises(EndpointError):
        agent.run("Bonjour")


def long_document_call():
    head = "<tool_call>\n<function=make_document>\n<parameter=title>\nRapport\n</parameter>\n<parameter=sections>\n"
    sections = json.dumps([{"heading": "Taux", "content": "Un paragraphe du rapport. " * 30}], ensure_ascii=False)
    whole = head + sections + "\n</parameter>\n</function>\n</tool_call>"
    cut = len(head) + 200
    return whole[:cut], whole[cut:]


@pytest.mark.parametrize("stalled", [False, True])
def test_a_tool_call_cut_by_max_tokens_is_continued_and_the_file_is_made(make, stalled):
    prefix, tail = long_document_call()
    gap = [EndpointError("timeout", "lost reply")] if stalled else []
    agent, llm = make([(prefix, "length"), *gap, tail, "Voici le rapport."])
    run = agent.run("Rédige un rapport Word sur les taux directeurs")
    assert [s.tool for s in run.steps] == ["make_document"] and not run.steps[0].error and run.files
    assert llm.prompts[1].endswith(prefix)  # the model went on from the last character it wrote
    assert run.retried == len(gap) and (not stalled or llm.prompts[2] == llm.prompts[1])
    assert sum(u.get("kind") == "continue_call" for u in run.usage) == 1


def test_the_retry_budget_is_shared_with_long_tool_calls(make, tmp_path):
    (tmp_path / "source.txt").write_text("Taux directeur")
    slow = EndpointError("timeout", "lost reply")
    prefix, _ = long_document_call()
    agent, llm = make([call("read_file", path="source.txt"), slow, (prefix, "length"), slow, "Rapport incomplet."])
    run = agent.run("Lis source.txt et rédige un rapport Word sur les taux directeurs")
    assert run.retried == 1 and run.salvaged and not run.files
    assert [s.tool for s in run.steps] == ["read_file"]
    assert len(llm.prompts) == 5 and llm.prompts[3].endswith(prefix) and not json.loads(llm.prompts[4])["tools"]


def test_a_connection_dropped_mid_run_asks_the_step_once_more_and_keeps_the_tool_steps(make):
    gone = EndpointError("unreachable", "cannot reach the model endpoint (RemoteProtocolError)")
    agent, _ = make([call("web_search", query="taux directeur"), gone, "Le taux est de 2,5 %."])
    run = agent.run("Cherche le taux directeur de la BCE")
    assert run.stop_reason == "answer" and run.retried == 1 and [s.tool for s in run.steps] == ["web_search"]
    agent, _ = make([call("web_search", query="taux directeur"), gone, gone])
    with pytest.raises(EndpointError):  # twice: reported, never an endless retry
        agent.run("Cherche le taux directeur de la BCE")


def test_a_model_timeout_between_two_writes_keeps_tools_and_the_first_file(make, tmp_path):
    document = call("make_document", title="Ventes", sections=[{"heading": "Lyon", "content": "Total de 135 €."}])
    sheet = call("make_sheet", title="Budget", columns=["Ville", "CA"], rows=[["Lyon", 135]])
    slow = EndpointError("timeout", "the model stream stopped making progress")
    agent, llm = make([document, slow, sheet, "Les deux fichiers sont prêts."], agent_first=True,
                      allowed_tools=("make_document", "make_sheet"))
    run = agent.run("Crée un rapport Word et un classeur Excel.")
    assert run.stop_reason == "answer" and run.retried == 1 and not run.salvaged
    assert [s.tool for s in run.steps] == ["make_document", "make_sheet"]
    assert len(run.files) == 2 and all((tmp_path / f).is_file() for f in run.files)
    assert llm.prompts[1] == llm.prompts[2] and "make_sheet" in json.loads(llm.prompts[2])["tools"]


@pytest.mark.parametrize("seconds,retries,expected", [(180, 2, 1), (15, 2, 0), (180, 0, 0)])
def test_a_model_timeout_respects_the_turn_budget_and_client_retry_policy(make, seconds, retries, expected):
    slow = EndpointError("timeout", "the model stream stopped making progress")
    outputs = [call("web_search", query="taux directeur")] + [slow] * (1 + expected) + ["Le taux est de 2,5 %."]
    agent, llm = make(outputs, timeout_s=seconds)
    llm.RETRIES = retries
    run = agent.run("Cherche le taux directeur de la BCE")
    assert run.salvaged and run.retried == expected and [s.tool for s in run.steps] == ["web_search"]
    assert len(llm.prompts) == 3 + expected and not json.loads(llm.prompts[-1])["tools"]


def test_a_stop_during_a_model_timeout_does_not_retry_or_salvage(make):
    stop = threading.Event()

    def interrupted(_):
        stop.set()
        return EndpointError("timeout", "the endpoint did not answer in time")

    agent, llm = make([call("web_search", query="taux directeur"), interrupted])
    agent.hooks.cancel = stop
    with pytest.raises(Cancelled):
        agent.run("Cherche le taux directeur de la BCE")
    assert len(llm.prompts) == 2


@pytest.mark.parametrize("kind,status,retries", [("server", 429, 2), ("unauthorized", 401, 2), ("server", 503, 0)])
def test_an_explicit_refusal_or_a_client_with_no_replay_is_respected_after_work(make, kind, status, retries):
    error = EndpointError(kind, "request failed", status)
    agent, llm = make([call("web_search", query="taux directeur"), error])
    llm.RETRIES = retries
    with pytest.raises(EndpointError) as raised:
        agent.run("Cherche le taux directeur de la BCE")
    assert raised.value is error and len(llm.prompts) == 2


def test_reading_budget_spent_is_said_and_the_reading_tools_leave(make):
    agent, llm = make([call("read_page", url="https://news.test/a"), call("read_page", url="https://news.test/b"),
                       call("read_page", url="https://news.test/c"), "Le taux est de 2,5 %."],
                      max_result_chars=3000, max_context_chars=3100)  # fmt: skip
    run = agent.run("Lis https://news.test/a https://news.test/b https://news.test/c et donne le taux")
    last = json.loads(llm.prompts[-1])
    tools = [m["content"] for m in last["messages"] if m["role"] == "tool"]
    assert any(t.startswith("Reading budget spent") for t in tools) and "read_page" not in last["tools"], tools
    assert not any(t.strip() == "[truncated]" for t in tools) and run.stop_reason == "answer"


def client(handler):
    return CompletionsClient("https://model.test/v1", "bird", "k", transport=httpx.MockTransport(handler),
                             stream=False, sleep=lambda s: None)  # fmt: skip


def test_a_gateway_page_with_http_200_is_waking_never_a_json_crash(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    html = httpx.Response(200, headers={"content-type": "text/html"}, content=b"<!DOCTYPE html><html>Starting</html>")
    c = client(lambda r: html)
    with pytest.raises(EndpointError) as e:
        c.generate("Bonjour", 16, [], deadline=time.monotonic() + 30)
    assert e.value.kind == "waking"
    assert c.status() == "waking"
    c = client(lambda r: httpx.Response(200, json=[1, 2]))
    with pytest.raises(EndpointError) as e:
        c.generate("Bonjour", 16, [])
    assert e.value.kind == "server"


def test_one_dropped_connection_before_any_text_is_retried_once(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    n = {"calls": 0}

    def handler(r):
        n["calls"] += 1
        if n["calls"] == 1:
            raise httpx.ConnectError("reset")
        return httpx.Response(200, json={"choices": [{"text": "ok", "finish_reason": "stop"}]})

    assert client(handler).generate("Bonjour", 16, [])["text"] == "ok" and n["calls"] == 2


def test_the_token_estimate_follows_what_the_endpoint_measured(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    sent = []

    def handler(r):
        body = json.loads(r.content)
        sent.append(body["max_tokens"])
        return httpx.Response(200, json={"choices": [{"text": "ok", "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": len(body["prompt"]) // 4, "completion_tokens": 1}})  # fmt: skip

    c = client(handler)
    c.context_limit = 16384
    c.generate("x" * 4000, 1536, [])  # measures 4 characters per token
    c.generate("x" * 50000, 1536, [])  # 12 500 tokens: 3 852 free, the full answer fits
    assert sent[1] == 1536  # before: estimated at 3 characters per token and clamped to 64
