"""Office pilot policy and the point after which no fallback can be safe."""
import threading
from types import SimpleNamespace as Obj

import pytest

from birds.harness.agent import Run, Step
from birds.harness.config import Config
from birds.harness.llm import Cancelled
from birds.web import atelier_turn, office_turn
from birds.web.backends import ChatRequest
from birds.web.studio import identity
from birds.web.workspace_access import Grant
from birds.workshop import engine, relay
from birds.workshop.workspace import WorkspaceError
from tests.test_atelier_turn import OWNER, scenario  # noqa: F401

PROMPT = "Crée une présentation sur la tour Eiffel."


@pytest.mark.parametrize(("brief", "writer"), [
    (PROMPT, "make_deck"), ("Prépare une prez sur Paris.", "make_deck"),
    ("Prépare un PowerPoint avec des photos libres de droits.", "make_deck"),
    ("Fais-moi 7 slides sur la musique", "make_deck"),
    ("Rédige un document Word qui explique comment fonctionnent les marées", "make_word"),
    ("Fais un document sur la CSRD", "make_word"), ("Create a Word report about water", "make_word"),
    ("Comment créer une présentation PowerPoint ?", None),
    ("Ne fais pas de présentation sur la tour Eiffel", None),
    ("Crée un Word et un PowerPoint sur Oslo", office_turn.PAIR),
    ("Prépare une présentation PowerPoint et une note Word sur le T3. "
     "Mets les indicateurs dans un tableau pour la note.", office_turn.PAIR),
    ("Prépare une présentation PowerPoint et une note Word sur le T3. "
     "Insère une synthèse chiffrée dans la note.", office_turn.PAIR),
    ("Crée un Word ou un PowerPoint sur Oslo", None),
    ("Fais un site web sur PowerPoint", None), ("Prépare un PDF et un document Word", None),
    ("Fais une présentation puis envoie le rapport", None), ("Prépare un tableau Excel", None),
])
def test_standalone_brief(brief, writer):
    assert office_turn.subject_for(brief, "fr") == writer


def test_server_binds_the_same_user_and_switches(monkeypatch):
    monkeypatch.setenv("BIRD_ATELIER", "owner")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier:owner")
    monkeypatch.setenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT", atelier_turn.ENVIRONMENT)
    user = Obj(user_id=OWNER[5:], email="test@example.org")
    monkeypatch.setattr(identity, "current", lambda _: user)
    settings = Obj(admin_emails=set())
    req = Obj(app=Obj(state=object()))
    grant = Grant(user.user_id, "plus", limit=3)
    assert atelier_turn.bind(req, settings, grant=grant) is None
    settings.admin_emails.add(user.email)
    assert not hasattr(atelier_turn.bind(req, settings, grant=grant), "office")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier:owner,work-docs:owner")
    monkeypatch.setattr(office_turn, "drive", lambda **kw: kw)
    assert atelier_turn.bind(req, settings, grant=Grant(user.user_id, "free")) is None
    capability = atelier_turn.bind(req, settings, grant=grant)
    run = capability.office()
    assert run == {"owner": OWNER, "state": req.app.state, "settings": settings, "get_manager": capability.manager}
    monkeypatch.setattr(atelier_turn, "manager_for", lambda _: Obj(cap=9, fleet_cap=8))
    assert run["get_manager"]().cap == 3
    settings.admin_emails.clear()
    monkeypatch.setenv("BIRD_ATELIER", "1")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier,work-docs:owner")
    assert not hasattr(atelier_turn.bind(req, settings, grant=grant), "office")
    user.user_id = None
    assert atelier_turn.bind(req, settings, grant=grant) is None


def _set_relay(state, profile):
    env = {"BIRD_MODEL_35B_BASE_URL": "https://full.invalid/v1", "BIRD_MODEL_35B": "org/full-model",
           "BIRD_MODEL_35B_FAST_BASE_URL": "https://fast.invalid/v1", "BIRD_MODEL_35B_FAST": "fast-alias",
           "BIRD_ENGINE_PROFILE": profile}
    cfg = relay.config_from(env, b"a" * 32)
    gateway = relay.Relay(cfg, relay.Counters(None), upstream=lambda: None)
    state.engine_relay = lambda: gateway


