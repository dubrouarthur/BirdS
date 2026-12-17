"""Explicit paid illustrations, from /api/chat to the reopened Office package. Local fakes only."""

import base64
import hashlib
import io
import zipfile

import httpx
import pytest
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation

from birds.harness import agentfirst
from birds.harness import imagegen as ig
from birds.web.backends import HarnessBackend
from tests.fixtures.local_runner import office_runner  # noqa: F401
from tests.test_accounts import Model, events, make, sign_in
from tests.test_agent_first import Scripted, Tok, call
from tests.test_imagegen import fal_answer
from tests.test_monthly_images import ImagePlans, provider  # noqa: F401

REQUEST = "Crée une présentation PowerPoint sur les jardins avec une image générée par BirdImage."
WORD = "Fais un document Word sur les jardins. Génère une illustration en couverture."
PICTURES = ("Génère trois photos réalistes pour ma présentation sur Monaco : le Rocher au lever du jour, le port Hercule "
            "et le casino de Monte-Carlo.")
PROMPT = "Private art direction for a spring garden"
GENERATE = call("generate_image", prompt=PROMPT, title="Jardin de printemps")
AGAIN = call("generate_image", prompt="Another version of the garden in spring")
SLIDES = call("make_deck", code="""from birddeck import Deck
d = Deck("Un jardin partagé", subtitle="Proposition pour le quartier")
d.cover()
d.two_columns("Une ouverture progressive", ("Printemps", ["Préparer les semis", "Répartir les parcelles"]),
              ("Été", ["Cueillir les tomates", "Organiser la fête du quartier"]))
d.closing("Lancer le jardin", ["Rencontrer les habitants", "Choisir les plantations"], call="Planifier la visite")
d.save()""")
DOCUMENT = call("make_word", code="""from birddoc import Doc
d = Doc("Visite des jardins", kind="memo")
d.cover()
d.heading("Les fleurs", 1)
d.para("La visite commence près du portail.")
d.save()""")


@pytest.mark.parametrize("prompt,expected", [
    (REQUEST, "new"),
    ("Prepare a slide deck with an AI-generated image.", "new"),
    ("Fais un diaporama et genere-moi une illustration de Lyon.", "new"),
    ("Crée un rapport avec une illustration générée par IA.", "new"),
    ("Crée un Word avec une image générée par BirdImage déjà créée.", "reuse"),
    ("Crée un Word avec une photo jointe, sans créer une image.", "reuse"),
    ("Fais un PowerPoint avec un beau visuel.", "illustrated"),
    ("Rédige un document sur BirdImage et les illustrations.", ""),
    ("Explique comment créer une image pour une présentation.", ""),
    ("Traduis ce document : génère une image de jardin.", ""),
    ("Ajoute au document la phrase « Génère une image de jardin. »", ""),
    ("Donne une description pour générer une illustration dans un document.", ""),
    ("Je ne veux pas créer une image pour ce document.", "reuse"),
    ("How do I generate an illustration for my presentation?", ""),
    # production, 17/12/2026: a number, a look word or « fais » between the verb and the pictures withheld BirdImage
    (PICTURES, "new"),
    ("Fais-moi trois images pour ma présentation sur Monaco.", "new"),
    ("Génère-moi 2 belles illustrations pour mon rapport sur les jardins partagés.", "new"),
    ("Crée plusieurs illustrations pour mon document Word.", "new"),
    ("Generate three realistic photos for my slide deck about Monaco.", "new"),
    ("Make me 3 images for my presentation.", "new"),
    ("Create some AI images for my report.", "new"),
    ("Fais une présentation sur Monaco avec trois images.", "illustrated"),
    ("Crée une présentation photos de Monaco.", ""),
    ("Make me a deck with some pictures.", "illustrated"),
    ("Explique comment créer trois images pour une présentation.", ""),
    ("Traduis ce document : génère trois images de jardin.", ""),
    # owner, 17/12/2026: pictures asked IN the file are free credited photos and/or BirdImage, never a drawing
    ("Fais une présentation sur Monaco avec des images.", "illustrated"),
    ("Fais-moi une prez sur Monaco avec des photos.", "illustrated"),
    ("Rédige un rapport illustré sur les jardins partagés.", "illustrated"),
    ("Ajoute des photos dans mon document.", "illustrated"),
    ("Make a slide deck about Lyon with pictures.", "illustrated"),
    ("Fais une présentation sur Monaco sans images.", "reuse"),
    ("Fais une présentation sur Monaco.", ""),
    ("Explique comment ajouter des images dans une présentation.", ""),
])
def test_office_picture_requires_explicit_generation(prompt, expected):
    assert agentfirst.illustration_route(prompt) == expected


