"""Creation-only narrative suggestions at each model boundary. All inference is scripted."""
import pytest

from birds.canvas import deck_directions, progressive, turn
from birds.harness import agentfirst, crew_native, deckcode
from birds.harness.models import BIRD_35B_FAST, BIRD_S_4B
from birds.web import office_turn
from tests.test_agent_first import agent_for, call
from tests.test_atelier_turn import scenario  # noqa: F401
from tests.test_crew_native import SLIDES, SOURCES, Brief, setup
from tests.test_native_office_routing import RUNNER
from tests.test_office_turn import _agent, _request, _set_relay


@pytest.mark.parametrize("subject,theme,method", [
    ("le chiffre d’affaires", "tide", "chart"), ("une feuille de route", "copper", "roadmap"),
    ("l'histoire d’un château", "print", "timeline"), ("une architecture logicielle", "prism", "flow"),
    ("la cuisine", "dune", "steps"), ("le climat", "alpine", "custom"),
    ("les sacs de luxe", "linen", "image_text"), ("une carte de chaleur", "iris", "heatmap"),
    ("un bilan avant/après", "citron", "dumbbell"), ("la musique", "rosewood", "two_columns"),
])
def test_distinct_approaches_dont_echo_the_subject(subject, theme, method):
    note = deck_directions.suggest("Crée un diaporama sur " + subject + " pour ClientPrivé.", "fr", native=True)
    assert f'theme="{theme}"' in note and f"d.{method}" in note
    assert "ClientPrivé" not in note and len(note) < 460
    assert f"d.{method}(" in deckcode.GUIDE


@pytest.mark.parametrize("words", [
    "Reprends la formation dans le fichier joint.", "Respecte la charte du musée.",
    "Use my template for a sales deck.", "Revise the training slides.", "Crée un diaporama sur la mode sans images.",
    "Fais un PowerPoint à partir de ventes.xlsx", "Review the existing roadmap.",
])
def test_no_assumption_on_edits_and_supplied_layouts(words):
    assert not deck_directions.suggest(words, "fr", native=True)


def test_user_style_wins_and_no_hint_on_file_turns():
    prompt = "Prépare une présentation sur les ventes avec le fond bleu."
    note = deck_directions.suggest(prompt, "fr", native=True)
    assert "tendance" in note and "theme=" not in note
    for attached, office in ((True, False), (False, True)):
        hint, _ = agentfirst.hint(prompt, attached, "fr", {"make_slides"}, office=office, deck=True)
        assert "tendance" not in hint


def test_native_chat_35b_prompt(tmp_path, monkeypatch):
    assert BIRD_35B_FAST.config()["agent_first"]
    calls = []
    monkeypatch.setattr(deckcode, "run", lambda *args: calls.append(args) or "No file saved.")
    code = "from birddeck import Deck\nd = Deck('Ventes')\nd.cover()\nd.save()"
    agent, llm = agent_for([call("make_deck", code=code), "Aucun fichier enregistré."], tmp_path, **RUNNER)
    agent.run("Prépare un PowerPoint pour le comité de direction sur les ventes du trimestre", lang="fr")
    first = llm.prompts[0]
    assert calls and "make_deck" in first["tools"] and "make_slides" not in first["tools"]
    prompt = first["messages"][-1]["content"]
    assert 'theme="tide"' in prompt and "point à trancher" in prompt


@pytest.mark.parametrize("redo", [False, True])
def test_canvas_4b_receives_narrative_without_python_on_creation(redo, monkeypatch):
    assert not BIRD_S_4B.config()["agent_first"]
    words = "Create a training deck for beginners."
    env = progressive.Env(None, None, "en", words, "deck", "x", lambda event: None,
                          lambda *_: None, redo=redo)
    pipeline = progressive.Pipeline(env)
    prompts = []
    monkeypatch.setattr(pipeline, "generate", lambda text, *_: prompts.append(text) or "")
    pipeline.plan()
    p = turn.Plan("create", "deck", "x", redo=redo)
    for prompt in [prompts[0], turn.turn_message(p, words, "en")]:
        assert ("practice task" in prompt) == (not redo)
        assert ("For beginners" in prompt) == (not redo)
        assert 'theme="orchid"' not in prompt and "d.steps" not in prompt
    assert "practice task" not in turn.turn_message(p, words, "en", attached=True)


def test_team_preserves_approved_plan(tmp_path):
    crew, _ = setup(tmp_path, lambda *_: "")
    brief = Brief("make_slides", crew.instr, sources=SOURCES, n_slides=4)
    assert crew.plan.edited
    assert "Piste facultative" not in crew_native.Writer(crew, brief, SLIDES, SOURCES).instruction
    crew.plan = None
    instructions = crew_native.Writer(crew, brief, SLIDES, SOURCES).instruction
    assert "tournants" in instructions and "Exactly 4 slides" in instructions


def test_qwen_office_prompt(scenario, tmp_path, monkeypatch):  # noqa: F811
    args, spec, _, ws = scenario
    _set_relay(args["state"], "bird-35b")
    args = {k: v for k, v in args.items() if k not in ("projects", "token", "history")}
    args.update(request=_request(), agent=_agent(tmp_path), prompt="Crée une présentation sur la tour Eiffel.",
                subject="make_deck")
    monkeypatch.setattr(office_turn, "OfficeWorkspace", lambda *a, **kw: ws)
    assert office_turn.drive(**args) is not None
    assert 'theme="print"' in spec["system_prompt"] and "d.timeline" in spec["system_prompt"]


def test_qwen_mcp_receives_native_layout_signatures(monkeypatch):
    from tests.test_engine_execute import Backend, world

    monkeypatch.setattr(Backend, "config", RUNNER)
    _, executor, _, rec = world(["make_slides"], "Crée un PowerPoint avec un Gantt.", mode="work-docs")
    tool = next(t for t in executor.tools(rec) if t.name == "make_deck")
    for method in ["d.flow(", "d.roadmap(", "d.heatmap(", "d.dumbbell("]:
        assert method in tool.description
