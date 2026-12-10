"""Office files for the retrain (docs/RETRAIN_V3.md): the requests Bird answers by making a spreadsheet, a chart, a
deck, a document or an e-mail draft, in the production tool-call format.

Two teacher calls per example (gpt-oss-120b or Mistral-Small-3.2, both Apache-2.0, OVHcloud AI Endpoints):

1. the request a person at work would send, asking for the file and giving its material in the message (the table to
   clean, the figures to chart, the notes of the meeting, the points of the deck);
2. the arguments of the product tool (``make_sheet``, ``make_chart``, ``make_slides``, ``make_document``,
   ``draft_email``) as one JSON object.

The record is what ``scripts/build_tools_mix.py`` writes for a native call: Bird's system prompt, the product tools,
the request, and the assistant's call (the label). An example is kept only when the arguments pass the harness's own
validation (``birds.harness.guard.validate_args``: repaired, then checked against the tool's schema), the shape is
usable (slides with bullets, sections with text, rows as wide as the columns), the text is in the language of the
request, free of the words the brand rules ban, and **every figure of the file is in the request** (an e-mail
address too). Requests that are bench phrases are dropped.

    OVH_AI_ENDPOINTS_TOKEN=… .venv/bin/python scripts/office_v3.py --n 400 --seed 1 [--model Mistral-Small-3.2-24B-Instruct-2506]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

OUT = ROOT / "docs" / "data" / "retrain_v3"
SOURCE, LICENSE = "bird_office_v3", "apache-2.0"

# (key, tool, weight, what the person asks, what the message must contain)
TASKS = [
    ("sheet_clean", "make_sheet", 3, "un tableur propre à partir d'une liste en désordre (doublons, casse, espaces, formats mélangés)",
     "la liste brute, 6 à 12 lignes, collée dans le message"),
    ("sheet_build", "make_sheet", 3, "un tableur (fichier Excel) à partir d'informations données en vrac (suivi de commandes, planning, budget, inventaire, liste de contacts)",
     "les informations, 5 à 10 éléments avec leurs valeurs, écrites en phrases ou en lignes"),
    ("chart", "make_chart", 3, "un graphique à partir de chiffres (évolution mensuelle, répartition, classement, comparaison)",
     "les chiffres, 4 à 10 valeurs avec leurs libellés, et ce que le graphique doit montrer"),
    ("slides_outline", "make_slides", 3, "une présentation PowerPoint (diapositives) sur un sujet de travail",
     "le sujet, le public, le nombre de diapositives souhaité (5 à 8) et les points à faire passer"),
    ("slides_notes", "make_slides", 2, "des diapositives à partir de notes ou d'un texte fourni",
     "les notes ou le texte, 120 à 220 mots, collés dans le message"),
    ("doc_report", "make_document", 2, "un document Word : rapport court ou note de synthèse",
     "les faits et constats à reprendre, en vrac, 8 à 14 lignes"),
    ("doc_minutes", "make_document", 2, "un compte rendu de réunion en document Word",
     "les notes brutes de la réunion, style télégraphique, 8 à 14 lignes, avec les présents"),
    ("doc_procedure", "make_document", 2, "une procédure interne en document Word",
     "les étapes décrites en vrac par la personne"),
    ("email", "draft_email", 3, "un brouillon d'e-mail prêt à envoyer (relance, réponse à une réclamation, convocation, refus, demande de devis)",
     "le contexte, l'adresse e-mail du destinataire et ce qu'il faut dire"),
]  # fmt: skip
ASK = ("Écris {language} le message qu'un(e) {role} dans {sector} enverrait à son assistant de travail pour obtenir "
       "{what}. Le message demande clairement le fichier (ou le brouillon) et contient {needs} ; les noms, chiffres et "
       "dates sont inventés mais cohérents. Il se suffit à lui-même, sans fichier joint ni lien. Ton naturel, comme on "
       "écrit au travail. Écris seulement ce message.")  # fmt: skip
ARGS = ("Tu prépares l'appel de l'outil `{tool}` d'un assistant de travail pour répondre à la demande ci-dessous. "
        "Réponds par UN objet JSON : les arguments de l'outil, conformes à ce schéma, sans texte autour ni bloc de code.\n"
        "Schéma : {schema}\n"
        "Règles : tout le texte est {language} ; n'invente AUCUN chiffre, date, nom ou adresse qui ne figure pas dans la "
        "demande ; reprends les valeurs telles qu'écrites (nombres en nombres) ; {shape}")  # fmt: skip
SHAPE = {
    "make_sheet": "un titre court, des colonnes nommées, une ligne par élément, chaque ligne aussi large que les colonnes ; "
                  "pour un nettoyage : sans doublon, casse et formats harmonisés.",
    "make_chart": "choisis le type qui convient (line pour une évolution, bar ou hbar pour comparer ou classer, pie ou donut "
                  "pour une répartition) ; première colonne = libellé ; l'unité dans `unit` si elle est donnée.",
    "make_slides": "une diapositive par idée, un titre court, 2 à 5 puces courtes et rédigées par diapositive, pas de "
                   "diapositive vide ; le nombre de diapositives demandé.",
    "make_document": "un titre, 3 à 6 sections avec un intitulé clair et un texte rédigé en phrases (pas de notes "
                     "recopiées, pas de Markdown) ; pour un compte rendu : présents, décisions, actions avec responsable.",
    "draft_email": "`to` = la ou les adresses données dans la demande ; un objet clair ; un corps en texte simple, prêt à "
                   "envoyer, avec formule d'appel et de politesse ; `tone` seulement s'il est demandé.",
}  # fmt: skip
_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def tools_block() -> list[dict]:
    import build_tools_mix as T

    return T.BIRD_TOOLS + [t for t in T.EXTRA_TOOLS if t["function"]["name"] in T.NATIVE | {"make_chart"}]


def texts(args) -> str:
    """Every string and number of the arguments, as one text (the figures and the language are read from it)."""
    if isinstance(args, dict):
        return "\n".join(texts(v) for v in args.values())
    if isinstance(args, list):
        return "\n".join(texts(v) for v in args)
    return "" if args is None or isinstance(args, bool) else str(args)


def parse(raw: str):
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    a, b = raw.find("{"), raw.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        got = json.loads(raw[a: b + 1])
    except ValueError:
        return None
    return got if isinstance(got, dict) else None


def check(request: str, tool: str, args: dict, lang: str) -> tuple[dict | None, str]:
    """(the arguments as the harness accepts them, '') or (None, why the example is refused)."""
    import corporate_v3 as C
    import personal_v3 as P

    from birds.harness import guard as G
    from birds.harness.agent import detect_lang

    fixed, err = G.validate_args(tool, args, {tool})
    if err:
        return None, "schema"
    body = texts(fixed)
    if P._BANNED.search(body):
        return None, "banned words"
    if re.search(r"(?m)^#{1,6} |\*\*", body):
        return None, "markdown"
    if tool == "make_slides":
        s = fixed["slides"]
        if not 3 <= len(s) <= 12 or any(not 2 <= len(x["bullets"]) <= 6 or not x["title"].strip() for x in s):
            return None, "shape"
        if any(len(b.split()) > 34 or not b.strip() for x in s for b in x["bullets"]):
            return None, "shape"
    elif tool == "make_document":
        s = fixed["sections"]
        if not 2 <= len(s) <= 8 or any(len(x["content"].split()) < 12 or not x["heading"].strip() for x in s):
            return None, "shape"
    elif tool in ("make_sheet", "make_chart"):
        cols, rows = fixed["columns"], fixed["rows"]
        if len(cols) < 2 or not 2 <= len(rows) <= 40 or any(len(r) != len(cols) for r in rows):
            return None, "shape"
        if tool == "make_sheet" and len({json.dumps(r, ensure_ascii=False).lower() for r in rows}) != len(rows):
            return None, "duplicate rows"
        if tool == "make_chart" and any(not isinstance(v, (int, float)) for r in rows for v in r[1:] if v is not None):
            return None, "shape"
    elif tool == "draft_email":
        known = {m.lower() for m in _MAIL.findall(request)}
        if not fixed["to"] or any(t.lower() not in known for t in fixed["to"]):
            return None, "address not in the request"
        if not 25 <= len(fixed["body"].split()) <= 400 or not fixed["subject"].strip():
            return None, "shape"
    words = [w for w in re.findall(r"[^\W\d_]{3,}", body)]
    if len(words) >= 12 and detect_lang(" ".join(words[:120])) != lang:
        return None, "language"
    if C.figures(body) - C.figures(request):
        return None, "figure not in the request"
    return fixed, ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--model", default="gpt-oss-120b", help="gpt-oss-120b or Mistral-Small-3.2-24B-Instruct-2506")
    ap.add_argument("--max-eur", type=float, default=1.0)
    ap.add_argument("--spent-eur", type=float, default=0.0)
    ap.add_argument("--cap-eur", type=float, default=10.0, help="the budget of this family")
    ap.add_argument("--office-first", action="store_true", help="accepted for the loop script; the weights already do it")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    import corporate_v3 as C
    import personal_v3 as P
    import retrain_v3_data as V

    from birds.harness import guard as G
    from birds.harness import router as R
    from birds.harness.agent import detect_lang
    from birds.sources.identity import DEFAULT_SYSTEM

    TP = P._teacher()
    limit = min(a.max_eur, a.cap_eur - a.spent_eur)
    banned = V._bench_folds()
    tools = tools_block()
    rng = random.Random(a.seed)
    order = [t for t in TASKS for _ in range(t[2])]
    rng.shuffle(order)
    jobs = [{"i": i, "task": order[i % len(order)], "lang": "fr" if rng.random() < 0.75 else "en",
             "sector": rng.choice(C.SECTORS), "role": rng.choice(C.ROLES), "seed": a.seed * 1000003 + i} for i in range(a.n)]  # fmt: skip
    usage: dict = {}

    def work(j):
        if TP.euros(usage) >= limit:
            return j, None, "budget"
        key, tool, _w, what, needs = j["task"]
        language = "en français" if j["lang"] == "fr" else "en anglais"
        ask = C.patient(TP, a.model, [{"role": "user", "content": ASK.format(language=language, role=j["role"], sector=j["sector"],
                                                                              what=what, needs=needs)}], j["seed"], usage, 900)  # fmt: skip
        if not 60 <= len(ask) <= 2600 or re.search(r"\[(?:Pr[ée]nom|Nom|Votre|Your|Name|First|Date|Signature|Ville|City)[^\]]{0,40}\]", ask, re.I):
            return j, None, "no request"
        if detect_lang(ask[:300]) != j["lang"]:
            return j, None, "request language"
        if R.fold(ask) in banned:
            return j, None, "bench phrase"
        system = ARGS.format(tool=tool, schema=json.dumps(G.SCHEMAS[tool], ensure_ascii=False), language=language, shape=SHAPE[tool])
        raw = C.patient(TP, a.model, [{"role": "system", "content": system}, {"role": "user", "content": ask}], j["seed"], usage, 2600)
        args = parse(raw)
        if args is None:
            return j, None, "no json"
        fixed, why = check(ask, tool, args, j["lang"])
        if why:
            return j, None, why
        msgs = [{"role": "system", "content": DEFAULT_SYSTEM[j["lang"]]}, {"role": "user", "content": ask},
                {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": tool, "arguments": fixed}}]}]  # fmt: skip
        h = hashlib.blake2b(ask.encode(), digest_size=6).hexdigest()
        return j, {"id": f"ov3-{key}-{h}", "source": SOURCE, "license": LICENSE, "lang": j["lang"], "task": "office_" + key,
                   "thinking": False, "tools": tools, "messages": msgs, "template": f"ov3_{key}_{j['lang']}"}, ""  # fmt: skip

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stats = {"stage": "office", "model": a.model, "asked": len(jobs), "kept": 0, "rejected": {}, "by_task": {}}
    with ThreadPoolExecutor(a.workers) as pool, (out / "office.jsonl").open("a", encoding="utf-8") as f:
        for j, rec, why in pool.map(work, jobs):
            if rec is None:
                stats["rejected"][why] = stats["rejected"].get(why, 0) + 1
                continue
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            stats["kept"] += 1
            stats["by_task"][j["task"][0]] = stats["by_task"].get(j["task"][0], 0) + 1
    stats.update(usage=usage, euros=round(TP.euros(usage), 4))
    P._stats(out / "office_stats.json", stats)
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
