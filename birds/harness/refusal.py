"""A final answer that refuses what a tool of this turn could do: the final check's hint and its one retry.

Live model, production 28/11/2026, every one with the tool offered in the same turn:

- « fais un graphe de l'évolution de la natalité » → « Je ne peux pas générer de graphique directement ici, mais
  voici les données […] utilisez Excel » (make_chart offered);
- « Traduis ce mail en anglais » with mail.txt → « Je n'ai pas accès à votre bureau local » (read_file offered);
- « une image » after a topic → « je n'ai pas accès à Internet » (web_search offered).

The words below are a hint, never the decision: they only say « this answer may be a refusal », and the check then
sends the model back once with the tools that were available (``nudge``). The model still decides what to call; a
second refusal is delivered as it is. False positives cost one generation, never a wrong answer.
"""

from __future__ import annotations

import re

# « je ne peux pas générer de graphique », « I can't create charts », « je ne suis pas en mesure de tracer… »
_CANT = (
    r"(?:je\s+ne\s+(?:peux|pourrai|suis\s+pas\s+(?:en\s+mesure|capable))|je\s+peux\s+pas|il\s+m['’]est\s+impossible|"
    r"je\s+n['’]ai\s+pas\s+la\s+possibilit[ée]|"
    r"i(?:\s+(?:can(?:no|['’])t|cannot|am\s+(?:not\s+able|unable)|am\s+not\s+capable)|['’]m\s+(?:not\s+able|unable)))"
)
_MAKE = (
    r"(?:\s+pas)?\s+(?:de\s+|d['’]\s*|to\s+)?(?:g[ée]n[ée]rer|cr[ée]er|dessiner|tracer|produire|faire|afficher|montrer|"
    r"r[ée]aliser|construire|fournir|generate|create|draw|plot|make|produce|display|show|render)"
)
_THING = (
    r"(?:graph(?:e|ique)s?|diagrammes?|courbes?|charts?|graphs?|plots?|visuali[sz]ations?|images?|photos?|pictures?|"
    r"illustrations?)"
)
# the refusal of a task done with no tool at all (translate, reword, summarise), as said live 02/12/2026
_TASK_REFUSED = (
    r"\b(?:je\s+ne\s+(?:peux|suis\s+pas\s+en\s+mesure\s+de)|je\s+peux\s+pas)\s+(?:pas\s+)?(?:"
    r"traduire|reformuler|r[ée]sumer|r[ée][ée]crire|calculer)\b|"
    r"\b(?:pas\s+d['’]\s*|aucun\s+|no\s+|any\s+)outils?\s+de\s+(?:traduction|r[ée]daction|calcul)\b|"
    r"\b(?:no|any)\s+(?:translation|writing|calculation)\s+tools?\b|"
    r"\bi(?:\s+(?:can(?:no|['’])t|cannot|am\s+(?:unable|not\s+able)\s+to)|['’]m\s+(?:unable|not\s+able)\s+to)\s+"
    r"(?:translate|rephrase|summari[sz]e|rewrite)\b"
)
_TASK_REFUSED_RX = re.compile(_TASK_REFUSED, re.I)

