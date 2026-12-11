"""Scripted demo of the widget tools: the REAL tool functions run on provider answers recorded on 2026-11-22
(``demo_data/``), so the demo shows exactly what a live run shows, with no network request. Maps are pre-rendered
images in ``static/demo/`` (made by ``scripts/demo_maps.py`` from OSM tiles, attribution burnt in). MET Norway
forecasts (``met_*.json``) were recorded on 2026-11-23 at 07:25 UTC: weather replays run at that instant
(``MET_RECORDED``), so « demain » is the 24th and the card says which day it shows."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

DATA = Path(__file__).parent / "demo_data"
MET_RECORDED = "2026-11-23T07:30:00+00:00"
# markets (get_quote): CoinGecko and ECB answers recorded by scripts/finance_live.py --demo --record (finance.json);
# replays run at that instant, so the card's dates and ranges are those of the recording
FINANCE_RECORDED = "2026-11-28T09:30:00+00:00"
_MET = {
    (45.7578, 4.832): "lyon",
    (50.6366, 3.0635): "lille",
    (51.5074, -0.1278): "london",
    (47.2186, -1.5541): "nantes",
}
STATIC_DEMO = Path(__file__).parent / "static" / "demo"
SAMPLES_DAY = "2026-12-09"  # « today » of fuel.json and schools.json (scripts/opendata_samples.py RECORDED)


def _load(name: str):
    p = DATA / name
    return p.read_text(encoding="utf-8") if name.endswith(".xml") else json.loads(p.read_text(encoding="utf-8"))


def opendata_key(url: str) -> str:
    """A recorded open-data URL without the dates the tools compute from today (BOAMP « published since »,
    OpenAlex « from »), so a replay matches on any day."""
    import re

    return re.sub(r"(?:19|20)\d\d-\d\d-\d\d", "DATE", url)


def _words_folded(key: str) -> str | None:
    """An OpenAlex search with its words in a fixed order: OpenAlex matches every word of ``search`` wherever it
    stands, so « sodium-ion batteries » (the English starter) and « batteries sodium-ion » (the French one) ask the
    same thing and replay the same recorded answer. Other providers are never folded (None)."""
    u = urlsplit(key)
    if u.hostname != "api.openalex.org" or "search=" not in u.query:
        return None
    parts = [
        "search=" + "+".join(sorted(p[7:].lower().split("+"))) if p.startswith("search=") else p
        for p in u.query.split("&")
    ]
    return u._replace(query="&".join(parts)).geturl()


_OPENDATA: dict | None = None
_FOLDED: dict = {}


def _opendata(url: str):
    global _OPENDATA
    if _OPENDATA is None:
        _OPENDATA = {}
        # finance: markets (scripts/finance_live.py --demo); route: road routes and their geocoding
        # (scripts/route_live.py --record)
        # water.json: Hub'Eau answers, once recorded live (scripts/opendata_live.py --demo --record); never hand-made
        # air.json, risks.json: Open-Meteo and Géorisques answers recorded live on 2026-12-09 (scripts/opendata_live.py
        # --record; Lille's air, the risks of Roubaix and of 20 avenue de Ségur, Paris)
        # dpe.json: ADEME's aggregates recorded live on 2026-12-09 (Roubaix, the postcode 75011)
        # fuel.json, schools.json: NOT recordings. Hand-written samples in the datasets' shape, marked
        # ``bird_sample`` so the cards say « exemple de démonstration » (scripts/opendata_samples.py); to be replaced
        # by live recordings (scripts/opendata_live.py --record) as soon as the two hosts are reachable
        for name in ("opendata.json", "finance.json", "route.json", "identifier.json", "water.json", "air.json",
                     "risks.json", "dpe.json", "fuel.json", "schools.json"):
            p = DATA / name
            _OPENDATA.update(json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {})
        _FOLDED.update({f: v for k, v in _OPENDATA.items() if (f := _words_folded(k))})
    key = opendata_key(url)
    got = _OPENDATA.get(key)
    if got is None and (f := _words_folded(key)):
        got = _FOLDED.get(f)
    return got


# recipes (find_recipe): the demo's two recipe pages are Bird's own (written by the team for the demo, served by this
# app under /static/demo/), read from disk as the page a search would have opened. Never a publisher's recipe copied
# by hand
RECIPE_PAGES = (
    {"file": "recette-crepes.html", "url": "https://www.askbird.io/static/demo/recette-crepes.html",
     "title": "Crêpes : recette de démonstration de Bird",
     "snippet": "La pâte à crêpes de base : farine, œufs, lait, beurre fondu. Pour 4 personnes."},
    {"file": "recipe-pancakes.html", "url": "https://www.askbird.io/static/demo/recipe-pancakes.html",
     "title": "Pancakes: Bird's demo recipe",
     "snippet": "Basic fluffy pancakes: flour, baking powder, milk, egg, melted butter. 4 servings."},
)  # fmt: skip


def _recipe(key: str):
    """``search:<dish>`` → the demo pages whose title names the dish; ``page:<url>`` → that page's HTML."""
    from birds.harness import recipes

    kind, _, rest = key.partition(":")
    if kind == "search":
        return [{"title": p["title"], "url": p["url"], "snippet": p["snippet"]} for p in RECIPE_PAGES
                if recipes.match(rest, {"title": p["title"].split(":")[0]}) >= 0.66]  # fmt: skip
    page = next((p for p in RECIPE_PAGES if p["url"] == rest), None)
    return (STATIC_DEMO / page["file"]).read_text(encoding="utf-8") if page else None


