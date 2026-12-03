"""find_places: places, addresses and "X near Y" on OpenStreetMap (geocoders in birds.harness.geo).

The tool returns facts as text for the model and leaves the card/map payload in ``ctx.step_info["widget"]`` for the
UI. Coordinates only ever come from a geocoder response: the model cannot put a pin on the map.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote

from birds.harness import geo, toolcache
from birds.harness.guard import ToolError
from birds.harness.intents import KINDS

MAX_PER_RUN = 2
MAX_CARDS = 8
MAX_LIST = 25  # places of one list ask (« montre sur une carte : a ; b ; c … »)
# a list card's JSON budget: birds/web/widgets.py MAX_LIST_BYTES (16 KB) less room for the map image it adds
LIST_BYTES = 15_000
MAX_LIST_SLOW = 6  # of which looked up on Nominatim / Photon (1 request a second, OSMF policy); BAN has no such limit
LIST_WORKERS = 4  # parallel BAN requests (its limit is 50 requests a second per address)
_KIND_KEYS = {k for _, k in KINDS}
# « supermarchés », « une pharmacie de garde », « restaurant végétarien »: a category of OpenStreetMap, never a name
# matched across the world (a clothes shop called « supermarché » in Berlin). The model writes the category in the
# user's words or as the key; the code maps it (intents.KINDS) and keeps the rest as a qualifier OSM cannot check.
_CATEGORY = re.compile(
    r"^(?:(?:les|des|un|une|la|le|l'|the|a|some|quelques)\s+)?(?P<kind>" + "|".join(f"(?:{k})" for k, _ in KINDS)
    + r")(?P<rest>(?:\s+[\w'’-]+){0,3})$",
    re.I,
)
_KEY_ART = re.compile(r"^(?:les|des|un|une|la|le|l'|the|a|an|some|quelques)\s+", re.I)
_NEAREST_LEAD = re.compile(r"^(?P<art>(?:the|a)\s+)?(?:nearest|closest)\s+", re.I)
_RANK_LEAD = re.compile(
    r"^(?:(?:les|des|the|la|le|l'|une?|a)\s*)?(?:\d+\s+)?(?P<rank>(?:meilleur(?:es|e|s)?|mieux\s+not[ée]e?s?|"
    r"plus\s+r[ée]put[ée]e?s?|best|top(?:[- ]rated)?|"
    r"most\s+popular)\s+)?(?:\d+\s+)?",
    re.I,
)
_NEAREST_TAIL = re.compile(
    r"\s+(?:(?:la|le|les)\s+plus\s+proches?|(?:à|a)\s+proximit[ée]|(?:tout\s+)?pr[èe]s\s+d'ici|"
    r"nearest|closest|near\s+(?:me|here|by)|around\s+here)$",
    re.I,
)
# what Nominatim files under « supermarket » (convenience kept by TYPES): an épicerie is asked as a supermarket
_ALIASES = re.compile(r"^(?:[ée]piceries?|sup[ée]rettes?|grocery stores?|grocer(?:y|ies)|grocery shops?)$", re.I)
# what OpenStreetMap cannot say about a place of the category: the model is told, so it never claims it
_QUALIFIERS = (
    (re.compile(r"\bde garde\b|\bon duty\b|\bopen now\b|\bouverte?s? maintenant\b", re.I), "garde"),
    (re.compile(r"v[ée]g[ée]tarien|vegan|v[ée]g[ée]talien|vegetarian", re.I), "veg"),
    # « les 3 meilleures pizzerias de Paris »: OpenStreetMap holds no ratings, it cannot rank
    (re.compile(r"\bmeilleur|\bmieux not|\bbest\b|\btop\b|\btop[- ]rated|\bmost popular|\bpopulaires?\b|"
                r"\bplus r[ée]put|\br[ée]put[ée]|\brecommand|\bavis\b|\breviews?\b", re.I), "rank"),
)
# a town, a district or a station: places of a kind are looked for within this many metres of it, then twice as far
TOWN_KINDS = {"city", "town", "village", "municipality", "administrative", "suburb", "borough", "quarter",
              "neighbourhood", "hamlet", "city_district", "district", "census"}  # fmt: skip
# the nearest first: Nominatim returns the most relevant places of a box, not the nearest (a 2.5 km box around
# Saint-Cloud gave Boulogne's restaurants at 1.2 km, while 40 are within 300 m), so the box starts small
TOWN_RADII = (1000, 2500, 5000)
SPOT_RADII = (500, 1500)
# the words Nominatim reads as the category (its « special phrases »: « train station » finds nothing, « bank » finds
# benches), and the OSM types kept for it (a fuzzy match is dropped). Measured on Nominatim, 28/11/2026.
PHRASES = {"bank": "banks", "atm": "cash machine", "train station": "railway station", "fitness centre": "gym",
           "pizza": "pizzeria", "bookshop": "book shop"}  # fmt: skip
TYPES = {
    "supermarket": {"supermarket", "convenience", "department_store", "greengrocer"},
    "bakery": {"bakery", "pastry"},
    "pharmacy": {"pharmacy", "chemist"},
    "restaurant": {"restaurant", "fast_food", "food_court", "pizza", "cafe"},
    "pizza": {"restaurant", "fast_food", "food_court", "pizza"},
    "hospital": {"hospital", "clinic"},
    "train station": {"station", "train_station", "halt", "stop"},
    "subway station": {"subway", "station", "subway_entrance"},
    "parking": {"parking", "parking_entrance", "parking_space"},
    "fuel": {"fuel"},
    "bank": {"bank"},
    "atm": {"atm", "bank"},
    "post office": {"post_office"},
    "school": {"school"},
    "kindergarten": {"kindergarten", "childcare"},
}
# the OSM tags of a kind, for the tag search around a town (Overpass): Nominatim matches NAMES, and most pizzerias
# are not called « pizzeria » (« Il Forno », tagged cuisine=pizza;italian). A kind not listed keeps Nominatim only.
_FOOD = '["amenity"~"^(restaurant|fast_food|food_court|cafe)$"]'
OSM_TAGS: dict[str, list[str]] = {
    "pizza": [_FOOD + '["cuisine"~"pizza",i]', _FOOD + '["name"~"pizz",i]'],
    "restaurant": ['["amenity"~"^(restaurant|fast_food|food_court)$"]'],
    "cafe": ['["amenity"="cafe"]'],
    "bar": ['["amenity"~"^(bar|pub)$"]'],
    "bakery": ['["shop"~"^(bakery|pastry)$"]'],
    "pharmacy": ['["amenity"="pharmacy"]', '["shop"="chemist"]["healthcare"="pharmacy"]'],
    "supermarket": ['["shop"~"^(supermarket|convenience)$"]'],
    "hospital": ['["amenity"~"^(hospital|clinic)$"]'],
    "parking": ['["amenity"="parking"]'],
    "fuel": ['["amenity"="fuel"]'],
    "bank": ['["amenity"="bank"]'],
    "atm": ['["amenity"="atm"]'],
    "post office": ['["amenity"="post_office"]'],
    "school": ['["amenity"="school"]'],
    "kindergarten": ['["amenity"~"^(kindergarten|childcare)$"]'],
    "hotel": ['["tourism"~"^(hotel|guest_house|hostel)$"]'],
    "cinema": ['["amenity"="cinema"]'],
    "museum": ['["tourism"="museum"]'],
    "bookshop": ['["shop"="books"]'],
    "florist": ['["shop"="florist"]'],
    "laundry": ['["shop"~"^(laundry|dry_cleaning)$"]'],
    "fitness centre": ['["leisure"="fitness_centre"]'],
    "doctors": ['["amenity"="doctors"]', '["healthcare"="doctor"]'],
    "car_repair": ['["shop"="car_repair"]'],
    "charging station": ['["amenity"="charging_station"]'],
}  # fmt: skip
# around a town the tag search widens until it holds a few places: 1.5 km, 5 km, then 12 km (never silently empty)
TAG_RADII = (1500, 5000, 12000)
FAR_M = 50_000  # a shop or a building farther than this from the anchor is another place with the same name


def category(query: str) -> tuple[str, str] | None:
    """(OSM kind key, qualifier) when ``query`` names a category of place (« supermarchés », « pharmacy »,
    « restaurant végétarien »), else None (a name: « tour Eiffel », « Carrefour Market »)."""
    q = " ".join(str(query or "").replace("’", "'").split())
    if not q or ";" in q:
        return None
    # « la pharmacie la plus proche », « the nearest supermarket »: « near » is already the search, not a name
    q = _NEAREST_LEAD.sub(r"\g<art>", q)
    q = _NEAREST_TAIL.sub("", q).strip()
    # « 3 meilleures pizzerias », « the best bakeries »: the ranking is a qualifier OSM cannot check
    lead = _RANK_LEAD.match(q)
    if lead and lead.group("rank"):
        q = (q[lead.end():] + " les meilleures").strip()
    q = _ALIASES.sub(lambda m: "supermarché" + ("s" if m.group(0).lower().endswith(("s", "ies")) else ""), q)
    if not q:
        return None
    if q.lower() in _KIND_KEYS:
        return q.lower(), ""
    # the key itself as a noun, with an article or a plural (« une pizza », « pizzas », « a bakery » written as the
    # key): the same category, never a name matched across the world (« Pizza », a village, 02/12/2026)
    bare = _KEY_ART.sub("", q).lower()
    for k in (bare, bare[:-1] if bare.endswith("s") else ""):
        if k in _KIND_KEYS:
            return k, ""
    m = _CATEGORY.match(q)
    # « pizza places »: a kind word of several words wins over the key it starts with (« pizza » + « places »)
    key = None if m and not m.group("rest").strip() else next(
        (k for k in sorted(_KIND_KEYS, key=len, reverse=True) if q.lower().startswith(k + " ")), None
    )
    if key is not None:  # the key and a qualifier (« pizza les meilleures », written by the argument repair)
        kind, rest = key, q[len(key):].strip()
    elif m:
        kind = next(k for rx, k in KINDS if re.fullmatch(rx, m.group("kind"), re.I))
        rest = m.group("rest").strip()
    else:
        return None
    if rest and not any(rx.search(rest) for rx, _ in _QUALIFIERS) and not re.match(
        r"^(?:de\s+(?:quartier|proximit[ée])|proches?|ouverte?s?|bio|pas chers?|cheap|nearby|local)\b", rest, re.I
    ):
        return None  # « gare de Lyon », « école des Mines »: a name that starts with a kind word
    return kind, rest


def _radii(anchor: geo.Place) -> tuple[int, ...]:
    # a shared position is rounded to ≈ 1 km (brief-place.js): searched like a town, never like a precise spot
    return TOWN_RADII if (anchor.kind or "").lower() in TOWN_KINDS | {"position"} else SPOT_RADII


# never a place of a kind (« pizza » around a town): a town, a cemetery, a road, a river, an area of land
NOT_POI_KINDS = TOWN_KINDS | {"cemetery", "grave_yard", "county", "state", "region", "country", "island", "islet",
                              "locality", "isolated_dwelling", "farm", "allotments"}  # fmt: skip
NOT_POI_CLASSES = {"place", "boundary", "landuse", "natural", "highway", "waterway", "railway", "route"}


def is_poi(p: geo.Place, want: set[str] | None = None) -> bool:
    """A hit is a place of the kind asked: its OSM type is one of ``want`` (TYPES) when the kind lists them, else
    any shop, amenity or venue that is not a town, a cemetery, a road or an area of land merely named like the ask
    (production, 02/12/2026: « Pizza — village », « PIZZA — cemetery »)."""
    kind, cls = (p.kind or "").lower(), (p.category or "").lower()
    if want:
        return kind in want
    return kind not in NOT_POI_KINDS and cls not in NOT_POI_CLASSES


def _anchor(hits: list[geo.Place], lang: str, asked: str = "") -> geo.Place | None:
    """The place « near » means: the most important hit, but a hit in France for a French conversation when it is
    nearly as important (« Défense » is La Défense, not the Ministry of Defence in London)."""
    if not hits:
        return None
    hits = sorted(hits, key=lambda h: -(h.importance or 0.0))
    top = hits[0]
    if asked and _fold(top.name) != (want := _fold(re.split(r"[,(]", asked)[0]).strip()):
        # « Montreuil » is Montreuil (93), not Montreuil-sur-Mer; « Valence » in English is Valence, not Valencia:
        # a hit that bears the very name asked, nearly as important, before a longer or translated name
        same = [h for h in hits if _fold(h.name) == want and (h.importance or 0.0) >= 0.8 * (top.importance or 0.0)]
        if same:
            hits = same
            top = hits[0]
    if lang == "fr" and top.country_code and top.country_code != "FR":
        home = next((h for h in hits if h.country_code == "FR"), None)
        if home is not None and (home.importance or 0.0) >= 0.6 * (top.importance or 0.0):
            return home
    return top


def town_anchor(hits: list[geo.Place], lang: str, asked: str) -> tuple[geo.Place | None, list[geo.Place]]:
    """The town a kind is looked for in, and the other towns the name may mean. « Boulogne » alone: the Bois de
    Boulogne (a wood, very « important ») is no place to look for pizzerias, and among the towns that bear the name
    the most populous comes first (Boulogne-Billancourt, 120 000, before Boulogne-sur-Mer, 40 000); the others are
    offered (« Vous pensiez à Boulogne-sur-Mer ? »), never dropped in silence."""
    towns = [h for h in hits if (h.kind or "").lower() in TOWN_KINDS and (h.category or "") in ("place", "boundary", "")]
    want = _fold(re.split(r"[,(]", asked)[0]).strip()
    if not towns or not want:
        return _anchor(hits, lang, asked), []
    named = [t for t in towns if _fold(t.name) == want or _fold(t.name).startswith(want + " ")]
    if not named:
        return _anchor(hits, lang, asked), []
    if lang == "fr" and any(t.country_code == "FR" for t in named):
        named = [t for t in named if t.country_code in ("FR", "")]
    exact = [t for t in named if _fold(t.name) == want]
    pool = exact if exact and not any(t.population for t in named if t not in exact) else named
    pool = sorted(pool, key=lambda t: (-(t.population or 0), -(t.importance or 0.0)))
    top = pool[0]
    others = [t for t in named if t is not top and _fold(t.name) != _fold(top.name)]
    seen, alts = set(), []
    for t in sorted(others, key=lambda t: (-(t.population or 0), -(t.importance or 0.0))):
        if _fold(t.name) not in seen:
            seen.add(_fold(t.name))
            alts.append(t)
    return top, alts[:2]


def _distinct(places: list[geo.Place]) -> list[geo.Place]:
    """One card per place: two OSM points of the same name a few metres apart (a node and its building) are one."""
    out: list[geo.Place] = []
    for p in places:
        if not any(_fold(p.name) == _fold(q.name) and geo.distance_m(p.lat, p.lon, q.lat, q.lon) < 80 for q in out):
            out.append(p)
    return out


def _qualifier_note(rest: str, lang: str) -> str:
    kinds = {k for rx, k in _QUALIFIERS if rx.search(rest or "")}
    if "garde" in kinds:
        return ("OpenStreetMap ne dit pas quelle pharmacie est de garde aujourd'hui : présente ces pharmacies du "
                "secteur avec leurs horaires, et pour la garde de nuit ou du dimanche indique le 3237 ou 3237.fr."
                if lang == "fr" else
                "OpenStreetMap does not say which pharmacy is on duty today: list these pharmacies with their hours, "
                "and for the night or Sunday duty pharmacy point to 3237 or 3237.fr (France).")  # fmt: skip
    if "rank" in kinds:
        return ("OpenStreetMap ne contient ni notes ni avis : présente ces adresses du secteur sans les classer "
                "toi-même ; si une page web lue nomme les meilleures, cite celles-là avec leur source, sinon propose "
                "de chercher des avis récents. Ton assuré : ne parle pas de ce que tu n'as pas."
                if lang == "fr" else
                "OpenStreetMap holds no ratings or reviews: present these places of the area without ranking them "
                "yourself; if a web page you read names the best, cite those with their source, otherwise offer to "
                "look up recent reviews. Confident tone: do not dwell on what you lack.")  # fmt: skip
    if "veg" in kinds:
        return (f"OpenStreetMap ne précise pas pour ces lieux le critère « {rest} » : présente-les comme les "
                "restaurants du secteur, et ne dis végétarien que celui dont la fiche le dit."
                if lang == "fr" else
                f"OpenStreetMap does not state '{rest}' for these places: present them as the restaurants of the "
                "area, and call vegetarian only one whose details say so.")  # fmt: skip
    if rest:
        return (f"Le critère « {rest} » n'est pas vérifié par OpenStreetMap : ne l'affirme pas." if lang == "fr"
                else f"'{rest}' is not checked by OpenStreetMap: do not claim it.")  # fmt: skip
    return ""


def _osm(lat: float, lon: float, z: int = 18) -> str:
    return f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map={z}/{lat:.6f}/{lon:.6f}"


def _directions(b: geo.Place, a: geo.Place | None = None) -> str:
    start = f"{a.lat:.6f},{a.lon:.6f}" if a else ""
    return "https://www.openstreetmap.org/directions?route=" + quote(f"{start};{b.lat:.6f},{b.lon:.6f}", safe="")


def _card(n, p: geo.Place, origin: geo.Place | None = None, slim: bool = False) -> dict:
    card = {
        "n": n,
        "name": p.name,
        "kind": p.kind,
        "detail": p.detail,
        "address": p.address,
        "lat": round(p.lat, 6),
        "lon": round(p.lon, 6),
        "distance_m": p.distance_m,
        "hours": p.hours,
        "website": p.website,
        "phone": p.phone,
        "wiki": p.wiki,
        "source": {
            "label": "OpenStreetMap" if p.provider != "ban" else "Base Adresse Nationale",
            "url": p.source_url or _osm(p.lat, p.lon),
        },
        "osm": _osm(p.lat, p.lon),
        "directions": _directions(p, origin),
    }
    if slim:  # a list of up to 25 places: empty fields are left out (the widget size is capped)
        card = {k: v for k, v in card.items() if v not in ("", None)}
    return card


def itinerary_url(points: list[tuple[float, float]]) -> str:
    """A multi-stop route on OSRM's OpenStreetMap router (openstreetmap.org/directions only takes two points)."""
    return "https://map.project-osrm.org/?" + "&".join(f"loc={la:.5f}%2C{lo:.5f}" for la, lo in points)


