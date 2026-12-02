"""route_travel: a road route between two places in France, its duration and distance, by car, on foot or by bike,
drawn on the map (IGN Géoplateforme route service, BD TOPO® graph, Licence Ouverte 2.0).

« Combien de temps Paris-Lyon en voiture ? », « trajet à pied de la gare de Lyon au Louvre », « how long to cycle
from Nantes to Saint-Nazaire »: both ends are geocoded with the map's own geocoders (birds.harness.geo, the same
policy as find_places: BAN for a postal address, Nominatim otherwise), then the server asks
``data.geopf.fr/navigation/itineraire`` (resource ``bdtopo-osrm``, keyless) through the open-data HTTP path
(egress guard, cache, one request a second on the route lane, the service's own published limit).

The service computes car and pedestrian routes. A bike route is not offered by it: the card then shows an
ESTIMATE, the pedestrian route's distance at ``BIKE_KMH`` (said on the card and to the model), never a measured
time. Every figure of the card comes from the service's answer (distance, duration, the encoded polyline), the
straight-line distance from the two geocoded points; nothing is guessed. Outside France (the graph covers France
and its overseas départements) the tool says so and gives the straight-line distance only.
"""

from __future__ import annotations

import math
import re
from urllib.parse import quote

from birds.harness import cachepolicy, geo
from birds.harness.guard import Blocked, ToolError

from . import http

ROUTE = "https://data.geopf.fr/navigation/itineraire"
RESOURCE = "bdtopo-osrm"
LANE = "data.geopf.fr/navigation"  # its own rate lane: « x-ratelimit-limit-second: 1 » on the route service
LANE_GAP = 1.05
geo.INTERVALS.setdefault(LANE, LANE_GAP)
TTL = 86400.0  # the fallback life (cachepolicy « routes »: 1 day; the answer itself says « max-age=1814400 »)
PAGE = "https://geoservices.ign.fr/documentation/services/services-geoplateforme/itineraire"
LICENSE = {"label": "Licence Ouverte 2.0", "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"}
SOURCE = {"label": "IGN Géoplateforme — itinéraire (BD TOPO®)", "url": PAGE}
MODES = ("car", "pedestrian", "bike")
BIKE_KMH = 15.0  # the bike estimate: a steady everyday pace on the pedestrian route (said on the card)
WALK_AUTO_M = 2000  # no mode said and the ends this close (straight line): the walk is the useful answer
MAX_POINTS = 240  # the line drawn on the card, simplified (Douglas-Peucker) under this many points
HOME = {"FR", "GP", "MQ", "GF", "RE", "YT"}  # the graph: metropolitan France and the overseas départements

_MODE_WORDS = {
    "car": re.compile(
        r"\b(?:voiture|auto(?:mobile)?|en\s+caisse|conduire|conduite|car|drive|driving|by\s+road)\b", re.I
    ),
    "pedestrian": re.compile(r"\b(?:[àa]\s+pied|pi[ée]ton\w*|marche|marchant|walk\w*|on\s+foot|foot)\b", re.I),
    "bike": re.compile(r"\b(?:v[ée]lo|bicyclette|cycl\w*|bike|biking|bicycle|vtc|vae)\b", re.I),
}


def mode_of(value) -> str:
    """« voiture », « à pied », « vélo », « walking »… -> car | pedestrian | bike, or '' when none is said."""
    v = str(value or "").strip().lower()
    if v in MODES:
        return v
    for mode, rx in _MODE_WORDS.items():
        if rx.search(v):
            return mode
    return {"foot": "pedestrian", "walk": "pedestrian", "bicycle": "bike", "cycling": "bike"}.get(v, "")


# ---------------------------------------------------------------- geometry (pure)


def decode_polyline(s: str, precision: int = 5) -> list[tuple[float, float]]:
    """Google's encoded polyline (the service's ``geometryFormat=polyline``) -> [(lat, lon), …]."""
    pts, i, lat, lon, f = [], 0, 0, 0, 10**precision
    n = len(s or "")
    while i < n:
        vals = []
        for _ in (0, 1):
            shift = res = 0
            while True:
                if i >= n:
                    raise ValueError("truncated polyline")
                b = ord(s[i]) - 63
                i += 1
                res |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            vals.append(~(res >> 1) if res & 1 else res >> 1)
        lat += vals[0]
        lon += vals[1]
        pts.append((lat / f, lon / f))
    return pts


