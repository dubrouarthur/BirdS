"""energy_label: how the energy performance diagnostics (DPE) of a French commune or postcode spread over the labels
A to G, from ADEME's open data « DPE Logements existants (depuis juillet 2021) » (data.ademe.fr, data-fair API,
keyless, Licence Ouverte 2.0).

« Répartition des étiquettes énergie dans le 75011 », « combien de passoires thermiques à Lille ? », « DPE moyen à
Roubaix »: the commune is found by name on geo.api.gouv.fr (its INSEE code; Paris, Lyon and Marseille are asked by
their arrondissements, the way the dataset codes them), a postcode is asked as it is, then **two aggregate requests**:
``values_agg`` (the diagnostics counted per ``etiquette_dpe``) and ``simple_metrics_agg`` (the medians of the primary
energy use and of the emissions per m², the first and last diagnostic dates). A postcode adds one ``values_agg`` on
``nom_commune_ban`` to name its communes.

Privacy: the dataset holds one line per diagnostic, with the dwelling's address. Bird never reads a line: only the two
aggregates above, never ``/lines``, never a filter on an address, a street or a DPE number; an address typed by the
user is refused before any request, and a place with fewer than ``MIN_TOTAL`` diagnostics shows no figures at all.

The card says what the figures are: diagnostics, not dwellings (a dwelling diagnosed twice counts twice, a dwelling
never sold nor let since July 2021 is absent), so it is no picture of the whole housing stock. There is no « average
DPE »: the answer gives the most frequent label and the medians, in ADEME's units.

Verified live on 2026-12-09 (tests/fixtures/ademe_dpe_*.json): dataset id ``meg-83tjwtg8dyz4vv7h1dqe`` (slug
``dpe03existant``, 16 140 637 lines, data updated 2026-12-02), the filters ``<field>_eq`` / ``<field>_in``, an empty
answer ``{"total": 0, "aggs": []}`` for an unknown code, approximate percentiles (they move in the first decimal from
one call to the next: shown rounded), ``Cache-Control: public, max-age=300``, and the published limits for anonymous
calls: 600 requests and 20 s of cumulated processing per 60 s (HTTP 429 beyond).
"""

from __future__ import annotations

import re
from datetime import date

from birds.harness.guard import ToolError

from . import http
from .commune import best_commune, looks_like_address
from .countries import fold

DATASET = "dpe03existant"
API = f"https://data.ademe.fr/data-fair/api/v1/datasets/{DATASET}"
PAGE = f"https://data.ademe.fr/datasets/{DATASET}"
SOURCE = {"label": "ADEME · DPE Logements existants (depuis juillet 2021)", "url": PAGE}
LICENSE = {"label": "Licence Ouverte 2.0", "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"}
LABELS = "ABCDEFG"
SIEVES = "FG"  # « passoires énergétiques »: the two last labels
MIN_TOTAL = 30  # fewer diagnostics than this: no distribution, no median (a few dwellings could be told apart)
METRIC_FIELDS = "conso_5_usages_par_m2_ep,emission_ges_5_usages_par_m2,date_etablissement_dpe"
# the dataset codes the three cities by arrondissement (live: 75056 holds 419 lines, 75101-75120 hold 874 032)
_ARRONDISSEMENTS = {
    "75056": [str(75100 + i) for i in range(1, 21)],
    "69123": [str(69380 + i) for i in range(1, 10)],
    "13055": [str(13200 + i) for i in range(1, 17)],
}
_POSTCODE = re.compile(r"\d{5}")


def scope_filter(place: dict) -> dict:
    """The dataset filter of a place: one postcode, one INSEE code, or a city's arrondissements. Nothing else is
    ever filtered on (no address, no street, no diagnostic number)."""
    if place["kind"] == "postcode":
        return {"code_postal_ban_eq": place["postcode"]}
    codes = _ARRONDISSEMENTS.get(place["insee"])
    return {"code_insee_ban_in": ",".join(codes)} if codes else {"code_insee_ban_eq": place["insee"]}


