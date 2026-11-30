"""School holidays in work_calendar (birds/harness/tools/opendata/school.py, school_card.py): the Ministry of Education's
« Calendrier scolaire » on the calendar card, its routing (parser, grounding, veto, catalogue) and its demo text.

The tool runs on answers recorded live by ``scripts/opendata_live.py --demo`` (birds/web/demo_data/opendata.json):
no network here. The gzip path of the HTTP client is checked on bytes built in the test.
"""

from __future__ import annotations

import gzip
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import pytest

from birds.harness import Config, Context, catalog, guard, opendata_intents, opendata_route
from birds.harness import router as R
from birds.harness.guard import ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS, school
from birds.harness.tools.opendata import http as odhttp
from birds.harness.tools.opendata.school_card import window
from birds.opendata_schemas import OPENDATA_SCHEMAS
from birds.web import demo_widgets, opendata_demo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_opendata as OD  # noqa: E402

TODAY = date(2026, 11, 28)


def _run(args, lang="fr", today=TODAY):
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = demo_widgets.recorded
    ctx.today = today
    text = OPENDATA_TOOLS["work_calendar"](dict(args), ctx)
    return text, ctx.step_info["widget"], ctx


def _ask(q, lang="fr", today=OD.TODAY):
    got = next(i for i in opendata_intents.detect(q, False, lang, today=today) if i.args)
    assert got.tool == "work_calendar"
    return dict(got.args)


# ---------------------------------------------------------------- the tool on recorded answers


def test_february_holidays_of_zone_b_on_the_month_grid():
    text, w, ctx = _run(_ask("vacances de février zone B"))
    s = w["school"]
    assert w["type"] == "calendar" and w["mode"] == "month" and (w["year"], w["month"]) == (2027, 2)
    assert [z["code"] for z in s["zones"]] == ["B"]
    (p,) = s["periods"]
    assert (p["name"], p["start"], p["last"], p["resume"]) == ("Vacances d'Hiver", "2027-02-20", "2027-03-07",
                                                               "2027-03-08")  # fmt: skip
    assert p["leave"] == 10 and p["status"] == "future"  # Monday to Friday, 22 February to 5 March
    assert s["month_leave"] == 5 and w["counts"]["workdays"] == 20  # 22-26 February
    assert w["source"]["label"] == "data.education.gouv.fr" and w["license"]["label"] == "Licence Ouverte 2.0"
    assert w["source2"]["label"] == "calendrier.api.gouv.fr" and w["source2"]["license"]["label"]
    assert school.PAGE in ctx.sources
    assert "samedi 20 février au dimanche 7 mars 2027" in text and "lundi 8 mars" in text and "[1]" in text


def test_a_school_year_merges_the_zones_that_share_their_dates_and_keeps_pupils_not_teachers():
    _, w, _ = _run({"period": "2026-2027", "school": "A, B, C"})
    ps = w["school"]["periods"]
    assert w["mode"] == "school" and w["school"]["title"] == "2026-2027"
    noel = next(p for p in ps if p["name"] == "Vacances de Noël")
    assert noel["zones"] == ["A", "B", "C"] and noel["leave"] == 8  # 25 December and 1 January are holidays
    winter = [p for p in ps if p["name"] == "Vacances d'Hiver"]
    assert [(p["zones"], p["start"]) for p in winter] == [(["C"], "2027-02-06"), (["A"], "2027-02-13"),
                                                          (["B"], "2027-02-20")]  # fmt: skip
    summer = [p for p in ps if p["name"] == "Vacances d'Été"]
    assert len(summer) == 1 and summer[0]["resume"] == "2027-09-02"  # pupils' date, the teachers' row is dropped
    assert all(p["year"] == "2026-2027" for p in ps) and len({p["name"] for p in ps}) == 6


def test_a_one_day_bridge_has_no_resume_date():
    _, w, _ = _run({"period": "2026-2027", "school": "B"})
    pont = next(p for p in w["school"]["periods"] if p["name"] == "Pont de l'Ascension")
    assert pont["start"] == pont["last"] == "2027-05-07" and pont["resume"] is None and pont["leave"] == 1


