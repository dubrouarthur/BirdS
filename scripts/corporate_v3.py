"""Corporate tasks for the retrain (docs/RETRAIN_V3.md): everyday business writing and analysis, answered in the chat.

Two teacher calls per example (gpt-oss-120b, Apache-2.0, OVHcloud AI Endpoints):

1. the request a person at work would send, with everything the task needs inside the message (the raw notes of a
   meeting, the figures of a table, the text to rephrase or translate): the teacher is given a task, a sector and a role;
2. Bird's answer to that request, in the production system format (persona + date line).

An answer is kept only when it is in the language asked, of a sensible length, free of the words the brand rules ban
and of Markdown titles, and when **every figure it states is in the request** (no invented number: a date, an amount,
a percentage the message does not give refuses the example). Requests that are bench phrases are dropped.

Not covered here: the tasks the product answers by opening a document, slides or a drawing. Those go through the
tool-call generators (scripts/build_tools_mix.py), so a plain-text example would teach the model to stop using them.

    OVH_AI_ENDPOINTS_TOKEN=… .venv/bin/python scripts/corporate_v3.py --n 500 --seed 1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

OUT = ROOT / "docs" / "data" / "retrain_v3"
SOURCE, LICENSE, MODEL = "bird_corporate_v3", "apache-2.0", "gpt-oss-120b"

# (key, what the person asks, what the message must contain, strict figures?)
TASKS = [
    ("mail_relance", "un e-mail de relance à un client qui n'a pas répondu à un devis", "le contexte en deux ou trois phrases", True),
    ("mail_reclamation", "une réponse à la réclamation d'un client", "la réclamation reçue, collée dans le message", True),
    ("mail_convocation", "une convocation à une réunion ou à un entretien", "la date, l'heure, le lieu et l'objet", True),
    ("mail_refus", "un refus poli (candidature, proposition commerciale, demande de remise)", "ce qui est refusé et pourquoi", True),
    ("mail_devis", "une demande de devis à un fournisseur", "le besoin, les quantités et l'échéance", True),
    ("compte_rendu", "un compte rendu de réunion à partir de notes brutes", "les notes brutes, en style télégraphique, 8 à 14 lignes", True),
    ("synthese", "une note de synthèse d'un texte", "le texte à synthétiser, 150 à 250 mots", True),
    ("retroplanning", "un plan de projet avec rétroplanning", "l'objectif, la date de fin et les contraintes", True),
    ("fiche_poste", "une fiche de poste", "l'intitulé, l'équipe et les missions principales en vrac", True),
    ("entretien_annuel", "une trame d'entretien annuel ou une synthèse d'entretien", "le poste et les faits marquants de l'année", True),
    ("onboarding", "un parcours d'intégration pour un nouvel arrivant", "le poste, l'équipe et la durée", True),
    ("procedure", "une procédure interne pas à pas", "le processus décrit en vrac par la personne", True),
    ("analyse_tableau", "l'analyse d'un tableau de chiffres", "le tableau, 4 à 8 lignes de chiffres, écrit dans le message", True),
    ("argumentaire", "un argumentaire commercial", "le produit, la cible et trois atouts", True),
    ("appel_offres", "la structure d'une réponse à un appel d'offres", "l'objet du marché et les critères de notation", True),
    ("politique_rh", "une trame de politique interne (télétravail, congés, notes de frais) générale, sans avis juridique tranché, qui renvoie au droit applicable", "la taille de l'entreprise et les règles souhaitées", True),
    ("plan_diapos", "le plan d'une présentation (titres et messages clés, sans créer de fichier)", "le sujet, le public et la durée", True),
    ("ton_formel", "la reformulation d'un texte dans un ton plus formel", "le texte à reformuler, 60 à 120 mots", True),
    ("ton_direct", "la reformulation d'un texte dans un ton plus direct et plus court", "le texte à reformuler, 80 à 140 mots", True),
    ("formule_tableur", "la formule Excel ou LibreOffice qui répond à un besoin précis (RECHERCHEX, SOMME.SI.ENS, INDEX/EQUIV, dates, texte), avec une explication courte", "la disposition des colonnes (A, B, C…) et ce qu'il faut obtenir", False),
    ("tcd", "la marche à suivre pour construire un tableau croisé dynamique et ce qu'il montrera", "les colonnes du tableau source et la question à laquelle répondre", False),
    ("synthese_tableau", "une synthèse de type tableau croisé (totaux et moyennes par catégorie) calculée à partir d'un tableau", "le tableau, 6 à 10 lignes avec une colonne de catégorie et une colonne de montants, écrit dans le message", True),
    ("nettoyage_tableau", "la méthode pour nettoyer une liste (doublons, formats de dates, espaces, casse) dans un tableur", "un extrait de la liste, 6 à 10 lignes avec des défauts visibles", False),
    ("traduction", "la traduction d'un texte professionnel vers l'autre langue (français ↔ anglais)", "le texte à traduire, 80 à 150 mots", True),
]  # fmt: skip
SECTORS = ["le bâtiment", "la santé", "l'industrie agroalimentaire", "le commerce de détail", "le logiciel", "la logistique",
           "une collectivité locale", "une association", "le conseil", "l'hôtellerie-restauration", "l'énergie", "la banque",
           "l'enseignement", "le transport", "l'immobilier", "une PME industrielle", "le tourisme", "l'agriculture"]  # fmt: skip
ROLES = ["responsable RH", "chef de projet", "assistante de direction", "commercial", "gérant", "responsable qualité",
         "comptable", "responsable achats", "directrice de site", "chargé de communication", "responsable logistique"]  # fmt: skip
ASK = ("Écris {language} le message qu'un(e) {role} dans {sector} enverrait à un assistant de travail pour obtenir "
       "{what}. Le message contient {needs} ; les noms, chiffres et dates sont inventés mais cohérents. Il se suffit à "
       "lui-même, sans fichier joint ni lien. Ton naturel, comme on écrit au travail. Écris seulement ce message.")  # fmt: skip
ANSWER = ("Tu écris la réponse de Bird, un assistant de travail sobre, franc et pragmatique : il va droit au but et livre "
          "directement ce qui est demandé, prêt à l'emploi, dans la langue de la demande (sauf pour une traduction). "
          "Règles absolues : n'invente AUCUN chiffre, date, nom ou fait qui ne figure pas dans la demande (laisse un champ "
          "entre crochets, par exemple [date], quand une information manque) ; pas de titre Markdown (#), du gras si utile ; "
          "pas d'excuses ; ne parle ni de toi ni d'intelligence artificielle ; pour une question de droit, reste général et "
          "renvoie au droit applicable ou à un professionnel. Écris seulement la réponse.")  # fmt: skip

_NUM = re.compile(r"\d+(?:[.,]\d+)?")


COMPUTED = {"analyse_tableau", "synthese_tableau"}
FREE_FIGURES = {"formule_tableur", "tcd", "nettoyage_tableau"}


def derivable(x: str, given: set[str]) -> bool:
    """A figure of the answer that the request's figures explain: a sum or a mean of some of them (up to 6 terms), a
    difference, a ratio or a rate of two of them. Checked to the precision the answer shows."""
    import itertools

    try:
        want = float(x)
    except ValueError:
        return False
    nums = sorted({float(g) for g in given if g.replace(".", "", 1).isdigit()})[:40]
    digits = len(x.split(".")[1]) if "." in x else 0

    def hit(v: float) -> bool:
        return abs(round(v, digits) - want) <= 10 ** -digits / 2 + 1e-9 or abs(v - want) <= 0.5 * 10 ** -digits

    for a, b in itertools.permutations(nums, 2):
        if hit(a - b) or (b and (hit(a / b) or hit(a / b * 100) or hit((a - b) / b * 100) or hit((b - a) / b * 100))):
            return True
    for k in range(2, 7):
        if len(nums) > 22 and k > 3:
            break
        for c in itertools.combinations(nums, k):
            t = sum(c)
            if hit(t) or hit(t / k):
                return True
    total = sum(nums)
    if total and any(hit(a / total * 100) for a in nums):  # a share of the whole
        return True
    return hit(total) or (bool(nums) and hit(total / len(nums)))


def patient(TP, model: str, messages: list[dict], seed: int, usage: dict, max_tokens: int) -> str:
    """One teacher call that waits out a rate limit (the helper gives up after seconds): three more tries, spaced."""
    import time

    for wait in (0, 10, 30, 60):
        time.sleep(wait)
        got = TP.call(model, messages, seed, usage, max_tokens).strip()
        if got:
            return got
    return ""


def figures(text: str) -> set[str]:
    """The figures of a text, normalised (« 1 250,5 » → 1250.5), without the list numbers and the small counts."""
    flat = re.sub(r"(?<=\d)[  ](?=\d{3}\b)", "", text)
    flat = re.sub(r"(?m)^\s*\d+[.)]\s", "", flat)
    out = set()
    for m in _NUM.findall(flat):
        v = m.replace(",", ".").rstrip("0").rstrip(".") if "." in m.replace(",", ".") else m
        if v.isdigit() and int(v) <= 12:
            continue
        out.add(v)
    return out


def check(request: str, answer: str, lang: str, task: str) -> str:
    import personal_v3 as P

    from birds.harness.agent import detect_lang

    words = len(re.findall(r"\w+", answer))
    if not 30 <= words <= 700:
        return "length"
    if P._BANNED.search(answer):
        return "banned words"
    if re.search(r"(?m)^#{1,6} ", answer):
        return "markdown title"
    want = lang if task != "traduction" else ("en" if lang == "fr" else "fr")
    if detect_lang(answer[:400]) != want:
        return "language"
    extra = figures(answer) - figures(request)
    if task in COMPUTED:  # a total, a gap, a mean or a rate computed from the table is allowed when it can be re-derived
        extra = {x for x in extra if not derivable(x, figures(request))}
    elif task in FREE_FIGURES:  # a formula or a method: cell references and positions, no data to invent
        extra = set()
    if extra:
        return "figure not in the request"
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--model", default=MODEL, help="gpt-oss-120b or Mistral-Small-3.2-24B-Instruct-2506 (both Apache-2.0)")
    ap.add_argument("--office-first", action="store_true", help="twice the spreadsheet and e-mail tasks")
    ap.add_argument("--max-eur", type=float, default=1.0)
    ap.add_argument("--spent-eur", type=float, default=0.0)
    ap.add_argument("--cap-eur", type=float, default=3.0, help="the budget of this family")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    import personal_v3 as P
    import retrain_v3_data as V

    from birds.harness import router as R
    from birds.harness.agent import detect_lang

    TP = P._teacher()
    limit = min(a.max_eur, a.cap_eur - a.spent_eur)
    banned = V._bench_folds()
    rng = random.Random(a.seed)
    jobs = []
    order = TASKS + ([t for t in TASKS if t[0].startswith("mail_") or t[0] in COMPUTED | FREE_FIGURES] if a.office_first else [])
    for i in range(a.n):
        task = order[i % len(order)]
        jobs.append({"i": i, "task": task, "lang": "fr" if rng.random() < 0.75 else "en", "sector": rng.choice(SECTORS),
                     "role": rng.choice(ROLES), "seed": a.seed * 1000003 + i,
                     "now": datetime(2026, rng.randint(1, 12), rng.randint(1, 28), 10, 0)})  # fmt: skip
    usage: dict = {}

    def work(j):
        if TP.euros(usage) >= limit:
            return j, None, "budget"
        key, what, needs, _strict = j["task"]
        language = "en français" if j["lang"] == "fr" else "en anglais"
        ask = patient(TP, a.model, [{"role": "user", "content": ASK.format(language=language, role=j["role"], sector=j["sector"],
                                                                      what=what, needs=needs)}], j["seed"], usage, 900)  # fmt: skip
        if not 60 <= len(ask) <= 2600 or re.search(r"\[(?:Pr[ée]nom|Nom|Votre|Your|Name|First|Date|Signature|Ville|City)[^\]]{0,40}\]", ask, re.I):
            return j, None, "no request"
        if detect_lang(ask[:300]) != j["lang"]:
            return j, None, "request language"
        if R.fold(ask) in banned:
            return j, None, "bench phrase"
        got = patient(TP, a.model, [{"role": "system", "content": ANSWER}, {"role": "user", "content": ask}], j["seed"], usage, 1800)
        if not got:
            return j, None, "no answer"
        why = check(ask, got, j["lang"], key)
        if why:
            return j, None, why
        msgs = [{"role": "system", "content": P.system_message(None, j["lang"], j["now"])},
                {"role": "user", "content": ask}, {"role": "assistant", "content": got}]  # fmt: skip
        h = hashlib.blake2b(ask.encode(), digest_size=6).hexdigest()
        return j, {"id": f"cv3-{key}-{h}", "source": SOURCE, "license": LICENSE, "lang": j["lang"], "task": "corporate_" + key,
                   "thinking": False, "tools": [], "messages": msgs, "template": f"cv3_{key}_{j['lang']}"}, ""  # fmt: skip

    out = Path(a.out)
    stats = {"stage": "corporate", "model": a.model, "asked": len(jobs), "kept": 0, "rejected": {}, "by_task": {}}
    with ThreadPoolExecutor(a.workers) as pool, (out / "corporate.jsonl").open("a", encoding="utf-8") as f:
        for j, rec, why in pool.map(work, jobs):
            if rec is None:
                stats["rejected"][why] = stats["rejected"].get(why, 0) + 1
                continue
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            stats["kept"] += 1
            stats["by_task"][j["task"][0]] = stats["by_task"].get(j["task"][0], 0) + 1
    stats.update(usage=usage, euros=round(TP.euros(usage), 4))
    P._stats(out / "corporate_stats.json", stats)
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