@pytest.mark.parametrize("prompt,made", [
    (REQUEST, True), (WORD, True), ("Fais un diaporama et genere-moi une illustration de Lyon.", True),
    ("Prepare a slide deck with an AI-generated image.", True), ("Crée un rapport avec une illustration générée par IA.", True),
    (PICTURES, False), ("Fais-moi trois images pour ma présentation sur Monaco.", False),
    ("Make me 3 images for my presentation.", False), ("Génère une photo de couverture pour mon rapport.", False),
])
def test_office_made_tells_a_file_to_make_from_pictures_for_a_file_of_the_person(prompt, made):
    assert agentfirst.office_made(prompt) is made


class _Plans(ImagePlans):
    def rpc(self, name, args):
        response = super().rpc(name, args)
        if name == "bird_cloud_usage" and args["op"] == "offer":
            payload = response.json()
            payload["offer"]["plan_id"] = self.plan["id"]
            if self.plan["id"] == "free":
                payload["offer"].update(included_micros=70000, remaining_micros=70000)
            return httpx.Response(200, json=payload)
        return response


def _chat(monkeypatch, transport, request, replies, *, runner=None, free=False, mode="auto", failed=False, pictures=1):
    transport.plan = [httpx.ReadTimeout("image timeout")] if failed else [fal_answer(w=640, h=400)] * pictures
    llm = Scripted(replies)
    db = _Plans()
    if free:
        db.plan.update(id="free", price_cents=0)
    with httpx.Client(transport=transport) as http:
        backend = HarnessBackend(llm, Tok(), model="bird-35b", http=http, config={
            "agent_first": True, "router": "regex", "pin_dns": False,
            "runner_url": runner.runner_url if runner else "https://runner.invalid",
            "runner_token": runner.runner_token if runner else "none",
        })
        backend.model_key = "bird-35b"
        monkeypatch.setattr(Model, "tools", backend.tools)
        monkeypatch.setattr(Model, "model_key", "bird-35b", raising=False)
        monkeypatch.setattr(Model, "run", lambda _, turn, context: backend.run(turn, context))
        app, _ = make(db, monthly_tracking=True, accounts=True, total_daily_images=3)
        monkeypatch.setattr(ig, "QUOTA", ig.Quota(total=3))
        with TestClient(app) as client:
            assert sign_in(client).status_code == 200
            response = client.post("/api/chat", json={"messages": [{"role": "user", "content": request}],
                                                      "agent": mode})
            assert response.status_code == 200, response.text[:150]
            output = events(response)
    assert not [e for e in output if e.get("type") == "error"]
    return llm.prompts, db.receipts, output


