"""find_school: the schools of a French commune or postcode, from the Ministry of Education's open directory
« Annuaire de l'éducation » (data.education.gouv.fr, ``fr-en-annuaire-education``, Opendatasoft Explore v2.1,
keyless, Licence Ouverte 2.0): nursery and primary schools, collèges, lycées, public and private.

« Les collèges de Roubaix », « écoles maternelles à Annecy », « lycées publics à Brest », "high schools in Lille":
the commune is found by name on geo.api.gouv.fr (its INSEE code; Paris, Lyon and Marseille are asked by their
arrondissements, the way the directory codes them), a postcode is asked as it is, then **two requests**:

1. the count of establishments per ``type_etablissement`` and ``statut_public_prive`` (``group_by``): the card's
   figures, and the directory's **own spelling** of each type, so the list is never filtered on a word this code
   guessed (a filter on a misspelt type would answer « no school » where there are twenty);
2. the establishments asked for (a kind, a sector, or all), in name order, ``LIMIT`` at most.

The card gives what the directory holds and nothing else: name, nature (the directory's words), public or private,
address, telephone and website when given, the number of pupils when published. It is a directory: no ranking, no
results, no opinion on a school, and **not the catchment area** (« carte scolaire »): which collège an address
depends on is decided by the département, not written here; the card says so.

NOT verified live: the session that wrote this tool (2026-12-09) had no network route to data.education.gouv.fr
for this dataset. The field names and types are the dataset's published schema (``identifiant_de_l_etablissement``,
``nom_etablissement``, ``type_etablissement``, ``libelle_nature``, ``statut_public_prive``, ``adresse_1``,
``code_postal``, ``code_commune``, ``nom_commune``, ``telephone``, ``web``, ``nombre_d_eleves``, ``etat``,
``ecole_maternelle`` / ``ecole_elementaire`` as integers, ``fiche_onisep``); the query language is the one
school.py already uses live on the same portal (``select``, ``group_by``, ``where``).
tests/fixtures/annuaire_*.json are **recorded-shape fixtures written by hand**, not recorded answers. Run
``scripts/opendata_live.py`` (cases « Annuaire de l'éducation ») before relying on it, and re-record the demo with
``--record birds/web/demo_data/schools.json``.
"""

from __future__ import annotations

import re
from datetime import date

from birds.harness.guard import ToolError

from . import http
from .commune import best_commune
from .countries import fold
from .dpe import _ARRONDISSEMENTS

DATASET = "fr-en-annuaire-education"
API = f"https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/{DATASET}/records"
PAGE = f"https://data.education.gouv.fr/explore/dataset/{DATASET}/"
SOURCE = {"label": "Annuaire de l'éducation (ministère de l'Éducation nationale)", "url": PAGE}
LICENSE = {"label": "Licence Ouverte 2.0", "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"}
DAY = 86400.0  # the directory is refreshed daily: its answers are kept one day (http.get ttl)
LIMIT = 50  # establishments read; the card carries SHOWN of them and says how many more there are
SHOWN = 24
BUCKETS = ("ecole", "college", "lycee", "other")
# kind -> (the bucket of types it belongs to, the integer flag that narrows it)
KINDS: dict[str, tuple[str, str]] = {
    "ecole": ("ecole", ""),
    "maternelle": ("ecole", "ecole_maternelle"),
    "elementaire": ("ecole", "ecole_elementaire"),
    "college": ("college", ""),
    "lycee": ("lycee", ""),
}
FIELDS = ("identifiant_de_l_etablissement,nom_etablissement,type_etablissement,libelle_nature,statut_public_prive,"
          "type_contrat_prive,adresse_1,code_postal,nom_commune,telephone,web,nombre_d_eleves,etat,fiche_onisep")  # fmt: skip
_POSTCODE = re.compile(r"(?<!\d)(\d{5})(?!\d)")


