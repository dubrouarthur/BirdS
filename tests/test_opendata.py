"""Open-data tools (birds/harness/tools/opendata), their routing (catalogue, grounding, veto, parsers) and cards.

The tools run on provider answers recorded live by ``scripts/opendata_live.py --demo`` (birds/web/demo_data/
opendata.json): no network here. The HTTP path is checked with a fake ``guard.fetch_bytes``.
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import pytest

from birds.harness import Config, Context, catalog, guard, opendata_intents, opendata_route
from birds.harness import router as R
from birds.harness.guard import Blocked, ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS
from birds.harness.tools.opendata import http as odhttp
from birds.web import demo_widgets, opendata_demo, opendata_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_opendata as OD  # noqa: E402


def _ctx(lang="fr", today=None):
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = demo_widgets.recorded
    if today:
        ctx.today = today
    return ctx


def _run(tool, args, lang="fr", today=None):
    ctx = _ctx(lang, today)
    text = OPENDATA_TOOLS[tool](dict(args), ctx)
    return text, ctx


def _ask(q, lang="fr"):
    got = next(i for i in opendata_intents.detect(q, False, lang) if i.args)
    return got.tool, got.args


# ---------------------------------------------------------------- tools on recorded answers


def test_month_of_holidays_and_working_days_from_calendrier_api_gouv():
    text, ctx = _run(*_ask("jours fériés de mai 2027"))
    w = ctx.step_info["widget"]
    assert w["type"] == "calendar" and w["mode"] == "month" and w["year"] == 2027 and w["month"] == 5
    assert [h["name"] for h in w["holidays"]] == ["1er mai", "Ascension", "8 mai", "Lundi de Pentecôte"]
    assert w["counts"]["workdays"] == 19 and w["counts"]["workable"] == 22
    assert "calendrier.api.gouv.fr" in w["source"]["url"] and w["license"]["label"]
    assert "19 jours ouvrés" in text


def test_a_country_s_holidays_come_from_nager_date():
    _, ctx = _run(*_ask("public holidays in Germany in 2027", "en"), lang="en")
    w = ctx.step_info["widget"]
    assert w["zone"]["code"] == "DE" and w["mode"] == "year" and len(w["holidays"]) >= 9
    assert "nager" in w["source"]["url"].lower()


@pytest.mark.parametrize(
    "ask,label,series",
    [
        ("le chômage en France et en Allemagne depuis 2015", "Eurostat", ["France", "Allemagne"]),
        ("PIB de la France et du Japon depuis 2010", "Banque mondiale", ["France", "Japon"]),
        ("population de Roubaix depuis 1968", "Insee", ["Roubaix"]),
    ],
)
def test_official_series_are_drawn_with_their_source_dataset_and_licence(ask, label, series):
    text, ctx = _run(*_ask(ask))
    (spec,) = ctx.charts
    assert spec["source"] == "data" and spec["type"] == "line" and spec["columns"][1:] == series
    src = spec["data_source"]
    assert label.lower() in src["label"].lower() and src["url"].startswith("https://") and src["license"]
    assert len(spec["rows"]) >= 8 and all(isinstance(v, (int, float)) or v is None for r in spec["rows"] for v in r[1:])
    assert "Ne redessine pas le graphique" in text  # the model comments the trend, the chart is already drawn


def test_tenders_scholarly_works_and_a_doi():
    _, ctx = _run(*_ask("appels d'offres maintenance informatique"))
    w = ctx.step_info["widget"]
    assert w["type"] == "tenders" and w["items"] and all(i["url"].startswith("https://") for i in w["items"])
    assert "BOAMP" in w["source"]["label"] and w["license"]["url"].startswith("https://")
    _, ctx = _run(*_ask("articles scientifiques sur les batteries sodium-ion"))
    w = ctx.step_info["widget"]
    assert w["type"] == "papers" and w["source"]["label"] == "OpenAlex" and len(w["items"]) == 6
    assert all(i["title"] and i["year"] for i in w["items"])
    _, ctx = _run(*_ask("vérifie ce DOI 10.1038/nature14539"))
    w = ctx.step_info["widget"]
    assert w["mode"] == "doi" and w["found"] and w["items"][0]["title"] == "Deep learning"


def test_a_commune_and_a_normalised_address():
    _, ctx = _run(*_ask("code postal de Roubaix"))
    c = ctx.step_info["widget"]["communes"][0]
    assert c["name"] == "Roubaix" and c["code"] == "59512" and "59100" in c["postcodes"]
    _, ctx = _run(*_ask("normalise cette adresse : 20 av de segur paris"))
    w = ctx.step_info["widget"]
    assert w["mode"] == "address" and "Ségur" in w["address"]["line1"] and "75007" in w["address"]["line2"]


def test_a_city_of_the_world_gazetteer_outside_france_is_not_a_commune():
    # merge of open-apis with data-analysis: « population de Canberra » (a data_earlier "no") started find_commune
    for q in ("Quelle est la population de Canberra ?", "population d'Ottawa", "code postal de Canberra"):
        assert not opendata_intents.commune(q), q
    for q, name in (("population de Lille", "Lille"), ("code postal de Saint-Denis", "Saint-Denis")):
        assert opendata_intents.commune(q).args["name"] == name


def test_an_entity_not_recorded_is_a_missing_page_never_invented():
    text, ctx = _run("lookup_entity", {"name": "Zorglub Industries"})
    assert ctx.step_info["found"] == 0 and "n'invente rien" in text


def test_no_entry_with_web_search_on_steers_to_the_web_not_to_a_dead_end():
    """« qui est Arthur Dubrou » (live, 02/12/2026): no Wikipedia entry ended the answer. With a search engine, the
    step carries the query the HARNESS runs itself (person.py, agent.auto_web_query); the tool text is plain data,
    with no instruction inside the external-data block (it would read as one « not to follow »: audit F3)."""
    for lang in ("fr", "en"):
        ctx = _ctx(lang)
        ctx.search = object()  # a search engine is configured on this deployment
        text = OPENDATA_TOOLS["lookup_entity"]({"name": "Zorglub Industries"}, ctx)
        assert ctx.step_info["found"] == 0 and ctx.step_info["web_query"] == "Zorglub Industries"
        assert "Zorglub Industries" in text and "web_search" not in text and "appelle" not in text


# ---------------------------------------------------------------- the HTTP path: hosts, cap, cache, retries


class _Fetch:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, http, cfg, url, **kw):
        self.calls.append(url)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        body, hdrs = a
        return 200, "application/json", json.dumps(body).encode(), hdrs


@pytest.fixture
def live_ctx(monkeypatch):
    from birds.harness import geo

    monkeypatch.setattr(geo.POLICY, "wait_turn", lambda host: None)
    monkeypatch.setattr(geo.POLICY, "sleep", lambda s: None)
    geo.POLICY.clear() if hasattr(geo.POLICY, "clear") else None
    return Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None, geo_cache_dir=None),
                   http=object(), lang="fr")  # fmt: skip


def test_only_the_listed_hosts_are_reachable(live_ctx):
    with pytest.raises(Blocked):
        odhttp.get(live_ctx, "https://evil.example.org/x.json")


def test_a_429_is_retried_once_then_a_calm_error(monkeypatch, live_ctx):
    f = _Fetch([ToolError("HTTP 429"), ToolError("HTTP 429")])
    monkeypatch.setattr(guard, "fetch_bytes", f)
    with pytest.raises(ToolError, match="busy"):
        odhttp.get(live_ctx, "https://api.openalex.org/works?search=retry-test-1")
    assert len(f.calls) == 2


def test_answers_are_cached_except_no_store_and_calls_are_capped(monkeypatch, live_ctx):
    f = _Fetch([({"a": 1}, {}), ({"b": 2}, {"Cache-Control": "no-store"}), ({"b": 3}, {})] + [({"c": i}, {})
                                                                                         for i in range(10)])  # fmt: skip
    monkeypatch.setattr(guard, "fetch_bytes", f)
    u1, u2 = "https://api.openalex.org/works?search=cache-test-a", "https://api.openalex.org/works?search=cache-test-b"
    assert odhttp.get(live_ctx, u1) == {"a": 1} and odhttp.get(live_ctx, u1) == {"a": 1}
    assert odhttp.get(live_ctx, u2) == {"b": 2} and odhttp.get(live_ctx, u2) == {"b": 3}  # no-store: asked again
    assert len(f.calls) == 3
    with pytest.raises(ToolError, match="limit"):
        for i in range(odhttp.MAX_CALLS + 1):
            odhttp.get(live_ctx, f"https://api.openalex.org/works?search=cap-test-{i}")
    assert len(f.calls) == odhttp.MAX_CALLS


# ---------------------------------------------------------------- routing: catalogue, grounding, veto, parsers


def test_the_catalogue_offers_the_six_open_data_modules_with_valid_grounded_examples():
    names = {m.name for m in catalog.MODULES if m.family == "opendata"}
    # the market module, the scientific grapher and the drawings have their own families (tests/test_finance.py,
    # tests/test_plot.py, tests/test_draw.py)
    assert names == set(OPENDATA_TOOLS) - {"get_quote", "plot_function", "route_travel", "check_identifier",
                                           "water_quality", "get_brief", "about_bird", "draw_scene",
                                           "energy_now", "find_demarche", "find_recipe", "air_quality",
                                           "natural_risks", "energy_label", "find_medicine",
                                           "fuel_prices", "find_school", "make_diagram", "make_qr",
                                           "connect_mcp"}  # fmt: skip
    for n in names:
        assert f"- {n}(" in catalog.text("fr") and f"- {n}(" in catalog.text("en")
    assert names <= R.available_names(Config(workspace=Path(".")))
    assert not names & R.available_names(Config(workspace=Path("."), allowed_tools=("web_search",)))


@pytest.mark.parametrize(
    "tool,args,text,why",
    [
        ("work_calendar", {"period": "2031"}, "jours fériés en 2027", "year"),
        ("work_calendar", {"period": "2027", "zone": "IT"}, "jours fériés en 2027", "zone"),
        ("lookup_entity", {"name": "Zorglub"}, "c'est quoi Airbus ?", "name"),
        ("get_statistics", {"indicator": "gdp", "places": "Japon"}, "PIB de la France depuis 2010", "place"),
        ("find_tenders", {"query": "voirie"}, "appels d'offres nettoyage de locaux", "query"),
        ("find_papers", {"query": "10.1000/xyz"}, "vérifie ce DOI 10.1038/nature14539", "DOI"),
    ],
)
def test_arguments_the_user_did_not_write_are_refused(tool, args, text, why):
    assert why in opendata_route.ground(R.Call(tool, args), text, "")


def test_country_names_ground_across_languages():
    assert opendata_route.ground(R.Call("get_statistics", {"indicator": "gdp", "places": "Allemagne"}),
                                 "GDP of Germany since 2000", "") == ""  # fmt: skip


@pytest.mark.parametrize(
    "tool,args,text",
    [
        ("lookup_entity", {"name": "KPI"}, "c'est quoi un KPI ?"),
        ("get_statistics", {"indicator": "inflation"}, "rédige un article de blog sur l'inflation"),
        ("work_calendar", {"period": "2027"}, "summarize this paper for me"),
        ("find_tenders", {"query": "nettoyage"}, "comment répondre à un appel d'offres de nettoyage ?"),
        ("get_statistics", {"indicator": "population"}, "la population cible de notre campagne marketing"),
    ],
)
def test_the_veto_blocks_known_false_triggers(tool, args, text):
    assert opendata_route.veto_reason(R.Call(tool, args), text)


@pytest.mark.parametrize("ask", ["inflation de mes loyers depuis 2020", "le chômage dans mon équipe depuis 2015",
                                 "exportations de notre PME depuis 2010", "Inflation des salaires dans l'équipe depuis 2020",
                                 "the unemployment rate in my team since 2015"])  # fmt: skip
def test_the_user_s_own_figures_are_never_an_official_series(ask):
    """No France chart in place of the user's rent, team or company numbers, even merged back in hybrid mode."""
    assert not any(i.args for i in opendata_intents.detect(ask))
    model = R.Decision([], None, False, "model", {})
    assert R.merge(model, R.regex_decision(ask), R.own_decision(ask)).get("get_statistics") is None
    call = R.Call("get_statistics", {"indicator": "inflation", "places": "France"})
    assert opendata_route.veto_reason(call, ask)


