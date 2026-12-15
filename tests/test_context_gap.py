"""Reproduce an overflow at the model HTTP boundary, without calling a real endpoint."""

import copy
import json
import math

import httpx
import pytest

from birds.harness import Agent, Config, guard, models
from birds.harness import history as H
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


def _agent(tmp_path, lookup, serve):
    model = models.BIRD_35B_FAST
    schema = {"type": "function", "function": {"name": "check_record", "description": "Read one table.",
              "parameters": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}}}
    extra = ExtraTool(name="check_record", schema=schema, read_only=True, origin="mcp:Test", run=lookup)
    client = CompletionsClient("https://model.invalid/v1", model.served, stream=False,
                               transport=httpx.MockTransport(serve))
    client.route, client.model_spec = "raw", model
    tok = models.tokenizer_for(TemplateTokenizer(), model, own=models.template_of(model))
    cfg = Config(workspace=tmp_path, router="regex", context_tokens=0, agent_first=True, max_tokens=640,
                 max_result_chars=14000, max_context_chars=60000, allowed_tools=(), audit_file=None)
    return Agent(client, tok, cfg, extras=[extra])


@pytest.mark.parametrize("permanent", [False, True])
def test_measured_recovery_reuses_tools_and_bounds_repeated_refusals(tmp_path, permanent):
    calls, rejected = [], []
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

    agent = _agent(tmp_path, lookup, serve)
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


@pytest.mark.parametrize("after_lookup", [False, True])
def test_measured_shortfall_resumes_before_a_second_tool_batch(tmp_path, after_lookup):
    """The first request, or its very first read, overflows: there are no old tool results to shorten."""
    brief = "Projet Atlas. Conserve les unités. N'utilise pas le réseau."
    correction = "Finalement, le graphique doit porter sur le T3 seulement."
    resume = "Reprends la vérification des tableaux du dernier fichier."
    previous = "Dernière version Atlas. " + "Synthèse. " * 100 + "Bilan-v18.xlsx"
    memo = H.memo("fr", [], [], ["Bilan-v17.xlsx"], None, todo=["Vérifier la légende du graphique"])
    history = [
        {"role": "user", "content": brief},
        {"role": "assistant", "content": "Liste des lignes. " + "Détail de ligne. " * 570 + "\n\n" + memo},
        {"role": "user", "content": correction},
        {"role": "assistant", "content": previous + "\n\n" + H.INTERRUPTED["fr"]},
    ]
    original = copy.deepcopy(history)
    calls, refused = [], []
    prompts = []

    def lookup(args):
        calls.append(args["id"])
        return "Résultat actuel. " * 100 + "Verdict 18."

    def serve(request):
        body = json.loads(request.content)
        prompt = body["prompt"]
        prompts.append(prompt)
        for value in (brief, correction, memo, previous, H.INTERRUPTED["fr"], resume):
            assert value in prompt
        used = math.ceil(len(prompt) / 3)
        if after_lookup and not calls:
            answer = ("<tool_call>\n<function=check_record>\n<parameter=id>\n"
                      "Atlas\n</parameter>\n</function>\n</tool_call>")
        else:
            if after_lookup:
                assert "Résultat actuel. " * 100 + "Verdict 18." in prompt
            window = (refused[0] if refused else used) - 800
            if used + body["max_tokens"] > window:
                refused.append(used)
                return httpx.Response(400, json={"error": {"n_prompt_tokens": used, "n_ctx": window}})
            answer = "Les tableaux de la dernière version sont cohérents."
        return httpx.Response(200, json={"choices": [{"text": answer, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": used, "completion_tokens": len(answer) // 3}})

    run = _agent(tmp_path, lookup, serve).run(resume, lang="fr", history=history)
    assert run.stop_reason == "answer" and run.shrunk == len(refused) == 1
    assert calls == (["Atlas"] if after_lookup else [])
    assert len(prompts) == len(calls) + 2 and len(prompts[-1]) < len(prompts[-2])
    assert history == original


@pytest.mark.parametrize("gap", [0, 20000])
def test_context_fallback_elides_only_prose_never_cuts_a_memo_in_half_or_retries_it(gap):
    files = [f"rapport_atlas_comptabilite_agence_nord_v{i}.xlsx" for i in range(1, 7)]
    memo = H.memo("en", [], [], files, None, todo=["Check totals and update the chart."])
    memo += "\n[canvas deck v1 « Atlas »: b1 " + "Charts. " * 40 + "]"
    prior = [
        {"role": "user", "content": "Keep dollars."},
        {"role": "assistant", "content": "Details. " * 400, "memo": memo, "interrupted": True},
        {"role": "user", "content": "Check the chart."},
        {"role": "assistant", "content": "Started."},
    ]
    history, _, _ = H.window(prior, 6000, lang="en")
    original = copy.deepcopy(history)
    messages = [*history, {"role": "user", "content": "Continue."}]
    assert shrink_messages(messages, len(history), gap_chars=gap)
    result = messages[1]["content"]
    assert len(result) < len(history[1]["content"]) and result.startswith("Details.")
    assert result.endswith(H._memo_text(memo) + "\n\n" + H.INTERRUPTED["en"])
    assert history == original and messages[2:4] == history[2:4]
    assert not shrink_messages(messages, len(history), gap_chars=gap)


def test_measured_gap_protects_all_parts_of_the_previous_answer():
    messages = [
        {"role": "user", "content": "Quel classeur est le bon ?"},
        {"role": "assistant", "content": "Le bilan final est Atlas-v18.xlsx. " * 40},
        {"role": "assistant", "content": "Il reste à vérifier la légende."},
        {"role": "user", "content": "Continue."},
    ]
    before = copy.deepcopy(messages)
    assert not shrink_messages(messages, 3, gap_chars=300)
    assert messages == before
