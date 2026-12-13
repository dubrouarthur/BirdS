"""Compound edits must reach the requested pages, not merely the speaker notes."""

import json

import pytest
from pptx import Presentation

from birds.canvas.birddeck import Deck
from birds.harness import deckcode, deckrender, guard, runner
from birds.harness.config import Config, Context

ACTION = "Revoir le contrat des transporteurs avant le 30 juin"
EDIT = f"Sur la diapo 2, remplace 18 % par 23 %. Sur la diapo 3, ajoute « {ACTION} »."


def _deck(folder, rate="18 %", message="", revised=False):
    d = Deck("Distribution à vélo", lang="fr", theme="forest", folder=str(folder))
    d.cover()
    d.big_number(rate, "des livraisons sont faites à vélo", title="Part des livraisons à vélo",
                 notes="Part des livraisons à vélo : 23 %." if revised else "")
    d.bullets("Actions à engager", ["Élargir la zone pilote aux quartiers nord.",
                                   "Ouvrir des créneaux de livraison le samedi."],
              message=message, notes=ACTION if revised else "")
    d.save()
    return json.loads((folder / "deck.json").read_text())


@pytest.mark.parametrize("prompt", [
    EDIT,
    f"Sur la diapo 2, remplace 18 % par 23 % et sur la diapo 3, ajoute « {ACTION} ».",
    f"Replace 18% with 23% on slide 2 and add “{ACTION}” on slide 3.",
])
def test_each_edit_must_be_visible_even_when_notes_are_correct(tmp_path, prompt):
    old = _deck(tmp_path)
    notes = _deck(tmp_path, revised=True)
    pages = Presentation(tmp_path / "out.pptx").slides
    assert ACTION in pages[2].notes_slide.notes_text_frame.text
    assert ACTION not in " ".join(s.text for s in pages[2].shapes if s.has_text_frame)
    assert "23 %" in pages[1].notes_slide.notes_text_frame.text
    first, second = deckrender.structure_problems(prompt, notes, old)
    assert "slide 2 must show 23" in first
    assert "slide 3" in second and "notes" in second and ACTION not in second
    partial = _deck(tmp_path, "23 %", revised=True)
    assert deckrender.structure_problems(prompt, partial, old) == [second]
    corrected = _deck(tmp_path, "23 %", ACTION, revised=True)
    assert not deckrender.structure_problems(prompt, corrected, old)


def test_multiple_explicit_data_edits_do_not_cancel_each_other():
    old = {"slides": [{"layout": "table", "data": ["Atelier 4.35 MW"]},
                      {"layout": "chart", "data": ["École 3.25 MW"]}]}
    partly = {"slides": [{"layout": "table", "data": ["Atelier 4.75 MW"]},
                         {**old["slides"][1], "notes": "3.75 MW"}]}
    for prompt in ("Sur la diapo 1, remplace 4,35 MW par 4,75 MW ; sur la diapo 2, remplace 3,25 MW par 3,75 MW.",
                   "Replace 4.35 MW with 4.75 MW on slide 1, then replace 3.25 MW with 3.75 MW on slide 2."):
        error, = deckrender.structure_problems(prompt, partly, old)
        assert "slide 2 must show" in error


@pytest.mark.parametrize("prompt", [
    "Sur la diapo 2, remplace 4,35 MW par 4,75 MW.",
    "Replace 4.35 MW with 4.75 MW on slide 2.",
])
def test_native_chart_verifies_series_and_category_even_after_sorting(tmp_path, prompt):
    def chart(categories, **series):
        deck = Deck("Power demand", lang="en", folder=str(tmp_path))
        deck.cover()
        deck.chart("Peak demand", "column", categories, series, unit="MW")
        deck.save()
        return json.loads((tmp_path / "deck.json").read_text()), (tmp_path / "out.pptx").read_bytes()

    old, source = chart(["North", "South"], Winter=[4.35, 4.75], Summer=[4.75, 4.1])

    def review(categories, **series):
        manifest, data = chart(categories, **series)
        return deckrender.structure_problems(prompt, manifest, old, native=(source, data))

    # Other bars contain 4.75 already, including the same sector in a different series.
    error, = review(["South", "North"], Summer=[4.1, 4.75], Winter=[4.75, 4.5])
    assert "slide 2" in error and "chart" in error
    missing, = review(["South"], Winter=[4.75], Summer=[4.1])
    assert "disappeared" in missing
    assert not review(["South", "North"], Summer=[4.1, 4.75], Winter=[4.75, 4.75])


