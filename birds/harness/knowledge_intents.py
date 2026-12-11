"""Offer, fallback and false-trigger guard of the knowledge-base tool (catalogue ``search_knowledge``, docs/KNOWLEDGE.md).

The model decides (CLAUDE.md): on a turn that carries a base, ``search_knowledge`` is offered to the model (it calls
it itself) and listed in the router's catalogue (the router may decide it with its query). What is here only:

- ``offer``: the tool is offered on every such turn; when the person attached a base to THIS message with « # » and
  nothing chose a module (the router off or silent), its fallback searches the base with the person's own words, so
  a base attached on purpose is never ignored. Never on a turn with no base: nothing changes there.
- ``wants`` / ``veto_reason``: what is never a question for the documents: a greeting, a thanks, an « ok », a
  request about the conversation itself (« traduis ta réponse »), a text pasted to rewrite.

Pure functions, no I/O. Family « knowledge » of scripts/trigger_bench.py measures them.
"""

from __future__ import annotations

import re

NAMES = frozenset({"search_knowledge"})

# about the answer just given or a text in the message, never about the documents
_ABOUT_ANSWER = re.compile(
    r"^\s*(?:(?:peux[- ]tu\s+|pourrais[- ]tu\s+|can\s+you\s+)?(?:traduis|tradui[st]\w*|translate|reformule\w*|rephrase|"
    r"raccourcis|shorten|r[ée]sume\s+ta|summari[sz]e\s+your|corrige\s+(?:ce|cette|mon|ma)|fix\s+(?:this|my)|"
    r"mets?\s+(?:[çc]a|le|la|les)\s+en\s+(?:anglais|fran[çc]ais|gras|tableau|liste)|put\s+it\s+in)\b|"
    r"(?:plus\s+court|plus\s+long|shorter|longer|en\s+anglais|in\s+english|en\s+fran[çc]ais|in\s+french)\s*,?\s*(?:please|stp|svp|s'il\s+te\s+pla[iî]t|s'il\s+vous\s+pla[iî]t)?\s*[.!?]?\s*$)",
    re.I,
)
_SMALL = re.compile(
    r"^\s*(?:bonjour|bonsoir|salut|coucou|hello|hi|hey|merci(?:\s+beaucoup)?|thanks?(?:\s+you)?|thx|ok(?:ay)?|"
    r"d'accord|parfait|super|g[ée]nial|top|cool|nickel|tr[eè]s\s+bien|great|perfect|nice|yes|oui|non|no|au\s+revoir|"
    r"bye|[àa]\s+plus)\b[\s!.,?]*(?:bird|merci|thanks)?[\s!.]*$",
    re.I,
)
_WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]{3,}")
_PASTED = 600  # a message this long is a text to work on, not a question for the documents


def veto_reason(text: str) -> str:
    t = " ".join(str(text or "").split())
    if not t:
        return "empty"
    if _SMALL.match(t):
        return "small talk"
    if _ABOUT_ANSWER.search(t):
        return "about the answer, not the documents"
    if len(t) > _PASTED:
        return "a pasted text"
    if len(_WORD.findall(t)) < 2:
        return "too short to search"
    return ""


def wants(text: str) -> bool:
    """The words may be answered by the documents: a real question or request, not a known false trigger."""
    return not veto_reason(text)


def query_of(text: str) -> str:
    return " ".join(str(text or "").split())[:200]


def offer(found: list, req: str, lib, router_active: bool, chose_module: bool):
    """``found`` with ``search_knowledge`` offered (no arguments: the model may call it), and prefilled with the
    person's words when a base was attached to this very message, nothing else was chosen and the words are not a
    known false trigger. ``chose_module``: the router (or a parser) already decided a module with its arguments."""
    from birds.harness.intents import Intent

    if lib is None:
        return found
    mine = [i for i in found if i.tool == "search_knowledge"]
    others = [i for i in found if i.tool != "search_knowledge"]
    if any(i.args for i in mine):
        return found  # the router decided it, with its query
    # a base attached with « # » to this message: searched with the person's words when nothing chose a module, or
    # when only the parsers guessed one (router off): the attachment is the person's own choice, a regex is a hint
    if getattr(lib, "explicit", False) and (not chose_module or not router_active) and wants(req):
        return [Intent("search_knowledge", {"query": query_of(req)}), *others]
    return [*others, Intent("search_knowledge", None)]
