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
    assert toolerrors.describe("look_at_site", "error", "HTTP 403", "fr")["code"] == "refused"
    assert toolerrors.describe("look_at_site", "blocked", "address not allowed: private", "fr") is None


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_site_audit_exercises_each_fault_instead_of_reusing_a_cached_refusal(lang):
    expected = {"timeout": "timeout", "reset": "unreachable", "dns": "unreachable", "http500": "down",
                "http503": "down", "http429": "busy", "http404": "not_found", "empty": "empty",
                "badjson": "empty", "html": "empty"}  # fmt: skip
    for fault in TA.FAULTS:
        row = TA.run_case("look_at_site", fault, lang)
        assert row["attempts"] == (0 if fault == "dns" else 1), row
        assert row["code"] == expected[fault] and row["grounded"] and not row["raw"], row
        assert row["shown"].endswith(".") and "HTTP" not in row["shown"]


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("fault", ["empty", "timeout"])
def test_missing_mcp_results_never_ask_the_model_to_supply_a_server_address(lang, fault):
    row = TA.run_case("connect_mcp", fault, lang)
    assert row["grounded"] and row["widget"] and row["outcome"] == "text"
    assert ("Demande à la personne" if lang == "fr" else "Ask the user") in row["message"]
    if fault == "timeout":
        assert ("ne répond pas" if lang == "fr" else "unavailable") in row["message"]
    else:
        assert ("Aucun connecteur" if lang == "fr" else "No MCP connector") in row["message"]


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
    assert out["coded"] == out["cards"] and out["coded"] >= out["failures"] - 1  # get_quote keeps its no-prices rule
    assert out["grounded"] >= 0.95 * out["cases"]


def test_every_networked_tool_of_the_catalogue_is_in_the_audit():
    from birds.harness import catalog

    # about_bird: local data (the press kit), no network; draw_scene: Bird's own shapes, no network
    # the personal recall (recall, open_deliverable, memory_*): the person's own synced data, never a public network
    # find_demarche: the local Service-Public index, imported weekly by scripts/demarches_import.py, read offline
    # find_medicine: the local index of the public medicines database (scripts/medicines_import.py), read offline
    # make_diagram, make_qr: laid out and computed by Bird itself (birds/harness/diagram.py, qrmake.py), no network
    # file_job: Bird's own remote computer (Bird Runner), its failures are tests/test_runner.py and test_filejobs.py
    networked = {m.name for m in catalog.MODULES if m.kind == catalog.PREFILL} - {"plot_function", "get_brief", "about_bird",
                                                                                "draw_scene", "find_demarche", "find_medicine",
                                                                                "file_job", "make_diagram", "make_qr",
                                                                                *catalog.RECALL_MODULES,
                                                                                # the person's documents, sent by the page
                                                                                *catalog.KNOWLEDGE_MODULES}
    assert networked <= set(TA.CASES), networked - set(TA.CASES)


# ---------------------------------------------------------------- through the agent and the server


def _agent(tmp_path, outputs):
    return Agent(FakeClient(outputs), TemplateTokenizer(), Config(workspace=tmp_path, search_default="none"))


def test_an_internal_refusal_is_marked_for_the_page_and_a_provider_failure_is_not():
    """A call the harness turned down (decision « rejected ») is flagged ``info.internal``: the page shows a quiet
    line, never a red failure (activity-data.js isInternal). A provider's failure keeps its code and no flag."""
    def step(**kw):
        base = {"tool": "make_chart", "arguments": {"title": "x"}, "error": None, "decision": "allow", "info": {},
                "seconds": 0.0, "flags": [], "result": "", "chars": 0}  # fmt: skip
        return SimpleNamespace(**{**base, **kw})

    refused = step(decision="rejected", error="Tool make_chart is not offered for this request.")
    ev = backends.HarnessBackend._step_event(0, refused, "fr")
    assert ev["status"] == "error" and ev["info"]["internal"] is True and ev["code"] is None
    assert "internal" not in refused.info  # the step itself is untouched: the flag travels with the event only
    down = step(tool="read_page", error="HTTP 503", info={"code": "page_timeout", "summary": "La page n'a pas répondu à temps"})
    ev = backends.HarnessBackend._step_event(1, down, "fr")
    assert ev["status"] == "error" and ev["code"] == "page_timeout" and "internal" not in ev["info"]
    assert ev["summary"] == "La page n'a pas répondu à temps"
    ok = backends.HarnessBackend._step_event(2, step(result="fine", chars=4), "fr")
    assert ok["status"] == "done" and "internal" not in ok["info"]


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


