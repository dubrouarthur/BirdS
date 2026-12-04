"""A turn that rejects the previous answer: re-research on a rewritten query, never a replay (review 04/12/2026).

Owner's transcript on askbird.io (Bird S 4B, « c quoi la directive pay gap en france fait un document »): the document
was built on the EU copyright directive (« value gap ») instead of the pay transparency directive (UE) 2023/970; the
correction « pas du tout c'est l'analyse du pay gap entre employés c'est une directive européenne » re-issued the same
lookup and search, and the model answered « Je ne peux pas répondre avec les seuls éléments fournis … une requête
autonome »; then « non » replayed that answer word for word (« 0,0 s »: every call a cache hit).

The model decides (the router's ``canvas: redo`` and ``office.query``, the agent's own tool calls); this module only
gives the harness what it checks with:

* ``rejects``: the words read like a rejection of the previous answer (« non », « pas du tout, c'est … », « ce n'est
  pas ça », « no, I meant … »): a hint, never a trigger by itself;
* ``previous_calls``: the previous turn's tool calls, from the server's own memo (« outils : web_search « … » »), so a
  correction turn that re-issues the very same call is told so instead of replaying it;
* ``similar``: the new answer is (almost) the previous one: never delivered again after a rejection;
* ``clarify``: the honest ending when nothing new could be found: one short question, 2-3 chips built from the
  user's own words (never the model's text, nothing invented).
"""

from __future__ import annotations

import re

from birds.harness import crew_checks as cc

# a rejection of the previous answer, in two parts (review 2 of 04/12/2026: « non c'est parfait », "no, that's fine",
# « pas ce soir », « je pensais faire un voyage », "I mean, can you also…" were read as rejections):
# * LEAD: a leading « non » / "no" / « nan » / "nope" that is not an approval or a continuation (« non merci », « non
#   c'est parfait », « non, continue », « non plus », « non mais explique … », "no worries", "no, go ahead"); after
#   an answer that asked the user a question (« Voulez-vous que je l'envoie ? »), it answers that question instead;
# * STRONG: words that say the answer is wrong whatever came before (« pas du tout », « ce n'est pas ça », « je
#   parlais de … », « tu te trompes », « hors sujet, … », "I meant …", "that's not what I asked", "wrong topic").
_OK = (r"[\s,.!;:-]*(?:merci|thanks?|thank\s+you|no\s+problem|problem|prob\b|worr(?:y|ies)|pas\s+(?:besoin|de\s+souci|"
       r"de\s+probl[eè]me|encore|maintenant|pour\s+l['’]instant|aujourd)|plus\b|mais\b|but\b|rien\b|nothing\b|"
       r"(?:c['’]est|c\s+|[çc]a|that['’]?s|thats|it['’]?s|its|this\s+is|tout\s+(?:est|va)|all)\s*(?:est\s+|is\s+|me\s+)?"
       r"(?:bon|bien|parfait|nickel|top|super|ok|okay|good|great|fine|perfect|excellent|clair|tout|all|va|ira|correct|"
       r"exact|juste)\b|all\s+good|good\b|fine\b|perfect|parfait|nickel|ok\b|okay|continue|poursui|vas[- ]y|go\s+"
       r"(?:ahead|on)|keep\s+going|carry\s+on|tu\s+peux|you\s+can|envoie|send\b|d['’]accord|je\s+(?:suis|n['’]ai|veux\s+"
       r"bien)|not\s+(?:yet|now|today|for\s+now|needed|necessary)|i['’]?m\s+(?:good|fine|ok))")
