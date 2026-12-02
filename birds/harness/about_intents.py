"""Bird's own facts (about_bird, birds/harness/tools/opendata/about.py): the hint and the guard around the model.

The router (the model) decides; this module is its hint, its fallback when the router is off, and the guard against
known false triggers (CLAUDE.md « le modèle décide, pas des regex »):

- ``about``: a confident reading of a clear ask about Bird itself — « qui t'a créé ? », « qui est Arthur Dubrou ? »,
  « c'est quoi Bird AI ? », « who made you? », « press contact for Bird ». Silent on everything else;
- ``cue``: the family's own words (Bird's names, « toi / you » as maker's object): a router call without one is made up;
- ``veto``: writing tasks that merely name Bird or Arthur Dubrou (« rédige un mail à Arthur Dubrou », « fais une
  présentation sur Bird AI »): the user writes about it, the card would stand in for the text.

Another Arthur, another founder (« qui est le fondateur de Mistral ? »), another « Bird » (the film, the scooter
company, a bird) never start it: scripts/bench_about.py and the trigger bench measure both sides. Pure functions.
"""

from __future__ import annotations

import re

from birds.harness.intents import Intent

_MADE = (r"(?:cr[ée]{2}e?s?|con[çc]ue?s?|d[ée]velopp[ée]e?s?|fabriqu[ée]e?s?|entra[îi]n[ée]e?s?|programm[ée]e?s?|"
         r"fait|faite|lanc[ée]e?s?|fond[ée]e?s?|invent[ée]e?s?|imagin[ée]e?s?|construit)")  # fmt: skip
# (never « réalisé »: « qui a réalisé Bird ? » asks for the film's director, Clint Eastwood)
_EN_MADE = r"(?:made|built|created|developed|trained|designed|programmed|founded|invented|launched|coded|engineered)"
_BIRD = r"(?:bird(?:\s+ai|\s+models?|\s+s\s*4b|\s+ia)?|askbird(?:\.io)?)"
_BIRD_CO = r"(?:bird\s+ai|bird\s+models?|bird\s+ia|askbird(?:\.io)?)"  # only Bird's (never « Bird » alone)
_DUBROU = r"(?:arthur\s+)?dubrou"
_ASK_WHO = (r"(?:qui\s+est|qui\s+c'est|c'est\s+qui|qui\s+[ée]tait|connais[- ]tu|tu\s+connais|vous\s+connaissez|"
            r"parle[- ]moi\s+(?:de|d')|pr[ée]sente[- ]moi|fiche\s+(?:sur|de)|who\s+is|who's|who\s+was|"
            r"do\s+you\s+know|tell\s+me\s+about|what\s+do\s+you\s+know\s+about)")  # fmt: skip
_ASK_WHAT = (r"(?:c'est\s+quoi|qu'est[- ]ce\s+que|qu'est\s+ce\s+que|qui\s+est|qui\s+sont|parle[- ]moi\s+(?:de|d')|"
             r"pr[ée]sente[- ]moi|fiche\s+(?:sur|de)|what\s+is|what's|who\s+is|who\s+are|tell\s+me\s+about)")  # fmt: skip

