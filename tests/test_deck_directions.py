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


@pytest.mark.parametrize(("cover", "theme"), [
    ("", "tide"),
    (" dans le style de Terres d’ocre de la galerie Bird", "dune"),
])
def test_native_chat_35b_prompt(tmp_path, monkeypatch, cover, theme):
    assert BIRD_35B_FAST.config()["agent_first"]
    calls = []
    monkeypatch.setattr(deckcode, "run", lambda *args: calls.append(args) or "No file saved.")
    code = "from birddeck import Deck\nd = Deck('Ventes')\nd.cover()\nd.save()"
    agent, llm = agent_for([call("make_deck", code=code), "Aucun fichier enregistré."], tmp_path, **RUNNER)
    agent.run("Prépare un PowerPoint pour le comité de direction sur les ventes du trimestre" + cover, lang="fr")
    first = llm.prompts[0]
    assert calls and "make_deck" in first["tools"] and "make_slides" not in first["tools"]
    prompt = first["messages"][-1]["content"]
    assert f'theme="{theme}"' in prompt and "point à trancher" in prompt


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


# The public labels come from the About page. Test the actual native tool hint, not just the matcher.
@pytest.mark.parametrize("fr,en,theme,motif", [
    ("Les forêts d’altitude", "Alpine forests", "alpine", "horizon"),
    ("La forme des fleurs", "Flower shapes", "orchid", "rosette"),
    ("Le verre en couleurs", "Coloured glass", "prism", "facets"),
    ("L’art de la gravure", "The art of engraving", "copper", "engraving"),
    ("Une saison au jardin", "A season in the garden", "modern", "orbit"),
    ("Terres d’ocre", "Ochre landscapes", "dune", "horizon"),
    ("Affiches en ville", "City posters", "signal", "none"),
    ("Jardins du littoral", "Coastal gardens", "lagoon", "horizon"),
])
def test_named_about_cover_reaches_native_writer(fr, en, theme, motif):
    from birds.canvas import birddeck

    assert birddeck.MOTIFS[theme] == motif
    for lang, words in [
        ("fr", f"Crée un PowerPoint sur les ventes dans le style de « {fr} » sur la page À propos."),
        ("en", f"Create a PowerPoint on sales using the “{en}” cover from Bird’s gallery."),
    ]:
        hint, tools = agentfirst.hint(words, False, lang, {"make_slides"}, deck=True)
        assert "make_deck" in tools
        assert f'theme="{theme}"' in hint and 'motif="auto"' in hint and 'layout="auto"' in hint
        assert hint.count("theme=") == 1 and fr not in hint and en not in hint
        assert ("tendance" if lang == "fr" else "trend") in hint
        assert 'theme="' not in deck_directions.suggest(words, lang, native=False)


@pytest.mark.parametrize("words", [
    "Crée un PowerPoint dans le style de Terres d’ocre.",
    "Crée une présentation sur les ventes sans la couverture Terres d’ocre de la galerie.",
    "Crée une présentation sur les Terres d’ocre de la galerie.",
    "Présente les ventes de la galerie, dans le style du musée.",
    "Crée un PowerPoint comme Terres d’ocre ou Affiches en ville dans la galerie.",
    "Crée un PowerPoint comme Terres d’ocre dans la galerie avec le thème night.",
    "Crée un PowerPoint comme Terres d’ocre dans la galerie avec un fond bleu.",
    "Édite mon PowerPoint dans le style de Terres d’ocre de la galerie.",
    "Create slides like Ochre landscapes in Bird's gallery, using my template.",
    "Create slides like Ochre landscapes in Bird's gallery, with brand colours.",
    "Prepare a deck, don't use the Ochre landscapes cover from the About page.",
])
def test_bare_titles_ambiguity_and_explicit_preferences_never_select_the_gallery(words):
    assert 'theme="dune"' not in deck_directions.suggest(words, "fr", native=True)


def test_about_request_stays_out_of_file_and_edit_contexts():
    request = "Crée une présentation comme Terres d'ocre dans la galerie Bird."
    assert 'theme="dune"' in deck_directions.suggest(request, "fr", native=True)
    for attached, office in ((True, False), (False, True)):
        hint, _ = agentfirst.hint(request, attached, "fr", {"make_slides"}, office=office, deck=True)
        assert 'theme="dune"' not in hint