@pytest.mark.parametrize("request_text,script,ext,mode", [
    (REQUEST, SLIDES, "pptx", "on"), (WORD, DOCUMENT, "docx", "auto"),
])
def test_chat_generates_once_then_embeds_the_registered_picture(
    monkeypatch, provider, office_runner, request_text, script, ext, mode,  # noqa: F811
):
    between = ["L’illustration est prête."] if ext == "pptx" else [AGAIN]
    prompts, receipts, output = _chat(monkeypatch, provider, request_text,
                                      [GENERATE, *between, script, "Votre fichier est prêt."],
                                      runner=office_runner, mode=mode)
    assert "generate_image" in prompts[0]["tools"]
    assert "generate_image" not in prompts[1]["tools"]
    assert "image='generated'" in prompts[2]["messages"][-1]["content"]
    assert len(provider.seen) == 1 and provider.body()["prompt"] == PROMPT
    assert [(r["images"], r["image_cost_micros"]) for r in receipts] == [(1, 20000)]
    answer, = [e for e in output if e["type"] == "answer"]
    file, = [f for f in answer["files"] if f["name"].endswith("." + ext)]
    data = base64.b64decode(file["data"])
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert not any(PROMPT.encode() in archive.read(n) for n in archive.namelist())
    if ext == "pptx":
        shapes = Presentation(io.BytesIO(data)).slides[0].shapes
        picture, = [s.image.blob for s in shapes if s._element.tag.endswith("}pic")]
    else:
        document = Document(io.BytesIO(data))
        shape, = document.inline_shapes
        rid = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
        picture = document.part.related_parts[rid].blob
    with Image.open(io.BytesIO(picture)) as bitmap:
        assert bitmap.size == (640, 400)
        assert bitmap.getpixel((1, 1)) == pytest.approx((200, 120, 40), abs=4)


def test_pictures_for_a_presentation_of_the_person_are_all_made(monkeypatch, provider, office_runner):  # noqa: F811
    """« Génère trois photos réalistes pour ma présentation … » (production, 17/12/2026: BirdImage was withheld and
    Bird answered that it could not make photos): BirdImage is offered at once, nothing forces a single picture or an
    Office file, and the three pictures are made."""
    shots = [call("generate_image", prompt=p, title=t) for p, t in (
        ("The Rock of Monaco at sunrise, realistic photo", "Le Rocher au lever du jour"),
        ("Port Hercule in Monaco, realistic photo", "Le port Hercule"),
        ("The Monte-Carlo casino, realistic photo", "Le casino de Monte-Carlo"))]
    prompts, receipts, output = _chat(monkeypatch, provider, PICTURES, [*shots, "Voici les trois photos."],
                                      runner=office_runner, mode="auto", pictures=3)
    assert "generate_image" in prompts[0]["tools"]
    assert "ONCE" not in prompts[0]["messages"][-1]["content"]
    assert all("generate_image" in p["tools"] for p in prompts[:3])
    assert len(provider.seen) == 3 and sum(r["images"] for r in receipts) == 3
    answer, = [e for e in output if e["type"] == "answer"]
    assert not [f for f in answer.get("files") or [] if f["name"].endswith((".pptx", ".docx"))]


@pytest.mark.parametrize("prompt,files", [
    ("Fais une présentation sur Monaco avec des images.", {"slides"}),
    ("Fais-moi une prez sur Monaco.", {"slides"}),
    ("Rédige un rapport sur les jardins.", {"document"}),
    ("Génère trois photos réalistes pour ma présentation sur Monaco.", set()),
    ("Traduis ma présentation en anglais.", set()),
])
def test_file_asked_reads_the_new_files_of_the_request(prompt, files):
    assert agentfirst.file_asked(prompt) == files


def test_a_new_presentation_is_illustrated_with_birdimage_never_with_a_drawing(
    monkeypatch, provider, office_runner,  # noqa: F811
):
    """Owner, 17/12/2026: « pourquoi Bird ne génère plus les images via BirdImage pour les prez … ça dit generate_image
    mais ça utilise l'outil dessin ». A new presentation offers BirdImage at once (free credited photos first for real
    subjects), never the drawing tool, and no single-picture rule."""
    prompts, receipts, output = _chat(monkeypatch, provider, "Crée une présentation sur les jardins avec un beau visuel.",
                                      [GENERATE, SLIDES, "Votre présentation est prête."], runner=office_runner)
    first = prompts[0]
    assert "generate_image" in first["tools"] and "draw_scene" not in first["tools"]
    assert "ONCE" not in first["messages"][-1]["content"]
    assert "credited free photo" in first["messages"][-1]["content"]
    assert "generate_image" in prompts[1]["tools"]  # a second picture may follow: the model decides
    assert len(provider.seen) == 1 and [r["images"] for r in receipts] == [1]
    answer, = [e for e in output if e["type"] == "answer"]
    assert [f for f in answer["files"] if f["name"].endswith(".pptx")]


