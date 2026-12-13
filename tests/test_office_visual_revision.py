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
from birds.web import office_delivery, office_turn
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
