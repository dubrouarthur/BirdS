"""fuel_prices: the cheapest stations for one fuel near a French commune, postcode or address, from the government's
open data « Prix des carburants en France - Flux instantané - v2 » (data.economie.gouv.fr, Opendatasoft Explore
v2.1, keyless, Licence Ouverte 2.0; the prices the stations declare on prix-carburants.gouv.fr, refreshed every ten
minutes).

« Prix du gazole à Lyon », « station la moins chère près de Nantes pour du SP95 », "cheapest diesel near Lille":
the place is found the way the other cards find it (a commune on geo.api.gouv.fr, an address on the Base Adresse
Nationale; a postcode is asked as it is, on the dataset's own ``cp`` field), then **one request**: the stations
selling that fuel within ``RADIUS_KM`` of the point (or with that postcode), cheapest first. An empty circle is
asked once more at ``WIDE_KM`` (the countryside), never further.

What the card says, and no more than the data hold:
- each price with **the day the station declared it**: a price declared more than ``OLD_DAYS`` days ago is flagged
  in words, one older than ``MAX_DAYS`` days is never ranked as « the cheapest » (it is counted and said);
- the day only, never « 25 minutes ago »: the feed writes its times with a ``+00:00`` suffix that reusers report
  to be Paris time, so an hour-precise age would be a guess;
- the address, the town and the distance as the crow flies; the dataset publishes **no brand and no station
  name**, so none is shown; an address typed by the user is geocoded, and only a point rounded to about 100 m
  leaves for the dataset.

NOT verified live: the session that wrote this tool (2026-12-09) had no network route to data.economie.gouv.fr.
The request and the answer's shape come from the dataset's published field names as real clients use them
(``id``, ``adresse``, ``ville``, ``cp``, ``geom``, ``latitude`` / ``longitude`` in 1e-5 degrees,
``<fuel>_prix`` as a number, ``<fuel>_maj`` as an ISO date-time, ``horaires_automate_24_24`` « Oui » / « Non »;
``{"total_count": n, "results": [...]}``); tests/fixtures/fuel_*.json are **recorded-shape fixtures written by
hand**, not recorded answers. Run ``scripts/opendata_live.py`` (cases « Prix des carburants ») before relying on
it, and re-record the demo with ``--record birds/web/demo_data/fuel.json``. Two spellings of the circle filter
are tried (``distance(geom, …)``, the one seen in working clients, then ``within_distance(geom, …)`` on HTTP 400).
"""

from __future__ import annotations

import math
import re
from datetime import date

from birds.harness.guard import ToolError

from . import http
from .commune import best_commune, looks_like_address
from .countries import fold

DATASET = "prix-des-carburants-en-france-flux-instantane-v2"
API = f"https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/{DATASET}/records"
PAGE = f"https://data.economie.gouv.fr/explore/dataset/{DATASET}/"
OFFICIAL = "https://www.prix-carburants.gouv.fr/"
SOURCE = {"label": "Prix des carburants en France, flux instantané (ministère de l'Économie)", "url": PAGE}
LICENSE = {"label": "Licence Ouverte 2.0", "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"}
# key (the dataset's field prefix) -> (label on the pump, words that name it, folded)
FUELS: dict[str, tuple[str, str]] = {
    "gazole": ("Gazole", r"gazole|gasoil|gas-?oil|diesel"),
    "e10": ("SP95-E10", r"sp\s?95[\s-]?e\s?10|e\s?10|sans[\s-]?plomb\s?95[\s-]?e\s?10"),
    "sp95": ("SP95", r"sp\s?95|sans[\s-]?plomb\s?95|unleaded\s?95"),
    "sp98": ("SP98", r"sp\s?98|sans[\s-]?plomb\s?98|unleaded\s?98|super\s?98"),
    "e85": ("Superéthanol E85", r"e\s?85|super\s?ethanol|bio\s?ethanol|ethanol"),
    "gplc": ("GPLc", r"gplc?|lpg|autogas"),
}
LABELS_EN = {"gazole": "diesel (gazole)", "e85": "E85 (superéthanol)", "gplc": "LPG (GPLc)"}  # the others read the same
DEFAULT_FUEL = "gazole"  # the fuel shown when the user names none (the card and the answer say which one it is)
_GENERIC_PETROL = re.compile(r"essence|sans[\s-]?plomb|petrol|unleaded|gasoline")
RADIUS_KM, WIDE_KM = 10, 25
LIMIT = 40  # cheapest stations read; the card shows SHOWN of them
SHOWN = 5
OLD_DAYS = 3  # a price declared longer ago than this is flagged on its line
MAX_DAYS = 30  # … and longer ago than this, it is never ranked (a station that stopped declaring)
_POSTCODE = re.compile(r"\d{5}")
_PRICE_RANGE = (0.3, 5.0)  # euros per litre (per kg never: the feed holds road fuels only)


