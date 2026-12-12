"""A model started with a short context (a small card: 4 096 tokens) refuses an answer longer than it can hold.
Production report: « Le serveur du modèle a rejeté la demande. Vérifiez le nom du modèle » with Albatros on Bird
local. The client reads the real context from the refusal, asks again for what fits, and remembers it."""

import json

import httpx
import pytest

from birds.harness import llm

VLLM_400 = (
    '{"error":{"message":"\'max_tokens\' or \'max_completion_tokens\' is too large: 16000. This model\'s maximum '
    'context length is 4096 tokens and your request has 1200 input tokens (16000 > 4096 - 1200).","code":400}}'
)


def test_context_numbers_reads_vllm_and_openai_wordings():
    assert llm.context_numbers(VLLM_400) == (4096, 1200)
    assert llm.context_numbers("This model's maximum context length is 8192 tokens. However, you requested 9000 "
                               "tokens (2000 in the messages, 7000 in the completion).") == (8192, 2000)  # fmt: skip
    assert llm.context_numbers("model `x` does not exist") == (None, None)


def test_a_too_long_answer_is_asked_again_shorter_and_the_limit_is_remembered():
    sent = []

    def handler(request):
        body = json.loads(request.content)
        sent.append(body["max_tokens"])
        if body["max_tokens"] > 4096 - 1200 - 32:
            return httpx.Response(400, text=VLLM_400)
        return httpx.Response(200, json={"choices": [{"text": "Bonjour."}], "usage": {"prompt_tokens": 1200, "completion_tokens": 2}})

    c = llm.CompletionsClient("http://127.0.0.1:8000/v1", "bird", transport=httpx.MockTransport(handler), stream=False)
    out = c.generate("x" * 3600, 16000, ["<|im_end|>"])
    assert out["text"] == "Bonjour." and sent == [16000, 4096 - 1200 - 32]
    assert c.context_limit == 4096
    sent.clear()
    c.generate("x" * 3600, 16000, ["<|im_end|>"])  # learnt: no refused request any more
    assert len(sent) == 1 and sent[0] <= 4096 - 1200 - 32


def test_a_conversation_that_fills_the_context_says_so_never_wrong_model_name():
    def handler(request):
        return httpx.Response(400, text=VLLM_400.replace("1200 input tokens", "4090 input tokens"))

    c = llm.CompletionsClient("http://127.0.0.1:8000/v1", "bird", transport=httpx.MockTransport(handler), stream=False)
    with pytest.raises(llm.EndpointError) as e:
        c.generate("x", 2000, ["<|im_end|>"])
    assert e.value.kind == "context_full" and e.value.context == 4096


LLAMA_CPP_400 = (
    '{"error":{"code":400,"message":"request (9001 tokens) exceeds the available context size (8192 tokens), try '
    'increasing it","type":"exceed_context_size_error","n_prompt_tokens":9001,"n_ctx":8192}}'
)  # llama-server b12400, measured: a prompt longer than -c 8192


def test_llama_cpp_refusal_is_read_and_a_full_conversation_says_so():
    """Bird on a Mac or a PC without NVIDIA runs on llama.cpp with 8 192 tokens: its own wording is understood, so
    the harness says « the conversation fills the context » instead of « the endpoint rejected the request »."""
    assert llm.context_numbers(LLAMA_CPP_400) == (8192, 9001)
    assert llm.context_numbers('{"n_prompt_tokens": 300, "n_ctx": 4096}') == (4096, 300)

    def handler(request):
        return httpx.Response(400, text=LLAMA_CPP_400)

    c = llm.CompletionsClient("http://127.0.0.1:8080/v1", "Bird-S-4B", transport=httpx.MockTransport(handler), stream=False)
    with pytest.raises(llm.EndpointError) as e:
        c.generate("x", 2000, ["<|im_end|>"])
    assert e.value.kind == "context_full" and e.value.context == 8192 and e.value.input_tokens == 9001


def test_a_context_estimate_never_expands_a_short_output_or_the_configured_cap():
    sent = []

    def serve(request):
        sent.append(json.loads(request.content)["max_tokens"])
        if len(sent) == 2:
            return httpx.Response(400, text=VLLM_400)
        return httpx.Response(200, json={"choices": [{"text": "OK"}]})

    c = llm.CompletionsClient("http://127.0.0.1:8000/v1", "bird", transport=httpx.MockTransport(serve), stream=False)
    c.context_limit = 2048
    c.generate("x", 8, ["<|im_end|>"])
    c.generate("x", 16000, ["<|im_end|>"])
    assert sent == [8, 2016, 2048 - 1200 - 32]
    assert c.context_limit == 2048