def test_no_country_is_filled_in_when_the_user_named_none():
    assert not any(i.args for i in opendata_intents.detect("le chômage depuis 2015"))
    assert _ask("évolution du chômage en France depuis 2015")[1]["places"] == "France"


def test_working_days_between_two_dates_both_ends_counted_holidays_taken_out():
    """3 March to 17 April 2027: 46 days, 33 weekdays, Easter Monday (29 March) off -> 32 jours ouvrés."""
    text, ctx = _run("work_calendar", {"period": "2027-03-03", "until": "2027-04-17"})
    w = ctx.step_info["widget"]
    assert w["mode"] == "range" and w["range"] == {"start": "2027-03-03", "end": "2027-04-17"}
    assert w["counts"] == {"days": 46, "workdays": 32, "workable": 39, "weekend": 13, "holidays_weekday": 1}
    assert [h["d"] for h in w["holidays"]] == ["2027-03-29"]
    assert "32 jours ouvrés" in text and "Lundi de Pâques (2027-03-29)" in text and "inclus" in text
    assert w["source"]["label"] == "calendrier.api.gouv.fr" and w["license"]["label"] == "Licence Ouverte 2.0"
    # across the new year (two holiday tables), in English, the dates given backwards, a single day
    text, ctx = _run("work_calendar", {"period": "2027-01-05", "until": "2026-12-20"}, lang="en")
    w = ctx.step_info["widget"]
    assert w["range"] == {"start": "2026-12-20", "end": "2027-01-05"} and w["year"] == 2026
    assert w["counts"]["workdays"] == 10 and [h["d"] for h in w["holidays"]] == ["2026-12-25", "2027-01-01"]
    assert "10 working days" in text and "both included" in text
    one = _run("work_calendar", {"period": "2027-05-08", "until": "2027-05-08"})[1].step_info["widget"]
    assert one["counts"]["workdays"] == 0 and one["counts"]["holidays_weekday"] == 0  # a Saturday, a holiday
    # a month as the end is its last day; more than three years is refused, never counted approximately
    assert _run("work_calendar", {"period": "2027-05-03", "until": "2027-06"})[1].step_info["widget"]["range"]["end"] == "2027-06-30"
    with pytest.raises(ToolError, match="three years"):
        _run("work_calendar", {"period": "2026-01-01", "until": "2029-06-01"})
    # add_days wins over until (a deadline is one answer), school holidays keep their own card
    assert _run("work_calendar", {"period": "2026-12-03", "add_days": 30, "until": "2027-04-17"})[1].step_info["widget"]["mode"] == "deadline"


