"""The code canvas with Bird 35B (code review 10/12/2026, owner: « la partie code marche toujours très mal »): a real
brief for a page the model writes freely (the bar its own design meets, the facts of the preview frame, one rule on
data), the model's own template choice kept, a coding sampling profile, a cut reasoning that held a draft continued
from it, a new page that wrote no file asked once more, and a router fallback caused by a waking endpoint never kept
for the turn."""

from __future__ import annotations

import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.canvas import code as codefiles
from birds.canvas import codekit, turn
from birds.harness import models, reflexion, router
from birds.web import canvas_web

FREE = {"template": "none", "patterns": [], "apis": [], "free": True, "open": True}


# ------------------------------------------------------------------ the brief of a free page


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_free_page_gets_the_design_bar_and_the_previews_facts(lang):
    msg = codekit.context(FREE, lang)
    for fact in ("prefers-color-scheme", "4.5:1" if lang == "en" else "4,5:1", "getComputedStyle", "prompt()",
                 "performance.now()", "getFullYear()", "devicePixelRatio", "system-ui", "thead"):  # fmt: skip
        assert fact in msg, fact
    # the kit's own wording is not said of a page that has no kit
    assert "var(--ink)" not in msg and "le kit le garantit" not in msg and "kit.css" not in msg


def test_the_free_brief_has_the_same_sections_in_french_and_english():
    def heads(text):
        return [part.split("]")[0] for part in text.split("\n\n") if part.startswith("[")]

    fr, en = codekit.context(FREE, "fr"), codekit.context(FREE, "en")
    assert len(heads(fr)) == len(heads(en)) == 4  # free creation, quality, preview, reference
    assert len(fr.split("\n\n")) == len(en.split("\n\n"))


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_free_page_reading_an_api_is_told_one_rule_on_data(lang):
    msg = codekit.context({**FREE, "apis": ["frankfurter"]}, lang)
    assert "api.frankfurter.app" in msg and "try/catch" in msg
    assert ("Aperçu hors ligne : données d'exemple" if lang == "fr" else "Offline preview: sample data") in msg
    assert "Math.random" in msg  # never invented data shown as real
    # never also « no API » next to the API's own entry (live 10/12/2026: a bare fetch, then a random forecast)
    assert "script, API)" not in msg and "script, API" not in msg
    assert "génère ce dont" not in msg and "generate what the page" not in msg


def test_the_code_environment_no_longer_says_generate_what_the_page_needs():
    for lg in ("fr", "en"):
        env = models.CODE_ENV[lg]
        assert "try/catch" in env and "style.css" in env
        assert "génère" not in env and "generate" not in env


def test_the_code_environment_says_how_script_js_loads_three():
    # production, 17/12/2026: the three-file split and « import * as THREE from "three" » were both advertised, never
    # type="module": the model wrote a classic <script src="script.js"> around an import (docs/measures/game3d-…)
    for lg in ("fr", "en"):
        env = models.CODE_ENV[lg]
        at = env.index('import * as THREE from "three"')
        assert '<script type="module" src="script.js"></script>' in env[at:at + 140]
        assert ("sans import entre fichiers locaux" if lg == "fr" else "no import between local files") in env


def test_the_small_models_kit_context_is_unchanged_by_the_free_brief():
    kit = {"template": "game", "patterns": [], "apis": [], "free": False}
    msg = codekit.context(kit, "fr")
    assert "[Kit de Bird]" in msg and "[Qualité attendue]" not in msg and "[Aperçu de Bird]" not in msg


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_template_the_35b_chose_is_offered_in_the_free_brief_without_the_kits_wording(lang):
    kit = {"template": "landing", "patterns": [], "apis": [], "free": False, "open": True}
    msg = codekit.context(kit, lang)
    assert ("[Modèle « landing »]" if lang == "fr" else '[Template "landing"]') in msg
    assert ("jamais imposé" if lang == "fr" else "never imposed") in msg
    assert ("[Qualité attendue]" if lang == "fr" else "[Expected quality]") in msg
    # never the kit's brief in a free-code message (code review 10/12/2026): the template's own files may link it
    assert codekit._KIT[lang] not in msg and codekit._RULES[lang] not in msg
    brief = msg.split("```")[0] + msg.split("```")[-1]  # what Bird says, outside the template's files
    assert "kit.css" not in brief and "var(--ink)" not in brief


