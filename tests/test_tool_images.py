"""Pictures inside tool results (birds/harness/toolresult.py, chatroute.openai_messages): a screenshot or a render a
tool made reaches a model with vision as ``image_url`` parts of the tool message, under an image budget; a model
without vision, a saved state and a remote address never get one. Idea from Kimi Code (MIT), docs/THIRD_PARTY.md."""

from __future__ import annotations

import base64
import io

from birds.harness import Config, FakeClient, chatroute, models
from birds.harness import agent as A
from birds.harness.llm import CompletionsClient
from birds.harness.template import TemplateTokenizer
from birds.harness.toolresult import ToolResult, images_of, is_data_image, without_images
from birds.render import prompt as render_prompt


def png(color=(200, 30, 30), size=(8, 8)) -> str:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


RED, GREEN = png(), png((20, 180, 40))
CALL = {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
    "name": "check_page", "arguments": {"widths": [360, 1280]}}}]}  # fmt: skip


def test_a_tool_result_is_text_with_pictures_and_only_data_urls():
    r = ToolResult("Mesuré : rien à signaler.", [RED, "https://evil.example/x.png", "data:text/html;base64,PGI+",
                                                  "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=", GREEN])  # fmt: skip
    assert r == "Mesuré : rien à signaler." and isinstance(r, str) and r.upper().startswith("MESUR")
    assert images_of(r) == [RED, GREEN]  # never an address the server would fetch, never SVG or HTML
    assert images_of("plain") == [] and not is_data_image(None) and is_data_image(RED)
    assert type(str(r)) is str and images_of(str(r)) == []
    # the bytes must be the picture the URL names: an SVG or a text labelled « image/png » is refused, and so is
    # broken base64 or a picture over the decoded size ceiling
    svg = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'><script>x</script></svg>").decode()
    assert not is_data_image("data:image/png;base64," + svg)
    assert not is_data_image(RED.replace("data:image/png", "data:image/jpeg"))
    assert not is_data_image(RED[:-3] + "!!!") and not is_data_image(RED, max_bytes=10)


def test_tool_pictures_become_image_parts_of_the_tool_message():
    msgs = chatroute.openai_messages([{"role": "system", "content": "s"}, {"role": "user", "content": "Vérifie"},
                                      CALL, {"role": "tool", "content": "Captures : 1) 360 px", "images": [RED]}])  # fmt: skip
    tool = msgs[-1]
    assert tool["role"] == "tool" and tool["tool_call_id"] == "call_1"
    assert tool["content"] == [{"type": "text", "text": "Captures : 1) 360 px"},
                               {"type": "image_url", "image_url": {"url": RED}}]  # fmt: skip
    assert msgs[1]["content"] == "Vérifie"  # the user's message is untouched
    # a tool message with no picture keeps its plain-text content (servers without vision see no change)
    plain = chatroute.openai_messages([{"role": "user", "content": "x"}, CALL, {"role": "tool", "content": "ok"}])
    assert plain[-1]["content"] == "ok"


def test_the_image_budget_keeps_the_newest_and_says_what_it_left_out():
    four = [png((i * 40, 0, 0)) for i in range(4)]
    msgs = [{"role": "user", "content": "x"},
            CALL, {"role": "tool", "content": "old", "images": [RED, GREEN]},
            CALL, {"role": "tool", "content": "new", "images": four}]  # fmt: skip
    out = chatroute.openai_messages(msgs)
    new, old = out[4]["content"], out[2]["content"]
    assert [p["image_url"]["url"] for p in new if p["type"] == "image_url"] == four
    assert old == "old" + chatroute.LEFT_OUT  # the older result's pictures left out, and said so
    # the turn's own images come first: with 6 of them, two tool pictures at most
    out = chatroute.openai_messages(msgs, [RED] * 6)
    assert sum(p["type"] == "image_url" for p in out[4]["content"]) == 2
    assert chatroute.LEFT_OUT.strip() in out[4]["content"][0]["text"]
    # a remote address on a tool message never reaches the request
    out = chatroute.openai_messages([CALL, {"role": "tool", "content": "t", "images": ["https://x.test/a.png"]}])
    assert "https://x.test" not in str(out)


def test_a_generation_with_tool_pictures_takes_the_chat_route():
    chat = {"messages": [CALL, {"role": "tool", "content": "t", "images": [RED]}], "images": []}
    assert chatroute.carries_images(chat) and not chatroute.carries_images({"messages": [CALL]})
    llm = CompletionsClient("https://x.test/v1", "m")
    llm.route = "auto"
    assert llm._chat_route(chat) and not llm._chat_route({"messages": [CALL], "images": []})


def test_a_model_without_vision_never_gets_the_pictures():
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "x"}, CALL,
            {"role": "tool", "content": "t", "images": [RED]}]  # fmt: skip
    tok35 = models.tokenizer_for(TemplateTokenizer(), models.BIRD_35B, own=models.template_of(models.BIRD_35B))
    p = render_prompt(tok35, msgs, [], False)
    assert p.chat["messages"][-1]["images"] == [RED]  # the 35B sees
    blind = models.ModelTemplate(TemplateTokenizer(), models.replace(models.BIRD_35B, vision=False))
    p = render_prompt(blind, msgs, [], False)
    assert "images" not in p.chat["messages"][-1] and not chatroute.carries_images(p.chat)
    assert without_images(msgs)[-1] == {"role": "tool", "content": "t"} and msgs[-1]["images"] == [RED]


def test_the_agent_puts_a_tool_s_pictures_on_its_message(tmp_path, monkeypatch):
    from birds.harness import tools

    monkeypatch.setitem(tools.TOOLS, "get_weather", lambda args, ctx: ToolResult("12 °C, pluie", [RED]))
    monkeypatch.setattr(A, "TOOLS", tools.TOOLS, raising=False)
    tok35 = models.tokenizer_for(TemplateTokenizer(), models.BIRD_35B, own=models.template_of(models.BIRD_35B))
    llm = FakeClient(["</think><tool_call>\n<function=get_weather>\n<parameter=place>\nLyon\n</parameter>\n"
                      "</function>\n</tool_call>", "</think>Il fera 12 °C avec de la pluie."])  # fmt: skip
    cfg = Config(workspace=tmp_path, route_tools=False)
    run = A.Agent(llm, tok35, cfg).run("Quel temps à Lyon demain ?", lang="fr")
    assert run.stop_reason == "answer" and run.steps[0].tool == "get_weather"
    assert run.steps[0].info.get("images") == 1
    second = run.messages
    tool = next(m for m in second if m["role"] == "tool")
    assert tool["images"] == [RED] and "12 °C" in tool["content"]
    body = chatroute.openai_messages(second)
    assert any(isinstance(m["content"], list) and m["content"][-1]["image_url"]["url"] == RED
               for m in body if m["role"] == "tool")  # fmt: skip
