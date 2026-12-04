"""« Refaire autrement » (docs/UX.md § Menu des réponses): the person asked a new version of an answer with an intent.

The page sends a TYPED intent (``ChatBody.redo``: ``shorter``, ``longer`` or ``web``), never free text; the harness
writes its own sentence for it, in the conversation's language, at the end of the system message (the person's
choice for this answer only: nothing is stored, the next turn runs as before). ``shorter`` and ``longer`` carry the
previous version's length in words (``redo_words``, counted by the page from the answer it shows) so the target is
concrete; the page shows « 412 → 128 mots » under the new version, measured, never claimed. ``web`` also makes the
run's checklist hold a search (``Config.redo_web``, birds/harness/agent.py): the model is reminded once to search
before it answers, like a question about the present. No tool is added or removed: the trigger bench is unchanged.
The two other intents of the menu (« Avec réflexion », « Plus sobre ») only choose the bird of that answer
(Mode Réflexion), already a request field.
"""

from __future__ import annotations

KINDS = ("shorter", "longer", "web")

_NOTE = {
    "fr": {
        "shorter": "[Nouvelle version demandée par la personne : plus courte. {size}Gardez l'essentiel, la même langue "
        "et la même forme ; aucune phrase pour annoncer que c'est plus court.]",
        "shorter.size": "La version précédente faisait environ {n} mots : visez au plus {k} mots. ",
        "longer": "[Nouvelle version demandée par la personne : plus détaillée. {size}Développez avec des exemples "
        "concrets, les étapes et les nuances utiles ; rien d'inventé, et la même langue.]",
        "longer.size": "La version précédente faisait environ {n} mots : visez au moins {k} mots. ",
        "web": "[Nouvelle version demandée par la personne : vérifiée sur le web. Cherchez avec web_search avant de "
        "répondre, appuyez chaque fait vérifiable sur une source trouvée et citez-la [n] ; si rien n'est trouvé, "
        "dites-le.]",
        "web.off": "[Nouvelle version demandée par la personne : vérifiée sur le web. La recherche web n'est pas "
        "possible pour cette réponse : dites-le en une phrase, puis répondez avec ce que vous savez, sans citer aucune "
        "source ni aucun numéro [n].]",
    },
    "en": {
        "shorter": "[New version asked by the person: shorter. {size}Keep the essentials, the same language and the "
        "same form; no sentence announcing it is shorter.]",
        "shorter.size": "The previous version was about {n} words: aim for {k} words at most. ",
        "longer": "[New version asked by the person: more detailed. {size}Expand with concrete examples, the steps "
        "and the useful nuances; nothing made up, and the same language.]",
        "longer.size": "The previous version was about {n} words: aim for at least {k} words. ",
        "web": "[New version asked by the person: checked on the web. Search with web_search before answering, base "
        "each checkable fact on a source found and cite it [n]; if nothing is found, say so.]",
        "web.off": "[New version asked by the person: checked on the web. A web search is not possible for this "
        "answer: say so in one sentence, then answer with what you know, citing no source and no number [n].]",
    },
}


def target(kind: str, words: int | None) -> int | None:
    """The length aimed at, in words: half the previous version (at least 30) for ``shorter``, 1.6 times (at least
    +80) for ``longer``; None when the previous length is unknown or too small to mean anything."""
    if not isinstance(words, int) or words < 20:
        return None
    if kind == "shorter":
        return max(30, words // 2)
    if kind == "longer":
        return max(words + 80, int(words * 1.6))
    return None


def note(kind: str | None, lang: str = "fr", words: int | None = None, search: bool = True) -> str:
    """The harness's sentence for this intent ('' for none or an unknown one). ``search=False`` (no search engine on
    this deployment, web_search not allowed, or the run refused a private-contact look-up): ``web`` never asks for
    sources then, so no citation [n] can be made up; the answer says the search was not possible."""
    if kind not in KINDS:
        return ""
    texts = _NOTE["en" if lang == "en" else "fr"]
    if kind == "web" and not search:
        return texts["web.off"]
    k = target(kind, words)
    size = texts[f"{kind}.size"].format(n=words, k=k) if k is not None and f"{kind}.size" in texts else ""
    return texts[kind].format(size=size)
