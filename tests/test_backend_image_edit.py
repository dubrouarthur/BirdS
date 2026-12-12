"""Count actual model requests at the HTTP boundary without a model key or external calls."""
import base64
import io
import json
import threading
import time
from dataclasses import replace

import httpx
import pytest
from PIL import Image

from birds.harness import imagegen as IG
from birds.harness import models
from birds.harness.llm import CompletionsClient
from birds.harness.template import TemplateTokenizer
from birds.web.backends import ChatRequest, HarnessBackend, RunContext


def png(color):
    data = io.BytesIO()
    Image.new("RGB", (880, 560), color).save(data, "PNG")
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()


def run(monkeypatch, *, text="Traduis l’affiche en anglais en gardant son style", lang="fr", auto=False,
        edit=True, reference=True, model=models.BIRD_35B_FAST, attachments=None, route="chat", count=1):
    calls, events = [], []
    uploads = [{"name": f"original{i}.png", "url": png((i, 42, 30))} for i in range(count)]
    monkeypatch.setattr(IG, "configured", lambda *_: True)
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.setenv("BIRD_NEXTSTEPS", "on" if auto else "off")

    def serve(request):
        body = json.loads(request.content)
        calls.append(body)
        output = {"text": "Texte lu."} if "prompt" in body else {"delta": {"content": "Texte lu."}}
        chunk = {"choices": [{"index": 0, **output, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 23, "completion_tokens": 4}}
        return httpx.Response(200, text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
                              headers={"content-type": "text/event-stream"})

    client = CompletionsClient("https://model.example.org/v1", model.served, stream=True,
                               transport=httpx.MockTransport(serve))
    client.route, client.model_spec = route, model
    tok = models.tokenizer_for(TemplateTokenizer(), model, own=models.template_of(model))
    backend = HarnessBackend(client, tok, model=model.key, config={"agent_first": True, "router": "regex"})
    user = {"role": "user", "content": text}
    turn = ChatRequest(messages=[user], images=uploads, attachments=attachments or [], lang=lang,
                       reflexion="auto" if auto else None)
    ctx = RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 120)
    refs = tuple(i["url"] for i in uploads) if reference else ()
    token = IG.begin(IG.Caller("test", 2, references=refs, edit_requested=edit))
    try:
        backend.run(turn, ctx)
    finally:
        IG.end(token)
    return uploads, calls, events


@pytest.mark.parametrize(("lang", "text", "hint"), [
    ("fr", "Traduis l’affiche en anglais en gardant son style", "texte traduit"),
    ("en", "Translate the poster into French and preserve its style", "translated text"),
])
def test_native_edit_uses_one_model_request_for_two_images(monkeypatch, capsys, lang, text, hint):
    uploads, calls, events = run(monkeypatch, count=2, lang=lang, text=text, auto=True)
    log = capsys.readouterr()
    assert text not in log.out + log.err and "data:image/" not in log.out + log.err
    assert len(calls) == 1
    messages = calls[0]["messages"]
    assert [part["image_url"]["url"] for part in messages[-1]["content"] if part["type"] == "image_url"] == [
        item["url"] for item in uploads
    ]
    system = messages[0]["content"]
    assert "edit='change'" in system and hint in system
    assert any(e.get("auto") for e in events if e["type"] == "reflexion")
    assert "generate_image" in [tool["function"]["name"] for tool in calls[0]["tools"]]
    assert not any(e.get("tool") == "read_image" for e in events)
    assert not any("data:image/" in json.dumps(e) for e in events)
    assert not any("edit='change'" in e["content"] for e in events if e["type"] == "user")


@pytest.mark.parametrize("kwargs", [
    {"edit": False, "reference": False, "text": "Analyse cette facture."},
    {"edit": False, "text": "Décris cette photo."},
    {"reference": False},
    {"attachments": [{"name": "note.txt", "content": "Source supplémentaire"}]},
])
def test_other_turns_keep_transcription_without_an_edit_instruction(monkeypatch, kwargs):
    _, calls, events = run(monkeypatch, **kwargs)
    assert len(calls) == 2
    assert any(e.get("tool") == "read_image" for e in events)
    assert "edit='change'" not in calls[-1]["messages"][0]["content"]
    assert "Texte lu." in str(calls[-1]["messages"][-1]["content"])


def test_nonvision_edit_retains_transcription(monkeypatch):
    _, calls, events = run(monkeypatch, model=models.BIRD_S_4B, route="raw")
    assert len(calls) == 2
    assert "Texte lu." in calls[-1]["prompt"] and "data:image/" not in calls[-1]["prompt"]
    assert any(e.get("tool") == "read_image" for e in events)


def test_incomplete_vision_context_keeps_both_transcriptions(monkeypatch):
    limited = replace(models.BIRD_35B_FAST, image_limits={**models.BIRD_35B_FAST.image_limits, "count": 1})
    _, calls, events = run(monkeypatch, count=2, model=limited)
    assert len(calls) == 3  # one reading per upload, then the agent
    assert sum(e.get("tool") == "read_image" and e.get("status") == "done" for e in events) == 2
    assert str(calls[-1]["messages"][-1]["content"]).count("Texte lu.") == 2


def test_transcription_is_kept_for_ocr_only(monkeypatch):
    _, calls, events = run(monkeypatch, text="Transcris cette photo")
    assert len(calls) == 1 and not calls[0].get("tools")
    assert any(e.get("tool") == "read_image" and e.get("status") == "done" for e in events)
    assert any("Texte lu." in e["content"] for e in events if e["type"] == "answer")