def recorded(url: str):
    """The recorded answer for a provider URL built by the tools (unknown queries: nothing found)."""
    if url.startswith("bird-recipe:"):
        return _recipe(url[len("bird-recipe:"):])
    from birds.harness.tools.opendata.http import HOSTS as OPENDATA_HOSTS

    u = urlsplit(url)
    if (u.hostname or "") in OPENDATA_HOSTS:  # open data, recorded by scripts/opendata_live.py --demo
        got = _opendata(url)
        if got is not None:
            return got
        # not recorded: as a missing page, never invented (and never « no sample published » for the tap water)
        # (OpenAlex too: « No work found » on lithium batteries would be a false answer, review of audit 4)
        if u.hostname in ("fr.wikipedia.org", "en.wikipedia.org", "api.crossref.org", "api.openalex.org",
                          "hubeau.eaufrance.fr", "odre.opendatasoft.com"):
            from birds.harness.guard import ToolError

            raise ToolError("HTTP 404")  # not recorded: as a missing page, never invented
        if u.hostname in ("air-quality-api.open-meteo.com", "georisques.gouv.fr", "data.ademe.fr",
                          "data.economie.gouv.fr") or "/fr-en-annuaire-education/" in u.path:
            # not recorded: the tool fails and the demo says « not in the recording »; never an index or a risk
            # made up, and never Géorisques' own « no report here » (its 404) for a place the demo did not ask
            return None
        if u.hostname not in ("calendrier.api.gouv.fr", "data.geopf.fr"):
            return {}
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    host, text = u.hostname or "", (q.get("q") or "").lower()
    if host.endswith("ecb.europa.eu"):
        return _load("ecb_daily.xml")
    if host == "calendrier.api.gouv.fr":
        return _load("feries_metropole_2026.json") if "2026" in u.path else {}
    if host == "recherche-entreprises.api.gouv.fr":
        # only what was recorded: AIRBUS by name or by its SIREN; any other company finds nothing (never AIRBUS)
        if text.replace(" ", "") == "383474814":
            return _load("entreprises_siren.json")
        # a namesake's SIREN (the card's « Plusieurs entreprises portent ce nom » list): its own recorded record
        if text.replace(" ", "").isdigit():
            rec = _load("entreprises_airbus.json")
            same = [r for r in rec.get("results") or [] if str(r.get("siren")) == text.replace(" ", "")[:9]]
            return {**rec, "results": same, "total_results": len(same)}
        return (
            _load("entreprises_airbus.json")
            if "airbus" in text
            else {"results": [], "total_results": 0, "page": 1, "per_page": 3, "total_pages": 0}
        )
    if host == "data.geopf.fr" or host == "api-adresse.data.gouv.fr":
        # lists of addresses and towns (« montre sur une carte : 10 rue de Rivoli Paris ; … »), recorded 2026-11-27
        lists = _load("geopf_lists.json")
        key = f"{text}|{q.get('type', '')}"
        if key in lists:
            return lists[key]
        return _load("geopf_segur.json") if "ségur" in text or "segur" in text else {"features": []}
    if host == "photon.komoot.io":
        return _load("photon_tour_eiffel.json") if "eiffel" in text else {"features": []}
    if host == "nominatim.openstreetmap.org":
        got = _opendata(url)  # the ends of the recorded road routes (scripts/route_live.py)
        if got is not None:
            return got
        if "viewbox" in q and "restaurant" in text:
            return _load("nominatim_restaurants_viewbox.json")
        for key, name in (("gare de lyon", "gare_de_lyon"), ("part-dieu", "lyon_part_dieu"),
                          ("lille europe", "lille_europe"), ("nantes", "nantes"), ("eiffel", "tour_eiffel"),
                          ("lyon", "lyon"), ("lille", "lille"), ("london", "london"), ("londres", "london")):  # fmt: skip
            if key in text:
                return _load(f"nominatim_{name}.json")
        return []
    if host == "api.met.no":
        try:
            lat, lon = float(q.get("lat", "")), float(q.get("lon", ""))
        except ValueError:
            return {}
        near = min(_MET, key=lambda k: (k[0] - lat) ** 2 + (k[1] - lon) ** 2)
        if abs(near[0] - lat) < 0.05 and abs(near[1] - lon) < 0.05:
            return _load(f"met_{_MET[near]}.json")
        return {"type": "Feature", "properties": {"timeseries": []}}
    return {}


