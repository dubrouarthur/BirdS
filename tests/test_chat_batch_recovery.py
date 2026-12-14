"""Replay a small model's chat API with the real harness and DOCX writer, no live inference."""
import json

import httpx
import pytest
from docx import Document

from birds.harness import Agent, Config, models, repair
from birds.harness.llm import CompletionsClient
from birds.harness.template import TemplateTokenizer


def _doc(city):
    args = {"title": city, "sections": [{"heading": "Repères", "content": f"Rapport de contrôle de {city}."}]}
    return {"function": {"name": "make_document", "arguments": json.dumps(args)}}


def _run(tmp_path, reply, *, thinking=False):
    requests = []

    def serve(request):
        assert request.url.path == "/v1/chat/completions"
        requests.append(json.loads(request.content))
        return reply(requests)

    client = CompletionsClient("https://small.example.test/v1", "small", transport=httpx.MockTransport(serve))
    client.route = "chat"
    tok = models.ModelTemplate(TemplateTokenizer(), models.BIRD_S_4B)
    config = Config(workspace=tmp_path, audit_file=None, allowed_tools=("make_document",), scaffold=False, router="off")
    agent = Agent(client, tok, config)
    run = agent.run("Prépare deux fiches Word séparées, une pour Lyon et une pour Paris.", thinking=thinking)
    return run, requests


def _msg(calls=None, text=None):
    choice = {"message": {"tool_calls": calls, "content": text}, "finish_reason": "tool_calls" if calls else "stop"}
    return httpx.Response(200, json={"choices": [choice], "usage": {"prompt_tokens": 320, "completion_tokens": 37}})


@pytest.mark.parametrize("second", [
    {"function": {"arguments": '{"title":"PRIVATE"}'}},
    {"function": {"name": "make_document", "arguments": '{"title":"PRIVATE'}},
    {"function": {"name": "make_document", "arguments": ["PRIVATE"]}},
    {"function": {"name": "make_document"}},
    {"function": {"name": "make_document(", "arguments": "{}"}},
    {"function": {"name": "make_document", "arguments": {"invalid key": "PRIVATE"}}},
    dict(_doc("Paris"), index=0),
    {"function": "PRIVATE"},
    None,
])
def test_native_batch_is_rejected_as_a_whole_before_one_clean_retry(tmp_path, second):
    def respond(requests):
        if len(requests) == 1:
            return _msg([_doc("Lyon"), second], "La première fiche est prête.")
        if len(requests) == 2:
            assert not list(tmp_path.rglob("*.docx"))
            assert "PRIVATE" not in json.dumps(requests[-1])
            assert "not executed" in json.dumps(requests[-1])
            assert not any(m["role"] == "tool" for m in requests[-1]["messages"])  # no orphan result
            return _msg([_doc("Lyon"), _doc("Paris")])
        return _msg(text="Les deux fiches sont prêtes.")

    run, requests = _run(tmp_path, respond)
    assert len(requests) == 3 and run.stop_reason == "answer"
    assert [s.arguments["title"] for s in run.steps] == ["Lyon", "Paris"]
    assert len(run.files) == 2
    for city, path in zip(("Lyon", "Paris"), run.files, strict=True):
        assert city in " ".join(p.text for p in Document(tmp_path / path).paragraphs)
    assert all(usage["completion_tokens"] == 37 for usage in run.usage)
    assert "not executed" not in json.dumps(requests[-1])


@pytest.mark.parametrize("thinking", [True, False])
def test_cut_native_stream_never_commits_the_prefix_or_accepts_a_false_success(tmp_path, thinking):
    def respond(requests):
        if len(requests) > 1:
            return _msg(text="Les deux fiches sont prêtes.")
        first = {"tool_calls": [dict(_doc("Lyon"), index=0)]}
        last = {"tool_calls": [{"index": 1, "function": {"name": "make_document", "arguments": '{"title":"PRIV'}}]}
        events = [{"choices": [{"delta": first}]}, {"choices": [{"delta": last, "finish_reason": "length"}]}]
        stream = "".join("data: " + json.dumps(event) + "\n\n" for event in events)
        return httpx.Response(200, text=stream + "data: [DONE]\n\n", headers={"content-type": "text/event-stream"})

    run, requests = _run(tmp_path, respond, thinking=thinking)
    assert len(requests) == 2 and "PRIV" not in json.dumps(requests[1])
    assert not run.steps and not run.files and not list(tmp_path.rglob("*.docx"))
    assert run.stop_reason == "malformed_output" and "incompl" in run.answer and "prêtes" not in run.answer


@pytest.mark.parametrize("wrapper", ["{}", "<tool_call>{}</tool_call>", "```json\n{}\n```"])
def test_model_written_tool_calls_envelope_keeps_every_call_or_none(wrapper):
    def salvage(*calls, **kwargs):
        response = wrapper.format(json.dumps({"tool_calls": calls}))
        return repair.salvage_calls(response, {"make_document"}, **kwargs)

    calls, _, _ = salvage(_doc("Lyon"), _doc("Paris"))
    assert [c["arguments"]["title"] for c in calls] == ["Lyon", "Paris"]
    for bad in [None, {"name": "unknown", "arguments": {}}, {"function": {"name": "make_document"}},
                {"function": {"name": "make_document", "arguments": '{"title":"Par'}}]:
        for pair in [(_doc("Lyon"), bad), (bad, _doc("Lyon"))]:
            calls, _, note = salvage(*pair)
            assert calls == [] and note == repair.INCOMPLETE_BATCH
    if wrapper == "{}":
        for flag in ["code_ask", "flagged"]:
            assert not salvage(_doc("Lyon"), _doc("Paris"), **{flag: True})[0]


def test_wrapped_calls_in_content_write_both_files_in_order(tmp_path):
    def respond(requests):
        if len(requests) == 1:
            return _msg(text=json.dumps({"tool_calls": [_doc("Lyon"), _doc("Paris")]}))
        return _msg(text="Les deux fiches sont prêtes.")

    run, _ = _run(tmp_path, respond)
    assert [s.arguments["title"] for s in run.steps] == ["Lyon", "Paris"] and len(run.files) == 2


def test_escaped_quotes_in_an_argument_do_not_end_the_outer_envelope():
    raw = json.dumps({"tool_calls": [_doc("Symbole }"), _doc("Paris")]})
    calls, _, _ = repair.salvage_calls(raw, {"make_document"})
    assert [c["arguments"]["title"] for c in calls] == ["Symbole }", "Paris"]


@pytest.mark.parametrize("prefix", ["", "<tool_call>", "```json\n"])
def test_cut_outer_envelope_is_not_completed_by_guessing(prefix):
    raw = prefix + json.dumps({"tool_calls": [_doc("Lyon")]})[:-2]
    calls, _, note = repair.salvage_calls(raw, {"make_document"})
    assert not calls and note == repair.INCOMPLETE_BATCH