# FR, the user speaks to Bird: « qui t'a créé ? », « par qui as-tu été conçu ? », « qui est ton créateur ? »
_SELF_FR = re.compile(
    rf"\bqui\s+(?:t'a|vous\s+a)\s+(?:donc\s+|vraiment\s+)?{_MADE}(?:\s*\?|\s*$|\s+(?:bird|exactement|au\s+juste))|"
    rf"\b(?:par|de)\s+qui\s+(?:as[- ]tu|es[- ]tu|avez[- ]vous|êtes[- ]vous|tu\s+as|t'as)\s+(?:[ée]t[ée]\s+)?{_MADE}\b|"
    r"\bqui\s+(?:est|sont)\s+(?:ton|ta|tes|votre|vos)\s+(?:cr[ée]ateur|cr[ée]atrice|concepteur|conceptrice|"
    r"fondateur|fondatrice|fondateurs|d[ée]veloppeur|[ée]diteur|fabricant|cr[ée]ateurs|concepteurs|p[èe]re|papa)s?\b|"
    r"\bqui\s+(?:est|se\s+cache)\s+derri[èe]re\s+(?:toi|vous)\b|"
    rf"\b(?:quelle|quel)\s+(?:entreprise|soci[ée]t[ée]|bo[îi]te|startup|start-up|[ée]quipe|organisation)\s+"
    rf"(?:t'a|vous\s+a)\s+{_MADE}\b|"
    r"\b(?:tu\s+(?:es|viens)|vous\s+(?:[êe]tes|venez))\s+(?:d'o[uù]|de\s+quelle\s+(?:entreprise|soci[ée]t[ée]|bo[îi]te))|"
    r"\b(?:ton|votre)\s+(?:cr[ée]ateur|concepteur|fondateur|[ée]diteur)\s*\??$",
    re.I,
)
_SELF_EN = re.compile(
    rf"\bwho\s+(?:\w+\s+)?{_EN_MADE}\s+you\b(?!\s+(?:cry|feel|think|do|say|laugh|sad|happy|angry|so|that|this|"
    r"believe|want|like|smile|wonder|a|an|some|my|me|dinner|lunch|breakfast|coffee|tea|aware)\b)|"
    rf"\bwho\s+(?:are|is)\s+your\s+(?:creators?|makers?|developers?|founders?|authors?|publisher|company|team)\b|"
    r"\bwho(?:'s|\s+is)\s+behind\s+you\b|"
    rf"\b(?:which|what)\s+(?:company|team|organi[sz]ation|startup|firm)\s+(?:\w+\s+)?{_EN_MADE}\s+you\b|"
    rf"\bby\s+whom\s+(?:were|are)\s+you\s+{_EN_MADE}\b|\bwhere\s+do\s+you\s+come\s+from\b|"
    rf"\bwho\s+(?:\w+\s+)?{_EN_MADE}\s+bird(?:\s+ai|\s+models?)?\s*\??$",
    re.I,
)
# about Bird by name: « qui a créé Bird ? », « c'est quoi Bird AI ? », « fondateur de Bird AI », « qui est Arthur
# Dubrou ? », « contact presse de Bird »
_NAMED = re.compile(
    rf"\bqui\s+a\s+{_MADE}\s+{_BIRD}\s*(?:\?|$)|"
    rf"\b(?:fondateurs?|fondatrices?|cofondateurs?|co-fondateurs?|cr[ée]ateurs?|dirigeants?|patron|ceo|pdg|"
    rf"si[èe]ge|founders?|co-?founders?|headquarters|hq)\s+(?:de\s+|of\s+|d'|du\s+)?{_BIRD_CO}\b|"
    rf"\b{_BIRD_CO}(?:'s)?\s+(?:founders?|co-?founders?|headquarters|ceo)\b|"
    rf"^(?:{_ASK_WHAT})\s+(?:l'entreprise\s+|la\s+soci[ée]t[ée]\s+|la\s+startup\s+|the\s+company\s+)?{_BIRD_CO}\s*"
    r"(?:exactement|au\s+juste)?\s*\??$|"
    rf"^(?:{_ASK_WHAT})\s+bird\s+s\s*4b\s*\??$|"
    rf"^(?:{_ASK_WHO})\s*{_DUBROU}\s*\??$|^{_DUBROU}\s*\??$|"
    rf"\b(?:contact\s+(?:presse|m[ée]dia)|press\s+contact|attach[ée]\s+de\s+presse|media\s+contact)\s+"
    rf"(?:de\s+|of\s+|for\s+|chez\s+)?{_BIRD}\b|\b{_BIRD}(?:'s)?\s+press\s+contact\b|"
    rf"\bqui\s+(?:contacter|joindre)\s+(?:pour\s+la\s+presse\s+)?chez\s+{_BIRD_CO}\b",
    re.I,
)
# writing about Bird or to Arthur Dubrou: the user's text, never a card (« rédige un mail à Arthur Dubrou »)
_WRITE = re.compile(
    r"\b(?:r[ée]dige\w*|[ée]cri[st]\w*|pr[ée]pare\w*|fais|faites|g[ée]n[èe]re\w*|cr[ée]e[sz]?|traduis\w*|"
    r"r[ée]sume\w*|corrige\w*|reformule\w*|relis|write|draft|prepare|make|translate|summari[sz]e|rewrite|"
    r"proofread|compose|raconte\w*|invente\w*|imagine\w*|tell|sing|chante\w*)\b.{0,60}\b(?:mail|e-?mail|courriel|"
    r"lettre|letter|message|post|article|"
    r"pr[ée]sentation|diapo\w*|slides?|deck|document|docx|pptx|rapport|report|r[ée]sum[ée]|summary|note|"
    r"communiqu[ée]|press\s+release|tweet|linkedin|bio|biographie|biography|pitch|po[èe]mes?|po[ée]sie|(?:une|des)\s+histoires?|"
    r"contes?|chansons?|ha[ïi]kus?|blagues?|sketch|r[ée]cit|poems?|(?:a|short)\s+story|stories|songs?|jokes?|limericks?|essay|"
    r"dissertation|r[ée]daction)\b|"
    r"\b(?:mail|e-?mail|courriel|lettre|letter|message)\s+(?:[àa]|to|pour)\s+(?:arthur|m\.?\s+dubrou)\b|"
    r"\b(?:envoie|send|r[ée]ponds|reply|answer)\b",
    re.I,
)
# another « Bird »: the animal, the film, the scooter company, Twitter's bird, Charlie Parker's nickname
_OTHER_BIRD = re.compile(r"\b(?:un|une|a|the|le|les|des|this)\s+birds?\b|\bbirds?\s+(?:box|watching|rides?|"
                         r"global|scooters?|song|feeder|flu|of\s+prey)\b|\bbirdwatch|trottinettes?|scooters?|"
                         r"\bfilms?\b|\bmovie\b|eastwood|charlie\s+parker|\boiseaux?\b|twitter|larry|angry\s+birds|"
                         r"big\s+bird|early\s+bird|\bbirdie\b|\b(?:r[ée]alis\w*|direct\w*|tourn[ée]\w*)\s+(?:le\s+film\s+)?bird\b",
                         re.I)  # fmt: skip