def test_a_range_is_read_from_the_users_words_and_only_with_working_days():
    def ask(q, lang="fr"):
        return next((i.args for i in opendata_intents.detect(q, False, lang, today=OD.TODAY) if i.args), None)

    assert ask("combien de jours ouvrés entre le 3 mars et le 17 avril 2027 ?") == {
        "period": "2027-03-03", "until": "2027-04-17", "zone": "metropole"}  # fmt: skip
    assert ask("nombre de jours ouvrés du 1er au 20 mai 2027")["until"] == "2027-05-20"
    assert ask("how many working days between March 3 and April 17, 2027?", "en")["period"] == "2027-03-03"
    assert ask("combien de jours ouvrables entre le 02/01/2027 et le 15/02/2027")["until"] == "2027-02-15"
    # no year: the next dates to come, the second after the first (20 December -> 5 January of the next year)
    span = ask("combien de jours ouvrés entre le 20 décembre et le 5 janvier")
    assert date.fromisoformat(span["until"]).year == date.fromisoformat(span["period"]).year + 1
    # « avant le » stops the day before, « d'ici le » counts the day; both start today
    assert ask("il reste combien de jours ouvrés avant le 24 décembre ?") == {
        "period": OD.TODAY.isoformat(), "until": f"{OD.TODAY.year}-12-23", "zone": "metropole"}  # fmt: skip
    assert ask("combien de jours ouvrés d'ici le 24 décembre ?")["until"] == f"{OD.TODAY.year}-12-24"
    assert ask("combien de jours ouvrés entre le 1er mai 2027 et le 8 mai 2027 en Alsace")["zone"] == "alsace-moselle"
    # a whole month stays the month card; a statement, a span of eight years, the user's own leave: nothing
    assert ask("combien de jours ouvrés entre le 1er et le 31 mars 2027") == {"period": "2027-03", "zone": "metropole"}
    for q in ("on livre entre le 3 et le 17 mars, en jours ouvrés",
              "combien de jours ouvrés entre le 1er janvier 2020 et le 31 décembre 2027",
              "combien de jours ouvrés de congés me reste-t-il entre le 3 mars et le 17 avril ?",
              "combien de jours entre le 3 mars et le 17 avril 2027 ?"):  # fmt: skip
        assert ask(q) is None, q
    # the router's grounding: a range needs the words « jours ouvrés », and a real end date
    call = R.Call("work_calendar", {"period": "2027-03-03", "until": "2027-04-17"})
    assert opendata_route.ground(call, "combien de jours ouvrés entre le 3 mars et le 17 avril 2027 ?", "") == ""
    assert "working days" in opendata_route.ground(call, "combien de jours entre le 3 mars et le 17 avril 2027 ?", "")
    bad = R.Call("work_calendar", {"period": "2027-03-03", "until": "bientôt"})
    assert "until" in opendata_route.ground(bad, "combien de jours ouvrés entre le 3 mars 2027 et bientôt", "")