def kind_key(text) -> str:
    """'' or the kind these words name: « écoles maternelles » → maternelle, « collèges » → college, « primaire » →
    ecole (nursery and elementary schools together, as the directory groups them)."""
    t = fold(str(text or ""))
    if not t:
        return ""
    if t in KINDS:
        return t
    for key, pat in (("maternelle", r"maternelle|nursery|pre-?school|kindergarten"),
                     ("elementaire", r"elementaire|elementary"),
                     ("college", r"college|middle school|secondary school"),
                     ("lycee", r"lycee|high school|sixth form"),
                     ("ecole", r"ecole|primaire|primary|school")):  # fmt: skip
        if re.search(rf"\b(?:{pat})s?\b", t):
            return key
    return ""


def sector_key(text) -> str:
    t = fold(str(text or ""))
    if re.search(r"\bpubli(?:c|que)s?\b|\bstate\b", t):
        return "public"
    return "prive" if re.search(r"\bprive(?:e|s|es)?\b|\bprivate\b|\bsous contrat\b|\bhors contrat\b", t) else ""


def _bucket(type_name: str) -> str:
    t = fold(type_name)
    return next((b for b in ("ecole", "college", "lycee") if t.startswith(b)), "other")


def _sector(name) -> str:
    t = fold(str(name or ""))
    return "public" if t.startswith("public") else ("prive" if t.startswith("prive") else "")


def _quote(s: str) -> str:
    """A value the directory itself returned, as an ODSQL string literal (never a word of the user)."""
    return '"' + str(s).replace("\\", "").replace('"', "") + '"'


def scope_where(place: dict) -> str:
    """The directory filter of a place: one postcode, one INSEE code, or a city's arrondissements (five digits each:
    nothing the user typed reaches the query language)."""
    if place["kind"] == "postcode":
        return f'code_postal="{place["postcode"]}"'
    codes = _ARRONDISSEMENTS.get(place["insee"])
    if codes:
        return "code_commune in (" + ",".join(f'"{c}"' for c in codes) + ")"
    return f'code_commune="{place["insee"]}"'


def counts_url(place: dict) -> str:
    return http.url(API, {"select": "type_etablissement,statut_public_prive,count(*) as n",
                          "group_by": "type_etablissement,statut_public_prive", "where": scope_where(place),
                          "limit": 100})  # fmt: skip


def tally(data) -> dict | None:
    """Request 1 read: per bucket, the count, its public and private parts and the directory's own type names.
    ``None`` when the answer is not a table."""
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return None
    out = {b: {"n": 0, "public": 0, "prive": 0, "types": [], "sectors": {}} for b in BUCKETS}
    # a hand-written sample (the demo before its live recording) says so on the card; the dataset never sets it
    out["_sample"] = bool(data.get("bird_sample"))
    for r in rows:
        if not isinstance(r, dict):
            continue
        name, n = r.get("type_etablissement"), r.get("n")
        if not isinstance(name, str) or not name.strip() or not isinstance(n, int) or isinstance(n, bool) or not 0 < n < 100_000:
            continue
        b = out[_bucket(name)]
        b["n"] += n
        if name not in b["types"]:
            b["types"].append(name)
        sec = _sector(r.get("statut_public_prive"))
        if sec:
            b[sec] += n
            b["sectors"].setdefault(sec, str(r.get("statut_public_prive")))
    return out


def list_url(place: dict, counts: dict, kind: str, sector: str) -> str | None:
    """Request 2, or None when the counts already say there is nothing of that kind or sector there."""
    where = [scope_where(place)]
    if kind:
        bucket, flag = KINDS[kind]
        types = counts[bucket]["types"]
        if not types:
            return None
        where.append("type_etablissement in (" + ",".join(_quote(t) for t in types) + ")")
        if flag:
            where.append(f"{flag}=1")
    if sector:
        names = {counts[b]["sectors"][sector] for b in BUCKETS if sector in counts[b]["sectors"]}
        if not names:
            return None
        where.append("statut_public_prive in (" + ",".join(_quote(s) for s in sorted(names)) + ")")
    return http.url(API, {"select": FIELDS, "where": " and ".join(where), "order_by": "nom_etablissement", "limit": LIMIT})


def _phone(v) -> str:
    s = re.sub(r"[^\d+]", "", str(v or ""))[:16]
    if re.fullmatch(r"0\d{9}", s):
        return " ".join(s[i:i + 2] for i in range(0, 10, 2))  # fmt: skip
    return s if 8 <= len(s.lstrip("+")) <= 15 else ""