def _median(metrics: dict, field: str) -> float | None:
    for p in (metrics.get(field) or {}).get("percentiles") or []:
        if isinstance(p, dict) and p.get("key") == 50 and isinstance(p.get("value"), (int, float)):
            v = float(p["value"])
            return v if 0 <= v < 10_000 else None
    return None


def _day(v) -> str:
    s = str(v or "")[:10]
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else ""


def card(place: dict, labels, metrics, today: date) -> dict | None:
    """The card's data from the two aggregates (pure: the tests and the demo call it on recorded answers).
    ``None`` when the answers are not aggregates; ``{"small": True, …}`` under ``MIN_TOTAL`` diagnostics."""
    if not isinstance(labels, dict) or not isinstance(labels.get("aggs"), list):
        return None
    counts = dict.fromkeys(LABELS, 0)
    for a in labels["aggs"]:
        k = str((a or {}).get("value") or "").strip().upper() if isinstance(a, dict) else ""
        n = a.get("total") if isinstance(a, dict) else None
        if k in counts and isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 100_000_000:
            counts[k] += n
    total = sum(counts.values())
    base = {
        "type": "dpe", "v": 1,
        "place": {"kind": place["kind"], "label": http.clean(place.get("label"), 80),
                  "postcode": str(place.get("postcode") or "")[:5], "insee": str(place.get("insee") or "")[:5],
                  "communes": [http.clean(c, 60) for c in (place.get("communes") or [])][:4],
                  "more": int(place.get("more") or 0)},
        "total": total, "min_total": MIN_TOTAL, "asof": today.isoformat(), "source": SOURCE, "license": LICENSE,
    }  # fmt: skip
    if total < MIN_TOTAL:
        return {**base, "small": True, "total": None}  # not even the count of a handful of dwellings
    m = (metrics or {}).get("metrics") if isinstance(metrics, dict) else None
    m = m if isinstance(m, dict) else {}
    conso, ges = _median(m, "conso_5_usages_par_m2_ep"), _median(m, "emission_ges_5_usages_par_m2")
    dates = m.get("date_etablissement_dpe") or {}
    top = max(LABELS, key=lambda k: (counts[k], -LABELS.index(k)))
    sieves = sum(counts[k] for k in SIEVES)
    return {
        **base, "small": False,
        "labels": [{"k": k, "n": counts[k], "pct": round(100 * counts[k] / total, 1)} for k in LABELS],
        "top": top, "sieves": {"n": sieves, "pct": round(100 * sieves / total, 1)},
        # ADEME's percentiles are approximate: whole numbers, never a false precision
        "median": {"conso": round(conso) if conso is not None else None, "ges": round(ges) if ges is not None else None},
        "period": {"from": _day(dates.get("min")), "to": _day(dates.get("max"))},
    }  # fmt: skip


def _names(data) -> tuple[list[str], int]:
    """The communes of a postcode as the diagnostics name them (« Paris », « PARIS »: one name), most frequent first."""
    seen: dict[str, str] = {}
    for a in (data or {}).get("aggs") or [] if isinstance(data, dict) else []:
        name = http.clean((a or {}).get("value") if isinstance(a, dict) else "", 60)
        name = re.sub(r"\s+\d+(?:er|e|ème)\s+Arrondissement$", "", name, flags=re.I)
        if name and fold(name) not in seen:
            seen[fold(name)] = name.title() if name.isupper() else name
    names = list(seen.values())
    total = (data or {}).get("total_values") if isinstance(data, dict) else 0
    more = max(0, (total if isinstance(total, int) else 0) - len((data or {}).get("aggs") or [])) if names else 0
    return names[:3], more + max(0, len(names) - 3)