def test_a_bare_j_plus_n_is_never_counted_in_working_days():
    """« J+30 sur la facture du 3 décembre » is 2 January 2027 in calendar days, not 18 January in working days."""
    ask = "Calcule J+30 sur la facture du 3 décembre"
    assert not any(i.args for i in opendata_intents.detect(ask, today=OD.TODAY))
    call = R.Call("work_calendar", {"period": "2026-12-03", "add_days": 30})
    assert "working days" in opendata_route.ground(call, ask, "")
    assert _ask("J+30 ouvrés à partir du 3 décembre")[1]["add_days"] == 30
    assert opendata_route.ground(call, "J+30 ouvrés à partir du 3 décembre", "") == ""


@pytest.mark.parametrize("ask", ["combien de jours ouvrés de congés me reste-t-il ?",
                                 "how many working days of leave do I have left?",
                                 "combien de jours ouvrés dans mon contrat ?",
                                 "Combien de jours ouvrés reste-t-il avant la fin du projet ?"])  # fmt: skip
def test_the_user_s_leave_contract_or_project_is_not_a_holiday_calendar(ask):
    assert not any(i.args for i in opendata_intents.detect(ask, today=OD.TODAY))
    model = R.Decision([], None, False, "model", {})
    assert R.merge(model, R.regex_decision(ask), R.own_decision(ask)).get("work_calendar") is None
    assert opendata_route.veto_reason(R.Call("work_calendar", {"period": "2026"}), ask)


