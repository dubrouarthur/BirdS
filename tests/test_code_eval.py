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
