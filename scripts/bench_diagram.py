"""Bird's diagrams (make_diagram): the family of the trigger bench (scripts/trigger_bench.py) and of the router dataset
(router_data.py), and an offline bench of the parser and the layout (run this file).

- ``DIAGRAM_YES``: (ask, kind): flowcharts, org charts, sequence diagrams, Gantt plans, mind maps, FR and EN, and
  pasted Mermaid code;
- ``DIAGRAM_EDIT``: (reply, previous code) after a diagram: « ajoute une étape », « de gauche à droite », « décale tout
  d'une semaine », « reviens à la version 1 »; ``EDIT_NO``: ordinary messages after a diagram;
- ``DIAGRAM_NO``: the look-alikes: a how-to (« comment faire un organigramme dans Word ? »), a definition, a chart of
  figures (« diagramme en barres »), a deliverable that holds one (a deck, a document), code that draws (Python,
  matplotlib), the families Bird does not draw (Venn, Ishikawa, UML classes, circuits), a drawing, a map, a picture.

Offline bench: ``.venv/bin/python scripts/bench_diagram.py`` scores the parser (yes / no / kind), the edits, and the
renderer on the five sample codes (parse, round trip, whitelist, size).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

FLOW = "flowchart TD\n  A[Demande] --> B{Validée ?}\n  B -- oui --> C[Commande]\n  B -- non --> D[Refus]"

DIAGRAM_YES = [
    # flowcharts
    ("fais un logigramme du processus de recrutement", "flowchart"),
    ("dessine un diagramme de flux pour le processus de commande", "flowchart"),
    ("fais un schéma du processus de validation des notes de frais", "flowchart"),
    ("crée un schéma des étapes de l'onboarding d'un nouveau salarié", "flowchart"),
    ("fais-moi un arbre de décision pour choisir un contrat de travail", "flowchart"),
    ("logigramme du traitement d'une réclamation client", "flowchart"),
    ("schématise le circuit de validation d'une facture fournisseur", "flowchart"),
    ("fais un diagramme de processus pour la gestion des congés", "flowchart"),
    ("draw a flowchart of the onboarding process", "flowchart"),
    ("make a flowchart of the steps: order received, payment checked, parcel packed, parcel shipped", "flowchart"),
    ("create a process flow diagram for invoice approval", "flowchart"),
    ("can you make a decision tree for returning a product?", "flowchart"),
    # org charts
    ("fais un organigramme de l'équipe commerciale", "orgchart"),
    ("organigramme : Direction -> Marketing, Direction -> Technique, Direction -> Finances", "orgchart"),
    ("crée l'organigramme de notre association avec un président, un trésorier et une secrétaire", "orgchart"),
    ("dessine l'organigramme d'une PME de 20 personnes", "orgchart"),
    ("make an org chart for a small marketing agency", "orgchart"),
    ("create an organizational chart: CEO, CTO, CFO, two engineers under the CTO", "orgchart"),
    # sequence diagrams
    ("fais un diagramme de séquence UML", "sequence"),
    ("fais un diagramme de séquence de la connexion d'un utilisateur avec double authentification", "sequence"),
    ("diagramme de séquence du paiement en ligne entre le client, le site et la banque", "sequence"),
    ("draw a sequence diagram of a login with OAuth", "sequence"),
    ("make a sequence diagram for ordering a pizza through an app", "sequence"),
    # Gantt plans
    ("fais un diagramme de Gantt du projet", "gantt"),
    ("fais un Gantt pour le lancement du site : cadrage 1 semaine, maquettes 2 semaines, développement 3 semaines",
     "gantt"),
    ("crée un rétroplanning pour le salon du 15 mars", "gantt"),
    ("prépare un planning de projet sur 3 mois pour le déménagement des bureaux", "gantt"),
    ("make a Gantt chart for a 6-week website project", "gantt"),
    ("create a gantt chart for our product launch", "gantt"),
    # mind maps
    ("fais une carte mentale de mes idées", "mindmap"),
    ("fais une carte mentale du projet", "mindmap"),
    ("carte mentale du déménagement : cartons, adresse, électricité, internet, école", "mindmap"),
    ("crée une carte heuristique sur la transition énergétique", "mindmap"),
    ("make a mind map about remote work", "mindmap"),
    ("create a mindmap for my thesis on renewable energy", "mindmap"),
    # the canvas family's diagram asks (trigger_bench CANVAS_YES): now the chat card (birds/web/canvas_web.py _plan_for)
    ("dessine le schéma du processus de recrutement", "flowchart"),
    ("Fais un organigramme de l'équipe commerciale", "orgchart"),
    ("fais un organigramme de l'équipe", "orgchart"),
    ("draw a mind map of the project", "mindmap"),
    # pasted Mermaid code
    ("dessine ce schéma :\n```mermaid\n" + FLOW + "\n```", "flowchart"),
    ("render this:\n```mermaid\nsequenceDiagram\n  Alice->>Bob: Hello\n  Bob-->>Alice: Hi\n```", "sequence"),
]

DIAGRAM_NO = [
    # how-to, definitions, questions about diagrams
    "comment faire un organigramme dans Word ?",
    "c'est quoi un diagramme de Gantt ?",
    "quelle est la différence entre un logigramme et un organigramme ?",
    "quels logiciels pour faire des cartes mentales ?",
    "how do I make a flowchart in PowerPoint?",
    "what is a sequence diagram?",
    "explique-moi à quoi sert un rétroplanning",
    "les bonnes pratiques pour un logigramme lisible",
    # charts of figures (make_chart)
    "fais un diagramme en barres des ventes : janvier 120, février 135, mars 160",
    "fais un camembert de la répartition du budget : loyer 40 %, salaires 45 %, autres 15 %",
    "trace un histogramme des notes de la classe",
    "make a bar chart of revenue by quarter",
    "fais un diagramme circulaire des parts de marché",
    # a deliverable that holds one (office files, the canvas)
    "fais une présentation de 5 diapos avec un organigramme de l'équipe",
    "rédige un document qui décrit le processus de recrutement",
    "écris un mail à l'équipe pour présenter le nouvel organigramme",
    "fais un fichier Excel avec le planning Gantt du projet",
    # code that draws
    "écris un script Python qui trace un organigramme avec graphviz",
    "génère un diagramme de séquence en PlantUML",
    "code a flowchart with d3 in JavaScript",
    # families Bird does not draw
    "fais un diagramme de Venn entre chats et chiens",
    "fais un diagramme d'Ishikawa des causes du retard",
    "fais un diagramme de classes UML pour une bibliothèque",
    "dessine le schéma électrique d'une maison",
    "fais une analyse SWOT de notre entreprise",
    # a drawing, a map, pictures, prose
    "dessine-moi un mouton",
    "montre-moi une carte de Lyon",
    "montre-moi des photos du Mont-Saint-Michel",
    "décris en quelques phrases le processus de recrutement",
    "notre organigramme a changé depuis janvier",
    "imprime l'organigramme",
    "Pourquoi le ciel est bleu ?",
    "merci !",
]

DIAGRAM_EDIT = [
    ("ajoute une étape de validation par le manager avant la commande", FLOW),
    ("affiche-le de gauche à droite", FLOW),
    ("mets le schéma à l'horizontale", FLOW),
    ("renomme « Refus » en « Demande refusée »", FLOW),
    ("enlève l'étape Refus", FLOW),
    ("reviens à la version 1", FLOW),
    ("make it left to right", FLOW),
    ("add a step for the manager's approval", FLOW),
    ("décale tout le planning d'une semaine",
     "gantt\n  dateFormat YYYY-MM-DD\n  section A\n    Cadrage :a1, 2027-01-04, 5d\n    Maquettes :a2, after a1, 10d"),
]

EDIT_NO = [
    "Pourquoi le ciel est bleu ?",
    "merci !",
    "c'est parfait",
    "ok",
    "comment tu as fait ?",
    "what is the capital of Peru?",
    "météo à Lyon demain",
    "écris un mail pour présenter ce processus",
]


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def started(item) -> bool:
    """The diagram parser starts make_diagram for these words (first card), of the kind named."""
    from birds.harness import opendata_intents

    q, kind = item
    found = [i for i in opendata_intents.detect(q, False, _lang(q)) if i.args]
    return bool(found and found[0].tool == "make_diagram" and found[0].args.get("kind", kind) == kind)


def touched(q: str) -> bool:
    """Any make_diagram call started (a "no" must start none), router-off path."""
    from birds.harness import opendata_intents

    return any(i.tool == "make_diagram" and i.args for i in opendata_intents.detect(q, False, _lang(q)))


def _history(code: str) -> list[dict]:
    return [{"role": "user", "content": "fais un schéma"},
            {"role": "assistant", "content": "Voici le schéma.", "diagram": {"code": code, "title": "Schéma",
                                                                              "version": 1}}]  # fmt: skip


def edited(item) -> bool:
    """After a diagram, the reply goes to make_diagram (edit) through the parsers' decision."""
    from birds.harness import router

    q, code = item
    d = router.regex_decision(q, history=_history(code), lang=_lang(q))
    return d.tools()[:1] == ["make_diagram"]