@pytest.mark.parametrize("ask,tool", [
    ("Translate into French: public holidays in Germany in 2027", "work_calendar"),
    ("Translate this: unemployment in Spain since 2010", "get_statistics"),
    ("Summarize: inflation in the euro area since 2020", "get_statistics"),
    ("Corrige l'orthographe : l'inflation en France depuis 2020 a ete forte", "get_statistics"),
    ("Mets en forme : PIB de la France et du Japon depuis 2000", "get_statistics"),
])  # fmt: skip
def test_a_task_on_the_user_s_text_never_starts_a_card_even_in_fallback(ask, tool):
    """The parser fallback (demo, router off, router timeout) and the veto both leave a text task alone."""
    assert not any(i.args for i in opendata_intents.detect(ask, today=OD.TODAY))
    assert R.regex_decision(ask).get(tool) is None
    assert opendata_route.veto_reason(R.Call(tool, {"indicator": "gdp", "period": "2027"}), ask)


def test_correcting_an_address_is_still_a_lookup():
    ask = "vérifie l'adresse 8 bd du port 95000 cergy"
    call = R.Call("find_commune", dict(_ask(ask)[1]))
    assert opendata_route.veto_reason(call, ask) == ""
    ask = "corrige cette adresse : 8 bd du port 95000 cergy"
    assert opendata_route.veto_reason(R.Call("find_commune", dict(_ask(ask)[1])), ask) == ""


def _qty(amount, unit):
    unit = unit if unit == "1" else "http://www.wikidata.org/entity/" + unit
    return [{"rank": "normal", "mainsnak": {"datavalue": {"value": {"amount": amount, "unit": unit}}}}]


def test_entity_figures_keep_small_values_and_never_lose_their_currency():
    from birds.harness.tools.opendata import entity as E

    city = E.facts_of({"claims": {"P2046": _qty("+0.44", "Q712226")}}, "city", "fr", {})
    assert city[0]["value"] == "0,44 km²"  # Vatican City, never « 0 km² »
    assert E.facts_of({"claims": {"P2046": _qty("+0.44", "Q712226")}}, "city", "en", {})[0]["value"] == "0.44 km²"
    sek = E.facts_of({"claims": {"P2139": _qty("+232600000000", "Q122922")}}, "company", "fr", {})
    assert sek[0]["value"] == "233 Md SEK"
    # a currency (or any unit) Bird does not know: the figure is left out, never shown as if in euros
    assert E.facts_of({"claims": {"P2139": _qty("+1000000000", "Q999999")}}, "company", "fr", {}) == []
    assert E.facts_of({"claims": {"P2046": _qty("+12", "Q999999")}}, "city", "fr", {}) == []
    assert E.facts_of({"claims": {"P1082": _qty("+764", "1")}}, "city", "fr", {})[0]["value"] == "764"


