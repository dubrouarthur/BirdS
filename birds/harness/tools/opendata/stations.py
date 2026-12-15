"""Annual passenger movements at one French station, SNCF Gares & Connexions (ODbL).

The 2025 series counts arrivals and departures separately, including transfers. The earlier series
uses a different method. Only the passenger column is relevant, never the estimate including visitors.
"""

from __future__ import annotations

import re
from datetime import date

from birds.harness.guard import ToolError

from . import http
from .countries import fold

API = "https://ressources.data.sncf.com/api/explore/v2.1/catalog/datasets/frequentation-gares/records"
PAGE = "https://ressources.data.sncf.com/explore/dataset/frequentation-gares/"
SOURCE = "SNCF Gares & Connexions · Fréquentation en gares · ODbL"
LIMIT = 12


def name_key(name) -> str:
    """Only plain words can enter ODSQL. Ignore case, accents, apostrophes and hyphens."""
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-ZÀ-ÖØ-öø-ÿŒœ'’ -]{2,80}", name):
        return ""
    words = re.findall("[a-z]+", fold(name.replace("’", " ").replace("œ", "oe").replace("Œ", "OE")))
    return " ".join(words) if 0 < len(words) <= 10 else ""


def station_traffic(args: dict, ctx) -> str:
    key = name_key(args.get("station"))
    if len(key) < 2:
        raise ToolError("ask for the name of a French railway station")
    if getattr(ctx, "attached", False):
        from birds.harness.tools.places import own_words

        if not own_words(args["station"], ctx.request):
            raise ToolError("ask the user to type the station name")
    # ODS search also returns approximate matches. Never equate the first hit with the requested station.
    url = http.url(API, {"where": f'search(nom_gare,"{key}")', "limit": LIMIT})
    data = http.get(ctx, url, max_bytes=64_000, retry=False, store=False)
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) > LIMIT:
        raise ToolError("SNCF returned no list")
    matches, exact = [], []
    for row in rows:
        name = name_key(row.get("nom_gare")) if isinstance(row, dict) else ""
        if name == key:
            exact.append(row)
        if f" {key} " in f" {name} ":
            matches.append(row)
    fr = http.lang_of(ctx) == "fr"
    cite = http.cite(ctx, PAGE)
    ctx.step_info = {"label": "SNCF Gares & Connexions", "found": 0}
    source = f"{SOURCE} [{cite}]"
    if len(exact) != 1 and (len(matches) != 1 or data.get("total_count") != len(rows)):
        names = ", ".join(r["nom_gare"] for r in matches[:5])
        prompt = ("Gare non identifiée avec certitude. Demandez son nom complet."
                  if fr else "No unambiguous station match. Ask for the full station name.")
        return f"{prompt} {names}\n{source}"
    row = (exact or matches)[0]
    year = (getattr(ctx, "today", None) or date.today()).year
    years = [int(k[-4:]) for k in row if re.fullmatch(r"total_voyageurs_20[0-9]{2}", k)
             and 2025 <= int(k[-4:]) <= year]
    if not years:
        raise ToolError("SNCF returned no table of annual passenger movements")
    year = max(years)
    total = row[f"total_voyageurs_{year}"]
    if type(total) not in (int, float) or not 0 <= total <= 1_000_000_000 or total != int(total):
        raise ToolError("SNCF returned no data for this station")
    name = row["nom_gare"]
    requested = set(re.findall(r"\b(?:19|20)\d{2}\b", getattr(ctx, "request", "") or ""))
    if requested and requested != {str(year)}:
        prompt = (f"Cette série fournit {year} pour {name}. La période demandée n’est pas disponible."
                  if fr else f"This series reports {year} for {name}. The requested period is unavailable.")
        return f"{prompt}\n{source}"
    ctx.step_info.update(found=1, year=year)
    number = f"{int(total):,}"
    if fr:
        number = number.replace(",", "\u202f")
        return (f"{name} en {year} · {number} montées et descentes de voyageurs, hors RATP. "
                "Les correspondances comptent deux fois. Ce total ne mesure pas des personnes distinctes. "
                f"La méthode a changé en 2025, comparaison avec 2015–2024 à éviter.\n{source}")
    return (f"{name} in {year} · {number} passenger boardings and alightings, excluding RATP. "
            "Transfers count twice. This is not a count of unique people. "
            f"The method changed in 2025. Avoid comparisons with 2015–2024.\n{source}")
