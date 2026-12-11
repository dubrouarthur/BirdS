"""Schema of the knowledge-base tool (birds/harness/tools/knowledge.py), appended to ``birds.tools.EXTRA_TOOLS``.

« Bases de connaissances » (docs/KNOWLEDGE.md): offered only when the turn carries at least one base (attached with
« # » in the composer, or by the conversation's project). ``Agent._allowed`` withdraws it otherwise, so an ordinary
turn keeps the trained tool block byte for byte. Pure data.
"""

from __future__ import annotations

from birds.opendata_schemas import _fn

_S = {"type": "string"}

KNOWLEDGE_SCHEMAS: list[dict] = [
    _fn(
        "search_knowledge",
        "Search the documents of the knowledge bases the user attached to this conversation (their own PDF, Word, "
        "Excel, CSV, Markdown or text files) and return the passages that answer, each with its document and page "
        "to cite as [n]. Call it for any question the attached documents may answer; write the query with the "
        "words the documents would use (synonyms welcome). Never for general knowledge or the web.",
        {"query": {**_S, "description": "What to find, e.g. congés payés acquis par mois."},
         "base": {**_S, "description": "Optional: the name of one attached base to search, empty for all."}},
        ["query"],
    ),
]
KNOWLEDGE_NAMES = [t["function"]["name"] for t in KNOWLEDGE_SCHEMAS]
KNOWLEDGE_EXAMPLES = {"search_knowledge": '{"query": "télétravail jours par semaine"}'}
KNOWLEDGE_TEXT = {
    "search_knowledge": ("Chercher dans vos bases de connaissances (passages cités à la page)",
                         "Search your knowledge bases (passages cited to the page)"),
}  # fmt: skip