def test_the_user_s_own_bids_are_not_a_tender_search():
    ask = "appels d'offres que nous avons perdus en 2025"
    assert not any(i.args for i in opendata_intents.detect(ask))
    model = R.Decision([], None, False, "model", {})
    assert R.merge(model, R.regex_decision(ask), R.own_decision(ask)).get("find_tenders") is None
    assert opendata_route.veto_reason(R.Call("find_tenders", {"query": "que nous avons perdus"}), ask)
    assert "relative clause" in opendata_route.ground(R.Call("find_tenders", {"query": "que nous avons perdus"}), ask, "")


def test_the_veto_never_blocks_what_the_parser_itself_starts():
    for q, _tool, _args in OD.OPENDATA_YES:
        got = [i for i in opendata_intents.detect(q, False, "fr", today=OD.TODAY) if i.args]
        assert opendata_route.veto_reason(R.Call(got[0].tool, dict(got[0].args)), q) == "", q


def test_router_only_asks_pass_grounding_and_veto_with_their_labels():
    for q, tool, args in OD.OPENDATA_ROUTER_YES:
        clean, why = catalog.check_args(tool, args)
        assert clean is not None, (q, why)
        call = R.Call(tool, clean)
        assert R.ground(call, q, "") == "" and R.veto_reason(call, q) == "", q


def test_the_bench_families_pass():
    assert all(OD.started(it) for it in OD.OPENDATA_YES)
    assert not any(OD.touched(q) for q in OD.OPENDATA_NO)


def test_hints_and_fallback_include_the_open_data_parsers():
    d = R.regex_decision("jours fériés de mai 2027")
    assert d.get("work_calendar") is not None and d.get("work_calendar").args["period"] == "2027-05"
    # « bank holidays in the UK »: the holiday words win over the map's « bank »
    d = R.regex_decision("bank holidays in the UK in 2027", lang="en")
    assert d.tools()[:1] == ["work_calendar"]


def test_the_agent_withdraws_make_chart_when_statistics_are_drawn():
    pre = opendata_intents.Intent("get_statistics", {"indicator": "gdp"})
    assert opendata_intents.withdraw(pre) == {"make_chart"} and opendata_intents.own(pre)


# ---------------------------------------------------------------- cards: server-side finishing, demo text


def test_entity_pictures_are_signed_same_origin_only_with_a_licence():
    w = {"type": "entity", "image": {"src": "https://upload.wikimedia.org/a.jpg", "license": "CC BY-SA 4.0"}}
    out = opendata_widgets.prepare(dict(w), b"k" * 32)
    assert out["image"]["src"].startswith("/api/img?")
    for bad in ({"src": "https://evil.org/a.jpg", "license": "CC0"}, {"src": "https://upload.wikimedia.org/a.jpg"}):
        assert opendata_widgets.prepare({"type": "entity", "image": bad}, b"k" * 32)["image"] is None


def test_the_demo_routes_open_data_asks_and_writes_from_the_card():
    from birds.web.backends import widget_scenario

    for q in ("jours fériés de mai 2027", "code postal de Roubaix", "appels d'offres maintenance informatique"):
        assert widget_scenario(q) == "opendata", q
    assert widget_scenario("météo à Lyon demain") == "weather"
    _, ctx = _run(*_ask("jours fériés de mai 2027"))
    text, titles = opendata_demo.answer("work_calendar", [ctx.step_info["widget"]], [], {}, "fr")
    assert "19 jours ouvrés" in text and "[1]" in text and titles
    _, ctx = _run(*_ask("population de Roubaix depuis 1968"))
    text, titles = opendata_demo.answer("get_statistics", [], ctx.charts, {}, "fr")
    assert "Roubaix" in text and "[1]" in text
    text, _ = opendata_demo.answer("lookup_entity", [], [], {}, "en")
    assert "not part of the demo recording" in text


