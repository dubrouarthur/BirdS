"""A use case's **cadrage** (framing note), docs/STUDIO_WORKFLOWS.md § 10: its shape, validated here for every save,
draft and note (``clean``); the **readiness view** computed in code from the validated fields, never by the model
(``score``, mirrored by ``static/studio-cases/cases-data.js`` on the same fixtures); the monthly **energy and credit
estimate** from Bird's own measured Wh-per-token figures (``energy``); the AI Act rules (``poc_blocked``,
``forced_criteria``); and the **Note de cadrage** built from the validated data, no generation (``note_doc``: a canvas
document, exported to Word by the canvas pipeline).

The model only ever writes inside these fields (``cadrage_draft.py``); the person's own fields are never overwritten
(``meta.rempli_par[path] == "vous"``); a number the model puts in a KPI must appear in the person's words
(``numbers_ok``), else it is dropped and a question asks for it.
"""

from __future__ import annotations

import re
import time
import unicodedata

from .spec import SpecError, _text

VERSION = 1
FREQUENCES = ("quotidienne", "hebdomadaire", "mensuelle", "ponctuelle")
RUNS_PER_MONTH = {"quotidienne": 21.0, "hebdomadaire": 4.33, "mensuelle": 1.0, "ponctuelle": 0.25}  # working days
DATA_TYPES = ("document", "tableur", "base", "web", "connecteur")
SENSIBILITES = ("publique", "interne", "confidentielle", "personnelle", "sensible")  # sensible: art. 9 RGPD
SENSITIVE = ("personnelle", "sensible")
DISPONIBLE = ("oui", "non", "a_obtenir")
MODES = ("en_ligne", "local", "securise")  # the three ways to use Bird (CLAUDE.md)
NIVEAUX = ("interdit", "haut", "transparence", "minimal")
# the AI Act's categories a level may name: art. 5 (prohibited practices), annex III and art. 6(1) (high risk),
# art. 50 (transparency); « minimal » names none
CATEGORIES = {
    "interdit": ("manipulation", "vulnerabilites", "notation_sociale", "police_predictive", "moissonnage_visages",
                 "emotions_travail_ecole", "categorisation_biometrique", "identification_temps_reel"),
    "haut": ("biometrie", "infrastructures_critiques", "education", "emploi", "services_essentiels", "credit",
             "repression", "migration", "justice", "produit_reglemente"),
    "transparence": ("dialogue", "contenu_genere", "hypertrucage", "emotions_hors_travail"),
    "minimal": (),
}  # fmt: skip
# the 10 principles of UNESCO's Recommendation on the Ethics of AI (2021)
PRINCIPES = ("proportionnalite", "surete", "vie_privee", "gouvernance", "responsabilite", "transparence",
             "controle_humain", "durabilite", "sensibilisation", "equite")  # fmt: skip
BASES_LEGALES = ("consentement", "contrat", "obligation_legale", "interet_vital", "mission_publique", "interet_legitime")
MESURES = ("pass_rate", "latence_p95", "wh_par_execution", "validation_humaine", "autre")
DEFAULT_OP = {"pass_rate": "gte", "latence_p95": "lte", "wh_par_execution": "lte", "validation_humaine": "eq", "autre": "gte"}
# every field the model may fill and the person may own (a list counts as one field)
FIELDS = (
    "besoin.probleme", "besoin.situation_actuelle", "besoin.declencheur", "utilisateurs", "valeur.gains",
    "valeur.kpis", "donnees", "contraintes.delai", "contraintes.budget", "contraintes.mode", "contraintes.langues",
    "contraintes.integrations", "risques.ai_act", "risques.ethique", "risques.rgpd", "risques.autres", "effort",
    "go_no_go",
)  # fmt: skip
MAX_QUESTIONS = 5
MAX_DESCRIPTION = 4000
ENERGY_SOURCE = "docs/measures/energy-35b-2026-12-10.md"
# tokens of one run when no evaluation has measured them: per step of a workflow, or a single agent turn
EST_IN_STEP, EST_OUT_STEP, EST_EACH = 2500, 600, 3


def _enum(v, allowed, default=None):
    return v if isinstance(v, str) and v in allowed else default


