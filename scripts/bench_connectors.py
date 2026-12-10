"""The chat's MCP connectors (connect_mcp, docs/MCP.md): the family of the trigger bench (scripts/trigger_bench.py) and
of the router dataset (router_data.py), and an offline bench of the parser (run this file).

- ``CONNECT_YES``: (ask, action, name): adding a connector by name or by address, removing one, listing them, FR and
  EN; the name is the one the person wrote (an address exactly);
- ``CONNECT_NO``: the look-alikes: a question about MCP, a how-to, code that builds a server, a comparison of
  products, grammar's « connecteurs logiques », a cable or a network to plug, an edit of a document that names a
  product, maths, money to remove from a budget;
- ``HELD_OUT``: asks written after the parser, never used to tune it (the score is reported apart).

Offline bench: ``.venv/bin/python scripts/bench_connectors.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CONNECT_YES = [
    # add, by name
    ("ajoute le connecteur Notion", "add", "Notion"),
    ("connecte-moi à Linear", "add", "Linear"),
    ("branche mon Sentry à Bird", "add", "Sentry"),
    ("peux-tu connecter Context7 ?", "add", "Context7"),
    ("installe le connecteur GitHub", "add", "GitHub"),
    ("active le connecteur Stripe s'il te plaît", "add", "Stripe"),
    ("je veux ajouter le serveur MCP de Hugging Face", "add", "Hugging Face"),
    ("ajoute un connecteur pour Asana", "add", "Asana"),
    ("relie Bird à mon Notion", "add", "Notion"),
    ("ajoute un connecteur", "add", ""),
    ("add the Sentry connector", "add", "Sentry"),
    ("connect me to Linear", "add", "Linear"),
    ("please add the Notion MCP server", "add", "Notion"),
    ("hook up my Stripe account as a connector", "add", "Stripe"),
    ("add a connector", "add", ""),
    # add, by address
    ("ajoute ce serveur MCP : https://mcp.example.com/mcp", "add", "https://mcp.example.com/mcp"),
    ("connecte ce serveur MCP https://tools.acme.fr/mcp", "add", "https://tools.acme.fr/mcp"),
    ("ajoute le connecteur https://mcp.deepwiki.com/mcp", "add", "https://mcp.deepwiki.com/mcp"),
    ("add this MCP server: https://mcp.example.org/v1/mcp", "add", "https://mcp.example.org/v1/mcp"),
    # remove
    ("retire Notion de mes connecteurs", "remove", "Notion"),
    ("supprime le connecteur Linear", "remove", "Linear"),
    ("déconnecte Sentry", "remove", "Sentry"),
    ("enlève le connecteur GitHub", "remove", "GitHub"),
    ("retire Carnet de mes connecteurs", "remove", "Carnet"),
    ("disconnect Linear", "remove", "Linear"),
    ("remove the Notion connector", "remove", "Notion"),
    # list
    ("mes connecteurs", "list", ""),
    ("quels sont mes connecteurs ?", "list", ""),
    ("montre-moi mes connecteurs", "list", ""),
    ("liste les connecteurs connectés", "list", ""),
    ("my connectors", "list", ""),
    ("which connectors do I have?", "list", ""),
]

CONNECT_NO = [
    # MCP itself: questions, how-tos, code
    "c'est quoi le protocole MCP ?",
    "comment créer un serveur MCP en Python ?",
    "explique-moi les serveurs MCP",
    "écris un serveur MCP en TypeScript",
    "how do I build an MCP server?",
    "what is the Model Context Protocol?",
    "write an MCP client in Python with the SDK",
    "configure le serveur MCP dans Claude Desktop avec npx",
    # comparisons of products
    "Linear vs Jira, lequel choisir ?",
    "Notion ou Obsidian pour prendre des notes ?",
    "compare Asana and Trello",
    # grammar
    "les connecteurs logiques en français",
    "donne-moi des connecteurs logiques pour une dissertation",
    "liste de mots de liaison pour un essai",
    "linking words for an essay",
    # cables, devices, networks
    "comment connecter mon imprimante en wifi ?",
    "le connecteur USB-C de mon téléphone est cassé",
    "connecte mon casque bluetooth",
    "how do I connect my printer to the network?",
    "le connecteur de la batterie est oxydé",
    # an edit of a document, a list, a budget
    "ajoute une section sur Notion dans le document",
    "ajoute Linear à la liste des outils du tableau",
    "retire 50 euros du budget",
    "supprime le paragraphe sur Slack",
    "add Stripe to the slide about payments",
    # maths and words
    "régression linéaire en python",
    "j'ai une notion de l'anglais",
    "explique la notion de dérivée",
    # ordinary asks that name a product
    "résume la doc de Stripe sur les remboursements",
    "quel est le prix de Notion pour une équipe ?",
    "Sentry est en panne ?",
    "who founded Linear?",
]

# written after the parser, never used to tune it
HELD_OUT_YES = [
    ("ajoute l'intégration Notion à Bird", "add", "Notion"),
    ("connecte Bird à notre Jira", "add", "Jira"),
    ("rajoute le serveur MCP https://mcp.exemple.fr/mcp", "add", "https://mcp.exemple.fr/mcp"),
    ("supprime Linear de mes connecteurs", "remove", "Linear"),
    ("affiche mes connecteurs", "list", ""),
    ("set up the Context7 connector", "add", "Context7"),
    ("remove Sentry from my connectors", "remove", "Sentry"),
    ("show me my connectors", "list", ""),
]
HELD_OUT_NO = [
    "comment fonctionne un connecteur MCP ?",
    "les connecteurs de cause et de conséquence",
    "connecte le chargeur à la prise",
    "ajoute une diapo sur Figma dans la présentation",
    "Slack ou Teams, lequel est mieux ?",
    "how does MCP work?",
    "add a paragraph about GitHub to the document",
    "écris un script Python qui appelle l'API Notion",
]


def _lang(q: str) -> str:
    import re

    return "en" if re.search(r"\b(?:the|my|me|add|connect|remove|which|show|please|set up|hook)\b", q, re.I) else "fr"


def started(item) -> bool:
    """The parser starts connect_mcp for these words, with the action and the name the person wrote."""
    from birds.harness import opendata_intents

    q, action, name = item
    found = [i for i in opendata_intents.detect(q, False, _lang(q)) if i.tool == "connect_mcp"]
    if not found:
        return False
    args = found[0].args
    return args.get("action") == action and str(args.get("name") or "").lower() == name.lower()


def touched(q: str) -> bool:
    """Any connect_mcp call started (a "no" must start none), router-off path."""
    from birds.harness import opendata_intents

    return any(i.tool == "connect_mcp" for i in opendata_intents.detect(q, False, _lang(q)))


def vetoed(q: str) -> bool:
    """The router's veto refuses connect_mcp for these words even when the model picks it."""
    from types import SimpleNamespace

    from birds.harness import opendata_route

    call = SimpleNamespace(tool="connect_mcp", args={"action": "add"})
    return bool(opendata_route.veto_reason(call, q))


def not_vetoed(item) -> bool:
    return not vetoed(item[0])


def offline() -> dict:
    out = {}
    for name, yes, no in (("main", CONNECT_YES, CONNECT_NO), ("held_out", HELD_OUT_YES, HELD_OUT_NO)):
        miss = [q for q in yes if not started(q)]
        false = [q for q in no if touched(q)]
        for q in miss:
            print(f"  MISS  [{name}] {q[0]}")
        for q in false:
            print(f"  FALSE [{name}] {q}")
        out[name] = (len(yes) - len(miss), len(yes), len(no) - len(false), len(no))
    return out


if __name__ == "__main__":
    for k, (y, ny, n, nn) in offline().items():
        print(f"{k}: yes {y}/{ny}, no {n}/{nn}")
