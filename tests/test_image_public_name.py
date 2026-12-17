"""The image model's public name: « BirdImage v1 » wherever a person reads it (docs/IMAGES.md § 4).

One constant on each side, kept equal here: the server (birds/harness/imagegen.py IMAGE_PUBLIC_NAME), the chat
(birds/web/static/answers-i18n.js), the console (birds/web/admin/cloud-margin.js) and the public site's allowlist
(site/assets/cloud.js). The model's own texts and the data keep the internal id IMAGE_BRAND: changing them would be a
prompt change, measured before and after. Documents that leave Bird keep saying the picture was made by AI. The steps
panel says what was made, never the tool's text for the model.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from birds.harness import deckcode, doccode, guard, imagegen, office_media
from birds.harness.agent import Step
from birds.harness.tools import image as image_tool
from birds.web.backends import HarnessBackend
from tests.test_doccode import _ctx, cfg  # noqa: F401 - cfg: the local office runner (fixture)
from tests.test_imagegen import KEY, Provider, fal_answer
from tests.test_imagegen import ctx as image_ctx
from tests.test_word_chat_images import RUN, context, current, earlier, reopen

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "birds" / "web"
NAME = "BirdImage v1"
LEAK = re.compile(r"(?i:hugging ?face|inference providers|qwen|fal-ai)|birdimage")  # birdimage: the internal id


def test_one_public_name_on_each_side():
    assert imagegen.IMAGE_PUBLIC_NAME == NAME
    assert imagegen.IMAGE_BRAND == "birdimage"  # the internal id stays: model-facing texts, card and file metadata
    for path in (WEB / "static" / "answers-i18n.js", WEB / "admin" / "cloud-margin.js"):
        found = re.findall(r'^export const IMAGE_PUBLIC_NAME = "([^"]*)";$', path.read_text(encoding="utf-8"), re.M)
        assert found == [NAME], path
    assert f'pricing.image_model === "{NAME}"' in (ROOT / "site" / "assets" / "cloud.js").read_text(encoding="utf-8")


# A screen never spells the name by hand: it goes through the constant. The console reads an endpoint's stored label
# through one mapping (cloud-margin.js imageEndpointLabel), the one place the internal id is written in browser code.
EXPECTED = {
    ("answers-i18n.js", f'export const IMAGE_PUBLIC_NAME = "{NAME}";'),
    ("cloud-margin.js", f'export const IMAGE_PUBLIC_NAME = "{NAME}";'),
    ("cloud-margin.js", 'const IMAGE_BRAND = "birdimage";'),
    ("cloud.js", f'const imageName = pricing.image_model === "{NAME}" ? pricing.image_model : "";'),
}


def test_no_screen_spells_the_image_name_by_hand():
    browser = [*(WEB / "static").glob("*.js"), *(WEB / "admin").glob("*.js"), *(WEB / "admin_images_static").glob("*.js"),
               *(ROOT / "site" / "assets").glob("*.js")]  # fmt: skip
    found = set()
    for path in browser:
        for line in path.read_text(encoding="utf-8").splitlines():
            code = line.strip()
            if not code.startswith(("//", "*", "/*")) and re.search(r"birdimage|Bird ?Image", code):
                found.add((path.name, code))
    assert found == EXPECTED


def test_the_internal_id_stays_in_model_facing_texts_and_data_only():
    """IMAGE_BRAND: the agent's note, the tool's result, the defect a document's script reads (office_media.model_alt),
    the card's source.model, the endpoint data. Any new use is a place a person might read: it takes IMAGE_PUBLIC_NAME
    instead."""
    users = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "birds").rglob("*.py")
                   if "IMAGE_BRAND" in p.read_text(encoding="utf-8"))  # fmt: skip
    assert users == ["birds/harness/agent.py", "birds/harness/imagegen.py", "birds/harness/office_media.py",
                     "birds/harness/tools/image.py", "birds/web/images_web.py"]  # fmt: skip
    assert imagegen.BUILTIN.model_label == imagegen.BUILTIN.label == "birdimage"


def test_offers_name_the_public_name_only():
    from birds.web import cloud_pricing

    assert "IMAGE_PUBLIC_NAME" in Path(cloud_pricing.__file__).read_text(encoding="utf-8")
    progress = cloud_pricing.image_progress(None, "u1", None, {"eligible": True, "enabled": True})
    assert progress["images"]["label"] == NAME


# ---------------------------------------------------------------- documents: the person reads AI and the public name

CREDITS = [("fr", "Illustration générée par IA · BirdImage v1"), ("en", "AI-generated illustration · BirdImage v1")]


@pytest.mark.parametrize("lang, credit", CREDITS)
def test_a_document_credits_this_turns_picture_as_ai_made_with_the_public_name(tmp_path, lang, credit):
    """The picture is re-encoded for the document, which drops the file's own AI mark (IPTC, EXIF): the credit, the
    alt text and the caption say it instead, as for an earlier picture."""
    ctx = context(tmp_path)
    ctx.lang = lang
    name = current(ctx)
    (picture,) = office_media.generated_images(ctx)
    assert picture.alias == name and picture.kind == "generated"
    assert picture.credit == picture.alt == credit == office_media.ai_credit(lang)
    assert b"trainedAlgorithmicMedia" not in picture.data  # hence the words
    assert not LEAK.search(picture.credit)


@pytest.mark.parametrize("lang, credit", CREDITS)
def test_a_document_credits_an_earlier_picture_with_the_public_name_and_says_ai(tmp_path, lang, credit):
    ctx = context(tmp_path)
    ctx.lang = lang
    name = earlier(tmp_path)
    (picture,) = deckcode.named_media(ctx, [name])
    assert picture.credit == credit  # « générée par IA » kept in documents that leave Bird
    assert picture.alt == "Jardin 1" and not LEAK.search(picture.credit)


def test_a_word_document_says_this_turns_picture_was_made_by_ai(cfg, tmp_path):  # noqa: F811
    ctx = _ctx(cfg, tmp_path, "Fais un document Word sur le jardin avec l'illustration.")
    current(ctx)
    code = ('from birddoc import Doc\nd = Doc("Visite du jardin", kind="memo")\nd.heading("Le bassin", 1)\n'
            'd.para("La visite commence près du portail et suit l\'allée des tilleuls jusqu\'au bassin.")\n'
            'd.image("generated")\nd.save()\n')  # fmt: skip
    doccode.run(None, {"code": code}, RUN, ctx, "docx")
    doc, media = reopen(tmp_path / ctx.files[-1])
    said = [p.text for p in doc.paragraphs if "BirdImage" in p.text]
    assert said and all("Illustration générée par IA · BirdImage v1" in text for text in said), said
    assert [m[2] for m in media] == ["Illustration générée par IA · BirdImage v1"]  # the picture's descr
    assert not any(LEAK.search(p.text) for p in doc.paragraphs)


# ---------------------------------------------------------------- the model's own texts: as before the public name


def test_the_model_quotes_a_picture_bird_made_with_its_former_words():
    assert office_media.model_alt(office_media.ai_credit("fr")) == "Illustration créée avec birdimage"
    assert office_media.model_alt(office_media.ai_credit("en")) == "Generated by birdimage"
    assert office_media.model_alt(NAME) == "birdimage"  # an earlier picture with no title
    for alt in ("Jardin 1", "Plan du jardin", "Carte des lieux", ""):  # titles, other pictures: unchanged
        assert office_media.model_alt(alt) == alt


@pytest.mark.parametrize("lang, said", [("fr", "Illustration créée avec birdimage"), ("en", "Generated by birdimage")])
def test_a_document_without_the_picture_reads_to_the_model_as_before(cfg, tmp_path, lang, said):  # noqa: F811
    """The defect sent back when a Word document leaves out the picture Bird found quotes it in the model's former
    words: the document's credit changed for the person, not the prompt."""
    ctx = _ctx(cfg, tmp_path, "Fais un document Word avec les horaires de visite du phare.")
    ctx.lang = lang
    current(ctx)
    code = ('from birddoc import Doc\nd = Doc("Horaires du phare", kind="memo")\nd.heading("Horaires", 1)\n'
            'd.para("Le phare se visite tous les jours de 10 h à 18 h, dernière montée à 17 h 30.")\nd.save()\n')
    with pytest.raises(guard.ToolError) as failed:
        doccode.run(None, {"code": code}, RUN, ctx, "docx")
    assert f"document: no picture used, while Bird found img1 ({said}) — use one (d.image or the cover)" in str(
        failed.value)
    assert NAME not in str(failed.value)