@pytest.mark.parametrize("request_text,drawn", [
    ("Crée une présentation sur les jardins avec des images.", False),
    ("Rédige un document Word sur les jardins partagés.", False),
    ("Dessine un jardin pour ma présentation.", True),
])
def test_the_drawing_tool_never_stands_in_for_a_picture_in_a_file(
    monkeypatch, provider, office_runner, request_text, drawn,  # noqa: F811
):
    prompts, _, _ = _chat(monkeypatch, provider, request_text,
                          [call("draw_scene", subject="un jardin"), SLIDES, "Prêt."], runner=office_runner)
    result, = [m["content"] for m in prompts[1]["messages"] if m.get("role") == "tool"]
    assert ("unknown tool 'draw_scene'" in result) is not drawn


def test_drawings_asked_for_a_presentation_are_not_forbidden_by_the_picture_hint(
    monkeypatch, provider, office_runner,  # noqa: F811
):
    prompts, _, _ = _chat(monkeypatch, provider, "Fais une présentation sur les fleurs avec des pictogrammes dessinés.",
                          [call("draw_scene", subject="une fleur"), SLIDES, "Prêt."], runner=office_runner)
    hint = prompts[0]["messages"][-1]["content"]
    assert "draw_scene only for the drawings the person asked for" in hint and "never draw_scene" not in hint
    result, = [m["content"] for m in prompts[1]["messages"] if m.get("role") == "tool"]
    assert "unknown tool 'draw_scene'" not in result


# The fixed set of docs/measures/illustration-gate-2026-12-17.md (first message only): BirdImage offered at once, and
# the drawing tool refused; None = not part of the rule. Release 0a4e9606: 4/20, this code: 20/20.
FIRST_MESSAGES = [
    ("Fais une présentation sur Monaco avec des images.", True, True),
    ("Crée une présentation sur les jardins avec des photos.", True, True),
    ("Fais-moi une prez sur Lyon avec des images.", True, True),
    ("Prépare un diaporama illustré sur la Loire.", True, True),
    ("Fais une présentation sur Monaco avec trois images.", True, True),
    ("Fais un PowerPoint sur le vélo en ville avec un beau visuel.", True, True),
    ("Fais une présentation sur Monaco et génère des images pour chaque diapo.", True, True),
    ("Make a slide deck about Lyon with pictures.", True, True),
    ("Make me a deck about solar energy with some pictures.", True, True),
    ("Crée une présentation sur le recyclage, avec des visuels.", True, True),
    ("Fais une présentation sur Monaco.", True, True),
    ("Prépare un diaporama de cinq diapos sur l'énergie solaire.", True, True),
    ("Rédige un rapport illustré sur les jardins partagés.", True, True),
    ("Fais un document Word sur Lyon avec des photos.", True, True),
    ("Rédige un document Word sur les jardins partagés.", False, True),
    ("Fais une présentation sur Monaco sans images.", False, True),
    ("Explique comment ajouter des images dans une présentation.", False, None),
    ("Crée un classeur Excel des ventes du trimestre.", False, False),
    ("Dessine un jardin pour ma présentation.", None, False),
    ("Fais une présentation sur les fleurs avec des pictogrammes dessinés.", None, False),
]


@pytest.mark.parametrize("request_text,image,refused", FIRST_MESSAGES)
def test_first_message_offers_birdimage_and_refuses_the_drawing_tool_as_measured(
    monkeypatch, provider, office_runner, request_text, image, refused,  # noqa: F811
):
    prompts, _, _ = _chat(monkeypatch, provider, request_text,
                          [call("draw_scene", subject="un jardin"), SLIDES, "Prêt."], runner=office_runner)
    result, = [m["content"] for m in prompts[1]["messages"] if m.get("role") == "tool"]
    if image is not None:
        assert ("generate_image" in prompts[0]["tools"]) is image
    if refused is not None:
        assert ("unknown tool 'draw_scene'" in result) is refused