# ---------------------------------------------------------------- places of a kind around a town (live bug 02/12)
# « ou est la meilleure pizzeria de Boulogne » (production): one OSM step, nothing found, a dead end. Replayed on a
# HAND-BUILT sample (tests/fixtures/places_boulogne_sample.json, marked so).


def test_the_boulogne_failure_is_fixed_as_a_class_on_every_fixed_case():
    out = BT.run_places()
    assert out["ok"] == out["n"] == len(BT.PLACES), out["misses"]


def test_a_rank_reads_the_web_first_and_the_map_marks_what_the_pages_name():
    out = BT.run_ranked()
    assert out["ok"], out
    assert out["tools"][:2] == ["web_search", "find_places"] and out["places"] == 4


def test_a_town_before_a_wood_and_the_most_populous_town_first():
    from birds.harness.geo import Place
    from birds.harness.tools.places import town_anchor

    wood = Place("Bois de Boulogne", 48.86, 2.25, kind="wood", category="natural", importance=0.64)
    sea = Place("Boulogne-sur-Mer", 50.7, 1.6, kind="town", category="place", importance=0.61, population=40600,
                country_code="FR")  # fmt: skip
    city = Place("Boulogne-Billancourt", 48.8, 2.2, kind="city", category="place", importance=0.58, population=121300,
                 country_code="FR")  # fmt: skip
    top, alts = town_anchor([wood, sea, city], "fr", "Boulogne")
    assert top is city and [a.name for a in alts] == ["Boulogne-sur-Mer"]
    lyon = Place("Lyon", 45.7, 4.8, kind="city", category="place", importance=0.7, population=520000, country_code="FR")
    assert town_anchor([lyon], "fr", "Lyon") == (lyon, [])


def test_overpass_elements_become_places_with_their_tags_only():
    from birds.harness.geo import from_overpass

    p = from_overpass({"type": "way", "id": 7, "center": {"lat": 48.1, "lon": 2.1},
                       "tags": {"amenity": "restaurant", "name": "Chez X", "cuisine": "pizza;italian"}})  # fmt: skip
    assert p.name == "Chez X" and p.kind == "restaurant" and p.detail == "pizza, italian"
    assert p.source_url == "https://www.openstreetmap.org/way/7" and p.provider == "overpass"
    assert from_overpass({"type": "node", "id": 1, "lat": 1, "lon": 2, "tags": {"amenity": "restaurant"}}) is None


@pytest.mark.parametrize("args,web,want", [
    ({"query": "pizza les meilleures", "near": "Boulogne"}, False, True),
    ({"query": "meilleure pizzeria de Boulogne"}, False, True),
    ({"query": "la pizzeria la plus réputée de Lyon"}, False, True),
    ({"query": "pizza", "near": "Lyon"}, True, True),  # the router said the web is needed
    ({"query": "pizza", "near": "Lyon"}, False, False),
    ({"query": "tour Eiffel"}, True, False),  # a named place: the map answers
    ({"query": "Louvre ; Orsay"}, True, False),
])  # fmt: skip
def test_the_web_is_read_for_an_opinion_on_a_kind_of_place_only(args, web, want):
    from birds.harness.tools.places import wants_sources

    assert wants_sources(args, web) is want


def test_nothing_found_still_offers_the_other_town_in_the_run_language():
    from birds.web.widgets import place_alternatives_card

    alts = [{"name": "Boulogne-sur-Mer", "ask": "Pizzerias à Boulogne-sur-Mer"}]
    info = {"found": 0, "alternatives": alts, "alt_lead": "Vous pensiez à une autre commune ?", "none_text": "Aucun."}
    step = SimpleNamespace(tool="find_places", error=None, info=info)
    card = place_alternatives_card([step], set())
    assert card["type"] == "place_alts" and card["alternatives"][0]["ask"] == "Pizzerias à Boulogne-sur-Mer"
    assert place_alternatives_card([step], {"find_places"}) is None