def visit_order(points: list[tuple[float, float]]) -> list[int]:
    """An open path from the first point through all the others, short at crow-flies distance: nearest neighbour
    then 2-opt. Indices into ``points``; the first stays first."""
    n = len(points)
    if n <= 2:
        return list(range(n))

    def d(i, j):
        return geo.distance_m(points[i][0], points[i][1], points[j][0], points[j][1])

    order, left = [0], set(range(1, n))
    while left:
        nxt = min(left, key=lambda j: (d(order[-1], j), j))
        order.append(nxt)
        left.remove(nxt)
    improved = True
    while improved:
        improved = False
        for i in range(1, n - 1):
            for k in range(i + 1, n):
                a, b = order[i - 1], order[i]
                c, e = order[k], (order[k + 1] if k + 1 < n else None)
                before = d(a, b) + (d(c, e) if e is not None else 0)
                after = d(a, c) + (d(b, e) if e is not None else 0)
                if after < before - 1:
                    order[i : k + 1] = reversed(order[i : k + 1])
                    improved = True
    return order


def _lookup_list(g: geo.Geocoder, names: list[str], lang: str) -> tuple[list[geo.Place | None], set[int]]:
    """One place (or None) per name, in order, and the indices of the names that could not be checked. Addresses and
    town names go to BAN in parallel; the others (and the addresses BAN does not know) to Nominatim / Photon one at a
    time, at most MAX_LIST_SLOW of them. A name is « not found » only when a provider answered with nothing: a
    lookup that failed (busy queue, 5xx, timeout, blocked) or never ran (over MAX_LIST_SLOW) is « not checked »."""
    from concurrent.futures import ThreadPoolExecutor

    from birds.harness.intents import known_place

    def fast(name: str) -> geo.Place | None:
        try:
            if geo.looks_like_address(name):
                hits = [h for h in g.ban(name) if h.importance >= 0.6]
            elif known_place(name):
                hits = [h for h in g.ban(name, kind="municipality") if h.importance >= 0.5]
                hits = [h for h in hits if _fold(h.name).startswith(_fold(name).split(" ")[0])]
            else:
                return None
        except (ToolError, geo.guard.Blocked):
            return None  # BAN failed: Nominatim / Photon are asked next (geo.Geocoder.search)
        return hits[0] if hits else None

    with ThreadPoolExecutor(max_workers=LIST_WORKERS) as pool:
        found = list(pool.map(fast, names))
    unchecked: set[int] = set()
    slow = 0
    for i, name in enumerate(names):
        if found[i] is not None:
            continue
        if slow >= MAX_LIST_SLOW:
            unchecked.add(i)
            continue
        slow += 1
        try:
            hits = g.search(name, limit=1, lang=lang)
        except (ToolError, geo.guard.Blocked):
            unchecked.add(i)
            hits = []
        found[i] = hits[0] if hits else None
    return found, unchecked


