"""What the reader sees without the notes. Native PPTX checks stay advisory."""

import io
import json

import pytest
from pptx import Presentation

from birds.canvas.birddeck import Deck
from birds.harness import deckrender


@pytest.fixture
def sparse(tmp_path):
    deck = Deck("Distribution vélo", lang="fr", folder=str(tmp_path))
    deck.cover()
    deck.bullets("Le délai de retrait diminue", ["Rapidité", "Service"],
                 notes="Le délai moyen est passé de 42 à 26 minutes.")
    deck.bullets("La demande se déplace", ["La demande se déplace"],
                 notes="En avril, 32 % des retraits sont faits après 18 h.")
    deck.save()
    return (tmp_path / "out.pptx").read_bytes(), json.loads((tmp_path / "deck.json").read_text())


def _advice(package, prompt, **kwargs):
    raw, manifest = package
    advice = []
    assert not deckrender.check(raw, manifest, [], prompt, suggestions=advice, **kwargs)
    return " ".join(advice)


@pytest.mark.parametrize("prompt", [
    "Fais 3 slides détaillées. Délai de retrait de 42 à 26 minutes et 32 % des retraits après 18 h.",
    "Prepare 3 detailed slides. Collection time fell from 42 to 26 minutes. 32% of pickups are after 6 pm.",
])
def test_hidden_evidence_and_label_only_pages_prompt_optional_targeted_advice(sparse, prompt):
    pptx = Presentation(io.BytesIO(sparse[0]))
    assert len(pptx.slides) == 3 and "42" in pptx.slides[1].notes_slide.notes_text_frame.text
    assert all("42" not in shape.text for shape in pptx.slides[1].shapes if shape.has_text_frame)
    advice = _advice(sparse, prompt)
    assert "only in speaker notes" in advice and "slides 2, 3" in advice
    assert "Distribution" not in advice and "Rapidité" not in advice


def test_label_diagnosis_is_independent_of_requested_figures(sparse):
    advice = _advice(sparse, "Crée 3 slides détaillées.")
    assert "slides 2, 3" in advice and "speaker notes" not in advice


@pytest.mark.parametrize("prompt", [
    "Fais une présentation très courte en 3 slides avec 42 minutes dans les notes.",
    "Create 3 slides with minimal text, 42 minutes in speaker notes.",
    "Translate this presentation into French. Preserve all 3 slides.",
    "Reprends ces 3 slides mot pour mot.",
])
def test_respect_brief_and_existing_decks(sparse, prompt):
    assert not _advice(sparse, prompt)
    assert not _advice(sparse, "Modifie la couverture.", previous=sparse[1])


def test_concise_evidence_in_body_or_table_counts_even_when_repeated_in_notes(tmp_path):
    deck = Deck("Distribution vélo", lang="fr", folder=str(tmp_path))
    deck.cover()
    deck.table("Le service s'accélère", ["Période", "Retrait"], [["Avant", "42 min"], ["Après", "26 min"]],
               notes="Le délai moyen était de 42 minutes.")
    deck.bullets("Après 18 h", ["32 % des retraits"], notes="Le soir représente 32 % du total.")
    deck.save()
    package = (tmp_path / "out.pptx").read_bytes(), json.loads((tmp_path / "deck.json").read_text())
    assert not _advice(package, "Crée 3 slides. 42 minutes avant, 26 minutes après et 32 % le soir.")


def test_native_agent_can_gather_the_missing_subject_before_writing(tmp_path, monkeypatch):
    from birds.harness import deckcode
    from birds.harness.agent import TOOLS
    from tests.test_agent_first import agent_for, call
    from tests.test_native_office_routing import RUNNER

    def lookup(args, ctx):
        ctx.step_info = {"found": 1, "widget": {"type": "entity", "title": args["name"]}}
        return "Fiche du monument, avec son histoire."

    monkeypatch.setitem(TOOLS, "lookup_entity", lookup)
    monkeypatch.setattr(deckcode, "run", lambda *a: "Built: monuments.pptx")
    agent, model = agent_for([call("lookup_entity", name="Tour Eiffel"), call("lookup_entity", name="Arc de triomphe"),
                              call("make_deck", code="d.save()"), "Voici le fichier."], tmp_path, **RUNNER)
    run = agent.run("Fais une présentation sur la tour Eiffel et l’Arc de triomphe.", lang="fr")
    assert [s.tool for s in run.steps] == ["lookup_entity", "lookup_entity", "make_deck"]
    first = next(m["content"] for m in model.prompts[1]["messages"] if m["role"] == "tool")
    assert "requested points" in first and "permitted sources" in first


@pytest.mark.parametrize(("brief", "title", "label", "caveat"), [
    ("Use only these facts. 38% of respondents prefer an evening session. Current members only.",
     "Evening sessions are the leading preference", "of respondents prefer an evening session", "Current members only"),
    ("Utilise seulement ces données. 38 % des membres préfèrent le soir. Sondage réservé aux membres.",
     "Le soir arrive en tête", "des membres préfèrent le soir", "Sondage réservé aux membres"),
])
def test_one_survey_share_does_not_establish_a_ranking(tmp_path, brief, title, label, caveat):
    def render(headline):
        deck = Deck("Horaires", folder=str(tmp_path))
        deck.cover()
        deck.big_number("38 %", label, title=headline, context=caveat)
        deck.save()
        return (tmp_path / "out.pptx").read_bytes(), json.loads((tmp_path / "deck.json").read_text())

    sample = render(title)
    error, = deckrender.check(*sample, [], brief, suggestions=[])
    assert "slide 2" in error and "ranking" in error and "38" in error
    for request in (brief + " " + title, "Translate this deck."):
        _advice(sample, request)
    other_shares = brief + " 32% morning. 30% noon."
    assert not any("ranking" in issue for issue in deckrender.check(*sample, [], other_shares, suggestions=[]))
    _advice(sample, brief, previous=sample[1])
    _advice(sample, brief, attached=True)
    _advice(render("Horaires"), brief)


def test_qwen_receives_the_native_depth_instructions(monkeypatch):
    from tests.test_engine_execute import Backend, world
    from tests.test_native_office_routing import ASK, RUNNER

    monkeypatch.setattr(Backend, "config", RUNNER)
    _, executor, _, rec = world(["make_slides"], ASK, mode="work-docs")
    tool = next(t for t in executor.tools(rec) if t.name == "make_deck")
    assert "without a speaker" in tool.description and "short or visual brief" in tool.description
    assert "explain why" in tool.description and "never an invented figure" in tool.description