def _web(v) -> str:
    u = str(v or "").strip()
    return http.link(u) if re.fullmatch(r"https://[\w.-]+\.[a-z]{2,}(?:/[^\s]*)?", u, re.I) and len(u) <= 200 else ""


def _onisep(v) -> str:
    u = str(v or "").strip()
    return http.link(u) if u.startswith("https://www.onisep.fr/") and len(u) <= 200 else ""


# the directory writes its natures in capitals without accents (« LYCEE D ENSEIGNEMENT GENERAL ET TECHNOLOGIQUE »)
_ACCENTS = {"ecole": "école", "ecoles": "écoles", "elementaire": "élémentaire", "college": "collège", "lycee": "lycée",
            "general": "général", "regional": "régional", "adapte": "adapté", "etablissement": "établissement",
            "specialise": "spécialisé", "specialisee": "spécialisée", "superieur": "supérieur", "experimental": "expérimental",
            "prive": "privé", "privee": "privée", "medico-social": "médico-social", "education": "éducation",
            "integre": "intégré", "integree": "intégrée", "metiers": "métiers", "hopital": "hôpital"}  # fmt: skip


def _words(s: str) -> str:
    """« ECOLE MATERNELLE » reads « École maternelle », « LYCEE D ENSEIGNEMENT GENERAL » « Lycée d'enseignement
    général »: the directory's own words, with their capitals, accents and apostrophes put back; nothing reworded. A
    text already in mixed case is the directory's spelling and stays."""
    if not s.isupper():
        return s
    out = " ".join(_ACCENTS.get(w, w) for w in s.lower().split())
    out = re.sub(r"\b([dl]) (?=[aeéèiouyh])", r"\1'", out)
    return out[:1].upper() + out[1:]


def _school(r: dict) -> dict | None:
    name = http.clean(r.get("nom_etablissement"), 110)
    if not name:
        return None
    pupils = r.get("nombre_d_eleves")
    state = http.clean(r.get("etat"), 30)
    return {
        "uai": re.sub(r"[^0-9A-Za-z]", "", str(r.get("identifiant_de_l_etablissement") or ""))[:8].upper(),
        "name": name, "bucket": _bucket(str(r.get("type_etablissement") or "")),
        "nature": _words(http.clean(r.get("libelle_nature") or r.get("type_etablissement"), 70)),
        "sector": _sector(r.get("statut_public_prive")), "contract": _words(http.clean(r.get("type_contrat_prive"), 60)),
        "address": http.clean(r.get("adresse_1"), 90), "postcode": str(r.get("code_postal") or "")[:5],
        "city": http.clean(r.get("nom_commune"), 60), "phone": _phone(r.get("telephone")), "web": _web(r.get("web")),
        "onisep": _onisep(r.get("fiche_onisep")),
        "pupils": pupils if isinstance(pupils, int) and not isinstance(pupils, bool) and 0 < pupils < 20_000 else None,
        # « OUVERT » is the rule and says nothing; « A FERMER », « A OUVRIR » are shown in the directory's words
        "state": "" if fold(state) in ("", "ouvert") else _words(state),
    }  # fmt: skip


def card(place: dict, counts: dict, listing, today: date, kind: str = "", sector: str = "") -> dict:
    """The card's data from the two answers (pure: the tests and the demo call it on recorded answers).
    ``listing`` is None when request 2 was not needed (nothing of that kind there)."""
    rows = listing.get("results") if isinstance(listing, dict) else None
    schools, seen = [], set()
    for r in rows if isinstance(rows, list) else []:
        s = _school(r) if isinstance(r, dict) else None
        if s and (s["uai"] or s["name"]) not in seen:  # one line per establishment (« multi_uai » repeats some)
            seen.add(s["uai"] or s["name"])
            schools.append(s)
    total = listing.get("total_count") if isinstance(listing, dict) else 0
    total = total if isinstance(total, int) and not isinstance(total, bool) and 0 <= total < 100_000 else len(schools)
    return {
        "type": "schools", "v": 1,
        "place": {"kind": place["kind"], "label": http.clean(place.get("label"), 80),
                  "postcode": str(place.get("postcode") or "")[:5], "insee": str(place.get("insee") or "")[:5]},
        "filter": {"kind": kind, "sector": sector},
        "counts": [{"key": b, "n": counts[b]["n"], "public": counts[b]["public"], "private": counts[b]["prive"]}
                   for b in BUCKETS if counts[b]["n"]],
        "all": sum(counts[b]["n"] for b in BUCKETS),
        "total": max(total, len(schools)), "schools": schools[:SHOWN],
        "asof": today.isoformat(), "source": SOURCE, "license": LICENSE,
        "sample": bool(counts.get("_sample") or (isinstance(listing, dict) and listing.get("bird_sample"))),
    }  # fmt: skip