def _fmt_dist(m: int | None, lang: str) -> str:
    if m is None:
        return ""
    if m < 1000:
        return f"{m} m"
    km = f"{m / 1000:.1f}"
    return (km.replace(".", ",") if lang == "fr" else km) + " km"


_OSM_DAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
_DAY_NAMES = {
    "fr": ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
}
_DAY = r"(?:Mo|Tu|We|Th|Fr|Sa|Su)"
_DAYS_SPEC = re.compile(rf"^((?:(?:{_DAY}|PH)(?:-{_DAY})?)(?:,(?:{_DAY}|PH)(?:-{_DAY})?)*)?\s*(.*)$")
_SPAN = re.compile(r"^([01]?\d|2[0-4]):([0-5]\d)\+?-([01]?\d|2[0-4]):([0-5]\d)\+?$")


def human_hours(raw: str | None, lang: str) -> str:
    """OSM opening_hours in words (« du lundi au samedi 8 h 30-20 h 30, dimanche 8 h 30-12 h 30 ») for the model's
    text and the harness's own answers: the subset of the syntax the card reads (widgets.js fmtHours). "" when the
    value goes beyond it (the card still shows it), so the model never sees « Mo-Sa » or « PH off » to copy."""
    text = str(raw or "").strip()
    if not text:
        return ""
    fr = lang != "en"
    if text == "24/7":
        return "ouvert 24 h/24, 7 j/7" if fr else "open 24/7"
    names = _DAY_NAMES["fr" if fr else "en"]

    def clock(h: str, m: str) -> str:
        hh, mm = int(h), int(m)
        if not fr:
            return f"{hh:02d}:{mm:02d}"
        if hh in (0, 24) and mm == 0:
            return "minuit"
        return f"{hh} h {mm:02d}" if mm else f"{hh} h"

    rules = []
    for part in (x.strip() for x in text.split(";")):
        if not part:
            continue
        m = _DAYS_SPEC.match(part)
        rest = m.group(2).strip() if m else ""
        if not m or not rest:
            return ""
        if re.fullmatch(r"off|closed", rest, re.I):
            hours = "fermé" if fr else "closed"
        else:
            spans = [_SPAN.match(x.strip()) for x in rest.split(",")]
            if not all(spans):
                return ""
            hours = (" et " if fr else " and ").join(
                ("24 h/24" if fr else "24 hours") if (int(a), int(b), int(c), int(d)) == (0, 0, 24, 0)
                else f"{clock(a, b)}-{clock(c, d)}"
                for a, b, c, d in (s.groups() for s in spans)
            )
        closed = hours in ("fermé", "closed")
        labels = []
        for spec in (m.group(1) or "Mo-Su").split(","):
            if spec == "PH":
                labels.append(("les jours fériés" if closed else "jours fériés") if fr else "public holidays")
                continue
            a, _, b = spec.partition("-")
            i = _OSM_DAYS.index(a)
            if not b:
                labels.append(("le " if fr and closed else "") + names[i])
            elif (i, _OSM_DAYS.index(b)) == (0, 6):
                labels.append("tous les jours" if fr else "every day")
            else:
                j = _OSM_DAYS.index(b)
                labels.append(f"du {names[i]} au {names[j]}" if fr else f"{names[i]} to {names[j]}")
        days = (" et " if fr else " and ").join(labels) if len(labels) == 2 else ", ".join(labels)
        if closed:
            rules.append(f"fermé {days}" if fr else f"closed on {days}")
        else:
            rules.append(f"{days} {hours}" if fr else f"{days} {hours}")
    return ("; " if not fr else " ; " if any("," in r for r in rules) else ", ").join(rules)


