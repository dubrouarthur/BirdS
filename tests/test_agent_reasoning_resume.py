"""Model-managed reasoning and resumption after an empty, length-limited generation."""

import json

import httpx
import pytest

from birds.harness import Agent, Config, FakeClient, models, reflexion
from birds.harness.agent import Hooks
from birds.harness.factory import FactoryClient
from birds.render import prompt
from tests.test_provider_canvas import ASK, HTML, SPEC, service, tokenizer
from tests.test_reflexion import Tok


def _factory(tmp_path, responses, *, timeout=260, level="faucon", canvas=True):
    llm, calls = service(responses)
    cfg = Config(workspace=tmp_path, **SPEC.config())
    cfg.router, cfg.timeout_s = "regex", timeout
    cfg.allowed_tools = () if canvas else ("calculate",)
    if canvas:
        cfg.canvas_kind, cfg.canvas_mode, cfg.canvas_sink = "code", "create", object()
        cfg.sampling_task = "code"
    live, seen, answer = [], [], []
    hooks = Hooks(on_token=answer.append, on_think=live.append, on_thought=seen.append)
    run = Agent(llm, tokenizer(), cfg, hooks=hooks).run(
        ASK if canvas else "Calcule 120 fois 15.", lang="fr", reflexion=level
    )
    visible = json.dumps([live, seen, run.thoughts, run.reflexion, answer], ensure_ascii=False)
    assert "NEVER_SHOW" not in visible and "Budget de réflexion" not in visible
    return run, calls


@pytest.mark.parametrize("level", ["colibri", "faucon"])
@pytest.mark.parametrize("empty", [{}, {"content": "   "}])
def test_one_empty_length_continues_the_actual_page_request(tmp_path, level, empty):
    run, calls = _factory(tmp_path, [(empty, "length"), ({"content": HTML}, "stop")], level=level)
    assert run.stop_reason == "answer" and "navy" in run.answer
    assert len(calls) == 2 and calls[1]["messages"] != calls[0]["messages"]
    assert calls[1]["messages"][0] == calls[0]["messages"][0]
    assert ASK in str(calls[1]["messages"]) and "index.html" in calls[1]["messages"][-1]["content"]
    expected = SPEC.max_tokens + int(reflexion.LEVELS[level].think_tokens * SPEC.autonomy.think_scale)
    assert [c["max_tokens"] for c in calls] == [expected, expected]
    assert all("_agent_output" not in c and "_resume_output" not in c for c in calls)
    assert "reasoning_effort" not in calls[0] and calls[1]["reasoning_effort"] == "none"
    assert not run.thoughts and not run.think_cut and not run.reflexion["cut"]
    assert not run.salvaged
    assert run.report["completion_tokens"] == 8192 + 33 and run.report["prompt_tokens"] == 140
    assert [u["finish_reason"] for u in run.usage] == ["length", "stop"]


@pytest.mark.parametrize("timeout,count", [(260, 2), (15, 1)])
def test_empty_provider_result_is_bounded_even_if_there_are_no_tools(tmp_path, timeout, count):
    run, calls = _factory(tmp_path, [({}, "length")], timeout=timeout)
    assert len(calls) == count and len(run.usage) == count
    assert run.stop_reason == "empty_output" and not run.salvaged
    assert "génération" in run.answer and "Choisissez" not in run.answer
    assert not run.thoughts and not run.reasoning
    assert run.report["completion_tokens"] == 8192 * count


def test_recovery_keeps_native_tool_results_and_does_not_repeat_the_action(tmp_path):
    action = {"index": 0, "type": "function", "id": "calc",
              "function": {"name": "calculate", "arguments": json.dumps({"question": "120*15"})}}
    run, calls = _factory(tmp_path, [({"tool_calls": [action]}, "tool_calls"), ({}, "length"),
                                     ({"content": "Le résultat est 1 800."}, "stop")], canvas=False, level="colibri")
    assert run.stop_reason == "answer" and "1 800" in run.answer
    assert len(calls) == 3 and calls[2]["tools"] == calls[1]["tools"]
    assert [s.tool for s in run.steps] == ["calculate"] and not run.steps[0].error
    assert [m for m in calls[2]["messages"] if m["role"] == "tool"] == [
        m for m in calls[1]["messages"] if m["role"] == "tool"
    ]
    assert run.report["completion_tokens"] == 8192 + 66 and not run.think_cut


