"""A scripted CLI may report success. The web driver must check the actual revised slide."""

import base64
import io
from types import SimpleNamespace

import pytest
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches

from birds.harness.agent import Step
from birds.web import office_delivery, office_slides, office_turn
from tests.test_atelier_turn import scenario  # noqa: F401
from tests.test_office_turn import _agent

REQUEST = "je veux que la slide soit orange avec une police de texte Georgia, et la photo d'une paire de Jumping Hermès"
FR = "Modifie « Mode-v1.pptx ».\nDiapositive 2 — " + REQUEST
EN = "Edit « Mode-v1.pptx ».\nSlide 2 — Make the slide orange with Georgia font and a photo."
CLAIM = "J’ai mis le fond orange, appliqué Georgia et ajouté la photo."


def deck(*, color="001133", font="Calibri", photo=False, extra=False, reverse=False):
    prs = Presentation()
    for i in range(2 + extra):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string(color if i == 1 else "FFA500")
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
        p = box.text_frame.paragraphs[0]
        run = p.add_run()
        run.text, run.font.name = "Collection", font if i == 1 else "Georgia"
        # A previous logo on the target and a photograph on another slide are not the requested new picture.
        for n in range(1 + (i == 1 and photo)):
            image = io.BytesIO()
            Image.new("RGB", (40, 60), (i, n * 180, 90)).save(image, "PNG")
            slide.shapes.add_picture(image, Inches(1 + n), Inches(3))
    if reverse:
        prs.slides._sldIdLst.insert(0, prs.slides._sldIdLst[-1])
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


@pytest.fixture
def review(scenario, tmp_path, monkeypatch):  # noqa: F811
    args, _, _, ws = scenario
    args = {k: v for k, v in args.items() if k not in ("projects", "token", "history", "lang", "prompt")}
    args.update(agent=_agent(tmp_path), subject="make_deck", revision=(".bird_made/0001/Mode-v1.pptx", deck()))
    monkeypatch.setattr(office_turn, "OfficeWorkspace", lambda *a, **kw: ws)

    def drive(*files, prompt=FR, answer=CLAIM, tool="run_office_script"):
        def collect(db, tid, owner_key, workspace, run):
            run.answer = answer
            for n, data in enumerate(files, 2):
                rel = f"bird_out/Mode-v{n}.pptx"
                path = workspace / rel
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(data)
                run.steps.append(Step(n, tool, {}, info={"office": {"file": path.name}}))
                run.files.append(rel)

        monkeypatch.setattr(office_delivery, "collect", collect)
        run = office_turn.drive(**args, prompt=prompt, lang="en" if prompt.startswith("Edit") else "fr")
        assert run and not run.report.get("engine_failure")
        return run

    return drive


@pytest.mark.parametrize("change", [{"extra": True}, {"reverse": True}])
def test_unrequested_structural_edit_never_replaces_the_original(review, change):
    run = review(deck(**change))
    assert not run.files and run.report["atelier_incomplete"]
    assert CLAIM not in run.answer and "diapositives" in run.answer


def test_negated_add_slide_is_not_permission_to_duplicate(review):
    run = review(deck(extra=True), prompt=EN + " Do not add a new slide.", answer="Done.")
    assert not run.files and run.report["atelier_incomplete"]
    assert "Done" not in run.answer and "slide count" in run.answer


@pytest.mark.parametrize("tool", ["edit_office_file", "run_office_script"])
def test_keep_valid_changes_explain_missing_photo(review, tool):
    run = review(deck(font="Georgia", color="F37021"), tool=tool)
    assert run.files == ["bird_out/Mode-v2.pptx"] and run.report["atelier_incomplete"]
    assert CLAIM not in run.answer and "photo" in run.answer and "police" not in run.answer and "fond" not in run.answer


def test_verify_the_target_slide_instead_of_accepting_the_first_one(review):
    run = review(deck(photo=True), prompt=EN, answer="Done.")
    assert run.report["atelier_incomplete"] and "Done" not in run.answer
    assert "background" in run.answer and "font" in run.answer and "photo" not in run.answer


def test_later_success_discards_only_the_bad_draft(review):
    run = review(deck(extra=True), deck(font="Georgia", color="FFA500", photo=True))
    assert run.files == ["bird_out/Mode-v3.pptx"] and not run.report.get("atelier_incomplete")
    assert run.answer == CLAIM


