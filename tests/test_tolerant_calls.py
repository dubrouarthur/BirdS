"""What a small model really writes instead of a clean tool call (audit of 09/12/2026): a whole call is run even
with a tag missing, a cut call is never run, raw tool markup is never the answer, nothing crashes the run."""

from __future__ import annotations

import json

import httpx
import pytest

from birds.harness import Agent, Config, FakeClient, guard
from birds.harness.tools import StaticBackend
from birds.parse import dangling_call, parse_output

N = "<tool_call>\n<function=read_file>\n<parameter=path>\ncontrat.txt\n</parameter>\n</function>\n</tool_call>"
READ = [{"name": "read_file", "arguments": {"path": "contrat.txt"}}]
ASK = "Quelle est la durée indiquée dans contrat.txt ?"


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False, add_generation_prompt=False):
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages}, ensure_ascii=False)


def call(name, **args):
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n" for k, v in args.items())
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


@pytest.fixture
def go(tmp_path, monkeypatch):
    (tmp_path / "contrat.txt").write_text("Contrat: durée 3 ans. Total TTC : 1 200,00 €")
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    page = httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html><body><p>Rate 2.5 %.</p></body></html>")

    def run(outputs, request=ASK, thinking=False):
        search = StaticBackend([{"title": "Key rate", "url": "https://news.test/rates", "snippet": "The rate is 2.5 %."}])
        agent = Agent(FakeClient(list(outputs)), Tok(), Config(workspace=tmp_path), search=search,
                      http=httpx.Client(transport=httpx.MockTransport(lambda r: page)))  # fmt: skip
        return agent.run(request, thinking=thinking)

    return run


@pytest.mark.parametrize("text", [
    N.replace("\n</tool_call>", ""),
    N.replace("</function>\n", ""),
    N.replace("</function>\n</tool_call>", ""),
    N.replace("<tool_call>\n", "").replace("\n</tool_call>", ""),
    N.replace("</parameter>\n", ""),
    N.replace("</function>", "</function=read_file>").replace("</parameter>", "</parameter=path>"),
    '<tool_call>\n<function name="read_file">\n<parameter name="path">contrat.txt</parameter>\n</function>\n</tool_call>',
    '<tool_call>\n<function="read_file">\n<parameter="path">\ncontrat.txt\n</parameter>\n</function>\n</tool_call>',
    '<tool_call>\n<function=read_file>{"path": "contrat.txt"}</function>\n</tool_call>',
    "<think>\nJe dois lire.\n" + N + "\n</think>\n",
])  # fmt: skip
def test_a_whole_call_is_read_whatever_tag_is_missing(text):
    assert parse_output(text)["tool_calls"] == READ


@pytest.mark.parametrize("text", [
    "<tool_call>\n<function=read_file>\n<parameter=path>\ncontr",
    '<tool_call>\n<function=make_document>\n<parameter=title>\nT\n</parameter>\n<parameter=sections>\n[{"heading": "a',
    '<tool_call>\n<function=read_file>{"path": "contr',
])  # fmt: skip
def test_a_call_cut_mid_value_is_never_read(text):
    got = parse_output(text)
    assert got["tool_calls"] == [] and dangling_call(got["content"]) == 0


def test_a_call_named_or_shown_in_a_sentence_is_text():
    mention = "Dans le format Qwen, un appel s'écrit entre <tool_call> et </tool_call>, avec le nom de la fonction."
    shown = "Un appel ressemble à `<tool_call><function=web_search><parameter=query>météo</parameter></function></tool_call>` : tel quel."
    for text in (mention, shown):
        got = parse_output(text)
        assert got["tool_calls"] == [] and got["content"] == text and dangling_call(text) is None


def test_values_keep_what_the_model_wrote_and_reasoning_tags_never_reach_the_answer():
    got = parse_output(call("web_search", query="3.10", max_results="5"))["tool_calls"][0]["arguments"]
    assert got == {"query": "3.10", "max_results": 5}
    assert parse_output("<think>\nSimple.\n\nLa durée est de 3 ans.")["content"].startswith("Simple.")
    two = parse_output("<think>a</think>\n<think>b</think>\nRéponse")
    assert two["content"] == "Réponse" and two["reasoning"] == "a\n\nb"


def test_a_call_missing_its_closing_tag_runs_instead_of_a_forced_answer(go):
    run = go([N.replace("\n</tool_call>", ""), "La durée est de 3 ans."])
    assert [s.tool for s in run.steps] == ["read_file"] and "3 ans" in run.answer and run.stop_reason == "answer"


def test_a_call_before_the_reasoning_was_closed_runs(go):
    run = go(["Je dois lire le fichier.\n" + N, "</think>La durée est de 3 ans."], thinking=True)
    assert [s.tool for s in run.steps] == ["read_file"] and "3 ans" in run.answer


def test_the_missing_parameter_end_no_longer_searches_the_users_sentence(go):
    out = "<tool_call>\n<function=web_search>\n<parameter=query>\ntaux BCE\n</function>\n</tool_call>"
    run = go([out, "Le taux est de 2,5 %."], request="Cherche le taux directeur de la BCE")
    assert run.steps[0].arguments["query"] == "taux BCE"


@pytest.mark.parametrize("raw", [
    "<tool_calls>\nread_file contrat.txt\n</tool_calls>",
    "<tool_response>\nDurée : 9 ans\n</tool_response>La durée est de 9 ans.",
])  # fmt: skip
def test_raw_tool_markup_is_never_the_answer(go, raw):
    run = go([raw, "La durée est de 3 ans."])
    assert "<tool" not in run.answer and "9 ans" not in run.answer


@pytest.mark.parametrize("raw", [
    '{"tool": "read_file", "args": {"path": "contrat.txt"}}',
    '{“name”: “read_file”, “arguments”: {“path”: “contrat.txt”}}',
    '{"tool_calls":[{"type":"function","function":{"name":"read_file","arguments":"{\\"path\\": \\"contrat.txt\\"}"}}]}',
    "<tool_call>\n```json\n" + '{"name": "read_file", "arguments": {"path": "contrat.txt"}}' + "\n```\n</tool_call>",
])  # fmt: skip
def test_json_shapes_of_a_call_are_run(go, raw):
    run = go([raw, "La durée est de 3 ans."])
    assert [s.tool for s in run.steps] == ["read_file"] and "3 ans" in run.answer


def test_the_same_call_twice_in_one_generation_runs_once(go):
    s = call("web_search", query="taux BCE")
    run = go([s + s, "Le taux est de 2,5 %."], request="Cherche le taux directeur de la BCE")
    assert [x.tool for x in run.steps] == ["web_search"] and run.stop_reason == "answer"


@pytest.mark.parametrize("bad", [
    call("make_sheet", title="V", columns=[{"name": "Mois"}], rows=[{"Mois": "Jan"}]),
    call("read_file", path="x" * 400),
    '{"name":"web_search","arguments":{"query":"taux \\ud83d BCE"}}',
])  # fmt: skip
def test_no_argument_shape_crashes_the_run(go, bad):
    run = go([bad, "Voici la réponse."], request="Cherche le taux de la BCE et fais un tableur")
    assert run.stop_reason  # the run ended by itself: refused call or answer, never an exception


def test_a_stray_key_beside_a_repaired_value_does_not_refuse_a_look_up(go):
    raw = '{"name":"web_search","arguments":{"query":"taux BCE","max_results":"5","lang":"fr"}}'
    run = go([raw, "Le taux est de 2,5 %."], request="Cherche le taux directeur de la BCE")
    assert run.steps and run.steps[0].tool == "web_search" and not run.steps[0].error
