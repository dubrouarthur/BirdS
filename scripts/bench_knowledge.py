"""Bench family « knowledge » (scripts/trigger_bench.py): the knowledge-base tool (birds/harness/knowledge_intents.py,
docs/KNOWLEDGE.md). The model decides whether to search the person's documents; these sets measure the fallback and
the false-trigger guard on a turn that carries a base: a real question or request is searched with the person's words;
a greeting, a thanks, a request about the answer itself (« traduis ta réponse ») or a long pasted text never is.
Also the source of the router's cases and training examples (scripts/router_data.py family « knowledge »)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import knowledge_intents  # noqa: E402

KNOWLEDGE_YES = [
    "Que dit le règlement sur le télétravail ?",
    "combien de jours de télétravail par semaine ?",
    "quel est le délai de préavis prévu dans le contrat ?",
    "résume la procédure de remboursement des notes de frais",
    "qui est responsable de la sécurité du site de Lyon ?",
    "quelles sont les étapes de l'onboarding d'un nouvel arrivant ?",
    "le budget formation 2027 est de combien ?",
    "quelle est la garantie sur le modèle Lumen 2 ?",
    "donne-moi les conditions de résiliation",
    "comment déclarer un incident de sécurité ?",
    "liste les fournisseurs cités dans l'appel d'offres",
    "que prévoit la charte informatique pour les mots de passe ?",
    "à quelle date se termine la période d'essai ?",
    "explique la politique de congés",
    "what does the handbook say about remote work?",
    "how many days of remote work per week?",
    "what is the notice period in the contract?",
    "summarize the expense report procedure",
    "who signs off on purchases above 5,000 euros?",
    "list the steps to report a security incident",
    "what is the warranty on the Lumen 2?",
    "when does the probation period end?",
]

KNOWLEDGE_NO = [
    "bonjour",
    "Bonjour Bird !",
    "merci",
    "merci beaucoup",
    "ok",
    "d'accord",
    "parfait, merci",
    "super",
    "salut",
    "hello",
    "thanks!",
    "thank you",
    "great",
    "au revoir",
    "traduis ta réponse en anglais",
    "peux-tu reformuler ?",
    "plus court",
    "en anglais",
    "raccourcis ta réponse",
    "mets ça en tableau",
    "translate your answer into French",
    "can you rephrase that?",
    "shorter",
    "in english please",
    "?",
    "ah",
    "Corrige ce texte : " + "le projet avance bien et les équipes sont mobilisés sur les livrables du trimestre. " * 9,
    "Rewrite this: " + "our quarterly figures show steady growth across every region and every product line. " * 9,
]


def searched(q: str) -> bool:
    """On a turn whose base was attached with « # », the fallback searches the documents with these words."""
    return knowledge_intents.wants(q)


if __name__ == "__main__":
    miss = [q for q in KNOWLEDGE_YES if not searched(q)]
    false = [q for q in KNOWLEDGE_NO if searched(q)]
    for q in miss:
        print("MISS", q)
    for q in false:
        print("FALSE", q[:80])
    total = len(KNOWLEDGE_YES) + len(KNOWLEDGE_NO)
    print(f"knowledge: {total - len(miss) - len(false)}/{total}")
