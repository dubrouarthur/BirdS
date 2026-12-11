"""natural_risks: the natural and technological risks known at a French address or in a French commune, from
Géorisques (ministère de la Transition écologique, BRGM; Licence Ouverte / Etalab 2.0, keyless).

« Risques naturels au 20 avenue de Ségur 75007 Paris », « ma commune est-elle en zone inondable ? Roubaix », « is
Chamonix exposed to avalanches? »: **one** Géorisques request, the report « Connaître les risques près de chez moi »
(``/api/v1/resultats_rapport_risque``): with ``code_insee`` for a commune (found by name on geo.api.gouv.fr), with
``latlon`` for an address (found on the Base Adresse Nationale, Bird's address geocoder; a weak match shows nothing).
The answer lists every risk of the report (flood, rising groundwater, coast, earthquake, ground movement, clay
shrink-swell, avalanche, wildfire, volcano, cyclone, radon; classified industrial sites, nuclear, hazardous-material
pipelines, polluted soils, dam failure, mining) with ``present`` and two statuses in Géorisques' own words, at the
address and in the commune (« Risque Existant - faible », « Risque non Connu », « Risque Concerne »…).

The card repeats those statuses in words (never a colour alone), nothing more: Bird computes no level and no score.
It links the official report Géorisques gives for that very place and says what it is: information, **not** the
regulatory « état des risques » a sale or a lease requires.

Verified live on 2026-12-09 (tests/fixtures/georisques_rapport_*.json): the shapes above, ``adresse: null`` and null
address statuses for a ``code_insee`` report, HTTP 404 ``{"message": "Les paramètres saisis ne sont pas correct."}``
for a point outside France or an unknown code, ``Cache-Control: no-store`` (so nothing is kept), and an upstream that
sometimes closes the connection without answering (one retry, then the calm « source indisponible »).
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date

from birds.harness.guard import ToolError

from . import http
from .commune import BAN, MIN_SCORE, best_commune, looks_like_address

API = "https://georisques.gouv.fr/api/v1/resultats_rapport_risque"
PAGE = "https://www.georisques.gouv.fr/"
REPORT_HOME = "https://www.georisques.gouv.fr/mes-risques/connaitre-les-risques-pres-de-chez-moi"
SOURCE = {"label": "Géorisques (ministère de la Transition écologique, BRGM)", "url": PAGE}
LICENSE = {"label": "Licence Ouverte 2.0", "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"}
GROUPS = (("natural", "risquesNaturels"), ("tech", "risquesTechnologiques"))
RETRY_PAUSE = 0.4  # seconds before the second round of tries (fetch)
MAX_CARD_BYTES = 8000
MAX_RISKS = 24  # the report has 18 today; a longer answer is cut, never a card beyond its size cap
# Géorisques writes two labels without their accents: the same words, spelt
_LABEL_FIX = {"Feu de foret": "Feu de forêt", "Recul du trait de cote": "Recul du trait de côte"}
_LEVELS = {"faible": "low", "modere": "moderate", "important": "high"}
_STATES = {"existant": "present", "concerne": "concerned", "non concerne": "not_concerned", "non connu": "not_known",
           "inconnu": "unknown"}  # fmt: skip
_RANK = {"present": 0, "concerned": 0, "other": 1, "unknown": 2, "not_known": 2, "not_concerned": 3}


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def status(raw) -> dict | None:
    """Géorisques' own status, read: « Risque Existant - faible » → {state: present, level: low}; a wording this
    code does not know keeps its text (state « other »), never a guess. ``None`` when there is no status."""
    text = http.clean(raw, 80)
    if not text:
        return None
    body = re.sub(r"^risque\s+", "", text, flags=re.I)
    head, _, tail = body.partition(" - ")
    state = _STATES.get(_fold(head).strip())
    if state is None:
        return {"state": "other", "level": "", "text": body}
    level = _LEVELS.get(_fold(tail).strip(), "") if state == "present" else ""
    # « Existant - très fort » (a level this code does not name): the words stay, as Géorisques wrote them
    return {"state": state, "level": level, "text": body if (tail and not level) else ""}


def _risk(key: str, group: str, r: dict) -> dict:
    label = http.clean(r.get("libelle"), 80) or key
    return {"key": re.sub(r"[^A-Za-z]", "", str(key))[:40], "group": group, "label": _LABEL_FIX.get(label, label),
            "here": status(r.get("libelleStatutAdresse")), "commune": status(r.get("libelleStatutCommune")),
            "detail": http.clean(r.get("specifique"), 160)}  # fmt: skip


def _report_url(u) -> str:
    u = str(u or "")
    return http.link(u) if u.startswith("https://www.georisques.gouv.fr/") and len(u) <= 600 else REPORT_HOME


def card(where: dict, data: dict, today: date) -> dict | None:
    """The card's data from one Géorisques report (pure: the tests and the demo call it on recorded answers).
    ``where``: {"mode": "address" | "commune", "label", "lat", "lon", "score"}: what Bird asked for."""
    if not isinstance(data, dict) or not any(isinstance(data.get(k), dict) for _, k in GROUPS):
        return None
    mode = "address" if where.get("mode") == "address" else "commune"
    risks, absent = [], []
    for group, field in GROUPS:
        for key, r in (data.get(field) or {}).items():
            if not isinstance(r, dict):
                continue
            row = _risk(key, group, r)
            if r.get("present") is True:
                risks.append(row)
            else:
                absent.append({"key": row["key"], "label": row["label"]})
    risks = risks[:MAX_RISKS]
    if mode == "address":  # what is known at the address first; Géorisques' own order otherwise
        risks.sort(key=lambda x: _RANK.get((x["here"] or {}).get("state", "not_known"), 2))
    else:
        for row in risks:
            row["here"] = None  # a commune report gives none; never the status of some point of it
    com = data.get("commune") if isinstance(data.get("commune"), dict) else {}
    name = http.clean(com.get("libelle"), 80)
    here = sum(1 for x in risks if (x["here"] or {}).get("state") in ("present", "concerned"))
    w = {
        "type": "risks", "v": 1, "mode": mode,
        "place": {"label": http.clean(where.get("label"), 160) or name,
                  # « ROUBAIX » (a commune report) reads « Roubaix »; a mixed-case name is Géorisques' own
                  "commune": name.title() if name.isupper() else name,
                  "postcode": str(com.get("codePostal") or "")[:5], "insee": str(com.get("codeInsee") or "")[:5],
                  "lat": where.get("lat"), "lon": where.get("lon")},
        "risks": risks, "absent": absent[:MAX_RISKS],
        "counts": {"here": here if mode == "address" else None, "commune": sum(1 for x in risks if x["commune"])},
        "report": _report_url(data.get("url")), "asof": today.isoformat(),
        "source": SOURCE, "license": LICENSE,
    }  # fmt: skip
    # the real reports weigh 2.5 to 4 kB; an answer swollen beyond the card's cap loses its details, then its tail
    while len(json.dumps(w, ensure_ascii=False).encode()) > MAX_CARD_BYTES and w["risks"]:
        if any(r["detail"] for r in w["risks"]):
            for r in w["risks"]:
                r["detail"] = ""
        else:
            w["risks"].pop()
    return w


def locate_address(ctx, q: str) -> dict | None:
    """The address on the Base Adresse Nationale (the geocoder of find_commune), or None when the BAN does not
    recognise it well enough: a risk card for another address would be worse than none."""
    data = http.get(ctx, http.url(BAN, {"q": q, "limit": 1, "index": "address"}))
    feats = (data or {}).get("features") if isinstance(data, dict) else None
    f = feats[0] if isinstance(feats, list) and feats and isinstance(feats[0], dict) else {}
    props = f.get("properties") or {}
    coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
    try:
        lon, lat, score = float(coords[0]), float(coords[1]), float(props.get("score") or 0)
    except (TypeError, ValueError, IndexError):
        return None
    if not props.get("label") or score < MIN_SCORE or not (-180 <= lon <= 180 and -90 <= lat <= 90):
        return None
    return {"mode": "address", "label": http.clean(props.get("label"), 160), "lat": round(lat, 5),
            "lon": round(lon, 5), "score": round(score, 2)}  # fmt: skip


def fetch(ctx, where: dict) -> dict | None:
    """The report, or None when Géorisques has none for that place (its 404: outside France, unknown code).
    Géorisques sometimes closes a connection without answering (live 2026-12-09: about one request in three, on
    fresh connections too); http.get tries twice, and a second round follows a short pause before the calm failure."""
    from birds.harness import geo

    params = ({"latlon": f"{where['lon']:.5f},{where['lat']:.5f}"} if where["mode"] == "address"
              else {"code_insee": where["code"]})  # fmt: skip
    data = None
    for attempt in (0, 1):
        try:
            data = http.get(ctx, http.url(API, params))
            break
        except ToolError as e:
            msg = str(e)
            if msg == "HTTP 404":
                return None
            dropped = "could not be reached" in msg and "Timeout" not in msg and "(recorded)" not in msg
            if attempt == 0 and dropped:
                geo.POLICY.sleep(RETRY_PAUSE)
                continue
            raise
    return data if isinstance(data, dict) else None


_STATE_FR = {"present": "existant", "concerned": "concerné", "not_concerned": "non concerné",
             "not_known": "non connu", "unknown": "inconnu"}  # fmt: skip
_STATE_EN = {"present": "present", "concerned": "concerned", "not_concerned": "not concerned",
             "not_known": "none known", "unknown": "unknown"}  # fmt: skip
_LEVEL_FR = {"low": "faible", "moderate": "modéré", "high": "important"}
_LEVEL_EN = {"low": "low", "moderate": "moderate", "high": "high"}


def status_text(s: dict | None, lang: str) -> str:
    if not s:
        return ""
    if s["state"] == "other" or s.get("text"):
        return s.get("text") or ""
    word = (_STATE_FR if lang == "fr" else _STATE_EN)[s["state"]]
    level = (_LEVEL_FR if lang == "fr" else _LEVEL_EN).get(s["level"], "")
    return f"{word} ({level})" if level else word


def natural_risks(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    q = " ".join(str(args.get("place") or args.get("address") or args.get("commune") or "").split())[:160]
    if len(q) < 2:
        raise ToolError("place is empty: ask the user which French address or commune")
    if getattr(ctx, "attached", False):
        from birds.harness.tools.places import own_words

        if not own_words(q, ctx.request):  # an address read in an attached file is never looked up
            raise ToolError("a place read in an attached file is never looked up; ask the user to type it")
    today = getattr(ctx, "today", None) or date.today()
    if looks_like_address(q):
        where = locate_address(ctx, q)
        if where is None:
            ctx.step_info = {"found": 0}
            return (f"La Base Adresse Nationale ne reconnaît pas « {q} ». Dis-le et demande l'adresse complète (numéro, "
                    "voie, code postal, commune) ; n'invente aucun risque." if lang == "fr" else
                    f"The French national address base does not recognise '{q}'. Say so and ask for the full address "
                    "(number, street, postcode, town); invent no risk.")  # fmt: skip
    else:
        com = best_commune(ctx, q)
        if com is None:
            ctx.step_info = {"found": 0}
            return (f"Aucune commune française nommée « {q} ». Dis-le et demande la commune ou l'adresse en France ; "
                    "n'invente aucun risque." if lang == "fr" else
                    f"No French commune named '{q}'. Say so and ask for the commune or the address in France; invent "
                    "no risk.")  # fmt: skip
        where = {"mode": "commune", "label": com["name"], "code": com["code"], "lat": com.get("lat"),
                 "lon": com.get("lon")}  # fmt: skip
    w = card(where, fetch(ctx, where) or {}, today)
    if w is None or not (w["risks"] or w["absent"]):
        ctx.step_info = {"found": 0}
        return (f"Géorisques n'a pas de rapport pour « {where['label']} » (lieu hors de France, ou non couvert). Dis-le "
                f"simplement et donne le site officiel {PAGE} ; n'invente aucun risque." if lang == "fr" else
                f"Géorisques has no report for '{where['label']}' (outside France, or not covered). Say so and give "
                f"the official site {PAGE}; invent no risk.")  # fmt: skip
    n = http.cite(ctx, PAGE)
    ctx.step_info = {"widget": w, "label": "Géorisques", "found": len(w["risks"])}
    addr = w["mode"] == "address"

    def line(r: dict) -> str:
        here, com_ = status_text(r["here"], lang), status_text(r["commune"], lang)
        if addr and lang == "fr":
            return f"{r['label']} : à l'adresse {here or '—'}, dans la commune {com_ or '—'}"
        if addr:
            return f"{r['label']} (French label): at the address {here or '—'}, in the commune {com_ or '—'}"
        return f"{r['label']} : {com_ or '—'}" if lang == "fr" else f"{r['label']} (French label): {com_ or '—'}"

    body = " ; ".join(line(r) for r in w["risks"])
    p = w["place"]
    if lang == "fr":
        head = (f"Risques connus au {p['label']} (commune de {p['commune']})" if addr
                else f"Risques recensés dans la commune de {p['commune']} ({p['postcode']})")  # fmt: skip
        return (f"{head}, selon Géorisques (ministère de la Transition écologique, BRGM) : {body}. Non signalés ici : "
                f"{', '.join(x['label'] for x in w['absent']) or '—'}. Rapport officiel complet : {w['report']} . Une fiche est affichée sous "
                f"ta réponse : réponds en 2 ou 3 phrases avec ces statuts exacts, dans les mots de Géorisques ; « non "
                f"connu » ou « inconnu » ne veut pas dire « sans risque ». C'est une information, pas l'état des risques "
                f"réglementaire exigé pour une vente ou une location ; n'ajoute aucun niveau ni conseil. Source à "
                f"citer : [{n}].")  # fmt: skip
    head = (f"Known risks at {p['label']} (commune of {p['commune']})" if addr
            else f"Risks recorded in the commune of {p['commune']} ({p['postcode']})")  # fmt: skip
    return (f"{head}, according to Géorisques (French Ministry for the Ecological Transition, BRGM): {body}. Not "
            f"reported here: {', '.join(x['label'] for x in w['absent']) or '—'}. Full official report (French): {w['report']} . A card is "
            f"shown under your answer: answer in 2 or 3 sentences with these exact statuses; 'none known' or 'unknown' "
            f"does not mean 'no risk'. It is information, not the regulatory risk statement (« état des risques ») "
            f"required for a sale or a lease; add no level and no advice. Source to cite: [{n}].")  # fmt: skip