def _xy(p: tuple[float, float]) -> tuple[float, float]:
    """Metres on a local plane (equirectangular), enough to simplify a line."""
    return p[1] * 111_320.0 * math.cos(math.radians(p[0])), p[0] * 110_540.0


def simplify(pts: list[tuple[float, float]], max_points: int = MAX_POINTS) -> list[tuple[float, float]]:
    """Douglas-Peucker, the tolerance doubled until the line fits ``max_points`` (ends always kept)."""
    if len(pts) <= max_points:
        return list(pts)
    xy = [_xy(p) for p in pts]

    def run(tol: float) -> list[int]:
        keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
        while stack:
            a, b = stack.pop()
            (ax, ay), (bx, by) = xy[a], xy[b]
            dx, dy = bx - ax, by - ay
            norm = math.hypot(dx, dy) or 1.0
            best, at = -1.0, -1
            for k in range(a + 1, b):
                px, py = xy[k]
                d = abs(dy * (px - ax) - dx * (py - ay)) / norm
                if d > best:
                    best, at = d, k
            if at > 0 and best > tol:
                keep.add(at)
                stack += [(a, at), (at, b)]
        return sorted(keep)

    span = max(math.hypot(xy[-1][0] - xy[0][0], xy[-1][1] - xy[0][1]), 200.0)
    tol = span / 4000.0
    for _ in range(24):
        idx = run(tol)
        if len(idx) <= max_points:
            return [pts[k] for k in idx]
        tol *= 2
    return [pts[0], pts[-1]]


# ---------------------------------------------------------------- the main legs (the service's steps, summarised)

MAX_LEGS = 6  # the card's « Étapes principales »: the longest named roads, in order, the first and last always kept
# the BD TOPO names are upper case with abbreviated kinds (« R DE RIVOLI », « QU DE GESVRES »)
_KINDS = {"R": "Rue", "AV": "Avenue", "BD": "Boulevard", "QU": "Quai", "PL": "Place", "CHE": "Chemin", "RTE": "Route",
          "ALL": "Allée", "IMP": "Impasse", "CRS": "Cours", "SQ": "Square", "VOI": "Voie", "PRV": "Parvis",
          "PAS": "Passage", "RPT": "Rond-point", "SENT": "Sentier", "PROM": "Promenade", "ESP": "Esplanade",
          "FG": "Faubourg", "CAR": "Carrefour", "PTE": "Porte", "PONT": "Pont", "AUT": "Autoroute", "BRE": "Bretelle",
          "CHS": "Chaussée", "VLA": "Villa", "CITE": "Cité", "HAM": "Hameau", "LD": "Lieu-dit", "TRA": "Traverse"}  # fmt: skip
_SMALL = {"de", "du", "des", "la", "le", "les", "à", "a", "au", "aux", "et", "en", "sur", "sous", "d", "l"}


def road_name(raw) -> str:
    """« R DE LA COUTELLERIE » -> « Rue de la Coutellerie »; a name in mixed case (« Autoroute du Soleil ») is kept;
    « A6 », « N7 », « D 906 » stay as written. Several names (« A/B »): the first."""
    s = http.clean(str(raw or "").split("/")[0], 80).strip()
    if not s or s != s.upper():
        return s
    words = s.split()
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i == 0 and w in _KINDS:
            out.append(_KINDS[w])
        elif re.fullmatch(r"[A-Z]{1,3}\d+[A-Z]?|[IVXL]+|\d+\w*", w):  # a road number, a Roman numeral, « 8 MAI »
            out.append(w)
        elif "'" in w:  # « D'ITALIE » -> « d'Italie »
            head, tail = w.split("'", 1)
            out.append(f"{head.lower() if i else head.capitalize()}'{tail.capitalize()}")
        elif i and lw in _SMALL:
            out.append(lw)
        else:
            out.append("-".join(p.capitalize() for p in lw.split("-")))
    return " ".join(out)


