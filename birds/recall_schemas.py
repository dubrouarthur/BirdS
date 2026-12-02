"""Schemas of the personal recall tools (birds/harness/tools/recall.py), appended to ``birds.tools.EXTRA_TOOLS``.

They search the signed-in person's OWN synced conversations, deliverables, past tool results and memory notes
(birds/web/workspace/recall.py). Offered only when the turn carries that person's recall (BIRD_PERSONALIZE on for
them, the sync chosen, the hosted model, never a temporary chat): ``Agent._allowed`` withdraws them otherwise, so an
ordinary turn keeps the trained tool block byte for byte. Pure data.
"""

from __future__ import annotations

from birds.opendata_schemas import _fn

_S = {"type": "string"}

RECALL_SCHEMAS: list[dict] = [
    _fn(
        "recall",
        "Search the user's OWN past conversations with Bird (their synced account): what they asked, what you "
        "answered, the deliverables made (decks, documents, mails) and the cards shown (weather, places, figures). "
        "Returns dated snippets with a link to open each one. Only when the user asks to find, recall or reuse "
        "something from an earlier exchange; never for general knowledge.",
        {"query": {**_S, "description": "The subject to find, in the user's words, e.g. budget 2027, CSE minutes."},
         "kind": {"type": "string", "enum": ["all", "conversation", "deliverable", "result"],
                  "description": "Optional: all (default), conversation, deliverable or result (a past card)."}},
        ["query"],
    ),
    _fn(
        "open_deliverable",
        "Find one deliverable the user made with Bird earlier (a deck, a document, a page, a sheet, a mail) by its "
        "subject, and show it with a button that opens it. For « rouvre / reprends ma présentation sur … ».",
        {"query": {**_S, "description": "The deliverable's subject or title, e.g. présentation Q3."}},
        ["query"],
    ),
    _fn(
        "memory_lookup",
        "What Bird remembers about the user (the notes they allowed: role, topics, tone, formats), each with where "
        "and when it was learned. For « qu'est-ce que tu sais de moi ? » or « que retiens-tu sur … ».",
        {"query": {**_S, "description": "Optional: a subject to narrow the notes, empty for all of them."}},
        [],
    ),
    _fn(
        "memory_forget",
        "Shows the user's notes matching what they ask Bird to forget, with a confirmation button: nothing is "
        "erased before they confirm. For « oublie que … » about themselves; never for a text being edited.",
        {"query": {**_S, "description": "What to forget, in the user's words, e.g. je travaille chez SFR."}},
        ["query"],
    ),
]
RECALL_NAMES = [t["function"]["name"] for t in RECALL_SCHEMAS]
RECALL_EXAMPLES = {
    "recall": '{"query": "budget 2027", "kind": "all"}',
    "open_deliverable": '{"query": "présentation Q3"}',
    "memory_lookup": '{"query": ""}',
    "memory_forget": '{"query": "je travaille chez SFR"}',
}
RECALL_TEXT = {
    "recall": ("Retrouver dans vos échanges synchronisés (conversations, livrables, cartes)",
               "Find in your synced exchanges (conversations, deliverables, cards)"),
    "open_deliverable": ("Rouvrir un livrable passé", "Reopen a past deliverable"),
    "memory_lookup": ("Ce que Bird retient de vous, avec sa provenance", "What Bird remembers about you, with its source"),
    "memory_forget": ("Oublier un repère, après confirmation", "Forget a note, once confirmed"),
}  # fmt: skip