def test_the_free_reference_is_in_the_turns_language():
    en = codekit.context(FREE, "en")
    assert "[Reference]" in en and "[Référence]" not in en
    for french in ("Scripts en fin de body", "un seul <h1>", "Mise en page", "Contraste 4,5:1"):
        assert french not in en, french
    assert "Scripts at the end of body" in en and '<html lang="en">' in en
    fr = codekit.context(FREE, "fr")
    assert "Scripts en fin de body" in fr and "[Référence]" in fr


# ------------------------------------------------------------------ the creation message


def _plan(kit, mode="create", base=None):
    p = turn.Plan(mode, "code", "a0123456789ab", base, 1)
    p.kit = kit
    return p


def test_a_free_creation_asks_for_production_quality_and_an_explanation():
    msg = turn.turn_message(_plan(FREE), "Crée un kanban", "fr")
    assert "qualité production" in msg and "2 ou 3 phrases" in msg
    assert "```html index.html" in msg  # the same file format: parse_files unchanged
    en = turn.turn_message(_plan(FREE), "Make a kanban", "en")
    assert "Production quality" in en and "2 or 3 sentences" in en


def test_the_small_models_creation_message_is_byte_identical():
    kit = {"template": "game", "patterns": [], "apis": [], "free": False}
    msg = turn.turn_message(_plan(kit), "Crée un jeu", "fr")
    assert msg.startswith("Crée un jeu\n\n" + turn.SPEC["code"]["fr"])


def test_the_free_spec_keeps_the_file_format_parse_files_reads():
    answer = "```html index.html\n<!doctype html><h1>Kanban</h1>\n```\nUn kanban : ajoutez une carte."
    assert codefiles.parse_files(answer)["files"][0]["name"] == "index.html"


FETCH = [{"name": "index.html", "lang": "html",
          "text": "<script>fetch('https://api.frankfurter.app/latest?from=EUR')</script>"}]  # fmt: skip


def test_an_edit_of_a_free_page_keeps_the_previews_facts_and_its_apis_entry():
    base = {"kind": "code", "code": {"files": FETCH, "kit": {**FREE, "apis": ["frankfurter"]}}}
    msg = turn.turn_message(_plan(None, mode="patch", base=base), "Corrige cette erreur de l'aperçu : TypeError", "fr")
    assert "[Aperçu de Bird]" in msg and "[API frankfurter]" in msg and "données d'exemple" in msg


def test_the_apis_of_an_edit_are_the_models_choice_never_a_scan_of_the_page():
    # the page calls the host, the model chose no API: no entry is added from the code (code review 10/12/2026)
    base = {"kind": "code", "code": {"files": FETCH, "kit": {**FREE}}}
    msg = turn.turn_message(_plan(None, mode="patch", base=base), "ajoute un historique", "fr")
    assert "[Aperçu de Bird]" in msg and "[API" not in msg
    # at most MAX_APIS entries
    many = {**FREE, "apis": ["frankfurter", "open-meteo", "nager-date"]}
    assert codekit.api_context(many, "fr").count("[API ") == codekit.MAX_APIS


def test_an_edit_of_a_small_model_page_that_reads_an_api_is_unchanged():
    base = {"kind": "code", "code": {"files": FETCH, "kit": {"template": "converter", "apis": ["frankfurter"],
                                                             "free": False}}}  # fmt: skip
    msg = turn.turn_message(_plan(None, mode="patch", base=base), "ajoute un historique", "fr")
    assert "[Aperçu de Bird]" not in msg and "[API" not in msg
    assert codekit.edit_context(base["code"]["kit"], "fr") == ""


def test_an_edit_of_a_small_model_page_without_api_is_unchanged():
    page = [{"name": "index.html", "lang": "html", "text": "<h1>x</h1>"}]
    base = {"kind": "code", "code": {"files": page, "kit": {"template": "game", "free": False}}}
    msg = turn.turn_message(_plan(None, mode="patch", base=base), "ajoute un score", "fr")
    assert "[Aperçu de Bird]" not in msg and "[API" not in msg


