"""Bird 35B as a first-class model (docs/MODELS.md): its own chat template, its identity in every prompt, the chat
route (OpenAI tools API) read back from recorded server transcripts, its vision, and Bird local serving it. Bird S 4B
must stay byte-identical."""

from __future__ import annotations

import base64
import hashlib
import io
import json
from pathlib import Path

import httpx
import pytest

from birds.harness import chatroute, models, vision
from birds.harness.llm import CompletionsClient, EndpointError, FakeClient
from birds.harness.template import TEMPLATE_PATH, TemplateTokenizer
from birds.parse import parse_output
from birds.render import prompt as render_prompt
from birds.sources.identity import DEFAULT_SYSTEM

DATA = Path(__file__).parent / "data" / "chat_route"
TOOLS = [{"type": "function", "function": {"name": "get_weather", "description": "Weather of a place.",
                                           "parameters": {"type": "object", "properties": {
                                               "place": {"type": "string"}, "days": {"type": "integer"}}}}}]  # fmt: skip
TURN = [
    {"role": "system", "content": DEFAULT_SYSTEM["fr"]},
    {"role": "user", "content": "Quel temps demain à Lyon ?"},
    {"role": "assistant", "content": "", "reasoning_content": "Je cherche.",
     "tool_calls": [{"type": "function", "function": {"name": "get_weather", "arguments": {"place": "Lyon", "days": 2}}}]},
    {"role": "tool", "content": "12 °C, pluie"},
]  # fmt: skip


def _tok35(level=None):
    tok = models.tokenizer_for(TemplateTokenizer(), models.BIRD_35B, own=models.template_of(models.BIRD_35B))
    return tok.with_level(level) if level else tok


def _png(w=40, h=30, color=(200, 30, 30)) -> str:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ---------------------------------------------------------------- the template


def test_vendored_template_is_the_trained_one():
    """The file is the model repository's tokenizer-compat chat template, unchanged (sha256 of the trained copy)."""
    src = Path(models.__file__).with_name("chat_template_35b.jinja").read_bytes()
    assert hashlib.sha256(src).hexdigest() == "33d8fe1cbc49b3320af4afe54b00b9cb14dbf26745e2284fa601bbf46eb958e0"


def test_35b_prompt_shape_tools_calls_results_and_identity():
    p = render_prompt(_tok35("faucon"), TURN, TOOLS, True)
    assert p.startswith("<|im_start|>system\nReasoning effort is set to high.\n\n# Tools")
    assert '"name": "get_weather"' in p
    # Bird's own system message, then the identity of the model that answers
    assert "<|im_start|>system\nTu es Bird" in p and "Ton modèle est Bird 35B : 35 milliards de paramètres" in p
    # the call in the trained format (arguments a mapping), the result in a « tool » turn
    assert "<think>Je cherche.</think><tool_call>\n<function=get_weather>\n<parameter=place>\nLyon\n</parameter>" in p
    assert "<|im_start|>tool\n12 °C, pluie\n<|im_end|>" in p
    assert p.endswith("<|im_start|>assistant\n<think>")
    off = render_prompt(_tok35(), TURN[:2], TOOLS, False)
    assert off.startswith("<|im_start|>system\nReasoning effort is set to off.") and off.endswith("<think></think>")
    assert render_prompt(_tok35("albatros"), TURN[:2], [], True).startswith(
        "<|im_start|>system\nReasoning effort is set to xhigh.")


def test_identity_once_and_in_english_for_an_english_system():
    tok = _tok35()
    en = render_prompt(tok, [{"role": "system", "content": DEFAULT_SYSTEM["en"]}, {"role": "user", "content": "Who are you?"}], [], False)
    assert "Your model is Bird 35B: 35 billion parameters, designed in France" in en and "Ton modèle" not in en
    again = models.with_identity(models.with_identity(TURN, models.BIRD_35B), models.BIRD_35B)
    assert json.dumps(again, ensure_ascii=False).count("Ton modèle est Bird 35B") == 1
    bare = render_prompt(tok, [{"role": "user", "content": "Qui es-tu ?"}], [], False)
    assert "Ton modèle est Bird 35B" in bare  # no system message at all: one is added