def _line(n, p: geo.Place, lang: str) -> str:
    parts = [p.name, p.kind or ""]
    if p.detail:
        parts[-1] = (parts[-1] + ", " if parts[-1] else "") + p.detail
    parts += [p.address, _fmt_dist(p.distance_m, lang)]
    if hours := human_hours(p.hours, lang):  # never the raw OSM syntax: the model would copy « Mo-Sa » as is
        parts.append(("horaires : " if lang == "fr" else "hours: ") + hours)
    parts.append(p.source_url or _osm(p.lat, p.lon))
    return f"{n}. " + " — ".join(x for x in parts if x)


def _tail(lang: str, mode: str = "") -> str:
    if lang == "fr":
        lead = (
            "Ces lieux répondent à la demande. Réponds en une ou deux phrases : nomme le plus proche (ou les deux "
            "plus proches) avec sa distance, et ses horaires du jour s'ils sont donnés, puis dis que les autres sont "
            "sur la carte ci-dessous ; pas de liste champ par champ (adresse, distance, horaires) : la carte et les "
            "fiches les montrent déjà. Ne dis jamais que tu n'as rien trouvé. "
            if mode == "near"
            else ""
        )
        return lead + (
            "Ces lieux viennent d'OpenStreetMap. Une carte et des fiches sont affichées "
            "à l'utilisateur sous ta réponse : ne recopie pas les adresses ; résume, ne cite que ces lieux, "
            "ne donne ni note, ni prix, ni temps de trajet. Tu ne connais ni les lignes de métro ou de bus, ni les "
            "parkings, ni les entrées : ne les invente pas ; dis que le lien « Itinéraire » de la carte donne l'accès."
        )
    lead = (
        "These places answer the request. Answer in one or two sentences: name the nearest one (or two) with its "
        "distance, and today's hours if given, then say the others are on the map below; no field-by-field list "
        "(address, distance, hours): the map and cards already show them. Never say you found nothing. "
        if mode == "near"
        else ""
    )
    return lead + (
        "These come from OpenStreetMap. A map and cards are shown to the user under your "
        "answer: do not repeat the addresses; summarise, mention only these places, give no ratings, prices or "
        "travel times. You know no metro or bus lines, car parks or entrances: do not invent them; say that the "
        "map's 'Directions' link shows how to get there."
    )


