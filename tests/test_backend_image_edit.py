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
        edit=True, reference=True, model=models.BIRD_35B_FAST, attachments=None, route="chat", count=1,
        closed=False):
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
    token = IG.begin(IG.Caller("test", 2, references=refs, edit_requested=edit, closed=closed))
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


def test_previous_attachment_does_not_trigger_transcription_for_a_new_render(monkeypatch):
    text = "fais un rendu ultra realiste de cette personne assise a un café a paris :"
    uploads, calls, events = run(monkeypatch, text=text, model=models.BIRD_35B, auto=True, attachments=[
        {"name": "ancien.txt", "content": "Document du tour précédent.", "fresh": False},
    ])
    assert len(calls) == 1 and "sans search_tools" in calls[0]["messages"][0]["content"]
    parts = calls[0]["messages"][-1]["content"]
    assert [p["image_url"]["url"] for p in parts if p["type"] == "image_url"] == [uploads[0]["url"]]
    assert not any(e.get("tool") == "read_image" for e in events)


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


def test_closed_generation_removes_even_a_stale_edit_offer_without_disabling_image_reading(monkeypatch):
    _, calls, events = run(monkeypatch, text="Décris cette photo pour préparer mon rapport.", closed=True)
    assert any(e.get("tool") == "read_image" and e.get("status") == "done" for e in events)
    assert "Texte lu." in str(calls[-1]["messages"][-1]["content"])
    assert "edit='change'" not in calls[-1]["messages"][0]["content"]
    assert "generate_image" not in [tool["function"]["name"] for tool in calls[-1]["tools"]]


@pytest.mark.parametrize("model", [models.BIRD_35B, models.BIRD_35B_FAST])
@pytest.mark.parametrize("followup", ["Plus réaliste", "dans un style wes anderson"])
def test_upload_then_edit_the_latest_version_passes_the_right_pixels_to_both_models(monkeypatch, capsys, model, followup):
    from birds.harness import guard
    from birds.harness.tools import image
    from birds.web.images_web import for_turn
    from tests.test_imagegen import KEY, Provider, fal_answer

    image.register()
    provider = Provider(*(fal_answer(color=c) for c in ("blue", "green", "red", "green", "yellow", "red")))
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    monkeypatch.setattr(IG, "configured", lambda *_: True)
    monkeypatch.setattr(IG, "active", lambda: IG.BUILTIN)
    monkeypatch.setattr(IG, "QUOTA", IG.Quota())
    monkeypatch.setenv("HF_TOKEN", KEY)
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.setenv("BIRD_NEXTSTEPS", "on")
    calls = []

    def serve(request):
        body = json.loads(request.content)
        calls.append(body)
        delta, reason = {"content": "Voilà votre image."}, "stop"
        if body.get("tools") and body["messages"][-1]["role"] == "user":
            # The model can accidentally omit 'edit'. The HTTP request owns source selection.
            args = {"prompt": f"Make the requested visual change number {len(provider.seen) + 1}."}
            if len(provider.seen) == 3:
                args["edit"] = "change"  # the previous request omitted the flag, both need the selected pixels
            delta, reason = {"tool_calls": [{"index": 0, "type": "function", "id": "test",
                                            "function": {"name": "generate_image", "arguments": json.dumps(args)}}]}, "tool_calls"
        chunk = {"choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
                 "usage": {"prompt_tokens": 23, "completion_tokens": 4}}
        return httpx.Response(200, text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
                              headers={"content-type": "text/event-stream"})

    def assert_pixels(url, channel):
        data = base64.b64decode(url.split(",", 1)[1])
        assert b"Make the requested" not in data and b"xmpmeta" not in data
        with Image.open(io.BytesIO(data)) as photo:
            assert not photo.getexif()
            rgb = photo.getpixel((8, 8))
            assert max(range(3), key=rgb.__getitem__) == channel

    client = CompletionsClient("https://model.example.org/v1", model.served, stream=True,
                               transport=httpx.MockTransport(serve))
    client.route, client.model_spec = "chat", model
    tok = models.tokenizer_for(TemplateTokenizer(), model, own=models.template_of(model))
    made = []
    with httpx.Client(transport=provider) as http:
        backend = HarnessBackend(client, tok, model=model.key, http=http,
                                 config={"agent_first": True, "router": "regex", "pin_dns": False})
        ident = None
        scene = "elle bois un café et s'est fait un maquillage violet , elle dis que cest parce quelle a le teint jaune"
        for i, (text, channel) in enumerate([
            ("fais un rendu ultra realiste de cette personne assise a un café a paris :"
             if model == models.BIRD_35B else "ameliore le met le dans un avion", 0), (followup, 2),
            (scene, 1), (scene, 0), ("Retouche cette image. Ajoute un bonnet.", 1),
            ("Reprends la version 1, ajoute des lunettes", 2),
        ]):
            calls.clear()
            events = []
            turn = ChatRequest(messages=[{"role": "user", "content": text}], lang="fr", reflexion="auto",
                               images=[] if i else [{"name": "source.png", "url": png("red")}],
                               made=made[:1] if text == scene else made)
            actor = for_turn(IG.Caller("fixture", 6), turn, text)
            if text == scene:
                assert ident and actor.edit_requested and actor.edit_source == (2 * i - 1, IG.file_name(ident, i))
            token = IG.begin(actor)
            try:
                ctx = RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 120)
                backend.run(turn, ctx)
            finally:
                IG.end(token)
            assert len(provider.seen) == i + 1
            (reference,) = provider.body()["image_urls"]
            assert_pixels(reference, channel)
            assert len(calls) == 2  # one tool call and the answer, no OCR or planning
            parts = calls[0]["messages"][-1]["content"]
            assert isinstance(parts, list)
            names = {t["function"]["name"] for t in calls[0]["tools"]}
            assert "generate_image" in names
            assert "sans search_tools" in calls[0]["messages"][0]["content"]
            if i:
                assert "version sélectionnée" in str(parts)
            (seen,) = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
            assert_pixels(seen, channel)
            assert not any(e.get("tool") == "read_image" or "data:image/" in json.dumps(e) for e in events)
            answer = next(e for e in events if e["type"] == "answer")
            (file,) = answer["files"]
            if not i:
                match = IG.FILE_NAME.fullmatch(file["name"])
                ident = match[1]
            if i == 5:
                # The earlier image is a new branch. Avoid overwriting its existing second version.
                assert IG.FILE_NAME.fullmatch(file["name"])[1] != ident
                assert answer["widgets"][0]["version"] == 1
            else:
                assert file["name"] == IG.file_name(ident, i + 1)
                assert answer["widgets"][0]["version"] == i + 1
            made.insert(0, {"name": file["name"], "content": file["data"], "turn": 2 * i + 1})
    log = capsys.readouterr()
    assert "data:image/" not in log.out + log.err and "Make the requested" not in log.out + log.err


def test_agent_sees_upright_pixels_without_upload_metadata():
    from birds.harness import vision

    data = io.BytesIO()
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "private-photo-description"
    Image.new("RGB", (240, 160), "red").save(data, "JPEG", exif=exif)
    source = "data:image/jpeg;base64," + base64.b64encode(data.getvalue()).decode()
    limits = {"count": 1, "side": 512, "bytes": 200000}
    urls, skipped = vision.prepare([{"url": source}], limits, strip_metadata=True)
    assert not skipped
    raw = base64.b64decode(urls[0].split(",", 1)[1])
    assert b"private-photo-description" not in raw
    with Image.open(io.BytesIO(raw)) as im:
        assert im.size == (160, 240) and not im.getexif()