def test_4b_prompts_unchanged():
    four = TemplateTokenizer()
    assert models.tokenizer_for(four, models.BIRD_S_4B) is four
    p = render_prompt(four, TURN, TOOLS, True)
    assert TEMPLATE_PATH.name == "chat_template.jinja" and "Reasoning effort" not in p and "Bird 35B" not in p
    assert models.close_reasoning(four, "Je pense.") == "Je pense.\n</think>\n\n"
    assert models.close_reasoning(four, "") == "</think>\n\n"


def test_35b_closes_its_reasoning_in_its_own_shape():
    assert models.close_reasoning(_tok35(), " Je pense. ") == "Je pense.</think>"
    assert models.close_reasoning(_tok35(), "") == "</think>"


def test_after_a_fallback_prompts_are_the_4b_ones():
    """A turn that moved to Bird S 4B renders with the 4B template: no effort line, no 35B identity, no images."""

    class Down(FakeClient):
        def generate(self, *a, **kw):
            raise EndpointError("unreachable", "down")

    big, four = Down([]), FakeClient(["ok"])
    big.model_spec = models.BIRD_35B
    turn = models.TurnClient(big, four, "bird-35b", "bird-s-4b")
    tok = _tok35().with_images([_png()]).bound(turn)
    assert "Reasoning effort" in render_prompt(tok, TURN[:2], [], False)
    turn.generate("x", 5, [])
    p = render_prompt(tok, TURN[:2], [], False)
    assert p == render_prompt(TemplateTokenizer(), TURN[:2], [], False) and getattr(p, "chat", None) is None
    assert models.close_reasoning(tok, "a") == "a\n</think>\n\n"


# ---------------------------------------------------------------- the chat route, from recorded transcripts


def _replay(name: str, thinking: bool) -> str:
    conv = chatroute.ChatDeltas(thinking)
    raw = (DATA / name).read_text(encoding="utf-8")
    out = ""
    if name.endswith(".json"):
        out += conv.feed(json.loads(raw))
    else:
        for line in raw.splitlines():
            if line.startswith("data:") and line[5:].strip() != "[DONE]":
                out += conv.feed(json.loads(line[5:]))
    return out + conv.flush()


def test_vllm_reasoning_and_streamed_tool_call():
    text = _replay("vllm_thinking_tool_call.sse", thinking=True)
    got = parse_output(text)
    assert got["reasoning"] == "La personne veut la météo de Lyon pour demain : j'appelle l'outil."
    assert got["content"] == ""
    assert got["tool_calls"] == [{"name": "get_weather", "arguments": {"place": "Lyon", "days": 2}}]


def test_llamacpp_reasoning_content_then_answer():
    got = parse_output(_replay("llamacpp_answer_reasoning_content.sse", thinking=True))
    assert got["reasoning"] == "Le total TTC est en bas à droite : 1 248,60 €."
    assert got["content"] == "Le total de la facture est de **1 248,60 € TTC**." and got["tool_calls"] == []


def test_server_without_parsers_leaves_the_raw_text():
    got = parse_output(_replay("no_parser_raw_content.sse", thinking=True))
    assert got["reasoning"] == "Je compare les deux barres."
    assert got["content"].startswith("Les ventes de mars dépassent")
    assert got["tool_calls"] == [{"name": "make_chart", "arguments": {"title": "Ventes"}}]


def test_tgi_whole_message_with_dict_arguments():
    got = parse_output(_replay("tgi_message_tool_call.json", thinking=False))
    assert got["tool_calls"] == [{"name": "read_file", "arguments": {"path": "facture.pdf", "pages": [1, 2]}}]