# ------------------------------------------------------------------ the model's own template choice


def _agent(spec):
    return SimpleNamespace(llm=SimpleNamespace(model_spec=spec), tok=None, cfg=SimpleNamespace(cache_salt=None))


def _decided(monkeypatch, template, source):
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("model", "structured_outputs"))
    picked = codekit.Picked(template=template, patterns=["faq"] if template != "none" else [], source=source)
    monkeypatch.setattr(codekit, "decide", lambda *a, **k: picked)


def test_a_template_the_free_model_chose_is_offered_never_imposed(monkeypatch):
    _decided(monkeypatch, "landing", "model")
    kit = canvas_web.pick_kit(_agent(models.BIRD_35B), "Crée une landing page pour une boulangerie", "fr")
    assert kit["template"] == "landing" and kit["open"] is True and kit["free"] is False
    assert kit["patterns"] == ["faq"] and kit["source"] == "model"


def test_none_chosen_by_the_free_model_is_a_free_page(monkeypatch):
    _decided(monkeypatch, "none", "model")
    kit = canvas_web.pick_kit(_agent(models.BIRD_35B), "Crée un jeu 3D", "fr")
    assert kit["free"] is True and kit["template"] == "none" and not kit.get("forced_free")


@pytest.mark.parametrize("source", ["fallback", "hint"])
def test_the_rules_guess_never_gives_the_free_model_a_template(monkeypatch, source):
    _decided(monkeypatch, "landing", source)
    kit = canvas_web.pick_kit(_agent(models.BIRD_35B), "Crée une landing page", "fr")
    assert kit["free"] is True and kit["template"] == "none" and kit["patterns"] == []
    assert kit["forced_free"] is True and kit["source"] == source  # logged honestly


def test_an_open_page_with_its_own_design_gets_no_kit_css_and_one_on_the_kit_gets_it():
    p = turn.Plan("create", "code", None, None, 1)
    p.kit = {"template": "landing", "patterns": [], "apis": [], "free": False, "open": True}
    own = "```html index.html\n<!doctype html><html><head><style>" + "body{margin:0;color:#111}" * 10 + \
        "</style></head><body><h1>Pain</h1></body></html>\n```"  # fmt: skip
    doc = turn.compute_for(p, "landing", "fr")(own)
    assert not codekit.has_kit(codefiles.files_of(doc))
    kitted = "```html index.html\n<!doctype html><html><head></head><body><section class=\"hero\"><div " \
        "class=\"card\">Pain</div></section></body></html>\n```"  # fmt: skip
    assert codekit.has_kit(codefiles.files_of(turn.compute_for(p, "landing", "fr")(kitted)))


# ------------------------------------------------------------------ the coding sampling profile


def test_the_35b_has_a_coding_profile_without_presence_penalty():
    for thinking in (True, False):
        s = models.BIRD_35B.sampling_for(thinking, "code")
        assert s["presence_penalty"] == 0.0 and s["temperature"] == 0.6
    assert models.BIRD_35B.sampling_for(False)["presence_penalty"] == 1.5  # a chat answer keeps « plain »
    assert models.BIRD_35B.sampling_for(True, "unknown") == dict(models.BIRD_35B.sampling["thinking"])
    assert models.BIRD_35B_FAST.sampling_for(False, "code")["presence_penalty"] == 0.0
    assert models.BIRD_S_4B.sampling_for(False, "code") == {}


def test_a_code_canvas_agent_samples_as_code_and_a_deck_does_not():
    from birds.harness import Agent, Config, FakeClient
    from tests.test_web import _Tok

    base = Agent(FakeClient(["x"]), _Tok(), Config(workspace=Path(tempfile.mkdtemp())))
    code = turn.derive_agent(base, base.hooks, turn.sink_for([]), kind="code")
    deck = turn.derive_agent(base, base.hooks, turn.sink_for([]), kind="deck")
    assert code.cfg.sampling_task == "code" and deck.cfg.sampling_task == ""
    assert base.cfg.sampling_task == ""  # the turn's own agent is never changed