def test_an_agent_can_keep_reasoning_beyond_its_level(tmp_path):
    costs = ("loyer", "salaires", "énergie", "transport", "stock", "publicité", "assurance", "impôts", "outillage")
    text = " ".join(f"Hypothèse {i} avec {costs[i % 9]} à {i * 37} €, {costs[(i * 5 + 2) % 9]} pèse {i * 13 % 97} %."
                    for i in range(125))
    llm = FakeClient(["<think>" + text + "</think>La marge progresse."])
    cfg = Config(workspace=tmp_path, agent_first=True, allowed_tools=(), router="regex")
    run = Agent(llm, Tok(), cfg).run("Analyse la marge.", lang="fr", reflexion="hirondelle")
    assert run.stop_reason == "answer" and run.answer == "La marge progresse."
    assert len(llm.prompts) == 1 and not run.think_cut
    assert run.reflexion["think_chars"] > reflexion.LEVELS["hirondelle"].think_chars
    assert not reflexion.public(run.reflexion)["budget_chars"]


def test_bounded_non_agent_keeps_the_private_prompt_only(tmp_path):
    from tests.test_code_turns import DRAFT_LONG

    llm = FakeClient([DRAFT_LONG, "Voici la réponse."])
    cfg = Config(workspace=tmp_path, sampling_task="code", free_code=True, router="regex")
    live, seen = [], []
    hooks = Hooks(on_token=lambda _: None, on_think=live.append, on_thought=seen.append)
    run = Agent(llm, Tok(), cfg, hooks=hooks).run("Crée un jeu", lang="fr", reflexion="hirondelle")
    assert run.think_cut and reflexion.CLOSE_DRAFT["fr"] in llm.prompts[1]
    public = json.dumps([live, seen, run.thoughts, run.reflexion], ensure_ascii=False)
    assert "Budget de réflexion" not in public and "index.html" not in public and "collision" not in public


@pytest.mark.parametrize("status", [400, 422, 429, 503])
def test_extended_request_falls_back_only_on_a_confirmed_rejection(status):
    calls = []

    def respond(req):
        calls.append(json.loads(req.content))
        if len(calls) == 1:
            return httpx.Response(status, json={"error": "Unsupported max_tokens"})
        return httpx.Response(200, json={"choices": [{"message": {"content": HTML}, "finish_reason": "stop"}]})

    llm = FactoryClient("synthetic", transport=httpx.MockTransport(respond))
    rendered = prompt(tokenizer(), [{"role": "user", "content": ASK}], [], True)
    if status in (400, 422):
        result = llm.generate(rendered, 25_000, [], agent_output=True, resume_output=True)
        assert calls[0]["reasoning_effort"] == "none" and "reasoning_effort" not in calls[1]
        assert "navy" in result["text"]
        assert [c["max_tokens"] for c in calls] == [16_384, 8192]
        assert calls[1]["messages"] == calls[0]["messages"]
    else:
        # a busy (429) or unavailable (503) provider generated nothing: the next measured provider answers the same
        # extended request; the limit falls back only on a confirmed rejection
        result = llm.generate(rendered, 25_000, [], agent_output=True)
        assert "navy" in result["text"] and len(calls) == 2
        spec = models.BIRD_35B_FACTORY
        assert [c["model"] for c in calls] == [f"{spec.served}:{p}" for p in spec.providers[:2]]
        assert [c["max_tokens"] for c in calls] == [16_384, 16_384] and calls[1]["messages"] == calls[0]["messages"]
    assert all("_agent_output" not in c for c in calls)


def test_normal_calls_keep_their_limit_and_every_call_respects_remaining_context():
    llm, calls = service([({"content": HTML}, "stop")])
    rendered = prompt(tokenizer(), [{"role": "user", "content": ASK}], [], True)
    llm.generate(rendered, 20_000, [])
    llm.generate(rendered, 195, [], agent_output=True)
    llm.context_limit = 4400
    llm.generate(rendered, 20_000, [], agent_output=True)
    assert [c["max_tokens"] for c in calls[:2]] == [8192, 195]
    assert 0 < calls[2]["max_tokens"] < 4400


def _project(tmp_path, replies, *, thinking=True):
    from unittest.mock import patch

    from birds.harness import runner
    from birds.web import codegit_web
    from tests.test_work_qwen import loop_for

    store = codegit_web.Store(tmp_path / "p", b"x" * 32)
    token, repo = store.new("Loire", {"kind": "zip"})
    repo.commit({"loire.txt": b"Chambord"}, "Import")
    with patch.object(runner, "background_offered", return_value=None):
        loop, msgs, llm = loop_for(store, token, replies, tmp_path, ask="Lis loire.txt et donne-moi le nom.")
    loop.thinking = thinking
    return loop, msgs, llm


@pytest.mark.parametrize("thinking", [True, False])
def test_project_recovery_keeps_saved_work_and_the_next_tool_call(tmp_path, thinking):
    from tests.test_work_qwen import call

    read = call("project_read", path="loire.txt")
    loop, msgs, llm = _project(tmp_path, [("", "length"), read, "</think>Chambord."], thinking=thinking)
    run = loop.run(msgs)
    assert run.stop_reason == "answer" and run.answer == "Chambord."
    assert len(llm.seen) == 3 and [s.tool for s in run.steps] == ["project_read"]
    assert llm.seen[0]["prompt"] != llm.seen[1]["prompt"]
    assert "loire.txt" in llm.seen[1]["prompt"] and "Chambord" in llm.seen[2]["prompt"]