def locate(ctx, q: str) -> dict | None:
    """What the words name: a postcode (asked as it is; the one of an address typed in full) or a French commune."""
    m = _POSTCODE.fullmatch(q) or (_POSTCODE.search(q) if re.match(r"\s*\d{1,4}\b(?!\d)", q) or re.search(
        r"\b(?:rue|avenue|boulevard|bd|place|chemin|impasse|all[ée]e|quai|route|cours)\b", q, re.I) else None)  # fmt: skip
    if m:
        code = m.group(1)
        return {"kind": "postcode", "label": code, "postcode": code, "insee": ""}
    com = best_commune(ctx, q)
    if com is None:
        return None
    return {"kind": "commune", "label": com["name"], "insee": com["code"],
            "postcode": com["postcodes"][0] if len(com["postcodes"]) == 1 else ""}  # fmt: skip


_KIND_FR = {"ecole": ("école", "écoles"), "maternelle": ("école maternelle", "écoles maternelles"),
            "elementaire": ("école élémentaire", "écoles élémentaires"), "college": ("collège", "collèges"),
            "lycee": ("lycée", "lycées"), "": ("établissement", "établissements")}  # fmt: skip
_KIND_EN = {"ecole": ("primary or nursery school", "primary and nursery schools"),
            "maternelle": ("nursery school", "nursery schools"), "elementaire": ("elementary school", "elementary schools"),
            "college": ("collège (middle school)", "collèges (middle schools)"), "lycee": ("lycée (high school)", "lycées (high schools)"),
            "": ("school", "schools")}  # fmt: skip
_BUCKET_FR = {"ecole": "écoles", "college": "collèges", "lycee": "lycées", "other": "autres établissements"}
_BUCKET_EN = {"ecole": "primary and nursery schools", "college": "collèges", "lycee": "lycées", "other": "other establishments"}


def what_text(kind: str, sector: str, n: int, lang: str) -> str:
    """« 14 collèges publics », "14 public collèges (middle schools)"."""
    one = n == 1
    if lang == "fr":
        noun = _KIND_FR[kind][0 if one else 1]
        fem = kind in ("ecole", "maternelle", "elementaire")
        adj = {"public": ("publique" if fem else "public") + ("" if one else "s"),
               "prive": ("privée" if fem else "privé") + ("" if one else "s"), "": ""}[sector]  # fmt: skip
        return f"{n} {noun}{' ' + adj if adj else ''}"
    adj = {"public": "public ", "prive": "private ", "": ""}[sector]
    return f"{n} {adj}{_KIND_EN[kind][0 if one else 1]}"