def test_actions_joined_on_one_slide_share_the_target_but_not_across_sentences(tmp_path):
    old = _deck(tmp_path)
    partial = _deck(tmp_path, "23 %", revised=True)
    prompt = f"Sur la diapo 2, remplace 18 % par 23 % et ajoute « {ACTION} »."
    problem, = deckrender.structure_problems(prompt, partial, old)
    assert "slide 2" in problem and ACTION not in problem
    assert not deckrender.structure_problems(prompt.replace(" et ajoute", ". Ajoute"), partial, old)


def test_quoted_text_is_not_an_instruction_and_typography_does_not_change_the_target(tmp_path):
    old = _deck(tmp_path)
    text = "Vérifier l’accès. Sur la diapo 2, remplace 18 % par 23 %."
    revised = _deck(tmp_path, message=text.replace("’", "'"))
    assert not deckrender.structure_problems(f"Sur la diapo 3, ajoute « {text} ».", revised, old)


def test_quoted_replacement_and_preserving_original_notes_are_independent():
    old = {"slides": [{"boxes": [{"text": "18 %"}], "notes": "18 %"}, {"title": "North"}]}
    revised = {"slides": [{"boxes": [{"text": "23 %"}], "notes": "18 %"}, {"title": "North", "notes": "West"}]}
    prompt = 'Replace 18% with 23% on slide 1. Keep the notes. On slide 2, replace "North" with "West".'
    error, = deckrender.structure_problems(prompt, revised, old)
    assert "slide 2" in error and "only in the notes" in error
    revised["slides"][1]["title"] = "West"
    assert not deckrender.structure_problems(prompt, revised, old)


@pytest.mark.parametrize("prompt", [
    "Sur la diapo 2, ajoute « Prise de contact » dans les notes.",
    "On slide 2, replace 18% with 23% in the speaker notes only.",
    "Ne remplace pas 18 % par 23 % en diapo 2 et n'ajoute pas « À suivre » en diapo 3.",
    "On slide 2, compare 18% with 23% and add a third slide about the costs.",
    "Sur la diapo 3, ajoute une photo de « Paris ».",
])
def test_do_not_guess_a_visible_change_or_override_notes(tmp_path, prompt):
    original = _deck(tmp_path)
    assert not deckrender.structure_problems(prompt, original, original)


_SCRIPT = '''from birddeck import Deck
d = Deck("Distribution à vélo", lang="fr", theme="forest")
d.cover()
d.big_number("{rate}", "des livraisons sont faites à vélo", title="Part des livraisons à vélo")
d.bullets("Actions à engager", ["Élargir la zone pilote aux quartiers nord.", "Ouvrir des créneaux de livraison le samedi."], message="{message}")
d.save()'''
_RATE = {"old": "18 %", "new": "23 %"}
_MESSAGE = {"old": 'message=""', "new": f'message="{ACTION}"'}