@pytest.mark.parametrize("second", [("", "length"), ("", "stop")])
def test_project_retry_survives_segment_boundary_and_cannot_loop(tmp_path, second):
    now = [0.]

    def slow(prompt):
        now[0] += 190.
        return "", "length"

    loop, msgs, llm = _project(tmp_path, [slow, second, "Ne doit jamais sortir."])
    loop.clock = lambda: now[0]
    run = loop.run(msgs)
    assert run.stop_reason == "continue"
    resumed = loop.run(resume=json.loads(json.dumps(run.state)))
    assert resumed.stop_reason == "empty_output" and "génération" in resumed.answer
    assert resumed.report["generations"] == len(llm.seen) == 2
    assert not resumed.thoughts and not resumed.steps


def test_local_reasoning_at_physical_limit_is_reused_privately(tmp_path):
    from tests.test_canvas_code_cut import _Cut
    from tests.test_code_turns import DRAFT

    llm = _Cut([DRAFT, HTML], cut={0})
    cfg = Config(workspace=tmp_path, agent_first=True, free_code=True, router="regex", allowed_tools=())
    cfg.canvas_kind, cfg.canvas_mode, cfg.canvas_sink = "code", "create", object()
    seen, live = [], []
    hooks = Hooks(on_thought=seen.append, on_think=live.append, on_token=lambda _: None)
    run = Agent(llm, Tok(), cfg, hooks=hooks).run(ASK, lang="fr", reflexion="hirondelle")
    assert run.stop_reason == "answer" and "navy" in run.answer
    assert len(llm.prompts) == 2 and "function loop" in llm.prompts[-1]
    assert "Budget de réflexion" not in llm.prompts[-1] and not run.think_cut
    assert "function loop" not in str([live, seen, run.thoughts, run.messages, run.reflexion])
    assert run.report["reasoning_tokens"] > 0


def test_recovered_page_can_still_continue_its_public_files_without_losing_context(tmp_path):
    from tests.test_code_turns import LOIRE_CSS, LOIRE_HTML

    run, calls = _factory(tmp_path, [({}, "length"), ({"content": LOIRE_HTML}, "length"),
                                     ({"content": LOIRE_CSS}, "stop")])
    assert len(calls) == 3 and run.stop_reason == "answer"
    assert run.answer.count("<!DOCTYPE html>") == 1 and "color: navy" in run.answer
    assert run.reflexion["continued"] == 1 and run.report["completion_tokens"] == 8192 * 2 + 33
    assert "Écris directement" not in str(run.messages)
    assert calls[-1]["messages"][-2]["role"] == "assistant"
    assert calls[-1]["messages"][-2]["content"] == LOIRE_HTML


def test_project_does_not_spend_another_generation_when_its_step_allowance_is_gone(tmp_path):
    loop, msgs, llm = _project(tmp_path, [("", "length"), "Unexpected"])
    loop.policy.max_steps = 1
    run = loop.run(msgs)
    assert run.stop_reason == "empty_output" and "génération" in run.answer
    assert run.report["generations"] == len(llm.seen) == 1


@pytest.mark.parametrize("last", ["Le résultat est 1 800.", None])
def test_empty_outputs_after_steps_still_answer_from_their_results(tmp_path, last):
    # production 17/12/2026: 26 sandbox commands, then the model's outputs came back empty and the turn ended on
    # « La génération s'est interrompue sans réponse exploitable » alone. After steps that ran, the last answer writes
    # from their results; when it comes back empty too, the give-up line names what was done (and the page its chips)
    action = {"index": 0, "type": "function", "id": "calc",
              "function": {"name": "calculate", "arguments": json.dumps({"question": "120*15"})}}
    final = ({"content": last}, "stop") if last else ({}, "length")
    run, calls = _factory(tmp_path, [({"tool_calls": [action]}, "tool_calls"), ({}, "length"), ({}, "length"), final],
                          canvas=False, level="colibri")
    assert [s.tool for s in run.steps] == ["calculate"] and not run.steps[0].error
    assert len(calls) == 4 and len(run.usage) == 4
    assert "génération" not in run.answer and "NEVER_SHOW" not in run.answer
    if last:
        assert run.stop_reason == "answer" and run.salvaged and "1 800" in run.answer
    else:
        assert run.stop_reason == "empty_output" and not run.salvaged
        assert run.answer.startswith("J'ai déjà avancé : 1 outil consulté.") and "Choisissez" in run.answer