def test_recorded_dates_are_normalised_so_replays_match_any_day():
    assert demo_widgets.opendata_key("https://x/y?d=2026-10-29&e=2027-01-01") == "https://x/y?d=DATE&e=DATE"
    _, ctx = _run(*_ask("appels d'offres maintenance informatique"), today=date(2027, 3, 1))
    assert ctx.step_info["widget"]["items"]


def test_links_reach_the_browser_as_https_it_accepts():
    u = "https://fr.wikipedia.org/wiki/Organisation_des_Nations_unies_pour_l'%C3%A9ducation"
    assert odhttp.link(u).endswith("pour_l%27%C3%A9ducation") and "'" not in odhttp.link(u)
    assert odhttp.link("javascript:alert(1)") == "" and odhttp.link("http://x.fr") == ""
    _, ctx = _run("lookup_entity", {"name": "Unesco"})
    w = ctx.step_info["widget"]
    assert w["url"].startswith("https://fr.wikipedia.org/") and "'" not in w["url"] and w["name"] == "Unesco"


@pytest.mark.parametrize(("ask", "name"), [
    ("Qui était Marie Curie ?", "Marie Curie"), ("qui fut Jeanne d'Arc ?", "Jeanne d'Arc"),
    ("Qui était Léonard de Vinci ?", "Léonard de Vinci"), ("Who was Ludwig van Beethoven?", "Ludwig van Beethoven"),
    ("Qui était Louis XIV ?", "Louis XIV"), ("Qui était Jean-Paul Sartre ?", "Jean-Paul Sartre"),
    ("Who was Sarah talking to?", None), ("Qui était Thomas sur la photo ?", None),
    ("Qui était Julie au téléphone ?", None), ("Qui était Pierre, mon grand-père ?", None),
    ("Qui était Lyon en 1990 ?", None), ("Who was Apple's first CEO?", None), ("Who was Elon Musk's first wife?", None),
])  # fmt: skip
def test_who_was_names_only_a_figure_never_a_moment_of_the_users_life(ask, name):
    """« qui était … » hints the Wikipedia card for a proper name alone (particles allowed); a first name with what
    the user saw, a possessive, a comma or a year is a question about their life or a role (review 02/12/2026)."""
    from birds.harness import opendata_intents

    got = opendata_intents.entity(ask)
    assert (got.args["name"] if got else None) == name


def test_statistics_ask_the_other_source_when_the_first_one_does_not_answer(monkeypatch):
    """Owner report 09/12/2026: « pib france vs portugal » ended on « la statistique officielle a mis trop de temps
    à répondre » while the World Bank publishes the same indicator."""
    from birds.harness.guard import ToolError
    from birds.harness.tools.opendata import sources, stats

    asked = []

    def eurostat(*a, **k):
        asked.append("eurostat")
        raise ToolError("the service could not be reached: ReadTimeout")

    def worldbank(ctx, ind, codes, first, last):
        asked.append("worldbank")
        return ({c: {"2022": 2.0e12, "2023": 2.1e12} for c in codes}, {"label": "GDP", "names": {}, "updated": "2026-07-01"})

    monkeypatch.setattr(sources, "eurostat", eurostat)
    monkeypatch.setattr(sources, "worldbank", worldbank)
    ctx = _ctx()
    ctx.recorded = None
    text = OPENDATA_TOOLS["get_statistics"]({"indicator": "unemployment", "places": "France, Portugal"}, ctx)
    assert asked == ["eurostat", "worldbank"] and "Banque mondiale" in str(ctx.step_info)
    assert "Portugal" in text
    # the World Bank alone publishes GDP in dollars: one more try when it is slow
    asked.clear()
    slow = iter([ToolError("the service could not be reached: ReadTimeout")])

    def flaky(ctx, ind, codes, first, last):
        for e in slow:
            asked.append("timeout")
            raise e
        return worldbank(ctx, ind, codes, first, last)

    monkeypatch.setattr(sources, "worldbank", flaky)
    ctx = _ctx()
    ctx.recorded = None
    OPENDATA_TOOLS["get_statistics"]({"indicator": "gdp", "places": "France, Portugal"}, ctx)
    assert asked == ["timeout", "worldbank"] and "Banque mondiale" in str(ctx.step_info)
    # « no such series » is an answer, not a breakdown: the other source is not asked
    assert stats._source_down(ToolError("HTTP 503")) and not stats._source_down(ToolError("Eurostat returned no data"))