def test_the_next_holidays_start_from_today_and_name_the_academy():
    text, w, _ = _run(_ask("prochaines vacances scolaires à Rennes"))
    s = w["school"]
    assert s["academy"] == "Rennes" and s["scope"] == "next" and "académie de Rennes" in s["label"]
    assert s["periods"][0]["name"] == "Vacances de Noël" and all(p["status"] != "past" for p in s["periods"])
    assert text.startswith("Prochaines vacances scolaires")


def test_a_date_inside_or_outside_the_holidays():
    text, w, _ = _run(_ask("le 22 février 2027, c'est les vacances en zone C ?"))
    assert w["mode"] == "day" and w["day"]["school"] == []  # zone C goes back on Monday 22 February
    assert "pas de vacances scolaires" in text
    assert any(p["resume"] == "2027-02-22" for p in w["school"]["periods"])
    _, w, _ = _run({"period": "2027-02-22", "school": "B"})
    assert w["day"]["school"] == [{"zone": "B", "name": "Vacances d'Hiver"}]


def test_english_text_and_an_unknown_zone():
    text, w, _ = _run({"period": "", "school": "A"}, lang="en")
    assert text.startswith("Next school holidays") and "classes resume" in text
    with pytest.raises(ToolError, match="unknown school zone"):
        _run({"period": "2027", "school": "Zone Z"})


# ---------------------------------------------------------------- pure readings


@pytest.mark.parametrize("arg,keys,academy", [
    ("B", ["B"], ""), ("zone b", ["B"], ""), ("A, B et C", ["A", "B", "C"], ""), ("zones A et C", ["A", "C"], ""),
    ("toutes", ["A", "B", "C"], ""), ("", ["A", "B", "C"], ""), ("Corse", ["corse"], ""),
    ("La Réunion", ["reunion"], ""), ("Rennes", ["B"], "Rennes"), ("académie de Lyon", ["A"], "Lyon"),
    ("Marseille", ["B"], "Aix-Marseille"), ("Zone Z", [], ""), ("Tokyo", [], ""),
])  # fmt: skip
def test_zones_of_reads_letters_territories_and_academies(arg, keys, academy):
    assert school.zones_of(arg) == (keys, academy)


def test_windows_and_school_years():
    assert window("", TODAY)[0] == "next"
    assert window("2026-2027", TODAY)[3] == ["2026-2027"] and window("2026/27", TODAY)[3] == ["2026-2027"]
    assert window("2027-02", TODAY)[0] == "month"  # a month, never the school year « 2027-2002 »
    assert window("2027-02-22", TODAY)[0] == "day" and window("2027", TODAY)[0] == "year"
    assert school.school_years(date(2027, 2, 1), date(2027, 2, 28)) == ["2026-2027"]
    assert school.school_years(date(2027, 1, 1), date(2027, 12, 31)) == ["2026-2027", "2027-2028"]
    assert school.holiday_zone(["B"], "Strasbourg") == "alsace-moselle"
    assert school.holiday_zone(["guadeloupe"], "") == "guadeloupe"


def test_the_query_names_school_years_never_a_date():
    u = school.query_url(["A", "B"], ["2026-2027"], "Rennes")
    assert u.startswith(school.BASE) and "group_by=" in u and "2026-2027" in u and "location" in u
    assert demo_widgets.opendata_key(u) == u  # nothing the recording would normalise away
    assert odhttp.host_of(u) in odhttp.HOSTS


def test_a_gzip_body_is_inflated_and_a_bomb_refused():
    body = json.dumps({"results": [1, 2]}).encode()
    assert odhttp.gunzip(gzip.compress(body)) == body and odhttp.gunzip(body) == body
    with pytest.raises(ToolError, match="too large"):
        odhttp.gunzip(gzip.compress(b"0" * 5000), max_bytes=1000)
    with pytest.raises(ToolError, match="damaged"):
        odhttp.gunzip(b"\x1f\x8b" + b"junk" * 10)


