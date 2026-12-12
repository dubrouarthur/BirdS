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


@pytest.mark.parametrize("text", [
    "Fais-moi une version manga de cette photo", "Passe-la en noir et blanc",
    "Transforme-moi en cartoon, ne change pas mon visage.",
    "Retouche cette image. Ajoute des nuages, ne modifie pas le cadrage.",
    "Edit this image. Make the sky pink. Don't change the background.",
])
def test_requested_style_and_preservation_are_compatible(text):
    got = for_turn(WHO, ChatRequest([], images=[PHOTO]), text)
    assert got.edit_requested and got.references == (PHOTO["url"],)


@pytest.mark.parametrize("text", [
    "Plus réaliste", "Une variante", "au coucher du soleil", "sans le chapeau",
    "Rends-la plus lumineuse", "Et maintenant avec des lunettes", "more realistic", "at sunset",
    "without the hat", "make it brighter",
])
def test_short_visual_followups_only_reuse_a_bird_picture(text):
    got = for_turn(WHO, ChatRequest([], made=[PREV]), text)
    assert got.edit_requested and got.edit_source == (1, PREV["name"])
    assert not got.references
    assert for_turn(WHO, ChatRequest([], images=[PHOTO]), text) is WHO
    assert for_turn(WHO, ChatRequest([], made=[{"name": "photo.png"}, PREV]), text) is WHO


@pytest.mark.parametrize("text", [
    "Transforme ces données en tableau", "Transforme la photo en diaporama",
    "Réécris le texte en version manga", "Refais ton calcul", "Transforme cette image en texte",
    "Retouche cette image. Ne l’envoie pas à un service externe.",
    "Edit this image. Don't share it.", "Comment la rendre plus réaliste ?",
    "Turn this into a spreadsheet", "Transforme ce texte en liste", "Une variante de ta réponse",
])
def test_never_authorize_from_nonvisual_requests(text):
    for req in (ChatRequest([], images=[PHOTO]), ChatRequest([], made=[PREV])):
        assert for_turn(WHO, req, text) is WHO


def test_same_turn_requires_a_single_selected_picture():
    other = {"name": "bird-image-123456cd-v1.jpg", "turn": 1}
    assert for_turn(WHO, ChatRequest([], made=[PREV, other]), "Plus réaliste") is WHO
    assert for_turn(WHO, ChatRequest([], made=[other]), "Plus réaliste").edit_source == (1, other["name"])


@pytest.mark.parametrize("text", [
    "Fais une image de chat", "Make a new image of a dog", "Transforme cette photo en tableau Excel",
    "Donne une légende en cartoon", "Refais mon email", "What does this look like in cartoon style?",
])
def test_a_different_request_does_not_authorize_reupload(text):
    assert for_turn(WHO, ChatRequest([], made=[PREV]), text) is WHO
