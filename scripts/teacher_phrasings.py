"""Indirect phrasings for the router families of docs/TRAINING_V2.md § 9, written by an Apache-2.0 teacher on
OVHcloud AI Endpoints (gpt-oss-120b, Mistral-Small-3.2; never another model) and kept only when Bird's own checks
accept them.

The teacher writes what a person would type (the need said sideways, the module's own word absent) and the
arguments it reads; this script keeps a line only if

- the arguments are valid for the catalogue and grounded in the words (``build_tools_mix.check``: schema, grounding,
  the harness's veto), so a label the harness would refuse is never taught;
- the phrase is in the language asked, is not a phrase of a bench (``retrain_v3_data._bench_folds``) and is new.

Every call's ``usage`` is added up and priced (PRICES, euros per million tokens); the run stops before ``--max-eur``.
The key is read from ``OVH_AI_ENDPOINTS_TOKEN`` and never printed or stored.

    OVH_AI_ENDPOINTS_TOKEN=… .venv/bin/python scripts/teacher_phrasings.py --per-family 120 --max-eur 5

Output: docs/data/retrain_v3/phrasings.jsonl (read by scripts/retrain_v3_data.py) and phrasings_stats.json
(generated, kept, rejected by reason, tokens and euros per model).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

ENDPOINT = os.environ.get("OVH_AI_ENDPOINT", "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1")
PRICES = {"gpt-oss-120b": (0.08, 0.40), "Mistral-Small-3.2-24B-Instruct-2506": (0.09, 0.28)}  # €/M tokens in, out
OUT = ROOT / "docs" / "data" / "retrain_v3"

# family: (tool, what to write, the JSON line's fields, three examples that are NOT bench phrases)
SPECS = {
    "recipe": ("find_recipe",
               "une personne veut cuisiner un plat précis et le dit SANS le mot « recette » (ni « recipe ») : elle "
               "décrit sa situation (des invités, une envie, un plat jamais fait) et nomme le plat. Plats variés, "
               "régionaux ou du monde. Elle demande toujours comment préparer ce plat (jamais un conseil annexe : "
               "vin, décoration, origine du plat).",
               '{"text": "...", "query": "le nom du plat, mot pour mot comme dans le texte"}',
               ['{"text": "ma belle-mère vient dimanche, je tente une blanquette de veau, par où je commence ?", "query": "blanquette de veau"}',
                '{"text": "comment on fait un vrai houmous maison ?", "query": "houmous"}',
                '{"text": "how do I cook a proper risotto?", "query": "risotto"}']),
    "demarche": ("find_demarche",
                 "une personne raconte une situation de vie en France (naissance, décès, déménagement, emploi, "
                 "logement, papiers, voiture, impôts, famille) et demande quoi faire, à quoi elle a droit ou où "
                 "s'adresser, SANS le mot « démarche » ni le nom exact du formulaire.",
                 '{"text": "...", "query": "2 à 5 mots du texte, recopiés tels quels, qui disent le besoin"}',
                 ['{"text": "mon mari est muté à Nantes, on doit changer la carte grise de la voiture ?", "query": "changer la carte grise"}',
                  '{"text": "je viens de perdre mon emploi, j\'ai droit à quoi ?", "query": "perdre mon emploi droit"}',
                  '{"text": "my wallet was stolen with my residence permit, what should I do?", "query": "stolen residence permit"}']),
    "energy": ("energy_now",
               "une personne a un usage électrique lourd à lancer (lessive, four, recharge de voiture, calcul, "
               "entraînement de modèle, chauffe-eau) et demande QUAND le faire pour que l'électricité du réseau "
               "français soit la plus propre, ou si c'est le bon moment maintenant. Elle parle du réseau, du "
               "courant, du carbone ou du CO2, sans forcément dire « électricité verte ».",
               '{"text": "...", "when": "next | today | tonight | tomorrow (maintenant = next)"}',
               ['{"text": "je dois recharger la voiture, le réseau est moins carboné cette nuit ou demain matin ?", "when": "tonight"}',
                '{"text": "le courant est plutôt propre là, je peux lancer le four ?", "when": "next"}',
                '{"text": "when is the grid cleanest tomorrow to run my dryer?", "when": "tomorrow"}']),
    "places": ("find_places",
               "une personne dit un besoin nu, sans ville ni adresse : quelque chose à manger ou un commerce, un "
               "service, un professionnel à trouver près d'elle (« il me faut… », « envie de… », « je cherche… »).",
               '{"text": "...", "query": "le mot du texte qui nomme ce qu\'elle cherche"}',
               ['{"text": "j\'ai crevé, il me faut un garage vite", "query": "garage"}',
                '{"text": "une envie de falafel, là", "query": "falafel"}',
                '{"text": "need a pharmacy asap", "query": "pharmacy"}']),
    "fuel": ("fuel_prices",
             "une personne veut faire le plein dans une commune française nommée et cherche le prix ou la station "
             "la moins chère, dit de façon détournée (réservoir vide, trajet, budget).",
             '{"text": "...", "place": "la commune du texte", "fuel": "gazole | e10 | sp95 | sp98 | e85 | gplc ou absent"}',
             ['{"text": "on descend à Valence demain, où mettre du gazole sans se ruiner ?", "place": "Valence", "fuel": "gazole"}',
              '{"text": "le SP98 est à combien à Dijon ces jours-ci ?", "place": "Dijon", "fuel": "sp98"}',
              '{"text": "where can I fill up cheaply in Tours?", "place": "Tours"}']),
    "school": ("find_school",
               "un parent s'installe ou vit dans une commune française nommée et demande quels établissements "
               "scolaires s'y trouvent (maternelles, écoles élémentaires, collèges, lycées), dit comme dans la vie "
               "(déménagement, rentrée, enfant qui change de niveau). Jamais de classement ni de carte scolaire.",
               '{"text": "...", "place": "la commune du texte", "kind": "maternelle | elementaire | college | lycee"}',
               ['{"text": "on arrive à Angers en août, il y a quels collèges là-bas ?", "place": "Angers", "kind": "college"}',
                '{"text": "mon fils passe au lycée, il y en a combien à Pau ?", "place": "Pau", "kind": "lycee"}',
                '{"text": "which nursery schools are there in Annecy?", "place": "Annecy", "kind": "maternelle"}']),
}  # fmt: skip
SYSTEM = ("Tu écris des messages d'utilisateurs pour évaluer un assistant. Tu réponds uniquement par des lignes JSON, "
          "une par message, sans texte autour, sans numérotation, sans bloc de code.")  # fmt: skip
ANGLES = ["très court, style SMS, sans majuscule", "poli et détaillé", "pressé, familier", "avec une faute de frappe",
          "en une question simple", "en racontant d'abord la situation", "à l'oral, comme dicté", "direct, sans formule"]  # fmt: skip

_lock = threading.Lock()


def prompt(family: str, lang: str, n: int, rng) -> list[dict]:
    _tool, what, shape, examples = SPECS[family]
    language = "en français" if lang == "fr" else "en anglais (la personne vit en France)"
    user = (f"Écris {n} messages différents {language}. Situation : {what}\n"
            f"Style de cette série : {rng.choice(ANGLES)}. Varie les débuts de phrase, les situations et les mots.\n"
            f"Chaque ligne a cette forme : {shape}\nExemples de forme (n'en reprends aucun) :\n" + "\n".join(examples))  # fmt: skip
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def call(model: str, messages: list[dict], seed: int, usage: dict, max_tokens: int = 6000) -> str:
    token = os.environ.get("OVH_AI_ENDPOINTS_TOKEN", "")
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": 0.9, "seed": seed}
    req = urllib.request.Request(ENDPOINT.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})  # fmt: skip
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                out = json.loads(resp.read())
            u = out.get("usage") or {}
            with _lock:
                m = usage.setdefault(model, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0})
                m["calls"] += 1
                m["prompt_tokens"] += int(u.get("prompt_tokens") or 0)
                m["completion_tokens"] += int(u.get("completion_tokens") or 0)
            return out["choices"][0]["message"].get("content") or ""  # the answer, never the reasoning
        except Exception as exc:  # noqa: BLE001 - a rate limit or a transient error: back off, then give up
            if attempt == 2:
                print(f"request failed: {type(exc).__name__}", file=sys.stderr)
            time.sleep(2 ** attempt)
    return ""


def euros(usage: dict) -> float:
    return sum((u["prompt_tokens"] * PRICES[m][0] + u["completion_tokens"] * PRICES[m][1]) / 1e6 for m, u in usage.items())


def label_of(family: str, obj: dict, mod) -> dict | None:
    """The router label of a teacher line, or None when its fields are not the ones asked."""
    tool = SPECS[family][0]
    if family in ("recipe", "demarche", "places"):
        args = {"query": str(obj.get("query") or "").strip()}
        if not args["query"]:
            return None
    elif family == "energy":
        args = {"when": str(obj.get("when") or "").strip().lower()}
        if args["when"] not in ("next", "today", "tonight", "tomorrow"):
            return None
    elif family == "fuel":
        args = {"place": str(obj.get("place") or "").strip()}
        fuel = str(obj.get("fuel") or "").strip().lower()
        if fuel in ("gazole", "e10", "sp95", "sp98", "e85", "gplc"):
            args["fuel"] = fuel
    else:
        args = {"place": str(obj.get("place") or "").strip(), "kind": str(obj.get("kind") or "").strip().lower()}
    m = mod._m(tool, **args)
    return mod._lab([m], native=None if family == "places" else m)


def validate(family: str, lang: str, line: str, mod, banned: set[str], seen: set[str]) -> tuple[dict | None, str]:
    from birds.harness import router as R
    from birds.harness.agent import detect_lang

    try:
        obj = json.loads(line)
    except ValueError:
        return None, "not json"
    text = " ".join(str(obj.get("text") or "").split()) if isinstance(obj, dict) else ""
    if not 8 <= len(text) <= 240:
        return None, "length"
    if detect_lang(text) != lang:
        return None, "language"
    key = R.fold(text)
    if key in banned:
        return None, "bench phrase"
    if key in seen:
        return None, "duplicate"
    label = label_of(family, obj, mod)
    if label is None:
        return None, "fields"
    if not mod.check(text, None, label):
        return None, "label refused (schema, grounding or veto)"
    seen.add(key)
    bucket = int(hashlib.sha1(key.encode()).hexdigest(), 16) % 8
    return {"family": family, "template": f"r3t_{family}_{lang}{bucket}", "lang": lang, "text": text,
            "label": label}, ""  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--per-family", type=int, default=120, help="phrasings asked per family")
    ap.add_argument("--batch", type=int, default=20)
    ap.add_argument("--max-eur", type=float, default=5.0)
    ap.add_argument("--spent-eur", type=float, default=0.0, help="already spent on the teacher (earlier runs)")
    ap.add_argument("--cap-eur", type=float, default=15.0, help="the owner's cap for the teacher, all runs")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--families", default=",".join(SPECS))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    if not os.environ.get("OVH_AI_ENDPOINTS_TOKEN"):
        raise SystemExit("OVH_AI_ENDPOINTS_TOKEN is not set (AI Endpoints API key, docs/OVH.md)")
    limit = min(a.max_eur, a.cap_eur - a.spent_eur)
    import build_tools_mix as mod
    import retrain_v3_data as V

    banned = V._bench_folds()
    rng = random.Random(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "phrasings.jsonl"
    kept = [json.loads(x) for x in dest.read_text("utf-8").splitlines() if x.strip()] if dest.is_file() else []
    from birds.harness import router as R

    seen = {R.fold(k["text"]) for k in kept}
    usage: dict = {}
    stats = {"generated": 0, "kept": 0, "rejected": {}, "per_family": {}}
    jobs = []
    for family in a.families.split(","):
        for i in range(max(1, a.per_family // a.batch)):
            lang = "en" if i % 4 == 3 else "fr"
            model = list(PRICES)[i % 2]
            jobs.append((family, lang, model, prompt(family, lang, a.batch, rng), a.seed * 1000 + i))

    def work(job):
        family, lang, model, messages, seed = job
        if euros(usage) >= limit:
            return family, lang, ""
        return family, lang, call(model, messages, seed, usage)

    with ThreadPoolExecutor(a.workers) as pool:
        for family, lang, content in pool.map(work, jobs):
            fam = stats["per_family"].setdefault(family, {"generated": 0, "kept": 0})
            for line in content.splitlines():
                line = line.strip().strip(",")
                if not line.startswith("{"):
                    continue
                stats["generated"] += 1
                fam["generated"] += 1
                rec, why = validate(family, lang, line, mod, banned, seen)
                if rec is None:
                    stats["rejected"][why] = stats["rejected"].get(why, 0) + 1
                    continue
                kept.append(rec)
                stats["kept"] += 1
                fam["kept"] += 1
    dest.write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in kept), "utf-8")
    stats["usage"] = usage
    stats["euros"] = round(euros(usage), 4)
    stats["total_kept_in_file"] = len(kept)
    prev = out / "phrasings_stats.json"
    runs = json.loads(prev.read_text("utf-8"))["runs"] if prev.is_file() else []
    runs.append(stats)
    prev.write_text(json.dumps({"runs": runs, "euros_total": round(sum(r["euros"] for r in runs), 4),
                                "kept_total": len(kept)}, ensure_ascii=False, indent=1) + "\n", "utf-8")  # fmt: skip
    print(json.dumps({k: stats[k] for k in ("generated", "kept", "rejected", "per_family", "euros")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