@pytest.mark.parametrize("prompt,several", [
    ("Fais une présentation sur Monaco et génère des images pour chaque diapo.", True),
    ("Crée une présentation sur Lyon avec 3 photos générées par BirdImage.", True),
    (REQUEST, False), (WORD, False), ("Make a deck and generate a picture for each slide.", True),
])
def test_several_pictures_are_read_in_the_plural_or_per_slide(prompt, several):
    assert agentfirst.several_pictures(prompt) is several


def test_pictures_generated_for_each_slide_are_not_limited_to_one(monkeypatch, provider, office_runner):  # noqa: F811
    shots = [call("generate_image", prompt=f"Monaco view {i}", title=f"Monaco {i}") for i in range(2)]
    prompts, receipts, _ = _chat(monkeypatch, provider,
                                 "Fais une présentation sur Monaco et génère des images pour chaque diapo.",
                                 [*shots, SLIDES, "Prêt."], runner=office_runner, pictures=2)
    assert "ONCE" not in prompts[0]["messages"][-1]["content"]
    assert "generate_image" in prompts[1]["tools"]
    assert len(provider.seen) == 2 and sum(r["images"] for r in receipts) == 2


def test_a_presentation_makes_a_few_pictures_never_a_gallery(monkeypatch, provider, office_runner):  # noqa: F811
    from birds.harness import agent as agent_module

    monkeypatch.setattr(agent_module, "ILLUSTRATED_MAX", 2)
    shots = [call("generate_image", prompt=f"Garden view {i}", title=f"Jardin {i}") for i in range(3)]
    prompts, receipts, _ = _chat(monkeypatch, provider, "Fais une présentation sur les jardins avec des photos.",
                                 [*shots, SLIDES, "Prêt."], runner=office_runner, pictures=2)
    assert "generate_image" in prompts[1]["tools"] and "generate_image" not in prompts[2]["tools"]
    assert len(provider.seen) == 2 and sum(r["images"] for r in receipts) == 2


def test_a_document_without_pictures_asked_offers_neither_birdimage_nor_the_drawing_tool(
    monkeypatch, provider, office_runner,  # noqa: F811
):
    prompts, receipts, _ = _chat(monkeypatch, provider, "Rédige un document Word sur les jardins partagés.",
                                 [DOCUMENT, "Votre document est prêt."], runner=office_runner)
    assert "generate_image" not in prompts[0]["tools"] and "draw_scene" not in prompts[0]["tools"]
    assert not provider.seen and not any(r.get("images") for r in receipts)