@pytest.mark.parametrize(("profile", "other"), [("bird-35b", "bird-35b-fast"), ("bird-35b-fast", "bird-35b")])
def test_chat_and_relay_must_use_the_same_canonical_profile(scenario, monkeypatch, profile, other):  # noqa: F811
    state = scenario[0]["state"]
    _set_relay(state, profile)
    monkeypatch.setenv("BIRD_ATELIER", "1")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier,work-docs:owner")
    monkeypatch.setenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT", atelier_turn.ENVIRONMENT)
    user = Obj(user_id=OWNER[5:], email="test@example.org")
    monkeypatch.setattr(identity, "current", lambda _: user)
    settings = Obj(admin_emails={user.email})
    req = Obj(app=Obj(state=state))
    grant = Grant(user.user_id, "pro")
    for key in (other, "bird-s-4b", state.engine_relay().served):
        assert atelier_turn.bind(req, settings, model_key=key, grant=grant) is None
    assert callable(atelier_turn.bind(req, settings, model_key=profile, grant=grant).office)
    settings.admin_emails.clear()
    bound = atelier_turn.bind(req, settings, model_key=profile, grant=grant)
    assert callable(bound) and not hasattr(bound, "office")
    user.user_id = None
    assert atelier_turn.bind(req, settings, model_key=profile, grant=grant) is None


def _request(**opts):
    return ChatRequest(messages=[{"role": "user", "content": PROMPT}],
                       atelier_turn=Obj(office=lambda **kw: pytest.fail("unexpected launch")), **opts)


def _agent(tmp_path):
    config = Config(workspace=tmp_path, agent_first=True, runner_url="https://runner.invalid", runner_token="test")
    return Obj(cfg=config, _allowed=lambda: {"make_slides", "calculator", "lookup_entity", "web_search", "read_page"})


@pytest.mark.parametrize("opts", [
    {"runner_ask": True}, {"agent": "off"}, {"agent_flow": "plan"}, {"made": [{"name": "prior.pptx"}]},
    {"canvas": {"title": "current"}}, {"notes": {"scope": "conversation", "items": {"data": "private"}}},
    {"notes": {"scope": "project", "items": {}}}, {"connectors": {"items": [1]}}, {"knowledge": object()},
    {"personal": {"project": "private"}}, {"attachments": [{"name": "data.xls"}]}, {"studio": {"id": 1}},
])
def test_no_loss_of_context_or_consent(tmp_path, opts):
    ctx = Obj(cancel=threading.Event())
    assert office_turn.attempt(_agent(tmp_path), _request(**opts), ctx, PROMPT, "fr") is None