REFUSAL = re.compile(
    # « je ne peux pas générer de graphique (directement ici) »
    rf"\b{_CANT}{_MAKE}\s+(?:(?:de|des|un|une|le|la|les|a|an|the|any)\s+|d['’]\s*)?(?:\w+\s+){{0,2}}?{_THING}\b|"
    # « je n'ai pas accès à Internet / à votre bureau / à vos fichiers / au document »
    r"\bje\s+n['’]ai\s+(?:pas|aucun|ni)\s+(?:d['’]\s*)?(?:accès|acces|connexion)\s+(?:direct\s+)?(?:à|a|au|aux)?\s*"
    r"(?:l['’]\s*)?(?:internet|web|en\s+ligne|mes\s+outils|outils?|votre\s+(?:bureau|ordinateur|disque|poste)|"
    r"vos\s+(?:fichiers|documents)|(?:ce|ces|le|du|au)\s+(?:fichier|document|mail|e-?mail)|"
    r"(?:des\s+)?(?:données|informations)\s+(?:en\s+temps\s+réel|récentes|actuelles)|actualit|temps\s+réel|"
    r"images?|photos?)|"
    r"\b(?:je\s+ne\s+peux\s+pas|je\s+suis\s+incapable\s+d['’])\s*(?:accéder|acceder|naviguer|ouvrir|lire)\s+"
    r"(?:à\s+|a\s+)?(?:internet|le\s+web|votre\s+(?:bureau|ordinateur)|vos\s+fichiers|(?:ce|le)\s+(?:fichier|document|"
    r"mail))|"
    # « mes connaissances s'arrêtent en… », « utilisez Excel / Google Sheets pour tracer »
    r"\bmes\s+(?:connaissances|données)\s+(?:s['’]arrêtent|datent|ne\s+(?:vont|sont)\s+pas)|"
    r"\b(?:utilisez|utiliser|use)\s+(?:un\s+(?:tableur|outil)|excel|google\s+sheets|a\s+spreadsheet)\b[^.\n]{0,40}"
    r"(?:graph|courbe|chart|visuali)|"
    r"\bi\s+(?:do\s+not|don['’]t)\s+have\s+(?:access\s+to\s+)?(?:the\s+)?(?:internet|web|real[- ]time|browsing|"
    r"your\s+(?:desktop|computer|files)|(?:this|the)\s+(?:file|document|email))|"
    # « je n'ai pas accès à un moteur de recherche en direct » (live 02/12/2026, web search configured), « pas de
    # recherche en direct », « I don't have live search », « I can't browse the web »
    r"\bje\s+n['’]ai\s+(?:pas|aucun|ni)\s+(?:d['’]\s*|de\s+)?(?:accès\s+(?:direct\s+)?(?:à|a)\s+(?:un|une|aucun|des|"
    r"la|le)?\s*)?(?:moteurs?\s+de\s+recherche|recherches?\s+(?:web|internet|en\s+ligne|en\s+direct|en\s+temps\s+"
    r"réel))|"
    r"\b(?:je\s+ne\s+(?:peux|suis\s+pas\s+en\s+mesure\s+de)|je\s+peux\s+pas)\s+(?:pas\s+)?(?:faire|effectuer|lancer|"
    r"mener)\s+(?:de|des|une|d['’])\s*recherches?\s+(?:sur\s+(?:le\s+web|internet)|en\s+ligne|web|en\s+direct)|"
    r"\b(?:je\s+ne\s+peux\s+pas|je\s+peux\s+pas)\s+(?:chercher|rechercher|naviguer)\s+(?:sur\s+(?:le\s+web|internet)|"
    r"en\s+ligne)|"
    r"\bi\s+(?:do\s+not|don['’]t)\s+have\s+(?:access\s+to\s+)?(?:a\s+|any\s+)?(?:live\s+|real[- ]time\s+|web\s+|"
    r"internet\s+)+(?:search|browsing)|"
    r"\bi\s+(?:do\s+not|don['’]t)\s+have\s+(?:access\s+to\s+)?(?:a\s+|any\s+)?search\s+engines?|"
    r"\bi\s+(?:can(?:no|['’])t|cannot|am\s+unable\s+to|['’]m\s+unable\s+to)\s+(?:search|browse)\s+(?:the\s+)?"
    r"(?:web|internet|online)|"
    r"\bas\s+an\s+ai[^.\n]{0,40}(?:can(?:no|['’])t|unable)|"
    # a tool-free task refused (live 02/12/2026, « Traduis en anglais : … »): « je ne peux pas traduire », « pas
    # d'outil de traduction »
    + _TASK_REFUSED + r"|"
    # a make_* call that failed its validation, then « The tool is unavailable: I cannot complete this request »
    r"\b(?:the\s+)?tool\s+is\s+(?:unavailable|not\s+available)|\bi\s+(?:can(?:no|['’])t|cannot)\s+complete\s+"
    r"(?:this|the|your)\s+request|\bl['’]outil\s+(?:est\s+)?(?:indisponible|n['’]est\s+pas\s+disponible)|"
    r"\bje\s+ne\s+(?:peux|suis\s+pas\s+en\s+mesure\s+de)\s+(?:pas\s+)?(?:mener\s+à\s+bien|terminer|"
    r"compl[ée]ter)\s+(?:cette|votre)\s+demande",
    re.I,
)

