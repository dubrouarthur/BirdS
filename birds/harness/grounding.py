"""Research before writing: the subject sheet of a deck or a document about something real (docs/HARNESS.md,
« Rechercher avant de rédiger »).

Owner's report (02/12/2026): « je demande à Bird de créer un powerpoint ou un doc sur quelqu'un ou quelque chose mais
il omet de faire des recherches dessus, du coup il hallucine ». A 4B model writes a biography from memory: invented
dates, quotations « d'un auteur inconnu », a company's figures. The harness now researches the subject itself, before
the plan or the file, with the tools it already trusts:

    decide  the router's structured output says the subject and whether it is researched (``office.subject``,
            ``office.research``: entity | topic | none). Code only vetoes (own material, attachment, pasted notes,
            template, fiction) and, when the router is off, guesses the subject from the words (``hint``), kept only
            if Wikipedia has a real card for it (never a name sent on a guess and kept on a disambiguation page).
    build   ``lookup_entity`` (Wikipedia summary CC BY-SA 4.0 + dated Wikidata facts CC0: the guard, the injection
            scan, the Wikimedia slot and its 7-day cache), then, for a topic or when no card exists, one web search
            (and one page at full depth). At most 6 numbered lines and 900 characters: the sheet.
    use     the sheet is given to the plan and to every write as « Faits établis [n] », its sources are numbered
            like the pipeline's own; with no sheet, the prompts say to stay general and the file says so.
    audit   before delivery, a point that writes a date, a figure or a quotation no source carries is dropped (an
            invented author is always dropped); names are counted only.

Nothing here calls a model. Everything a widget shows comes from a tool result.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from birds.harness import crew_checks as cc

MAX_LINES = 6
STUB_LINES = 4  # fewer card lines than this: the article itself is read once (a stub card)
MAX_CHARS = 900
MAX_LINES_OWN = 12  # Bird's own card: its whole « Repères » table (the press kit's facts, nothing else)
MAX_CHARS_OWN = 1500
BUDGET_FAST_S = 6.0
BUDGET_FULL_S = 8.0
RESEARCH = ("entity", "topic", "none")

WP_LICENCE = "CC BY-SA 4.0"
WD_LICENCE = "CC0"

# ------------------------------------------------------------------ 1. the safety net (never a trigger)

_FIGURE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
# numbers that are not the user's data: a length (« 8 diapos », « en 6 slides », « 3 images »), a day of a month
# (« le 14 juillet »), a number inside a name (« Apollo 11 », « Louis 14 »)
_COUNT = re.compile(
    r"\b\d{1,3}\s*(?:diapo\w*|slides?|pages?|images?|photos?|illustrations?|parties|partie|sections?|points?|"
    r"chapitres?|paragraphes?|minutes?|mots|words|lignes?|lines?|questions?|bullets?|cartes?)\b",
    re.I,
)
_MONTHS = (r"janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|d[ée]cembre|"
           r"january|february|march|april|may|june|july|august|september|october|november|december")  # fmt: skip
_DAYMONTH = re.compile(rf"\b\d{{1,2}}(?:er)?\s+(?:{_MONTHS})\b", re.I)
_NAMENUM = re.compile(r"\b[A-ZÀ-Ý][a-zà-ÿ]+[- ]\d{1,4}\b(?!\s*(?:%|€|\$|k€|m€|M€|[MkK]\b|millions?|milliards?))")
_MONEY = re.compile(r"\d(?:[\d\s.,]*\d)?\s*(?:%|€|\$|k€|M€|m€|millions? d|milliards? d|euros?)", re.I)
# the user's own material: a possessive ON the subject (« sur notre bilan », « about our Q3 numbers », « de mon
# projet »), in apposition (« Jean-Marc Dupuis, mon voisin », « Bati'Sud, ma boîte »), or their own data or text
# (« avec nos chiffres », « from my notes », « the story I wrote »); never a purpose (« sur Napoléon pour mon exposé »)
_POSS = r"(?:notre|nos|mon|ma|mes|our|my)\b"
_OWN = re.compile(
    rf"\b(?:sur|about|on|de|du|des|concernant|regarding)\s+(?:(?:le|la|les|the)\s+)?{_POSS}|,\s*{_POSS}|"
    rf"^\s*{_POSS}|\b(?:avec|with|from|à partir de|a partir de|d'apr[èe]s)\s+(?:mes|my|nos|our)\s+(?:notes?|"
    r"donn[ée]es|chiffres|data|numbers|figures|r[ée]sultats|results|documents?|fichiers?|files?|infos?|"
    r"informations?|textes?)\b|\b(?:interne|internes|internal|in-house|confidentiel\w*|confidential)\b|"
    r"\b(?:I|we)\s+(?:wrote|made|did|have written)\b|\bj'ai\s+(?:[ée]crit|r[ée]dig[ée]|fait)\b",
    re.I,
)
_ANY_POSS = re.compile(rf"\b{_POSS}", re.I)
# documents a person writes for their own organisation or life, researched in no encyclopedia: when they ARE the
# thing written (« rédige le compte rendu », « fais un pitch »), never when they are the topic (« sur la Charte des
# Nations unies », « sur le Contrat social », « sur les minutes du Watergate »)
_GENRE = re.compile(
    r"\b(?:r[èe]glement int[ée]rieur|charte|proc[ée]dure|compte[- ]rendu|ordre du jour|convocation|note de service|"
    r"fiche de poste|offre d'emploi|lettre de motivation|\bcv\b|curriculum|contrat|devis|facture|newsletter|"
    r"plan de formation|onboarding|cahier des charges|minutes|meeting notes|job description|cover letter|invoice|"
    r"business plan|pitch)\b",
    re.I,
)
_TOPIC_PREP = re.compile(
    r"\b(?:sur|about|on|of|de|du|des|et|and|concernant|regarding|à propos d[eu])\s+"
    r"(?:(?:le|la|les|l['’]|the|son|sa|ses|his|her|its|their|un|une|a|an)\s*)?$",
    re.I,
)
_DEFINITE = re.compile(r"\b(?:le|la|les|l['’]|the|son|sa|ses|his|her|its|their)\s*$", re.I)
_TEMPLATE = re.compile(
    r"\b(?:mod[èe]le vierge|trame|gabarit|template|canevas|blank|mod[èe]le (?:de |d')?(?:pr[ée]sentation|document|"
    r"diapo\w*|deck|rapport|compte[- ]rendu)|document[- ]type|(?:pr[ée]sentation|document|deck) vide|vierge)\b",
    re.I,
)
# fiction: a work being written (« un conte », « a poem »), or an invented subject (« une startup fictive », « une
# ville imaginée »); never a real work as the topic (« et le poème L'Albatros », « his poem The Raven », « le conte
# du Petit Chaperon rouge ») nor « l'imaginaire de Jules Verne »
_FICTION_WORK = re.compile(
    r"\b(?:conte|contes|histoire pour enfants|fairy tale|bedtime story|po[èe]me|poem|nouvelle (?:fantastique|de "
    r"science-fiction))\b",
    re.I,
)
_FICTION_ADJ = re.compile(
    r"\b(?:fictif|fictive|fictifs|fictives|imaginaires?|imagin[ée]e?s?|invent[ée]e?s?|fictional|imaginary|"
    r"made[- ]up)\b",
    re.I,
)
_PASTED = re.compile(
    r"\b(?:à partir de ces|avec ces|from these|with these|ci-dessous|ci-dessus|ci-joint|ci-jointe|ci-apr[èe]s|below|"
    r"above|attached|voici mes|here are my|que je (?:t|vous)['’]ai (?:envoy|donn|transmis|partag)\w*|ce que je viens "
    r"de|(?:I|we) (?:just )?(?:sent|gave|told) you)\b",
    re.I,
)
_BACKREF = re.compile(r"\b(?:ça|cela|ceci|ces|là-dessus|la-dessus|this|that|these|those|it|them)\b", re.I)
# a veto the router may overrule when it names a real subject (the model decides): a figure, a genre, fiction;
# the hard ones (an attachment, pasted notes, a possessive, a template) always win
HARD = frozenset({"attachment", "pasted", "own", "template"})


def _genre(w: str) -> bool:
    return any(not _TOPIC_PREP.search(w[: m.start()]) for m in _GENRE.finditer(w))


def _fiction(w: str) -> bool:
    for m in _FICTION_WORK.finditer(w):
        before = w[: m.start()]
        if not (_TOPIC_PREP.search(before) or _DEFINITE.search(before)):
            return True
    for m in _FICTION_ADJ.finditer(w):
        if not re.search(r"\b(?:l['’]|the)\s*$", w[: m.start()], re.I):  # « l'imaginaire de Jules Verne »: a noun
            return True
    return False


def _pasted(text: str) -> bool:
    return len(text) > 400 or text.count("\n") >= 2


def veto(words: str, attached: bool = False, history=None) -> str | None:
    """Why this request must NOT be researched (the user's own material or a work of fiction), or None. A safety
    net only: the decision to research is the router's (or, router off, ``hint`` plus a real Wikipedia card).
    ``history``: the conversation's messages; « fais-en une présentation » right after pasted notes is their own."""
    w = words or ""
    if attached:
        return "attachment"
    if _pasted(w) or _PASTED.search(w):
        return "pasted"
    prev = [str(m.get("content") or "") for m in history or [] if isinstance(m, dict) and m.get("role") == "user"]
    if prev and _pasted(prev[-1]) and _BACKREF.search(w):
        return "pasted"
    if _OWN.search(w) or (not _ABOUT.search(w) and _ANY_POSS.search(w)):
        return "own"
    if _TEMPLATE.search(w):
        return "template"
    bare = _NAMENUM.sub(" ", _DAYMONTH.sub(" ", _COUNT.sub(" ", w)))
    figs = [m for m in _FIGURE.findall(bare) if not re.fullmatch(r"1\d{3}|20\d\d", m)]
    if len(figs) >= 2 or _MONEY.search(bare):
        return "figures"
    if _genre(w):
        return "own_genre"
    if _fiction(w):
        return "fiction"
    return None


_ART = r"(?:(?:le|la|les|un|une|des|du|de la|the|a|an)\s+|l['’]|de l['’])"
_LEAD = re.compile(
    rf"^{_ART}?(?:(?:histoire|history|vie|life|biographie|biography|parcours|carri[èe]re)\s+(?:de\s+|d['’]|du\s+|"
    rf"des\s+|of\s+){_ART}?)?",
    re.I,
)


_ABOUT = re.compile(r"\b(?:sur|about|on|concernant|à propos d[eu]|regarding)\s+[^\n]+", re.I)
# a deck or a document (the files this module researches for); a mail, a sheet or a code file never
FILE = re.compile(r"\b(?:pr[ée]sentation|diapo\w*|slides?|pptx?|powerpoint|deck|expos[ée]|document|docx?|word|"
                  r"rapport|report|dossier|fiche|note de synth[èe]se|synth[èe]se|essay|essai|biographie|biography)\b",
                  re.I)  # fmt: skip
# a request to MAKE one (« fais un ppt sur… », « Exposé sur… »), not a question that names a file (« qui a écrit le
# rapport Brundtland ? »)
_MAKE = re.compile(
    r"\b(?:fais|faites|fait|faire|cr[ée]e[sz]?|cr[ée]er|r[ée]dige[sz]?|r[ée]diger|pr[ée]pare[sz]?|pr[ée]parer|"
    r"g[ée]n[èe]re[sz]?|[ée]cris|[ée]crire|con[çc]ois|monte|make|create|write|prepare|draft|build|generate|need|"
    r"veux|voudrais|besoin)\b|^\s*(?:un|une|a|an)?\s*(?:pr[ée]sentation|diapo\w*|slides?|pptx?|powerpoint|deck|"
    r"expos[ée]|document|doc|rapport|report|dossier|fiche|biographie|biography)\b",
    re.I,
)


def wants_file(words: str) -> bool:
    """A request to make a deck or a document (the gate of the router-off fallback and of a router that named no
    office module): « Crée un ppt sur Victor Hugo », « Exposé sur le Mont-Saint-Michel »."""
    w = words or ""
    return bool(FILE.search(w) and _MAKE.search(w) and not w.rstrip().endswith("?"))


# a hint is sent to Wikipedia only when it looks like a public name: never a sentence about the user (« je », « ma
# boîte »), a private matter (« licenciement de Paul Durand »), an instruction, or a phrase with no capital
_PERSONAL = re.compile(
    r"\b(?:je|j['’]|tu|te|t['’]|me|m['’]|moi|mon|ma|mes|ton|ta|tes|notre|nos|votre|vos|i|my|me|we|our|you|your)\b",
    re.I,
)
_PRIVATE = re.compile(
    r"\b(?:licenci\w*|maladie|malade|salaires?|sant[ée]|divorce|dettes?|proc[èe]s|plaintes?|sanctions?|"
    r"diagnostic|handicap|grossesse|arr[êe]t (?:de travail|maladie)|entretien annuel|dismissal|fired|illness|"
    r"salary|lawsuit|complaint|pregnan\w*)\b",
    re.I,
)
HINT_WORDS = 5
_NAMED = re.compile(r"\b(?:nomm[ée]e?s?|appel[ée]e?s?|surnomm[ée]e?s?|named|called)\b", re.I)


def _safe_hint(s: str, words: str, loose: bool = False) -> bool:
    from birds.harness import guard

    if not s or len(s) < 3 or len(s.split()) > HINT_WORDS:
        return False
    if _PERSONAL.search(s) or _PRIVATE.search(s) or guard.scan_injection(s) or guard.scan_injection(words or ""):
        return False
    if _NAMED.search(s):  # « un dragon nommé Pyro »: a character, not an entry of an encyclopedia
        return False
    m = re.search(re.escape(s), words or "", re.I)
    if not m or re.search(r"\b(?:un|une|a|an|d['’]un|d['’]une)\s*$", (words or "")[: m.start()], re.I):
        return False  # « sur un dragon », « about a startup »: something, not someone or somewhere named
    if loose:  # « un mini-site sur biarritz »: a name typed without its capital, kept only on a real card
        return not _COMMON.search(s)
    return bool(re.search(r"(?:^|[\s'’-])[A-ZÀ-Ý]", m.group(0)))  # a capital as the user wrote it


# a loose hint is a name, never what a page is made of (« sur la page », « sur mobile », « sur le thème »)
_COMMON = re.compile(r"(?i)^(?:la |le |les |l['’])?(?:page|site|mobile|th[eè]me|sujet|ce|cela|[çc]a|tout|"
                     r"ordinateur|t[ée]l[ée]phone|web|internet|base|mesure)\b")


def hint(words: str, loose: bool = False) -> str:
    """The subject the words name (« fais un powerpoint sur Marie Curie » -> « Marie Curie »), for the router-off
    fallback only: kept if Wikipedia has a real card for it (``build(..., hint_only=True)``). '' when it does not
    look like a public name (see ``_safe_hint``): nothing is sent then."""
    from birds.canvas import convert

    m = _ABOUT.search(words or "")
    if not m:  # no « sur … / about … »: an edit (« ajoute une diapo de conclusion ») names no outside subject
        return ""
    s = convert.subject(m.group(0))
    s = re.split(r"\s+(?:pour|for|en \d|in \d|de \d+|of \d+|avec|with|sans|without)\b|\s*[,;(]", s)[0]
    s = _LEAD.sub("", s).strip(" ,;:.!?\"'«»")[:80]
    return s if _safe_hint(s, words, loose) else ""


@dataclass
class Choice:
    subject: str = ""
    research: str = "none"  # entity | topic | none
    source: str = "none"  # model | hint | veto:<why> | none
    hint_only: bool = False  # the sheet is kept only on a real card that names the hint
    overruled: str = ""  # a weak veto the router's subject overruled (figures, own_genre, fiction)
    own: str = ""  # Bird itself (company | founder | bird): researched from Bird's official card (about_bird)
    # the router's standalone, disambiguated search query (office.query: « directive (UE) 2023/970 transparence des
    # rémunérations » for the subject « directive pay gap »); '' searches the subject itself
    query: str = ""
    # what the user rejected (a correction of the deliverable, canvas « redo »): the earlier version's source URLs
    # and Wikidata ids, never researched again (rule = filter; the model decided it was a correction)
    avoid: tuple[str, ...] = ()


def decide(words: str, attached: bool = False, plan=None, history=None) -> Choice:
    """The subject to research for a new deck or document, from the router's decision (the model decides) or, when
    the router is off or named no subject, the words' hint (kept only on a real Wikipedia card). A hard veto (own
    material, attachment, pasted notes, template) always wins; a weak one (figures, genre, fiction) loses to a
    subject the router named.

    Bird itself (« présentation sur Bird Models », « un document sur Arthur Dubrou »): the subject is mapped to
    Bird's official card (``own``, about_intents.research_subject: its whole names, never another Bird); router off
    or silent, Bird's whole names in the words stand for the hint (the card is local: no guess is sent anywhere)."""
    from birds.harness import about_intents

    c = _decide(words, attached, plan, history)
    if c.subject and c.research != "none":
        c.own = about_intents.research_subject(c.subject, words)
        return c
    why = c.source.removeprefix("veto:") if c.source.startswith("veto:") else ""
    if c.source == "none" or (why and why not in HARD) or why == "own":
        name, own = about_intents.research_hint(words)
        if own and (name != "Bird" or (wants_file(words) and why != "own")):
            return Choice(name, "entity", "hint", own=own, overruled=why)
    return c


def _decide(words: str, attached: bool = False, plan=None, history=None) -> Choice:
    why = veto(words, attached, history)
    if why in HARD:
        return Choice(source=f"veto:{why}")
    d = getattr(plan, "decision", None) if plan is not None else None
    if d is not None and getattr(plan, "active", False):
        c = d.get("office") if hasattr(d, "get") else None
        if c is not None and c.args.get("kind") not in (None, "slides", "document"):
            return Choice(source="model")  # a mail or a sheet
        subject = str(c.args.get("subject") or "").strip() if c is not None else ""
        research = str(c.args.get("research") or ("entity" if subject else "")) if c is not None else ""
        if subject and research != "none":
            return Choice(subject[:80], research if research in RESEARCH else "entity", "model", overruled=why or "",
                          query=str(c.args.get("query") or "").strip()[:200])  # fmt: skip
        if research == "none" or why:  # the model said no research, or a weak veto with no subject named
            return Choice(source=f"veto:{why}" if why else "model")
        if c is None and not wants_file(words):
            return Choice(source="model")
        # the router chose a deck or a document but named no subject (a 4B model skips the optional field): the
        # words' hint, kept only on a real Wikipedia card (the safety net, never a guess shown as a fact)
    elif why:
        return Choice(source=f"veto:{why}")
    s = hint(words)
    if not s:
        return Choice(source="none")
    return Choice(s, "entity", "hint", hint_only=True)


# ------------------------------------------------------------------ 2. the sheet


@dataclass
class Sheet:
    subject: str = ""
    status: str = "skipped"  # found | none | unavailable | skipped
    lines: list[tuple[int, str]] = field(default_factory=list)  # (index in ``sources``, 1-based; text)
    sources: list[dict] = field(default_factory=list)  # {"url", "title", "licence"}
    corpus: str = ""  # every text the sheet was built from (the audit's evidence)
    widget: dict | None = None  # the entity card (lookup_entity's widget), shown as the research step's card
    qid: str = ""
    calls: list[str] = field(default_factory=list)
    seconds: float = 0.0
    research: str = "none"
    source: str = "none"
    why: str = ""  # why the research could not be done (timeout, no_egress, …)
    ambiguous: str = ""  # the title of a namesake's card that was refused
    flagged: bool = False  # a result looked like a prompt injection (never used; the run is marked tainted)
    web: bool = False  # the lines come from search snippets or a page, not from an encyclopedia card
    own: str = ""  # Bird itself: the lines are Bird's official facts (about_bird, the press kit), and only those

    @property
    def found(self) -> bool:
        return self.status == "found" and bool(self.lines)

    def as_dict(self) -> dict:
        return {"subject": self.subject, "status": self.status, "lines": len(self.lines),
                "sources": len(self.sources), "qid": self.qid, "calls": list(self.calls),
                "seconds": round(self.seconds, 2), "research": self.research, "source": self.source,
                **({"why": self.why} if self.why else {}), **({"ambiguous": self.ambiguous} if self.ambiguous else {}),
                **({"flagged": True} if self.flagged else {}), **({"own": self.own} if self.own else {})}  # fmt: skip


def _sentences(text: str, k: int) -> list[str]:
    out = [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý«\"])", text or "") if len(s.strip()) >= 25]
    return out[:k]