def fuel_key(text) -> str:
    """The dataset's fuel for these words ('' when none is named): « diesel » → gazole, « essence » → e10 (SP95-E10,
    the unleaded sold almost everywhere), « SP95 » → sp95."""
    t = fold(str(text or "")).strip()
    if not t:
        return ""
    if t in FUELS:
        return t
    for key in ("e10", "e85", "sp98", "sp95", "gazole", "gplc"):  # « SP95-E10 » before « SP95 »
        if re.search(rf"(?<![a-z0-9])(?:{FUELS[key][1]})(?![a-z0-9])", t):
            return key
    return "e10" if _GENERIC_PETROL.search(t) else ""


def _num(v) -> float | None:
    try:
        x = float(str(v).replace(",", ".")) if v is not None and not isinstance(v, bool) else None
    except ValueError:
        return None
    return x if x is not None and math.isfinite(x) else None


def _day(v) -> str:
    s = str(v or "")[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return ""


def _point(r: dict) -> tuple[float, float] | None:
    """(lat, lon) of a station: ``geom`` ({"lon", "lat"}), else ``latitude`` / ``longitude`` in 1e-5 degrees."""
    g = r.get("geom")
    lat, lon = (_num(g.get("lat")), _num(g.get("lon"))) if isinstance(g, dict) else (None, None)
    if lat is None or lon is None:
        lat, lon = _num(r.get("latitude")), _num(r.get("longitude"))
        if lat is None or lon is None:
            return None
        lat, lon = lat / 100000, lon / 100000
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat or lon) else None


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance in km (haversine)."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0088 * 2 * math.asin(min(1.0, math.sqrt(h)))


def _title(s: str) -> str:
    """« SAINT-DENIS-LÈS-BOURG » reads « Saint-Denis-Lès-Bourg »; a mixed-case town is the station's own spelling."""
    return s.title() if s.isupper() else s


def card(place: dict, key: str, data, today: date, *, assumed: bool = False, radius: int | None = None) -> dict | None:
    """The card's data from one answer of the dataset (pure: the tests and the demo call it on recorded answers).
    ``None`` when the answer is not a table of records."""
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list) or key not in FUELS:
        return None
    here = (place["lat"], place["lon"]) if place.get("lat") is not None and place.get("lon") is not None else None
    stations, stale, seen = [], 0, set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        price, day = _num(r.get(f"{key}_prix")), _day(r.get(f"{key}_maj"))
        sid = str(r.get("id") or "")[:12]
        if price is None or not (_PRICE_RANGE[0] <= price <= _PRICE_RANGE[1]) or sid in seen:
            continue
        seen.add(sid)
        age = (today - date.fromisoformat(day)).days if day else None
        if age is None or age > MAX_DAYS:
            stale += 1  # no declared day, or a station that stopped declaring: counted, never ranked
            continue
        pt = _point(r)
        dist = round(km(here, pt), 1) if here and pt else None
        stations.append({
            "id": sid, "address": _title(http.clean(r.get("adresse"), 90)), "city": _title(http.clean(r.get("ville"), 60)),
            "postcode": str(r.get("cp") or "")[:5], "price": round(price, 3), "updated": day,
            "age_days": max(0, age), "old": age > OLD_DAYS, "distance_km": dist,
            "auto24": fold(str(r.get("horaires_automate_24_24") or "")) == "oui",
        })  # fmt: skip
    stations.sort(key=lambda s: (s["price"], s["distance_km"] if s["distance_km"] is not None else 1e9))
    total = data.get("total_count")
    total = total if isinstance(total, int) and not isinstance(total, bool) and 0 <= total < 100_000 else len(rows)
    shown = stations[:SHOWN]
    return {
        "type": "fuel", "v": 1,
        "fuel": {"key": key, "label": FUELS[key][0]}, "assumed": bool(assumed),
        "place": {"kind": place["kind"], "label": http.clean(place.get("label"), 120),
                  "postcode": str(place.get("postcode") or "")[:5]},
        "radius_km": radius if place["kind"] != "postcode" else None,
        "total": total, "ranked": len(stations), "stale": stale, "stations": shown,
        "old_days": OLD_DAYS, "max_days": MAX_DAYS, "asof": today.isoformat(),
        "official": OFFICIAL, "source": SOURCE, "license": LICENSE,
        # a hand-written sample (the demo before its live recording) says so on the card; the dataset never sets it
        "sample": bool(data.get("bird_sample")),
    }  # fmt: skip