_HOWTO = re.compile(r"^(?:comment|how\s+(?:do|to|can|should)|pourquoi|why)\b", re.I)
# « who made you cry? », « who made you a sandwich? », « qui t'a fait mal ? »: « made you » / « t'a fait » followed by
# what was done to the assistant, not by the end of the question (live 02/12: 5 such about_bird calls)
_DONE_TO_YOU = re.compile(
    rf"\b{_EN_MADE}\s+you\s+(?!(?:exactly|really|originally|first|then|again|in|at|by|and|or|bird|then)\b)[a-z]|"
    r"\b(?:t'a|vous\s+a)\s+(?:fait|rendu|donn[ée]|mis)\s+(?!(?:exactement|vraiment|au\s+juste|bird)\b)[a-zà-ÿ]",
    re.I,
)
# the family's own words: Bird's names, or the user asking the assistant who made it
CUE = re.compile(rf"\b{_BIRD}\b|\bdubrou\b|\b(?:t'a|vous\s+a)\s+{_MADE}|\b{_EN_MADE}\s+you\b|"
                 r"\b(?:ton|ta|tes|votre|vos)\s+(?:cr[ée]at|concept|fondat|d[ée]velopp|[ée]dit)|\b(?:par|de)\s+qui\s+(?:as|es|avez|[êe]tes|tu|t'as)\b|\byour\s+(?:creator|maker|"
                 r"developer|founder|company|team)|\bderri[èe]re\s+(?:toi|vous)|\bbehind\s+you\b|"
                 r"\b(?:tu|vous)\s+(?:viens|venez|es|[êe]tes)\s+d(?:'o[uù]|e\s+quel)|\byou\s+come\s+from\b|\bby\s+whom\b|"
                 r"\b(?:te|vous)\s+(?:fabriqu|con[çc]oi|d[ée]velopp|entra[îi]n|programm|cr[ée])\w*|"
                 r"\b(?:presse|press|m[ée]dias?)\b.{0,40}\b(?:vous|toi|you)\b|\b(?:vous|toi|you)\b.{0,40}"
                 r"\b(?:c[ôo]t[ée]\s+presse|press\s+contact|contact\s+presse)",
                 re.I)  # fmt: skip


def _clean(text: str) -> str:
    return " ".join(str(text or "").replace("’", "'").replace("‘", "'").split()).strip()


