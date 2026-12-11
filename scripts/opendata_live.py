"""Live check of the open-data providers: one real call per provider, through the same tool code and egress guard.

  .venv/bin/python scripts/opendata_live.py [--record birds/web/demo_data/opendata.json] [--json out.json] [--demo]

Each case runs the real tool (birds/harness/tools/opendata) with a live HTTP client; the table says, per provider,
whether it answered, how long it took and what the card holds. ``--record`` keeps every provider answer (URL ->
JSON) so the scripted demo (birds/web/demo_widgets.py) replays exactly what a live run shows, with no network;
``--demo`` runs the demo's own asks (``DEMO_ASKS``, read by the open-data parsers) instead of the provider cases.
Behind a filtering egress proxy set BIRD_PIN_DNS=0 (the proxy then resolves names).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from birds.harness import Config, Context, guard  # noqa: E402
from birds.harness.tools.opendata import OPENDATA_TOOLS  # noqa: E402

# (provider, tool, args, lang): one call each; together they cover every host of opendata/http.py
CASES = [
    ("calendrier.api.gouv.fr", "work_calendar", {"period": "2027-05"}, "fr"),
    ("Nager.Date", "work_calendar", {"period": "2027", "zone": "DE"}, "fr"),
    ("Wikipedia + Wikidata", "lookup_entity", {"name": "Airbus"}, "fr"),
    ("Eurostat", "get_statistics", {"indicator": "chômage", "places": "France, Allemagne", "since": "2015"}, "fr"),
    ("Banque mondiale", "get_statistics", {"indicator": "PIB", "places": "France, Japon", "since": "2010"}, "fr"),
    ("INSEE Melodi", "get_statistics", {"indicator": "population", "places": "Roubaix"}, "fr"),
    ("BOAMP", "find_tenders", {"query": "nettoyage de locaux", "where": "59"}, "fr"),
    ("OpenAlex", "find_papers", {"query": "sodium-ion batteries", "order": "recent"}, "en"),
    ("Crossref", "find_papers", {"query": "10.1038/nature14539"}, "en"),
    ("geo.api.gouv.fr", "find_commune", {"name": "Roubaix"}, "fr"),
    ("Base Adresse Nationale", "find_commune", {"name": "20 avenue de Ségur 75007 Paris"}, "fr"),
    ("data.education.gouv.fr", "work_calendar", {"period": "2027-02", "school": "B"}, "fr"),
    # tap water (water.py): record with --record birds/web/demo_data/water.json, the demo loads it as is
    ("Hub'Eau (eau potable)", "water_quality", {"commune": "Roubaix"}, "fr"),
    # the air and the pollens (air.py): record with --record birds/web/demo_data/air.json
    ("Open-Meteo (qualité de l'air, CAMS)", "air_quality", {"place": "Lille"}, "fr"),
    # known risks of a commune, then of an address (risks.py): --record birds/web/demo_data/risks.json
    ("Géorisques (commune)", "natural_risks", {"place": "Roubaix"}, "fr"),
    ("Géorisques (adresse)", "natural_risks", {"place": "20 avenue de Ségur 75007 Paris"}, "fr"),
    # energy labels of a commune, then of a postcode (dpe.py): --record birds/web/demo_data/dpe.json
    ("ADEME DPE (commune)", "energy_label", {"place": "Roubaix"}, "fr"),
    ("ADEME DPE (code postal)", "energy_label", {"place": "75011"}, "fr"),
    # fuel prices near a commune, then a postcode (fuel.py): --record birds/web/demo_data/fuel.json replaces the
    # labelled hand-written samples of scripts/opendata_samples.py (drop its "bird_sample" flag with them)
    ("Prix des carburants (commune)", "fuel_prices", {"place": "Roubaix", "fuel": "gazole"}, "fr"),
    ("Prix des carburants (code postal)", "fuel_prices", {"place": "44000", "fuel": "e10"}, "fr"),
    # the schools of a commune (schools.py): --record birds/web/demo_data/schools.json, same remark
    ("Annuaire de l'éducation (collèges)", "find_school", {"place": "Roubaix", "kind": "college"}, "fr"),
    ("Annuaire de l'éducation (commune)", "find_school", {"place": "Annecy"}, "fr"),
    # the electricity mix now (energy.py): record with --record birds/web/demo_data/energy.json
    ("RTE éCO2mix (ODRÉ)", "energy_now", {"when": "tonight"}, "fr"),
]

# the scripted demo's asks (birds/web/backends.py, scenario_opendata) and the next asks their cards offer
DEMO_ASKS = [
    ("jours fériés de mai 2027", "fr"),
    ("quels sont les jours fériés en 2027 ?", "fr"),
    ("Jours fériés 2028", "fr"),
    ("public holidays in Germany in 2027", "en"),
    ("c'est quoi l'Unesco ?", "fr"),
    # the home screen's research examples (quick-actions « search », 02/12/2026): not recorded yet (no network for
    # Wikipedia in the session that set them); until then the demo says the card is not part of its recording
    ("Qui était Marie Curie ?", "fr"),
    ("Who was Marie Curie?", "en"),
    ("le chômage en France et en Allemagne depuis 2015", "fr"),
    ("PIB de la France et du Japon depuis 2010", "fr"),
    ("population de Roubaix depuis 1968", "fr"),
    ("Évolution de la population de Roubaix", "fr"),
    ("appels d'offres maintenance informatique", "fr"),
    ("Appels d'offres maintenance informatique publiés cette semaine", "fr"),
    ("articles scientifiques sur les batteries sodium-ion", "fr"),
    ("Articles les plus cités sur batteries sodium-ion", "fr"),
    ("Publications récentes sur batteries sodium-ion", "fr"),
    # the English research starter (i18n qa.search.tpl.demo): replayed from the French answer until recorded itself
    ("Find recent papers on sodium-ion batteries", "en"),
    ("vérifie ce DOI 10.1038/nature14539", "fr"),
    ("code postal de Roubaix", "fr"),
    ("normalise cette adresse : 20 av de segur paris", "fr"),
    # school holidays (work_calendar « school ») and the next asks their cards offer
    ("vacances de février zone B", "fr"),
    ("prochaines vacances scolaires à Rennes", "fr"),
    ("vacances scolaires 2026-2027", "fr"),
    ("Vacances scolaires 2026-2027 Zone B", "fr"),
    ("Vacances scolaires 2027-2028 Zone B", "fr"),
    ("Vacances d'Hiver 2027, zones A, B et C", "fr"),
    ("le 22 février 2027, c'est les vacances en zone C ?", "fr"),
    ("when are the school holidays in zone A?", "en"),
]


def _demo_cases() -> list:
    from birds.harness import opendata_intents

    out = []
    for q, lang in DEMO_ASKS:
        got = next((i for i in opendata_intents.detect(q, False, lang) if i.args), None)
        if got is None:
            raise SystemExit(f"no open-data call for the demo ask {q!r}")
        out.append((q, got.tool, dict(got.args), lang))
    return out


_CROSSREF_KEEP = {"title", "author", "issued", "published", "DOI", "container-title", "publisher",
                  "is-referenced-by-count", "type", "URL"}  # fmt: skip


def _slim(url: str, data):
    """What the tools read of a recorded answer (OpenAlex authorships, Crossref references are heavy): the demo
    replays the same cards from a file a tenth of the size. Checked: the card built from the slim answer is equal."""
    if "api.openalex.org" in url and isinstance(data, dict):
        for r in data.get("results") or []:
            r["authorships"] = [{"author": {"display_name": (a.get("author") or {}).get("display_name")}}
                                for a in r.get("authorships") or []]  # fmt: skip
            src = ((r.get("primary_location") or {}).get("source") or {}).get("display_name")
            r["primary_location"] = {"source": {"display_name": src}} if src else {}
    if "api.crossref.org/works/" in url and isinstance(data, dict) and isinstance(data.get("message"), dict):
        data["message"] = {k: v for k, v in data["message"].items() if k in _CROSSREF_KEEP}
    return data


def _summary(tool: str, ctx) -> str:
    info = ctx.step_info or {}
    w = info.get("widget") or {}
    if tool == "get_statistics":
        c = ctx.charts[-1] if ctx.charts else {}
        return f"chart {info.get('series')} series, {info.get('values')} values, {len(c.get('rows') or [])} rows"
    if tool == "work_calendar" and w.get("school"):
        return f"{len(w['school'].get('periods') or [])} school periods, mode {w.get('mode')}"
    if tool == "work_calendar":
        return f"{len(w.get('holidays') or [])} holidays, mode {w.get('mode')}"
    if tool == "lookup_entity":
        return f"{w.get('title')} ({len(w.get('facts') or [])} facts, picture {'yes' if w.get('image') else 'no'})"
    if tool == "find_tenders":
        return f"{len(w.get('items') or [])} notices"
    if tool == "find_papers":
        return f"{len(w.get('items') or [])} works"
    if tool == "find_commune":
        return f"mode {w.get('mode')}, {len(w.get('communes') or [])} communes"
    if tool == "water_quality":
        s, y = w.get("sample") or {}, w.get("year") or {}
        return (f"{s.get('date')} {s.get('verdict')}, {len(s.get('params') or [])} key results, "
                f"{y.get('samples')} samples in 12 months, {(w.get('networks') or {}).get('count')} network(s)")
    if tool == "air_quality":
        n = w.get("now") or {}
        return (f"{w.get('at')} index {n.get('aqi')} {n.get('band')} (lead {n.get('lead')}), "
                f"{len(w.get('days') or [])} days, pollens {'covered' if (w.get('pollen') or {}).get('covered') else 'not covered'}")
    if tool == "natural_risks":
        c = w.get("counts") or {}
        return (f"mode {w.get('mode')}, {len(w.get('risks') or [])} risks listed ({c.get('here')} at the address, "
                f"{c.get('commune')} in the commune), report {'yes' if w.get('report') else 'no'}")
    if tool == "energy_label":
        return (f"{(w.get('place') or {}).get('label')}: {w.get('total')} diagnostics, top {w.get('top')}, "
                f"F+G {(w.get('sieves') or {}).get('pct')} %, medians {w.get('median')}, period {w.get('period')}")
    if tool == "fuel_prices":
        s = (w.get("stations") or [{}])[0]
        return (f"{(w.get('place') or {}).get('label')} {(w.get('fuel') or {}).get('key')}: {w.get('total')} stations "
                f"within {w.get('radius_km')} km, {w.get('ranked')} ranked, {w.get('stale')} too old, cheapest "
                f"{s.get('price')} € updated {s.get('updated')} at {s.get('distance_km')} km")
    if tool == "find_school":
        return (f"{(w.get('place') or {}).get('label')}: {w.get('all')} in the directory, {w.get('total')} match, "
                f"{len(w.get('schools') or [])} listed, counts {[(c.get('key'), c.get('n')) for c in w.get('counts') or []]}")
    if tool == "energy_now":
        n, s = w.get("now") or {}, w.get("slot") or {}
        return (f"{n.get('at')} {n.get('co2')} g/kWh {n.get('verdict')} (lag {n.get('lag_min')} min), "
                f"{len(w.get('curve') or [])} hours measured, slot {s.get('start')} ≈ {s.get('co2')} g")
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", help="write provider answers (URL -> JSON) for the scripted demo")
    ap.add_argument("--json", help="write the results table as JSON")
    ap.add_argument("--demo", action="store_true", help="the demo's asks instead of one case per provider")
    a = ap.parse_args(argv)
    pin = os.environ.get("BIRD_PIN_DNS", "0") not in ("0", "false", "")
    cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, pin_dns=pin)
    http = httpx.Client(trust_env=not pin, follow_redirects=False, timeout=15.0)
    seen: dict[str, object] = {}
    real = guard.fetch_bytes

    def spy(client, c, url, **kw):
        out = real(client, c, url, **kw)
        try:
            seen[url] = json.loads(out[2])
        except ValueError:
            pass
        return out

    guard.fetch_bytes = spy
    rows = []
    for provider, tool, args, lang in _demo_cases() if a.demo else CASES:
        ctx = Context(config=cfg, http=http, lang=lang)
        t0 = time.monotonic()
        try:
            OPENDATA_TOOLS[tool](dict(args), ctx)
            ok, what = bool((ctx.step_info or {}).get("widget") or ctx.charts), _summary(tool, ctx)
        except Exception as e:  # a provider down is a row of the table, not a crash
            ok, what = False, f"{type(e).__name__}: {e}"[:160]
        rows.append({"provider": provider, "tool": tool, "ok": ok, "seconds": round(time.monotonic() - t0, 2),
                     "result": what})  # fmt: skip
        print(f"{'OK  ' if ok else 'FAIL'} {provider:<24} {tool:<15} {rows[-1]['seconds']:>5}s  {what}")
    guard.fetch_bytes = real
    print(f"{sum(r['ok'] for r in rows)}/{len(rows)} providers answered")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    if a.record:
        from birds.web.demo_widgets import opendata_key

        old = json.loads(Path(a.record).read_text()) if Path(a.record).is_file() else {}
        old.update({opendata_key(u): _slim(u, v) for u, v in seen.items()})
        Path(a.record).write_text(json.dumps(old, ensure_ascii=False, sort_keys=True, indent=0))
        print(f"recorded {len(seen)} answers in {a.record}")
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
