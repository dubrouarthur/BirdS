"""Reliability of the data tools (audit of 02/12/2026, docs/measures/tools-audit-2026-12-02.md): calm coded failures,
one retry where it is safe, no crash on a dead page, the « unavailable » card, the arguments a small model writes,
and two modules made when the router decides two. No network: transports are mocked, providers are never imitated."""

from __future__ import annotations

import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from birds.harness import Agent, Config, Context, FakeClient, geo, guard, toolerrors
from birds.harness import agent as A
from birds.harness import router as R
from birds.harness.template import TemplateTokenizer
from birds.web import backends
from birds.web.widgets import build_widgets, unavailable_card

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_tools as BT  # noqa: E402
import tools_audit as TA  # noqa: E402


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    geo.POLICY.reset()
    monkeypatch.setattr(geo.POLICY, "sleep", lambda s: None)
    monkeypatch.setattr(guard, "resolve", lambda h: ["93.184.216.34"])
    R._cache.clear()
    yield
    geo.POLICY.reset()
    R._cache.clear()


# ---------------------------------------------------------------- the codes and sentences


@pytest.mark.parametrize("msg,code", [
    ("HTTP 503", "down"), ("HTTP 500", "down"), ("HTTP 429", "busy"),
    ("the service is busy (HTTP 429): try again in a minute", "busy"),
    ("the service could not be reached (ConnectError)", "unreachable"),
    ("the service could not be reached (ReadTimeout)", "timeout"), ("the service took too long to answer", "timeout"),
    ("cannot resolve host: api.example.org", "unreachable"), ("the service returned invalid JSON", "bad_answer"),
    ("content type not allowed: text/html", "bad_answer"), ("lookup limit of this answer reached", "limit"),
    ("Eurostat returned no data for this request", "empty"), ("the ECB file holds no rate", "bad_answer"),
    ("the map service is unavailable right now, try again in a moment", "unreachable"),
])  # fmt: skip
def test_provider_failures_get_a_calm_code(msg, code):
    assert toolerrors.classify("error", msg) == code


@pytest.mark.parametrize("msg", [
    "commune is empty: ask the user which French commune", "no prices for Bitcoin; say so, invent none",
    "host denied: metadata", "address not allowed (private, loopback, link-local or reserved): x",
    "redirect to another site refused", "scheme not allowed: file",
])  # fmt: skip
def test_instructions_and_policy_refusals_keep_their_own_words(msg):
    assert toolerrors.describe("get_weather", "error", msg, "fr") is None


def test_a_404_is_an_outage_for_a_data_api_and_a_missing_page_for_read_page():
    assert toolerrors.describe("get_weather", "error", "HTTP 404", "fr")["code"] == "down"
    assert toolerrors.describe("read_page", "error", "HTTP 404", "fr")["code"] == "not_found"
    assert toolerrors.describe("read_page", "error", "HTTP 403", "fr")["code"] == "refused"


def test_every_code_has_a_sentence_in_both_languages_and_the_model_may_not_invent():
    for tool in toolerrors.NETWORK_TOOLS:
        for code in toolerrors.CODES:
            fr, en = toolerrors.summary(tool, code, "fr"), toolerrors.summary(tool, code, "en")
            assert fr.endswith(".") and en.endswith(".") and "HTTP" not in fr + en and fr != en
            assert "N'invente aucune donnée" in toolerrors.model_text(tool, code, "fr")
            assert "Invent no data" in toolerrors.model_text(tool, code, "en")


def test_tools_outside_the_data_tools_are_left_alone():
    assert toolerrors.describe("make_slides", "error", "HTTP 503", "fr") is None
    assert toolerrors.describe("read_file", "error", "the service could not be reached", "fr") is None


# ---------------------------------------------------------------- transport: retries and crashes


class Count(httpx.BaseTransport):
    def __init__(self, fault):
        self.fault, self.calls = fault, 0

    def handle_request(self, request):
        self.calls += 1
        if self.fault == "reset":
            raise httpx.ConnectError("reset", request=request)
        if self.fault == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(int(self.fault), headers={"content-type": "text/plain"}, content=b"x", request=request)


def _ctx(t: httpx.BaseTransport, lang: str = "fr") -> Context:
    cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, pin_dns=False)
    return Context(config=cfg, http=httpx.Client(transport=t), lang=lang)


@pytest.mark.parametrize("fault,calls", [("reset", 2), ("503", 2), ("500", 2), ("timeout", 1), ("429", 1), ("404", 1)])
def test_geo_lookups_retry_once_on_a_reset_or_a_5xx_never_after_a_timeout(fault, calls):
    t = Count(fault)
    with pytest.raises(guard.ToolError):
        geo.get_json(_ctx(t), "https://api.example.org/x?q=1", count=False)
    assert t.calls == calls


@pytest.mark.parametrize("fault", ["reset", "timeout"])
def test_a_page_that_never_answers_is_a_calm_error_not_a_crash(fault):
    with pytest.raises(guard.ToolError, match="could not be reached"):
        guard.fetch(_ctx(Count(fault)), "https://example.org/page")