def test_a_gzip_answer_reaches_the_tool_as_json(monkeypatch):
    from birds.harness import geo

    monkeypatch.setattr(geo.POLICY, "wait_turn", lambda host: None)
    payload = {"results": [{"zones": "Zone B"}]}
    monkeypatch.setattr(guard, "fetch_bytes", lambda *a, **k: (200, "application/json",
                                                               gzip.compress(json.dumps(payload).encode()), {}))  # fmt: skip
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None, geo_cache_dir=None),
                  http=object(), lang="fr")  # fmt: skip
    assert odhttp.get(ctx, school.query_url(["B"], ["2031-2032"])) == payload


# ---------------------------------------------------------------- routing


@pytest.mark.parametrize("ask", [q for q in OD.OPENDATA_NO if "vacances" in q or "school" in q or "scolaire" in q])
def test_school_words_as_content_a_trip_or_a_definition_start_nothing(ask):
    assert not any(i.args for i in opendata_intents.detect(ask, today=OD.TODAY))


def test_the_router_s_school_call_is_grounded_in_the_user_s_words():
    def g(args, text):
        return opendata_route.ground(R.Call("work_calendar", args), text, "")

    assert g({"period": "2027-02", "school": "B"}, "vacances de février zone B") == ""
    assert "zone" in g({"period": "2027-02", "school": "C"}, "vacances de février zone B")
    assert "school holidays" in g({"period": "2027", "school": "B"}, "jours fériés 2027")
    assert "year" in g({"period": "2031-2032", "school": "A, B, C"}, "vacances scolaires 2026-2027")
    assert g({"period": "", "school": "A, B, C"}, "quand sont les vacances scolaires ?") == ""
    assert (
        g(
            {"period": "2027-03-01", "school": "Aix-Marseille"},
            "les enfants à Marseille ont-ils classe le 1er mars 2027 ?",
        )
        == ""
    )


@pytest.mark.parametrize("ask", ["je pars en vacances de Noël à la montagne",
                                 "idées d'activités pour les enfants pendant les vacances de la Toussaint zone A",
                                 "rédige un mail aux parents pour annoncer les vacances de la Toussaint",
                                 "combien de jours de vacances me reste-t-il ?"])  # fmt: skip
def test_the_veto_blocks_a_school_card_for_a_trip_writing_or_a_balance(ask):
    call = R.Call("work_calendar", {"period": "2026-12", "school": "A, B, C"})
    assert opendata_route.veto_reason(call, ask)


def test_the_user_s_children_in_a_zone_are_not_their_own_leave():
    ask = "mes enfants sont en zone B, quand sont les vacances de Noël ?"
    assert _ask(ask) == {"period": "2026-12", "school": "B"}
    assert opendata_route.veto_reason(R.Call("work_calendar", {"period": "2026-12", "school": "B"}), ask) == ""


def test_the_catalogue_and_the_schema_offer_school():
    m = next(m for m in catalog.MODULES if m.name == "work_calendar")
    assert "school" in m.args and any("school" in a for _, a in m.examples)
    clean, why = catalog.check_args("work_calendar", {"period": "2027-02", "school": "B"})
    assert clean == {"period": "2027-02", "school": "B"}, why
    schema = next(t for t in OPENDATA_SCHEMAS if t["function"]["name"] == "work_calendar")
    assert "school" in schema["function"]["parameters"]["properties"]


# ---------------------------------------------------------------- demo


def test_the_demo_routes_school_asks_and_writes_from_the_card():
    from birds.web.backends import widget_scenario

    for q in ("vacances de février zone B", "prochaines vacances scolaires à Rennes", "vacances scolaires 2026-2027"):
        assert widget_scenario(q) == "opendata", q
    _, w, _ = _run(_ask("vacances de février zone B"))
    text, titles = opendata_demo.answer("work_calendar", [w], [], {}, "fr")
    assert "**Vacances d'Hiver**" in text and "8 mars 2027" in text and "10 jours ouvrés" in text and "[1]" in text
    assert titles == {school.PAGE: "data.education.gouv.fr"}
    _, w, _ = _run({"period": "2027-02-22", "school": "B"})
    assert opendata_demo.answer("work_calendar", [w], [], {}, "en")[0].startswith("Yes:")