def find_school(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    q = " ".join(str(args.get("place") or args.get("commune") or args.get("postcode") or "").split())[:160]
    if len(q) < 2:
        raise ToolError("place is empty: ask the user which French commune or postcode")
    kind, sector = kind_key(args.get("kind")), sector_key(args.get("sector"))
    if getattr(ctx, "attached", False):
        from birds.harness.tools.places import own_words

        if not own_words(q, ctx.request):
            raise ToolError("a place read in an attached file is never looked up; ask the user to type it")
    today = getattr(ctx, "today", None) or date.today()
    place = locate(ctx, q)
    if place is None:
        ctx.step_info = {"found": 0}
        return (f"Aucune commune française nommée « {q} ». Dis-le et demande la commune ou le code postal ; n'invente "
                "aucun établissement." if lang == "fr" else
                f"No French commune named '{q}'. Say so and ask for the commune or the postcode; invent no school.")  # fmt: skip
    where = (f"le code postal {place['postcode']}" if lang == "fr" else f"postcode {place['postcode']}") \
        if place["kind"] == "postcode" else place["label"]  # fmt: skip
    counts = tally(http.get(ctx, counts_url(place), ttl=DAY))
    if counts is None:
        raise ToolError("the education directory returned no table")
    if not any(counts[b]["n"] for b in BUCKETS):
        ctx.step_info = {"found": 0}
        return (f"L'Annuaire de l'éducation ne liste aucun établissement pour {where}. Dis-le simplement et donne la page "
                f"de l'annuaire {PAGE} ; n'invente aucun établissement." if lang == "fr" else
                f"The French education directory lists no establishment for {where}. Say so and give the directory page "
                f"{PAGE}; invent no school.")  # fmt: skip
    u = list_url(place, counts, kind, sector)
    listing = http.get(ctx, u, ttl=DAY) if u else None
    w = card(place, counts, listing, today, kind, sector)
    n = http.cite(ctx, PAGE)
    ctx.step_info = {"widget": w, "label": "Annuaire de l'éducation", "found": w["total"]}
    names = _BUCKET_FR if lang == "fr" else _BUCKET_EN
    sep = " : " if lang == "fr" else ": "
    tally_txt = ", ".join(
        f"{names[c['key']]}{sep}{c['n']}" + (f" (public {c['public']}, {'privé' if lang == 'fr' else 'private'} {c['private']})"
                                             if c["key"] != "other" else "")
        for c in w["counts"])  # fmt: skip
    asked = what_text(kind, sector, w["total"], lang)
    rows = []
    for s in w["schools"][:12]:
        sec = {"public": "public", "prive": "privé" if lang == "fr" else "private", "": ""}[s["sector"]]
        bits = [s["name"], s["nature"], sec, ", ".join(x for x in (s["address"], f"{s['postcode']} {s['city']}".strip()) if x),
                (("tél. " if lang == "fr" else "tel. ") + s["phone"]) if s["phone"] else "", s["state"]]  # fmt: skip
        rows.append(" — ".join(b for b in bits if b))
    body = " ; ".join(rows) if lang == "fr" else "; ".join(rows)
    more = w["total"] - len(w["schools"][:12])
    if lang == "fr":
        if not w["schools"]:
            return (f"Annuaire de l'éducation pour {where} : {tally_txt}. Aucun résultat pour la demande "
                    f"({asked.split(' ', 1)[1]}). Une fiche est affichée sous ta réponse : dis-le en une phrase avec ces "
                    f"chiffres exacts ; n'invente aucun établissement. Source à citer : [{n}].")  # fmt: skip
        return (f"Annuaire de l'éducation pour {where} : {tally_txt}. Demande : {asked}, par ordre alphabétique : {body}"
                f"{f' ; et {more} de plus sur la fiche ou dans l’annuaire' if more > 0 else ''}. Une fiche est affichée sous ta "
                "réponse : réponds en 2 ou 3 phrases avec ces chiffres exacts, sans recopier toute la liste. Réserves à "
                "dire si utile : c'est un annuaire, pas un classement ni un avis ; il ne dit pas de quel établissement "
                f"dépend une adresse (carte scolaire). N'ajoute ni résultat au bac, ni réputation. Source à citer : [{n}].")  # fmt: skip
    if not w["schools"]:
        return (f"French education directory for {where}: {tally_txt}. No result for the request ({asked.split(' ', 1)[1]}). "
                f"A card is shown under your answer: say so in one sentence with these exact figures; invent no school. "
                f"Source to cite: [{n}].")  # fmt: skip
    return (f"French education directory for {where}: {tally_txt}. Request: {asked}, in name order: {body}"
            f"{f'; and {more} more on the card or in the directory' if more > 0 else ''}. A card is shown under your answer: "
            "answer in 2 or 3 sentences with these exact figures, without copying the whole list. Reserves to state when "
            "useful: this is a directory, not a ranking or an opinion; it does not say which school an address depends on "
            f"(catchment areas). Add no exam result and no reputation. Source to cite: [{n}].")  # fmt: skip