def _num(v, lo: float, hi: float, *, integer=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return None
    if not lo <= v <= hi:
        return None
    return int(v) if integer else (int(v) if float(v).is_integer() else round(float(v), 4))


def _bool(v):
    return v if isinstance(v, bool) else None


def _list(v, most: int) -> list:
    return list(v[:most]) if isinstance(v, list) else []


def _t(v, limit: int, field: str) -> str:
    """One line, cut (not refused) when longer: a model's overlong text is shortened, a control or template marker is
    refused like everywhere in the Studio (``spec._text``)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = str(v)
    if not isinstance(v, str):
        v = ""
    v = " ".join(unicodedata.normalize("NFC", v).split())
    return _text(v[:limit], limit, field)


def _strings(v, most: int, limit: int, field: str) -> list[str]:
    out = []
    for x in _list(v, most * 2):
        s = _t(x, limit, field)
        if s and s not in out:
            out.append(s)
    return out[:most]


def empty() -> dict:
    return clean({})


def clean(raw, *, now: float | None = None) -> dict:
    """The cadrage, validated and complete (every section present, unknown keys dropped). Raises ``SpecError`` on a
    control character or a template marker (a pasted prompt), like the agents' fields."""
    if not isinstance(raw, dict):
        raise SpecError("type", "cadrage")
    now = time.time() if now is None else now
    b = raw.get("besoin") if isinstance(raw.get("besoin"), dict) else {}
    v = raw.get("valeur") if isinstance(raw.get("valeur"), dict) else {}
    c = raw.get("contraintes") if isinstance(raw.get("contraintes"), dict) else {}
    r = raw.get("risques") if isinstance(raw.get("risques"), dict) else {}
    e = raw.get("effort") if isinstance(raw.get("effort"), dict) else {}
    users = []
    for u in _list(raw.get("utilisateurs"), 6):
        if isinstance(u, dict) and (p := _t(u.get("profil"), 80, "utilisateurs.profil")):
            users.append({"profil": p, "nombre": _num(u.get("nombre"), 1, 10_000_000, integer=True),
                          "frequence": _enum(u.get("frequence"), FREQUENCES, "ponctuelle")})  # fmt: skip
    kpis = []
    for k in _list(v.get("kpis"), 6):
        if isinstance(k, dict) and (n := _t(k.get("nom"), 80, "valeur.kpis.nom")):
            kpis.append({"nom": n, "unite": _t(k.get("unite"), 24, "valeur.kpis.unite"),
                         "actuel": _num(k.get("actuel"), -1e12, 1e12), "cible": _num(k.get("cible"), -1e12, 1e12),
                         "mesure": _t(k.get("mesure"), 200, "valeur.kpis.mesure")})  # fmt: skip
    data = []
    for d in _list(raw.get("donnees"), 10):
        if isinstance(d, dict) and (n := _t(d.get("nom"), 80, "donnees.nom")):
            data.append({"nom": n, "type": _enum(d.get("type"), DATA_TYPES, "document"),
                         "volume": _t(d.get("volume"), 60, "donnees.volume"),
                         "sensibilite": _enum(d.get("sensibilite"), SENSIBILITES, "interne"),
                         "disponible": _enum(d.get("disponible"), DISPONIBLE, "a_obtenir"),
                         "source": _t(d.get("source"), 120, "donnees.source")})  # fmt: skip
    act = r.get("ai_act") if isinstance(r.get("ai_act"), dict) else {}
    niveau = _enum(act.get("niveau"), NIVEAUX)
    categorie = _enum(act.get("categorie"), CATEGORIES.get(niveau or "", ()))
    ethics, seen = [], set()
    for x in _list(r.get("ethique"), 20):
        p = _enum(x.get("principe"), PRINCIPES) if isinstance(x, dict) else None
        if p and p not in seen:
            seen.add(p)
            ethics.append({"principe": p, "constat": _t(x.get("constat"), 300, "risques.ethique.constat"),
                           "mesure": _t(x.get("mesure"), 300, "risques.ethique.mesure")})  # fmt: skip
    ethics.sort(key=lambda x: PRINCIPES.index(x["principe"]))
    g = r.get("rgpd") if isinstance(r.get("rgpd"), dict) else {}
    criteria = []
    for x in _list(raw.get("go_no_go"), 6):
        if isinstance(x, dict) and (cr := _t(x.get("critere"), 120, "go_no_go.critere")):
            m = _enum(x.get("mesure"), MESURES, "autre")
            criteria.append({"critere": cr, "mesure": m, "op": _enum(x.get("op"), ("gte", "lte", "eq"), DEFAULT_OP[m]),
                             "seuil": _num(x.get("seuil"), -1e9, 1e9), "unite": _t(x.get("unite"), 24, "go_no_go.unite"),
                             **({"auto": True} if x.get("auto") is True else {})})  # fmt: skip
    questions = []
    for q in _list(raw.get("questions"), MAX_QUESTIONS * 2):
        if isinstance(q, dict) and q.get("champ") in FIELDS and (text := _t(q.get("question"), 200, "questions")):
            if all(x["champ"] != q["champ"] for x in questions):
                questions.append({"champ": q["champ"], "question": text})
    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    by = meta.get("rempli_par") if isinstance(meta.get("rempli_par"), dict) else {}
    out = {
        "v": VERSION,
        "nom": _t(raw.get("nom"), 80, "nom"),
        "description": _text(str(raw.get("description") or "")[:MAX_DESCRIPTION], MAX_DESCRIPTION, "description", multiline=True),
        "besoin": {"probleme": _t(b.get("probleme"), 600, "besoin.probleme"),
                   "situation_actuelle": _t(b.get("situation_actuelle"), 600, "besoin.situation_actuelle"),
                   "declencheur": _t(b.get("declencheur"), 300, "besoin.declencheur")},
        "utilisateurs": users,
        "valeur": {"gains": _strings(v.get("gains"), 6, 200, "valeur.gains"), "kpis": kpis},
        "donnees": data,
        "contraintes": {"delai": _t(c.get("delai"), 80, "contraintes.delai"),
                        "budget": _t(c.get("budget"), 80, "contraintes.budget"),
                        "mode": _enum(c.get("mode"), MODES),
                        "langues": _strings(c.get("langues"), 6, 24, "contraintes.langues"),
                        "integrations": _strings(c.get("integrations"), 8, 60, "contraintes.integrations")},
        "risques": {
            "ai_act": {"niveau": niveau, "motif": _t(act.get("motif"), 400, "risques.ai_act.motif"),
                       "categorie": categorie, "confirme_par_vous": act.get("confirme_par_vous") is True and niveau is not None},
            "ethique": ethics,
            "rgpd": {"donnees_personnelles": _bool(g.get("donnees_personnelles")),
                     "base_legale": _enum(g.get("base_legale"), BASES_LEGALES),
                     "aipd_probable": _bool(g.get("aipd_probable")),
                     "minimisation": _t(g.get("minimisation"), 300, "risques.rgpd.minimisation"),
                     "duree_conservation": _t(g.get("duree_conservation"), 80, "risques.rgpd.duree_conservation")},
            "autres": _strings(r.get("autres"), 6, 200, "risques.autres"),
        },
        "effort": {"complexite": _num(e.get("complexite"), 1, 5, integer=True),
                   "etapes_estimees": _num(e.get("etapes_estimees"), 1, 8, integer=True),
                   "jours_estimes": _num(e.get("jours_estimes"), 0, 365),
                   "competences": _strings(e.get("competences"), 8, 60, "effort.competences")},
        "go_no_go": criteria,
        "questions": questions,
        "meta": {"v": VERSION, "cree": _num(meta.get("cree"), 0, 1e11) or now,
                 "modifie": _num(meta.get("modifie"), 0, 1e11) or now,
                 "rempli_par": {k: by[k] for k in FIELDS if by.get(k) in ("bird", "vous")}},
    }  # fmt: skip
    return out


# ---------------------------------------------------------------- fields, merge, numbers


def get(c: dict, path: str):
    cur = c
    for part in path.split("."):
        cur = cur.get(part) if isinstance(cur, dict) else None
    return cur


def _set(c: dict, path: str, value) -> None:
    parts = path.split(".")
    cur = c
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


def filled(value) -> bool:
    """A field holds something: a text, a list with items, an object with one filled value (AI Act: a level)."""
    if isinstance(value, dict):
        if "niveau" in value:
            return value.get("niveau") is not None
        if "donnees_personnelles" in value:
            return value.get("donnees_personnelles") is not None
        return any(filled(v) for v in value.values() if not isinstance(v, list) or v)
    if isinstance(value, list):
        return bool(value)
    return value not in (None, "")


def merge(current: dict, proposed: dict, *, by: str = "bird") -> tuple[dict, list[str]]:
    """``proposed`` written into ``current`` field by field: a field the person wrote (``rempli_par == "vous"``) is
    never overwritten; an empty proposal never erases. Returns (cadrage, fields changed)."""
    out = clean(current)
    mine = out["meta"]["rempli_par"]
    changed = []
    for path in FIELDS:
        if mine.get(path) == "vous":
            continue
        new = get(proposed, path)
        if not filled(new) or new == get(out, path):
            continue
        if path == "risques.ai_act" and get(out, path).get("confirme_par_vous"):
            continue  # a level the person confirmed is theirs
        _set(out, path, new)
        mine[path] = by
        changed.append(path)
    for key in ("nom",):
        if proposed.get(key) and not out.get(key):
            out[key] = proposed[key]
    out["questions"] = [q for q in proposed.get("questions") or [] if mine.get(q["champ"]) != "vous"][:MAX_QUESTIONS]
    out["meta"]["modifie"] = time.time()
    return clean(out), changed


_NUMBER = re.compile(r"(?<![\w.,])[-+]?\d{1,3}(?:[   .]\d{3})+(?:,\d+)?|[-+]?\d+(?:[.,]\d+)?")


def numbers_in(text: str) -> set[float]:
    """The numbers written in a text (« 1 200 », « 12,5 », « 30 % »), as floats; « 2 jours » gives 2."""
    out = set()
    for m in _NUMBER.finditer(str(text or "")):
        raw = re.sub(r"[   ]", "", m.group(0))
        if re.fullmatch(r"[-+]?\d{1,3}(?:\.\d{3})+", raw):
            raw = raw.replace(".", "")
        try:
            out.add(float(raw.replace(",", ".")))
        except ValueError:
            continue
    return out


def numbers_ok(c: dict, said: str) -> tuple[dict, list[str]]:
    """Every KPI figure (current, target) and user count the model filled must appear in the person's words (the
    description and their answers): an invented one becomes ``null``. Returns (cadrage, paths emptied)."""
    known = numbers_in(said)
    emptied = []
    for i, k in enumerate(c["valeur"]["kpis"]):
        for f in ("actuel", "cible"):
            if k[f] is not None and float(k[f]) not in known:
                k[f] = None
                emptied.append(f"valeur.kpis.{i}.{f}")
    for i, u in enumerate(c["utilisateurs"]):
        if u["nombre"] is not None and float(u["nombre"]) not in known:
            u["nombre"] = None
            emptied.append(f"utilisateurs.{i}.nombre")
    return c, emptied


# ---------------------------------------------------------------- AI Act


def poc_blocked(c: dict) -> bool:
    """« interdit » (art. 5): Bird does not prototype this case, whoever set the level."""
    return c["risques"]["ai_act"]["niveau"] == "interdit"


def forced_criteria(c: dict, lang: str = "fr") -> list[dict]:
    """A « haut » level adds human oversight to the go/no-go criteria (art. 14), never removable while it stands."""
    if c["risques"]["ai_act"]["niveau"] != "haut":
        return []
    en = lang == "en"
    return [{"critere": "Human validation before any decision" if en else "Validation humaine avant toute décision",
             "mesure": "validation_humaine", "op": "eq", "seuil": 1, "unite": "", "auto": True},
            {"critere": "Documentation and human oversight required (art. 14)" if en else
             "Documentation et contrôle humain requis (art. 14)", "mesure": "autre", "op": "gte", "seuil": None,
             "unite": "", "auto": True}]  # fmt: skip


def with_forced(c: dict, lang: str = "fr") -> dict:
    """The criteria with the forced ones first (each once), the others after; a forced one left once the level is
    lowered goes."""
    forced = forced_criteria(c, lang)
    keep = [x for x in c["go_no_go"] if not x.get("auto")]
    have = {x["mesure"] for x in keep}
    out = [f for f in forced if f["mesure"] not in have or f["mesure"] == "autre"] + keep
    return {**c, "go_no_go": out[:6]}


# ---------------------------------------------------------------- readiness (§ 10.3): pure, mirrored in JS


def _share(n: int, total: int) -> float:
    return n / total if total else 0.0


def score(c: dict) -> dict:
    """Five gauges 0-100 and a total, from the validated fields only; a verdict in words (its code); the points still
    to make precise (each one a code and the field it concerns); alerts (sensitive data online). Mirrored by
    ``cases-data.js score`` on the same fixtures (tests/data/studio_cases/score_cases.json)."""
    b, v, d, r = c["besoin"], c["valeur"], c["donnees"], c["risques"]
    points: list[dict] = []
    besoin = (40 if b["probleme"] else 0) + (25 if b["situation_actuelle"] else 0) + (15 if b["declencheur"] else 0) + \
        (20 if c["utilisateurs"] else 0)  # fmt: skip
    if not b["probleme"]:
        points.append({"code": "need_problem", "field": "besoin.probleme"})
    if not c["utilisateurs"]:
        points.append({"code": "need_users", "field": "utilisateurs"})
    complete = sum(1 for k in v["kpis"] if k["cible"] is not None and k["mesure"])
    valeur = (30 if v["gains"] else 0) + (round(70 * _share(complete, len(v["kpis"]))) if v["kpis"] else 0)
    if not v["kpis"] or complete < len(v["kpis"]):
        points.append({"code": "value_kpi", "field": "valeur.kpis"})
    personal = [x for x in d if x["sensibilite"] in SENSITIVE]
    g = r["rgpd"]
    treated = g["donnees_personnelles"] is True and bool(g["minimisation"]) and g["base_legale"] is not None
    donnees = 0
    if d:
        donnees = round(60 * _share(sum(1 for x in d if x["disponible"] == "oui"), len(d))) + (40 if not personal or treated else 0)
        if any(x["disponible"] != "oui" for x in d):
            points.append({"code": "data_missing", "field": "donnees"})
    else:
        points.append({"code": "data_none", "field": "donnees"})
    act = r["ai_act"]
    rgpd_done = g["donnees_personnelles"] is False or treated
    risques = (20 if act["niveau"] else 0) + (20 if act["confirme_par_vous"] else 0) + \
        round(40 * len(r["ethique"]) / len(PRINCIPES)) + (20 if rgpd_done else 0)  # fmt: skip
    if not act["confirme_par_vous"]:
        points.append({"code": "risk_ai_act", "field": "risques.ai_act"})
    if len(r["ethique"]) < len(PRINCIPES):
        points.append({"code": "risk_ethics", "field": "risques.ethique", "n": len(PRINCIPES) - len(r["ethique"])})
    if not rgpd_done:
        points.append({"code": "risk_gdpr", "field": "risques.rgpd"})
    mode = c["contraintes"]["mode"]
    alerts = []
    clash = mode == "en_ligne" and any(x["sensibilite"] == "sensible" for x in d)
    if clash:
        alerts.append({"code": "sensitive_online", "field": "contraintes.mode"})
    e = c["effort"]
    faisabilite = (20 if e["complexite"] else 0) + (10 if e["etapes_estimees"] else 0) + \
        (15 if c["contraintes"]["delai"] else 0) + (15 if mode else 0) + (40 if mode and not clash else 0)  # fmt: skip
    if not mode:
        points.append({"code": "feas_mode", "field": "contraintes.mode"})
    if not e["complexite"]:
        points.append({"code": "feas_effort", "field": "effort"})
    gauges = {"besoin": besoin, "valeur": valeur, "donnees": donnees, "risques": risques, "faisabilite": faisabilite}
    total = round(sum(gauges.values()) / len(gauges))
    if act["niveau"] == "interdit":
        verdict = {"code": "blocked", "n": 0}
    elif total >= 70 and act["confirme_par_vous"] and not clash and rgpd_done:  # personal data: treated first
        verdict = {"code": "ready", "n": len(points)}
    else:
        verdict = {"code": "todo", "n": len(points) + len(alerts)}
    return {"gauges": gauges, "total": total, "verdict": verdict, "points": points, "alerts": alerts}


# ---------------------------------------------------------------- energy and credits (§ 10.4)


def runs_per_month(c: dict) -> float | None:
    if not c["utilisateurs"]:
        return None
    return round(sum((u["nombre"] or 1) * RUNS_PER_MONTH[u["frequence"]] for u in c["utilisateurs"]), 2)


def tokens_per_run(flow: dict | None) -> tuple[int, int]:
    """Estimated input and output tokens of one run: per step of the workflow (× a « for each »), or one agent turn."""
    steps = (flow or {}).get("steps") or []
    if not steps:
        return EST_IN_STEP, EST_OUT_STEP
    rounds = sum(EST_EACH if s.get("each") else 1 for s in steps)
    return EST_IN_STEP * rounds, EST_OUT_STEP * rounds


def energy(c: dict, flow: dict | None = None, measured: dict | None = None, grid_intensity: float | None = None) -> dict:
    """Wh per run and per month (central value and range), from Bird's measured figures (``settings.ENERGY_35B``,
    the hosted model's), never a word about the machine. Tokens per run: measured by an evaluation when given
    (``{"tokens_in", "tokens_out"}`` per run), else estimated from the workflow. gCO2e only with a grid intensity
    configured (like the Consommation panel); credits from the API's beta grid (api_pricing.credits)."""
    from birds.web import api_pricing
    from birds.web.settings import ENERGY_35B as E

    m = measured or {}
    if isinstance(m.get("tokens_in"), (int, float)) and isinstance(m.get("tokens_out"), (int, float)) and m["tokens_out"] > 0:
        tin, tout, kind = int(m["tokens_in"]), int(m["tokens_out"]), "measured"
    else:
        (tin, tout), kind = tokens_per_run(flow), "estimated"

    def wh(i: float, o: float) -> float:
        return tin / 1000 * i + tout / 1000 * o

    per_run = {"central": round(wh(E["wh_per_1k_in"], E["wh_per_1k_out"]), 3),
               "low": round(wh(E["wh_per_1k_in_range"][0], E["wh_per_1k_out_range"][0]), 3),
               "high": round(wh(E["wh_per_1k_in_range"][1], E["wh_per_1k_out_range"][1]), 3)}  # fmt: skip
    runs = runs_per_month(c)
    out = {"tokens_in": tin, "tokens_out": tout, "tokens_kind": kind, "wh_per_run": per_run, "runs_per_month": runs,
           "source": ENERGY_SOURCE, "credits_per_run": api_pricing.credits(tin, tout, level="hirondelle")[0],
           "credits_status": api_pricing.STATUS}  # fmt: skip
    if runs is not None:
        out["wh_per_month"] = {k: round(x * runs, 2) for k, x in per_run.items()}
        out["credits_per_month"] = round(out["credits_per_run"] * runs)
        if grid_intensity:
            out["co2_g_per_month"] = round(out["wh_per_month"]["central"] / 1000 * float(grid_intensity), 1)
            out["grid_intensity"] = float(grid_intensity)
    return out


# ---------------------------------------------------------------- the Note de cadrage (§ 10.5)

LABELS = {
    "fr": {
        "made": "Conçu avec Bird, modèle français", "summary": "Synthèse", "verdict.ready": "Prêt pour un POC",
        "verdict.todo": "À préciser : {n} point(s)", "verdict.blocked": "Bloqué : niveau AI Act interdit",
        "score": "Maturité", "need": "Besoin", "users": "Utilisateurs", "value": "Valeur et indicateurs",
        "data": "Données et documents", "constraints": "Contraintes", "risks": "Risques", "effort": "Effort",
        "gonogo": "Critères go / no-go", "unesco": "Grille éthique (Recommandation de l'UNESCO)",
        "energy": "Énergie et coût estimés", "questions": "Questions ouvertes", "results": "Résultats du POC",
        "problem": "Problème", "current": "Situation actuelle", "trigger": "Déclencheur", "gains": "Gains attendus",
        "ai_act": "AI Act", "gdpr": "RGPD", "others": "Autres risques", "not_legal": "Cette note n'est pas un avis "
        "juridique : le niveau AI Act et les points RGPD sont à faire valider par votre référent.",
        "confirmed": "niveau vérifié par vous", "unconfirmed": "niveau proposé par Bird, à vérifier",
        "none": "À préciser", "mode.en_ligne": "En ligne", "mode.local": "Bird local", "mode.securise": "Mode sécurisé",
        "wh_run": "Par exécution : {c} Wh (fourchette {lo} à {hi} Wh)", "wh_month": "Par mois ({r} exécutions) : {c} Wh "
        "(fourchette {lo} à {hi} Wh)", "tokens": "Jetons par exécution : {i} en entrée, {o} en sortie ({k})",
        "measured": "mesurés sur l'évaluation", "estimated": "estimés depuis le déroulé", "credits": "Crédits de l'API "
        "Bird : {c} par exécution (tarif bêta)", "co2": "Émissions : {g} gCO₂e par mois ({i} g/kWh)",
        "source": "Source : mesures d'énergie de Bird ({s})", "pass": "Taux de réussite", "p95": "Latence p95",
        "whrun": "Wh par exécution", "cases": "Cas évalués", "col.name": "Nom", "col.type": "Type",
        "col.sens": "Sensibilité", "col.avail": "Disponible", "col.principle": "Principe", "col.finding": "Constat",
        "col.measure": "Mesure", "col.criterion": "Critère", "col.threshold": "Seuil", "col.status": "État",
        "met": "atteint", "unmet": "non atteint", "unknown": "à mesurer", "complexity": "Complexité {n}/5",
        "steps": "{n} étapes estimées", "days": "{n} jours estimés", "skills": "Compétences : {s}",
        "delay": "Délai", "budget": "Budget", "mode": "Façon d'utiliser Bird", "langs": "Langues",
        "integrations": "Intégrations", "personal": "Données personnelles", "legal_basis": "Base légale",
        "dpia": "AIPD probable", "minim": "Minimisation", "retention": "Durée de conservation", "yes": "oui",
        "no": "non", "kpi": "{n} : {a} → {c} {u} ({m})", "top_risks": "Risques principaux", "freq": "{f}",
        "unesco.none": "Principe non encore passé en revue",
    },
    "en": {
        "made": "Designed with Bird, a French model", "summary": "Summary", "verdict.ready": "Ready for a POC",
        "verdict.todo": "To make precise: {n} point(s)", "verdict.blocked": "Blocked: AI Act level prohibited",
        "score": "Readiness", "need": "Need", "users": "Users", "value": "Value and indicators",
        "data": "Data and documents", "constraints": "Constraints", "risks": "Risks", "effort": "Effort",
        "gonogo": "Go / no-go criteria", "unesco": "Ethics grid (UNESCO Recommendation)",
        "energy": "Estimated energy and cost", "questions": "Open questions", "results": "POC results",
        "problem": "Problem", "current": "Current situation", "trigger": "Trigger", "gains": "Expected gains",
        "ai_act": "AI Act", "gdpr": "GDPR", "others": "Other risks", "not_legal": "This note is not legal advice: the "
        "AI Act level and the GDPR points are to be validated by your referent.",
        "confirmed": "level checked by you", "unconfirmed": "level proposed by Bird, to check",
        "none": "To make precise", "mode.en_ligne": "Online", "mode.local": "Bird local", "mode.securise": "Secure mode",
        "wh_run": "Per run: {c} Wh (range {lo} to {hi} Wh)", "wh_month": "Per month ({r} runs): {c} Wh (range {lo} to "
        "{hi} Wh)", "tokens": "Tokens per run: {i} in, {o} out ({k})", "measured": "measured on the evaluation",
        "estimated": "estimated from the workflow", "credits": "Bird API credits: {c} per run (beta pricing)",
        "co2": "Emissions: {g} gCO₂e per month ({i} g/kWh)", "source": "Source: Bird's energy measures ({s})",
        "pass": "Pass rate", "p95": "p95 latency", "whrun": "Wh per run", "cases": "Cases evaluated",
        "col.name": "Name", "col.type": "Type", "col.sens": "Sensitivity", "col.avail": "Available",
        "col.principle": "Principle", "col.finding": "Finding", "col.measure": "Measure", "col.criterion": "Criterion",
        "col.threshold": "Threshold", "col.status": "Status", "met": "met", "unmet": "not met", "unknown": "to measure",
        "complexity": "Complexity {n}/5", "steps": "{n} estimated steps", "days": "{n} estimated days",
        "skills": "Skills: {s}", "delay": "Deadline", "budget": "Budget", "mode": "Way to use Bird",
        "langs": "Languages", "integrations": "Integrations", "personal": "Personal data", "legal_basis": "Legal basis",
        "dpia": "DPIA likely", "minim": "Minimisation", "retention": "Retention", "yes": "yes", "no": "no",
        "kpi": "{n}: {a} → {c} {u} ({m})", "top_risks": "Main risks", "freq": "{f}",
        "unesco.none": "Principle not reviewed yet",
    },
}  # fmt: skip
PRINCIPLE_LABELS = {
    "fr": {"proportionnalite": "Proportionnalité et innocuité", "surete": "Sûreté et sécurité",
           "vie_privee": "Vie privée et protection des données", "gouvernance": "Gouvernance multipartite",
           "responsabilite": "Responsabilité et redevabilité", "transparence": "Transparence et explicabilité",
           "controle_humain": "Contrôle et décision humains", "durabilite": "Durabilité",
           "sensibilisation": "Sensibilisation et éducation", "equite": "Équité et non-discrimination"},
    "en": {"proportionnalite": "Proportionality and do no harm", "surete": "Safety and security",
           "vie_privee": "Right to privacy and data protection", "gouvernance": "Multi-stakeholder governance",
           "responsabilite": "Responsibility and accountability", "transparence": "Transparency and explainability",
           "controle_humain": "Human oversight and determination", "durabilite": "Sustainability",
           "sensibilisation": "Awareness and literacy", "equite": "Fairness and non-discrimination"},
}  # fmt: skip
ENUM_LABELS = {
    "fr": {"quotidienne": "quotidienne", "hebdomadaire": "hebdomadaire", "mensuelle": "mensuelle",
           "ponctuelle": "ponctuelle", "document": "document", "tableur": "tableur", "base": "base de données",
           "web": "web", "connecteur": "connecteur", "publique": "publique", "interne": "interne",
           "confidentielle": "confidentielle", "personnelle": "personnelle", "sensible": "sensible (art. 9 RGPD)",
           "oui": "oui", "non": "non", "a_obtenir": "à obtenir", "interdit": "interdit (art. 5)",
           "haut": "haut risque", "transparence": "transparence (art. 50)", "minimal": "risque minimal",
           "consentement": "consentement", "contrat": "contrat", "obligation_legale": "obligation légale",
           "interet_vital": "intérêt vital", "mission_publique": "mission d'intérêt public",
           "interet_legitime": "intérêt légitime"},
    "en": {"quotidienne": "daily", "hebdomadaire": "weekly", "mensuelle": "monthly", "ponctuelle": "occasional",
           "document": "document", "tableur": "spreadsheet", "base": "database", "web": "web", "connecteur": "connector",
           "publique": "public", "interne": "internal", "confidentielle": "confidential", "personnelle": "personal",
           "sensible": "sensitive (GDPR art. 9)", "oui": "yes", "non": "no", "a_obtenir": "to obtain",
           "interdit": "prohibited (art. 5)", "haut": "high risk", "transparence": "transparency (art. 50)",
           "minimal": "minimal risk", "consentement": "consent", "contrat": "contract",
           "obligation_legale": "legal obligation", "interet_vital": "vital interest",
           "mission_publique": "public task", "interet_legitime": "legitimate interest"},
}  # fmt: skip


def _fmt(n, lang: str) -> str:
    if n is None:
        return "—"
    if isinstance(n, float) and not n.is_integer():
        s = f"{n:,.2f}".rstrip("0").rstrip(".")
    else:
        s = f"{int(n):,}"
    return s.replace(",", " ").replace(".", ",") if lang != "en" else s


def _cell(s) -> str:
    return str(s if s not in (None, "") else "—").replace("|", "/").replace("\n", " ")


def _table(head: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(_cell(h) for h in head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(_cell(x) for x in r) + " |" for r in rows]
    return out


def criterion_status(crit: dict, metrics: dict | None, flow: dict | None = None) -> str | None:
    """« met » / « unmet » for a criterion an evaluation's figures decide, None when they cannot (« autre », no
    figure yet). ``metrics``: ``evals.metrics`` output."""
    m = crit["mesure"]
    if m == "validation_humaine":
        steps = (flow or {}).get("steps") or []
        return "met" if any(s.get("check", {}).get("kind") == "human" for s in steps) else "unmet"
    if m == "autre" or crit.get("seuil") is None or not metrics or not metrics.get("cases"):
        return None
    value = {"pass_rate": metrics.get("pass_rate"), "latence_p95": metrics.get("latency_p95"),
             "wh_par_execution": (metrics.get("wh") or {}).get("mean")}.get(m)  # fmt: skip
    if value is None:
        return None
    seuil = float(crit["seuil"])
    ok = value >= seuil if crit["op"] == "gte" else value <= seuil if crit["op"] == "lte" else value == seuil
    return "met" if ok else "unmet"


def note_markdown(case: dict, lang: str = "fr", metrics: dict | None = None, flow: dict | None = None,
                  grid_intensity: float | None = None, date: str = "") -> str:
    """The note as the canvas's text format (``birds/canvas/dsl.py``), built from the validated cadrage only."""
    en = lang == "en"
    L, P, E = LABELS["en" if en else "fr"], PRINCIPLE_LABELS["en" if en else "fr"], ENUM_LABELS["en" if en else "fr"]
    c = with_forced(clean(case.get("cadrage") or {}), lang)
    s = score(c)
    name = case.get("name") or c["nom"] or ("Use case" if en else "Cas d'usage")
    lines = ["---", f"title: {name}", f"subtitle: {L['made']}{' · ' + date if date else ''}", "theme: corporate", "---"]
    # synthesis: verdict, score, three risks, go/no-go
    lines += [f"# {L['summary']}", f"**{L['verdict.' + s['verdict']['code']].format(n=s['verdict']['n'])}** · "
              f"{L['score']} {s['total']}/100", ""]
    gauge_names = {"besoin": L["need"], "valeur": L["value"], "donnees": L["data"], "risques": L["risks"],
                   "faisabilite": "Feasibility" if en else "Faisabilité"}  # fmt: skip
    lines += ["::: kpi"] + [f"{v}/100 | {gauge_names[k]}" for k, v in s["gauges"].items()] + [":::", ""]
    top = [*(f"{L['ai_act']} : {E.get(c['risques']['ai_act']['niveau'] or '', L['none'])}",),
           *(f"{P[x['principe']]} : {x['constat']}" for x in c["risques"]["ethique"] if x["constat"])][:3]
    if top:
        lines += [f"**{L['top_risks']}**", *(f"- {x}" for x in top), ""]
    if c["go_no_go"]:
        lines += [f"**{L['gonogo']}**", *(f"- {g['critere']}" for g in c["go_no_go"]), ""]
    b = c["besoin"]
    lines += [f"# {L['need']}", f"**{L['problem']}** : {b['probleme'] or L['none']}", "",
              f"**{L['current']}** : {b['situation_actuelle'] or L['none']}", "",
              f"**{L['trigger']}** : {b['declencheur'] or L['none']}", ""]
    lines += [f"# {L['users']}"]
    lines += [f"- {u['profil']}{' · ' + _fmt(u['nombre'], lang) if u['nombre'] else ''} · {E[u['frequence']]}"
              for u in c["utilisateurs"]] or [L["none"]]
    lines += ["", f"# {L['value']}"]
    if c["valeur"]["gains"]:
        lines += [f"**{L['gains']}**", *(f"- {g}" for g in c["valeur"]["gains"]), ""]
    if c["valeur"]["kpis"]:
        lines += _table(["KPI", "Actuel" if not en else "Current", "Cible" if not en else "Target", "Unité" if not en else "Unit",
                         "Mesure" if not en else "Measure"],
                        [[k["nom"], _fmt(k["actuel"], lang), _fmt(k["cible"], lang), k["unite"], k["mesure"]]
                         for k in c["valeur"]["kpis"]]) + [""]  # fmt: skip
    lines += [f"# {L['data']}"]
    if c["donnees"]:
        lines += _table([L["col.name"], L["col.type"], L["col.sens"], L["col.avail"], "Source"],
                        [[d["nom"], E[d["type"]], E[d["sensibilite"]], E[d["disponible"]], d["source"]] for d in c["donnees"]]) + [""]
    else:
        lines += [L["none"], ""]
    k = c["contraintes"]
    lines += [f"# {L['constraints']}", f"- {L['delay']} : {k['delai'] or L['none']}",
              f"- {L['budget']} : {k['budget'] or L['none']}",
              f"- {L['mode']} : {L['mode.' + k['mode']] if k['mode'] else L['none']}",
              f"- {L['langs']} : {', '.join(k['langues']) or L['none']}",
              f"- {L['integrations']} : {', '.join(k['integrations']) or L['none']}", ""]
    act, g = c["risques"]["ai_act"], c["risques"]["rgpd"]
    yn = {True: L["yes"], False: L["no"], None: L["none"]}
    lines += [f"# {L['risks']}", f"**{L['ai_act']}** : {E.get(act['niveau'] or '', L['none'])} — "
              f"{L['confirmed'] if act['confirme_par_vous'] else L['unconfirmed']}"]
    if act["motif"]:
        lines += ["", act["motif"]]
    lines += ["", f"**{L['gdpr']}**", f"- {L['personal']} : {yn[g['donnees_personnelles']]}",
              f"- {L['legal_basis']} : {E.get(g['base_legale'] or '', L['none'])}",
              f"- {L['dpia']} : {yn[g['aipd_probable']]}", f"- {L['minim']} : {g['minimisation'] or L['none']}",
              f"- {L['retention']} : {g['duree_conservation'] or L['none']}", ""]
    if c["risques"]["autres"]:
        lines += [f"**{L['others']}**", *(f"- {x}" for x in c["risques"]["autres"]), ""]
    lines += ["::: callout", L["not_legal"], ":::", ""]
    seen = {x["principe"]: x for x in c["risques"]["ethique"]}
    lines += [f"# {L['unesco']}"] + _table([L["col.principle"], L["col.finding"], L["col.measure"]],
                                           [[P[p], (seen[p]["constat"] if p in seen else L["unesco.none"]),
                                             seen[p]["mesure"] if p in seen else ""] for p in PRINCIPES]) + [""]  # fmt: skip
    e = c["effort"]
    eff = [L["complexity"].format(n=e["complexite"]) if e["complexite"] else "",
           L["steps"].format(n=e["etapes_estimees"]) if e["etapes_estimees"] else "",
           L["days"].format(n=_fmt(e["jours_estimes"], lang)) if e["jours_estimes"] is not None else "",
           L["skills"].format(s=", ".join(e["competences"])) if e["competences"] else ""]
    lines += [f"# {L['effort']}", *(f"- {x}" for x in eff if x)] if any(eff) else [f"# {L['effort']}", L["none"]]
    lines += [""]
    if c["go_no_go"]:
        status = {"met": L["met"], "unmet": L["unmet"], None: L["unknown"]}
        lines += [f"# {L['gonogo']}"] + _table(
            [L["col.criterion"], L["col.threshold"], L["col.status"]],
            [[g2["critere"], (("≥ " if g2["op"] == "gte" else "≤ " if g2["op"] == "lte" else "= ") + _fmt(g2["seuil"], lang)
                              + (" " + g2["unite"] if g2["unite"] else "")) if g2["seuil"] is not None else "—",
              status[criterion_status(g2, metrics, flow)]] for g2 in c["go_no_go"]]) + [""]  # fmt: skip
    en_ = energy(c, flow, (metrics or {}).get("tokens_per_run"), grid_intensity)
    w = en_["wh_per_run"]
    lines += [f"# {L['energy']}", "- " + L["wh_run"].format(c=_fmt(w["central"], lang), lo=_fmt(w["low"], lang), hi=_fmt(w["high"], lang))]
    if en_.get("wh_per_month"):
        wm = en_["wh_per_month"]
        lines += ["- " + L["wh_month"].format(r=_fmt(en_["runs_per_month"], lang), c=_fmt(wm["central"], lang),
                                              lo=_fmt(wm["low"], lang), hi=_fmt(wm["high"], lang))]  # fmt: skip
    lines += ["- " + L["tokens"].format(i=_fmt(en_["tokens_in"], lang), o=_fmt(en_["tokens_out"], lang), k=L[en_["tokens_kind"]]),
              "- " + L["credits"].format(c=_fmt(en_["credits_per_run"], lang))]
    if en_.get("co2_g_per_month") is not None:
        lines += ["- " + L["co2"].format(g=_fmt(en_["co2_g_per_month"], lang), i=_fmt(en_["grid_intensity"], lang))]
    lines += ["", L["source"].format(s=ENERGY_SOURCE), ""]
    if c["questions"]:
        lines += [f"# {L['questions']}", *(f"- {q['question']}" for q in c["questions"]), ""]
    if metrics and metrics.get("cases"):
        lines += [f"# {L['results']}", "::: kpi",
                  f"{_fmt(metrics.get('pass_rate'), lang)} % | {L['pass']}",
                  f"{_fmt(metrics.get('latency_p95'), lang)} s | {L['p95']}",
                  f"{_fmt((metrics.get('wh') or {}).get('mean'), lang)} Wh | {L['whrun']}",
                  f"{metrics['cases']} | {L['cases']}", ":::", ""]  # fmt: skip
    return "\n".join(lines)


def note_doc(case: dict, lang: str = "fr", metrics: dict | None = None, flow: dict | None = None,
             grid_intensity: float | None = None, date: str = "") -> dict:
    """The note as a validated canvas document (kind « doc »): Word export by ``birds/canvas/export.py``."""
    from birds.canvas import dsl

    text = note_markdown(case, lang, metrics, flow, grid_intensity, date)
    doc = dsl.parse(text, kind="doc", lang="en" if lang == "en" else "fr")
    return dsl.validate(doc)
