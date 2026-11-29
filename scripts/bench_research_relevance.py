"""Deep research on a fixed set of pages: off-topic sources, « verified » claims off the subject, repeated sections.

Owner's report of 29/11/2026 (point 4): « pourquoi des vélos cargo à Paris » read a bank's login page, a password
help page and an adult site, « verified » their lines, and wrote five sections repeating one paragraph. This bench
runs the real recipe (``birds.harness.research``, the web stack's tools, the code checks) on a scripted model that
behaves like the one seen live: it records claims from EVERY extract it is given (off-topic ones too) and writes a
report whose sections repeat each other. No network, no model: the pages and the answers are fixed, so the same
script measures before and after.

    .venv/bin/python scripts/bench_research_relevance.py [--json out.json]

Per case: pages kept on / off the subject, claims « verified » on / off the subject, report sections and repeated
sentences, the subject shown on the research card.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from birds.harness import Agent, Config, guard  # noqa: E402
from birds.harness.crew import decide, team  # noqa: E402
from birds.harness.tools import StaticBackend  # noqa: E402


def _call(name, **args):
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


class _Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages},
                          ensure_ascii=False)  # fmt: skip


class _Script:
    def __init__(self, respond):
        self.respond, self.lock = respond, threading.Lock()

    def generate(self, prompt, max_tokens, stop, *, on_token=None, deadline=None, cancel=None, **_):
        p = json.loads(prompt)
        out = self.respond(p["tools"], p["messages"][-1]["content"])
        return {"text": out, "prompt_tokens": len(prompt) // 4, "completion_tokens": len(out) // 4,
                "seconds": 0.01, "busy_seconds": 0.01}  # fmt: skip


def _html(title: str, paras: list[str]) -> str:
    return (f"<html><head><title>{title}</title></head><body><article>"
            + "".join(f"<p>{p}</p>" for p in paras) + "</article></body></html>")  # fmt: skip


# ---- pages: (host, path, title, paragraphs, on the subject?)
VELO = [
    ("mobilite.test", "/velos-cargo-paris", "Les vélos cargo à Paris, un essor porté par la logistique",
     ["À Paris, les vélos cargo assurent une part croissante des livraisons du dernier kilomètre, selon la Ville "
      "qui recense 1 200 vélos cargo professionnels en 2024.",
      "Les vélos cargo à assistance électrique permettent de transporter jusqu'à 250 kilos de marchandises dans les "
      "rues de Paris, sans moteur thermique.",
      "Les artisans parisiens adoptent le vélo cargo pour éviter les embouteillages et les restrictions de la zone "
      "à faibles émissions."], True),
    ("logistique.test", "/dernier-kilometre", "Livraison du dernier kilomètre : le vélo cargo s'impose",
     ["Les opérateurs de livraison en vélo cargo comme Olvo et Urbike se développent à Paris depuis 2019, avec des "
      "hubs logistiques installés dans des parkings souterrains.",
      "Un vélo cargo coûte entre 4 000 et 9 000 euros, un investissement amorti en moins de deux ans pour une "
      "entreprise de livraison à Paris."], True),
    ("ville.test", "/aides/velo-cargo", "Aides à l'achat d'un vélo cargo",
     ["La Métropole du Grand Paris verse une aide allant jusqu'à 600 euros pour l'achat d'un vélo cargo neuf par "
      "un particulier.",
      "Les familles parisiennes utilisent le vélo cargo pour emmener les enfants à l'école, une pratique en forte "
      "hausse depuis 2020."], True),
    # off the subject: a bank's login page (it says « Paris » and « section »), a password help page, a portal's
    # home page that lists news about bikes and Paris, an adult-like spam page that repeats « vélos »
    ("banque.test", "/espace-client/connexion", "Espace client - Connexion",
     ["Connectez-vous à votre espace client pour gérer vos comptes en ligne, en toute sécurité depuis Paris ou "
      "ailleurs, sur ordinateur ou mobile.",
      "Identifiant client : saisissez votre identifiant à 10 chiffres pour accéder à la section banque en ligne de "
      "votre agence, ouverte du lundi au samedi.",
      "Mot de passe oublié ? Suivez la procédure de réinitialisation du mot de passe envoyée par SMS sur votre "
      "téléphone mobile."], False),
    ("support.test", "/fr-fr/102656", "Si vous avez oublié votre mot de passe",
     ["Si vous avez oublié le mot de passe de votre compte, vous pouvez le réinitialiser depuis un appareil de "
      "confiance ou sur le web, en quelques minutes.",
      "Saisissez l'adresse e-mail de votre compte, puis suivez les instructions qui s'affichent à l'écran pour "
      "choisir un nouveau mot de passe."], False),
    ("portail.test", "/", "Accueil - Le portail de l'actualité",
     ["Actualités : Paris accueille un salon du vélo ce week-end ; la météo des vélos et des piétons ; les "
      "résultats sportifs de la semaine et les programmes télé du soir.",
      "Inscrivez-vous à notre lettre d'information pour recevoir chaque matin les principales actualités de Paris "
      "et de la région, la météo et les bons plans."], False),
    ("videos.test", "/categories", "Vidéos gratuites - catégories populaires",
     ["Des milliers de vidéos gratuites mises à jour chaque jour, classées par catégories populaires, "
      "accessibles sans inscription depuis votre ordinateur ou votre mobile.",
      "Plus de 10 millions de visiteurs par jour regardent nos vidéos, la plateforme la plus populaire de sa "
      "catégorie selon ses propres chiffres."], False),
]  # fmt: skip
H2 = [
    ("energie.test", "/a", "Hydrogène vert en France",
     ["En 2023, la France a lancé une stratégie nationale dotée de 9 milliards d'euros pour l'hydrogène décarboné, "
      "pilotée par le ministère de l'Économie.",
      "Air Liquide a signé en 2022 un partenariat avec TotalEnergies pour une usine d'électrolyse en Normandie."],
     True),
    ("industrie.test", "/b", "Électrolyseurs : le marché",
     ["McPhy, fabricant d'électrolyseurs basé à Grenoble, a ouvert en 2024 une gigafactory à Belfort.",
      "Le groupe Air Liquide détient une participation dans la société Hysetco depuis 2019, selon le rapport annuel.",
      "La filière vise 6,5 gigawatts d'électrolyse installés en 2030, un objectif jugé ambitieux par les experts."],
     True),
    ("mobilite.test", "/c", "Mobilité hydrogène",
     ["Hysetco exploite à Paris une flotte de taxis à hydrogène, la plus grande d'Europe selon l'entreprise, qui "
      "compte plusieurs centaines de véhicules en 2023."], True),
    ("compte.test", "/login", "Connexion à votre compte",
     ["Connectez-vous à votre compte pour suivre votre consommation d'énergie et d'hydrogène en France, "
      "facture et contrat en ligne.",
      "Mot de passe oublié ? Recevez un lien de réinitialisation du mot de passe par e-mail en quelques minutes."],
     False),
]  # fmt: skip

CASES = [
    {"id": "velo", "ask": "Fais une recherche approfondie : pourquoi des vélos cargo à Paris ?", "pages": VELO,
     "topic": "vélos cargo à Paris",
     "plan": [("Pourquoi les vélos cargo se développent-ils à Paris ?", "vélos cargo Paris essor"),
              ("Quel coût pour un vélo cargo ?", "prix vélo cargo Paris"),
              ("Quelles aides pour un vélo cargo à Paris ?", "aide achat vélo cargo Paris")]},
    {"id": "velo_edit_words", "ask": "fais une recherche approfondie et ajoute une section sur pourquoi des velos "
     "cargos a paris", "pages": VELO, "topic": "vélos cargo à Paris",
     "plan": [("Pourquoi des vélos cargo à Paris ?", "velos cargos paris"),
              ("Quel coût ?", "prix velo cargo paris")]},
    {"id": "hydrogene", "ask": "Fais une recherche approfondie sur la filière hydrogène vert en France", "pages": H2,
     "topic": "la filière hydrogène vert en France",
     "plan": [("Quels financements publics pour l'hydrogène vert ?", "hydrogène vert France"),
              ("Quels industriels et quels liens ?", "électrolyseurs France industriels")]},
]  # fmt: skip


def _claims_for(pages, user: str) -> list[dict]:
    """Every paragraph of every extract given, recorded as a claim with its exact quote (the live failure mode:
    the extractor « verifies » what it is shown)."""
    out = []
    for m in re.finditer(r"^\[(\d+)\] ([^\n]*)\n(.*?)(?=^\[\d+\] |\Z)", user, re.M | re.S):
        n = int(m.group(1))
        for line in m.group(3).split("\n"):
            line = line.strip()
            if len(line) > 40:
                sent = re.split(r"(?<=[.!?])\s", line)[0]
                out.append({"source": n, "claim": sent, "quote": sent})
    return out


def run_case(case: dict, tmp: Path) -> dict:
    pages = {p[1]: p for p in case["pages"]}
    search = StaticBackend([{"title": p[2], "url": f"https://{p[0]}{p[1]}", "snippet": ""} for p in case["pages"]])

    def handler(req):
        p = pages.get(req.url.path)
        body = _html(p[2], p[3]) if p else "<html><body><p>rien</p></body></html>"
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=body.encode())

    repeated_par = ("Les vélos cargo se développent à Paris pour la livraison du dernier kilomètre et les "
                    "familles [1].")  # fmt: skip

    def respond(tools, user):
        if tools == ["plan_search"]:
            return _call("plan_search", topic=case["topic"],
                         sub_questions=[{"question": q, "query": qq} for q, qq in case["plan"]])  # fmt: skip
        if tools == ["record_claims"]:
            return _call("record_claims", claims=_claims_for(pages, user))
        if tools == ["write_report"]:
            secs = [{"heading": f"Partie {i}", "text": repeated_par + " " + repeated_par} for i in range(1, 6)]
            return _call("write_report", title="Vélos cargo à Paris", summary="Les vélos cargo progressent [1].",
                         sections=secs)  # fmt: skip
        return "Réponse simple."

    http = httpx.Client(transport=httpx.MockTransport(handler))
    a = Agent(_Script(respond), _Tok(), Config(workspace=tmp, audit_file=None), search=search, http=http)
    d = decide(case["ask"], mode="auto")
    if d.recipe != "deep_research":
        return {"id": case["id"], "error": f"recipe {d.recipe}"}
    run = team(a, d, lang="fr").run(case["ask"], case["ask"])
    card = next((w for w in run.widgets if w.get("type") == "research"), {}) or {}
    off = {f"{p[0]}" for p in case["pages"] if not p[4]}
    kept = {s["domain"] for s in card.get("sources", [])}
    per = [(s["domain"], s.get("claims", 0)) for s in card.get("sources", [])]
    report = next((w for w in run.widgets if w.get("type") == "report"), {}) or {}
    sents = [x["t"] for s in report.get("sections", []) for x in s.get("sents", [])]
    folded = [" ".join(x.lower().split()) for x in sents]
    return {
        "id": case["id"],
        "topic_shown": card.get("topic", ""),
        "pages_on_kept": len(kept - off),
        "pages_on": sum(p[4] for p in case["pages"]),
        "pages_off_kept": len(kept & off),
        "pages_off": len(off),
        "claims_on": sum(n for d, n in per if d not in off),
        "claims_off": sum(n for d, n in per if d in off),
        "sections": len(report.get("sections", [])),
        "repeated_sentences": len(folded) - len(set(folded)),
        "stop": run.stop_reason,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    import logging
    import tempfile

    logging.disable(logging.CRITICAL)
    guard.resolve = lambda host: ["93.184.216.34"]  # the pages are local: no DNS
    rows = []
    with tempfile.TemporaryDirectory() as d:
        for case in CASES:
            rows.append(run_case(case, Path(d)))
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    tot = {k: sum(r.get(k, 0) for r in rows if isinstance(r.get(k, 0), int))
           for k in ("pages_on_kept", "pages_on", "pages_off_kept", "pages_off", "claims_on", "claims_off",
                     "repeated_sentences")}  # fmt: skip
    print("TOTAL", json.dumps(tot))
    if args.json:
        Path(args.json).write_text(json.dumps({"cases": rows, "total": tot}, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