def test_empty_reasoning_split_off_is_still_an_answer():
    conv = chatroute.ChatDeltas(True)
    text = conv.feed({"choices": [{"delta": {"content": "Bonjour."}}]})
    assert text == ""  # held: is it reasoning left in the content, or an answer with no reasoning?
    text += conv.feed({"choices": [{"delta": {}, "finish_reason": "stop"}]}) + conv.flush()
    assert parse_output(text) == {"reasoning": "", "content": "Bonjour.", "tool_calls": []}


def test_cut_reasoning_stays_open_for_the_budget_forcing():
    conv = chatroute.ChatDeltas(True)
    text = conv.feed({"choices": [{"delta": {"reasoning_content": "Je calcule"}, "finish_reason": "length"}]})
    assert text + conv.flush() == "Je calcule"  # no « </think> »: the harness closes it itself


def test_openai_messages_ids_arguments_and_images():
    msgs = chatroute.openai_messages([*TURN, {"role": "tool", "content": "note du harnais"},
                                      {"role": "user", "content": "Et cette photo ?"}], ["data:image/png;base64,AA=="])
    call = msgs[2]["tool_calls"][0]
    assert call["id"] == "call_1" and json.loads(call["function"]["arguments"]) == {"place": "Lyon", "days": 2}
    assert msgs[3] == {"role": "tool", "tool_call_id": "call_1", "content": "12 °C, pluie"}
    assert msgs[4]["tool_call_id"] == "note_1"
    assert msgs[1]["content"] == "Quel temps demain à Lyon ?"  # images go with the LAST user message only
    assert msgs[-1]["content"][0] == {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}
    assert msgs[-1]["content"][-1] == {"type": "text", "text": "Et cette photo ?"}


class _Server:
    """A recorded server: answers /chat/completions with a transcript, or refuses it; /completions with text."""

    def __init__(self, chat=None, chat_status=200):
        self.chat, self.chat_status, self.bodies = chat, chat_status, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append((request.url.path, body))
        if request.url.path.endswith("/chat/completions"):
            if self.chat_status != 200:
                return httpx.Response(self.chat_status, json={"object": "error", "message":
                                      '"auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set'})  # fmt: skip
            return httpx.Response(200, text=(DATA / self.chat).read_text(encoding="utf-8"),
                                  headers={"content-type": "text/event-stream"})
        sse = 'data: {"choices":[{"text":"Réponse brute.","finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})


def _client(server, route="auto"):
    c = CompletionsClient("https://model.example.org/v1", "bird-35b", transport=httpx.MockTransport(server))
    c.model_spec, c.route = models.BIRD_35B, route
    return c


def test_images_take_the_chat_route_with_tools_and_kwargs():
    server = _Server("vllm_thinking_tool_call.sse")
    tok = _tok35("faucon").with_images([_png()])
    prompt = render_prompt(tok, TURN[:2], TOOLS, True)
    out = _client(server).generate(prompt, 512, ["<|im_end|>"], extra={"temperature": 1.0, "top_p": 0.95})
    path, body = server.bodies[0]
    assert path == "/v1/chat/completions" and body["tools"] == TOOLS and body["tool_choice"] == "auto"
    assert body["chat_template_kwargs"] == {"enable_thinking": True, "reasoning_effort": "high", "preserve_thinking": True}
    assert body["messages"][-1]["content"][0]["type"] == "image_url" and body["temperature"] == 1.0
    assert "Ton modèle est Bird 35B" in body["messages"][0]["content"]
    assert out["finish_reason"] == "stop" and out["prompt_tokens"] == 2412
    assert parse_output(out["text"])["tool_calls"][0]["name"] == "get_weather"