LEAD = re.compile(r"^\W*(?:non|nan|nope|no|nah)\b(?!-)(?!" + _OK + ")", re.I)
STRONG = re.compile(
    r"^\W*(?:pas\s+(?:dut?\s+tout|[çc]a|celle-l[àa]|celui-l[àa])\b|faux\s*(?:[,.!;:]|$)|wrong\b(?!\s+with)|"
    r"not\s+(?:at\s+all|that|this|it)\b(?!\s+(?:bad|much|many|hard|important|big|good|often|really|now|yet)))|"
    r"\bce\s+n['’]est\s+pas\s+(?:[çc]a|cela|le\s+bon|la\s+bonne|les\s+bon(?:ne)?s|ce\s+que)\b|"
    r"\bc['’]est\s+pas\s+(?:[çc]a|le\s+bon|la\s+bonne|ce\s+que)\b|"
    r"\b(?:le|la|les)\s+bon(?:ne)?s?\s+(?:sujet|directive|texte|loi)\b|"
    r"\bje\s+(?:parlais\s+(?:de|du|des|d['’])|voulais\s+(?:dire|parler)\b(?!\s+(?:merci|bonjour|au\s+revoir)))|"
    r"\btu\s+(?:te\s+trompes|t['’]es\s+tromp[ée]|as\s+tort|confonds)|\bmauvais(?:e)?\s+(?:sujet|directive|texte|"
    r"r[ée]ponse|personne|entreprise)|(?:^\W*|\bc['’]est\s+(?:compl[eè]tement\s+|totalement\s+)?)hors[- ]sujet\b(?!\s*:)|"
    r"\b(?:i\s+meant\b|i\s+was\s+talking\s+about|that['’]?s\s+not\s+(?:it|what|the\s+right)\b|"
    r"you\s+(?:got\s+it\s+wrong|are\s+wrong|confused)|wrong\s+(?:one|topic|subject|directive|answer|person)\b)",
    re.I,
)
# « non » / "no" alone (with its punctuation): a rejection that names nothing new
BARE = re.compile(r"^\W*(?:non|nan|nope|no|nah|pas\s+[çc]a|faux|wrong|not\s+(?:that|it))\W*$", re.I)


def _norm(text: str) -> str:
    return " ".join((text or "").split())[:400]


def rejects(text: str) -> bool:
    """The message reads like a rejection of the previous answer (a hint for the router and the final check),
    whatever the previous answer was; ``correction_turn`` reads it against that answer."""
    t = _norm(text)
    return bool(LEAD.match(t) or STRONG.search(t))


def asked(answer: str) -> bool:
    """The answer ends on a question to the user (« Voulez-vous que je l'envoie ? »): a « non » answers it."""
    lines = [x.strip() for x in (answer or "").strip().splitlines() if x.strip()]
    return bool(lines) and bool(re.search(r"\?[\s)»\"*_]*$", lines[-1]))


def bare(text: str) -> bool:
    """« non », "no", « pas ça »: a rejection that says nothing about what was meant."""
    return bool(BARE.match(" ".join((text or "").split())))


def _last_assistant(history) -> dict:
    return next((m for m in reversed(list(history or [])) if isinstance(m, dict) and m.get("role") == "assistant"
                 and (m.get("content") or m.get("memo"))), {})  # fmt: skip


_TOOLS_PART = re.compile(r"(?:outils|tools)\s*:\s*(?P<body>[^|\]]+)")
_CALL = re.compile(r"(?P<tool>[a-z_]{3,40})(?:\s+«\s*(?P<key>[^»]*?)\s*»)?")


def previous_calls(history) -> set[tuple[str, str]]:
    """The previous turn's tool calls as (tool, folded key argument): the server's memo, never the model's text."""
    last = _last_assistant(history)
    text = str(last.get("memo") or "") + "\n" + str(last.get("content") or "")
    out: set[tuple[str, str]] = set()
    for m in _TOOLS_PART.finditer(text):
        for part in m.group("body").split(" ; "):
            c = _CALL.match(part.strip())
            if c:
                out.add((c.group("tool"), key(c.group("key") or "")))
    return out


def key(value: str) -> str:
    """A call's key argument, folded (accents, case, punctuation): « Directive Pay Gap » meets « directive pay gap »."""
    return " ".join(re.findall(r"[a-z0-9]+", cc.fold(str(value or ""))))[:80]


def call_key(name: str, args: dict) -> tuple[str, str]:
    """(tool, folded key) of a call, as the memo writes it (history.memo: query, url, path, title, subject, name)."""
    a = args if isinstance(args, dict) else {}
    k = a.get("query") or a.get("url") or a.get("path") or a.get("title") or a.get("subject") or a.get("name") or ""
    return name, key(str(k))


# the calls whose result is the rejected answer's material (what was looked up): a search, a page, an encyclopedic
# card. Any other tool (get_weather, convert_currency, draft_email …) is the user's own request done again with new
# arguments the memo does not record (« non, plutôt à Lyon », « non, fais-le plus court »): never refused as a replay
RESEARCH = frozenset({"web_search", "read_page", "lookup_entity"})