def locate(ctx, q: str) -> dict | None:
    """What the words name: a postcode (asked as it is) or a French commune (Bird's geocoder); never an address."""
    if _POSTCODE.fullmatch(q):
        return {"kind": "postcode", "label": q, "postcode": q, "insee": ""}
    com = best_commune(ctx, q)
    if com is None:
        return None
    return {"kind": "commune", "label": com["name"], "insee": com["code"],
            "postcode": com["postcodes"][0] if len(com["postcodes"]) == 1 else ""}  # fmt: skip


def fetch(ctx, place: dict) -> tuple[dict, dict]:
    flt = scope_filter(place)
    labels = http.get(ctx, http.url(f"{API}/values_agg", {"field": "etiquette_dpe", "size": 0, "agg_size": 10, **flt}))
    if not isinstance(labels, dict) or not labels.get("total"):
        return labels if isinstance(labels, dict) else {}, {}
    if labels["total"] < MIN_TOTAL:
        return labels, {}  # no median is even asked for a handful of dwellings
    metrics = http.get(ctx, http.url(f"{API}/simple_metrics_agg", {"fields": METRIC_FIELDS, "metrics": "min,max,percentiles",
                                                                  "percents": "50", **flt}))  # fmt: skip
    if place["kind"] == "postcode":
        names = http.get(ctx, http.url(f"{API}/values_agg", {"field": "nom_commune_ban", "size": 0, "agg_size": 6, **flt}))
        place["communes"], place["more"] = _names(names)
    return labels, metrics if isinstance(metrics, dict) else {}


def _fr(n: float | int) -> str:
    s = f"{n:,.1f}" if isinstance(n, float) and n != int(n) else f"{int(n):,}"
    return s.replace(",", " ").replace(".", ",")


def _en(n: float | int) -> str:
    return f"{n:,.1f}" if isinstance(n, float) and n != int(n) else f"{int(n):,}"


def where_text(p: dict, lang: str) -> str:
    if p["kind"] != "postcode":
        return p["label"]
    names = ", ".join(p.get("communes") or [])
    more = p.get("more") or 0
    if more and names:
        names += f" et {more} autre{'s' if more > 1 else ''}" if lang == "fr" else f" and {more} more"
    code = f"le {p['postcode']}" if lang == "fr" else f"postcode {p['postcode']}"
    return f"{code} ({names})" if names else code