def _fold_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", cc.fold(text)) if w not in _STOP}


_STOP = set("les des une sur pour par avec dans aux the and of from".split())
# words a search query shares with too many unrelated pages to tell a subject on their own: a result about « la
# directive » or « en France » is not about « la directive pay gap » (review 04/12/2026: the copyright directive's
# « value gap » kept on « directive » + « gap »)
_WEAK = set("directive directives loi lois france french europe europeenne europeen european union reglement "
            "regulation analyse analysis definition ue eu".split())
# an act's number (« directive (UE) 2023/970 », « règlement 2016/679 », « Directive 2019/790 »): two different numbers
# are two different texts, never one subject
_ACT = re.compile(r"\b((?:19|20)\d{2})\s*/\s*(\d{2,4})\b")


def _acts(text: str) -> set[str]:
    return {f"{a}/{b}" for a, b in _ACT.findall(text or "")}


_ACRONYM = re.compile(r"\b[A-Z]{2}\b")


def _query_words(text: str) -> set[str]:
    """The query's words: 3+ letters, plus its two-letter acronyms written in capitals (« AI Act », « IA »): a short
    subject keeps what names it (review 2 of 04/12/2026: « le AI act en France » lost « ai »)."""
    return _fold_words(text) | {a.lower() for a in _ACRONYM.findall(text or "")} - _STOP


