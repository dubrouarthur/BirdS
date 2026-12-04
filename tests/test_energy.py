"""L'heure verte (birds/harness/tools/opendata/energy.py): the éCO2mix client on a schema sample, its card (verdict,
mix, the 24 h curve, the estimated greener slot), its routing (catalogue entry, veto, hint parser, bench family), the
brief's « L'énergie aujourd'hui », the demo's honesty, the JS card's unit tests.

ODRÉ was unreachable from the development sandbox: ``tests/fixtures/eco2mix_national_tr_sample.json`` is a schema
sample (marked so), never shown as real results.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from birds.harness import Config, Context, catalog, opendata_route
from birds.harness import router as R
from birds.harness.cachepolicy import HOST_KIND, KINDS
from birds.harness.energy_intents import energy as intent
from birds.harness.energy_intents import veto, when_of
from birds.harness.guard import Blocked, ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS
from birds.harness.tools.opendata import energy as E
from birds.harness.tools.opendata import http as odhttp
from birds.harness.tools.opendata.brief import energy_section
from birds.web import demo_widgets, opendata_demo, opendata_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_energy as B  # noqa: E402

FIX = json.loads((ROOT / "tests" / "fixtures" / "eco2mix_national_tr_sample.json").read_text(encoding="utf-8"))
ROWS = FIX["rows"]  # the export endpoint answers a plain JSON list
P = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 4, 11, 20, tzinfo=P)


def _ctx(data=ROWS, lang="fr", seen=None, now=NOW):
    def rec(u):
        if odhttp.host_of(u) == "odre.opendatasoft.com":
            if seen is not None:
                seen.append(u)
            return data
        return demo_widgets.recorded(u)

    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = rec
    ctx.now = now
    return ctx


def _run(args, **kw):
    ctx = _ctx(**kw)
    return OPENDATA_TOOLS["energy_now"](dict(args), ctx), ctx


def test_the_fixture_says_it_is_a_schema_sample_not_a_recording():
    assert "NOT A RECORDING" in FIX["_note"]
    assert not (ROOT / "birds" / "web" / "demo_data" / "energy.json").exists()


def test_one_odre_request_built_from_a_fixed_base_for_the_past_week():
    seen: list[str] = []
    _run({"when": "next"}, seen=seen)
    (u,) = seen
    assert u.startswith(E.API + "?")
    assert "taux_co2" in u and "2026-11-27" in u and "Europe%2FParis" in u
    assert "odre.opendatasoft.com" in odhttp.HOSTS


def test_the_cache_is_shared_and_lasts_fifteen_minutes():
    assert HOST_KIND["odre.opendatasoft.com"] == "energy"
    assert KINDS["energy"].ttl == 15 * 60


def _independent(rows, now):
    """The card's figures recomputed apart from energy.py (plain loops over the fixture)."""
    U = ZoneInfo("UTC")
    pts = sorted((datetime.fromisoformat(r["date_heure"]).astimezone(U), r["taux_co2"]) for r in rows
                 if r.get("taux_co2") is not None and datetime.fromisoformat(r["date_heure"]) <= now)  # fmt: skip
    t_last, v_last = pts[-1]
    buckets: dict = {}
    for t, v in pts:
        buckets.setdefault(t.replace(minute=0), []).append(v)
    means = {h: sum(v) / len(v) for h, v in buckets.items()}
    past = sorted(v for h, v in means.items() if t_last - timedelta(days=7) <= h < t_last)
    below = sum(1 for v in past if v < v_last) / len(past)
    by_hour: dict = {}
    last_hour = t_last.replace(minute=0)
    for h, v in means.items():
        if last_hour - timedelta(days=7) <= h < last_hour:
            by_hour.setdefault(h.astimezone(P).hour, []).append(v)
    med = {k: sorted(v)[len(v) // 2] if len(v) % 2 else sum(sorted(v)[len(v) // 2 - 1: len(v) // 2 + 1]) / 2
           for k, v in by_hour.items() if len(v) >= 3}  # fmt: skip
    return t_last, v_last, past, below, med


def test_the_card_s_figures_match_an_independent_computation():
    t_last, v_last, past, below, med = _independent(ROWS, NOW)
    w = E.card(ROWS, NOW, "fr", "next")
    n = w["now"]
    assert n["co2"] == round(v_last) and n["lag_min"] == int((NOW - t_last).total_seconds() // 60)
    assert (w["week"]["min"], w["week"]["max"], w["week"]["hours"]) == (round(past[0]), round(past[-1]), len(past))
    assert n["verdict"] == ("green" if below <= 1 / 3 else "usual" if below <= 2 / 3 else "higher")
    # the slot: brute force over the window's two-hour runs of the independent profile
    a, b = E.window("next", NOW)
    hrs = [a + timedelta(hours=i) for i in range(int((b - a).total_seconds() // 3600))]
    runs = [(h, (med[h.astimezone(P).hour] + med[(h + timedelta(hours=1)).astimezone(P).hour]) / 2)
            for h in hrs if h + timedelta(hours=2) <= b]  # fmt: skip
    best = min(runs, key=lambda r: r[1])
    assert w["slot"]["start"] == best[0].astimezone(P).strftime("%Y-%m-%dT%H:%M") and w["slot"]["co2"] == round(best[1])


def test_the_card_shows_the_measure_the_verdict_the_mix_and_the_estimated_slot():
    text, ctx = _run({"when": "next"})
    w = ctx.step_info["widget"]
    assert w["type"] == "energy" and w["scope"] == "france" and w["when"] == "next"
    n = w["now"]
    assert n["co2"] == 33 and n["verdict"] == "usual" and n["at"] == "2026-12-04T10:30" and n["lag_min"] == 50
    assert (w["week"]["min"], w["week"]["max"]) == (18, 62)
    shares = sum(p["share"] for p in n["mix"]["parts"])
    assert abs(shares - 1) < 0.01 and n["mix"]["low_carbon_share"] > 0.9
    s = w["slot"]
    assert s["estimate"] and s["better"] and s["start"] == "2026-12-04T12:00" and s["end"] == "2026-12-04T14:00"
    assert s["co2"] < n["co2"] and s["vs_now_pct"] <= -10
    assert len(w["curve"]) >= 24 and all(p["t"] <= n["at"] for p in w["curve"])
    assert all(p["t"] > n["at"] for p in w["estimate"])
    assert w["source"]["label"] == "RTE éCO2mix · ODRÉ" and "Licence Ouverte" in w["license"]["label"]
    assert "33 g CO₂/kWh" in text and "ESTIMÉ" in text and "[1]" in text


def test_the_model_is_told_the_mix_is_the_grid_s_never_bird_s_and_to_add_no_figure():
    fr, _ = _run({"when": "next"})
    en, _ = _run({"when": "next"}, lang="en")
    assert "pas l'électricité de Bird" in fr and "sans chiffre ajouté" in fr and "pas une prévision de RTE" in fr
    assert "not Bird's own electricity" in en and "no added figure" in en and "not an RTE forecast" in en


@pytest.mark.parametrize("when,first,last", [("tonight", "2026-12-04T18:00", "2026-12-05T08:00"),
                                             ("today", "2026-12-04T12:00", "2026-12-05T00:00"),
                                             ("tomorrow", "2026-12-05T00:00", "2026-12-06T00:00"),
                                             ("next", "2026-12-04T12:00", "2026-12-05T12:00")])  # fmt: skip
def test_the_slot_is_looked_for_in_the_asked_window(when, first, last):
    a, b = E.window(when, NOW)
    assert (E._iso(a), E._iso(b)) == (first, last)
    w = E.card(ROWS, NOW, "fr", when)
    assert w["slot"] is not None and w["slot_note"] is None, when  # eight days published: always a slot
    assert first <= w["slot"]["start"] and w["slot"]["end"] <= last


def test_tonight_asked_after_midnight_is_what_is_left_of_the_night():
    a, b = (t.astimezone(P) for t in E.window("tonight", datetime(2026, 12, 4, 2, 10, tzinfo=P)))
    assert (a.hour, b.hour, a.date() == b.date()) == (3, 8, True)


@pytest.mark.parametrize("rank,want", [(0.0, "green"), (0.33, "green"), (0.5, "usual"), (0.9, "higher"),
                                       (None, "unknown")])  # fmt: skip
def test_the_verdict_is_the_rank_among_the_week_s_hours(rank, want):
    assert E.verdict(rank) == want


def test_no_recent_point_says_so_and_shows_no_card():
    with pytest.raises(ToolError):
        _run({"when": "next"}, data=[])
    stale = NOW + timedelta(days=3)
    assert E.card(ROWS, stale, "fr") is None


def test_hostile_rows_are_skipped_not_trusted():
    rows = [dict(r) for r in ROWS]
    rows[-1] = {**rows[-1], "taux_co2": "<script>", "nucleaire": "NaN"}
    w = E.card(rows, NOW, "fr")
    assert w is not None and isinstance(w["now"]["co2"], int)


def test_another_host_is_refused():
    with pytest.raises(Blocked):
        odhttp.get(_ctx(), "https://example.org/api/explore/v2.1/catalog/datasets/eco2mix-national-tr/exports/json")


def test_the_card_passes_the_server_s_widget_gate():
    assert "energy" in opendata_widgets.TYPES
    _, ctx = _run({"when": "next"})
    w = opendata_widgets.prepare(json.loads(json.dumps(ctx.step_info["widget"])), b"k" * 32)
    assert w["type"] == "energy"


def test_the_demo_never_invents_a_measure_it_did_not_record():
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang="fr")
    ctx.recorded = demo_widgets.recorded
    ctx.now = NOW
    with pytest.raises(ToolError):
        OPENDATA_TOOLS["energy_now"]({"when": "next"}, ctx)


def test_the_demo_sentence_is_written_from_the_card():
    _, ctx = _run({"when": "next"})
    w = ctx.step_info["widget"]
    text, titles = opendata_demo.answer("energy_now", [w], [], {}, "fr")
    assert "**33 g de CO₂ par kWh**" in text and "12 h" in text and "[1]" in text
    assert titles == {E.PAGE: E.SOURCE["label"]}
    en, _ = opendata_demo.answer("energy_now", [w], [], {}, "en")
    assert "33 g of CO₂ per kWh" in en and "12 pm" in en


# ---------------------------------------------------------------- the morning brief


def test_the_brief_section_shows_the_day_s_greener_slot():
    sec = energy_section(_ctx(now=datetime(2026, 12, 4, 7, 40, tzinfo=P)), datetime(2026, 12, 4, 7, 40, tzinfo=P),
                         "fr", {"cc": "FR", "region": "Auvergne-Rhône-Alpes"}, False)  # fmt: skip
    assert sec["ok"] and sec["slot"]["better"] and sec["slot"]["start"].startswith("2026-12-04")
    assert sec["source"]["label"].startswith("RTE éCO2mix") and len(sec["curve"]) <= 24


@pytest.mark.parametrize("place", [{"cc": "BE", "region": ""}, {"cc": "FR", "region": "La Réunion"},
                                   {"cc": "FR", "region": "Corse"}])  # fmt: skip
def test_the_brief_shows_no_energy_where_the_national_mix_is_not_the_grid_s(place):
    assert energy_section(_ctx(), NOW, "fr", place, False) == {"ok": False, "why": "country"}


def test_the_brief_says_unavailable_calmly():
    sec = energy_section(_ctx(data=[]), NOW, "fr", {"cc": "FR", "region": ""}, False)
    assert sec == {"ok": False, "why": "unavailable"}


# ---------------------------------------------------------------- routing: the model decides, hints and vetoes


def test_the_catalogue_offers_the_module_with_valid_examples():
    m = catalog.BY_NAME["energy_now"]
    assert m.family == "energy" and m.available and "energy_now" in R.available_names(Config(workspace=Path(".")))
    for lang in ("fr", "en"):
        assert "- energy_now(" in catalog.text(lang)
    for words, args in m.examples:
        ok, why = catalog.check_args("energy_now", args)
        assert ok is not None and ok.get("when") in E.WHENS, why
        assert opendata_route.veto_reason(R.Call("energy_now", ok), words) == "", words


@pytest.mark.parametrize("q", ["la robe verte est-elle jolie ?", "je suis plein d'énergie ce matin",
                               "Bird consomme combien d'énergie ?", "prix de l'électricité en heures creuses",
                               "rédige un article sur le mix électrique français",
                               "combien rapportent des panneaux solaires ?"])  # fmt: skip
def test_the_veto_blocks_the_known_look_alikes_even_when_the_model_proposes_them(q):
    assert veto(q) or opendata_route.veto_reason(R.Call("energy_now", {"when": "next"}), q) != ""


@pytest.mark.parametrize("q,want", [("l'électricité est-elle verte en ce moment ?", "next"),
                                    ("quand lancer ma machine ce soir ?", "tonight"),
                                    ("quand lancer mon calcul demain pour une électricité bas carbone ?", "tomorrow"),
                                    ("is the French grid green right now?", "next")])  # fmt: skip
def test_the_hint_parser_reads_the_window(q, want):
    got = intent(q, "fr")
    assert got is not None and got.tool == "energy_now" and got.args["when"] == want
    assert when_of(q) == want


def test_the_bench_family_passes_whole():
    assert all(B.started(it) for it in B.ENERGY_YES)
    assert not [q for q in B.ENERGY_NO if B.touched(q)]


def test_the_schema_and_settings_text_are_there_in_both_languages():
    from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_NAMES, OPENDATA_SCHEMAS, OPENDATA_TEXT

    assert "energy_now" in OPENDATA_NAMES and json.loads(OPENDATA_EXAMPLES["energy_now"]) == {"when": "tonight"}
    (schema,) = [s for s in OPENDATA_SCHEMAS if s["function"]["name"] == "energy_now"]
    assert schema["function"]["parameters"]["required"] == ["when"]
    fr, en = OPENDATA_TEXT["energy_now"]
    assert "éCO2mix" in fr and "éCO2mix" in en


def test_energy_node_unit_tests():
    """tests/js/energy.test.mjs: strings parity, lines, copy, the card and the brief section under the tiny DOM."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "energy.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]


# ---------------------------------------------------------------- windows, slots, numbers, time zones: the edges


U = ZoneInfo("UTC")


def _synth(fn, end, days=8, step=30, drop=()):
    """Rows every ``step`` minutes over ``days`` days up to ``end``, the intensity fn(local time); the hours in ``drop``
    (local datetimes at :00) are missing upstream."""
    out, t = [], end.astimezone(U) - timedelta(days=days)
    while t <= end.astimezone(U):
        loc = t.astimezone(P)
        if loc.replace(minute=0) not in drop:
            out.append({"date_heure": t.isoformat(), "nucleaire": 45000, "gaz": 3000, "consommation": 55000,
                        "ech_physiques": -5000, "taux_co2": fn(loc)})  # fmt: skip
        t += timedelta(minutes=step)
    return out


def _est(start_local, values):
    return [((start_local + timedelta(hours=i)).astimezone(U), v) for i, v in enumerate(values)]


def test_a_slot_that_ends_exactly_at_the_window_s_end_is_found():
    est = _est(datetime(2026, 12, 5, 0, 0, tzinfo=P), [50, 50, 50, 50, 50, 50, 10, 10])
    s = E._slot(est, est[0][0], est[0][0] + timedelta(hours=8), 50)
    assert (s["start"], s["end"], s["co2"]) == ("2026-12-05T06:00", "2026-12-05T08:00", 10)
    # tomorrow's last two hours, 22-24 h
    est = _est(datetime(2026, 12, 5, 0, 0, tzinfo=P), [40] * 22 + [12, 12])
    s = E._slot(est, est[0][0], est[0][0] + timedelta(hours=24), 40)
    assert (s["start"], s["end"]) == ("2026-12-05T22:00", "2026-12-06T00:00")


def test_a_gap_in_the_estimate_never_makes_a_slot():
    est = [p for i, p in enumerate(_est(datetime(2026, 12, 5, 0, 0, tzinfo=P), [10, 50, 10])) if i != 1]
    assert E._slot(est, est[0][0], est[0][0] + timedelta(hours=3), 50) is None  # 0 h and 2 h are not one slot


def test_today_asked_late_still_gets_its_last_two_hours_then_the_next_24_h_said_so():
    at = datetime(2026, 12, 3, 21, 40, tzinfo=P)
    a, b = E.window("today", at)
    assert (E._iso(a), E._iso(b)) == ("2026-12-03T22:00", "2026-12-04T00:00")
    w = E.card(ROWS, at, "fr", "today")
    assert w["slot"] is not None and w["slot"]["start"] == "2026-12-03T22:00" and w["slot_note"] is None
    late = datetime(2026, 12, 3, 22, 30, tzinfo=P)
    w = E.card(ROWS, late, "fr", "today")
    assert w["slot_note"] == "short_window" and w["slot_window"] == "next" and w["slot"] is not None
    assert w["window"] == {"start": "2026-12-03T23:00", "end": "2026-12-04T23:00"}
    text, _ = _run({"when": "today"}, now=late)
    assert "24 h à venir" in text


@pytest.mark.parametrize("hh,mm,first,last", [(5, 10, "2026-12-04T06:00", "2026-12-04T08:00"),
                                              (6, 10, "2026-12-04T18:00", "2026-12-05T08:00"),
                                              (7, 20, "2026-12-04T18:00", "2026-12-05T08:00")])  # fmt: skip
def test_tonight_asked_at_dawn_is_this_evening_when_too_little_night_is_left(hh, mm, first, last):
    at = datetime(2026, 12, 4, hh, mm, tzinfo=P)
    a, b = E.window("tonight", at)
    assert (E._iso(a), E._iso(b)) == (first, last) and b - a >= timedelta(hours=E.SLOT_HOURS)


def test_now_is_a_good_time_only_when_the_verdict_says_so():
    end = datetime(2026, 12, 4, 11, 20, tzinfo=P)
    # the whole week at 48 g, now 50 g: more carbon than every hour, and no hour 10 % lower: no « good time »
    rows = _synth(lambda t: 48, end)
    rows[-1]["taux_co2"] = 50
    w = E.card(rows, end, "fr", "next")
    assert w["now"]["verdict"] == "higher" and w["slot"] and not w["slot"]["better"]
    for lang, bad, said in (("fr", "bon moment", "Aucune heure nettement plus verte"),
                            ("en", "good time", "No clearly greener hour")):  # fmt: skip
        text, _ = _run({"when": "next"}, data=rows, now=end, lang=lang)
        assert said in text and f"déjà un {bad}" not in text and f"already a {bad}" not in text
    # the same week at 52 g: now is greener than usual, « a good time » is true
    rows = _synth(lambda t: 52, end)
    rows[-1]["taux_co2"] = 50
    text, _ = _run({"when": "next"}, data=rows, now=end)
    assert "maintenant est déjà un bon moment" in text


def test_no_slot_says_too_few_days_and_invents_none():
    end = datetime(2026, 12, 4, 11, 20, tzinfo=P)
    w = E.card(_synth(lambda t: 40, end, days=2), end, "fr", "next")
    assert w["slot"] is None and w["slot_why"] == "few_days" and w["estimate"] == []
    text, _ = _run({"when": "next"}, data=_synth(lambda t: 40, end, days=2), now=end)
    assert "Pas d'estimation" in text and "Créneau" not in text


def test_infinite_and_nan_numbers_from_upstream_are_dropped_not_crashing():
    rows = json.loads(json.dumps(ROWS))
    rows[-1] |= {"nucleaire": float("inf"), "consommation": float("nan"), "ech_physiques": float("-inf")}
    rows[-2] |= {"taux_co2": float("nan")}
    rows[-3] |= {"eolien": 10**9}
    w = E.card(rows, NOW, "fr")
    mix = w["now"]["mix"]
    assert "nucleaire" not in [p["key"] for p in mix["parts"]] and mix["consumption_mw"] is None
    assert mix["imports_mw"] == 0 and mix["exports_mw"] == 0
    # through the JSON parser too (Python's json.loads reads « Infinity » and « NaN »)
    raw = json.loads(json.dumps(ROWS[-1]).replace("46783", "Infinity").replace("58186", "NaN"))
    assert E.card([*ROWS[:-1], raw], NOW, "fr") is not None


def test_the_brief_makes_one_request_and_one_broken_section_never_breaks_it(monkeypatch):
    seen: list[str] = []
    late = datetime(2026, 12, 3, 22, 30, tzinfo=P)
    sec = energy_section(_ctx(seen=seen, now=late), late, "fr", {"cc": "FR", "region": ""}, False)
    assert len(seen) == 1 and sec["ok"] and sec["slot"] is not None

    def boom(*a, **k):
        raise OverflowError("cannot convert float infinity to integer")

    monkeypatch.setattr(E, "card", boom)
    assert energy_section(_ctx(), NOW, "fr", {"cc": "FR", "region": ""}, False) == {"ok": False, "why": "unavailable"}


def test_a_town_whose_country_is_unknown_gets_no_french_section():
    assert energy_section(_ctx(), NOW, "fr", {"name": "Springfield", "cc": "", "region": ""}, False)["why"] == "country"
    assert energy_section(_ctx(), NOW, "fr", {"name": "", "cc": "", "region": ""}, False)["ok"]


def test_a_missing_hour_stays_a_gap_on_the_curve_and_the_last_point_is_the_figure():
    end = datetime(2026, 12, 4, 11, 20, tzinfo=P)
    rows = _synth(lambda t: 30 + t.hour, end, drop={datetime(2026, 12, 4, 8, 0, tzinfo=P)})
    w = E.card(rows, end, "fr", "next")
    xs = [p["x"] for p in w["curve"]]
    assert xs[-1] == 0 and w["curve"][-1]["co2"] == w["now"]["co2"] and w["curve"][-1]["t"] == w["now"]["at"]
    assert any(b - a == 2 for a, b in zip(xs, xs[1:], strict=False))  # 7 h then 9 h: the 8 h gap is kept
    # the estimate starts at the hour after the latest measured one (the current hour too), placed in real time
    assert w["estimate"][0]["t"] == "2026-12-04T12:00" and w["estimate"][0]["x"] == 0.67  # last point 11:20


def test_the_autumn_change_keeps_two_2_am_hours_and_the_true_lag():
    now = datetime(2026, 10, 25, 2, 15, fold=1, tzinfo=P)  # the second 2:15 (CET)
    rows = _synth(lambda t: 30, datetime(2026, 10, 25, 1, 45, tzinfo=P))  # last point 1:45 CEST, 90 min earlier
    w = E.card(rows, now, "fr", "next")
    assert w["now"]["lag_min"] == 90
    rows = _synth(lambda t: 30, datetime(2026, 10, 25, 4, 0, tzinfo=P))
    hours = E.hourly(E.rows_of(rows))
    twos = [h for h in hours if h.astimezone(P).date().isoformat() == "2026-10-25" and h.astimezone(P).hour == 2]
    assert len(twos) == 2


def test_the_spring_change_estimates_no_hour_that_does_not_exist():
    at = datetime(2027, 3, 27, 12, 0, tzinfo=P)
    w = E.card(_synth(lambda t: 30 + t.hour, at), at, "fr", "tomorrow")
    ts = [p["t"] for p in w["estimate"]]
    assert "2027-03-28T02:00" not in ts and "2027-03-28T01:00" in ts and "2027-03-28T03:00" in ts
    a, b = E.window("tomorrow", at)
    assert b - a == timedelta(hours=23)


@pytest.mark.parametrize("q,want", [
    ("quand lancer mon script Python ce soir quand l'électricité est la plus verte ?", "tonight"),
    ("when should I run my training script tonight when the grid is greenest?", "tonight"),
    ("Est-ce que tu sais si l'électricité que je consomme en ce moment est verte ?", "next"),
    ("Can you tell me when the grid uses the least gas today?", "today"),
    ("Résume-moi le mix électrique actuel", "next")])  # fmt: skip
def test_the_veto_never_blocks_the_model_s_right_calls(q, want):
    assert veto(q) == "" and opendata_route.veto_reason(R.Call("energy_now", {"when": want}), q) == ""
    assert (q, want) in B.ENERGY_ROUTER_YES


@pytest.mark.parametrize("q", ["Bird consomme combien d'électricité ?", "does Bird really use a lot of power?",
                               "écris un script python qui trace le mix électrique",
                               "résume ce rapport sur l'énergie nucléaire"])  # fmt: skip
def test_the_veto_still_blocks_bird_s_own_use_and_code_without_a_time(q):
    assert veto(q)