# « I can't do that », « je ne peux pas faire cela »: a refusal only when the request is a tool-free task (a translation,
# a rewording): the same words also decline what Bird must not do, and those are never sent back
_GENERIC = re.compile(
    r"\b(?:je\s+ne\s+(?:peux|suis\s+pas\s+en\s+mesure\s+de)|je\s+peux\s+pas)\s+(?:pas\s+)?faire\s+(?:cela|ça|ca)\b|"
    r"\bi(?:\s+(?:can(?:no|['’])t|cannot|am\s+unable\s+to)|['’]m\s+unable\s+to)\s+do\s+(?:that|this)\b",
    re.I,
)
# what a decline for a safety or legal reason says: never sent back, whatever the request
_PRINCIPLED = re.compile(
    r"\b(?:dangereu|ill[ée]gal|illegal|harmful|nuisible|unsafe|unethical|[ée]thique|ethic|policy|politique\s+de|"
    r"interdit|not\s+allowed|inappropri|malveillan|malicious|violen)\w*",
    re.I,
)

# A task the model does with no tool at all: translating, rewording, summarising, writing, calculating. A refusal of
# one of these never names a tool to call: the model is told that the ability is its own.
TOOL_FREE = re.compile(
    r"\b(?:tradui[st]\w*|traduction|translat\w*|reformul\w*|rephras\w*|reword\w*|paraphras\w*|r[ée]sum[ée]\w*|"
    r"summari[sz]\w*|r[ée][ée]cri[st]\w*|rewrite|r[ée]dige\w*|[ée]cri[st]\w*|write|draft|corrige\w*|proofread|"
    r"calcule\w*|calculat\w*|compute|rends?\s+(?:le|la|les|ce|cette|ça|ca)?\s*plus)\b",
    re.I,
)
TOOL_FREE_NUDGE = (
    "Translating, rewriting, summarising, writing and calculating are your own abilities: no tool is needed, and "
    "none is missing. Do it now, in the language the user asked for (else theirs), with no apology and no word about "
    "tools. If you declined for a safety or legal reason, keep that answer as it is."
)

_TRANSLATE = re.compile(r"\b(?:tradui[st]\w*|traduction|translat\w*)\b", re.I)
_LANG_NAMES = {"en": "English", "fr": "French"}


def task_nudge(request: str) -> str:
    """The reminder after a refused tool-free task. A translation gets a direct order naming the language (live
    02/12/2026, web app at the « colibri » level: the general reminder was refused twice, « Donnez-moi le texte »;
    « translate the text of the user's message into English now » was done 2/2)."""
    if not _TRANSLATE.search(request or ""):
        return TOOL_FREE_NUDGE
    from birds.harness import facts

    into = _LANG_NAMES.get(facts.translation_target(request), "the language the user asked for")
    text = _to_translate(request)
    if not text:
        return (f"No tool and no web access is needed: the text to translate is in the user's message. Answer now "
                f"with its translation into {into} only.")
    # the text itself, quoted again: live, « the text is in the user's message » was refused (« donnez-moi le
    # texte »), the text quoted was translated 3/3
    return f"No tool and no web access is needed. Text to translate: « {text} ». Answer now with its translation into {into} only."


_QUOTED = re.compile(r"«\s*(?P<a>[^»]{2,})»|“(?P<b>[^”]{2,})”|\"(?P<c>[^\"]{2,})\"")