def _stem(w: str) -> str:
    """A plural's last letters aside (« pumps » / « pump », « bikes » / « bike », « réseaux » / « réseau »)."""
    if len(w) >= 5 and w.endswith("es") and not w.endswith("ses"):
        return w[:-1]
    return w[:-1] if len(w) >= 4 and w[-1] in "sx" else w


def _shared(want: set[str], text: str) -> set[str]:
    """The query's words a result names (a typo's or a plural's last letters aside: « rémunérations » meets
    « rémunération », "heat pumps" meets "Heat pump")."""
    got = _fold_words(text) | {w for w in re.findall(r"[a-z0-9]{2}", cc.fold(text or "")) if w in want}
    stems = {_stem(g) for g in got}
    return {w for w in want if w in got or _stem(w) in stems
            or (len(w) >= 6 and any(len(g) >= 6 and g[:6] == w[:6] for g in got))}  # fmt: skip


def relevant(results: list[dict], query: str, subject: str = "", avoid: tuple[str, ...] = ()) -> tuple[list[dict], str]:
    """The search results that are about the query, and '' or the reason the set is ambiguous. A result must name
    two distinct words of the query (one when the query has a single word), at least one of them a strong word
    (« pay », « transparence », not « directive » or « France »), or one strong word in its title (« Curie :
    biographie » for « Marie Curie »: the old one-word filter's recall kept, review 2 of 04/12/2026); a result the
    user rejected (``avoid``) is never kept. When the kept results cite different acts (« 2019/790 » and
    « 2023/970 »), only the cluster the query names is kept; with no act in the query, the cluster that shares the
    most words with it; a tie is « ambiguous » (one short question to the user rather than two texts mixed as
    « faits établis »)."""
    want = _query_words(f"{query} {subject}")
    strong = want - _WEAK
    need = 2 if len(want) >= 2 else 1
    kept: list[tuple[dict, int]] = []
    for r in results:
        if not isinstance(r, dict):
            continue
        url = str(r.get("url") or "")
        if url and any(a and (url == a or url.rstrip("/") == a.rstrip("/")) for a in avoid):
            continue
        got = _shared(want, f"{r.get('title', '')} {r.get('snippet', '')}")
        if strong and not got & strong:
            continue
        if len(got) < need and not (_shared(strong, str(r.get("title") or "")) and len(strong) <= 2):
            continue
        kept.append((r, len(got)))
    asked = _acts(f"{query} {subject}")
    cited = {id(r): _acts(f"{r.get('title', '')} {r.get('snippet', '')} {r.get('url', '')}") for r, _ in kept}
    every = set().union(*cited.values()) if cited else set()
    if asked:  # the query names its act: a result about another act is about another text
        kept = [(r, n) for r, n in kept if not cited[id(r)] or cited[id(r)] & asked]
    elif len(every) >= 2:
        score = {a: max((n for r, n in kept if a in cited[id(r)]), default=0) for a in every}
        best = sorted(score.items(), key=lambda x: -x[1])
        if best[0][1] == best[1][1]:
            return [r for r, n in kept if not cited[id(r)]], "ambiguous"
        win = best[0][0]
        kept = [(r, n) for r, n in kept if not cited[id(r)] or win in cited[id(r)]]
    return [r for r, _ in kept], ""


