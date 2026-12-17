"""Exercise the actual chat serialization without touching a provider."""
import json
from types import SimpleNamespace

import httpx
import pytest

from birds.harness import models
from birds.harness.factory import FACTORY_VISUAL_REVIEW, ExplicitClient, FactoryClient
from birds.harness.llm import EndpointError

PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAGUlEQVR4nGNkYPjPQApgIkn1"
       "qIZRDUNKAwA+MAEfWiW9ygAAAABJRU5ErkJggg==")
MESSAGES = [{"role": "system", "content": "Check the screenshot."},
            {"role": "user", "content": [{"type": "text", "text": "Mobile"},
                                         {"type": "image_url", "image_url": {"url": PNG}}]}]
REVIEW = {"_visual_review": FACTORY_VISUAL_REVIEW}


def provider(*, partner=False, first_status=200):
    calls = []

    def respond(request):
        body = json.loads(request.content)
        assert "_visual_review" not in body
        calls.append(body)
        if len(calls) == 1 and first_status != 200:
            return httpx.Response(first_status, text="Rejected")
        return httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 123, "completion_tokens": 4},
        })

    transport = httpx.MockTransport(respond)
    if partner:
        return ExplicitClient(models.QWEN_VL.key, "synthetic", transport=transport), calls
    return FactoryClient("synthetic", transport=transport), calls


def test_review_changes_only_effort_without_an_extra_request_or_lost_usage():
    client, calls = provider()
    out = client.chat(MESSAGES, 96, extra=REVIEW)
    assert len(calls) == 1 and calls[0]["reasoning_effort"] == "none"
    assert (out["text"], out["prompt_tokens"], out["completion_tokens"]) == ("OK", 123, 4)
    assert calls[0]["max_tokens"] == 96 and calls[0]["messages"] == MESSAGES
    assert calls[0]["model"] == f"{models.BIRD_35B_FACTORY.served}:{models.BIRD_35B_FACTORY.providers[0]}"
    client.chat(MESSAGES, 96)
    assert calls[0] == {**calls[1], "reasoning_effort": "none"}


def test_review_cache_key_is_stable_and_distinct_from_ordinary_chat():
    from birds.harness.answer_cache import canonical

    args = ("chat", models.BIRD_35B_FACTORY.served, "host", "revision")
    key = canonical(*args, {"messages": MESSAGES, "extra": REVIEW})
    assert key != canonical(*args, {"messages": MESSAGES})
    assert json.loads(key)["extra"] == REVIEW
    assert json.loads(key)["extra"]["_visual_review"] is not FACTORY_VISUAL_REVIEW


@pytest.mark.parametrize("forgery", [True, str(FACTORY_VISUAL_REVIEW), {"enabled": True}, object()])
def test_external_parameters_cannot_enable_review(forgery):
    client, calls = provider()
    client.chat(MESSAGES, 96, extra={"_visual_review": forgery, "reasoning_effort": "none"})
    assert "reasoning_effort" not in calls[0]


def test_text_tools_and_main_generations_keep_the_default():
    client, calls = provider()
    client.chat([{"role": "user", "content": "Question"}], 96, extra=REVIEW)
    client.chat(MESSAGES, 96, extra={**REVIEW, "tools": [{"type": "function"}]})
    client.chat(MESSAGES, 96, extra={**REVIEW, "tool_choice": "auto"})
    client.chat([*MESSAGES, {"role": "tool", "content": "Result"}], 96, extra=REVIEW)
    prompt = SimpleNamespace(chat={"messages": [{"role": "user", "content": "Photo"}], "images": [PNG]})
    client.generate(prompt, 96, [], extra=REVIEW)
    assert len(calls) == 5 and "image_url" in str(calls[-1]["messages"])
    assert all("reasoning_effort" not in call for call in calls)


def test_partner_media_validation_and_effort_are_unchanged():
    client, calls = provider(partner=True)
    client.chat(MESSAGES, 96, extra=REVIEW)
    client.chat(MESSAGES, 96)
    assert calls[0] == calls[1] and "reasoning_effort" not in calls[0]
    assert calls[0]["model"] == models.QWEN_VL.served


@pytest.mark.parametrize("status", [500, 502, 504])
def test_review_does_not_repeat_an_ambiguous_paid_call(status):
    client, calls = provider(first_status=status)
    with pytest.raises(EndpointError):
        client.chat(MESSAGES, 96, extra=REVIEW)
    assert len(calls) == 1


def test_explicit_rejection_retries_without_the_optional_effort():
    client, calls = provider(first_status=422)
    client.chat(MESSAGES, 512, extra={**REVIEW, "response_format": {"type": "json_object"}})
    assert len(calls) == 2 and calls[0]["reasoning_effort"] == "none"
    assert calls[0]["response_format"] == {"type": "json_object"}
    assert "reasoning_effort" not in calls[1] and "response_format" not in calls[1]