def replays(name: str, args: dict, before: set[tuple[str, str]]) -> bool:
    """This call is a lookup the previous (rejected) turn already made: same research tool, same non-empty key."""
    tool, k = call_key(name, args)
    return tool in RESEARCH and bool(k) and (tool, k) in before


def previous_answer(history) -> str:
    """The previous answer's text, without the server's memo."""
    text = str(_last_assistant(history).get("content") or "")
    cut = min([i for i in (text.find("[Mémo de ce tour —"), text.find("[Memo of this turn —")) if i >= 0] or
              [len(text)])  # fmt: skip
    return text[:cut].strip()


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", cc.fold(text or "")))


def similar(a: str, b: str, threshold: float = 0.9) -> bool:
    """The two answers say the same thing (token Jaccard ≥ ``threshold``): a replay, never delivered twice."""
    x, y = _tokens(a), _tokens(b)
    if len(x) < 4 or len(y) < 4:
        return (a or "").strip() == (b or "").strip() and bool((a or "").strip())
    return len(x & y) / len(x | y) >= threshold


def correction_turn(text: str, history) -> bool:
    """This message rejects a substantive previous answer: there is one, and the words read like a rejection of it,
    a leading « non » only when that answer did not ask the user a question (« Voulez-vous que je l'envoie ? »
    then « non, fais-le plus court » is an answer, not a correction)."""
    prev = previous_answer(history)
    if not prev:
        return False
    t = _norm(text)
    return bool(STRONG.search(t)) or (bool(LEAD.match(t)) and not asked(prev))


def subject_words(text: str) -> str:
    """What the correction names, without its « non, pas du tout, c'est … » lead (« l'analyse du pay gap entre
    employés c'est une directive européenne »): the user's own words, '' when it names nothing."""
    t = " ".join((text or "").split())
    t = re.sub(r"^\W*(?:(?:non|nan|nope|no|nah|pas\s+dut?\s+tout|pas\s+[çc]a|faux|wrong|not\s+at\s+all)\b[\s,.!;:]*)+",
               "", t, flags=re.I)  # fmt: skip
    t = re.sub(r"^(?:c['’]est|c['’][ée]tait|je\s+parlais\s+d[eu']?|je\s+voulais\s+dire|i\s+meant|i\s+mean|"
               r"it['’]?s\s+about|it\s+was)\s*", "", t, flags=re.I)  # fmt: skip
    return t.strip(" ,.;:!?")[:120]


NUDGE = {
    "fr": ("L'utilisateur rejette la réponse précédente : ses sources et son entité ne portent pas sur ce qu'il "
           "demande. Réécris une requête de recherche autonome à partir de toute la conversation et de sa correction "
           "(nom officiel, terme dans sa langue, sans reprendre l'entité écartée ni la requête précédente), cherche "
           "avec web_search, puis réponds avec ce que tu trouves. Si sa correction ne dit pas ce qu'il veut, pose UNE "
           "question courte et précise. Ne parle jamais d'« éléments fournis » ni de « requête »."),
    "en": ("The user rejects the previous answer: its sources and entity are not about what they ask. Rewrite a "
           "standalone search query from the whole conversation and their correction (official name, the term in "
           "their language, without the rejected entity or the previous query), search with web_search, then answer "
           "with what you find. If the correction does not say what they want, ask ONE short, precise question. "
           "Never mention \"provided elements\" or a \"query\"."),
}
REPLAYED = {
    "fr": ("Erreur : {tool} a déjà été appelé avec ces arguments au tour précédent, et l'utilisateur a rejeté la "
           "réponse qui en est sortie. N'appelle plus cette requête : réécris-en une autre, autonome, d'après la "
           "conversation et la correction de l'utilisateur, ou pose-lui UNE question courte."),
    "en": ("Error: {tool} was already called with these arguments in the previous turn, and the user rejected the "
           "answer it led to. Do not call it again: write another, standalone query from the conversation and the "
           "user's correction, or ask them ONE short question."),
}