def _avoided(w: dict, avoid: tuple[str, ...]) -> bool:
    """An entity card the user rejected: its page, its Wikidata item or its id is one of the earlier sources."""
    if not avoid:
        return False
    keys = {str(w.get("url") or ""), str(w.get("wikidata") or ""), str(w.get("qid") or "")} - {""}
    return any(a in keys for a in avoid)


def _names_it(title: str, subject: str) -> bool:
    """The card's title is the subject asked (accents, case and a typo's letters aside): « Marie Curie » for
    « marie curiee », never « Mercure (planète) » for « Mercure de France »."""
    a, b = _fold_words(title), _fold_words(subject)
    if not a or not b:
        return False
    def inside(xs: set[str], ys: set[str]) -> bool:  # every word of xs in ys (a typo's last letters aside)
        return all(w in ys or any(len(w) >= 5 and w[:5] == y[:5] for y in ys) for w in xs)

    return inside(b, a) or inside(a, b)


def _card(widget: dict, k_extract: int = 3, k_facts: int = 4) -> list[tuple[str, str]]:
    """(source key, text) lines from an entity card: identity, the summary's first sentences, dated facts. A fact the
    description or the summary already says (« Pays : France » after « … de l'Ouest de la France ») gives its place
    to the summary's next sentence: one fact, one line."""
    title = str(widget.get("title") or "")
    out: list[tuple[str, str]] = []
    desc = str(widget.get("description") or "")
    if desc:
        out.append(("wp", f"{title} : {desc}"))
    sents = _sentences(str(widget.get("extract") or ""), k_extract + k_facts)
    said = {w[:4] for w in _fold_words(desc + " " + " ".join(sents[:k_extract])) if len(w) >= 4}
    facts = []
    for f in (widget.get("facts") or [])[:k_facts]:
        if not isinstance(f, dict) or not f.get("value"):
            continue
        val = {w[:4] for w in _fold_words(str(f["value"])) if len(w) >= 4}
        if val and val <= said and not f.get("date"):
            continue  # already said
        line = f"{f.get('label', '')} : {f['value']}" + (f" ({f['date']})" if f.get("date") else "")
        facts.append(("wd", line.strip(" :")))
    skipped = min(k_facts, len(widget.get("facts") or [])) - len(facts)
    out += [("wp", x) for x in sents[: k_extract + max(0, skipped)]]
    return out + facts


def _descriptor(words: str, subject: str) -> set[str]:
    """What the request says about the subject beside its name (« Paul Martin, directeur commercial chez Decathlon »
    -> {directeur, commercial, decathlon}): a card must share one of these words to be about the same one."""
    m = re.search(re.escape(subject), words or "", re.I) if subject else None
    if not m:
        return set()
    rest = (words or "")[m.end():]
    d = re.match(r"\s*(?:,|\(|\b(?:chez|at|de chez|qui|who|travaillant|working|employ[ée]e? (?:de|chez)|"
                 r"directeur|directrice|g[ée]rant|g[ée]rante|salari[ée]e?)\b)\s*([^.;:!?)\n]{3,120})", rest, re.I)  # fmt: skip
    if not d:
        return set()
    return {w for w in _fold_words(d.group(0)) if len(w) >= 4 and w not in _GENERIC_DESC}


_GENERIC_DESC = set("pour faire present presentation document slides deck powerpoint diapos rapport".split())


def _within(fn, seconds: float):
    """``fn()`` with a real deadline: the lookup is several HTTP requests in a row (search, entity, summary, labels),
    each with its own timeout; a slow Wikipedia never holds the first slide longer than the budget."""
    from concurrent.futures import ThreadPoolExecutor
    from concurrent.futures import TimeoutError as Late

    if seconds <= 0:
        raise TimeoutError("research budget spent")
    ex = ThreadPoolExecutor(max_workers=1, thread_name_prefix="grounding")
    fut = ex.submit(fn)
    try:
        return fut.result(timeout=seconds)
    except Late as e:
        raise TimeoutError("research budget spent") from e
    finally:
        ex.shutdown(wait=False, cancel_futures=True)


def _clean_snippet(text: str) -> str:
    """A search snippet as a sheet line: control markers neutralised, credentials redacted; '' when it reads like an
    instruction to the assistant (prompt injection): such a result never becomes a « fact »."""
    from birds.harness import guard

    t = " ".join(str(text or "").split())
    if not t or guard.scan_injection(t):
        return ""
    return guard.redact(guard.defang(t))


