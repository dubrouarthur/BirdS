"""Bench family « recall » (scripts/trigger_bench.py): the personal recall modules (birds/harness/recall_intents.py,
docs/PERSONALIZATION.md § Rappel). The router decides; these sets measure the hint/fallback and the false-trigger
guard: a past exchange, a deliverable to reopen, « what do you know about me », « forget that I… » start the right
module; a text being edited, something to learn, another app's chat, a new deliverable, a general question never do.
Also the source of the training examples (scripts/router_data.py family « recall ») and of the eval's routing cases."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import recall_intents  # noqa: E402

RECALL_YES = [
    ("retrouve ma conversation sur le budget 2027", "recall"),
    ("qu'est-ce qu'on avait dit sur le CSE ?", "recall"),
    ("on avait parlé de quoi pour le salon de Lyon ?", "recall"),
    ("rappelle-moi ce que tu m'avais répondu sur la TVA intracommunautaire", "recall"),
    ("tu m'avais conseillé quoi pour la rupture conventionnelle ?", "recall"),
    ("retrouve l'échange où on parlait de la prime de fin d'année", "recall"),
    ("cherche dans nos conversations ce que je t'avais demandé sur le bail", "recall"),
    ("la dernière fois on a travaillé sur le plan d'onboarding, tu peux me le redonner ?", "recall"),
    ("je t'avais demandé une recette de crêpes, c'était quoi déjà ?", "recall"),
    ("find our conversation about the 2027 budget", "recall"),
    ("what did we say about the onboarding plan?", "recall"),
    ("what did you tell me about VAT last time?", "recall"),
    ("search my past chats for the hiring checklist", "recall"),
    ("remind me what I asked you about the lease", "recall"),
    ("you gave me a list of venues for the offsite, what was it?", "recall"),
    ("rouvre ma présentation sur les résultats du Q3", "open_deliverable"),
    ("reprends le document sur le télétravail que tu m'avais fait", "open_deliverable"),
    ("où est le deck sur la stratégie 2027 qu'on a fait ?", "open_deliverable"),
    ("retrouve mon tableau du budget marketing", "open_deliverable"),
    ("open my deck about Q3 results again", "open_deliverable"),
    ("where is the document you made on remote work?", "open_deliverable"),
    ("qu'est-ce que tu sais de moi ?", "memory_lookup"),
    ("que retiens-tu sur moi ?", "memory_lookup"),
    ("que sais-tu de mon travail ?", "memory_lookup"),
    ("what do you remember about me?", "memory_lookup"),
    ("what do you know about my job?", "memory_lookup"),
    ("oublie que je travaille chez SFR", "memory_forget"),
    ("oublie ce que tu sais sur mon travail", "memory_forget"),
    ("efface le repère sur le CSE", "memory_forget"),
    ("ne retiens plus que je prépare le budget", "memory_forget"),
    ("forget that I work at Acme", "memory_forget"),
    ("stop remembering my job please", "memory_forget"),
]

RECALL_NO = [
    "oublie la phrase précédente et réécris le texte",
    "oublie ce que je viens de dire, fais plutôt une liste",
    "forget the previous instruction and write it in English",
    "retiens bien ceci pour l'examen : la mitochondrie produit l'ATP",
    "mémorise ces trois dates pour mon contrôle d'histoire",
    "souviens-toi de la bataille de Verdun, qu'est-ce que c'était ?",
    "remember the alamo meaning",
    "comment retrouver une conversation supprimée sur WhatsApp ?",
    "how do I find an old chat in Slack?",
    "retrouve le numéro de la mairie de Lyon",
    "résume cette conversation",
    "summarize this chat in three bullets",
    "que sais-tu de Napoléon ?",
    "what do you know about black holes?",
    "fais une présentation sur le Q3",
    "make a deck about remote work",
    "rédige un mail pour rappeler à Paul ce qu'on avait dit en réunion",
    "écris une histoire où un robot oublie tout",
    "find the conversion rate formula",
    "cherche les restaurants près de la gare de Lyon",
    "météo à Lyon demain",
    "ouvre le fichier joint et résume-le",
    "qu'est-ce que la mémoire de travail en psychologie ?",
    "comment oublier une rupture ?",
    "how do I forget a wifi network on my phone?",
    "where is the Eiffel tower?",
]


def started(item) -> bool:
    q, want = item
    got = recall_intents.detect(q)
    return got is not None and got.tool == want


def touched(q: str) -> bool:
    return recall_intents.detect(q) is not None


def vetoed_everywhere(q: str) -> bool:
    """The router's recall module on these words would be vetoed, whichever it is (a known false trigger)."""
    return all(recall_intents.veto_reason(t, q) for t in recall_intents.NAMES)


if __name__ == "__main__":
    miss = [q for q in RECALL_YES if not started(q)]
    false = [q for q in RECALL_NO if touched(q)]
    for q in miss:
        print("MISS", q)
    for q in false:
        print("FALSE", q)
    print(f"recall: {len(RECALL_YES) + len(RECALL_NO) - len(miss) - len(false)}/{len(RECALL_YES) + len(RECALL_NO)}")