# ---------------------------------------------------------------- the steps panel: what was made, in the person's words


@pytest.fixture
def image_service(monkeypatch):
    """The built-in endpoint against a fake provider (tests/test_imagegen.py), with a fresh allowance."""
    for k in [k for k in os.environ if k.startswith("BIRD_IMAGE")]:
        monkeypatch.delenv(k)
    monkeypatch.setenv("HF_TOKEN", KEY)
    monkeypatch.setattr(guard, "resolve", lambda h: ["93.184.216.34"])
    monkeypatch.setattr(imagegen, "sleep", lambda s: None)
    monkeypatch.setattr(imagegen, "_SOURCE", [None])
    held = imagegen.QUOTA
    imagegen.install_quota(imagegen.Quota())
    yield
    imagegen.install_quota(held)


@pytest.mark.parametrize("lang, request_text, line", [
    ("fr", "Génère une image d'un phare pour ma présentation.", "Image créée · BirdImage v1 · version 1"),
    ("fr", "Génère une image d'un phare.", "Image créée · BirdImage v1 · version 1"),
    ("en", "Make a picture of a lighthouse for my slides.", "Picture created · BirdImage v1 · version 1"),
])  # fmt: skip
def test_the_steps_panel_says_what_was_made_never_the_tools_text(image_service, tmp_path, lang, request_text, line):
    """The tool's text is for the model (its directions in English or French, the internal id, the file's name) and
    stays as it is; the step shows a line for the person and no preview, and never the service that drew the picture."""
    c = image_ctx(tmp_path, Provider(fal_answer()), lang=lang)
    c.request = c.message = request_text
    args = {"prompt": "un phare au crépuscule sur la côte bretonne", "title": "Phare"}
    result = image_tool.generate_image(args, c)
    assert ("birdimage created bird-image-" in result) is ("ma présentation" in request_text or "slides" in request_text)
    step = Step(generation=0, tool="generate_image", arguments=args, info=dict(c.step_info), result=result[:200],
                chars=len(result))  # as the agent keeps it (agent.py: result[:200])
    event = HarnessBackend._step_event(0, step, lang)
    assert (event["status"], event["summary"], event["preview"]) == ("done", line, "")
    assert event["info"]["widget"]["state"] == "ok" and "image" not in event["info"]  # no endpoint, no provider
    assert "fal-ai" not in str(event["info"])


def test_a_later_version_and_a_picture_not_made_read_as_such():
    def event(card, lang="fr"):
        step = Step(generation=0, tool="generate_image", arguments={"prompt": "un phare"}, info={"widget": card},
                    result="Image non générée : cette description n'entre pas dans ce que Bird illustre. Dis-le.",
                    chars=300)  # fmt: skip
        return HarnessBackend._step_event(0, step, lang)

    assert event({"type": "image", "state": "ok", "version": 3})["summary"] == "Image créée · BirdImage v1 · version 3"
    for card in ({"type": "image", "state": "refused", "rule": "gore"}, {"type": "image", "state": "quota"}, {}):
        fr, en = event(card), event(card, "en")
        assert (fr["summary"], fr["preview"], en["summary"]) == ("Image non générée", "", "Picture not made")