def edit_false(q: str) -> bool:
    """An ordinary message after a diagram read as a change to it (a "no" must not be)."""
    from birds.harness import router

    return "make_diagram" in router.regex_decision(q, history=_history(FLOW), lang=_lang(q)).tools()


SAMPLES = {
    "flow": FLOW,
    "sequence": "sequenceDiagram\n  actor C as Client\n  C->>A: Commande\n  A-->>C: Confirmation",
    "gantt": "gantt\n  title Plan\n  dateFormat YYYY-MM-DD\n  section A\n    Tâche :a1, 2027-01-04, 5d\n    Suite :after a1, 3d",
    "mind": "mindmap\n  root((Projet))\n    Budget\n    Équipe\n      Recrutement\n    Délais",
    "org": "flowchart TD\n  D[Direction] --> M[Marketing]\n  D --> T[Technique]\n  D --> F[Finances]",
}


def rendered() -> dict:
    """Each sample: parsed, round trip equal, nodes in the whitelist, card under its byte cap."""
    import json

    from birds.harness import diagram as G

    out = {}
    for name, code in SAMPLES.items():
        model, _ = G.parse(code)
        again, _ = G.parse(G.to_code(model))
        w = G.widget(model)
        out[name] = {"round_trip": again == model, "whitelist": G.check_nodes(w["nodes"]),
                     "bytes": len(json.dumps(w, ensure_ascii=False, separators=(",", ":"))),
                     "asks": len(w["asks"])}  # fmt: skip
    return out


def offline() -> dict:
    yes = sum(started(x) for x in DIAGRAM_YES)
    no = sum(not touched(q) for q in DIAGRAM_NO)
    ed = sum(edited(x) for x in DIAGRAM_EDIT)
    en = sum(not edit_false(q) for q in EDIT_NO)
    return {"yes": f"{yes}/{len(DIAGRAM_YES)}", "no": f"{no}/{len(DIAGRAM_NO)}", "edit": f"{ed}/{len(DIAGRAM_EDIT)}",
            "edit_no": f"{en}/{len(EDIT_NO)}", "render": rendered()}  # fmt: skip


if __name__ == "__main__":
    import json

    print(json.dumps(offline(), indent=1, ensure_ascii=False))