def _kind(t: str) -> str:
    if re.search(r"\bdubrou\b", t, re.I):
        return "founder"
    if re.search(r"\b(?:contact|presse|press|m[ée]dia|attach[ée])\b", t, re.I):
        return "contact"
    if re.search(rf"\b{_BIRD_CO}\b|\b(?:fondat|cofondat|co-fondat|founder|co-?founder|si[èe]ge|headquarters|hq|"
                 r"entreprise|soci[ée]t[ée]|company|startup|firm)", t, re.I):  # fmt: skip
        return "company"
    return "bird"


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks about_bird for these words."""
    t = _clean(text)
    if not t:
        return "about: empty"
    if len(t) > 220:
        return "about false trigger (a long text, not a question)"
    if _WRITE.search(t):
        return "about false trigger (writing about Bird or to a person)"
    if not CUE.search(t):
        return "about: none of the family's words"
    if _OTHER_BIRD.search(t):
        return "about false trigger (another « Bird »: a bird, a film, a scooter company)"
    if _HOWTO.search(t):
        return "about false trigger (a how-to: the answer is written, not a card)"
    if _DONE_TO_YOU.search(t) and not (_NAMED.search(t) or re.search(r"\b(?:ton|ta|tes|votre|vos|your)\s+(?:cr[ée]at|"
                                                                      r"concept|fondat|maker|creator|founder)", t, re.I)):
        return "about false trigger (something done to the assistant: « who made you cry? », « qui t'a fait mal ? »)"
    return ""


def about(text: str, lang: str = "fr") -> Intent | None:
    """The about_bird call of a clear ask about Bird itself, else None."""
    t = _clean(text)
    if not t or veto(t):
        return None
    t2 = re.sub(r"^(?:et\s+|and\s+|dis[- ]moi,\s+|tell\s+me,\s+|au\s+fait,?\s+|by\s+the\s+way,?\s+|"
                r"bonjour,?\s+|salut,?\s+|hello,?\s+|hi,?\s+)", "", t, flags=re.I)  # fmt: skip
    if _SELF_FR.search(t2) or _SELF_EN.search(t2) or _NAMED.search(t2):
        return Intent("about_bird", {"about": _kind(t2)}, keep_web=False)
    return None


# ---------------------------------------------------------------- research before writing (grounding.py)
# A deck or a document ABOUT Bird (« Prépare une présentation sur Bird Models », live 02/12/2026: researched on the
# web, it told the story of other Birds): the subject the router named is checked here against Bird's own names, and
# Bird's official card (about_bird) becomes the research source. The model decides the subject; this only maps it to
# its source and guards against the other Birds.

# another « Bird » named in the request: the film, Charlie Parker, the animal, Twitter's bird, the scooter company
_OTHER_SUBJECT = re.compile(
    r"\bbirds?\s+(?:box|watching|rides?|global|scooters?|song|feeder|flu|of\s+prey|migration|species)\b|"
    r"\bbirdwatch|trottinettes?|scooters?|\bfilms?\b|\bmovie\b|eastwood|charlie\s+parker|\bjazz\b|saxophon\w*|"
    r"\boiseaux?\b|\bbirds\b|twitter|\bx\.com\b|larry|angry\s+birds|big\s+bird|early\s+bird|\bbirdie\b|"
    r"\b(?:r[ée]alis\w*|direct\w*|tourn[ée]\w*)\s+(?:le\s+film\s+)?bird\b",
    re.I,
)
# « Bird » alone is Bird only beside words of its world (an AI assistant, a model, a startup's investors)
_BIRD_WORLD = re.compile(
    r"(?<!['’])\bai\b|"  # « AI », never the French « j'ai » / « n'ai » (review 02/12/2026)
    r"\b(?:investisseurs?|investors?|lev[ée]e\s+de\s+fonds|fundrais\w*|business\s+angels?|ia|intelligence\s+"
    r"artificielle|artificial\s+intelligence|mod[èe]les?\s+(?:de\s+langage|d'ia|d'intelligence)|language\s+models?|"
    r"llm|slm|assistants?|chatbot|askbird|con[çc]u\s+en\s+france|designed\s+in\s+france|toi|yourself|"
    r"vous-m[êe]me|start-?up)\b",
    re.I,
)
_PRODUCTS = {"bird": "", "bird ai studio": "bird", "bird local": "bird", "bird studio": "bird"}


def research_subject(subject: str, words: str) -> str:
    """The about_bird subject (company, founder, bird) when the deck or document's subject IS Bird: one of Bird's
    whole names (« Bird Models », « Bird S 4B », « Arthur Dubrou »: ``about.match``), a product name, or « Bird »
    alone beside words of its world (« présentation de Bird pour un investisseur »). '' for anything else, and
    whenever the request names another Bird (« Bird, le film de Clint Eastwood », « l'oiseau bleu de Twitter »)."""
    from birds.harness.tools.opendata import about as card

    t = _clean(words)
    if not subject or _OTHER_SUBJECT.search(t):
        return ""
    k = card.match(subject)
    if k:
        return "company" if k == "contact" else k
    f = card.fold(subject)
    if f in _PRODUCTS and (_PRODUCTS[f] or _BIRD_WORLD.search(t)):
        return _PRODUCTS[f] or "company"
    return ""


def research_hint(words: str) -> tuple[str, str]:
    """(subject, about) for the router-off fallback: the first of Bird's whole names in a request to make a deck or a
    document (« fais un doc sur arthur dubrou », « slides about bird models »), as the card titles it; ('', '')."""
    from birds.harness.tools.opendata import about as card

    t = _clean(words)
    if _OTHER_SUBJECT.search(t):
        return "", ""
    f = f" {card.fold(t)} "
    for name in sorted(card.NAMES, key=len, reverse=True):
        if len(name.split()) >= 2 and f" {name} " in f:
            k = card.NAMES[name]
            if k == "bird" and "4b" in name:
                return "Bird S 4B", k
            return card.SUBJECTS[k]["en"][0], k  # the card's titles are the same names in both languages
    if re.search(r"\bbird\b", t, re.I) and _BIRD_WORLD.search(t):
        return "Bird", "company"
    return "", ""