def locate(ctx, q: str) -> dict | None:
    """What the words name: a postcode (asked as it is), a French address (the BAN) or a French commune."""
    if _POSTCODE.fullmatch(q):
        return {"kind": "postcode", "label": q, "postcode": q, "lat": None, "lon": None}
    if looks_like_address(q):
        from .risks import locate_address

        a = locate_address(ctx, q)
        # about 100 m: the station search needs no more, and the exact door never leaves for the dataset
        return a and {"kind": "address", "label": a["label"], "postcode": "", "lat": round(a["lat"], 3), "lon": round(a["lon"], 3)}
    com = best_commune(ctx, q)
    if com is None or com["lat"] is None or com["lon"] is None:
        return None
    return {"kind": "commune", "label": com["name"], "lat": com["lat"], "lon": com["lon"],
            "postcode": com["postcodes"][0] if len(com["postcodes"]) == 1 else ""}  # fmt: skip


def query_url(place: dict, key: str, radius: int = RADIUS_KM, spelling: str = "distance") -> str:
    """The one request: the stations selling ``key`` there, cheapest first. Every part is built here from the fuel's
    fixed key, five digits or two numbers: never a word of the user in the query language."""
    if place["kind"] == "postcode":
        where = f'cp="{place["postcode"]}"'
    else:
        where = f"{spelling}(geom, geom'POINT({place['lon']:.3f} {place['lat']:.3f})', {int(radius)}km)"
    return http.url(API, {
        "select": f"id,adresse,ville,cp,geom,latitude,longitude,{key}_prix,{key}_maj,horaires_automate_24_24",
        "where": f"{where} and {key}_prix is not null", "order_by": f"{key}_prix", "limit": LIMIT,
    })  # fmt: skip


def _ask(ctx, place: dict, key: str, radius: int):
    try:
        return http.get(ctx, query_url(place, key, radius))
    except ToolError as e:
        if place["kind"] == "postcode" or not str(e).startswith("HTTP 400"):
            raise
        return http.get(ctx, query_url(place, key, radius, "within_distance"))  # the other spelling of the circle


def fetch(ctx, place: dict, key: str) -> tuple[dict, int]:
    """(the answer, the radius it was asked at): ``WIDE_KM`` once when the first circle holds no station."""
    data = _ask(ctx, place, key, RADIUS_KM)
    if place["kind"] != "postcode" and isinstance(data, dict) and not data.get("results"):
        return _ask(ctx, place, key, WIDE_KM), WIDE_KM
    return data, RADIUS_KM


def _eur(p: float, lang: str) -> str:
    s = f"{p:.3f}"
    return f"{s.replace('.', ',')} €/L" if lang == "fr" else f"€{s}/L"


def _km(d: float, lang: str) -> str:
    return f"{d:.1f}".replace(".", ",") + " km" if lang == "fr" else f"{d:.1f} km"


def where_text(w: dict, lang: str) -> str:
    p = w["place"]
    if p["kind"] == "postcode":
        return f"le code postal {p['postcode']}" if lang == "fr" else f"postcode {p['postcode']}"
    r = w["radius_km"]
    if lang == "fr":
        return f"{r} km autour de {'« ' + p['label'] + ' »' if p['kind'] == 'address' else p['label']}"
    return f"{r} km around {p['label']}"


