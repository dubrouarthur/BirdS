"""Images inside tool results (birds/harness/chatroute.py): the exact shape sent on the chat route (the one checked
live on Bird 35B Fast: [text part, image_url parts]), the data URLs that pass and those that never do, the « auto »
route taking the chat route for ANY message that carries pixels, and the raw route staying text-only."""

from __future__ import annotations

import base64
import io

from birds.harness import chatroute
from tests.test_bird35b import TOOLS, TURN, _client, _png, _Server, _tok35, render_prompt


def _jpeg() -> str:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 200, 10)).save(buf, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _webp() -> str:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 10, 200)).save(buf, "WEBP")
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


SHOT = [*TURN[:3], {"role": "tool", "content": "Capture de la page :", "images": [_png()]}]


def test_a_tool_result_with_images_goes_out_as_text_then_image_parts():
    msgs = chatroute.openai_messages(SHOT)
    tool = msgs[-1]
    assert tool["role"] == "tool" and tool["tool_call_id"] == msgs[2]["tool_calls"][0]["id"]
    assert tool["content"] == [{"type": "text", "text": "Capture de la page :"},
                               {"type": "image_url", "image_url": {"url": _png()}}]  # fmt: skip
    # the turn's own images still go with the last user message only, never into the tool result
    both = chatroute.openai_messages(SHOT, [_jpeg()])
    assert both[1]["content"][0] == {"type": "image_url", "image_url": {"url": _jpeg()}}
    assert both[-1]["content"][1]["image_url"]["url"] == _png()
    # a tool result without images is the plain string it always was
    assert chatroute.openai_messages(TURN)[3]["content"] == "12 °C, pluie"


def test_only_png_jpeg_webp_data_urls_in_base64_and_capped_pass():
    good = [_png(), _jpeg(), _webp()]
    assert [chatroute.safe_image(u) for u in good] == good
    svg = "data:image/svg+xml;base64," + base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'/>").decode()
    gif = "data:image/gif;base64," + base64.b64encode(b"GIF89a....").decode()
    liar = "data:image/png;base64," + base64.b64encode(b"<script>alert(1)</script>").decode()  # not a PNG
    for bad in ("https://example.org/x.png", "http://127.0.0.1/x.png", svg, gif, liar, "data:image/png,rawbytes",
                "data:image/png;base64,@@@@", "data:image/png;base64,", _png() + " ", None, 42, ["x"]):  # fmt: skip
        assert chatroute.safe_image(bad) is None, bad
    assert chatroute.safe_image(_png(), max_bytes=10) is None  # over the size cap
    msgs = chatroute.openai_messages([*SHOT[:3], {"role": "tool", "content": "x",
                                                  "images": ["https://evil.example/p.png", svg, _png(), *[_png()] * 9]}])  # fmt: skip
    parts = msgs[-1]["content"]
    assert [p["type"] for p in parts] == ["text"] + ["image_url"] * chatroute.MAX_TOOL_IMAGES
    assert all(p["image_url"]["url"] == _png() for p in parts[1:])
    only_bad = chatroute.openai_messages([*SHOT[:3], {"role": "tool", "content": "x", "images": [svg, "nope"]}])
    assert only_bad[-1]["content"] == "x"  # nothing valid: the text alone
    assert chatroute.safe_images("not a list") == []


def test_auto_takes_the_chat_route_when_any_message_carries_images():
    assert chatroute.carries_images({"messages": SHOT}) and chatroute.carries_images({"images": ["x"], "messages": []})
    assert not chatroute.carries_images({"messages": TURN})
    assert not chatroute.carries_images({"messages": [*TURN, {"role": "tool", "content": "x", "images": ["bad"]}]})
    server = _Server("vllm_thinking_tool_call.sse")
    prompt = render_prompt(_tok35(), SHOT, TOOLS, False)  # no turn image: only the tool result's screenshot
    _client(server).generate(prompt, 64, ["<|im_end|>"])
    path, body = server.bodies[0]
    assert path == "/v1/chat/completions"
    assert body["messages"][-1]["content"][1] == {"type": "image_url", "image_url": {"url": _png()}}


def test_the_raw_route_stays_text_only():
    server = _Server("vllm_thinking_tool_call.sse")
    prompt = render_prompt(_tok35(), SHOT, TOOLS, False)
    out = _client(server, route="raw").generate(prompt, 64, ["<|im_end|>"])
    path, body = server.bodies[0]
    assert path == "/v1/completions" and out["text"] == "Réponse brute."
    assert "Capture de la page :" in body["prompt"] and "base64" not in body["prompt"]
    assert _png().split(",", 1)[1][:24] not in body["prompt"]