class _Spy:
    """A client that records the body fields of each generation (a 35B-like spec)."""

    model_spec = models.BIRD_35B

    def __init__(self, outputs):
        self.outputs, self.extras = list(outputs), []

    def generate(self, prompt, max_tokens, stop, *, on_token=None, on_status=None, deadline=None, extra=None,
                 cancel=None, think_limit=None):  # fmt: skip
        self.extras.append(dict(extra or {}))
        text = self.outputs.pop(0) if self.outputs else "ok"
        return {"text": text, "finish_reason": "stop", "prompt_tokens": 1, "completion_tokens": 1}


def test_every_generation_of_a_code_turn_carries_the_coding_profile():
    from birds.harness import Agent, Config
    from tests.test_web import _Tok

    for task, want in (("code", 0.0), ("", 1.5)):
        llm = _Spy(["```html index.html\n<h1>x</h1>\n```\nUne page."])
        agent = Agent(llm, _Tok(), Config(workspace=Path(tempfile.mkdtemp()), sampling_task=task, router="regex"))
        agent.run("crée une page", lang="fr")
        assert any("top_k" in e for e in llm.extras), llm.extras
        assert all(e.get("presence_penalty") == want for e in llm.extras if "top_k" in e), llm.extras


# ------------------------------------------------------------------ a cut reasoning that held a draft

DRAFT = ("<think>Plan : un jeu.\n```html index.html\n<!doctype html>\n<html><body><canvas id=c></canvas><script>\n"
         "const c = document.getElementById('c');\nlet score = 0; function loop(){ requestAnimationFrame(loop) }\n"
         "loop();")  # fmt: skip


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_cut_draft_is_continued_from_not_rewritten_from_memory(lang):
    closed = reflexion.close_text(DRAFT, "think_budget", lang, code=True)
    assert reflexion.CLOSE_DRAFT[lang] in closed and closed.endswith("\n</think>\n\n")
    # the draft's fence is closed before the note, so the note is never read as code
    assert codefiles.scan(closed.split(reflexion.CLOSE_DRAFT[lang])[0])[-1]["closed"]


DRAFT_LONG = DRAFT + "\n" + "\n".join(f"  // étape {i} : position, vitesse et collision du carré {i}" for i in range(500))


@pytest.mark.parametrize("free", [True, False])
def test_the_draft_note_is_for_the_free_coding_model_only(tmp_path, free):
    from birds.harness import Agent, Config, FakeClient
    from tests.test_reflexion import Tok

    llm = FakeClient([DRAFT_LONG, "```html index.html\n<h1>x</h1>\n```\nUn jeu."])
    cfg = Config(workspace=tmp_path, sampling_task="code", free_code=free, router="regex")
    run = Agent(llm, Tok(), cfg).run("Crée un jeu", lang="fr", reflexion="hirondelle")
    assert run.reflexion["cut"] == "think_budget"
    second = llm.prompts[1]
    if free:
        assert reflexion.CLOSE_DRAFT["fr"] in second
    else:  # Bird S 4B: the usual note, as before
        assert reflexion.CLOSE_DRAFT["fr"] not in second and reflexion.CLOSE["think_budget"]["fr"] in second


def test_a_cut_reasoning_without_a_draft_or_off_a_code_turn_keeps_the_usual_note():
    plain = "<think>Je compare les deux options. La première est plus simple. Je vais"
    assert reflexion.CLOSE["think_budget"]["fr"] in reflexion.close_text(plain, "think_budget", "fr", code=True)
    assert reflexion.CLOSE["think_budget"]["fr"] in reflexion.close_text(DRAFT, "think_budget", "fr")
    assert reflexion.CLOSE["repetition"]["fr"] in reflexion.close_text(DRAFT, "repetition", "fr", code=True)


# ------------------------------------------------------------------ a new page that wrote no file


def test_what_a_code_creation_held_instead_of_a_file_is_read_from_its_structure():
    assert codefiles.parse_files("```\n```") is None and codefiles.parse_files("```") is None
    assert canvas_web.empty_answer_why("```\n```") == "the answer held an empty code block"
    assert canvas_web.empty_answer_why("") == "the answer was empty"
    assert canvas_web.empty_answer_why('<tool_call>{"name": "web_search"') == \
        "the answer was a tool call instead of the page"  # fmt: skip
    assert canvas_web.empty_answer_why("Voici le jeu.") == "the answer held no code block"
    assert not canvas_web.real_prose("```\n```") and not canvas_web.real_prose("<tool_call>{}")
    assert canvas_web.real_prose("Une page web ne convient pas : c'est un script Python à lancer chez vous.")