def build(tool, choice: Choice, lang: str = "fr", *, full: bool = False, budget_s: float | None = None,
          unavailable: str = "", words: str = "") -> Sheet:  # fmt: skip
    """The subject sheet. ``tool(name, args) -> (step, text, ctx)`` is the harness's own tool call (validation,
    egress guard, injection scan); None or ``unavailable`` (secure mode, no egress): status unavailable, no call.
    Every call runs under the budget's real deadline; a flagged result (injection) is never used."""
    t0 = time.monotonic()
    sh = Sheet(subject=choice.subject, research=choice.research, source=choice.source)
    if not choice.subject or choice.research == "none":
        return sh
    if tool is None or unavailable:
        sh.status = "unavailable"
        sh.why = unavailable or "no_tool"
        return sh
    budget = budget_s if budget_s is not None else (BUDGET_FULL_S if full else BUDGET_FAST_S)
    until = t0 + budget
    pieces: list[tuple[str, str]] = []
    keys: dict[str, int] = {}
    failed = 0  # blocked, failed or too slow: the research could not be done (unavailable), not « nothing found »

    def add_source(key: str, url: str, title: str, licence: str) -> None:
        if key not in keys and url.startswith("https://"):
            sh.sources.append({"url": url, "title": title[:120], "licence": licence})
            keys[key] = len(sh.sources)

    def call(name: str, args: dict, **kw):
        nonlocal failed
        sh.calls.append(name)
        try:
            step, text, ctx = _within(lambda: tool(name, args, **kw), until - time.monotonic())
        except TimeoutError:
            failed += 1
            sh.why = "timeout"
            return None, "", None
        except Exception:  # noqa: BLE001 - a call that fails leaves the next one, never a broken turn
            failed += 1
            return None, "", None
        if getattr(step, "flags", None):
            sh.flagged = True
        if getattr(step, "decision", "") == "blocked" or getattr(step, "error", None):
            failed += 1
        return step, text, ctx

    # 0) Bird itself: Bird's official card (about_bird: the press kit, local), the only source on Bird. A web search
    # on « Bird » finds other Birds (a scooter company, the animal, a film): never asked, never mixed in.
    cap_lines, cap_chars = MAX_LINES, MAX_CHARS
    if choice.own:
        from birds.harness import catalog

        cap_lines, cap_chars = MAX_LINES_OWN, MAX_CHARS_OWN
        step, _text, _ctx = call(catalog.RESEARCH_SOURCES["own"][0], {"about": choice.own})
        w = (getattr(step, "info", None) or {}).get("widget") if step is not None else None
        if step is not None and not getattr(step, "error", None) and not getattr(step, "flags", None) and \
                isinstance(w, dict) and w.get("first_party"):  # fmt: skip
            sh.widget, sh.own = w, choice.own
            add_source("own", str(w.get("url") or ""), str((w.get("source") or {}).get("label") or w.get("title")),
                       str((w.get("license") or {}).get("label") or ""))  # fmt: skip
            pieces = [("own", t) for _, t in _card(w, k_extract=4, k_facts=len(w.get("facts") or []))]
            sh.corpus += "\n" + str(w.get("extract") or "") + "\n" + "\n".join(t for _, t in pieces)
    # a) Wikipedia + Wikidata (cached, licensed)
    step, _text, _ctx = call("lookup_entity", {"name": choice.subject}) if not choice.own else (None, "", None)
    w = (getattr(step, "info", None) or {}).get("widget") if step is not None else None
    if step is not None and not getattr(step, "error", None) and not getattr(step, "flags", None) and \
            isinstance(w, dict) and w.get("qid"):  # fmt: skip
        title = str(w.get("title") or "")
        desc = _descriptor(words, choice.subject)
        about = _fold_words(f"{w.get('description', '')} {w.get('extract', '')}")
        from birds.harness import person

        # a person's card: every word of her name in the subject, whole (« Sophie Bernard » is not « Sophie
        # Bernardi », « Jean Dupontel » not « Jean Dupont »: the 5-letter prefix rule is for typos of things)
        namesake = w.get("kind") == "human" and not person.names_it(person.bare(title), choice.subject)
        if namesake or not _names_it(title, choice.subject) or (desc and not desc & about) or \
                _avoided(w, choice.avoid):  # fmt: skip
            sh.ambiguous = title  # a namesake (« Mercure (planète) » for « Mercure de France »): never its facts
        else:
            sh.widget, sh.qid = w, str(w.get("qid") or "")
            add_source("wp", str(w.get("url") or ""), f"{title} — Wikipédia" if lang != "en" else
                       f"{title} — Wikipedia", WP_LICENCE)  # fmt: skip
            add_source("wd", str(w.get("wikidata") or ""), f"{title} — Wikidata", WD_LICENCE)
            pieces = _card(w)
            sh.corpus += "\n" + str(w.get("extract") or "") + "\n" + str(w.get("description") or "") + "\n" + \
                "\n".join(t for _, t in pieces)  # fmt: skip
    # a') a stub card (« la Boulogne »: one summary paragraph, one fact): the article itself, read once, gives the
    # plan enough checked lines for more than one slide (review 04/12/2026: a thin card made one-line slides)
    if sh.widget is not None and not choice.own and len(pieces) < STUB_LINES and str(sh.widget.get("url") or "") \
            .startswith("https://") and until - time.monotonic() > 1.5:  # fmt: skip
        step3, page, _ = call("read_page", {"url": str(sh.widget["url"])})
        if step3 is not None and not getattr(step3, "error", None) and not getattr(step3, "flags", None) and page:
            body = page.split("\n\n", 1)[-1]
            want = _fold_words(str(sh.widget.get("name") or choice.subject))
            seen = {cc.fold(t)[:60] for _, t in pieces}
            more = []
            for sent in re.split(r"(?<=[.!?])\s+|\n+", body):
                c = _clean_snippet(sent)
                if c and 40 <= len(c) <= 260 and cc.fold(c)[:60] not in seen and (want & _fold_words(c) or
                                                                               re.match(r"^(?:Elle|Il|It|She|He)\b", c)):
                    more.append(("wp", c))
                    seen.add(cc.fold(c)[:60])
                if len(more) >= STUB_LINES:
                    break
            if more:
                pieces += more
                sh.corpus += "\n" + body[:20000]
    # b) a topic, or no card: one web search (snippets), one page at full depth
    if not choice.own and not choice.hint_only and (not pieces or choice.research == "topic") and \
            time.monotonic() < until:  # fmt: skip
        # the router's standalone query (office.query) when it wrote one: the subject in the user's words is not
        # always a good query (« directive pay gap » found the copyright directive's « value gap »)
        query = (choice.query or choice.subject)[:200]
        args = {"query": query, "max_results": 4}
        if choice.query and _fold_words(choice.query) != _fold_words(choice.subject):
            args["alt_query"] = choice.subject[:120]  # the user's own words, a second phrasing of the same search
        step, _text, ctx = call("web_search", args)
        ok = step is not None and not getattr(step, "error", None) and not getattr(step, "flags", None)
        results = list((getattr(step, "info", None) or {}).get("results") or []) if ok else []
        want = _fold_words(f"{query} {choice.subject}")
        results, why = relevant(results, query, choice.subject, choice.avoid)
        if why:
            sh.ambiguous = sh.ambiguous or why
        read = False
        from birds.harness.tools.web import page_blocked  # a site that refused read_page lately: not asked again

        readable = [r for r in results if not page_blocked(str(r.get("url") or ""))]
        if full and readable and time.monotonic() < until:
            r = readable[0]
            url = str(r.get("url") or "")
            if url.startswith("https://"):
                step2, page, _ = call("read_page", {"url": url}, ctx=ctx)
                if step2 is not None and not getattr(step2, "error", None) and not getattr(step2, "flags", None):
                    body = (page or "").split("\n\n", 1)[-1]
                    ext = cc.evidence(body, list(want)[:8], None, 600, need_figure=False)
                    sents = [c for s in re.split(r"(?<=[.!?])\s+|\n+", ext) if 40 <= len(s) <= 300 and
                             (c := _clean_snippet(s))][:3]  # fmt: skip
                    if sents:
                        add_source(url, url, str(r.get("title") or url), "")
                        pieces += [(url, s) for s in sents]
                        sh.corpus += "\n" + body[:20000]
                        sh.web = True
                        read = True
        if not read:
            for r in results[:3]:
                url, snip = str(r.get("url") or ""), _clean_snippet(r.get("snippet"))
                if url.startswith("https://") and len(snip) >= 40:
                    add_source(url, url, _clean_snippet(r.get("title")) or url, "")
                    pieces.append((url, snip[:240]))
                    sh.corpus += "\n" + snip
                    sh.web = True
    total = 0
    for key, text in pieces:
        if key not in keys or len(sh.lines) >= cap_lines:
            continue
        text = " ".join(text.split())
        if total + len(text) > cap_chars:
            text = text[: max(0, cap_chars - total)].rsplit(" ", 1)[0]
            if len(text) < 25:
                break
        sh.lines.append((keys[key], text))
        total += len(text)
    sh.sources = [s for i, s in enumerate(sh.sources, 1) if any(n == i for n, _ in sh.lines)] or []
    if sh.lines:  # renumber after dropping unused sources
        old = sorted({n for n, _ in sh.lines})
        remap = {o: i for i, o in enumerate(old, 1)}
        sh.lines = [(remap[n], t) for n, t in sh.lines]
    if sh.widget is None and sh.lines:
        sh.web = True
    sh.status = "found" if sh.lines else ("unavailable" if failed and failed == len(sh.calls) else "none")
    sh.seconds = time.monotonic() - t0
    return sh


def lines_for(sheet: Sheet, title: str, k: int = 3) -> list[tuple[int, str]]:
    """The identity line, then the ``k`` lines that share the most words with a slide's title."""
    if not sheet.lines:
        return []
    if sheet.own:  # Bird's card is short and every slide about Bird may need any of its facts
        return list(sheet.lines)
    head, rest = sheet.lines[0], sheet.lines[1:]
    want = _fold_words(title)
    ranked = sorted(rest, key=lambda x: -len(want & _fold_words(x[1])))
    return [head] + ranked[:k]