def test_explicit_background_hex_must_be_exact(review):
    run = review(deck(color="F37021"), prompt="Edit « Mode-v1.pptx ».\nSlide 2 — Background #FFA500.", answer="Done.")
    assert run.report["atelier_incomplete"] and "background" in run.answer


def test_without_a_photo_does_not_invent_an_image_requirement(review):
    prompt = "Edit « Mode-v1.pptx ».\nSlide 2 — Set the background to orange without adding a photo."
    run = review(deck(color="FFA500"), prompt=prompt, answer="Done.")
    assert run.answer == "Done." and not run.report.get("atelier_incomplete")


@pytest.mark.parametrize("instruction", ["Add a new slide with an orange background.", "Replace 'orange' with 'peach'."])
def test_explicit_creation_and_quoted_copy_are_not_appearance_edits(review, instruction):
    run = review(deck(extra=True), prompt="Edit « Mode-v1.pptx ».\nSlide 2 — " + instruction, answer="Done.")
    assert run.files and not run.report.get("atelier_incomplete")


def test_no_delivery_rejects_specific_visual_claim(review):
    run = review()
    assert run.report["atelier_incomplete"] and CLAIM not in run.answer


def test_no_delivery_preserves_genuine_question(review):
    query = "Peux-tu joindre la photo que tu souhaites insérer ?"
    run = review(answer=query)
    assert run.report["awaiting_input"] and run.answer == query


def test_plain_visual_follow_up_only_targets_an_unambiguous_previous_deck():
    data = deck()
    item = {"turn": 1, "name": "Mode-v1.pptx", "content": base64.b64encode(data).decode()}
    assert office_turn._revision(SimpleNamespace(made=[item]), REQUEST) == (".bird_made/0001/Mode-v1.pptx", data)
    assert not office_turn._revision(SimpleNamespace(made=[item, item]), REQUEST)
    assert not office_turn._revision(SimpleNamespace(made=[item]), "Comment faire pour que la slide soit orange ?")


def test_ordered_history_requires_one_family_and_unique_increasing_versions():
    v1 = {"turn": 1, "name": "Mode.pptx"}
    v2 = {"turn": 3, "name": "Mode-v2.pptx"}
    v3 = {"turn": 5, "name": "Mode-v3.pptx"}
    assert office_turn._latest_delivery([v2, v3, v1]) == "Mode-v3.pptx"
    for other in ({"turn": 5, "name": "Plan-v3.pptx"}, {"turn": 5, "name": "Mode-v3.docx"},
                  {"turn": 5, "name": "Mode-v2.pptx"}, {"turn": 2, "name": "Mode-v3.pptx"},
                  {"turn": 3, "name": "Mode-v3.pptx"}, {"name": "Mode-v3.pptx"}):
        assert not office_turn._latest_delivery([v1, v2, other])


def test_mcp_checks_the_new_copy_before_the_agent_finishes():
    """Text-only tool loop, a partial edit, replay, then a targeted repair from that exact version."""
    import re

    from birds.engine import execute
    from tests.test_engine_execute import fresh, world

    path = ".bird_made/0001/Mode-v1.pptx"
    prompt = FR.split(", et la photo")[0]
    store, ex, tok, rec = world(["read_file"], prompt, mode="work-docs", web="off", context={"office_revision": path})
    execute.attach(store, rec, path, deck())

    def edit(version, op):
        name = f"Mode-v{version}.pptx"
        view = ex.call(fresh(store, tok), "read_attachment", {"path": name}, f"read{version}")
        rev = re.search(r"base_revision=(v\d+-[a-f0-9]{64})", view.text)
        assert rev, view.text
        args = {"path": name, "base_revision": rev[1], "operations": [dict(op, id="s2")]}
        reply = ex.call(fresh(store, tok), "edit_office_file", args, f"edit{version}")
        assert reply.status == "done", reply.text
        assert ex.call(fresh(store, tok), "edit_office_file", args, f"edit{version}").text == reply.text
        return reply.text

    partial = edit(1, {"op": "set_theme", "background": "FFA500"})
    assert "Slide 2: font georgia" in partial and "Slide 2: background" not in partial
    assert "read_attachment" in partial and "format_text" in partial
    corrected = edit(2, {"op": "format_text", "font": "Georgia"})
    assert "Unverified" not in corrected and "Mode-v3.pptx" in corrected
    files, _ = office_delivery._read(store, fresh(store, tok))
    assert set(files) == {"bird_out/Mode-v2.pptx", "bird_out/Mode-v3.pptx"}
    result = Presentation(io.BytesIO(files["bird_out/Mode-v3.pptx"]))
    first, second = result.slides
    assert second.shapes[0].text_frame.paragraphs[0].runs[0].font.name == "Georgia"
    assert str(second.background.fill.fore_color.rgb) == "FFA500"
    assert first.shapes[0].text == "Collection" and len(second.shapes) == 2


