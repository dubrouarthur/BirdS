"""water_quality: the tap water of a French commune, from the health authorities' sanitary checks (contrôle
sanitaire des ARS, base SISE-Eaux of the Ministry of Health) as Hub'Eau publishes them (OFB / BRGM, Licence Ouverte
2.0, keyless).

« L'eau du robinet est-elle potable à Lille ? », « nitrates dans l'eau de Quimper », « tap water quality in Lyon »:
the commune is found by name on geo.api.gouv.fr (its INSEE code), then the results of its distribution networks over
the last twelve months are read in one Hub'Eau request. The card shows the latest sample: the official conformity
verdict (bacteriological and physico-chemical quality limits, quality references), the ARS's own conclusion word for
word, the key parameters measured with their limit, the network and its operator, and how many samples of the
year met the limits. Nothing is judged by Bird: every verdict is the one the health authority wrote.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from birds.harness.guard import ToolError

from . import http
from .commune import best_commune

API = "https://hubeau.eaufrance.fr/api/v1/qualite_eau_potable/resultats_dis"
PAGE = "https://hubeau.eaufrance.fr/page/api-qualite-eau-potable"
LICENSE = {"label": "Licence Ouverte 2.0", "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"}
SOURCE = {"label": "Hub'Eau · contrôle sanitaire (ministère de la Santé, ARS)", "url": PAGE}
FIELDS = ("code_prelevement,date_prelevement,code_parametre,libelle_parametre,resultat_numerique,"
          "resultat_alphanumerique,libelle_unite,limite_qualite_parametre,reference_qualite_parametre,"
          "conclusion_conformite_prelevement,conformite_limites_bact_prelevement,conformite_limites_pc_prelevement,"
          "conformite_references_bact_prelevement,conformite_references_pc_prelevement,nom_distributeur,nom_moa,"
          "nom_uge,reseaux,nom_commune,code_commune")  # fmt: skip
WINDOW_DAYS = 365
PAGE_SIZE = 1000  # one request: the newest results first (« sort=desc »), about 300 bytes each
MAX_NETWORKS = 4

# the parameters a reader looks for, in the card's order: (key, label pattern on the lab's own wording)
KEY_PARAMS: tuple[tuple[str, re.Pattern], ...] = (
    ("ecoli", re.compile(r"escherichia|e\.?\s*coli", re.I)),
    ("enterococci", re.compile(r"ent[ée]rocoques", re.I)),
    ("nitrates", re.compile(r"^nitrates\b", re.I)),
    ("pesticides", re.compile(r"total\s+des\s+pesticides|pesticides\s+totaux", re.I)),
    ("hardness", re.compile(r"titre\s+hydrotim", re.I)),  # « l'eau est-elle calcaire ? »: among the first five
    ("ph", re.compile(r"^ph\b", re.I)),
    ("conductivity", re.compile(r"^conductivit", re.I)),
    ("turbidity", re.compile(r"^turbidit", re.I)),
    ("chlorine", re.compile(r"^chlore\s+libre", re.I)),
)
_VERDICT = {"C": True, "N": False}  # « S »: no such parameter measured in that sample (neither yes nor no)


def _flag(v) -> bool | None:
    return _VERDICT.get(str(v or "").strip().upper()[:1])


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _limit_text(s) -> str:
    """« <=50 mg/L » as « ≤ 50 mg/L », « >=6,5 et <=9 unité pH » as « ≥ 6,5 et ≤ 9 » (the lab's own wording)."""
    t = http.clean(s, 60)
    t = re.sub(r"\s*<=\s*", " ≤ ", t)
    t = re.sub(r"\s*>=\s*", " ≥ ", t)
    t = re.sub(r"\s*\bunit[ée]\s+pH\b", "", t, flags=re.I)
    return " ".join(t.split())


def _ceiling(limit: str, unit: str) -> float | None:
    """The upper bound of a « ≤ N unit » limit, when the result is in the same unit (else no gauge is drawn)."""
    m = re.fullmatch(r"≤ (\d+(?:[.,]\d+)?)\s*(.*)", limit or "")
    if not m:
        return None
    lim_unit = re.sub(r"\s+", "", m.group(2)).lower()
    if lim_unit and lim_unit != re.sub(r"\s+", "", unit or "").lower():
        return None
    return float(m.group(1).replace(",", "."))


def _unit(u) -> str:
    t = http.clean(u, 24)
    return "" if re.fullmatch(r"(?i)sans\s+objet|unit[ée]\s+ph|-|", t) else t


def _param(r: dict) -> dict:
    unit = _unit(r.get("libelle_unite"))
    limit = _limit_text(r.get("limite_qualite_parametre"))
    ref = _limit_text(r.get("reference_qualite_parametre"))
    val = _num(r.get("resultat_numerique"))
    shown = http.clean(r.get("resultat_alphanumerique"), 24)  # the lab's own writing (« <0,5 », « 12 »)
    ceil = _ceiling(limit, unit)
    return {
        "label": http.clean(r.get("libelle_parametre"), 80), "value": shown, "number": val,
        "unit": unit, "limit": limit, "reference": ref,
        # share of the limit reached (« ≤ 50 mg/L » and 12 mg/L: 0.24), for the gauge only; never a verdict
        "ratio": round(min(val / ceil, 1.5), 3) if (ceil and val is not None and val >= 0) else None,
    }  # fmt: skip


def _network(r: dict) -> dict:
    nets = r.get("reseaux") if isinstance(r.get("reseaux"), list) else []
    n = next((x for x in nets if isinstance(x, dict) and x.get("code")), {})
    return {"code": http.clean(n.get("code"), 16), "name": http.clean(n.get("nom") or r.get("nom_uge"), 80)}


def _samples(rows: list[dict]) -> list[dict]:
    """One entry per sample (code_prelevement), newest first: its date, network, verdicts and results."""
    by: dict[str, dict] = {}
    for r in rows:
        if not isinstance(r, dict):
            continue
        code = str(r.get("code_prelevement") or "")[:24]
        day = str(r.get("date_prelevement") or "")[:10]
        if not code or not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
            continue
        s = by.get(code)
        if s is None:
            s = by[code] = {
                "code": code, "date": day, "network": _network(r),
                "limits_bact": _flag(r.get("conformite_limites_bact_prelevement")),
                "limits_pc": _flag(r.get("conformite_limites_pc_prelevement")),
                "refs_bact": _flag(r.get("conformite_references_bact_prelevement")),
                "refs_pc": _flag(r.get("conformite_references_pc_prelevement")),
                "conclusion": http.clean(r.get("conclusion_conformite_prelevement"), 400),
                "operator": http.clean(r.get("nom_distributeur"), 100), "owner": http.clean(r.get("nom_moa"), 100),
                "rows": [],
            }  # fmt: skip
        s["rows"].append(r)
    return sorted(by.values(), key=lambda s: (s["date"], s["code"]), reverse=True)


def verdict(s: dict) -> str:
    """ok | refs (limits met, a quality reference exceeded) | bad (a quality limit exceeded) | unknown."""
    lim = [s["limits_bact"], s["limits_pc"]]
    if False in lim:
        return "bad"
    if True not in lim:
        return "unknown"
    return "refs" if False in (s["refs_bact"], s["refs_pc"]) else "ok"


def _key_params(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for key, rx in KEY_PARAMS:
        r = next((x for x in rows if rx.search(str(x.get("libelle_parametre") or "").strip())), None)
        if r is not None and key not in seen:
            seen.add(key)
            out.append({"key": key, **_param(r)})
    return out


def card(commune: dict, rows: list[dict], today: date) -> dict | None:
    """The card's data from Hub'Eau's rows (pure: the tests and the demo call it on recorded answers)."""
    samples = _samples(rows)
    if not samples:
        return None
    last = samples[0]
    nets: dict[str, dict] = {}
    for s in samples:  # newest first: the first sample seen of each network is its latest
        k = s["network"]["code"] or s["network"]["name"]
        if k and k not in nets:
            nets[k] = {**s["network"], "date": s["date"], "verdict": verdict(s)}
    counts = {"ok": 0, "refs": 0, "bad": 0, "unknown": 0}
    for s in samples:
        counts[verdict(s)] += 1
    others = [n for k, n in nets.items() if k != (last["network"]["code"] or last["network"]["name"])]
    return {
        "type": "water", "v": 1,
        "commune": {"name": commune["name"], "code": commune["code"], "dept": commune.get("dept") or {},
                    "population": commune.get("population")},
        "sample": {
            "date": last["date"], "network": last["network"], "verdict": verdict(last),
            "limits": {"bact": last["limits_bact"], "pc": last["limits_pc"]},
            "references": {"bact": last["refs_bact"], "pc": last["refs_pc"]},
            "conclusion": last["conclusion"], "operator": last["operator"], "owner": last["owner"],
            "params": _key_params(last["rows"]), "measured": len(last["rows"]),
        },
        "year": {"since": min(s["date"] for s in samples), "samples": len(samples), **counts,
                 "timeline": [{"date": s["date"], "verdict": verdict(s)} for s in reversed(samples[:60])]},
        "networks": {"count": len(nets), "others": others[: MAX_NETWORKS - 1]},
        "asof": today.isoformat(),
        "source": SOURCE, "license": LICENSE,
    }  # fmt: skip


def fetch(ctx, code: str, today: date) -> list[dict]:
    since = (today - timedelta(days=WINDOW_DAYS)).isoformat()
    data = http.get(ctx, http.url(API, {"code_commune": code, "date_min_prelevement": since, "size": PAGE_SIZE,
                                        "sort": "desc", "fields": FIELDS}))  # fmt: skip
    rows = (data or {}).get("data") if isinstance(data, dict) else None
    return rows if isinstance(rows, list) else []


_V_FR = {"ok": "conforme aux limites et aux références de qualité",
         "refs": "conforme aux limites de qualité, avec une référence de qualité dépassée",
         "bad": "NON conforme : une limite de qualité est dépassée", "unknown": "conformité non précisée"}  # fmt: skip
_V_EN = {"ok": "within the quality limits and references", "refs": "within the quality limits, one quality "
         "reference exceeded", "bad": "NOT compliant: a quality limit is exceeded", "unknown": "compliance not given"}  # fmt: skip


def water_quality(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    q = " ".join(str(args.get("commune") or args.get("name") or "").split())[:80]
    if len(q) < 2:
        raise ToolError("commune is empty: ask the user which French commune")
    today = getattr(ctx, "today", None) or date.today()
    com = best_commune(ctx, q)
    if com is None:
        ctx.step_info = {"found": 0}
        return (f"Aucune commune française nommée « {q} ». Dis-le ; n'invente aucun résultat d'analyse." if lang == "fr"
                else f"No French commune named '{q}'. Say so; invent no test result.")  # fmt: skip
    w = card(com, fetch(ctx, com["code"], today), today)
    if w is None:
        ctx.step_info = {"found": 0}
        return (f"Hub'Eau ne publie aucun prélèvement d'eau du robinet à {com['name']} ({com['dept'].get('name', '')}) "
                f"sur les douze derniers mois. Dis-le simplement et propose la mairie ou l'ARS ; n'invente aucun "
                f"résultat." if lang == "fr" else
                f"Hub'Eau publishes no tap-water sample for {com['name']} over the last twelve months. Say so and "
                f"suggest the town hall or the regional health agency; invent no result.")  # fmt: skip
    n = http.cite(ctx, PAGE)
    ctx.step_info = {"widget": w, "label": "Hub'Eau", "found": w["year"]["samples"]}
    s, y = w["sample"], w["year"]
    params = "; ".join(f"{p['label']} {p['value'] or p['number']}{(' ' + p['unit']) if p['unit'] else ''}"
                       f"{(' (limite ' + p['limit'] + ')') if p['limit'] else ''}" for p in s["params"][:6])  # fmt: skip
    if lang == "fr":
        return (f"Eau du robinet à {com['name']} (Hub'Eau, contrôle sanitaire de l'ARS) : dernier prélèvement le "
                f"{s['date']} sur le réseau {s['network']['name'] or '?'}, {_V_FR[s['verdict']]}. Conclusion de l'ARS : "
                f"« {s['conclusion'] or '—'} ». Mesures : {params or '—'}. Sur douze mois : {y['samples']} prélèvements, "
                f"{y['ok'] + y['refs']} conforme(s) aux limites, {y['bad']} non conforme(s). Une fiche est affichée sous ta "
                f"réponse : réponds en 2 phrases avec ces faits exacts, sans avis médical ni chiffre ajouté. Source à "
                f"citer : [{n}].")  # fmt: skip
    return (f"Tap water in {com['name']} (Hub'Eau, regional health agency checks): latest sample on {s['date']} on the "
            f"{s['network']['name'] or '?'} network, {_V_EN[s['verdict']]}. The agency's conclusion (French): "
            f"« {s['conclusion'] or '—'} ». Results: {params or '—'}. Over twelve months: {y['samples']} samples, "
            f"{y['ok'] + y['refs']} within the limits, {y['bad']} not. A card is shown under your answer: answer in 2 "
            f"sentences with these exact facts, no medical advice, no added figure. Source to cite: [{n}].")  # fmt: skip