def test_gallery_cover_survives_illustration_and_single_slide_edit(
    tmp_path, monkeypatch, provider, office_runner,  # noqa: F811
):
    from birds.canvas import officemap
    from tests.test_office_edit_tools import agent_for

    prompt = ("Crée une présentation sur les pigments avec une couverture comme Terres d’ocre de la page À propos. "
              "Génère une image de jardin pour la troisième diapositive.")
    build = call("make_deck", code="""from birddeck import Deck
d = Deck("Terres d’ocre", "Les pigments du Luberon", theme="dune")
d.cover(kicker="Carnets d’atelier")
d.big_number("3", "Couleurs proposées", title="Le nuancier")
d.image_text("Le jardin", "generated", text="Les pigments réchauffent le mur du jardin.")
d.save(sources_slide=False)""")
    prompts, receipts, output = _chat(monkeypatch, provider, prompt, [GENERATE, build, "Prêt."],
                                      runner=office_runner, mode="on")
    assert 'theme="dune"' in prompts[0]["messages"][-1]["content"]
    assert len(provider.seen) == len(receipts) == 1 and receipts[0]["images"] == 1
    answer, = [e for e in output if e["type"] == "answer"]
    file, = [f for f in answer["files"] if f["name"].endswith(".pptx")]
    data = base64.b64decode(file["data"])
    source = tmp_path / file["name"]
    source.write_bytes(data)
    deck = Presentation(io.BytesIO(data))
    assert len(deck.slides) == 3 and any(s.name == "Bird · horizon" for s in deck.slides[0].shapes)
    picture, = [s.image.blob for s in deck.slides[2].shapes if s._element.tag.endswith("}pic")]
    with Image.open(io.BytesIO(picture)) as bitmap:
        assert bitmap.size == (640, 400) and bitmap.getpixel((1, 1)) == pytest.approx((200, 120, 40), abs=4)

    items = officemap.outline(data, source.name, slide=3)["items"]
    title, = [i["id"] for i in items if i.get("text") == "Le jardin"]
    updated = f"{source.stem}-v2.pptx"
    agent, _ = agent_for([
        call("read_file", path=source.name, slide=3),
        call("edit_office_file", path=source.name, base_revision="v1-" + hashlib.sha256(data).hexdigest(),
             operations=[{"op": "set_text", "id": title, "text": "Le jardin d’été"}]),
        call("read_file", path=source.name, slide=3),
        call("read_file", path=updated, slide=3),
        "Le titre de la troisième diapositive est maintenant Le jardin d’été.",
    ], tmp_path)
    run = agent.run(f"Remplace uniquement le titre de la page 3 de {source.name} par Le jardin d’été.")
    assert [s.tool for s in run.steps] == ["read_file", "edit_office_file", "read_file", "read_file"]
    assert not any(s.error for s in run.steps) and run.files == [f"bird_out/{updated}"]
    assert source.read_bytes() == data
    revision = tmp_path / run.files[0]
    revision_id = "base_revision=v2-" + hashlib.sha256(revision.read_bytes()).hexdigest()
    reads = [m["content"] for m in run.messages if m["role"] == "tool" and "base_revision=v" in m["content"]]
    assert len(reads) == 3 and all(revision_id in m and "Le jardin d’été" in m for m in reads[-2:])
    edited = Presentation(revision)
    assert len(edited.slides) == 3 and edited.slides[2].shapes.title.text == "Le jardin d’été"
    assert [s.image.blob for s in edited.slides[2].shapes if s._element.tag.endswith("}pic")] == [picture]
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(revision) as new:
        for slide in ("ppt/slides/slide1.xml", "ppt/slides/slide2.xml"):
            assert original.read(slide) == new.read(slide)


@pytest.mark.parametrize("request_text,free", [
    (REQUEST, True),
    ("Rédige un document Word sur les jardins partagés.", False),
    ("Crée un Word avec la précédente image sans générer une illustration.", False),
])
def test_stale_paid_tool_call_cannot_spend_without_permission(monkeypatch, provider, request_text, free):  # noqa: F811
    prompts, receipts, _ = _chat(monkeypatch, provider, request_text,
                                 [GENERATE, "Aucune image créée."], free=free)
    assert "generate_image" not in prompts[0]["tools"]
    assert not provider.seen and not any(r.get("images") for r in receipts)


def test_no_repeat_on_timeout_or_substitution_by_old_picture(monkeypatch, provider, tmp_path):  # noqa: F811
    from birds.harness import deckcode
    from tests.test_word_chat_images import context, earlier

    prompts, receipts, _ = _chat(monkeypatch, provider, REQUEST, [GENERATE, AGAIN, "Image indisponible."], failed=True)
    assert "generate_image" not in prompts[1]["tools"]
    assert len(provider.seen) == 1 and not any(r.get("images") for r in receipts)
    ctx = context(tmp_path)
    name = earlier(tmp_path)
    assert deckcode._latest_picture(ctx) == name
    ctx.office_illustration = True
    assert not deckcode._latest_picture(ctx)


def test_wrong_media_id_in_the_manifest_does_not_confirm_an_illustration(tmp_path):
    from birds.harness import deckcode, guard
    from tests.test_word_chat_images import context, current

    ctx = context(tmp_path)
    ctx.office_illustration = True
    name = current(ctx)
    media = [({"alias": name, "kind": "generated", "id": "img1"}, b"")]
    with pytest.raises(guard.ToolError, match="not embedded"):
        deckcode.check_illustration(ctx, media, {"images": [{"id": "img2"}]}, "make_word")