def map_file(c, z: int) -> str:
    return hashlib.sha256(json.dumps([round(c[0], 6), round(c[1], 6), int(z)]).encode()).hexdigest()[:16] + ".webp"


def localise_maps(widgets: list[dict]) -> list[dict]:
    """Point each map at its pre-rendered image (zoom buttons are then hidden: the demo has one image per map)."""
    for w in widgets:
        m = w.get("map")
        if m:
            f = map_file(m["c"], m["z"])
            if (STATIC_DEMO / f).is_file():
                m["src"], m["static"] = f"/static/demo/{f}", True
    return widgets


def run_tool(tool: str, args: dict, lang: str, charts: list | None = None, **ctx_extra):
    """(result text, step info) of a widget tool on recorded data; ``charts`` receives the charts it drew
    (get_statistics)."""
    import tempfile

    from birds.harness import Config, Context
    from birds.harness.tools import TOOLS

    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = recorded
    for k, v in ctx_extra.items():  # a drawing: the user's words and the drawing shown (birds/harness/tools/draw.py)
        setattr(ctx, k, v)
    if tool == "get_weather":
        from datetime import datetime

        ctx.now = datetime.fromisoformat(MET_RECORDED)  # the instant the forecasts were recorded
    if tool == "get_quote":
        from datetime import datetime

        ctx.now = datetime.fromisoformat(FINANCE_RECORDED)  # the instant the prices were recorded
    if tool in ("fuel_prices", "find_school"):
        from datetime import date

        ctx.today = date.fromisoformat(SAMPLES_DAY)  # the day the samples are written for (the prices' age)
    text = TOOLS[tool](args, ctx)
    if charts is not None:
        charts.extend(ctx.charts)
    return text, dict(ctx.step_info or {}), list(ctx.sources)