@pytest.fixture
def correction(tmp_path, monkeypatch):
    """Local transport for three known scripts. Real native files, validators, version resolver and delivery."""
    host = tmp_path / "host"
    host.mkdir()
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    ctx.request = "Crée 3 slides sur la distribution à vélo."
    calls = []

    def execute(_config, code, **kwargs):
        if "from birddeck import Deck" in code:
            for rate, message in [("18 %", ""), ("23 %", ""), ("23 %", ACTION), ("24 %", ACTION)]:
                if code.endswith(_SCRIPT.format(rate=rate, message=message)):
                    calls.append((rate, message))
                    _deck(host, rate, message)
                    break
            else:
                pytest.fail("the repair did not use the expected draft")
        return {"exit_code": 0}

    monkeypatch.setattr(runner, "configured", lambda *_: True)
    monkeypatch.setattr(runner, "session_of", lambda *_: "test")
    monkeypatch.setattr(runner, "put_file", lambda *_: None)
    monkeypatch.setattr(runner, "execute", execute)
    monkeypatch.setattr(runner, "get_file", lambda cfg, session, name: (host / name).read_bytes())
    monkeypatch.setattr(deckrender, "render", lambda *_: [])
    deckcode.run(None, {"code": _SCRIPT.format(rate="18 %", message="")}, None, ctx)
    original = tmp_path / ctx.files[0]
    ctx.request = "Affiche 23 % sur la diapo 2 et ajoute la décision en diapo 3."
    return ctx, original, calls


def test_automatic_repair_without_path_preserves_the_latest_version(correction):
    ctx, original, _ = correction
    before = original.read_bytes()
    deckcode.run(None, {"replace": [_RATE, _MESSAGE]}, None, ctx)
    assert ctx.files[-1] == "bird_out/distribution-a-velo-v2.pptx"
    assert ctx.step_info["deck"]["version"] == 2 and original.read_bytes() == before
    version_two = original.parent / "distribution-a-velo-v2.pptx"
    saved = version_two.read_bytes()
    ctx.request = "On slide 2, replace 23% with 24%. Keep the decision on the last slide."
    deckcode.run(None, {"replace": [{"old": "23 %", "new": "24 %"}]}, None, ctx)
    assert ctx.files[-1] == "bird_out/distribution-a-velo-v3.pptx" and version_two.read_bytes() == saved
    assert ACTION in deckcode.embedded((original.parent / "distribution-a-velo-v3.pptx").read_bytes())[0]
    assert not ctx._deck_code


def test_repair_does_not_ask_for_the_replaced_value_to_be_reintroduced(correction):
    ctx, _, _ = correction
    ctx.request = EDIT
    deckcode.run(None, {"replace": [_RATE, _MESSAGE]}, None, ctx)
    assert ctx.step_info["deck"]["defects"] == 0


def test_repair_does_not_skip_the_second_edit_after_qwen_state_restore(correction):
    from birds.engine.execute import CARRY

    first, original, calls = correction
    restored = Context(config=first.config, http=None)
    restored.request = f"Replace 18% with 23% on slide 2 and add “{ACTION}” on slide 3."
    for key in CARRY:
        if hasattr(first, key):
            setattr(restored, key, json.loads(json.dumps(getattr(first, key))))
    with pytest.raises(guard.ToolError, match="slide 3"):
        deckcode.run(None, {"replace": [_RATE]}, None, restored)
    assert not restored.files
    deckcode.run(None, {"replace": [_MESSAGE]}, None, restored)
    assert calls == [("18 %", ""), ("23 %", ""), ("23 %", ACTION)]
    assert restored.files == ["bird_out/distribution-a-velo-v2.pptx"]
    pages = Presentation(original.parent / "distribution-a-velo-v2.pptx").slides
    assert any(s.text == "23 %" for s in pages[1].shapes if s.has_text_frame)
    assert any(ACTION in s.text for s in pages[2].shapes if s.has_text_frame)


def test_repair_cannot_replay_a_script_over_manual_changes(correction):
    ctx, original, calls = correction
    deck = Presentation(original)
    deck.slides[0].shapes.title.text = "Titre modifié dans PowerPoint"
    deck.save(original)
    edited = original.read_bytes()
    with pytest.raises(guard.ToolError, match="edit_office_file"):
        deckcode.run(None, {"replace": [_RATE, _MESSAGE]}, None, ctx)
    assert calls == [("18 %", "")]
    assert original.read_bytes() == edited and len(ctx.files) == 1