def legs(steps, total_m: float) -> list[dict]:
    """The service's turn-by-turn steps folded into the roads taken: consecutive steps on the same road are one leg
    (« Autoroute du Soleil », 446 km; an unnamed link between two of its steps counts for neither), then the
    longest named legs (at least 1.5 % of the trip), in their order, the first and last roads always kept.
    Distances are the service's own, summed; nothing is added."""
    rows: list[dict] = []
    for s in steps if isinstance(steps, list) else []:
        if not isinstance(s, dict):
            continue
        try:
            d = float(s.get("distance") or 0.0)
        except (TypeError, ValueError):
            continue
        name = road_name((s.get("attributes") or {}).get("name"))
        key = name.lower()
        if not name:  # an unnamed link (a slip road, a roundabout): counted on no road, never breaks one
            continue
        if rows and key == rows[-1]["_key"]:
            rows[-1]["distance_m"] += d
            continue
        rows.append({"_key": key, "road": name, "distance_m": d})
    if not rows:
        return []
    floor = max(0.015 * (total_m or 0.0), 100.0)
    keep = {0, len(rows) - 1}
    for i in sorted(range(len(rows)), key=lambda i: -rows[i]["distance_m"]):
        if len(keep) >= MAX_LEGS:
            break
        if rows[i]["distance_m"] >= floor:
            keep.add(i)
    return [{"road": rows[i]["road"], "distance_m": int(round(rows[i]["distance_m"]))} for i in sorted(keep)]


# ---------------------------------------------------------------- formatting for the model


def fmt_duration(seconds: float, lang: str) -> str:
    m = int(round(seconds / 60.0))
    if m < 1:
        return "moins d'une minute" if lang == "fr" else "under a minute"
    h, mm = divmod(m, 60)
    if lang == "fr":
        return f"{h} h {mm:02d}" if h and mm else f"{h} h" if h else f"{mm} min"
    return f"{h} h {mm} min" if h and mm else f"{h} h" if h else f"{mm} min"


def fmt_km(m: float, lang: str) -> str:
    if m < 1000:
        return f"{int(round(m))} m"
    km = m / 1000.0
    s = f"{km:.1f}" if km < 100 else f"{km:.0f}"
    return s.replace(".", ",") + " km" if lang == "fr" else s + " km"


_LABEL = {
    "fr": {"car": "en voiture", "pedestrian": "à pied", "bike": "à vélo"},
    "en": {"car": "by car", "pedestrian": "on foot", "bike": "by bike"},
}


# ---------------------------------------------------------------- the tool


# « la gare », « la mairie », « l'hôtel de ville »: a common noun, found near the other end, never across France
_GENERIC = re.compile(r"(?:(?:la|le|les|l'|the)\s*)?[a-zà-ÿ' -]{2,30}")
NEAR_RADII = (3000, 10000)


def generic(name: str) -> bool:
    from birds.harness.intents import known_place

    n = " ".join(str(name or "").split())
    return bool(_GENERIC.fullmatch(n)) and not known_place(re.sub(r"^(?:la|le|les|l'|the)\s*", "", n))


def _end(g: geo.Geocoder, name: str, lang: str, near: geo.Place | None = None) -> geo.Place | None:
    from birds.harness.tools.places import _anchor

    if near is not None:  # the nearest such place to the other end (« de la gare à la tour Eiffel »)
        hits = g.search(name, near=near, limit=1, lang=lang, radii=NEAR_RADII)
        return hits[0] if hits else None
    hits = g.search(name, limit=5, lang=lang)
    return _anchor(hits, lang, name)


def _point(p: geo.Place, asked: str) -> dict:
    return {"asked": asked[:80], "name": http.clean(p.name, 80), "address": http.clean(p.address, 160),
            "lat": round(p.lat, 6), "lon": round(p.lon, 6), "provider": p.provider}  # fmt: skip


def _route(ctx, a: geo.Place, b: geo.Place, profile: str) -> dict | None:
    """The service's answer (distance m, duration s, polyline), or None when no path joins the two points."""
    u = http.url(ROUTE, {"resource": RESOURCE, "start": f"{a.lon:.6f},{a.lat:.6f}", "end": f"{b.lon:.6f},{b.lat:.6f}",
                         "profile": profile, "optimization": "fastest", "geometryFormat": "polyline",
                         "getSteps": "true", "getBbox": "true", "distanceUnit": "meter", "timeUnit": "second"})  # fmt: skip
    try:
        data = http.get(ctx, u, ttl=cachepolicy.ttl("routes", TTL), lane=LANE)
    except ToolError as e:
        if str(e) == "HTTP 404":  # « No path found »: an island, a closed area
            return None
        raise
    if not isinstance(data, dict):
        raise ToolError("the route service returned an unexpected answer")
    try:
        dist, dur = float(data["distance"]), float(data["duration"])
        line = decode_polyline(str(data.get("geometry") or ""))
    except (KeyError, TypeError, ValueError) as e:
        raise ToolError("the route service returned an unexpected answer") from e
    if not (0 <= dist < 5e6 and 0 <= dur < 1e7) or len(line) < 2:
        raise ToolError("the route service returned an unexpected answer")
    steps = [st for part in data.get("portions") or [] if isinstance(part, dict) for st in part.get("steps") or []]
    return {"distance": dist, "duration": dur, "line": line, "version": http.clean(data.get("resourceVersion"), 20),
            "legs": legs(steps, dist)}