GAME = "Crée un mini-jeu : attraper un carré qui bouge, avec un score et un chrono de 30 secondes"
PAGE = ("```html index.html\n<!doctype html><title>Attrape le carré</title><h1>Attrape le carré</h1>\n"
        "<canvas id=c></canvas><script>let score = 0;</script>\n```\nUn jeu : cliquez sur le carré.")  # fmt: skip


def _events(outputs, words=GAME, lang="fr", spec=models.BIRD_35B):
    from fastapi.testclient import TestClient

    from tests.test_canvas import _app, _chat

    app, llm = _app(outputs)
    llm.model_spec = spec  # the free-coding model (Bird 35B); None: the small model's path
    with TestClient(app) as client:
        return _chat(client, words, lang=lang), llm


def test_a_new_page_answered_with_an_empty_fence_is_asked_once_more():
    events, _ = _events(["```\n```", PAGE])
    final = [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]
    assert final, [e["type"] for e in events]
    assert any(f["name"] == "index.html" for f in final[-1]["doc"]["code"]["files"])
    answer = next(e for e in events if e["type"] == "answer")
    assert "```" not in answer["content"]


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_new_page_with_no_file_twice_says_so_and_offers_a_retry(lang):
    words = GAME if lang == "fr" else "Code a mini game in HTML: catch a moving square, with a score"
    events, _ = _events(["```\n```", "```\n```"], words=words, lang=lang)
    assert not [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]
    answer = next(e for e in events if e["type"] == "answer")
    said = canvas_web.CODE_CREATE_FAILED[lang]
    assert answer["content"].startswith(said) and "```" not in answer["content"]
    assert said == ("La page n'a pas pu être générée — réessayez." if lang == "fr"
                    else "The page could not be generated — try again.")  # fmt: skip
    chips = next((e["items"] for e in events if e["type"] == "suggestions" and e.get("source") == "harness"), None)
    assert chips and chips[0]["prompt"] == words


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_retry_chip_falls_back_to_the_original_request_when_it_cannot_be_resent_whole(lang):
    assert canvas_web.retry_chip("Crée un kanban", lang)["prompt"] == "Crée un kanban"
    for words in ("", "   ", "x " * 300):  # empty, or longer than a chip: never a cut request
        prompt = canvas_web.retry_chip(words, lang)["prompt"]
        assert prompt == canvas_web.RETRY_CHIP_FALLBACK[lang]
    assert ("ma demande" if lang == "fr" else "my request") in canvas_web.RETRY_CHIP_FALLBACK[lang]


def test_a_new_page_answered_with_prose_is_asked_once_for_the_file():
    # Replaces "the model's prose stands" (2026-12-11): this morning's pomodoro journey ended on a description of
    # the page with no code, shown as the result. A code turn with no file is asked once more, with the file contract.
    ask = "Voici un minuteur : un grand cadran, un bouton Démarrer et un compteur de sessions, sobre et lisible."
    events, llm = _events([ask, PAGE])
    final = [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]
    assert final and any(f["name"] == "index.html" for f in final[-1]["doc"]["code"]["files"])
    assert len(llm.prompts) == 2


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_new_page_described_twice_is_a_failure_said_plainly_never_the_description(lang):
    ask = "Voici un minuteur : un grand cadran, un bouton Démarrer et un compteur de sessions, sobre et lisible."
    words = GAME if lang == "fr" else "Code a mini game in HTML: catch a moving square, with a score"
    events, llm = _events([ask, ask], words=words, lang=lang)
    assert not [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]
    answer = next(e for e in events if e["type"] == "answer")
    assert answer["content"].startswith(canvas_web.CODE_CREATE_FAILED[lang]) and "cadran" not in answer["content"]