def assign_lines(sheet: Sheet, titles: list[str], per: int = 3) -> list[list[tuple[int, str]]]:
    """Each line of the sheet given to ONE slide (the one whose title shares the most words with it, the least
    served first on a tie), the identity line to every slide: two slides never get the same facts to write (seen
    live 04/12/2026: the identity line and the same top three lines on every slide of « la Boulogne », so the same
    five facts were written eight times). A slide may get none: it then has its identity line only."""
    if not sheet.lines or not titles:
        return [[] for _ in titles]
    head, rest = sheet.lines[0], sheet.lines[1:]
    out: list[list[tuple[int, str]]] = [[head] for _ in titles]
    want = [_fold_words(t) for t in titles]
    for line in rest:
        have = _fold_words(line[1])
        free = [i for i in range(len(titles)) if len(out[i]) <= per]
        if not free:
            break
        best = max(free, key=lambda i: (len(want[i] & have), -len(out[i]), -i))
        out[best].append(line)
    return out


def note(sheet: Sheet, lang: str, numbers: dict[int, int] | None = None, lines: list | None = None) -> str:
    """The sheet as a prompt block (``numbers`` maps the sheet's source index to the turn's citation number); with
    no sheet, the honest instruction."""
    fr = lang != "en"
    if sheet.found:
        rows = lines if lines is not None else sheet.lines
        num = numbers or {}
        body = "".join(f"[{num.get(n, n)}] {t}\n" for n, t in rows)
        if sheet.own:  # Bird itself: its press kit, the only facts on Bird (the web's « Bird » is another one)
            return (f"Faits officiels de Bird Models (dossier de presse) :\n{body}"
                    "Ces lignes sont les seuls faits sur Bird, Bird Models, ses modèles et Arthur Dubrou : appuie-toi "
                    "dessus, cite-les par leur numéro, avec assurance ; n'ajoute aucun autre chiffre, date, nom, "
                    "client, levée de fonds ou citation. Un résultat web sur « Bird » parle d'un autre Bird : ne t'en "
                    "sers pas pour Bird.\n" if fr else
                    f"Bird Models' official facts (press kit):\n{body}"
                    "These lines are the only facts about Bird, Bird Models, its models and Arthur Dubrou: rely on "
                    "them, cite them by number, confidently; add no other figure, date, name, customer, funding or "
                    "quotation. A web result on \"Bird\" is about another Bird: never use it for Bird.\n")  # fmt: skip
        label = ("extraits de recherche web, à recouper" if fr else "web search excerpts, to cross-check") if \
            sheet.web and sheet.widget is None else ("sources vérifiées" if fr else "checked sources")  # fmt: skip
        return (f"Faits établis sur « {sheet.subject} » ({label}) :\n{body}"
                "Appuie-toi sur ces faits et cite-les par leur numéro ; n'ajoute aucune date, aucun chiffre, aucune "
                "citation ni aucun nom qui n'y figure pas ou ne vient pas de la demande.\n" if fr else
                f"Established facts about \"{sheet.subject}\" ({label}):\n{body}"
                "Rely on these facts and cite them by number; add no date, figure, quotation or name that is not "
                "here or in the request.\n")  # fmt: skip
    if sheet.status == "none" and sheet.ambiguous == "ambiguous":
        # two different texts answer the search (two act numbers, as many words each): one short question
        return (f"La recherche sur « {sheet.subject} » renvoie à plusieurs textes différents : n'en choisis aucun, "
                "n'écris ni date ni chiffre, et demande en une phrase courte lequel l'utilisateur veut.\n" if fr else
                f"The search on \"{sheet.subject}\" points to several different texts: pick none of them, write no "
                "date or figure, and ask the user in one short sentence which one they mean.\n")  # fmt: skip
    if sheet.status in ("none", "unavailable"):
        return (f"Aucune source trouvée sur « {sheet.subject} » : reste général, n'écris ni date, ni chiffre, ni "
                "citation, ni nom absent de la demande, et propose à l'utilisateur de préciser ou d'ajouter ses "
                "sources.\n" if fr else
                f"No source found about \"{sheet.subject}\": stay general, write no date, figure, quotation or name "
                "that is not in the request, and offer the user to add details or sources.\n")  # fmt: skip
    return ""


def notice(sheet: Sheet, lang: str, secure: bool = False) -> str:
    """The warn callout of a file written without research (shown in the file and said in the chat)."""
    fr = lang != "en"
    if secure:
        return ("Rédigé sans recherche (mode sécurisé : hors ligne) — noms et dates à vérifier." if fr else
                "Written without research (secure mode: offline) — check names and dates.")  # fmt: skip
    if sheet.status == "unavailable":
        return (f"Rédigé sans recherche : la recherche sur « {sheet.subject} » n'a pas pu être faite — noms et dates "
                "à vérifier." if fr else f"Written without research: \"{sheet.subject}\" could not be researched — "
                "check names and dates.")  # fmt: skip
    return (f"Rédigé sans recherche : aucune source trouvée sur « {sheet.subject} » — noms et dates à vérifier."
            if fr else f"Written without research: no source found about \"{sheet.subject}\" — check names and "
            "dates.")  # fmt: skip


# ------------------------------------------------------------------ 3. the audit (before delivery)


def _this_years() -> set[int]:
    y = time.localtime().tm_year
    return {y, y + 1}


# a year is a claim about an event: the source must carry it NEAR the same event (« elle meurt en 1903 » is false
# although 1903 is in the card, for her first Nobel prize). Birth, death and marriage are said many ways.
_CANON = {
    **dict.fromkeys("ne nee nes nees nait naquit naissance born birth".split(), "BIRTH"),
    **dict.fromkeys("mort morte meurt deces decede decedee died dies death disparait".split(), "DEATH"),
    **dict.fromkeys("epouse epousent epouser mariage marient married marries wedding".split(), "MARRY"),
}
_EVENT_STOP = set(
    "elle il ils elles est sont etait ete avec dans pour cette celui celle leur leurs puis apres avant lors annee "
    "annees siecle date jour mois elle-meme they she he his her their was were with from into this that year years "
    "century then after before during when".split()
) | set(re.sub(r"\[.*?\]", "", cc.fold(_MONTHS)).replace("|", " ").split())


def _events(text: str, exclude: set[str]) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z]+", cc.fold(text)):
        c = _CANON.get(w)
        if c:
            out.add(c)
        elif len(w) >= 4 and w not in _EVENT_STOP and w not in _STOP and w not in exclude:
            out.add(w[:5])
    return out


def _windows(corpus: str, year: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", corpus or "") if re.search(rf"(?<!\d){year}(?!\d)", s)]


_FULL_DATE = re.compile(rf"\b(\d{{1,2}})(?:er)?\s+({_MONTHS})\s+(1\d{{3}}|20\d\d)\b", re.I)


def _date_ok(text: str, year: int, corpus: str, words: str, subject: set[str]) -> bool:
    y = str(year)
    if re.search(rf"(?<!\d){y}(?!\d)", words or "") or year in _this_years():
        return True
    wins = _windows(corpus, y)
    if not wins:
        return False
    for m in _FULL_DATE.finditer(text):  # « le 4 juillet 1903 »: the day and the month too
        if m.group(3) == y and cc.fold(f"{int(m.group(1))} {m.group(2)} {y}") not in cc.fold(corpus).replace(
                "1er", "1"):  # fmt: skip
            return False
    t = re.sub(r"(?<!\d)(1\d{3}|20\d\d)(?!\d)", " ", text)
    mine = _events(t, subject)
    if not mine:  # a bare date (« Marie Curie (1867-1934) »): the source carries the year
        return True
    return any(mine & _events(win, subject) for win in wins)


_CENTURY = re.compile(r"\b([IVXL]{1,5}|\d{1,2})(?:e|è|ème|eme|th|st|nd|rd)\s+(?:si[èe]cle|century)\b", re.I)
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50}


def _century(raw: str) -> int:
    if raw.isdigit():
        return int(raw)
    total, prev = 0, 0
    for ch in reversed(raw.upper()):
        v = _ROMAN.get(ch, 0)
        total, prev = (total - v, prev) if v < prev else (total + v, v)
    return total