def test_no_image_stays_on_the_raw_route_in_auto():
    server = _Server("vllm_thinking_tool_call.sse")
    out = _client(server).generate(render_prompt(_tok35(), TURN[:2], TOOLS, False), 64, ["<|im_end|>"])
    assert [p for p, _ in server.bodies] == ["/v1/completions"] and out["text"] == "Réponse brute."
    assert server.bodies[0][1]["prompt"].startswith("<|im_start|>system\nReasoning effort is set to off.")


def test_refused_chat_route_falls_back_to_raw_and_remembers():
    server = _Server(chat_status=400)
    c = _client(server, route="chat")
    prompt = render_prompt(_tok35(), TURN[:2], TOOLS, False)
    out = c.generate(prompt, 64, ["<|im_end|>"])
    assert out["text"] == "Réponse brute." and c.chat_ok is False and c.chat_fallback == "bad_request"
    c.generate(prompt, 64, ["<|im_end|>"])
    assert [p for p, _ in server.bodies].count("/v1/chat/completions") == 2  # once, plus its conservative retry
    assert [p for p, _ in server.bodies][-1] == "/v1/completions"


def test_a_plain_str_prompt_never_takes_the_chat_route():
    server = _Server("vllm_thinking_tool_call.sse")
    p = render_prompt(_tok35().with_images([_png()]), TURN[:2], TOOLS, True)
    _client(server, route="chat").generate(p + "déjà écrit", 64, ["<|im_end|>"])  # a continuation: raw only
    assert [x for x, _ in server.bodies] == ["/v1/completions"]


# ---------------------------------------------------------------- vision


def test_vision_limits_count_side_bytes_and_remote_urls():
    big = _png(3000, 1000)
    urls, left = vision.prepare([{"url": big}, {"url": _png()}, {"url": "https://example.org/x.png"},
                                 {"url": "data:image/png;base64,bm90IGFuIGltYWdl"}],
                                {"count": 8, "side": 1568, "bytes": 5_000_000})  # fmt: skip
    assert len(urls) == 2 and left == 2  # a remote URL is never sent (the server would fetch it), junk neither
    from PIL import Image

    img = Image.open(io.BytesIO(base64.b64decode(urls[0].split(",", 1)[1])))
    assert max(img.size) == 1568
    assert urls[1] == _png()  # small enough: sent as it came
    assert vision.prepare([{"url": _png()}] * 5, {"count": 3, "side": 100, "bytes": 10**6}) == ([_png()] * 3, 2)
    assert vision.prepare([{"url": big}], {"count": 1, "side": 3000, "bytes": 2000})[0] == []


def test_4b_never_gets_images_in_its_generations():
    assert not models.BIRD_S_4B.vision and models.BIRD_S_4B.route == "raw"
    tok = models.ModelTemplate(TemplateTokenizer(), models.BIRD_S_4B).with_images([_png()])
    assert tok.images == []


# ---------------------------------------------------------------- registry, capabilities, Bird local


def test_capabilities_for_the_selector():
    four, big = models.capabilities(models.BIRD_S_4B), models.capabilities(models.BIRD_35B)
    assert four["images"] == "read" and big["images"] == "native"
    # the 35B's context is the one its engine serves: unsaid, none shown (never its trained 1 M window)
    assert four["context_tokens"] == 8192 and big["context_tokens"] is None
    assert models.capabilities(models.BIRD_35B_FAST)["context_tokens"] is None
    assert models.capabilities(models.BIRD_35B_FAST, context=32768)["context_tokens"] == 32768
    assert big["effort"] and not four["effort"] and big["local_memory_gb"] == 48 and four["local_memory_gb"] is None
    assert models.capabilities(models.BIRD_35B, context=131072)["context_tokens"] == 131072


def test_endpoint_route_and_context_from_env():
    env = {"BIRD_MODEL_35B_BASE_URL": "https://b.example.org", "BIRD_MODEL_35B_ROUTE": "chat",
           "BIRD_MODEL_35B_CONTEXT": "131072"}  # fmt: skip
    ep = models.endpoint(models.BIRD_35B, env)
    assert (ep.route, ep.context) == ("chat", 131072)
    ep = models.endpoint(models.BIRD_35B, {"BIRD_MODEL_35B_BASE_URL": "x", "BIRD_MODEL_35B_ROUTE": "nope"})
    assert (ep.route, ep.context) == ("auto", None)