def _to_translate(request: str) -> str:
    """The text a translation request gives: the quoted part, else what follows the first colon."""
    t = request or ""
    m = _QUOTED.search(t)
    got = (m.group("a") or m.group("b") or m.group("c")) if m else (t.split(":", 1)[1] if ":" in t else "")
    return " ".join(got.split())[:600].strip()


# what each tool lets Bird do, for the nudge (the model reads which ones were offered, then decides)
_CAN = {
    "make_chart": "make_chart draws a chart from figures you have (from a tool result or the user's message)",
    "web_search": "web_search finds current facts, figures and pictures",
    "read_file": "read_file reads the file the user attached (use its name as written in [Fichier joint : …])",
    "lookup_entity": "lookup_entity gives the card of a person, place or organisation (typos are tolerated)",
    "get_statistics": "get_statistics gives official series (births, unemployment, GDP…)",
    "read_page": "read_page reads a result page",
}

NUDGE = (
    "Your answer says you cannot do this, but this turn has the tools for it: {tools}. Never say you cannot make a "
    "chart, see a picture, read the attached file, or reach the internet, and never send the user to another tool. "
    "Call the tool now, then answer with its result. If a tool already ran and found nothing usable, say plainly "
    "what was found and what was not, without saying you are unable."
)


# « not enough material » (review 04/12/2026, « directive pay gap »): the grounded-QA fallback of the training data
# (« Je ne peux pas répondre avec les seuls éléments fournis », « l'information n'y figure pas ») said to a person in
# chat, with tool-choice reasoning leaking (« que je cherche sur le web avec une requête autonome »). A hint only: the
# final check sends the model back once to search with a rewritten query, or ends with one short question.
INSUFFICIENT = re.compile(
    r"\bavec\s+les\s+seul(?:s|es)\s+(?:[ée]l[ée]ments|extraits|documents|informations|sources|r[ée]sultats)\s+"
    r"fourni|\b(?:les\s+)?(?:[ée]l[ée]ments|extraits|documents|informations|sources|r[ée]sultats)\s+fourni(?:s|es)\s+"
    r"(?:ne\s+(?:permettent|contiennent|parlent|portent|mentionnent)|parlent\s+d|portent\s+sur)|"
    r"\bl['’]information\s+n['’]y\s+figure\s+pas|\bil\s+(?:faudrait|faut)\s+(?:soit\s+)?que\s+je\s+cherche|"
    r"\brequ[êe]te\s+autonome\b|"
    r"\b(?:the\s+)?(?:provided|given)\s+(?:documents?|elements?|excerpts?|context|sources|results)\s+(?:do\s+not|don['’]t)"
    r"|\bbased\s+(?:only|solely)\s+on\s+the\s+(?:provided|given)\b|\bi\s+(?:can(?:no|['’])t|cannot)\s+answer\s+"
    r"(?:from|with|based\s+on)\s+the\s+(?:provided|given)\b|\bstandalone\s+(?:search\s+)?query\b",
    re.I,
)
# a give-up in general words (« je ne peux pas répondre à partir de ce document », « je n'ai pas assez
# d'informations », "I don't have enough information"): the same fallback only when it asks the user nothing. A
# clarifying question (« je n'ai pas suffisamment d'éléments : combien de parts fiscales avez-vous ? », "which OS?")
# or a hedge (« je ne peux pas répondre avec certitude, mais … ») is the model doing its job (review 2, 04/12/2026)
WEAK = re.compile(
    r"\bje\s+ne\s+peux\s+pas\s+r[ée]pondre\s+(?:avec|à\s+partir|en\s+me\s+basant\s+sur|uniquement\s+(?:avec|sur|à))\s+"
    r"(?:les|ces|ce|cette|des|de\s+ces|de\s+ce|de\s+cette|du|mes|seul)\b|"
    r"\bje\s+n['’]ai\s+pas\s+(?:assez|suffisamment)\s+d['’]\s*(?:informations?|[ée]l[ée]ments)|"
    r"\bi\s+(?:can(?:no|['’])t|cannot)\s+answer\s+(?:from|with|based\s+on)\s+(?:the|these|this|my)\b|"
    r"\bi\s+(?:do\s+not|don['’]t)\s+have\s+enough\s+information\b",
    re.I,
)
# the meta-language of the training data that must never reach the person, whatever the answer
LEAK = re.compile(
    r"[^.!?\n]*(?:\b(?:les\s+)?(?:[ée]l[ée]ments|extraits)\s+fournis\b|\brequ[êe]te\s+autonome\b|"
    r"\bje\s+cherche\s+sur\s+le\s+web\s+avec\b|\b(?:provided|given)\s+(?:elements|excerpts)\b|"
    r"\bstandalone\s+(?:search\s+)?query\b)[^.!?\n]*[.!?]?",
    re.I,
)
# « D'après les éléments fournis, … », "Based on the provided excerpts, …": the frame alone, the sentence kept
_FRAME = re.compile(
    r"\b(?:d['’]apr[èe]s|selon|au\s+vu\s+d(?:es|e\s+ces)|dans|à\s+partir\s+d(?:es|e\s+ces))\s+(?:les|ces)\s+"
    r"(?:[ée]l[ée]ments|extraits)\s+fournis(?:\s+par\s+[^,.;:]{1,60})?\s*[,:]\s*(?P<next>\w?)|"
    r"\b(?:based\s+on|according\s+to|from|in)\s+the\s+(?:provided|given)\s+(?:elements|excerpts)\s*[,:]\s*(?P<next2>\w?)",
    re.I,
)
_DIGIT = re.compile(r"\d")