# numbers written as words: a 4B model writes « trois prix Nobel », « à trente-six ans », « en mille neuf cent neuf »
_NUM_WORDS = {
    "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11,
    "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20, "vingts": 20, "trente": 30,
    "quarante": 40, "cinquante": 50, "soixante": 60, "cent": 100, "cents": 100, "mille": 1000,
    "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
    "ninety": 90, "hundred": 100, "thousand": 1000,
}  # fmt: skip
_NUM_RUN = re.compile(r"\b(?:%s)(?:(?:[\s-]+|\s+et\s+|\s+and\s+)(?:%s))*\b" % (("|".join(_NUM_WORDS),) * 2), re.I)
# a lone small number word is a claim only before a counted thing (« trois prix », « 36 ans »), never « les trois
# piliers de la stratégie »
_CLAIM_NOUN = re.compile(
    r"^\s+(?:prix|fois|enfants?|ans|livres?|m[ée]dailles?|victoires?|titres?|brevets?|films?|albums?|romans?|"
    r"mandats?|[ée]lections?|records?|buts?|troph[ée]es|oscars?|c[ée]sars?|times|children|years|books|prizes?|"
    r"awards?|medals?|titles?|patents?|novels?|terms?|goals?)\b",
    re.I,
)


def _value(run: str) -> int:
    toks = [t for t in re.split(r"[\s-]+", cc.fold(run)) if t not in ("et", "and")]
    total = current = 0
    prev = ""
    for t in toks:
        v = _NUM_WORDS.get(t, 0)
        if v == 100:
            current = (current or 1) * 100
        elif v == 1000:
            total += (current or 1) * 1000
            current = 0
        elif v == 20 and prev == "quatre":
            current += 80 - 4
        else:
            current += v
        prev = t
    return total + current


def _number_words(text: str) -> list[int]:
    out = []
    for m in _NUM_RUN.finditer(text or ""):
        run = m.group(0)
        single = not re.search(r"[\s-]", run.strip())
        if single and (cc.fold(run) in ("deux", "two", "neuf", "cent", "cents", "mille", "six") and
                       not _CLAIM_NOUN.match(text[m.end():])):  # fmt: skip
            continue
        if single and _NUM_WORDS.get(cc.fold(run), 0) < 13 and not _CLAIM_NOUN.match(text[m.end():]):
            continue
        v = _value(run)
        if v >= 3:
            out.append(v)
    return out


_SAID = re.compile(
    r"\b(?:a d[ée]clar[ée]|a dit|disait|aurait dit|a affirm[ée]|affirmait|a [ée]crit|[ée]crivait|aimait dire|"
    r"said|stated|wrote|once said|declared|claimed)\s+(?:que\s+|qu['’]|that\s+)(.{12,300})",
    re.I,
)
_KIN = re.compile(
    r"\b(?:fille|fils|[ée]pouse|[ée]poux|mari|femme|p[èe]re|m[èe]re|fr[èe]re|s(?:œ|oe)ur|ni[èe]ce|neveu|[ée]l[èe]ve|"
    r"disciple|daughter|son|wife|husband|father|mother|brother|sister|niece|nephew|student|pupil)\s+"
    r"(?:de\s+|d['’]|du\s+|of\s+)((?:[A-ZÀ-Ý][\wÀ-ÿ'’-]+)(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]+)*)"
)