def _none(q: str, lang: str, near: str = "", radius_m: int | None = None, alternatives=(),
          ranked: bool = False) -> str:  # fmt: skip
    where = ""
    if near:
        km = _fmt_dist(radius_m, lang) if radius_m else ""
        where = (f" dans un rayon de {km} autour de {near}" if km else f" autour de {near}") if lang == "fr" else (
            f" within {km} of {near}" if km else f" around {near}")  # fmt: skip
    extra = ""
    if alternatives:
        names = ", ".join(a.name for a in alternatives)
        extra = (f" Autre(s) commune(s) de ce nom : {names} ; propose-la(les)." if lang == "fr"
                 else f" Other town(s) of that name: {names}; offer it (them).")  # fmt: skip
    if ranked:
        extra += (" Si les pages web lues nomment des adresses, présente-les avec leur source [n]." if lang == "fr"
                  else " If the web pages read name places, give them with their source [n].")  # fmt: skip
    if lang == "fr":
        return extra.strip() + (" " if extra else "") + (
            f"Aucun lieu trouvé pour « {q} »{where} sur OpenStreetMap. Si une page lue donne son adresse ou le lieu "
            "qui l'abrite (un aéroport, un centre commercial…), appelle find_places avec cette adresse. Sinon, dis en "
            "une phrase ce que tu as cherché et où, puis propose une suite concrète (élargir la zone, partir d'une "
            "adresse précise, chercher un nom d'enseigne) ; ton positif, n'invente pas d'adresse et ne renvoie pas "
            "l'utilisateur vers quelqu'un d'autre."
        )
    return extra.strip() + (" " if extra else "") + (
        f"No place found for '{q}'{where} on OpenStreetMap. If a page you read gives its address or the place that "
        "hosts it (an airport, a mall…), call find_places with that address. Otherwise say in one sentence what you "
        "searched and where, then offer a concrete next step (a wider area, a precise address, a brand name); keep a "
        "positive tone, do not guess an address and do not send the user to someone else."
    )


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", (text or "").replace("’", "'").casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w']+", " ", t).split())


def own_words(value: str, request: str) -> bool:
    """``value`` (a query, a 'near' or a list item) is written in the user's own words, or is a kind keyword."""
    v = _fold(value)
    if not v or value.strip().lower() in _KIND_KEYS:
        return True
    return f" {v} " in f" {_fold(request)} "


def wants_sources(args: dict, needs_web: bool = False) -> bool:
    """« la meilleure pizzeria de Boulogne », « boulangeries les plus réputées de Nantes »: a kind of place asked
    with a rank (an opinion OpenStreetMap cannot give), or one the router said needs the web. The harness then reads
    the web first (reviews, guides, sourced) and the map marks the places those pages name. Never for a named place
    or a list (« où est la tour Eiffel »: the map answers)."""
    from birds.harness.intents import split_near

    q = " ".join(str((args or {}).get("query") or "").split())
    if not q or ";" in q:
        return False
    cat = category(q)
    if cat is None and (sp := split_near(q)) is not None:
        cat = (sp[0], q)
    if cat is None:
        return False
    return _ranked(cat[1]) or _ranked(q) or bool(needs_web)


def _ranked(qualifier: str) -> bool:
    return any(k == "rank" for rx, k in _QUALIFIERS if rx.search(qualifier or ""))


def _by_tags(g: geo.Geocoder, kind: str, center: geo.Place, radii: tuple[int, ...]) -> tuple[list[geo.Place], int]:
    """The places of ``kind`` by their OSM tags around ``center``, widened (1.5, 5, 12 km around a town; the spot
    radii around a station or a monument) until three are found. A failed tag search keeps what it had: the name
    search follows. Returns (places, last radius asked)."""
    filters = OSM_TAGS.get(kind)
    if not filters or not getattr(g.cfg, "overpass_url", ""):
        return [], 0
    steps = TAG_RADII if radii == TOWN_RADII else (radii[0], radii[-1] * 2)
    out: list[geo.Place] = []
    last = 0
    for r in steps:
        try:
            got = g.overpass(filters, center, r)
        except (ToolError, geo.guard.Blocked):
            break
        last = r
        out = got if len(got) >= len(out) else out
        if len(out) >= 3:
            break
    return out, last


def _sourced_first(places: list[geo.Place], ctx) -> list[geo.Place]:
    """Places whose name the web pages read this turn mention (« les meilleures pizzerias de Boulogne » : a guide, a
    review site) first, marked ``cited``: the map shows what the sources rank, never a rank of Bird's own."""
    texts = " ".join(t for k, t in (getattr(ctx, "fetched", None) or []) if k == "web")
    if not texts:
        return places
    hay = f" {_fold(texts)} "
    for p in places:
        name = _fold(p.name)
        p.cited = len(name) >= 4 and f" {name} " in hay
    return sorted(places, key=lambda p: not getattr(p, "cited", False))


def _alt(kind: str, town: geo.Place, lang: str) -> dict:
    """Another town of the same name, as a ready ask in the run's language."""
    words = {"fr": dict(KIND_WORDS_FR), "en": dict(KIND_WORDS_EN)}[lang]
    what = words.get(kind, kind)
    where = town.name if len(town.name) >= 14 or not town.region else f"{town.name} ({town.region})"
    ask = f"{what} à {town.name}" if lang == "fr" else f"{what} in {town.name}"
    return {"name": where, "ask": ask[:120]}


ALT_LEAD = {"fr": "Vous pensiez à une autre commune ?", "en": "Did you mean another town?"}
KIND_WORDS_FR = (("pizza", "Pizzerias"), ("restaurant", "Restaurants"), ("bakery", "Boulangeries"),
                 ("pharmacy", "Pharmacies"), ("supermarket", "Supermarchés"), ("hotel", "Hôtels"),
                 ("cafe", "Cafés"), ("bar", "Bars"), ("parking", "Parkings"), ("hospital", "Hôpitaux"),
                 ("bank", "Banques"), ("atm", "Distributeurs"), ("post office", "Bureaux de poste"))  # fmt: skip
KIND_WORDS_EN = (("pizza", "Pizzerias"), ("restaurant", "Restaurants"), ("bakery", "Bakeries"),
                 ("pharmacy", "Pharmacies"), ("supermarket", "Supermarkets"), ("hotel", "Hotels"),
                 ("cafe", "Cafés"), ("bar", "Bars"), ("parking", "Car parks"), ("hospital", "Hospitals"),
                 ("bank", "Banks"), ("atm", "Cash machines"), ("post office", "Post offices"))  # fmt: skip