def test_the_small_models_empty_creation_is_not_retried():
    events, llm = _events(["```\n```", PAGE], spec=None)
    assert len(llm.prompts) == 1  # Bird S 4B: its canvas turn exactly as before
    assert not [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]


def test_a_creation_retried_is_never_read_as_patch_operations(monkeypatch):
    from birds.canvas import patch

    def boom(*a, **k):
        raise AssertionError("a creation has no base to patch")

    monkeypatch.setattr(patch, "parse_patch", boom)
    events, _ = _events(["```\n```", PAGE])
    assert [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]


# ------------------------------------------------------------------ a waking endpoint is not the turn's plan


def test_a_router_fallback_from_a_waking_endpoint_is_not_kept_for_the_turn(monkeypatch):
    calls = []

    def decide(*a, **k):
        calls.append(1)
        src = "fallback" if len(calls) == 1 else "model"
        return router.Decision([], "off", False, src, {"fallback": "waking"} if src == "fallback" else {})

    monkeypatch.setattr(router, "decide", decide)
    monkeypatch.setattr(router, "resolve_mode", lambda *a, **k: ("model", "structured_outputs"))
    monkeypatch.setattr(router, "log_meta", lambda d: {})
    agent = SimpleNamespace(cfg=SimpleNamespace(cache_salt=None, router_budget_s=3.0), llm=None, tok=None,
                            audit=SimpleNamespace(log=lambda *a, **k: None))  # fmt: skip
    monkeypatch.setattr(router, "available_names", lambda cfg, agent: [])
    monkeypatch.setattr(router, "file_job_base", lambda *a, **k: None)
    import time

    first = router.plan_turn(agent, "crée une page météo", [], attached=False, lang="fr", deadline=time.monotonic() + 60)
    assert first.decision.source == "fallback" and getattr(agent, "_router_memo", None) is None
    second = router.plan_turn(agent, "crée une page météo", [], attached=False, lang="fr", deadline=time.monotonic() + 60)
    assert second.decision.source == "model" and len(calls) == 2
    router.plan_turn(agent, "crée une page météo", [], attached=False, lang="fr", deadline=time.monotonic() + 60)
    assert len(calls) == 2  # a model's decision is kept for the turn, as before


def test_a_bad_answer_or_a_slow_one_is_still_kept_for_the_turn():
    def fb(why):
        return router.Decision([], "off", False, "fallback", {"fallback": why})

    for why in ("invalid_json", "timeout", "server"):  # the model's state for this turn: never asked twice
        assert not router.transient_fallback(fb(why)), why
    for why in ("waking", "endpoint_down", "unreachable"):  # the endpoint was not up
        assert router.transient_fallback(fb(why)), why


def test_a_waking_fallback_becomes_the_turns_plan_once_the_canvas_branch_is_chosen(monkeypatch):
    from birds.harness import Agent, Config, FakeClient
    from tests.test_web import _Tok

    calls = []

    def decide(*a, **k):
        calls.append(1)
        return router.Decision([], "off", False, "fallback", {"fallback": "waking"})

    monkeypatch.setattr(router, "decide", decide)
    monkeypatch.setattr(router, "resolve_mode", lambda *a, **k: ("model", "structured_outputs"))
    monkeypatch.setattr(router, "file_job_base", lambda *a, **k: None)
    import time

    base = Agent(FakeClient(["x"]), _Tok(), Config(workspace=Path(tempfile.mkdtemp())))
    plan = router.plan_turn(base, "crée une page", [], attached=False, lang="fr", deadline=time.monotonic() + 60)
    assert getattr(base, "_router_memo", None) is None  # not the turn's plan yet
    code = turn.derive_agent(base, base.hooks, turn.sink_for([]), kind="code")  # the canvas branch is chosen
    assert code._router_memo[1] is plan
    router.plan_turn(code, "crée une page", [], attached=False, lang="fr", deadline=time.monotonic() + 60)
    assert len(calls) == 1  # the canvas turn never asks again