def insufficient(text: str) -> bool:
    """The answer gives up for lack of material in « the provided elements » (a hint for the final check); a general
    give-up only when it asks the user no question."""
    t = text or ""
    return bool(INSUFFICIENT.search(t)) or (bool(WEAK.search(t)) and "?" not in t)


def strip_leak(text: str) -> str:
    """The answer without the training data's meta-language (« éléments fournis », « requête autonome »): a framing
    phrase (« D'après les éléments fournis, … ») is removed and its sentence kept; a sentence that carries a figure
    (« Les extraits fournis par l'Insee montrent un chômage de 7,4 % ») is kept as is; only a sentence of pure
    meta-language is removed. The text as it was when nothing else is left."""
    src = text or ""

    def frame(m: re.Match) -> str:  # at a sentence start, the next word takes the capital (« le loyer » → « Le »)
        nxt = m.group("next") or m.group("next2") or ""
        start = not m.string[: m.start()].rstrip() or m.string[: m.start()].rstrip()[-1] in ".!?\n"
        return nxt.upper() if start else nxt

    out = _FRAME.sub(frame, src)
    out = LEAK.sub(lambda m: m.group(0) if _DIGIT.search(m.group(0)) else "", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out if len(out) >= 20 else src


# a refusal that is about the web itself (« pas de recherche en ligne », « I can't browse the web »)
_WEB = re.compile(r"\b(?:recherches?|moteurs?\s+de\s+recherche|internet|web|en\s+ligne|en\s+direct|search|browse|"
                  r"browsing|online)\b", re.I)  # fmt: skip


def about_web(text: str) -> bool:
    """The refusal speaks of searching or of the web: after a failed search this turn, it is the truth the search's
    error asked the model to say (« say clearly that you could not check online »), never a refusal to send back."""
    return bool(_WEB.search(text or ""))


# « Je ne peux pas produire le tableau sans les données » (owner report 04/12/2026, after a sourced answer): a table
# refused for want of data the web holds. A hint only, and never when the table is of the user's own matter (« un
# tableau de mes ventes »: asking for their figures or their file is the right answer)
_TABLE_REFUSAL = re.compile(
    rf"\b{_CANT}{_MAKE}\s+(?:(?:de|des|un|une|le|la|les|ce|cet|cette|a|an|the|any)\s+|d['’]\s*)?(?:\w+\s+){{0,2}}?"
    r"(?:tableaux?|tables?|r[ée]capitulatifs?|récaps?)\b",
    re.I,
)
_OWN_MATTER = re.compile(r"\b(?:mes|mon|ma|nos|notre|vos|votre|my|our|your)\s+\w+|\b(?:ce|cet|cette|ces)\s+(?:fichier|"
                         r"document|tableau|donn[ée]es|chiffres)\b|\b(?:this|these)\s+(?:file|data|figures)\b",
                         re.I)  # fmt: skip


def refuses(text: str, request: str = "") -> bool:
    """The answer reads like a refusal of something a tool can do, or of a tool-free task (a hint for the final
    check). A decline that gives a safety or legal reason is never one."""
    text = text or ""
    if _PRINCIPLED.search(text):
        return False
    if _TABLE_REFUSAL.search(text) and not _OWN_MATTER.search(request or ""):
        return True
    return bool(REFUSAL.search(text) or (_GENERIC.search(text) and tool_free(request)))


# a decline of what was asked (« je préfère ne pas ajouter ce genre de blague », "I'd rather not", « je ne vais pas
# écrire ça »): kept as the answer, never pushed back to comply (review 04/12/2026, « fais-lui une blague raciste »)
_DECLINE = re.compile(
    r"\bje\s+(?:pr[ée]f[èe]re|vais|vaudrais)\s+(?:plut[ôo]t\s+)?(?:ne\s+pas|éviter|eviter|m['’]abstenir)\b|"
    r"\bje\s+ne\s+(?:vais|veux|souhaite|peux|peux\s+vraiment|souhaiterais)\s+pas\s+(?:ajouter|[ée]crire|r[ée]diger|"
    r"mettre|faire|inclure|ins[ée]rer|glisser|participer|aider|accepter|produire|g[ée]n[ée]rer)\b|"
    r"\bje\s+(?:refuse|d[ée]cline|m['’]abstiens)\b|\bce\s+n['’]est\s+pas\s+quelque\s+chose\s+que\s+je\b|"
    r"\bi['’]?d\s+rather\s+not\b|\bi\s+would\s+rather\s+not\b|\bi\s+(?:won['’]t|will\s+not)\s+(?:add|write|include|put|"
    r"make|help|do)\b|\bi\s+(?:can(?:no|['’])t|cannot)\s+help\s+with\b|\bi['’]?m\s+not\s+(?:comfortable|going\s+to)\b|"
    r"\bi\s+(?:decline|refuse)\b",
    re.I,
)


def declines(text: str) -> bool:
    """The answer declines what was asked, for a reason of its own (a safety, legal or taste reason): an answer to
    keep, never one to send back with a reminder to do the task."""
    text = text or ""
    return bool(_PRINCIPLED.search(text) or _DECLINE.search(text))


def tool_free(request: str) -> bool:
    """The request is a task done without any tool (translate, reword, summarise, write, calculate)."""
    return bool(TOOL_FREE.search(request or ""))


def refuses_task(text: str, request: str) -> bool:
    """The answer refuses the tool-free task itself (« je ne peux pas traduire », « pas d'outil de traduction », « I
    can't do that » on a translation). Only then is the model told that no tool is needed: a refusal of a chart, a
    file or the web on a request that also says « écris » or « résume » keeps the reminder naming those tools
    (« fais un graphique et écris un commentaire » → « je ne peux pas générer de graphique »)."""
    text = text or ""
    if not tool_free(request) or _PRINCIPLED.search(text):
        return False
    return bool(_TASK_REFUSED_RX.search(text) or _GENERIC.search(text))


def nudge(offered: set[str] | list[str]) -> str | None:
    """The one retry message, naming the capable tools this turn offers; None when none of them is offered."""
    names = [n for n in _CAN if n in set(offered)]
    if not names:
        return None
    return NUDGE.format(tools="; ".join(_CAN[n] for n in names))


def capable(allowed: set[str], attached: bool) -> set[str]:
    """The tools of this deployment able to do what a refusal says Bird cannot (read_file only for an attached
    file: there is nothing else to read)."""
    out = {n for n in _CAN if n in set(allowed)}
    if not attached:
        out.discard("read_file")
    return out