def _osm_link(a: geo.Place, b: geo.Place, mode: str) -> str:
    engine = {"car": "fossgis_osrm_car", "pedestrian": "fossgis_osrm_foot", "bike": "fossgis_osrm_bike"}[mode]
    route = quote(f"{a.lat:.6f},{a.lon:.6f};{b.lat:.6f},{b.lon:.6f}", safe="")
    return f"https://www.openstreetmap.org/directions?engine={engine}&route={route}"


def route_travel(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    src = " ".join(str(args.get("from") or "").split())[:120]
    dst = " ".join(str(args.get("to") or "").split())[:120]
    if len(src) < 2 or len(dst) < 2:
        raise ToolError("from and to are both needed: ask the user where the trip starts and ends")
    if geo.Policy.key(src.lower()) == geo.Policy.key(dst.lower()):
        raise ToolError("start and destination are the same place: ask the user for the other end")
    if getattr(ctx, "attached", False):
        from birds.harness.tools.places import own_words

        # with a document attached, an address read in the file is never sent to a geocoder (docs/WEB.md)
        if not (own_words(src, ctx.request) and own_words(dst, ctx.request)):
            raise ToolError("a place read in an attached file is never looked up; ask the user to type both places")
    asked = mode_of(args.get("mode"))
    g = geo.Geocoder(ctx)
    try:
        if generic(src) and not generic(dst):  # the named end first, the common noun near it
            b = _end(g, dst, lang)
            a = _end(g, src, lang, near=b) if b is not None else None
        else:
            a = _end(g, src, lang)
            b = _end(g, dst, lang, near=a if generic(dst) and not generic(src) else None) if a is not None else None
    except Blocked as e:
        raise ToolError("the map service is unavailable right now, try again in a moment") from e
    if a is None or b is None:
        ctx.step_info = {"found": 0}
        miss = src if a is None else dst
        return (f"Lieu introuvable sur la carte : « {miss} ». Dis-le et demande un nom plus précis (ville, adresse) ; "
                "n'invente ni distance ni durée." if lang == "fr" else
                f"Place not found on the map: '{miss}'. Say so and ask for a more precise name (town, address); invent "
                "no distance or duration.")  # fmt: skip
    straight = geo.distance_m(a.lat, a.lon, b.lat, b.lon)
    if straight < 30:
        raise ToolError("start and destination are the same place: ask the user for the other end")
    abroad = [p for p in (a, b) if p.country_code and p.country_code not in HOME]
    if abroad:
        ctx.step_info = {"found": 0, "abroad": True}
        where = ", ".join(f"{p.name} ({p.country or p.country_code})" for p in abroad)
        return (f"Hors du réseau couvert : {where}. Le calcul d'itinéraire (IGN) couvre la France et les DROM ; je n'ai "
                f"donc ni durée ni distance routière. Distance à vol d'oiseau seulement : {fmt_km(straight, 'fr')}. "
                "Dis-le en une phrase ; n'invente aucune durée." if lang == "fr" else
                f"Outside the covered network: {where}. The route service (IGN) covers France and its overseas "
                f"départements, so there is no road time or distance. Straight-line distance only: "
                f"{fmt_km(straight, 'en')}. Say so in one sentence; invent no duration.")  # fmt: skip
    mode, auto = asked, False
    if not mode:
        mode, auto = ("pedestrian", True) if straight <= WALK_AUTO_M else ("car", True)
    got = _route(ctx, a, b, "car" if mode == "car" else "pedestrian")
    if got is None:
        ctx.step_info = {"found": 0}
        return (f"Aucun itinéraire {_LABEL['fr'][mode]} ne relie {a.name} à {b.name} sur le réseau IGN (île, zone "
                f"fermée ?). Distance à vol d'oiseau : {fmt_km(straight, 'fr')}. Dis-le ; n'invente aucune durée."
                if lang == "fr" else
                f"No route {_LABEL['en'][mode]} joins {a.name} to {b.name} on the IGN network (an island, a closed area?). "
                f"Straight-line distance: {fmt_km(straight, 'en')}. Say so; invent no duration.")  # fmt: skip
    dist, dur = got["distance"], got["duration"]
    estimated = mode == "bike"
    if estimated:
        dur = dist / (BIKE_KMH / 3.6)
    line = simplify(got["line"])
    lats, lons = [p[0] for p in got["line"]], [p[1] for p in got["line"]]
    w = {
        "type": "route", "v": 1, "mode": mode, "auto_mode": auto, "estimated": estimated,
        "speed_kmh": BIKE_KMH if estimated else None,
        "from": _point(a, src), "to": _point(b, dst),
        "distance_m": int(round(dist)), "duration_s": int(round(dur)), "straight_m": int(straight),
        "line": [[round(la, 5), round(lo, 5)] for la, lo in line],
        "bbox": [round(min(lats), 5), round(min(lons), 5), round(max(lats), 5), round(max(lons), 5)],
        "legs": got["legs"], "osm": _osm_link(a, b, mode), "graph": RESOURCE, "graph_version": got["version"],
        "source": SOURCE, "license": LICENSE, "attribution": "© OpenStreetMap contributors",
    }  # fmt: skip
    n = http.cite(ctx, PAGE)
    ctx.step_info = {"widget": w, "label": "IGN Géoplateforme", "found": 1}
    if isinstance(getattr(ctx, "places", None), list):  # a deck or document of the same run can map the two ends
        ctx.places.extend({"name": p["name"], "lat": p["lat"], "lon": p["lon"]} for p in (w["from"], w["to"]))
    lab = _LABEL[lang][mode]
    t, d = fmt_duration(dur, lang), fmt_km(dist, lang)
    ends = tuple(p.name + (f" ({p.address})" if p.address and p.address != p.name else "") for p in (a, b))
    main = sorted(got["legs"][1:-1] or got["legs"], key=lambda x: -x["distance_m"])[:3]
    axes = ", ".join(f"{x['road']} ({fmt_km(x['distance_m'], lang)})" for x in main)
    if lang == "fr":
        how = (
            f"Durée ESTIMÉE à vélo : {t} (distance de l'itinéraire piéton à {BIKE_KMH:.0f} km/h ; le service IGN ne "
            "calcule pas d'itinéraire cyclable : dis bien que c'est une estimation)"
            if estimated
            else f"Durée {lab} : {t} (hors trafic et arrêts)"
            if mode == "car"
            else f"Durée {lab} : {t}"
        )
        auto_fr = (
            " Aucun mode n'était précisé : trajet court, donc à pied."
            if auto and mode == "pedestrian"
            else " Aucun mode n'était précisé : en voiture par défaut."
            if auto
            else ""
        )
        return (f"Itinéraire calculé par l'IGN (Géoplateforme, réseau BD TOPO). Départ : {ends[0]}. Arrivée : "
                f"{ends[1]}. {how}. Distance par la route : {d} (à vol d'oiseau : {fmt_km(straight, 'fr')}).{auto_fr}"
                f"{f' Principaux axes : {axes}.' if axes else ''} "
                "Une fiche avec le tracé sur la carte est affichée sous ta réponse : réponds en 1 ou 2 phrases avec "
                f"ces chiffres exacts, sans en ajouter (pas de péages, d'horaires de train ni de trafic). Source à "
                f"citer : [{n}].")  # fmt: skip
    how = (
        f"ESTIMATED time by bike: {t} (the pedestrian route's distance at {BIKE_KMH:.0f} km/h; the IGN service "
        "computes no cycle route: say it is an estimate)"
        if estimated
        else f"Time {lab}: {t} (no traffic, no stops)"
        if mode == "car"
        else f"Time {lab}: {t}"
    )
    auto_en = (
        " No mode was given: a short trip, so on foot."
        if auto and mode == "pedestrian"
        else " No mode was given: by car by default."
        if auto
        else ""
    )
    return (f"Route computed by IGN (Géoplateforme, BD TOPO network). Start: {ends[0]}. Destination: {ends[1]}. "
            f"{how}. Road distance: {d} (straight line: {fmt_km(straight, 'en')}).{auto_en}"
            f"{f' Main roads: {axes}.' if axes else ''} A card with the route "
            "drawn on the map is shown under your answer: answer in 1 or 2 sentences with these exact figures, adding "
            f"none (no tolls, train times or traffic). Source to cite: [{n}].")  # fmt: skip