def _loire(outputs, *, cuts=()):
    from fastapi.testclient import TestClient

    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_canvas import _chat
    from tests.test_canvas_code_cut import _Cut
    from tests.test_web import _Tok, settings

    llm = _Cut(outputs, cuts)
    llm.model_spec = models.BIRD_35B
    app = create_app(settings(), server_backend=HarnessBackend(llm, _Tok(), kind="completions", model="bird-test"))
    with TestClient(app) as client:
        events = _chat(client, "Crée un mini-site HTML fictif pour trois châteaux imaginaires", lang="fr", reflexion="hirondelle")
    answer = next(e for e in events if e["type"] == "answer")
    files = {f["name"]: f["text"] for e in events if e.get("phase") == "final" and e["type"] == "canvas"
             for f in e["doc"]["code"]["files"]}
    return answer, files, llm


LOIRE_HTML = '```html index.html\n<!DOCTYPE html><html><head><link rel="stylesheet" href="style.css"></head>\n' \
             '<body><h1>Les châteaux de la Loire</h1></body></html>\n```\n'
LOIRE_CSS = '```css style.css\nh1 { color: navy; }\n```'


def test_empty_after_think_budget_uses_last_call_for_the_files():
    answer, files, llm = _loire([DRAFT_LONG, "", LOIRE_HTML + LOIRE_CSS])
    assert len(llm.prompts) == 3 and "fichier" in llm.prompts[-1][-350:]
    assert set(files) == {"index.html", "style.css"}
    assert not answer["reflexion"]["summary"]


def test_empty_direct_attempt_stops_without_promoting_the_private_draft():
    answer, files, llm = _loire([DRAFT_LONG, "", "", PAGE])
    assert not files and len(llm.prompts) == 3
    assert not answer["reflexion"]["summary"]
    assert canvas_web.CODE_CREATE_FAILED["fr"] in answer["content"]


def test_cut_new_page_recovers_the_referenced_css():
    answer, files, llm = _loire(["<think>Site.</think>" + LOIRE_HTML, LOIRE_CSS], cuts={0})
    assert len(llm.prompts) == 2
    assert "châteaux de la Loire" in files["index.html"] and "navy" in files["style.css"]
    assert answer["reflexion"]["continued"] == 1
    assert "coupée" not in answer["content"]


@pytest.mark.parametrize("time_for_repair", [False, True])
def test_cut_new_page_preserves_html_and_warning_when_still_missing_css(monkeypatch, time_for_repair):
    if not time_for_repair:
        monkeypatch.setattr(canvas_web, "PAGE_FIX_MIN_SECONDS", 10**6)
    # A continuation and a separate, targeted request can both return prose.
    # Preserve the cut and the remaining HTML. Never loop on the missing style.
    replies = ["<think>Site.</think>" + LOIRE_HTML, "Terminé.", "<think>Style.</think>C’est prêt.", LOIRE_CSS]
    answer, files, llm = _loire(replies, cuts={0})
    assert len(llm.prompts) == (3 if time_for_repair else 2)
    if time_for_repair:
        assert "missing local files" in llm.prompts[-1] and "style.css" in llm.prompts[-1]
    assert set(files) == {"index.html"} and "châteaux de la Loire" in files["index.html"]
    assert "coupée" in answer["content"]
    assert not any(w.get("status") == "verified" for w in answer.get("widgets") or [])


def test_final_direct_file_attempt_can_itself_be_cut():
    answer, files, llm = _loire([DRAFT_LONG, "", LOIRE_HTML, LOIRE_CSS], cuts={2})
    assert len(llm.prompts) == 4 and set(files) == {"index.html", "style.css"}
    assert not answer["reflexion"]["summary"]
    assert answer["reflexion"]["continued"] == 1 and "coupée" not in answer["content"]


def test_cut_page_still_obeys_the_continuation_cap():
    from birds.harness import Agent

    outputs = ["<think>Site.</think>" + LOIRE_HTML + "```css style.css\nh1 {\n"]
    outputs.extend(f"--color-{i}: green;\n" for i in range(Agent.CONTINUE_MAX + 1))
    answer, files, llm = _loire(outputs, cuts=range(len(outputs)))
    assert len(llm.prompts) == Agent.CONTINUE_MAX + 1
    assert "châteaux de la Loire" in files["index.html"] and "coupée" in answer["content"]
    assert answer["reflexion"]["continued"] == Agent.CONTINUE_MAX