def test_stop_during_preparation_cannot_launch_a_second_writer(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_AGENT_FIRST", "1")
    monkeypatch.setenv("BIRD_DECK_NATIVE", "1")
    req = _request(runner_ask=False)
    ctx = Obj(cancel=threading.Event())
    req.atelier_turn.office = lambda **kw: ctx.cancel.set()
    with pytest.raises(Cancelled):
        office_turn.attempt(_agent(tmp_path), req, ctx, PROMPT, "fr")


def test_public_tools_are_not_offered_for_closed_requests(tmp_path):
    def tools(prompt, search=None):
        return office_turn._tools(_agent(tmp_path), "make_deck", prompt, _request(search=search))[0]

    limited = {"make_slides", "calculator"}
    assert tools(PROMPT) == limited | {"web_search", "read_page", "lookup_entity"}
    assert tools(PROMPT + " Sans internet.") == limited
    assert tools(PROMPT, {"sources": "academic", "depth": "fast"}) == limited


@pytest.mark.parametrize(("detail", "reason"), [("cap", "cap"), ("fleet", "fleet"), ("private", "unavailable")])
def test_office_capacity_fallback_trace(scenario, tmp_path, monkeypatch, detail, reason):  # noqa: F811
    args, spec, db, ws = scenario
    args = {k: v for k, v in args.items() if k not in ("projects", "token", "history")}
    args.update(request=_request(), agent=_agent(tmp_path), prompt=PROMPT, subject="make_deck")
    traces = []

    def failed_target():
        raise WorkspaceError("unavailable", detail)

    ws.target = failed_target
    monkeypatch.setattr(office_turn, "OfficeWorkspace", lambda *a, **kw: ws)
    monkeypatch.setattr(atelier_turn, "_trace", lambda *args, **kw: traces.append(args))
    assert office_turn.drive(**args) is None and not spec
    assert traces == [("office_machine", "fallback", reason)]


def test_missing_account_manager_does_not_retry_with_deployment_defaults(scenario, tmp_path, monkeypatch):  # noqa: F811
    args, spec, _, _ = scenario
    args = {k: v for k, v in args.items() if k not in ("projects", "token", "history")}
    args.update(request=_request(), agent=_agent(tmp_path), prompt=PROMPT, subject="make_deck")
    seen = []
    monkeypatch.setattr(atelier_turn, "manager_for", lambda _: pytest.fail("unscoped manager"))
    assert office_turn.drive(**args, get_manager=lambda: seen.append(True)) is None
    assert seen == [True] and not spec


def test_stopped_before_office_start_is_not_a_fallback(scenario, tmp_path, monkeypatch):  # noqa: F811
    args, spec, _, _ = scenario
    args = {k: v for k, v in args.items() if k not in ("projects", "token", "history")}
    args.update(request=_request(), agent=_agent(tmp_path), prompt=PROMPT, subject="make_deck")
    args["ctx"].cancel.set()
    traces = []
    monkeypatch.setattr(atelier_turn, "_trace", lambda *args, **kw: traces.append(args))
    assert office_turn.drive(**args) is None and not spec
    assert traces == [("office_init", "cancelled", "stopped")]


@pytest.mark.parametrize("phase", ["unverified", "upload", "launch", "broken_stream"])
def test_only_prelaunch_failure_can_return_none(scenario, tmp_path, monkeypatch, phase):  # noqa: F811
    args, spec, db, ws = scenario
    args = {k: v for k, v in args.items() if k not in ("projects", "token", "history")}
    args.update(request=_request(), agent=_agent(tmp_path), prompt=PROMPT, subject="make_deck")
    monkeypatch.setattr(office_turn, "OfficeWorkspace", lambda *a, **kw: ws)
    calls = []

    def fail(*a, **kw):
        calls.append(phase)
        raise WorkspaceError("down")

    if phase == "unverified":
        monkeypatch.setattr(engine, "available", lambda _: {"verified": False})
    elif phase == "upload":
        monkeypatch.setattr(office_turn.runner, "put_file", fail)
    elif phase == "launch":
        ws.start = fail
    else:
        ws.read = fail
    run = office_turn.drive(**args)
    if phase in ("unverified", "upload"):
        assert not spec and run is None
    else:
        assert spec and run.report["engine_failure"] and run.report["engine_mode"] == "work-docs"
        assert not run.files and calls == [phase]


@pytest.mark.parametrize(("lang", "question"), [
    ("fr", "Le budget est disponible ?"), ("fr", "Avez-vous un fichier à télécharger ?"),
    ("fr", "Pour le fichier budget.docx, préférez-vous un résumé ?"),
    ("fr", "Votre présentation est-elle prête, ou dois-je partir des chiffres ?"),
    ("fr", "Quelle version de la présentation est prête, la première ou la seconde ?"),
    ("en", "If the file is ready, can you upload it?"),
    ("en", "Is your deck ready, or should I start from the figures?"),
    ("en", "Do you have a file to download?"),
])
def test_clarifications_stay_intact(lang, question):
    run = Run(answer=question)
    office_turn._no_delivery(run, lang)
    assert run.answer == question and not run.report.get("atelier_incomplete")
    assert run.report["awaiting_input"]


@pytest.mark.parametrize(("lang", "claim", "note"), [
    ("fr", "La présentation est prête, veux-tu aussi le PDF ?", "Aucun fichier"),
    ("fr", "Voici la présentation prête à télécharger — souhaitez-vous une autre version ?", "Aucun fichier"),
    ("en", "Your PowerPoint is ready, would you like a PDF too?", "No file"),
    ("en", "Here is your Word document; should I send a PDF as well?", "No file"),
])
def test_follow_up_offer_cannot_turn_a_delivery_claim_into_a_question(tmp_path, lang, claim, note):
    run = Run(answer="18 % = 432 000 €. " + claim)
    office_turn._check_delivery(run, office_turn.PAIR, tmp_path, 100, lang)
    assert run.report["atelier_incomplete"] and not run.report.get("awaiting_input")
    assert claim not in run.answer and note in run.answer and "18 % = 432 000 €." in run.answer


def test_an_offer_after_a_false_success_does_not_count_as_a_clarifying_question():
    run = Run(answer="Le document est prêt. Le budget disponible atteint 8 M€. Voulez-vous une autre version ?")
    office_turn._no_delivery(run, "fr")
    assert run.report["atelier_incomplete"] and not run.report.get("awaiting_input")
    assert "est prêt" not in run.answer and "budget disponible atteint 8 M€" in run.answer
    assert "Aucun fichier" in run.answer


@pytest.mark.parametrize(("subject", "files", "lang", "claim", "notice"), [
    ("make_word", {"related.pdf": b"pdf"}, "fr", "Le Word est prêt.", "Le fichier Word manque."),
    ("make_deck", {"deck.pptx": b""}, "en", "The deck is ready.", "The PowerPoint file is empty."),
    (office_turn.PAIR, {"deck.pptx": b"deck"}, "fr", "Les deux fichiers sont prêts.", "Le fichier Word manque."),
    (office_turn.PAIR, {"note.docx": b"note"}, "en", "Both files are available.", "The PowerPoint file is missing."),
    ("make_deck", {"deck.pptx": b"first", "deck-v2.pptx": b"too large"}, "fr", "Voici la nouvelle version.",
     "Le fichier PowerPoint est trop volumineux"),
])
def test_chat_delivery_checks_each_requested_format_and_latest_version(tmp_path, subject, files, lang, claim, notice):
    dest = tmp_path / "bird_out"
    dest.mkdir()
    run = Run(answer=claim + " 18 % = 432 000 €.")
    for name, data in files.items():
        (dest / name).write_bytes(data)
        run.files.append("bird_out/" + name)
    office_turn._check_delivery(run, subject, tmp_path, 5, lang)
    assert run.report["atelier_incomplete"]
    assert notice in run.answer and claim not in run.answer
    assert "18 % = 432 000 €." in run.answer


def test_engine_answer_is_preserved_when_both_formats_are_present(tmp_path):
    (tmp_path / "bird_out").mkdir()
    run = Run(answer="Les deux fichiers sont prêts.", files=["bird_out/x.docx", "bird_out/y.pptx"])
    for rel in run.files:
        (tmp_path / rel).write_bytes(b"abcde")
    office_turn._check_delivery(run, office_turn.PAIR, tmp_path, 5, "fr")
    assert not run.report and run.answer == "Les deux fichiers sont prêts."


@pytest.mark.parametrize(("lang", "claim", "meta", "warning"), [
    ("fr", "Présentation vérifiée, aucun défaut.", {"defects": 2, "checked": True}, "2 points à vérifier"),
    ("en", "All checks passed.", {"defects": 1}, "1 item to review"),
    ("fr", "Toutes les vérifications ont réussi.", {"checked": False}, "n’a pas pu être vérifiée"),
    ("fr", "La mise en page a été vérifiée.", {"checked": False}, "n’a pas pu être vérifiée"),
    ("en", "No layout issues.", {"checked": False}, "could not be verified"),
])
@pytest.mark.parametrize("repair", [False, True])
def test_latest_file_controls_quality_notice(tmp_path, lang, claim, meta, warning, repair):
    root = tmp_path / "bird_out"
    root.mkdir()
    answer = claim + " 18 % = 432 000 €."
    run = Run(answer=answer, stop_reason="answer")
    versions = [("x.pptx", meta)]
    if repair:
        versions.append(("x-v2.pptx", {"checked": True, "defects": 0}))
    for name, result in versions:
        (root / name).write_bytes(b"deck")
        run.files.append("bird_out/" + name)
        run.steps.append(Step(len(run.steps), "make_deck", {}, info={"deck": {"file": name, **result}}))
    run.steps.append(Step(len(run.steps), "calculate", {}))
    files = run.files.copy()
    office_turn._check_delivery(run, "make_deck", tmp_path, 100, lang)
    assert run.files == files and run.stop_reason == "answer" and not run.report.get("atelier_incomplete")
    if repair:
        assert run.answer == answer and not run.report
    else:
        assert run.report["office_quality_warning"] and warning in run.answer
        assert claim not in run.answer and "18 % = 432 000 €." in run.answer


@pytest.mark.parametrize("detail", [
    "Trois graphiques se chevauchent, mais le reste du document est vérifié.",
    "Not all checks passed.",
    "No layout issues on slide 1, but the chart on slide 3 is cut off.",
    "Si toutes les vérifications ont réussi, téléchargez le fichier.",
    "Les ventes progressent de 18 %, sans erreur de calcul.",
    "I cannot confirm that all checks passed.",
])
def test_quality_notice_preserves_qualified_or_negative_verdicts(detail):
    assert office_turn._without_clean_verdicts(f"**All checks passed.**\n{detail}") == detail


def test_unusable_latest_document_does_not_confirm_a_previous_version(tmp_path):
    (tmp_path / "bird_out").mkdir()
    (tmp_path / "bird_out/x.docx").write_bytes(b"earlier")
    run = Run(answer="La nouvelle version a été créée.", files=["bird_out/x.docx"],
              report={"office_delivery_issues": {"make_word": "empty"}})
    office_turn._check_delivery(run, "make_word", tmp_path, 100, "fr")
    assert run.answer == "Le fichier Word est vide."
    assert run.report["atelier_incomplete"] and run.files == ["bird_out/x.docx"]


@pytest.mark.parametrize("repair", [False, True])
def test_last_verified_edit_wins_across_office_tools_and_optional_search(tmp_path, repair):
    dest = tmp_path / "bird_out"
    dest.mkdir()
    (dest / "x.docx").write_bytes(b"first")
    answer = "The corrected version is ready."
    run = Run(answer=answer, files=["bird_out/x.docx"], steps=[
        Step(0, "edit_office_file", {}, info={"office": {"file": "x.docx"}}),
        Step(1, "run_office_script", {}, error="engine_tool"),
        Step(2, "read_attachment", {}),
    ])
    if repair:
        (dest / "x-v2.docx").write_bytes(b"second")
        run.files.append("bird_out/x-v2.docx")
        run.steps.append(Step(3, "edit_office_file", {}, info={"office": {"file": "x-v2.docx"}}))
    run.steps.append(Step(4, "read_page", {}, error="engine_tool"))
    office_turn._check_delivery(run, "make_word", tmp_path, 100, "en")
    if repair:
        assert run.answer == answer and not run.report.get("atelier_incomplete")
    else:
        assert run.report["atelier_incomplete"] and answer not in run.answer
        assert "latest change to the Word file failed" in run.answer
        assert run.files == ["bird_out/x.docx"]


@pytest.mark.parametrize("mode", ["atelier", "work-docs"])
def test_full_session_uses_relay_profile_and_ignores_paused_fast(scenario, tmp_path, monkeypatch, mode):  # noqa: F811
    args, spec, db, ws = scenario
    _set_relay(args["state"], "bird-35b")
    args["state"].hosted = Obj(status={"bird-35b-fast": Obj(value="down", clock=lambda: 60, at=50, ttl=30)})
    create = db.create_session
    sessions = []
    compose = office_turn.voice.compose
    profiles = []

    def capture_voice(*args, **kwargs):
        profiles.append(kwargs.get("model"))
        return compose(*args, **kwargs)

    monkeypatch.setattr(office_turn.voice, "compose", capture_voice)

    def capture(record):
        sessions.append((record["mode"], record["model"]))
        create(record)

    monkeypatch.setattr(db, "create_session", capture)
    if mode == "work-docs":
        args = {k: v for k, v in args.items() if k not in ("projects", "token", "history")}
        args.update(request=_request(), agent=_agent(tmp_path), prompt=PROMPT, subject="make_deck")
        monkeypatch.setattr(office_turn, "OfficeWorkspace", lambda *a, **kw: ws)
        assert office_turn.drive(**args) is not None
    else:
        assert atelier_turn.drive(**args) is not None
    assert spec and sessions == [(mode, "bird-35b")]
    assert profiles == ["bird-35b"]


@pytest.mark.parametrize("profile", ["bird-35b-fast", "bird-35b"])
def test_no_machine_charge_while_model_is_known_down(scenario, monkeypatch, profile):  # noqa: F811
    args, spec, *_ = scenario
    _set_relay(args["state"], profile)
    status = Obj(value="down", clock=lambda: 60, at=50, ttl=30)
    args["state"].hosted = Obj(status={profile: status})
    monkeypatch.setattr(atelier_turn, "manager_for", lambda _: pytest.fail("unnecessary VM"))
    assert atelier_turn.drive(**args) is None and not spec
    status.at = 10
    assert not atelier_turn.services(args["state"])[2]


def test_relay_usage_reaches_chat_meter():
    run = Run()
    atelier_turn.record_usage(run, {"prompt": 200, "completion": 8, "cached": 40})
    assert run.report["cached_tokens"] == 40
    assert run.report["prompt_tokens"] == 200 and run.report["completion_tokens"] == 8


def test_review_signals_the_observed_repetition_without_copying_document_text():
    from birds.harness.office_feedback import review

    note = review({"slides": [
        {"title": "Commandes en hausse"}, {"title": "  COMMANDES  EN HAUSSE."},
        {"title": "Décision", "boxes": [{"text": "Valider la décision pour avril."}]},
    ]})
    assert "Slides 1 and 2 repeat" in note and "without specifying" in note
    assert "Commandes" not in note and "avril" not in note
    assert "without specifying" in review({"blocks": [{"text": "Confirmer la décision."}]})
    assert "without specifying" not in review({"blocks": [{"text": "Confirmer la décision de recruter."}]})
    assert "repeat a title" not in review({"slides": [{"title": "Hausse"}, {"title": "Ralentissement"}]})


def test_native_chart_feedback_changes_after_fixing_the_actual_presentation(tmp_path):
    import json

    from pptx import Presentation

    from birds.canvas.birddeck import Deck
    from birds.harness.office_feedback import review

    def compose(message, source):
        deck = Deck("Trafic ferroviaire", folder=str(tmp_path))
        deck.cover()
        deck.chart("Le trafic double", "column", ["Mai", "Juin"], {"Trajets": [21, 42]},
                   message=message, source=source)
        deck.save(sources_slide=False)
        actual = Presentation(tmp_path / "out.pptx")
        chart = next(s.chart for s in actual.slides[1].shapes if s.has_chart)
        assert tuple(chart.series[0].values) == (21, 42)
        return json.loads((tmp_path / "deck.json").read_text(encoding="utf-8"))

    first = compose("Le trafic double.", None)
    feedback = review(first, new_deck=True)
    assert "Chart slides [2]" in feedback and "Slides [2] repeat" in feedback
    assert "trafic" not in feedback and "Trajets" not in feedback
    assert "Chart slides" not in review(first)  # a scoped edit preserves unrelated slides
    revised = compose("Il y a 21 trajets supplémentaires en juin.", "Relevé de fréquentation")
    assert "Chart slides" not in review(revised, new_deck=True)
    assert "repeat" not in review(revised, new_deck=True).split("Check the full request")[0]


def test_alternating_grids_are_flagged_as_advice_only_on_new_decks():
    from birds.harness.office_feedback import review

    slides = [{"layout": kind} for kind in ("cover", "bullets", "kpis", "two_columns", "kpis")]
    manifest = {"slides": slides}
    assert "labelled diagram" in review(manifest, new_deck=True)
    assert "labelled diagram" not in review(manifest)
    slides[2]["charts"] = 1  # a layout can already contain an editable chart
    assert "labelled diagram" not in review(manifest, new_deck=True)