OFF_TOPIC = {
    "fr": ("Les résultats de ce tour ne portent pas sur ce que l'utilisateur demande. Réécris une requête de recherche "
           "autonome à partir de la conversation (nom officiel, terme dans sa langue, autre formulation que la "
           "précédente), cherche avec web_search, puis réponds avec ce que tu trouves, sources citées. Ne parle jamais "
           "d'« éléments fournis » ni de « requête »."),
    "en": ("This turn's results are not about what the user asks. Rewrite a standalone search query from the "
           "conversation (official name, the term in their language, a different wording from the previous one), "
           "search with web_search, then answer with what you find, sources cited. Never mention \"provided "
           "elements\" or a \"query\"."),
}


def nudge(lang: str, rejected: bool = True) -> str:
    """The one reminder of a correction turn (``rejected``) or of an answer that gave up on off-topic results."""
    return (NUDGE if rejected else OFF_TOPIC)["en" if lang == "en" else "fr"]


def replayed(tool: str, lang: str) -> str:
    return REPLAYED["en" if lang == "en" else "fr"].format(tool=tool)


def _first_ask(history) -> str:
    """The first user request of the conversation (what the correction corrects), the user's own words."""
    return next((" ".join(str(m.get("content") or "").split()) for m in list(history or [])
                 if isinstance(m, dict) and m.get("role") == "user" and str(m.get("content") or "").strip()), "")


def _last_named(history) -> str:
    """What the user's latest earlier correction named (« l'analyse du pay gap entre employés … »), for a bare
    « non » that names nothing itself."""
    for m in reversed(list(history or [])):
        if isinstance(m, dict) and m.get("role") == "user":
            t = str(m.get("content") or "")
            if rejects(t) and not bare(t) and subject_words(t):
                return subject_words(t)
    return ""


def clarify(request: str, history, lang: str, rejected: bool = True) -> tuple[str, list[dict]]:
    """The honest ending of a turn where nothing new could be found (a rejected answer replayed, or « not enough in
    the provided elements » twice): one short, confident question and 2-3 chips made of the user's own words — what
    their correction named, their first request searched again. Never the internal sentence, never a replay, nothing
    invented. ``rejected``: the user rejected the previous answer (else the request simply found no source)."""
    en = lang == "en"
    named = "" if bare(request) else subject_words(request) if rejected else ""
    named = named or (_last_named(history) if rejected else "")
    first = _first_ask(history)[:90] if rejected else " ".join((request or "").split())[:90]
    chips: list[dict] = []
    if named:
        chips.append({"label": named[:42].rstrip() + ("…" if len(named) > 42 else ""),
                      "prompt": f"Search the web for: {named}" if en else f"Cherche sur le web : {named}"})
    if first and not fold_eq(first, named):
        chips.append({"label": "Search my request again" if en else "Relancer ma demande",
                      "prompt": (f"Search again, with a different query, for: {first}" if en else
                                 f"Refais la recherche, avec une autre requête, pour : {first}")})  # fmt: skip
    chips.append({"label": "Short answer, no search" if en else "Réponse courte, sans recherche",
                  "prompt": "Answer my request directly in a few lines, without searching the web." if en else
                            "Réponds à ma demande directement, en quelques lignes, sans recherche en ligne."})  # fmt: skip
    if not rejected:
        text = ("I found no source that answers this precisely. Do you have an official name, a reference or a few "
                "keywords? I search again right away." if en else
                "Je n'ai pas trouvé de source qui réponde précisément. Avez-vous un nom officiel, une référence ou "
                "quelques mots-clés ? Je relance la recherche aussitôt.")  # fmt: skip
    elif named:
        text = (f"Understood, the previous sources were not about what you asked. To aim right: do you have the "
                f"official name or reference? Otherwise I search again on \"{named}\"." if en else
                "Compris, les sources précédentes ne portaient pas sur ce que vous demandez. Pour viser juste : "
                f"avez-vous le nom officiel ou la référence ? Sinon, je relance la recherche sur « {named} ».")  # fmt: skip
    else:
        text = ("Understood, that was not it. What exactly do you mean? A name, an official reference or a few "
                "keywords are enough, and I search again." if en else
                "Compris, ce n'était pas ça. Que cherchez-vous exactement ? Un nom, une référence officielle ou "
                "quelques mots-clés suffisent, et je relance la recherche.")  # fmt: skip
    return text, chips[:3]


def fold_eq(a: str, b: str) -> bool:
    return key(a) == key(b)