def fuel_prices(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    q = " ".join(str(args.get("place") or args.get("commune") or args.get("postcode") or "").split())[:160]
    if len(q) < 2:
        raise ToolError("place is empty: ask the user which French commune, postcode or address")
    named = fuel_key(args.get("fuel"))
    key = named or DEFAULT_FUEL
    if getattr(ctx, "attached", False):
        from birds.harness.tools.places import own_words

        if not own_words(q, ctx.request):
            raise ToolError("a place read in an attached file is never looked up; ask the user to type it")
    today = getattr(ctx, "today", None) or date.today()
    place = locate(ctx, q)
    if place is None:
        ctx.step_info = {"found": 0}
        return (f"Aucune commune ni adresse française reconnue pour « {q} ». Dis-le et demande la commune ou le code "
                "postal ; n'invente aucun prix." if lang == "fr" else
                f"No French commune or address recognised for '{q}'. Say so and ask for the commune or the postcode; "
                "invent no price.")  # fmt: skip
    data, radius = fetch(ctx, place, key)
    w = card(place, key, data, today, assumed=not named, radius=radius)
    if w is None:
        raise ToolError("the fuel price service returned no table")
    label, where = (w["fuel"]["label"] if lang == "fr" else LABELS_EN.get(key, w["fuel"]["label"])), where_text(w, lang)
    if not w["stations"]:
        ctx.step_info = {"found": 0}
        stale = w["stale"]
        if lang == "fr":
            why = (f"{stale} station{'s' if stale > 1 else ''} n'{'ont' if stale > 1 else 'a'} déclaré aucun prix depuis plus de "
                   f"{MAX_DAYS} jours" if stale else "aucune station ne déclare ce carburant")  # fmt: skip
            return (f"Pas de prix récent du {label} dans {where} ({why}) dans les données ouvertes du gouvernement. Dis-le "
                    f"simplement, propose une commune voisine ou un autre carburant, et donne le site officiel {OFFICIAL} ; "
                    "n'invente aucun prix.")  # fmt: skip
        why = (f"{stale} station{'s' if stale > 1 else ''} declared no price for more than {MAX_DAYS} days" if stale
               else "no station declares this fuel")  # fmt: skip
        return (f"No recent {label} price within {where} ({why}) in the French government's open data. Say so, offer a "
                f"nearby commune or another fuel, and give the official site {OFFICIAL}; invent no price.")  # fmt: skip
    n = http.cite(ctx, PAGE)
    ctx.step_info = {"widget": w, "label": "prix-carburants.gouv.fr", "found": len(w["stations"])}
    lines = []
    for i, s in enumerate(w["stations"], 1):
        place_txt = ", ".join(x for x in (s["address"], f"{s['postcode']} {s['city']}".strip()) if x)
        dist = f", à {_km(s['distance_km'], lang)}" if (s["distance_km"] is not None and lang == "fr") else (
            f", {_km(s['distance_km'], lang)} away" if s["distance_km"] is not None else "")  # fmt: skip
        if lang == "fr":
            old = f" (prix ancien : déclaré il y a {s['age_days']} jours)" if s["old"] else ""
            lines.append(f"{i}. {_eur(s['price'], lang)}, {place_txt}{dist}, prix déclaré le {s['updated']}{old}")
        else:
            old = f" (old price: declared {s['age_days']} days ago)" if s["old"] else ""
            lines.append(f"{i}. {_eur(s['price'], lang)}, {place_txt}{dist}, price declared on {s['updated']}{old}")
    body = " ; ".join(lines) if lang == "fr" else "; ".join(lines)
    if lang == "fr":
        assumed = (f" L'utilisateur n'a pas nommé de carburant : c'est le {label} qui est montré, dis-le et propose les "
                   "autres (SP95-E10, SP95, SP98, E85, GPLc)." if w["assumed"] else "")  # fmt: skip
        stale = (f" {w['stale']} station{'s' if w['stale'] > 1 else ''} écartée{'s' if w['stale'] > 1 else ''} du classement : "
                 f"aucun prix déclaré depuis plus de {MAX_DAYS} jours." if w["stale"] else "")  # fmt: skip
        return (f"Prix du {label} déclarés par les stations dans {where} (données ouvertes du gouvernement, "
                f"{w['total']} station{'s' if w['total'] > 1 else ''} vendant ce carburant), du moins cher au plus cher : {body}."
                f"{stale}{assumed} Une fiche est affichée sous ta réponse : réponds en 2 ou 3 phrases avec ces prix et ces "
                "dates exacts, la station la moins chère d'abord. Réserves à dire : ce sont les prix déclarés par les "
                "stations, ils ont pu changer depuis ; signale tout prix marqué ancien ; les distances sont à vol d'oiseau. "
                "Les données ne donnent ni l'enseigne ni le nom des stations : n'en invente aucun, cite l'adresse. "
                f"Ne calcule ni plein ni économie que l'utilisateur n'a pas demandés. Source à citer : [{n}].")  # fmt: skip
    assumed = (f" The user named no fuel: {label} is shown, say so and offer the others (SP95-E10, SP95, SP98, E85, "
               "LPG)." if w["assumed"] else "")  # fmt: skip
    stale = (f" {w['stale']} station{'s' if w['stale'] > 1 else ''} left out of the ranking: no price declared for more "
             f"than {MAX_DAYS} days." if w["stale"] else "")  # fmt: skip
    return (f"{label[:1].upper()}{label[1:]} prices declared by the stations within {where} (French government open data, {w['total']} "
            f"station{'s' if w['total'] > 1 else ''} selling this fuel), cheapest first: {body}.{stale}{assumed} A card is "
            "shown under your answer: answer in 2 or 3 sentences with these exact prices and dates, the cheapest station "
            "first. Reserves to state: these are the prices the stations declared, they may have changed since; point out "
            "any price marked old; distances are as the crow flies. The data give neither the brand nor the name of a "
            "station: invent none, quote the address. Compute no fill-up cost or saving the user did not ask for. "
            f"Source to cite: [{n}].")  # fmt: skip
