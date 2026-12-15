"""Latest local groundwater reading in France, from ADES via Hub'Eau.

At most three requests: a French commune, a bounding box of public stations,
then one batch of daily observations. Hub'Eau's profondeur_nappe is relative
to the station's measuring point, which need not be at ground level.
Field definitions: https://hubeau.eaufrance.fr/api/v1/niveaux_nappes/api-docs
"""

from __future__ import annotations

import math
import re
from datetime import date, timedelta

from birds.harness.guard import ToolError

from . import http
from .commune import looks_like_address, search_communes
from .countries import fold
from .fuel import km

API = "https://hubeau.eaufrance.fr/api/v1/niveaux_nappes"
PAGE = "https://hubeau.eaufrance.fr/page/api-piezometrie"
RADIUS_KM = 15
MAX_AGE = 30
MAX_STATIONS = 1000
SITES = 3
_NAME = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ][A-Za-zÀ-ÖØ-öø-ÿŒœ’' -]{1,79}")


def valid_name(name: str) -> bool:
    return bool(_NAME.fullmatch(name)) and not looks_like_address(name)


def _number(value, low: float, high: float) -> float | None:
    if type(value) in (int, float) and low <= value <= high:
        return float(value)
    return None


def _recent(day, today: date) -> bool:
    if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        return False
    try:
        return 0 <= (today - date.fromisoformat(day)).days <= MAX_AGE
    except ValueError:
        return False


def _rows(ctx, url: str, limit: int) -> list:
    data = http.get(ctx, url, max_bytes=limit * 512 + 4096)
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) > limit or data.get("next") or data.get("count", len(rows)) != len(rows):
        raise ToolError("Hub'Eau returned incomplete groundwater data")
    return [r for r in rows if isinstance(r, dict)]


def _stations(ctx, lat: float, lon: float, today: date) -> list:
    # Pad the box, then enforce the radius on the actual coordinates.
    dy = RADIUS_KM / 110
    dx = dy / math.cos(math.radians(abs(lat) + dy))
    bounds = (lon - dx, lat - dy, lon + dx, lat + dy)
    url = http.url(API + "/stations", {
        "bbox": ",".join(f"{n:.5f}" for n in bounds), "size": MAX_STATIONS,
        # Select stations active at the start of the window. An unfiltered box
        # can otherwise contain thousands of retired wells in Paris.
        "date_recherche": (today - timedelta(days=MAX_AGE)).isoformat(),
        "fields": "bss_id,x,y,date_fin_mesure,nom_commune",
    })
    found = []
    for row in _rows(ctx, url, MAX_STATIONS):
        site, town = str(row.get("bss_id")), str(row.get("nom_commune") or "")
        if not re.fullmatch(r"BSS[A-Z0-9]{7}", site) or not _NAME.fullmatch(town):
            continue
        x, y = _number(row.get("x"), -180, 180), _number(row.get("y"), -90, 90)
        if x is None or y is None or not _recent(row.get("date_fin_mesure"), today):
            continue
        distance = km((lat, lon), (y, x))
        if distance <= RADIUS_KM:
            found.append((distance, site, town))
    return sorted(found)[:SITES]


def _reading(ctx, stations: list, today: date):
    url = http.url(API + "/chroniques", {
        "bss_id": ",".join(s[1] for s in stations),
        "date_debut_mesure": (today - timedelta(days=MAX_AGE)).isoformat(),
        # Bound both ends so the cited page still covers the same observations later.
        "date_fin_mesure": (today + timedelta(days=1)).isoformat(),
        "fields": "bss_id,date_mesure,niveau_nappe_eau,profondeur_nappe,statut,qualification",
        "sort": "desc", "size": 100,
    })
    rows = _rows(ctx, url, 100)
    for distance, site, town in stations:
        valid = []
        for row in rows:
            day = row.get("date_mesure")
            if row.get("bss_id") != site or not _recent(day, today):
                continue
            quality = fold(row.get("qualification") or "")
            status = fold(row.get("statut") or "")
            if any(word in status for word in ("rejete", "invalide", "annule")):
                continue
            if quality not in ("correcte", "non qualifie", "non qualifiee", ""):
                continue
            altitude = _number(row.get("niveau_nappe_eau"), -500, 5000)
            depth = _number(row.get("profondeur_nappe"), -100, 3000)
            if altitude is None and depth is None:
                continue
            checked = quality == "correcte" and status.startswith("donnee controlee")
            valid.append((day, altitude, depth, checked))
        if valid:
            return distance, site, town, max(valid, key=lambda r: r[0]), url
    return None


def groundwater_level(args: dict, ctx) -> str:
    fr = http.lang_of(ctx) == "fr"
    q = " ".join(str(args.get("commune") or "").split()).replace("’", "'")
    if not valid_name(q):
        raise ToolError("ask for a French commune name without an address")
    ctx.step_info = {"label": "Hub'Eau · ADES", "found": 0}
    names = [c for c in search_communes(ctx, q, 8) if fold(c["name"].replace("’", "'")) == fold(q)]
    if len(names) != 1:
        return ("Commune française introuvable ou ambiguë. Demande de préciser la commune." if fr else
                "No unique French commune found. Ask the user to clarify the commune.")
    com = names[0]
    lat, lon = _number(com["lat"], -85, 85), _number(com["lon"], -180, 180)
    if lat is None or lon is None:
        raise ToolError("missing coordinates for the commune")
    today = getattr(ctx, "today", None) or date.today()
    stations = _stations(ctx, lat, lon, today)
    reading = _reading(ctx, stations, today) if stations else None
    if not reading:
        n = http.cite(ctx, PAGE)
        return (f"Hub'Eau [{n}] ne fournit pas de relevé exploitable parmi les stations consultées à moins de "
                f"{RADIUS_KM} km de {q} depuis {MAX_AGE} jours. N'en déduis aucun niveau." if fr else
                f"No usable Hub'Eau reading [{n}] from the stations checked within {RADIUS_KM} km of {q} "
                f"in the last {MAX_AGE} days. Do not infer a level.")
    distance, site, town, (day, altitude, depth, checked), url = reading
    n = http.cite(ctx, url)
    ctx.step_info["found"] = 1

    def fmt(x):
        return str(x).replace(".", ",") if fr else str(x)

    values = []
    if altitude is not None:
        values.append(("cote " if fr else "elevation ") + fmt(altitude) + " m NGF")
    if depth is not None:
        values.append(f"profondeur de {fmt(depth)} m par rapport au repère de mesure" if fr else
                      f"depth of {fmt(depth)} m relative to the station's measuring point")
    values[0] = values[0][:1].upper() + values[0][1:]
    if fr:
        status = "contrôlé" if checked else "provisoire"
        return (f"Hub'Eau (ADES, BRGM) [{n}]. Relevé piézométrique {status} du {day} à la station {site} "
                f"de {town}, à {fmt(round(distance, 1))} km à vol d'oiseau du centre de {q}. "
                f"{', '.join(values)}. Cite la date, la station, les unités et le statut. Le repère peut différer "
                "du sol. Ce point seul ne permet de conclure ni sur toute la commune ni sur une tendance.")
    status = "checked" if checked else "provisional"
    return (f"Hub'Eau (ADES, BRGM) [{n}]. A {status} groundwater reading on {day} at station {site} in {town}, "
            f"{distance:.1f} km straight-line distance from the centre of {q}. {', '.join(values)}. "
            "Cite the date, station, units and status. The reference point may differ from ground level. "
            "One local reading cannot establish a trend or a town-wide level.")