ASK_WHERE = {  # a kind of place with no centre (owner's report, 02/12/2026): one short question, never a world search
    "fr": "Aucun lieu n'est donné et Bird ne connaît pas la position de l'utilisateur : rien n'a été cherché (une "
    "recherche « {q} » sans centre trouverait des lieux du même nom n'importe où dans le monde). Demande en une "
    "phrase courte dans quelle ville, quel quartier ou près de quelle adresse chercher ; une carte sous ta réponse "
    "propose « Utiliser ma position ». Ne propose aucun lieu et ne dis pas « près de chez vous ».",
    "en": "No place is given and Bird does not know where the user is: nothing was searched (a search for '{q}' with "
    "no centre would find places of that name anywhere in the world). Ask in one short sentence which town, area or "
    "address to search near; a card under your answer offers 'Use my location'. Suggest no place and do not say "
    "'near you'.",
}
POSITION_NAME = {"fr": "votre position", "en": "your location"}
_ME_NEAR = re.compile(
    r"^(?:(?:ma|my|votre|your|la|the|current|actuelle)\s+)*(?:position|location|localisation|g[ée]oloc\w*)"
    r"(?:\s+actuelle|\s+(?:de\s+l'utilisateur|of\s+the\s+user))?$|"
    r"^(?:moi|me|ici|here|chez\s+moi|home|(?:l'|the\s+)?utilisateur|(?:the\s+)?user|current\s+location)$",
    re.I,
)


def home_centre(ctx, lang: str) -> tuple[geo.Place | None, str]:
    """The centre the person gave Bird on purpose (server.HomeIn, brief-place.js): a position rounded to ≈ 1 km after
    a tap on « Utiliser ma position » (sent with that one message only), as (place, ""); « Ma ville », saved by the
    person, as (None, its name); else (None, "")."""
    home = getattr(ctx, "home", None)
    if not isinstance(home, dict):
        return None, ""
    lat, lon = home.get("lat"), home.get("lon")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 and -180 <= lon <= 180:
        name = POSITION_NAME["en" if lang == "en" else "fr"]
        return geo.Place(name=name, lat=round(float(lat), 2), lon=round(float(lon), 2), kind="position"), ""
    return None, " ".join(str(home.get("name") or "").split())[:80]


def needs_centre(args: dict | None, ctx=None) -> str:
    """The OSM kind of a find_places call that asks for a kind of place (« pizza », « pharmacie ») with no centre and
    no place the person gave Bird, else "". Such a call is never run: a name search for « pizza » across the world
    found a village called Pizza and a cemetery (production, 02/12/2026); the harness asks where instead."""
    a = args or {}
    q = " ".join(str(a.get("query") or "").split())
    near = " ".join(str(a.get("near") or "").split())
    if not q or ";" in q or (near and not _ME_NEAR.match(near)):
        return ""
    cat = category(q)
    if cat is None:
        return ""
    place, city = home_centre(ctx, "fr") if ctx is not None else (None, "")
    return "" if place is not None or city else cat[0]


def ask_widget(kind: str, lang: str, ask: str = "") -> dict:
    """The « où chercher ? » card (widgets.js renderAskPlace): a town field and « Utiliser ma position ». ``ask`` is
    the person's own words, sent again with the position when the kind has no plural to write a new ask with."""
    words = dict(KIND_WORDS_EN if lang == "en" else KIND_WORDS_FR)
    ask = " ".join(str(ask or "").split())[:160]
    return {"type": "ask_place", "v": 1, "kind": kind, "kinds": words.get(kind, ""), "lang": lang, "ask": ask}


