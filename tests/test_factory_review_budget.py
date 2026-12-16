"""Use the hosted context limit and real-sized PNGs with an offline SSE transport."""
import base64
import io
import json
import random

import httpx
import pytest
from PIL import Image

from birds.harness import models
from birds.harness.factory import FACTORY_VISUAL_REVIEW, FactoryClient
from birds.harness.llm import EndpointError


@pytest.fixture(scope="module")
def messages():
    image = Image.frombytes("RGB", (192, 192), random.Random(7).randbytes(192 * 192 * 3))
    buf = io.BytesIO()
    image.save(buf, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    return [{"role": "system", "content": "Check the page."},
            {"role": "user", "content": [{"type": "text", "text": "Screenshots"},
                                         {"type": "image_url", "image_url": {"url": url}}]}]


def provider(*, reject=False):
    calls = []

    def respond(request):
        body = json.loads(request.content)
        calls.append(body)
        assert "_visual_review" not in body and "_calibrate_chars" not in body
        if reject:
            return httpx.Response(400, text="Maximum context length is 32768 tokens. 32760 input tokens")
        frames = [
            {"choices": [{"delta": {"content": '{"issues":[]}'}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"prompt_tokens": 1300, "completion_tokens": 5}},
        ]
        sse = "".join("data: " + json.dumps(frame) + "\n\n" for frame in frames) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=sse)

    client = FactoryClient("synthetic", transport=httpx.MockTransport(respond))
    client.context_limit = models.BIRD_35B_FACTORY.context_tokens
    client.chars_per_token = 3.25
    return client, calls


@pytest.mark.parametrize("budget", [96, 512])
def test_review_pixels_do_not_clip_output_or_retrain_shared_text_estimate(messages, budget):
    client, calls = provider()
    out = client.chat(messages, budget, extra={"_visual_review": FACTORY_VISUAL_REVIEW})
    assert len(calls) == 1 and calls[0]["max_tokens"] == budget and calls[0]["reasoning_effort"] == "none"
    assert calls[0]["messages"] == messages and len(json.dumps(messages)) > 130_000
    assert (out["prompt_tokens"], out["completion_tokens"], out["finish_reason"]) == (1300, 5, "stop")
    assert client.chars_per_token == 3.25 and out["prompt_chars"] < 100
    client.chat([{"role": "user", "content": "x" * 5200}], 96)
    assert client.chars_per_token == pytest.approx(4, abs=.01)


def test_real_context_rejection_still_applies_without_calibrating_on_pixels(messages):
    client, calls = provider(reject=True)
    with pytest.raises(EndpointError) as failed:
        client.chat(messages, 96, extra={"_visual_review": FACTORY_VISUAL_REVIEW})
    assert failed.value.kind == "context_full"
    assert len(calls) == 1 and client.chars_per_token == 3.25


@pytest.mark.parametrize("extra", [
    {}, {"_visual_review": str(FACTORY_VISUAL_REVIEW)},
    {"_visual_review": FACTORY_VISUAL_REVIEW, "tools": [{"type": "function"}]},
])
def test_only_server_marked_tool_free_reviews_get_the_special_count(messages, extra):
    client, calls = provider()
    client.chat(messages, 96, extra=extra)
    assert calls[0]["max_tokens"] == 64 and "reasoning_effort" not in calls[0]
