"""scripts/code_eval.py and code_session_eval.py measure what the app's users get (code review 10/12/2026): the Mode
Réflexion the app sends (« auto »), the level that really ran, and an endpoint that slept scored apart."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import code_eval as ce  # noqa: E402
import code_session_eval as cse  # noqa: E402


def test_the_eval_sends_auto_like_the_app_and_off_reproduces_the_first_baseline():
    assert ce.REFLEXION == "auto"
    assert ce.request_body("Crée un jeu")["reflexion"] == "auto"
    assert "reflexion" not in ce.request_body("Crée un jeu", reflexion="off")
    assert ce.request_body("x", {"aid": "a"}, "chouette") == {"messages": [{"role": "user", "content": "x"}],
                                                             "lang": "fr", "reflexion": "chouette",
                                                             "canvas": {"aid": "a"}}  # fmt: skip
    assert cse.send_body([{"role": "user", "content": "x"}], None)["reflexion"] == "auto"
    assert "reflexion" not in cse.send_body([], None, "off")


STREAM = [{"type": "user"}, {"type": "reflexion", "level": "chouette", "auto": True},
          {"type": "answer", "content": "ok", "reflexion": {"level": "chouette", "auto": True, "think_chars": 2400,
                                                             "budget_chars": 9600, "cut": None}}]  # fmt: skip


def test_the_level_that_ran_is_read_from_the_stream():
    got = ce.reflexion_of(STREAM)
    assert got == {"level": "chouette", "auto": True, "think_chars": 2400, "budget_chars": 9600, "cut": None}
    assert ce.reflexion_of([{"type": "answer", "content": "ok"}]) is None


def test_an_endpoint_asleep_is_infra_not_a_code_failure():
    assert ce.infra_of({"type": "error", "code": "waking"}) == "waking"
    assert ce.infra_of({"type": "error", "code": "bad_request"}) == ""
    assert ce.infra_of(None) == ""
    rows = [{"id": "a", "canvas": True, "check": {"renders": True, "design": 4}, "reflexion": {"level": "chouette"},
             "seconds": 20, "tokens": [1, 2]},
            {"id": "b", "canvas": False, "infra": "waking", "seconds": 136}]  # fmt: skip
    s = ce.summary(rows)
    assert s["canvas"] == "1/1" and s["infra"] == ["b"] and s["levels"] == {"chouette": 1}


def test_runs_asked_at_different_levels_are_not_compared():
    off = [{"id": "a", "asked": "off"}]
    auto = [{"id": "a", "asked": "auto", "reflexion": {"level": "chouette"}}]
    assert "different Mode Réflexion" in ce.comparable(off, auto)
    assert ce.comparable(auto, [dict(auto[0])]) == ""
    # the first baseline has no « asked »: a row without reasoning reads as « off »
    assert "different Mode Réflexion" in ce.comparable([{"id": "a"}], auto)
    other = [{"id": "a", "asked": "auto", "reflexion": {"level": "faucon"}}]
    assert "different levels" in ce.comparable(auto, other)


def test_a_legacy_baseline_is_compared_when_its_setting_is_stated():
    # code_eval_baseline_auto.json was run at « auto » before rows recorded « asked »: its rows ran reasoning
    legacy = [{"id": "a"}]  # it recorded neither its setting nor the level that ran
    auto = [{"id": "a", "asked": "auto", "reflexion": {"level": "chouette"}}]
    assert "different Mode Réflexion" in ce.comparable(legacy, auto)  # never guessed
    assert ce.comparable(legacy, auto, assume_legacy="auto") == ""
    # the statement applies to legacy rows only: a row that records its setting keeps it
    assert "different Mode Réflexion" in ce.comparable([{"id": "a", "asked": "off"}], auto, assume_legacy="auto")
    assert ce.asked_of({"id": "a"}) == "off" and ce.asked_of({"id": "a"}, "auto") == "auto"


def _page(js: str, html: str = "<h1>x</h1>") -> dict:
    return {"files": [{"name": "index.html", "lang": "html", "text": html + '<script src="script.js"></script>'},
                      {"name": "script.js", "lang": "js", "text": js}]}  # fmt: skip


def test_the_incidents_of_the_preview_are_read_in_the_page():
    bad = ce.preview_facts(_page(
        "const t = prompt('Titre ?'); ctx.fillStyle = 'var(--primary)'; let s = 0;\n"
        "setInterval(() => { s++; el.textContent = s + ' secondes'; }, 100);\n"
        "fetch('https://api.frankfurter.app/latest').catch(() => show(Math.random()));\n"
        "if (confirm('Supprimer ?')) remove();",
        "<h1>Chrono</h1><footer>© 2023 Atelier</footer>"))  # fmt: skip
    assert {k for k, v in bad.items() if v is False} == {"no_prompt", "no_css_var_in_js", "no_year_literal",
                                                         "real_time", "no_random_data", "offline_note",
                                                         "no_blocking_dialog"}  # fmt: skip
    good = ce.preview_facts(_page(
        "// prompt() asks nothing in the preview\nconst c = getComputedStyle(document.documentElement)"
        ".getPropertyValue('--accent'); ctx.fillStyle = c;\nconst t0 = performance.now();\n"
        "setInterval(() => tick(performance.now() - t0), 100);\n"
        "try { await fetch(url) } catch { note.textContent = 'Aperçu hors ligne : données d’exemple' }\n"
        "year.textContent = new Date().getFullYear();",
        "<h1>Chrono, 30 secondes</h1><footer>© <span id=year></span></footer><dialog></dialog>"))  # fmt: skip
    assert all(v is not False for v in good.values()), good
    assert good["real_time"] is True and good["offline_note"] is True


def test_a_fact_that_does_not_apply_is_not_scored():
    facts = ce.preview_facts(_page("const r = Math.random();", "<h1>Dés</h1>"))  # a game: no API, no timer
    assert facts["no_random_data"] is None and facts["real_time"] is None and facts["no_year_literal"] is None
    assert ce.preview_facts(None) == {}


def test_the_facts_cases_are_one_per_incident_in_french_and_english():
    ids = {c["id"] for c in ce.FACT_CASES}
    assert len(ids) == len(ce.FACT_CASES) == 12
    for c in ce.FACT_CASES:
        twin = c["id"][:-2] + ("en" if c["lang"] == "fr" else "fr")
        assert twin in ids and set(c["facts"]) <= set(ce.preview_facts(_page("")))
    assert ce.request_body("x", lang="en")["lang"] == "en"
    assert set(ce.SETS) == {"main", "facts"} and ce.SETS["main"] is ce.CASES
