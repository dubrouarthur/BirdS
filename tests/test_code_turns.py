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


def test_the_small_models_kit_context_is_unchanged_by_the_free_brief():
    kit = {"template": "game", "patterns": [], "apis": [], "free": False}
    msg = codekit.context(kit, "fr")
    assert "[Kit de Bird]" in msg and "[Qualité attendue]" not in msg and "[Aperçu de Bird]" not in msg


def test_a_template_the_35b_chose_keeps_the_kit_and_gets_the_previews_facts():
    msg = codekit.context({"template": "landing", "patterns": [], "apis": [], "free": False, "open": True}, "fr")
    assert "[Kit de Bird]" in msg and "[Modèle « landing »]" in msg and "[Aperçu de Bird]" in msg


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


def test_an_edit_of_a_free_page_keeps_the_previews_facts_and_its_apis_entry():
    page = [{"name": "index.html", "lang": "html",
             "text": "<script>fetch('https://api.frankfurter.app/latest?from=EUR')</script>"}]  # fmt: skip
    base = {"kind": "code", "code": {"files": page, "kit": {**FREE}}}
    msg = turn.turn_message(_plan(None, mode="patch", base=base), "Corrige cette erreur de l'aperçu : TypeError", "fr")
    assert "[Aperçu de Bird]" in msg and "[API frankfurter]" in msg and "données d'exemple" in msg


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


def _events(outputs, words=GAME, lang="fr"):
    from fastapi.testclient import TestClient

    from tests.test_canvas import _app, _chat

    app, llm = _app(outputs)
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
    said = "Je n'ai pas pu écrire la page cette fois." if lang == "fr" else "I could not write the page this time."
    assert answer["content"].startswith(said) and "```" not in answer["content"]
    chips = next((e["items"] for e in events if e["type"] == "suggestions" and e.get("source") == "harness"), None)
    assert chips and chips[0]["prompt"] == words


def test_a_new_page_answered_with_prose_keeps_the_models_reason_after_the_retry():
    why = "Je ne peux pas en faire une page : c'est un programme à installer sur un serveur."
    events, _ = _events([why, why])
    answer = next(e for e in events if e["type"] == "answer")
    assert "programme à installer" in answer["content"]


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


def test_a_bad_answer_fallback_is_still_kept_for_the_turn():
    d = router.Decision([], "off", False, "fallback", {"fallback": "invalid_json"})
    assert not router.transient_fallback(d)
    assert router.transient_fallback(router.Decision([], "off", False, "fallback", {"fallback": "timeout"}))

