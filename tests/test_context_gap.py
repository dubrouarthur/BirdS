"""Reproduce an overflow at the model HTTP boundary, without calling a real endpoint."""

import copy
import json
import math

import httpx
import pytest

from birds.harness import Agent, Config, guard, models
from birds.harness.agent import MAX_CONTEXT_RETRIES, context_gap, shrink_messages
from birds.harness.extras import ExtraTool
from birds.harness.llm import CompletionsClient, EndpointError
from birds.harness.template import TemplateTokenizer


def test_measured_shortfall_protects_history_steers_and_last_parallel_calls():
    def step(*names):
        return {"role": "assistant", "reasoning_content": "r" * 3000, "content": "",
                "tool_calls": [{"function": {"name": name, "arguments": {"path": "main.py"}}} for name in names]}

    messages = [
        {"role": "system", "content": "Do not change the database."},
        {"role": "user", "content": "N'utilise pas de réseau." * 100},
        {"role": "assistant", "content": "Structure antérieure." * 100},
        {"role": "user", "content": "Vérifie le projet."},
        step("project_read"),
        {"role": "tool", "content": guard.wrap_untrusted("a" * 8000 + "Failure at line 7", "en")},
        step("project_run"),
        {"role": "tool", "content": "recent" * 1000},
        step("project_read", "project_search"),
        {"role": "tool", "content": "last file" * 1000},
        {"role": "tool", "content": "last error" * 1000, "images": ["unchanged"]},
        {"role": "user", "content": "Garde la fonction de tri."},
    ]
    before = copy.deepcopy(messages)
    assert shrink_messages(messages, 3, gap_chars=2000)
    assert messages[:5] == before[:5] and messages[6:] == before[6:]
    result = messages[5]["content"]
    assert result.startswith(guard.UNTRUSTED_NOTE["en"]) and result.endswith("Failure at line 7")
    assert "characters cut" in result and 2000 <= len(before[5]["content"]) - len(result) <= 2010
    assert not shrink_messages(messages[8:], 0, gap_chars=10000)


def test_unsupported_or_missing_counts_use_the_existing_fallback():
    for window, used in ((None, 42), (10_000, None), (0, 10_000), (8192, -1), (8192, 200)):
        assert not context_gap(EndpointError("context_full", "", context=window, input_tokens=used), "x" * 2000, 640)


@pytest.mark.parametrize("permanent", [False, True])
def test_measured_recovery_reuses_tools_and_bounds_repeated_refusals(tmp_path, permanent):
    calls, rejected = [], []
    model = models.BIRD_35B_FAST
    question = "Compare les quatre tableaux des montants disponibles."

    def lookup(args):
        calls.append(args["id"])
        return "Début du tableau " + args["id"] + "\n" + "Montant de la ligne. " * 330 + "Fin du tableau."

    def serve(request):
        body = json.loads(request.content)
        prompt = body["prompt"]
        used = math.ceil(len(prompt) / 3)
        assert question in prompt and "Conserve les unités." in prompt
        if len(calls) == 4:
            # At the final step the prompt alone exceeds the llama.cpp window by 1200 tokens.
            # A broken endpoint keeps rejecting ever shorter requests in the second case.
            window = (used if permanent or not rejected else rejected[0]) - 1200
            if used + body["max_tokens"] > window:
                rejected.append(used)
                return httpx.Response(400, json={"error": {"n_prompt_tokens": used, "n_ctx": window}})
            answer = "Les quatre tableaux sont vérifiés."
        else:
            answer = ("<tool_call>\n<function=check_record>\n<parameter=id>\n"
                      f"item{len(calls)}\n</parameter>\n</function>\n</tool_call>")
        text = "Vérification en cours. " * 36 + "</think>\n\n" + answer
        return httpx.Response(200, json={"choices": [{"text": text, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": used, "completion_tokens": math.ceil(len(text) / 3)}})

    schema = {"type": "function", "function": {"name": "check_record", "description": "Read one table.",
              "parameters": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}}}
    extra = ExtraTool(name="check_record", schema=schema, read_only=True, origin="mcp:Test", run=lookup)
    client = CompletionsClient("https://model.invalid/v1", model.served, stream=False,
                               transport=httpx.MockTransport(serve))
    client.route, client.model_spec = "raw", model
    tok = models.tokenizer_for(TemplateTokenizer(), model, own=models.template_of(model))
    cfg = Config(workspace=tmp_path, router="regex", context_tokens=0, agent_first=True, max_tokens=640,
                 max_result_chars=14000, max_context_chars=60000, allowed_tools=(), audit_file=None)
    agent = Agent(client, tok, cfg, extras=[extra])
    history = [{"role": "user", "content": "Conserve les unités."}, {"role": "assistant", "content": "Entendu."}]
    if permanent:
        with pytest.raises(EndpointError, match="context"):
            agent.run(question, lang="fr", thinking=True, history=history)
        assert len(rejected) == 1 + MAX_CONTEXT_RETRIES
    else:
        run = agent.run(question, lang="fr", thinking=True, history=history)
        assert run.stop_reason == "answer" and len(rejected) == run.shrunk == 1
        results = [m["content"] for m in run.messages if m["role"] == "tool"]
        assert "characters cut" in results[0] and all(len(r) > 6900 for r in results[1:])
    assert calls == ["item0", "item1", "item2", "item3"]