def problem(text: str, corpus: str, words: str, *, figures: bool = True, subject: str = "") -> str:
    """Why this point must go ('' when it may stay): a date, a century, a figure (digits or words), a quotation
    (direct or « a déclaré que… ») or a family tie no source carries, or a quotation of an invented author. A year
    must sit near the same event in the source, not merely somewhere in it."""
    t = re.sub(r"\[\^?\d{1,2}\]", " ", text or "")
    if cc.GENERIC_AUTHOR.search(t) and (cc.quotations(t) or re.search(r"citation|quote", t, re.I)):
        return "quote_author"
    for q in cc.quotations(t):
        if not cc.quote_supported(q, corpus, words):
            return "quote"
    for m in _SAID.finditer(t):
        if not cc.quote_supported(m.group(1), corpus, words, ratio=0.6):
            return "quote"
    sub = _fold_words(subject)
    for y in cc.dates(t):
        if not _date_ok(t, y, corpus, words, sub):
            return "date"
    for m in _CENTURY.finditer(t):
        c = _century(m.group(1))
        if cc.fold(m.group(0)) in cc.fold(words or ""):
            continue
        years = {int(y) for y in re.findall(r"(?<!\d)(1\d{3}|20\d\d)(?!\d)", corpus or "") if (int(y) - 1) // 100 + 1 == c}
        if not any(_date_ok(t.replace(m.group(0), " "), y, corpus, words, sub) for y in years):
            return "date"
    if figures and cc.unsupported(t, cc.allowed_figures(words, corpus)):
        return "figure"
    allowed = cc.allowed_figures(words, corpus) | {float(y) for y in re.findall(r"(?<!\d)(1\d{3}|20\d\d)(?!\d)",
                                                                                f"{words}\n{corpus}")}  # fmt: skip
    for v in _number_words(t):
        if 1000 <= v <= 2100:
            if not _date_ok(re.sub(_NUM_RUN, f" {v} ", t), v, corpus, words, sub):
                return "date"
        elif not cc.on_page(float(v), allowed) and not any(cc.fold(w) in cc.fold(f"{words}\n{corpus}") for w in
                                                            _NUM_RUN.findall(t)):  # fmt: skip
            return "figure"
    pool = cc.fold(f"{words}\n{corpus}")
    for m in _KIN.finditer(t):
        if not all(w in pool for w in cc.fold(m.group(1)).split() if len(w) >= 3):
            return "name"
    return ""


@dataclass
class Audit:
    dropped: dict = field(default_factory=dict)  # reason -> count
    names: int = 0  # unsupported names (counted, not dropped; a family tie no source carries is dropped)
    trimmed: int = 0  # titles, subtitles or notes cut of an unsupported date or quotation

    @property
    def removed(self) -> int:
        return sum(self.dropped.values())

    def count(self, why: str) -> None:
        self.dropped[why] = self.dropped.get(why, 0) + 1

    def as_dict(self) -> dict:
        return {"removed": self.removed, **{f"removed_{k}": v for k, v in self.dropped.items()},
                "unsupported_names": self.names, **({"trimmed": self.trimmed} if self.trimmed else {})}  # fmt: skip


@dataclass
class Evidence:
    """What a point may rest on: the sources (``corpus``), the user's words (this request, earlier messages, files
    read, the version being edited) and the text carried over unchanged from that version or the conversation
    (``keep``: never re-audited, the user's own material is never removed)."""

    corpus: str = ""
    words: str = ""
    keep: str = ""
    subject: str = ""

    def __post_init__(self):
        self._keep = cc.fold(re.sub(r"\[\^?\d{1,2}\]", " ", self.keep or ""))

    def kept(self, text: str) -> bool:
        t = cc.fold(re.sub(r"\[\^?\d{1,2}\]", " ", text or "")).strip(" .;:")
        return len(t) >= 8 and t in self._keep


def _as_evidence(corpus, words: str) -> Evidence:
    return corpus if isinstance(corpus, Evidence) else Evidence(str(corpus or ""), words or "")


def _keep(text: str, ev: Evidence, a: Audit, figures: bool) -> bool:
    if ev.kept(text):
        return True
    why = problem(text, ev.corpus, ev.words, figures=figures, subject=ev.subject)
    if why:
        a.count(why)
        return False
    a.names += len(cc.unsupported_names(re.sub(r"\[\^?\d{1,2}\]", " ", text or ""), ev.corpus, ev.words))
    return True


_PAREN_DATE = re.compile(r"\s*\([^()]*\b(1\d{3}|20\d\d)\b[^()]*\)")


def _trim_title(title: str, ev: Evidence, a: Audit) -> str:
    """A title keeps its words, never an unsupported date or quotation: « Marie Curie (1867-1935) » -> « Marie
    Curie », « 1925 : un laboratoire à Lyon » -> « Un laboratoire à Lyon »."""
    t = str(title or "")
    if not t or ev.kept(t) or not problem(t, ev.corpus, ev.words, figures=False, subject=ev.subject):
        return t
    out = t
    for q in cc.quotations(out):
        if not cc.quote_supported(q, ev.corpus, ev.words):
            out = re.sub(r"[«“\"]\s*" + re.escape(q) + r"\s*[»”\"](?:\s*[—–-]\s*[^,.;:]+)?", " ", out)
    if cc.GENERIC_AUTHOR.search(out):
        out = re.split(r"\s*[—–-]\s*(?=[^—–-]*$)", out)[0]
    sub = _fold_words(ev.subject)
    out = _PAREN_DATE.sub(lambda m: "" if any(not _date_ok(out, int(y), ev.corpus, ev.words, sub) for y in re.findall(
        r"(?<!\d)(1\d{3}|20\d\d)(?!\d)", m.group(0))) else m.group(0), out)  # fmt: skip
    for y in cc.dates(out):
        if not _date_ok(out, y, ev.corpus, ev.words, sub):
            out = re.sub(rf"(?:\b(?:en|in|depuis|since|d[èe]s|from|vers|around|le|on)\s+)?(?:\d{{1,2}}(?:er)?\s+"
                         rf"(?:{_MONTHS})\s+)?(?<!\d){y}(?!\d)", " ", out, flags=re.I)  # fmt: skip
    out = _CENTURY.sub(lambda m: m.group(0) if not problem(m.group(0), ev.corpus, ev.words, figures=False) else " ",
                       out)  # fmt: skip
    out = re.sub(r"\s{2,}", " ", out).strip(" :–—-,;()")
    out = re.sub(r"^\s*[:–—-]\s*", "", out)
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    if out != t:
        a.trimmed += 1
    return out


def _trim_text(text: str, ev: Evidence, a: Audit, figures: bool = True) -> str:
    """Notes or a paragraph: the sentences no source carries go."""
    sents = re.split(r"(?<=[.!?])\s+", str(text or ""))
    kept = [s for s in sents if not s.strip() or _keep(s, ev, a, figures)]
    return " ".join(kept).strip()


def audit_block(block: dict, corpus, words: str, a: Audit, *, figures: bool = False) -> None:
    """A canvas block (deck slide or doc section): its title (dates trimmed), points, sentences, items and notes
    checked one by one. ``figures`` False when the caller already ran its own figure check
    (progressive.check_figures). ``corpus``: the sources' text, or an ``Evidence``."""
    ev = _as_evidence(corpus, words)
    if block.get("title"):
        block["title"] = _trim_title(block["title"], ev, a) or block["title"]
    if block.get("notes"):
        block["notes"] = _trim_text(block["notes"], ev, a, figures)
    keep_parts = []
    for p in block.get("parts") or []:
        t = p.get("t")
        if t == "list":
            items = [x for x in p.get("items") or [] if _keep(str(x), ev, a, figures)]
            if not items:
                continue
            p["items"] = items
        elif t in ("text", "callout"):
            kept = _trim_text(p.get("text") or "", ev, a, figures)
            if not kept:
                continue
            p["text"] = kept
        elif t == "quote":
            text = f"« {p.get('text') or ''} » {p.get('by') or ''}"
            if ev.kept(str(p.get("text") or "")):
                keep_parts.append(p)
                continue
            if cc.GENERIC_AUTHOR.search(str(p.get("by") or "")):
                a.count("quote_author")
                continue
            if not cc.quote_supported(str(p.get("text") or ""), ev.corpus, ev.words):
                a.count("quote")
                continue
            if not _keep(text, ev, a, figures):
                continue
        elif t in ("kpi", "timeline", "steps", "cards"):
            items = [x for x in p.get("items") or [] if _keep(" ".join(str(v) for v in (x.values() if isinstance(
                x, dict) else [x])), ev, a, figures)]  # fmt: skip
            if not items:
                continue
            p["items"] = items
        elif t == "compare":
            for col in p.get("columns") or []:
                col["items"] = [x for x in col.get("items") or [] if _keep(str(x), ev, a, figures)]
        elif t == "table":
            rows = p.get("rows") or []
            kept = rows[:1] + [r for r in rows[1:] if _keep(" ".join(map(str, r)), ev, a, figures)]
            if len(kept) < 2:
                continue
            p["rows"] = kept
        keep_parts.append(p)
    block["parts"] = keep_parts


def audit_args(tool: str, args: dict, corpus, words: str = "") -> tuple[dict, Audit]:
    """make_slides / make_document arguments (the trained tools): the title, subtitle, every slide title (dates
    trimmed), bullet, note, heading and sentence checked; a slide or a section whose every point went is dropped
    (never a title left alone to say what was invented). ``corpus``: the sources' text, or an ``Evidence``."""
    ev = _as_evidence(corpus, words)
    a = Audit()
    out = dict(args)
    if out.get("title"):
        out["title"] = _trim_title(str(out["title"]), ev, a) or out["title"]
    if out.get("subtitle"):
        sub = str(out["subtitle"])
        if not ev.kept(sub) and problem(sub, ev.corpus, ev.words, subject=ev.subject):
            trimmed = _trim_title(sub, ev, a)
            out["subtitle"] = trimmed if trimmed and not problem(trimmed, ev.corpus, ev.words,
                                                                 subject=ev.subject) else ""  # fmt: skip
            if not out["subtitle"]:
                a.trimmed += 1
    if tool == "make_slides":
        slides = []
        for s in out.get("slides") or []:
            if not isinstance(s, dict):
                continue
            s = dict(s)
            had = [b for b in s.get("bullets") or []]
            s["bullets"] = [b for b in had if _keep(str(b), ev, a, True)]
            if had and not s["bullets"]:
                a.count("slide")
                continue
            s["title"] = _trim_title(str(s.get("title") or ""), ev, a) or s.get("title")
            if s.get("notes"):
                s["notes"] = _trim_text(str(s["notes"]), ev, a)
            slides.append(s)
        if not slides and any(isinstance(s, dict) for s in args.get("slides") or []):  # all of it invented
            first = next(s for s in args["slides"] if isinstance(s, dict))
            slides = [{"title": _trim_title(str(first.get("title") or ""), ev, a) or out.get("title"), "bullets": []}]
        out["slides"] = slides
    elif tool == "make_document":
        secs = []
        for s in out.get("sections") or []:
            if not isinstance(s, dict):
                continue
            s = dict(s)
            had = str(s.get("content") or "").strip()
            paras = []
            for para in str(s.get("content") or "").split("\n"):
                sents = re.split(r"(?<=[.!?])\s+", para)
                paras.append(" ".join(x for x in sents if not x.strip() or _keep(x, ev, a, True)))
            s["content"] = "\n".join(paras).strip()
            if had and not s["content"]:
                a.count("section")
                continue
            if s.get("heading"):
                s["heading"] = _trim_title(str(s["heading"]), ev, a) or s["heading"]
            secs.append(s)
        out["sections"] = secs
    return out, a


def corpus_of(sheet: Sheet) -> str:
    return sheet.corpus + "\n" + "\n".join(t for _, t in sheet.lines)


def evidence(sheet: Sheet | None, words: str = "", keep: str = "", extra: str = "") -> Evidence:
    """The audit's evidence for a turn: the sheet (empty when nothing was found: then only the user's words count)."""
    corpus = (corpus_of(sheet) if sheet is not None and sheet.found else "") + ("\n" + extra if extra else "")
    return Evidence(corpus, words, keep, sheet.subject if sheet is not None else "")


_WIKI_URL = re.compile(r"https://(?:[a-z]{2,3})\.wikipedia\.org/wiki/([^\s)#?»\]]+)")


def subject_of(doc) -> Choice | None:
    """The researched subject of a deck or a document being edited: its Wikipedia source (tool data the first
    version cited), never a guess. « Ajoute une diapo sur ses prix Nobel » then reuses the same cached card."""
    from urllib.parse import unquote

    if not isinstance(doc, dict):
        return None
    flat = cc.flat_text({k: doc.get(k) for k in ("sources", "footnotes", "blocks")})
    from birds.harness.tools.opendata import about

    if any(p in flat for p in about.PAGE.values()):  # a deck about Bird: its official card again, never the web
        return Choice("Bird Models", "entity", "base", own="company")
    m = _WIKI_URL.search(flat)
    if not m:
        return None
    title = unquote(m.group(1)).replace("_", " ").strip()
    return Choice(title[:80], "entity", "base") if len(title) >= 2 else None
