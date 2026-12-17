"""How a turn ends when the harness could not carry it to a full answer: calm, confident, actionable.

The step budget ran out, tool calls kept failing, the model looped or the time budget ended before any text: the
person never reads harness internals (« limites fixées », « tourner en boucle »), never a request to « reformuler »
what the harness failed to run, and never a dead end. The line says what Bird already did (the tools that ran, from
the run's own steps, nothing invented) and the turn gets 2-3 concrete next steps as chips, written here without the
model (the model is precisely what did not answer). They are safety-net chips: the model's own next steps
(nextsteps.py) replace them on every turn it answers.
"""

from __future__ import annotations

# words that must never reach a give-up answer (tests/test_giveup.py checks every sentence below)
BANNED = ("tourner en boucle", "gaspiller", "limites fixées", "cette fois", "reformul", "rephrase", "waste",
          "set limits", "round in circles", "délai fixé", "time allowed", "this time")  # fmt: skip

_TAIL = {
    "fr": "Choisissez une suite ci-dessous : je m'y mets tout de suite.",
    "en": "Pick a next step below and I'll get right on it.",
}
GIVE_UP = {
    "fr": "Je préfère vous donner une réponse sûre et complète. " + _TAIL["fr"],
    "en": "I'd rather give you a complete, reliable answer. " + _TAIL["en"],
}
OUT_OF_TIME = {
    "fr": "Cette demande mérite un peu plus de temps que prévu. " + _TAIL["fr"],
    "en": "This request deserves a little more time than planned. " + _TAIL["en"],
}
LOOPED = {
    "fr": "Je repars sur une base nette pour vous répondre au mieux. " + _TAIL["fr"],
    "en": "Let me start afresh to give you the best answer. " + _TAIL["en"],
}
NO_FILE = {
    "fr": "Le fichier n'est pas encore créé : redemandez-le avec son contenu et je le génère aussitôt.",
    "en": "The file is not created yet: ask for it again with its content and I'll generate it right away.",
}

# what one successful step did, (singular, plural) with {n}
_DID = {
    "web_search": (("1 recherche web", "{n} recherches web"), ("1 web search", "{n} web searches")),
    "read_page": (("1 page lue", "{n} pages lues"), ("1 page read", "{n} pages read")),
    "read_file": (("1 fichier lu", "{n} fichiers lus"), ("1 file read", "{n} files read")),
    "run_python": (("1 calcul exécuté", "{n} calculs exécutés"), ("1 calculation run", "{n} calculations run")),
    "run_command": (("1 commande exécutée", "{n} commandes exécutées"), ("1 command run", "{n} commands run")),
}
_OTHER = (("1 outil consulté", "{n} outils consultés"), ("1 tool consulted", "{n} tools consulted"))


def _ok(step) -> bool:
    return not getattr(step, "error", None) and getattr(step, "decision", "allow") in ("allow", "confirmed")


def done_line(steps, lang: str) -> str:
    """« J'ai déjà avancé : 2 recherches web, 1 page lue. » from the steps that really succeeded, or ''."""
    en = lang == "en"
    counts: dict[str, int] = {}
    for s in steps or []:
        if _ok(s):
            key = s.tool if s.tool in _DID else "_other"
            counts[key] = counts.get(key, 0) + 1
    parts = []
    for key, n in counts.items():
        forms = (_DID.get(key) or _OTHER)[1 if en else 0]
        parts.append(forms[0] if n == 1 else forms[1].format(n=n))
    if not parts:
        return ""
    return ("Already done: " if en else "J'ai déjà avancé : ") + ", ".join(parts) + "."


def answer(kind: str, steps, lang: str) -> str:
    """The give-up line of a run that ended on ``kind`` (its stop reason) with no usable text."""
    lg = "en" if lang == "en" else "fr"
    base = (OUT_OF_TIME if kind == "timeout" else LOOPED if kind == "repetition" else GIVE_UP)[lg]
    did = done_line(steps, lg)
    return f"{did} {base}" if did else base


def chips(lang: str, *, searched: bool = False, missing: list[str] | None = None) -> list[dict]:
    """2-3 next steps for a turn that ended without a full answer: run it again, a short direct answer, the first
    part of the request on its own (the task plan's first missing item when there is one). Prompts are the
    person's voice and refer to « ma demande » (the request stays in the history above them)."""
    en = lang == "en"
    out = [
        {"label": "Try again" if en else "Relancer",
         "prompt": "Pick up my request and answer it in full." if en else "Reprends ma demande et réponds-y en entier."},
        {"label": "Short answer, no search" if en and searched else "Short answer" if en
            else "Réponse courte, sans recherche" if searched else "Réponse courte",
         "prompt": ("Answer my request directly in a few lines, without searching the web." if searched else
                    "Answer my request directly in a few lines.") if en else
                   ("Réponds à ma demande directement, en quelques lignes, sans recherche en ligne." if searched else
                    "Réponds à ma demande directement, en quelques lignes.")},
    ]  # fmt: skip
    first = next((str(m).strip() for m in (missing or []) if str(m).strip()), "")
    if first and len(first) <= 60:
        out.append({"label": "One step at a time" if en else "Étape par étape",
                    "prompt": (f"Start with this part of my request only: {first}." if en else
                               f"Commence seulement par cette partie de ma demande : {first}.")})  # fmt: skip
    else:
        out.append({"label": "One step at a time" if en else "Étape par étape",
                    "prompt": "Split my request into steps and answer the first one now." if en else
                              "Découpe ma demande en étapes et réponds tout de suite à la première."})  # fmt: skip
    return out