def test_the_fault_matrix_holds_no_crash_and_no_raw_message():
    out = BT.run_faults("fr")
    assert out["crash"] == 0 and out["raw_shown"] == 0
    assert out["coded"] == out["cards"] and out["coded"] >= out["failures"] - 1  # read_page's DNS stays a policy word
    assert out["grounded"] >= 0.95 * out["cases"]


def test_every_networked_tool_of_the_catalogue_is_in_the_audit():
    from birds.harness import catalog

    networked = {m.name for m in catalog.MODULES if m.kind == catalog.PREFILL} - {"plot_function", "get_brief"}
    assert networked <= set(TA.CASES), networked - set(TA.CASES)


# ---------------------------------------------------------------- through the agent and the server


def _agent(tmp_path, outputs):
    return Agent(FakeClient(outputs), TemplateTokenizer(), Config(workspace=tmp_path, search_default="none"))


def test_a_provider_outage_reaches_the_model_as_a_rule_and_the_page_as_a_calm_card(tmp_path, monkeypatch):
    def down(args, ctx):
        raise guard.ToolError("HTTP 503")

    monkeypatch.setitem(A.TOOLS, "get_weather", down)
    run = _agent(tmp_path, ["La météo ne répond pas pour le moment."]).run("météo à Lyon demain")
    (step,) = [s for s in run.steps if s.tool == "get_weather"]
    assert step.error == "HTTP 503" and step.info["code"] == "tool_down" and step.info["retry"] is True
    assert step.info["summary"] == "La météo est en panne de son côté : réessayez un peu plus tard."
    assert "N'invente aucune donnée" in step.result or "N'invente" in step.result
    ev = backends.HarnessBackend._step_event(0, step, "fr")
    assert ev["summary"] == step.info["summary"] and ev["status"] == "error" and ev["code"] == "tool_down"
    cards = build_widgets(run.steps, "météo à Lyon demain", "fr", datetime.now(UTC), b"x")
    (card,) = [w for w in cards if w["type"] == "unavailable"]
    assert card == {"type": "unavailable", "tool": "get_weather", "code": "down", "what": "La météo",
                    "summary": step.info["summary"], "retry": True, "ask": "météo à Lyon demain"}  # fmt: skip


def test_a_dns_failure_is_an_outage_not_a_security_refusal(tmp_path, monkeypatch):
    def nodns(args, ctx):
        raise guard.Blocked("cannot resolve host: api.met.no")

    monkeypatch.setitem(A.TOOLS, "get_weather", nodns)
    run = _agent(tmp_path, ["Indisponible."]).run("météo à Lyon demain")
    (step,) = [s for s in run.steps if s.tool == "get_weather"]
    assert step.decision == "allow" and step.info["code"] == "tool_unreachable"
    assert "security" not in step.result


def test_no_unavailable_card_when_another_call_of_the_tool_succeeded_or_for_an_instruction():
    ok = SimpleNamespace(tool="get_weather", error=None, info={"widget": {"type": "weather"}})
    bad = SimpleNamespace(tool="get_weather", error="HTTP 503",
                          info={"code": "tool_down", "summary": "La météo est en panne.", "retry": True})  # fmt: skip
    assert unavailable_card([ok, bad], "météo", {"get_weather"}, "fr") is None
    assert unavailable_card([bad], "météo", set(), "fr")["retry"] is True
    plain = SimpleNamespace(tool="water_quality", error="commune is empty", info={})
    assert unavailable_card([plain], "eau", set(), "fr") is None
    assert unavailable_card([bad], "", set(), "fr")["retry"] is False  # no words to send again


# ---------------------------------------------------------------- arguments and two modules


@pytest.mark.parametrize("tool,text,raw,want", BT.ARGS)
def test_arguments_as_a_small_router_writes_them(tool, text, raw, want):
    obj = {"modules": [{"tool": tool, "args": raw}], "agent": "off", "needs_web": False}
    d, _, _ = R.validate(obj, text, context="", names=None, attached=False, lang=A.detect_lang(text))
    got = d.get(tool)
    if want is None:
        assert got is None
    else:
        assert got is not None and BT._same(got.args, want), got and got.args


def test_two_modules_decided_by_the_router_are_both_made():
    out = BT.run_multi()
    assert out["ok"] == out["n"] == len(BT.MULTI) and out["made_modules"] == out["wanted_modules"]


def test_the_parsers_alone_never_start_a_second_module(tmp_path, monkeypatch):
    made = []
    monkeypatch.setitem(A.TOOLS, "get_weather", lambda a, c: made.append("get_weather") or "ok")
    monkeypatch.setitem(A.TOOLS, "convert_currency", lambda a, c: made.append("convert_currency") or "ok")
    _agent(tmp_path, ["Voici."]).run("quel temps à Nantes jeudi, et convertis 200 dollars en euros")
    assert len(made) <= 1  # regex mode (scripted client): one prefilled call, as before


def test_the_demo_shows_the_unavailable_card_only_on_its_explicit_phrase():
    assert backends.pick_scenario("/demo source indisponible : météo à Lyon demain") == "tooldown"
    assert backends.pick_scenario("simulate a source outage") == "tooldown"
    assert backends.pick_scenario("la source est indisponible ?") != "tooldown"
