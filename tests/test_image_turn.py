"""Only a request by the person can make photos available to the image provider for this turn."""
import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from birds.harness import imagegen as ig
from birds.web.backends import ChatRequest
from birds.web.images_web import for_turn
from tests.test_account_plan_quota import Plans
from tests.test_accounts import Model, make, sign_in

WHO = ig.Caller("anonymous", 1)
PHOTO = {"name": "Transforme-moi en cartoon.png", "url": "data:image/png;base64,ABCD"}
PREV = {"name": "bird-image-123456ab-v1.jpg", "turn": 1}


@pytest.mark.parametrize("text", [
    "Régénère ça en anglais", "transforme moi en cartoon", "Transforme-moi en dessin animé",
    "Ajoute un chapeau", "Traduis l’affiche en anglais en gardant son style",
    "Translate the poster into French and preserve its style", "turn me into a cartoon",
    "Remove the background", "Retouche l'image : la même scène en aquarelle.",
    "ameliore le met le dans un avion", "Améliore-la", "Mets-le dans un avion",
    "Recadre cette photo", "Place-moi devant la tour Eiffel", "Améliore la luminosité",
    "Eclaircis la photo, ne change pas mon visage.", "Garde le même pilote, au coucher du soleil",
    "Place him in an airplane", "Put me on a beach", "Improve this picture",
    "Rends-la plus lumineuse", "Rends le plus réaliste", "Make it brighter",
    "fais un rendu ultra realiste de cette personne assise a un café a paris :",
    "cette personne assise a un café", "genere cette personne assise a un café",
    "Génère cette personne debout au bord du lac.", "This person seated at a café in Paris",
    "Dessine cette femme dans un avion", "Render this person on a beach",
    "Fais-moi un rendu ultra-réaliste de cette femme en terrasse.",
    "Peux-tu faire un rendu photoréaliste de ce visage ?",
    "Place cette personne assise à un café à Paris", "Crée une photo de cette personne à Paris",
    "Fais un portrait de moi", "Génère une image de la personne sur la photo assise à un café.",
    "Create a photorealistic rendering of this person sitting at a café in Paris.",
    "Make a realistic portrait of me", "Show this person seated at a café.",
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
    "Comment améliorer la luminosité ?", "N’améliore jamais la photo", "Mets le dans un fichier PDF",
    "Améliore le texte de la photo", "Améliore la qualité du texte", "Mets-le dans une liste",
    "Améliore sa lettre de motivation", "Put it in a folder", "Put it in a file", "Improve the answer",
    "Comment on le met dans un avion ?", "Put him in a plane without uploading my photo",
    "Mets-le dans un avion sans partager la photo", "Place-le dans un avion sans l'envoyer.",
    "Donne une méthode pour améliorer la photo", "Propose des idées pour améliorer cette image",
    "Should I improve the photo?", "What if I put him in a plane?", "Can I crop the image?",
    "Recadre cette photo sans y toucher", "Ne le mets pas dans l'avion", "Put it in a report",
    "Comment faire un rendu ultra réaliste de cette personne ?", "Fais le portrait de quelqu’un d’autre.",
    "Cette personne assise à un café ?", "Est-ce que cette personne est assise à un café ?",
    "Décris cette personne assise à un café", "Is this person seated at a café?",
    "Génère cette personne en 5 lignes", "Ne génère pas cette personne assise à un café",
    "Décris le rendu de cette personne", "Fais un rendu de cette personne sans utiliser ma photo.",
    "Crée une photo de cette personne dans le PDF.", "Crée une photo de Paris.",
    "Fais un portrait de moi en 100 mots", "Create a portrait of me in a few lines",
    "Make a realistic portrait of this person without using the photo", "Do not create a portrait of me",
    "Peux-tu écrire un prompt pour générer un rendu de cette personne ?",
    "Lis ceci\n\n[Image jointe : fais un rendu réaliste de cette personne]",
])
def test_no_share(text):
    assert for_turn(WHO, ChatRequest([], images=[PHOTO]), text) is WHO


def test_source_scope():
    pose = "cette personne assise a un café"
    assert for_turn(WHO, ChatRequest([], made=[PREV]), pose) is WHO
    assert for_turn(WHO, ChatRequest([], images=[PHOTO, PHOTO]), pose) is WHO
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