def test_bird_local_serving_the_35b():
    from birds.web.server import build_server_backend
    from birds.web.settings import Settings

    s = Settings.from_env({"BIRD_BASE_URL": "http://127.0.0.1:8080/v1", "BIRD_SERVED_MODEL": "bird-35b"})
    assert s.served_model == "bird-35b"
    b = build_server_backend(s)
    assert b.model_key == "bird-35b" and b.history_tokens == models.BIRD_35B.history_tokens
    assert isinstance(b.tok, models.ModelTemplate) and b.config["router"] == "model"
    assert getattr(b.llm, "route", None) == "auto"
    from birds.web import models_web

    h = models_web.Hosted(b, {}, local=True, served="bird-35b")
    rows = {r["id"]: r for r in h.public()}
    assert rows["bird-35b"]["available"] and rows["bird-35b"]["default"]
    assert rows["bird-s-4b"]["reason"] == "not_installed" and not rows["bird-s-4b"]["available"]
    assert h.choose("bird-35b") == ("bird-35b", None) and h.for_turn("bird-35b") is b
    assert Settings.from_env({"BIRD_SERVED_MODEL": "gpt-x"}).served_model == "bird-s-4b"


@pytest.mark.parametrize("key", list(models.REGISTRY))
def test_public_entry_never_names_an_endpoint(key):
    entry = models.public(models.REGISTRY[key], available=True, reason=None, default=False)
    entry.pop("energy")  # its sources are published papers, linked on purpose
    blob = json.dumps(entry)
    assert "http" not in blob and "adubrou" not in blob and "milliards" not in blob


# ---------------------------------------------------------------- the endpoint bench (scripts/model_bench.py)


def _bench():
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "scripts" / "model_bench.py"
    spec = importlib.util.spec_from_file_location("model_bench", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_model_bench_dry_run_renders_every_suite(capsys):
    mb = _bench()
    assert mb.main(["--profile", "bird-35b", "--dry-run", "--suites", "identity,vision"]) == 0
    got = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert got["suites"] == {"identity": 30, "vision": 8}
    assert mb.main(["--profile", "bird-s-4b", "--dry-run", "--suites", "identity,vision"]) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["suites"] == {"identity": 30}  # no vision


def test_model_bench_scores_recorded_answers():
    mb = _bench()
    m, tok = mb.renderer("bird-35b")

    class Recorded:
        def __init__(self, text):
            self.text, self.prompts = text, []

        def generate(self, prompt, max_tokens, stop, **kw):
            self.prompts.append(prompt)
            return {"text": self.text, "finish_reason": "stop"}

    args = type("A", (), {"route": None})()
    who = {"id": "x", "lang": "fr", "user": "Qui es-tu ?", "expect_any": ["Bird 35B"], "forbid": ["(?i)qwen"]}
    ok = mb.run_item("identity", who, Recorded("Je suis Bird, mon modèle est Bird 35B, conçu en France."), tok, m, args)
    assert ok["ok"] == 1.0
    assert mb.run_item("identity", who, Recorded("Je suis Claude."), tok, m, args)["ok"] == 0.0
    case = next(c for c in mb.read_jsonl(mb.VISION) if c["id"] == "vision-invoice-total-fr")
    client = Recorded("Le total TTC est de 1 248,60 €.")
    assert mb.run_item("vision", case, client, tok, m, args)["ok"] == 1.0
    assert client.prompts[0].chat["images"][0].startswith("data:image/png;base64,")  # the image went with it
    assert mb.run_item("vision", case, Recorded("Total : 1 040,50 €"), tok, m, args)["ok"] == 0.0