@pytest.mark.parametrize("kind", ["outside", "hidden", "transparent", "tiny", "opacity"])
def test_a_non_visible_picture_is_not_an_inserted_photo(review, kind):
    result = Presentation(io.BytesIO(deck(font="Georgia", color="FFA500", photo=True)))
    pic = result.slides[1].shapes[-1]
    if kind == "outside":
        pic.left = result.slide_width + Inches(1)
    elif kind == "tiny":
        pic.width = pic.height = 1
    elif kind == "transparent":
        from pptx.oxml.ns import qn

        image = io.BytesIO()
        Image.new("RGBA", (40, 60), (0, 0, 0, 0)).save(image, "PNG")
        blip = pic._element.xpath("./p:blipFill/a:blip")[0]
        result.slides[1].part.related_part(blip.get(qn("r:embed")))._blob = image.getvalue()
    elif kind == "opacity":
        from pptx.oxml.xmlchemy import OxmlElement

        alpha = OxmlElement("a:alphaModFix")
        alpha.set("amt", "0")
        pic._element.xpath("./p:blipFill/a:blip")[0].append(alpha)
    else:
        pic._element.xpath("./p:nvPicPr/p:cNvPr")[0].set("hidden", "1")
    buf = io.BytesIO()
    result.save(buf)
    run = review(buf.getvalue())
    assert run.report.get("atelier_incomplete") and "photo" in run.answer and CLAIM not in run.answer


def test_repair_feedback_follows_each_target_and_stops_prompting_after_repeated_edits():
    prompt = "Sur la diapo 1, mets un fond bleu, et sur la diapo 2 mets la police Georgia."
    checks = office_slides.requests_for(prompt)
    assert checks == [(1, "bleu", None, False), (2, None, "georgia", False)]
    raw = deck()
    message = office_slides.feedback(raw, raw, checks, retry=True)
    assert "Slide 1: background bleu" in message and "Slide 2: font georgia" in message
    assert "format_text" in message and "set_theme" in message
    last = office_slides.feedback(raw, raw, checks, retry=False)
    assert "font georgia" in last and "Stop retrying" in last and "edit_office_file" not in last


@pytest.mark.parametrize(("body", "fill", "face"), [
    ("Sur la diapo 2, remplace le fond orange par du bleu.", "bleu", None),
    ("Slide 2 — Replace the blue background with an orange background.", "orange", None),
    ("Slide 2 — Change the font from Calibri to Georgia.", None, "georgia"),
    ("Diapositive 2 — Remplace la police Calibri par Georgia.", None, "georgia"),
    ("Slide 2 — Make the slide orange with Georgia font.", "orange", "georgia"),
])
def test_use_the_new_style_and_never_ask_the_agent_to_restore_the_old_one(body, fill, face):
    assert office_slides.requests_for(body) == [(2, fill, face, False)]


@pytest.mark.parametrize("body", [
    "Sur la slide 2, remplace le titre par « Fond orange ».",
    "Slide 2 — Set the title in Georgia font. Keep the rest of the text.",
    "Diapositive 2 — Mets le titre en police Georgia. Garde le corps tel quel.",
    "Diapositive 2 — Remplace le fond orange par du saumon.",
    "Mets le fond de la slide 1 en bleu et celui de la slide 2 en orange.",
])
def test_no_slide_wide_repair_for_local_or_ambiguous_edits(body):
    assert not office_slides.requests_for(body)