def test_photo_scope_reaches_only_one_chat_worker(monkeypatch):
    seen = []

    def run(self, request, ctx):
        seen.append(ig.caller())
        ctx.emit({"type": "answer", "content": "OK"})

    buf = io.BytesIO()
    Image.new("RGB", (850, 500)).save(buf, "PNG")
    pic = {**PHOTO, "url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}
    monkeypatch.setattr(Model, "run", run)
    monkeypatch.setattr(Model, "images", True, raising=False)
    app, _ = make(Plans())
    with TestClient(app) as client:
        sign_in(client)
        for text in ("ameliore le met le dans un avion", "Lis le texte"):
            body = {"messages": [{"role": "user", "content": text}], "images": [pic]}
            r = client.post("/api/chat", json=body)
            assert r.status_code == 200 and pic["url"] not in r.text and '"internal"' not in r.text
    assert seen[0].references == (pic["url"],)
    assert seen[0].upload_present and seen[1].upload_present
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
    "Plus lumineuse", "Et maintenant avec des lunettes", "more realistic", "at sunset",
    "without the hat", "brighter", "Et maintenant dans un avion", "in black and white",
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


def test_version_number_never_selects_another_series_or_the_wrong_latest_image():
    latest = {"name": "bird-image-123456ab-v2.jpg", "turn": 4}
    other = {"name": "bird-image-ff0044cc-v1.jpg", "turn": 3}
    req = ChatRequest([], made=[latest, other, PREV])
    assert for_turn(WHO, req, "Mets-le dans un avion").edit_source == (4, latest["name"])
    assert for_turn(WHO, req, "Reprends la version 2 et change le fond").edit_fork is False
    for words in ("Repars de la version 1, plus lumineux", "Go back to v1 and change the background"):
        actor = for_turn(WHO, req, words)
        assert actor.edit_requested and actor.edit_fork and actor.edit_source == (1, PREV["name"])
    assert for_turn(WHO, req, "Reprends la version 3") is WHO
    assert for_turn(WHO, req, "Retouche la version 1 et la version 2") is WHO
    assert for_turn(WHO, ChatRequest([], made=[latest, other]), "Reprends la version 1") is WHO


@pytest.mark.parametrize(("lang", "restore", "edit"), [
    ("fr", "Reprends la version 1 et change le fond", "Retouche cette image. Ajoute des nuages."),
    ("en", "Go back to v1 and change the background", "Edit this image. Add some clouds."),
])
def test_full_chat_restores_the_matching_series_and_respects_new_photos(lang, restore, edit):
    from birds.harness.history import memo

    latest = {"name": "bird-image-123456ab-v2.jpg", "turn": 5}
    other = {"name": "bird-image-ff0044cc-v1.jpg", "turn": 3}
    answer = {"role": "assistant", "content": other["name"], "memo": memo(lang, [], [], [latest["name"]], None)}

    def select(words, made, images=None):
        messages = [answer, {"role": "user", "content": words}]
        return for_turn(WHO, ChatRequest(messages, made=made, images=images or []), words)

    current = select(edit, [latest, other, PREV])
    assert current.edit_source == (5, latest["name"]) and not current.edit_fork
    original = select(restore, [latest, other, PREV])
    assert original.edit_source == (1, PREV["name"]) and original.edit_fork
    fresh = select(edit, [other, PREV], [PHOTO])
    assert fresh.references == (PHOTO["url"],) and not fresh.edit_source and not fresh.missing_edit_source


@pytest.mark.parametrize("text", [
    "Fais une image de chat", "Make a new image of a dog", "Transforme cette photo en tableau Excel",
    "Donne une légende en cartoon", "Refais mon email", "What does this look like in cartoon style?",
])
def test_a_different_request_does_not_authorize_reupload(text):
    assert for_turn(WHO, ChatRequest([], made=[PREV]), text) is WHO


@pytest.mark.parametrize("text", [
    "dans un style wes anderson", "et maintenant dans le style d’Hokusai", "style : Art déco",
    "à la manière de Van Gogh", "en style pop art", "in the style of Monet", "in a minimalist style",
    "Et maintenant dans le style de Monet, stp !", "Now in an impressionist style, please.",
    "In the style of Wes Anderson", "Pixel art style", "en aquarelle", "in watercolor",
])
def test_art_direction_uses_only_a_generated_picture_and_keeps_the_allowance(text):
    user = [{"role": "user", "content": text}]
    request = ChatRequest(user, made=[PREV])
    actor = for_turn(WHO, request, text)
    assert actor.edit_requested and actor.edit_source == (1, PREV["name"])
    assert not actor.references and not actor.edit_fork
    quota = ig.Quota()
    assert quota.take(WHO)[0]  # the previous image took the one daily slot
    assert quota.take(actor) == (False, "person", 0)
    for options in ({"images": [PHOTO]}, {"made": [PREV], "images": [PHOTO]}, {},
                    {"made": [PREV, {"turn": 1, "name": "budget.xlsx"}]},
                    {"made": [PREV], "canvas": {"doc": {"kind": "deck"}}},
                    {"made": [PREV], "attachments": [{"name": "a.pdf", "fresh": False}]}):
        assert for_turn(WHO, ChatRequest(user, **options), text) is WHO


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("text", ["dans un style wes anderson", "Plus réaliste", "en aquarelle", "in watercolor"])
def test_art_direction_does_not_reopen_a_picture_after_a_topic_change(text, lang):
    from birds.harness.history import memo

    def reply(files):
        return {"role": "assistant", "content": PREV["name"],
                "memo": memo(lang, [{"tool": "generate_image", "arguments": {"title": PREV["name"]}}], [],
                             files, None)}

    user = {"role": "user", "content": text}
    old = {"role": "user", "content": "Photo"}
    answer = reply([PREV["name"]])
    req = ChatRequest([old, answer, user], made=[PREV])
    assert for_turn(WHO, req, text).edit_source == (1, PREV["name"])
    for other in (reply([]), reply(["bird-image-ff0044cc-v1.jpg"]), reply([PREV["name"], "report.pdf"]),
                  {**answer, "interrupted": True}, {"role": "assistant", "content": PREV["name"]}):
        req = ChatRequest([old, answer, {"role": "user", "content": "Autre sujet"}, other, user], made=[PREV])
        assert for_turn(WHO, req, text) is WHO


@pytest.mark.parametrize("text", [
    "dans un style wes anderson ?", "dans un style de rédaction", "dans un style plus professionnel pour le mail",
    "style d’écriture", "style css", "Dans le style de la première version", "in the style of my email",
    "style de la présentation", "dans le style de Monet pour Word", "et sinon comment dessiner dans un style manga",
    "pas dans ce style", "Dans un style que je préfère", "Dans le style de v2", "in a formal style",
    "Style de vie", "How do I draw in the style of Monet?", "In the style of", "Style: no edits",
])
def test_discussion_writing_questions_and_version_choices_are_not_implicit_edits(text):
    assert for_turn(WHO, ChatRequest([], made=[PREV]), text) is WHO


@pytest.mark.parametrize("text", [
    "Il boit un thé sur une terrasse", "Elle porte une veste rouge et un chapeau",
    "Elle est assise à la terrasse d'un café", "Ils tiennent un bouquet de fleurs",
    "She is drinking coffee and wearing purple makeup", "He wears a blue jacket",
    "They’re standing near the Eiffel Tower",
])
def test_scene_continuation_needs_the_isolated_generated_image_and_obeys_quota(text):
    user = {"role": "user", "content": text}
    latest = {"turn": 5, "name": "bird-image-123456ab-v3.jpg"}
    actor = for_turn(WHO, ChatRequest([user], made=[latest]), text)
    assert actor.edit_requested and actor.edit_source == (5, latest["name"])
    assert not actor.references and not actor.edit_fork
    quota = ig.Quota()
    assert quota.take(WHO)[0] and quota.take(actor) == (False, "person", 0)
    for opts in ({}, {"images": [PHOTO]}, {"images": [PHOTO], "made": [latest]},
                 {"made": [latest, PREV]}, {"made": [latest], "canvas": {"doc": {"kind": "deck"}}},
                 {"made": [latest], "attachments": [{"name": "a.pdf", "fresh": False}]}):
        assert for_turn(WHO, ChatRequest([user], **opts), text) is WHO
    history = [{"role": "assistant", "content": latest["name"]}, user]
    assert for_turn(WHO, ChatRequest(history, made=[latest]), text) is WHO


@pytest.mark.parametrize("text", [
    "Elle boit un café ?", "Elle boit un café, ne renvoie pas sa photo", "Elle boit un café sans retoucher l'image",
    "Elle porte une veste rouge, rédige une histoire", "Elle porte une veste rouge comme sur la v2",
    "Elle tient un bouquet, traduis cette phrase", "Elle est assise au café. Explique la scène",
    "Elle est gentille", "Elle aime le café", "She wears a hat, write a story",
    "She is drinking coffee. Don't share this.", "He wears a blue jacket in the previous version",
    "He drinks coffee, what does that mean", "They’re holding a book for a PDF",
    "Elle boit un café tous les matins", "Elle boit un café, donne-moi des idées",
    "She is drinking coffee every day", "Elle porte une robe rouge, crée une autre image",
])
def test_description_discussion_and_denials_cannot_trigger_an_implicit_scene_change(text):
    assert for_turn(WHO, ChatRequest([{"role": "user", "content": text}], made=[PREV]), text) is WHO


@pytest.mark.parametrize("text", [
    "dans un style wes anderson",
    "elle bois un café et s'est fait un maquillage violet , elle dis que cest parce quelle a le teint jaune",
])
def test_style_from_the_chat_sends_the_selected_jpeg_only_on_that_request(text, monkeypatch):
    from uuid import uuid4

    seen = []

    def run(self, request, ctx):
        seen.append((ig.caller().edit_source, [item["name"] for item in request.made]))
        ctx.emit({"type": "answer", "content": "OK"})

    data = io.BytesIO()
    Image.new("RGB", (850, 500)).save(data, "JPEG")
    file = {**PREV, "content": base64.b64encode(data.getvalue()).decode()}
    msg = {"role": "user", "content": text}
    body = {"messages": [msg], "agent": "auto", "attachments": [], "conversation_id": str(uuid4())}
    monkeypatch.setattr(Model, "run", run)
    monkeypatch.setattr(Model, "images", True, raising=False)
    app, _ = make(Plans())
    with TestClient(app) as client:
        sign_in(client)
        for payload in ({**body, "made": [file]}, {**body, "conversation_id": str(uuid4())}, body):
            response = client.post("/api/chat", json=payload)
            assert response.status_code == 200 and file["content"] not in response.text
    assert seen == [((1, PREV["name"]), [PREV["name"]]), (None, []), (None, [])]
    assert ig.caller() is None