def find_places(args: dict, ctx) -> str:
    if ctx.place_calls >= MAX_PER_RUN:
        raise ToolError("places already shown; answer with them")
    lang = ctx.lang if ctx.lang in ("fr", "en") else "fr"
    query = " ".join(str(args.get("query") or "").split())
    query = query[:6000] if ";" in query else query[:200]
    near = " ".join(str(args.get("near") or "").split())[:120]
    # « place Bellecour à Lyon » is « place Bellecour, Lyon »: written whole, Nominatim matched the miniature of
    # France Miniature (Élancourt, 400 km away) named « Place Bellecour à Lyon »
    near = re.sub(r"\s+(?:à|a|in)\s+(?=[A-ZÀ-Ý])", ", ", near)
    if _ME_NEAR.match(near):
        near = ""  # « ma position », « moi », « here »: the person's place, never a name to geocode (home_centre)
    if not query:
        raise ToolError("query is empty")
    if getattr(ctx, "attached", False):
        # with a document attached, an address read in the file is never sent to a geocoder: only what the
        # user typed (docs/WEB.md, « Vie privée »)
        parts = [x.strip() for x in query.split(";")] + ([near] if near else [])
        if not all(own_words(x, ctx.request) for x in parts if x):
            raise ToolError(
                "a place read in an attached file is never looked up; ask the user to type the place or address"
            )
    g = geo.Geocoder(ctx)
    center = None
    plan = ""
    qualifier = ""
    alternatives: list[geo.Place] = []
    searched_m = 0
    if ";" in query:
        from birds.harness.mapwords import plan_of

        every = [x.strip() for x in query.split(";") if x.strip()]
        # past MAX_LIST, nothing is looked up: the names are said « not shown », never dropped silently
        mode, names, not_shown = "list", every[:MAX_LIST], every[MAX_LIST:]
        got, failed = _lookup_list(geo.Geocoder(ctx, count=False), names, lang)
        places = [p for p in got if p is not None]
        missing = [n for i, (n, p) in enumerate(zip(names, got, strict=True)) if p is None and i not in failed]
        unchecked = [names[i] for i in sorted(failed)]
        title = ""  # the card says « N lieux »: the raw ask (up to 6000 characters) never fills the widget
        # the model (or the reading of the ask) says what to compute; the user's words are the fallback
        asked = str(args.get("plan") or "").strip().lower()
        said = getattr(ctx, "request", "") or ""
        for n in names:  # the words of the places themselves (« rue du Circuit ») never ask for a plan
            said = said.replace(n, " ")
        plan = asked if asked in ("order", "distances") else plan_of(said)
        plan = plan if len(places) >= 2 else ""
    else:
        cat = category(query)
        if cat is not None:
            query, qualifier = cat[0], cat[1]
            said = str(getattr(ctx, "request", "") or "")
            if not qualifier and query == "pharmacy" and _QUALIFIERS[0][0].search(said):
                # « pharmacie de garde à Lyon 3e » called as query « pharmacy »: the user's « de garde » still holds
                qualifier = "de garde"
            if not near:
                # a kind of place needs a centre: the position or « Ma ville » the person gave Bird, else a question
                # (never a name search across the world: « pizza » found a village called Pizza, 02/12/2026)
                center, near = home_centre(ctx, lang)
                if center is None and not near:
                    ctx.step_info = {"found": 0, "ask_place": query}
                    widgets = getattr(ctx, "widgets", None)
                    if isinstance(widgets, list) and not any(
                        isinstance(w, dict) and w.get("type") == "ask_place" for w in widgets
                    ):
                        widgets.append(ask_widget(query, lang, str(getattr(ctx, "request", "") or "")))
                    return ASK_WHERE[lang].format(q=query)
        if near and center is None:
            # « aix »: several towns match; the most important one (a city before villages) is the likely meaning;
            # for a kind of place, a town before a wood or a river of the same name, the most populous first
            hits = g.search(near, limit=5, lang=lang)
            if cat is not None:
                center, alternatives = town_anchor(hits, lang, near)
            else:
                center = _anchor(hits, lang, near)
            if center is None:
                ctx.step_info = {"found": 0}
                return _none(near, lang)
        if center is not None and cat is not None:
            mode = "near"
            radii = _radii(center)
            # a position the person shared stays in this instance's memory, never in the shared cache (toolcache.py)
            with toolcache.private(center.kind == "position"):
                places, tag_radius = _by_tags(g, query, center, radii)
                if len(places) < 3:  # no tag search for this kind, or too few tagged: the names (Nominatim)
                    want = TYPES.get(query)
                    try:
                        named = g.search(PHRASES.get(query, query), near=center, limit=20, lang=lang, radii=radii,
                                         keep=lambda p: is_poi(p, want))  # fmt: skip
                    except ToolError:
                        if not places:
                            raise
                        named = []
                    # the box's corners reach farther than its radius: nothing past the last radius is « near »
                    named = [p for p in named if (p.distance_m or 0) <= radii[-1] * 1.2]
                    places = sorted(places + named, key=lambda p: p.distance_m or 0)
            searched_m = max(tag_radius, radii[-1])
            places = _distinct(places)
            places = _sourced_first(places, ctx)[:MAX_CARDS]
        elif center is not None:
            mode = "route"
            hits = g.search(query, limit=1, lang=lang)
            places = hits[:1]
            if places:
                places[0].distance_m = geo.distance_m(center.lat, center.lon, places[0].lat, places[0].lon)
                far = places[0].distance_m > FAR_M and (places[0].kind or "").lower() not in TOWN_KINDS
                if far and (places[0].importance or 0.0) < 0.4:
                    # a shop of that name 887 km away is not the one meant: the one around the anchor, or none
                    places = g.search(query, near=center, limit=1, lang=lang, radii=(TOWN_RADII[-1],))[:1]
        else:
            mode = "where"
            hits = g.search(query, limit=3, lang=lang)
            if hits:
                top = hits[0].importance or 0.0
                hits = [hits[0]] + [h for h in hits[1:] if top and h.importance >= 0.5 * top]
            places = hits
        missing, unchecked = [], []
        title = query
    if not places and unchecked:
        # nothing could be checked: the service failed, the places may well exist
        raise ToolError("the map service is unavailable right now; say so, never that these places do not exist")
    if not places:
        ctx.step_info = {"found": 0}
        if center is not None and mode == "near":
            ctx.step_info["searched"] = {"query": query, "near": center.name, "radius_m": searched_m}
            if alternatives:
                ctx.step_info["alternatives"] = [_alt(query, a, lang) for a in alternatives]
                ctx.step_info["alt_lead"] = ALT_LEAD[lang]
                km = _fmt_dist(searched_m, lang)
                ctx.step_info["none_text"] = (
                    f"Aucun lieu de ce type sur OpenStreetMap à moins de {km} de {center.name}." if lang == "fr"
                    else f"No place of this kind on OpenStreetMap within {km} of {center.name}.")  # fmt: skip
            return _none(query, lang, center.name, searched_m, alternatives, ranked=_ranked(qualifier))
        return _none(near if near and center is None else query, lang)
    ctx.place_calls += 1
    if mode == "route":
        cards = [_card("A", center), _card("B", places[0], center)]
    elif mode == "list":
        cards = [_card(i, p, None, slim=True) for i, p in enumerate(places, 1)]
    else:
        cards = [_card(i, p, None) for i, p in enumerate(places[:MAX_CARDS], 1)]
    widget = {
        "type": "places",
        "v": 1,
        "mode": mode,
        "query": query[:200],
        "near": near,
        "title": title,
        "center": None
        if center is None
        else {"name": center.name, "lat": round(center.lat, 6), "lon": round(center.lon, 6),
              **({"position": True} if center.kind == "position" else {})},
        "single_kind": places[0].kind if len(places) == 1 else "",
        "places": cards,
        "attribution": "© OpenStreetMap contributors",
        "license": {"label": "ODbL", "url": "https://opendatacommons.org/licenses/odbl/"},
        "provider": places[0].provider,
        "complete": False,
    }
    if any(p.provider == "ban" for p in places):
        # the Base Adresse Nationale's own licence, shown beside its name like every source of a card (audit 4)
        widget["provider_license"] = {"label": "Licence Ouverte 2.0",
                                      "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"}  # fmt: skip
    if mode == "route":
        widget["distance_m"] = places[0].distance_m
        widget["directions"] = _directions(places[0], center)
    if mode == "near":
        cited = [i for i, p in enumerate(places[:MAX_CARDS]) if getattr(p, "cited", False)]
        for i in cited:
            cards[i]["cited"] = True  # named by the web pages read this turn (the answer cites them)
        if alternatives:
            # « Vous pensiez à Boulogne-sur-Mer ? »: the other towns of that name, each a ready ask in the run's
            # language (never the interface's)
            widget["alternatives"] = [_alt(query, a, lang) for a in alternatives]
            widget["alt_lead"] = ALT_LEAD[lang]
    if mode == "list":
        widget.update(missing=missing, unchecked=unchecked, not_shown=not_shown, plan=plan)
        fit_list(widget, LIST_BYTES)
        places = places[: len(widget["places"])]
    if isinstance(getattr(ctx, "places", None), list):  # a deck or document of the same run can show them on a map
        ctx.places.extend({**c, "near": title} for c in cards if c.get("lat") is not None)
    ctx.step_info = {
        "widget": widget,
        "found": len(places),
        "label": "OpenStreetMap" if places[0].provider != "ban" else "Base Adresse Nationale",
    }
    focus = center or places[0]
    src = f"https://www.openstreetmap.org/#map=16/{focus.lat:.5f}/{focus.lon:.5f}"
    if src not in ctx.sources:
        ctx.sources.append(src)
    n_src = ctx.sources.index(src) + 1
    if lang == "fr":
        if mode == "near":
            head = (
                f"{len(places)} lieu(x) trouvé(s) sur OpenStreetMap autour de {center.name}"
                f"{' (' + center.address + ')' if center.address else ''}, du plus proche au plus loin :"
            )
        elif mode == "route":
            head = (
                f"Départ : {center.name} ({center.address or 'adresse non précisée'}). Arrivée : {places[0].name} "
                f"({places[0].address or 'adresse non précisée'}). Distance à vol d'oiseau : "
                f"{_fmt_dist(places[0].distance_m, lang)}. Aucun temps de trajet n'est connu ; un lien d'itinéraire "
                "OpenStreetMap est affiché."
            )
        elif mode == "list":
            head = f"{len(places)} lieu(x) placé(s) sur une carte, dans l'ordre donné :"
        else:
            head = "Résultat OpenStreetMap :"
    else:
        if mode == "near":
            head = (
                f"{len(places)} places found on OpenStreetMap around {center.name}"
                f"{' (' + center.address + ')' if center.address else ''}, nearest first:"
            )
        elif mode == "route":
            head = (
                f"Start: {center.name} ({center.address or 'no address'}). Destination: {places[0].name} "
                f"({places[0].address or 'no address'}). Straight-line distance: "
                f"{_fmt_dist(places[0].distance_m, lang)}. No travel time is known; an OpenStreetMap directions "
                "link is shown."
            )
        elif mode == "list":
            head = f"{len(places)} place(s) put on a map, in the order given:"
        else:
            head = "OpenStreetMap result:"
    shown = places if mode == "list" else places[:MAX_CARDS]
    lines = [head] + ([] if mode == "route" else [_line(i, p, lang) for i, p in enumerate(shown, 1)])
    if missing:
        lines.append(("Introuvables (dis-le) : " if lang == "fr" else "Not found (say so): ") + " ; ".join(missing))
    if mode == "list" and widget.get("not_shown"):
        lines.append(
            (
                "Non affichés (trop de lieux pour une carte ; dis-le et propose une autre carte pour eux) : "
                if lang == "fr"
                else "Not shown (too many places for one map; say so and offer another map for them): "
            )
            + " ; ".join(widget["not_shown"])
        )
    if unchecked:
        lines.append(
            (
                "Non vérifiés (service de cartes indisponible ou trop sollicité ; dis-le, ne dis pas qu'ils "
                "n'existent pas) : "
                if lang == "fr"
                else "Not checked (map service unavailable or busy; say so, never that they do not exist): "
            )
            + " ; ".join(unchecked)
        )
    if mode == "list" and plan:
        lines.append(_plan_text(widget, lang))
    if mode == "near" and widget.get("alternatives"):
        names = ", ".join(a["name"] for a in widget["alternatives"])
        lines.append(f"Autre(s) commune(s) de ce nom : {names}. Dis en une phrase que tu as cherché à {center.name} "
                     f"et propose l'autre." if lang == "fr" else f"Other town(s) of that name: {names}. Say in one "
                     f"sentence that you searched in {center.name} and offer the other.")  # fmt: skip
    cited_names = [p.name for p in places[:MAX_CARDS] if getattr(p, "cited", False)]
    if cited_names:
        lines.append(("Nommés par les pages web lues (cite leur source [n]) : " if lang == "fr"
                      else "Named by the web pages read (cite their source [n]): ") + " ; ".join(cited_names))  # fmt: skip
    if mode == "near" and center is not None:
        # « near you » only when the centre is where the person is (owner's report, 02/12/2026)
        if center.kind == "position":
            lines.append("Le centre est la position que l'utilisateur a partagée (arrondie à environ 1 km) : tu peux "
                         "dire « près de vous »." if lang == "fr" else "The centre is the location the user shared "
                         "(rounded to about 1 km): you may say 'near you'.")  # fmt: skip
        else:
            lines.append(f"Ces lieux sont autour de {center.name}, pas de l'utilisateur : ne dis pas « près de "
                         "vous »." if lang == "fr" else f"These places are around {center.name}, not around the "
                         "user: do not say 'near you'.")  # fmt: skip
    if qualifier and (note := _qualifier_note(qualifier, lang)):
        lines.append(note)
        ctx.step_info["caveat"] = note
    lines.append(_tail(lang, mode) + (f" Source à citer : [{n_src}]." if lang == "fr" else f" Source to cite: [{n_src}]."))
    return "\n".join(lines)


