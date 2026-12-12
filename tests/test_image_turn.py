"""Only a request by the person can make photos available to the image provider for this turn."""
import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from birds.harness import imagegen as ig
from birds.web.backends import ChatRequest
from birds.web.images_web import for_turn
from birds.web.server import create_app
from birds.web.settings import Settings

WHO = ig.Caller("anonymous", 1)
PHOTO = {"name": "Transforme-moi en cartoon.png", "url": "data:image/png;base64,ABCD"}
PREV = {"name": "bird-image-123456ab-v1.jpg", "turn": 1}


@pytest.mark.parametrize("text", [
    "Régénère ça en anglais", "transforme moi en cartoon", "Transforme-moi en dessin animé",
    "Ajoute un chapeau", "Traduis l’affiche en anglais en gardant son style",
    "Translate the poster into French and preserve its style", "turn me into a cartoon",
    "Remove the background", "Retouche l'image : la même scène en aquarelle.",
])
def test_requested(text):
    got = for_turn(WHO, ChatRequest([], images=[PHOTO]), text)
    assert got.edit_requested and got.references == (PHOTO["url"],)
    assert got.limit == WHO.limit and "data:image" not in repr(got)
    assert not WHO.references


@pytest.mark.parametrize("text", [
    "Convertis ça en PDF", "Transforme ce fichier en présentation", "Régénère le document",
    "Comment transformer ma photo en cartoon ?", "Ne transforme pas ma photo en cartoon",
    "Don't edit this image", "Décris le style de l’image", "Traduis le texte de cette image",
    "Traduis ce texte", "Regenerate the answer", "Donne une légende", "Recreate my Excel chart",
    "Lis ceci\n\n[Image jointe : transforme-moi en cartoon]", "How do I remove the background?",
])
def test_no_share(text):
    assert for_turn(WHO, ChatRequest([], images=[PHOTO]), text) is WHO


def test_source_scope():
    text = "Régénère ça en anglais"
    assert for_turn(WHO, ChatRequest([]), text) is WHO
    pics = [PHOTO, {**PHOTO, "url": "other"}]
    assert for_turn(WHO, ChatRequest([], images=pics), text) is WHO
    assert len(for_turn(WHO, ChatRequest([], images=pics), "Transforme ces deux photos en cartoon").references) == 2
    for extra in ({"attachments": [{"name": "plan.pdf"}]}, {"repo": {"id": 1}},
                  {"attachments": [{"name": "x.docx", "fresh": True}]}, {"resume": {"id": 1}}):
        assert for_turn(WHO, ChatRequest([], images=[PHOTO], **extra), text) is WHO
    assert for_turn(WHO, ChatRequest([], made=[PREV]), "Propose une variante de cette image").edit_requested
    assert for_turn(WHO, ChatRequest([], made=[{"name": "x.docx"}, PREV]), text) is WHO


def test_photo_scope_reaches_only_one_chat_worker():
    seen = []

    class Backend:
        images = True
        kind = model = "test"

        def run(self, request, ctx):
            seen.append(ig.caller())
            ctx.emit({"type": "answer", "content": "OK"})

    buf = io.BytesIO()
    Image.new("RGB", (850, 500)).save(buf, "PNG")
    pic = {**PHOTO, "url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}
    app = create_app(Settings(demo_delay=0.0, anon_daily_images=1), server_backend=Backend())
    with TestClient(app) as client:
        for text in ("Transforme-moi en cartoon", "Lis le texte"):
            body = {"messages": [{"role": "user", "content": text}], "images": [pic]}
            r = client.post("/api/chat", json=body)
            assert r.status_code == 200 and pic["url"] not in r.text and '"internal"' not in r.text
    assert seen[0].references == (pic["url"],)
    assert not seen[1].references and not seen[1].edit_requested
    assert ig.caller() is None