def energy_label(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    q = " ".join(str(args.get("place") or args.get("commune") or args.get("postcode") or "").split())[:120]
    if len(q) < 2:
        raise ToolError("place is empty: ask the user which French commune or postcode")
    if looks_like_address(q):  # never one dwelling: said before any request
        ctx.step_info = {"found": 0}
        return ("Bird ne cherche jamais le DPE d'un logement précis : seulement la répartition des étiquettes d'une "
                "commune ou d'un code postal. Dis-le simplement et propose la commune ou le code postal ; ne donne "
                "aucune étiquette pour cette adresse." if lang == "fr" else
                "Bird never looks up the energy certificate of one dwelling: only how the labels spread over a commune "
                "or a postcode. Say so and offer the commune or the postcode; give no label for this address.")  # fmt: skip
    if getattr(ctx, "attached", False):
        from birds.harness.tools.places import own_words

        if not own_words(q, ctx.request):
            raise ToolError("a place read in an attached file is never looked up; ask the user to type it")
    today = getattr(ctx, "today", None) or date.today()
    place = locate(ctx, q)
    if place is None:
        ctx.step_info = {"found": 0}
        return (f"Aucune commune française nommée « {q} ». Dis-le et demande la commune ou le code postal ; n'invente "
                "aucun chiffre." if lang == "fr" else
                f"No French commune named '{q}'. Say so and ask for the commune or the postcode; invent no figure.")  # fmt: skip
    labels, metrics = fetch(ctx, place)
    w = card(place, labels, metrics, today)
    where = where_text(place, lang)
    if w is None or (not w["small"] and not w["total"]) or (w["small"] and not labels.get("total")):
        ctx.step_info = {"found": 0}
        return (f"Les données DPE de l'ADEME ne contiennent aucun diagnostic pour {where}. Dis-le simplement et donne "
                f"la page du jeu de données {PAGE} ; n'invente aucun chiffre." if lang == "fr" else
                f"ADEME's DPE data hold no diagnostic for {where}. Say so and give the dataset page {PAGE}; invent no "
                "figure.")  # fmt: skip
    n = http.cite(ctx, PAGE)
    ctx.step_info = {"widget": w, "label": "ADEME", "found": 0 if w["small"] else w["total"]}
    if w["small"]:
        return (f"Moins de {MIN_TOTAL} diagnostics pour {where} dans les données de l'ADEME : Bird n'affiche alors ni "
                "répartition ni médiane, pour qu'aucun logement ne puisse être reconnu. Dis-le en une phrase et propose "
                f"une commune plus grande ou le département ; ne donne aucun chiffre. Source à citer : [{n}]."
                if lang == "fr" else
                f"Fewer than {MIN_TOTAL} diagnostics for {where} in ADEME's data: Bird then shows neither a distribution "
                "nor a median, so that no dwelling can be told apart. Say so in one sentence and offer a larger commune; "
                f"give no figure. Source to cite: [{n}].")  # fmt: skip
    f = _fr if lang == "fr" else _en
    pct = " %" if lang == "fr" else "%"
    spread = (" ; " if lang == "fr" else "; ").join(f"{x['k']} {f(x['pct'])}{pct} ({f(x['n'])})" for x in w["labels"])
    med, per, sv = w["median"], w["period"], w["sieves"]
    if lang == "fr":
        medians = ((f" Médiane : {f(med['conso'])} kWh d'énergie primaire par m² et par an" if med["conso"] is not None else "")
                   + (f", {f(med['ges'])} kg de CO2 par m² et par an." if med["ges"] is not None else "."))  # fmt: skip
        return (f"DPE de logements existants enregistrés par l'ADEME pour {where} : {f(w['total'])} diagnostics établis "
                f"du {per['from']} au {per['to']}. Répartition par étiquette énergie : {spread}. Étiquette la plus "
                f"fréquente : {w['top']}. Passoires énergétiques (F et G) : {f(sv['n'])} diagnostics, {f(sv['pct'])}{pct}."
                f"{medians} Une fiche est affichée sous ta réponse : réponds en 2 ou 3 phrases avec ces chiffres exacts. "
                "Réserves à dire : ce sont des diagnostics de logements existants réalisés depuis juillet 2021 (le neuf est un autre jeu de données), "
                "pas tout le parc de logements, et un logement diagnostiqué deux fois compte deux fois ; il n'existe pas "
                "de « DPE moyen », seulement une étiquette la plus fréquente et des médianes. Ne donne jamais le DPE "
                f"d'une adresse ; n'ajoute ni prix ni conseil de travaux. Source à citer : [{n}].")  # fmt: skip
    medians = ((f" Median: {f(med['conso'])} kWh of primary energy per m² per year" if med["conso"] is not None else "")
               + (f", {f(med['ges'])} kg of CO2 per m² per year." if med["ges"] is not None else "."))  # fmt: skip
    return (f"Energy performance diagnostics (DPE) of existing dwellings recorded by ADEME for {where}: {f(w['total'])} "
            f"diagnostics issued from {per['from']} to {per['to']}. Spread by energy label: {spread}. Most frequent label: "
            f"{w['top']}. Energy sieves (labels F and G): {f(sv['n'])} diagnostics, {f(sv['pct'])}{pct}.{medians} A card "
            "is shown under your answer: answer in 2 or 3 sentences with these exact figures. Reserves to state: these "
            "are diagnostics of existing dwellings made since July 2021 (new builds are another dataset), not the whole housing stock, "
            "and a dwelling diagnosed twice counts twice; there is no 'average DPE', only a most frequent label and "
            "medians. Never give the DPE of one address; add no price and no renovation advice. Source to cite: "
            f"[{n}].")  # fmt: skip