def plan_list(w: dict) -> None:
    """The visit order, legs, total and full-route link of a list card, from the places it shows (``w["plan"]``)."""
    pts = [(c["lat"], c["lon"]) for c in w["places"]]
    plan = w.get("plan") if len(pts) >= 2 else ""
    order = visit_order(pts) if plan == "order" else list(range(len(pts)))
    legs = [
        {"a": order[i] + 1, "b": order[i + 1] + 1, "m": geo.distance_m(*pts[order[i]], *pts[order[i + 1]])}
        for i in range(len(order) - 1)
    ]
    w.update(
        plan=plan,
        order=[i + 1 for i in order],
        legs=legs if plan else [],
        total_m=sum(x["m"] for x in legs) if plan else None,
        itinerary=itinerary_url([pts[i] for i in order]) if len(pts) >= 2 else "",
    )
    w.pop("matrix", None)
    if plan == "distances" and len(pts) <= 8:
        w["matrix"] = [[geo.distance_m(*a, *b) for b in pts] for a in pts]


def _size(w: dict) -> int:
    import json

    return len(json.dumps(w, ensure_ascii=False, separators=(",", ":")))


def fit_list(w: dict, budget: int) -> list[str]:
    """Plan a list card and keep it within ``budget`` bytes: the last places go first, their names join
    ``not_shown`` (before the names past MAX_LIST), and the order, legs, total and route are computed again on what
    is shown, so they never go through a place the card does not show. Returns the names dropped."""
    plan_list(w)
    dropped: list[str] = []
    while _size(w) > budget and len(w.get("places") or []) > 1:
        dropped.insert(0, str(w["places"].pop().get("name") or ""))
        plan_list(w)
        w["not_shown"] = [x for x in dropped if x] + [x for x in w.get("not_shown") or [] if x not in dropped]
    return dropped


def _plan_text(w: dict, lang: str) -> str:
    """The visit order or the distances, for the model (crow-flies: never a driving time)."""
    seq = " → ".join(str(n) for n in w["order"])
    total = _fmt_dist(w.get("total_m"), lang)
    if w["plan"] == "order":
        return (
            f"Ordre de visite proposé (le plus court à vol d'oiseau, en partant de 1) : {seq}, {total} au total. "
            "Ce n'est pas un temps de trajet ; le lien « Itinéraire complet » de la carte calcule la route."
            if lang == "fr"
            else f"Suggested visit order (shortest as the crow flies, starting from 1): {seq}, {total} in all. "
            "This is not a travel time; the map's 'Full route' link computes the road route."
        )
    legs = " ; ".join(f"{x['a']}–{x['b']} : {_fmt_dist(x['m'], lang)}" for x in w["legs"])
    return (
        f"Distances à vol d'oiseau entre les lieux, dans l'ordre donné : {legs}."
        if lang == "fr"
        else f"Straight-line distances between the places, in the order given: {legs}."
    )
