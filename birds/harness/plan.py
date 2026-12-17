"""The task plan: the deliverables a request asks for, read from the user's own words, and checked before the
final answer.

A 4B model given « fais un tableau des lignes avec les totaux, puis prépare un mail » often makes the table and
stops: it forgets the totals and the mail. The harness therefore extracts a checklist deterministically (no model
call), shows it compactly to the model, ticks it from what really happened (tool steps that succeeded, the text of
the answer and of the files), and before the final answer reminds the model ONCE of what is still missing. What
cannot be done is reported plainly (« partiellement fait : mail manque »), never claimed.

Only deliverables named with a verb of making or an indefinite article count (« prépare un mail », « et un
tableur »): « résume ce mail » or « d'après le tableau » name an input, not a deliverable. Two kinds are enforced
even alone, because answering without them is answering before the result: reading an attached document, and an
explicit search ask (« cherche … » as an imperative, « sur internet », « fais une recherche »; never « je
cherche à comprendre » or « je recherche un stagiaire »). Any other plan is used only when it has two items or
more; an ordinary one-deliverable turn keeps its prompt byte for byte. A link is a page to read only when the
request says so (« lis / résume / que dit cette page », or a link sent alone); a link to put in a mail or a
signature is content.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import asdict, dataclass

from birds.harness import deliveries

_CREATE = (
    r"(?:fai[st]e?s?|faire|faites|refai\w*|cr[ée]\w*|g[ée]n[èée]r\w*|pr[ée]par\w*|r[ée]dig\w*|[ée]cri(?:s|re|vez|t)|"
    r"produi\w*|mont\w*|construi\w*|dress\w*|[ée]tabli\w*|mets|mettre|mettez|mets-les|ajout\w*|envoi\w*|envoy\w*|"
    r"propos\w*|sors|sortir|transform\w*|convert\w*|make|create|generate|prepare|draft|write|build|produce|put|add|"
    r"send|compose|turn|give\s+me|donne[sz]?(?:-moi)?)"
)
# a noun preceded by these is an input (« résume ce mail », « à partir du document »), not a deliverable
_INPUT_BEFORE = re.compile(
    r"(?:\b(?:de|du|des|d['’]|dans|from|of|in|sur|selon|d'après|ce|cet|cette|ces|this|that|these|those|mon|ma|mes|"
    r"votre|vos|notre|nos|your|our|my|joint|jointe|attached)\s+(?:(?:le|la|les|l['’]|the|ce|cette|ces)\s*)?)$",
    re.I,
)
_INDEF = re.compile(r"\b(?:un|une|des|a|an|some|deux|trois|quatre|two|three)\s+((?:[\w-]+\s+){0,2})$", re.I)
# the article nearest to the noun, definite or not: the words between them must not be another noun
_ARTICLE = re.compile(
    r"(?:\b(?:un|une|des|le|la|les|a|an|the|some|deux|trois|quatre|two|three)\s+|\bl['’])((?:[\w-]+\s+){0,3})$",
    re.I,
)
# words that may stand between an article and the deliverable without being the noun it governs (« un petit mail »)
_ADJ = re.compile(
    r"(?:petite?s?|courte?s?|brefs?|br[eè]ves?|nouve(?:au|aux|lle|lles|l)|belles?|beaux?|bon(?:ne)?s?|simples?|"
    r"jolie?s?|grande?s?|gros(?:se)?s?|autres?|seule?s?|vraie?s?|premi[eè]re?s?|derni[eè]re?s?|rapides?|mini|"
    r"claire?s?|soign[ée]e?s?|professionnel(?:le)?s?|formel(?:le)?s?|deuxi[eè]me|troisi[eè]me|seconde?|"
    r"deux|trois|quatre|cinq|six|\d+|short|quick|new|simple|nice|small|brief|clean|final|other|first|second|"
    r"two|three|four|five|professional|formal|polite|draft|petit-\w+)",
    re.I,
)
# with a verb of making, « un fichier Excel », « un document Word », « un tableau Excel » make the file
_FILE = re.compile(r"(?:fichiers?|documents?|feuilles?|tableaux?|files?|tables?)", re.I)
_HOWTO = re.compile(r"\b(?:comment|how\s+(?:do|to|can|should|would))\b", re.I)
_BREAK = re.compile(r"[.!?\n]")

KINDS = {  # kind -> (noun pattern, tools that make it, FR label, EN label)
    "mail": (r"e-?mails?|mails?|courriels?|messages?(?=\s+(?:à|a|au|aux|pour|to|for)\b)|r[ée]ponses?(?=\s+(?:à|au)\b)",
             ("draft_email",), "mail", "email"),
    "slides": (r"pr[ée]sentations?|prez|diaporamas?|diapo\w*|(?:\d+-)?slides?|decks?|powerpoints?|pptx",
               ("make_slides",), "présentation", "slides"),
    "document": (r"documents?(?:\s+word)?|docx|compte[- ]rendus?|comptes[- ]rendus|rapports?|reports?|"
                 r"notes?\s+de\s+(?:synth[èe]se|cadrage|service|frais)|proc[ée]dures?|m[ée]mos?|minutes|"
                 r"word\b", ("make_document",), "document", "document"),
    "sheet": (r"tableurs?|excel|xlsx|spreadsheets?|feuilles?\s+de\s+calcul|classeurs?",
              ("make_sheet",), "tableur", "spreadsheet"),
    "table": (r"tableaux?(?!\s+de\s+bord)|tables?(?!\s+ronde)", (), "tableau", "table"),
}  # fmt: skip
_ANY_NOUN = re.compile(r"\b(?:" + "|".join(n for n, *_ in KINDS.values()) + r")\b", re.I)
_TOTALS = re.compile(r"\b(?:totaux|totals|(?:avec|with|et|and|un|a|mon|ton|son|notre|votre|leur|my|your|our|their)\s+total|sous-totaux|subtotals?|total\s+(?:ttc|ht|g[ée]n[ée]ral)|le\s+total|"
                     r"du\s+total|les\s+totaux|the\s+total|somme\s+(?:des|totale))\b", re.I)  # fmt: skip
_SUMMARY = re.compile(r"\b(?:r[ée]sum\w*|synth[èe]se|synth[ée]tis\w*|summar\w*|tl;?dr)\b", re.I)
_COMPARE = re.compile(r"\b(?:compar\w*|versus)\b", re.I)
_SEARCH_VERB = r"(?:cherche|cherchez|chercher|recherche|recherchez|rechercher|trouve|trouvez|trouver|search|look\s+up)"
_SEARCH = re.compile(
    # an explicit web wording, whoever the subject: « je cherche sur internet … », « trouve en ligne … »
    r"\b" + _SEARCH_VERB + r"\b[^.!?\n]{0,60}?\b(?:sur|dans|on)\s+(?:le\s+|the\s+)?(?:web|internet|google|net)\b|"
    r"\b" + _SEARCH_VERB + r"\s+(?:en\s+ligne|online)\b|"
    r"\b(?:fai[st]e?s?|faire|lance[sz]?|lancer|do|run)\s+(?:une|des|a)\s+(?:petite\s+)?(?:recherches?|web\s+search|search)\b|"
    # an imperative at the start of a clause (« Cherche les … », « puis recherche … », « peux-tu chercher … »),
    # never « je / nous / on cherche » (I am looking for) nor « cherche à comprendre » (I try to)
    r"(?:^|[.!?;:\n]\s*|,\s*|\b(?:et|puis|ensuite|alors|aussi|stp|svp|please|and|then)\s+|"
    r"\b(?:peux|pourrais|pouvez|pourriez)[- ](?:tu|vous)\s+(?:me\s+)?|\b(?:tu\s+peux|vous\s+pouvez)\s+(?:me\s+)?|"
    r"\b(?:can|could)\s+you\s+)"
    r"(?:cherche|cherchez|chercher|recherche|recherchez|rechercher|search(?:\s+for)?|look\s+up)\b(?!\s+[àa]\b)",
    re.I,
)
_URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
# a link is to read only when the request says so; a link to include (« lien d'inscription : … », « ajoute ce lien
# à ma signature ») is content, not a page to fetch
_READ_LINK = re.compile(
    r"\b(?:lis|lisez|lire|relis|r[ée]sum\w*|synth[ée]tis\w*|analys\w*|consulte[sz]?|consulter|parcour\w*|"
    r"regarde[sz]?|extrai[st]|extraire|que\s+dit|ce\s+que\s+dit|qu['’]est-ce\s+que\s+dit|d['’]apr[èe]s\s+(?:cette|"
    r"ce|cet|la|le)|selon\s+(?:cette|ce|cet|la|le)|read|summari[sz]e|summary|analy[sz]e|what\s+does|look\s+at|"
    r"according\s+to|tl;?dr|v[ée]rifie\s+(?:ce|cette|la|le)\s+(?:page|lien|site|article))\b",
    re.I,
)
_ATTACHED = re.compile(r"\[(?:Fichier joint|Attached file)\s*:\s*([^\]\n]+)\]")

LABELS = {
    "totals": ("totaux", "totals"),
    "summary": ("synthèse", "summary"),
    "compare": ("comparaison", "comparison"),
    "search": ("recherche web", "web search"),
    "page": ("lecture de la page", "reading the page"),
    "read": ("lecture de {name}", "reading {name}"),
    "chart": ("graphique", "chart"),
}
TOOLS_OF = {
    # a lookup tool answers « cherche … » too: « cherche un garage à Versailles » is answered by find_places
    "search": ("web_search", "read_page", "find_places", "find_company", "convert_currency", "get_weather"),
    "page": ("read_page",),
    "read": ("read_file",),
    "chart": ("make_chart",),
}
ON_THE_COMPUTER = {"run_command", "run_python", "file_job"}  # Bird Runner works on the conversation's files itself
# shown to the model, after a tool result, when the plan has two items or more
WHAT_TO_DO = {
    "mail": "call draft_email",
    "slides": "call make_slides",
    "document": "call make_document",
    "sheet": "call make_sheet",
    "chart": "call make_chart",
    "table": "write it as a Markdown table in your answer (or put it in the file you make)",
    "totals": "write the totals with their exact figures",
    "summary": "write it in your answer",
    "compare": "write it in your answer",
    "search": "call web_search first; do not answer from memory",
    "page": "call read_page on the link first",
    "read": "call read_file on the attached file first; do not answer before reading it",
}
ENFORCED_ALONE = {"read", "search"}  # a link to read is checked only within an active plan


@dataclass
class Item:
    kind: str
    label: str
    at: int  # where the request names it (the checklist follows the request's order)
    path: str = ""  # read: the attached file
    done: bool = False  # already done by the harness before the run (a table it read and computed on)


_COORD = re.compile(r"(?:\bet|\bpuis|\bainsi\s+qu['’]?e?|\band|\bthen|\bplus|\bavec|\bwith)\s+"
                    r"(?:(?:un|une|des|le|la|les|l['’]|a|an|the)\s*)?(?:\w+\s+){0,2}$", re.I)  # fmt: skip


# a clause hanging off a noun already named (« un mail qui annonce une présentation », « un mail pour demander un
# rapport », « … de m'envoyer un tableau »): what it names is the content of that noun, not a deliverable
_SUBORD = re.compile(
    r"\b(?:un|une|des|le|la|les|l['’]|a|an|the)\s*[\w-]+[^.!?\n]*?"
    r"(?P<sub>\b(?:qui|que|qu['’]|which|that)\b|\b(?:pour|afin\s+de|to)\s+(?:(?:l['’]|le|la|les|lui|leur|me|m['’]|"
    r"nous|vous|en|y|them|him|her|it)\s*)*[\w-]+(?:er|ir|re)\b|\bde\s+(?:m['’]|me|nous|lui|leur|t['’]|te)\s*"
    r"[\w-]+(?:er|ir|re)\b)",
    re.I,
)
_RESTART = re.compile(r"(?:,|;|\b(?:et|puis|ensuite|avec|ainsi\s+qu['’]?e?|and|then|with|plus)\b)", re.I)
# after « : » the words are the content (« réponds à ce mail : … une présentation ? »); a deliverable still counts
# there only when coordinated with a verb of making or an article (« … : janvier 120, mars 160, puis prépare un mail »)
_AFTER_COLON = re.compile(r"\b(?:et|puis|ensuite|and|then)\s+(?:" + _CREATE + r"\b|(?:un|une|des|a|an)\b)", re.I)


def _subordinate(before: str) -> bool:
    """``before`` ends inside a clause that hangs off another noun, with no coordination since."""
    found = list(_SUBORD.finditer(before))
    m = found[-1] if found else None
    return bool(m) and not _RESTART.search(before[m.end("sub") :])


def _deliverable(text: str, start: int, kind: str) -> bool:
    """The noun at ``start`` is asked for: an indefinite article right before it, or a verb of making shortly
    before it in the same sentence, and it is not introduced as an input (« de ce mail »). The article must govern
    this noun: « une formule Excel », « une macro Excel » ask for a formula, not a spreadsheet; only adjectives
    (« un petit mail ») or, after a verb, « fichier / document / tableau » (« crée un fichier Excel ») may stand
    between them. A how-to question (« comment faire un tableau croisé ») asks for no deliverable. A verb that already
    governs another deliverable (« crée un tableur avec les colonnes nom, prénom, email ») needs « et / puis /
    avec » before this one; « envoie / envoyer » only makes a mail (« envoyer le compte rendu » sends a file)."""
    before = text[max(0, start - 70) : start]
    cut = max((m.end() for m in _BREAK.finditer(before)), default=0)
    before = before[cut:]
    if _INPUT_BEFORE.search(before) or _subordinate(before):
        return False
    how = list(_HOWTO.finditer(before))
    if how and not re.search(r"\b(?:et|puis|ensuite|and|then)\b", before[how[-1].end() :], re.I):
        return False  # « comment faire un tableau croisé … », « how do I make a chart »: a question, not a deliverable
    m = _INDEF.search(before)
    made = re.search(r"\b" + _CREATE + r"\b", before, re.I)
    if m and all(_ADJ.fullmatch(w) or (made and _FILE.fullmatch(w)) for w in m.group(1).split()):
        return True
    verbs = list(re.finditer(r"\b" + _CREATE + r"\b", before, re.I))
    if not verbs:
        return False
    verb = verbs[-1]
    if re.match(r"envo", verb.group(0), re.I) and kind != "mail":
        return False
    gap = before[verb.end() :]
    if _ANY_NOUN.search(gap) and not _COORD.search(gap):
        return False
    art = _ARTICLE.search(gap)  # « donne-moi une formule Excel »: Excel is not what is made, the formula is
    return not art or all(_ADJ.fullmatch(w) or _FILE.fullmatch(w) for w in art.group(1).split())


def extract(request: str, lang: str = "fr", message: str = "", chart: bool = False) -> list[Item]:
    """The checklist of ``request`` (the user's own words). ``message`` is the text the model gets (attachment
    notes); ``chart`` says the harness already reads a clear chart ask (agent.chart_ask)."""
    text = " ".join((request or "").split())
    # quoted words are handed over (« écris "envoie-moi le rapport" sur la carte »): blanked, the offsets stay
    scan = re.sub(r"«[^»]*»|\"[^\"]*\"|“[^”]*”", lambda q: " " * len(q.group(0)), text)
    colon = scan.find(":")
    en = lang == "en"
    items: dict[str, Item] = {}

    def add(kind: str, at: int, label: str | None = None, path: str = "") -> None:
        if kind not in items:
            items[kind] = Item(kind, label or LABELS[kind][en], at, path)

    for kind, (noun, _tools, fr, eng) in KINDS.items():
        for m in re.finditer(r"\b(?:" + noun + r")\b", scan, re.I):
            if _deliverable(scan, m.start(), kind):
                add(kind, m.start(), eng if en else fr)
                break
    if colon >= 0 and any(i.at < colon for i in items.values()):
        for k in [k for k, i in items.items() if i.at > colon and not _AFTER_COLON.search(scan[colon : i.at])]:
            items.pop(k)  # « rédige une réponse à ce mail : … une présentation ? »: the pasted text names it
    if "sheet" in items:
        items.pop("table", None)  # « un tableau dans un tableur / Excel »: the spreadsheet is the table
    if chart:
        m = re.search(r"graph\w*|courbe|diagramme|camembert|histogramme|chart|plot|visuali\w*", text, re.I)
        add("chart", m.start() if m else len(text))
    m = _TOTALS.search(text)
    if m:
        add("totals", m.start())
    m = _SUMMARY.search(text)
    if m and not re.search(r"notes?\s+de\s+synth[èe]se", text, re.I):
        add("summary", m.start())
    m = _COMPARE.search(text)
    if m:
        add("compare", m.start())
    m = _SEARCH.search(text)
    if m:
        add("search", m.start())
    m = _URL.search(text)
    if m and (_READ_LINK.search(text) or len(_URL.sub(" ", text).split()) <= 2):
        add("page", m.start())  # « résume https://… », « que dit cette page : https://… », or a link alone
    from birds.harness.runner import computer_only

    # an archive or a database is never « read »: the console opens it (no read_file owed, no reminder)
    names = [n.strip() for n in _ATTACHED.findall(message or "") if not computer_only(n.strip())]
    if names:
        short = names[0].rsplit("/", 1)[-1]
        add("read", -1, LABELS["read"][en].format(name=short), names[0])
        # a table the harness read and computed on (birds/harness/analysis/hooks.py: its note is in the message):
        # read already, never « lecture … manque » nor a reminder to call read_file (owner's report, 04/12/2026)
        if any(f"{w} {q}{short}" in (message or "") for w in ("[Bird a analysé", "[Bird a lu", "[Bird analysed",
                                                                  "[Bird read") for q in ("« ", "'")):  # fmt: skip
            items["read"].done = True
        # agent vs Qwen Code (live 11/12/2026, J8): the harness drew the chart of its analysis (hooks.NOTE ends so
        # only when it did): « graphique » is done, never « unavailable » beside the chart shown
        if "chart" in items and any(CHART_SHOWN[k] in (message or "") for k in CHART_SHOWN):
            items["chart"].done = True
    return sorted(items.values(), key=lambda i: i.at)


# the end of birds/harness/analysis/hooks.NOTE when the analysis drew its chart
CHART_SHOWN = {"fr": "il est affiché, avec son graphique.]", "en": "it is shown, with its chart.]"}


# ---------------------------------------------------------------- a question about now

# Used only when the router is off or failed (its ``needs_web`` decides otherwise): a question about the present
# (« qui est le Premier ministre en ce moment ? », « qui a gagné le match hier ? », « who is the current CEO of
# Renault? ») is answered after a search, never from memory. A safety net, not the decision: a question form is
# required, and a deliverable, a how-to or a question about the user's own things never counts.
_NOW = re.compile(
    r"\b(?:en\s+ce\s+moment|actuel(?:le)?s?|actuellement|aujourd['’]hui|hier|avant-hier|ce\s+soir|cette\s+semaine|"
    r"ce\s+matin|derni(?:er|ers|[eè]re|[eè]res)\s+(?:nouvelles|actualit[ée]s|r[ée]sultats?|news)|score|scores|"
    r"[ée]lections?|sondages?|current(?:ly)?|right\s+now|at\s+the\s+moment|nowadays|yesterday|tonight|"
    r"this\s+(?:week|morning)|latest\s+(?:news|results?|score)|election|polls?)\b",
    re.I,
)
_QUESTION = re.compile(
    r"^\s*(?:qui|quel(?:le)?s?|quand|combien|o[uù]|est-ce\s+qu|y\s+a-t-il|c['’]est\s+qui|who|what|which|when|"
    r"where|how\s+(?:much|many)|is|are|did|does|has)\b|\?\s*$",
    re.I,
)
_MINE = re.compile(r"\b(?:mon|ma|mes|notre|nos|my|our|je|j['’]|i)\b", re.I)


def asks_now(request: str) -> bool:
    """The parsers' guess, when the router is off: a question about the present that only a search can answer."""
    text = " ".join((request or "").split())
    if not text or len(text) > 300 or not _NOW.search(text) or not _QUESTION.search(text):
        return False
    if _HOWTO.search(text) or _MINE.search(text) or _ANY_NOUN.search(text):
        return False  # « comment … », « mon rendez-vous de ce soir », « un mail pour aujourd'hui »
    return True


def with_search(items: list[Item], lang: str, at: int) -> list[Item]:
    """The checklist with the web search item (the router said the answer needs the web): the final check then
    reminds the model once to search before it answers."""
    if any(i.kind == "search" for i in items):
        return items
    return sorted([*items, Item("search", LABELS["search"][lang == "en"], at)], key=lambda i: i.at)


# on a canvas turn the canvas itself is the deck, document or sheet, and it holds the tables, totals, chart and
# summary the request asks for; only what lies outside it stays to check (a mail beside it, a search, a file to read)
_BESIDE_CANVAS = {"mail", "search", "page", "read"}
# a script, a web page or a diagram: the nouns of the request say what the program does (« un script qui génère un
# fichier Excel et envoie un mail »), never what the turn delivers
_PROGRAM_CANVAS = {"code", "diagram", "page"}


def for_canvas(items: list[Item], kind: str) -> list[Item]:
    """The items of a canvas turn of ``kind`` (deck | doc | sheet | code | diagram | page) still to check."""
    keep = {"read", "search", "page"} if kind in _PROGRAM_CANVAS else _BESIDE_CANVAS
    return [i for i in items if i.kind in keep]


def active(items: list[Item]) -> bool:
    """The checklist is shown and checked as a whole only for two items or more."""
    return len(items) >= 2


# ---------------------------------------------------------------- ticking


def _table(text: str) -> bool:
    return len(re.findall(r"(?m)^\s*\|.*\|\s*$", text or "")) >= 3


def _totals(text: str) -> bool:
    return bool(re.search(r"(?is)\b(?:tota\w*|somme|sum)\b.{0,40}?\d|\d[^\n]{0,30}\b(?:au\s+)?total\b", text or ""))


_WRITTEN = {"summary", "compare"}
_CONTRAST = re.compile(
    r"\b(?:plus|moins|aussi|autant)\b[^.!?\n]{0,60}\bqu(?:e\b|['’])|\b(?:contre|versus|vs|tandis que|"
    r"alors que|contrairement|en revanche|écart|diffèrent|en commun|les deux|than|whereas|unlike|in contrast|"
    r"compared (?:to|with)|both|differ|difference)\b|\s[<>]=?\s", re.I,
)
_SYNTHESIS = re.compile(
    r"^(?:en bref|en somme|en résumé|à retenir|résumé|synthèse|points clés|bilan|conclusion|summary|"
    r"pour résumer|to summari[sz]e|in (?:short|brief|summary)|key (?:points|takeaways)|bottom line|"
    r"tl;?dr)\b[\s:,.–—-]*", re.I,
)
_EXAMPLE = re.compile(
    r'«[^«»]*»|“[^“”]*”|‘[^‘’]*’|"[^"\n]*"|(?<!`)`[^`\n]+`(?!`)'
    r"|(?<!\w)'[^'\n]*'(?!\w)"
)
_ACK = re.compile(
    r"^(?:ok(?:ay)?|sure|of course|certainly|bien sûr|d['’]accord|entendu|merci|thank you)\b(?:\W*$|\s*[,–—:]\s*)",
    re.I,
)
# A promise, a hand-off or a receipt can mention both outputs without containing either.
_META = re.compile(
    r"^(?:je (?:vais|peux|dois)|il me (?:faut|manque)|j['’]ai besoin|je vous propose|"
    r"compar(?:e|ez|aison|ison)|résume(?:z)?|summari[sz]e|veuillez|"
    r"(?:pas de|aucune?) (?:résultats?|données?)|no (?:results?|data)|"
    r"i(?:['’]ll| (?:will|can|need|(?:do not|don['’]t) (?:have|know)))|let me|please (?:send|provide|share|try)|"
    r"n['’]h[ée]site[zs]? pas|feel free|merci|thank you|thanks(?! to\b)|bonne (?:journée|soirée|continuation)|"
    r"have a (?:nice|great|good) (?:day|evening)|(?:i )?hope this helps|j['’]espère que|"
    r"you (?:asked|wrote|requested)|vous (?:demandez|avez demandé)|"
    r"voici|voilà|here (?:is|are)|d[ée]sol[ée]e?|sorry|i['’]m (?:sorry|unable)|je refuse|i (?:refuse|decline))\b|"
    r"\b(?:est|sont|is|are)\s+(?:pr[êe]te?s?|termin[ée]e?s?|joint[es]*|ready|done|completed?|attached)\b|"
    r"^(?:c['’]est fait|tout est prêt|ça marche|j['’]ai terminé|all done|à bientôt|(?:kind|best) regards)\W*$", re.I,
)


def _written(kinds: set[str], text: str) -> set[str]:
    """Conservative evidence in visible prose, not a semantic grade. A refusal of one part must not
    erase a separate answer to another. In a combined request, a comparison alone is not a second result."""
    if not kinds & _WRITTEN or not text:
        return set()
    from birds.harness import refusal

    done = set()
    fence = ""
    rows = 0
    # A quoted example may span several sentences. Keep the position of quoted
    # terms ("A" costs less than "B") but never infer a result from their contents.
    for line in _EXAMPLE.sub('""', text).splitlines():
        line = line.strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = ""
            continue
        if match := re.match(r"`{3,}|~{3,}", line):
            fence = match[0]
            continue
        if line.startswith("|"):
            # A list of names or a template with empty cells is not a comparison.
            if line.endswith("|") and not _SEP.fullmatch(line) and sum(
                bool(cell.strip(" \t-.–—…")) for cell in line.split("|")
            ) >= 2:
                rows += 1
                if rows >= 3:
                    done.add("compare")
            continue
        rows = 0
        if line.startswith(("#", ">", "{")):
            continue
        for part in re.split(r"(?<=[.!?…])\s+|;\s+|,\s+(?:mais|but)\s+", line, flags=re.I):
            part = _ACK.sub("", part.strip(" \t#*_•>-").replace("**", ""))
            if not part or part.endswith(("?", ":")) or _REFUSE.search(part):
                continue
            if _META.search(part):
                # An introduction can be followed by the actual answer on the same line.
                part = part.partition(":")[2].strip()
            # Test the claim itself. A "Summary:" heading can precede a promise or refusal.
            body = _SYNTHESIS.sub("", part)
            if not re.search(r"\w|[<>]", body) or not re.search(r"\b\w+\W+\w", body.replace('""', "x")):
                continue
            if _META.search(body) or refusal.insufficient(body) or (
                re.match(r"(?:je|i)\b", body, re.I) and refusal.declines(body)
            ):
                continue
            contrast = _CONTRAST.search(body)
            if contrast:
                done.add("compare")
            if not contrast or "compare" not in kinds or body != part:
                done.add("summary")
    return done


def status(items: list[Item], steps, text: str, offered: set[str], figures_ok: bool = True,
           *, answer: str | None = None, files=()) -> list[dict]:
    """[{kind, label, status}] with status done / todo / failed (the tool ran and failed) / unavailable (the tool
    is not offered on this turn). ``text`` is the answer plus the content of drafts and files made in the run."""
    ok = {s.tool for s in steps if not s.error and s.decision in ("allow", "confirmed")}
    batch = deliveries.Batch(steps)
    evidence = batch.evidence(files)
    tried = {s.tool for s in steps}
    # The agent's aggregate text includes JSON arguments, file titles and draft recipients. Those can
    # supply figures for other checks, but cannot prove a written answer.
    written = _written({it.kind for it in items}, text if answer is None else answer)
    out = []
    for it in items:
        tools = KINDS[it.kind][1] if it.kind in KINDS else TOOLS_OF.get(it.kind, ())
        if getattr(it, "done", False):
            st = "done"
        elif it.kind in evidence.failed or it.kind in evidence.unmatched:
            st = "failed"
        elif batch.done[it.kind] or it.kind in evidence.covered:
            st = "done"
        elif tools:
            if any(t in ok for t in tools):
                st = "done"
            elif it.kind == "table" and (_table(text) or "make_sheet" in ok):
                st = "done"
            elif it.kind == "read" and ok & ON_THE_COMPUTER:
                # a command or a program that ran on Bird's remote computer had the attached file in hand
                # (« dézippe cette archive et compte les lignes »: no read_file is owed after unzip and wc)
                st = "done"
            elif any(t in tried for t in tools):
                st = "failed"
            elif not any(t in offered for t in tools):
                st = "unavailable"
            else:
                st = "todo"
        elif it.kind == "table":
            st = "done" if _table(text) or "make_sheet" in ok else "todo"
        elif it.kind == "totals":
            st = "done" if _totals(text) and figures_ok else "todo"
        else:
            st = "done" if it.kind in written else "todo"
        out.append({"kind": it.kind, "label": it.label, "status": st})
    return out


def missing(statuses: list[dict], enforced_only: bool = False, *, answered: bool = False) -> list[dict]:
    # Ambiguous prose changes the checklist only. Never push back an intentional refusal or ask the
    # model to regenerate an otherwise valid answer based on wording alone.
    return [s for s in statuses if s["status"] == "todo" and (not enforced_only or s["kind"] in ENFORCED_ALONE)
            and not (answered and s["kind"] in _WRITTEN)]


def note(items: list[Item], lang: str) -> str:
    """Appended to the user's message for the model, when the plan is active."""
    steps = " ; ".join(f"{i}. {it.label}" for i, it in enumerate(items, 1))
    if lang == "en":
        return f"\n\n(Bird's note: this request asks for {len(items)} things: {steps}. Do all of them in this turn.)"
    return f"\n\n(Note de Bird : cette demande comporte {len(items)} éléments : {steps}. Fais-les tous dans ce tour.)"


_MARK = {"done": "✓", "todo": "☐", "failed": "✗", "unavailable": "–"}


def progress(statuses: list[dict]) -> str:
    """One line after a tool result: « [Bird checklist: ✓ 1. tableau · ☐ 2. totaux · ☐ 3. mail] »."""
    body = " · ".join(f"{_MARK[s['status']]} {i}. {s['label']}" for i, s in enumerate(statuses, 1))
    return f"\n\n[Bird checklist, not part of the result: {body}]"


def nudge(todo: list[dict], figures: str = "", read_path: str = "") -> str:
    """One reminder for everything still missing (tool message, English like the harness's other reminders)."""
    parts = []
    for s in todo:
        what = WHAT_TO_DO[s["kind"]]
        if s["kind"] == "totals" and figures:
            what += f" from the results: {figures}"
        if s["kind"] == "read" and read_path:
            what = f'call read_file with "path": "{read_path}" first; do not answer before reading it'
        parts.append(f"{s['label']}: {what}")
    return (
        "Not done yet. The user's request also asked for: " + " ; ".join(parts) + ". Do it now, in this turn, then "
        "answer briefly. Do not repeat what is already done."
    )


def to_dict(statuses: list[dict], lang: str, final: bool = False) -> dict:
    """For the UI (event « plan ») and Run.plan."""
    left = [s["label"] for s in statuses if s["status"] != "done"]
    out = {"items": [dict(s) for s in statuses], "done": sum(s["status"] == "done" for s in statuses),
           "total": len(statuses), "final": final}  # fmt: skip
    if final and left:
        out["missing"] = left
        out["partial"] = True
    return out


def settle(plan: dict | None, text: str) -> dict | None:
    """The final checklist (``to_dict(final=True)``) ticked again after the harness wrote the answer itself (a
    computed table result in place of a model that gave up): what that answer holds is done."""
    if not plan or not plan.get("items"):
        return plan
    written = _written({s.get("kind") for s in plan["items"]}, text)
    items = []
    for s in plan["items"]:
        s = dict(s)
        if s.get("kind") in _WRITTEN:
            s["status"] = "done" if s["kind"] in written else "todo"
        elif s.get("status") != "done" and (
            s.get("kind") == "read"
            or (s.get("kind") == "totals" and _totals(text))
            or (s.get("kind") == "table" and _table(text))
        ):
            s["status"] = "done"
        items.append(s)
    out = {**plan, "items": items, "done": sum(s["status"] == "done" for s in items)}
    left = [s["label"] for s in items if s["status"] != "done"]
    out.pop("missing", None)
    out.pop("partial", None)
    if out.get("final") and left:
        out["missing"], out["partial"] = left, True
    return out


def item_dicts(items: list[Item]) -> list[dict]:
    return [asdict(i) for i in items]


# a reminder about these only asked for MORE: the answer given before it is still good and is kept
_ADDITIVE = {"mail", "slides", "document", "sheet", "chart", "table", "totals", "summary", "compare"}


_REFUSE = re.compile(
    r"\b(?:je\s+ne\s+(?:peux|pourrai|suis\s+pas\s+en\s+mesure)|je\s+n['’](?:ai|arrive)\s+pas|impossible\s+de|"
    r"je\s+ne\s+sais\s+pas|i\s+(?:can(?:no|['’])t|am\s+unable|['’]m\s+unable|could\s+not|couldn['’]t)|unable\s+to)\b",
    re.I,
)
_SEP = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")


def _rows(text: str) -> list[str]:
    """Markdown table rows up to spacing and the separator line (« |---| » and « | --- | » are the same table)."""
    out = []
    for line in (text or "").splitlines():
        if re.match(r"^\s*\|.*\|\s*$", line) and not _SEP.match(line):
            out.append("|".join(" ".join(c.split()).lower() for c in line.strip().strip("|").split("|")))
    return out


def _covered(e: str, f: str) -> bool:
    """The new answer already holds the earlier one's substance: its table rows, or most of its words."""
    er, fr = _rows(e), set(_rows(f))
    if er and sum(r in fr for r in er) >= 0.8 * len(er):
        return True
    ew, fw = re.findall(r"\w+", e.lower()), re.findall(r"\w+", f.lower())
    if not ew:
        return True
    bag: dict[str, int] = {}
    for w in fw:
        bag[w] = bag.get(w, 0) + 1
    hit = 0
    for w in ew:
        if bag.get(w):
            bag[w] -= 1
            hit += 1
    return hit / len(ew) > 0.6 or difflib.SequenceMatcher(None, e, f, autojunk=False).ratio() > 0.6


def _drop_refusals(e: str, reasons: set[str]) -> str:
    """Sentences of the earlier answer that refuse a deliverable the reminder then asked for (« Je ne peux pas
    envoyer de mail moi-même. »): kept next to « Le brouillon est prêt », they contradict it."""
    nouns = "|".join(KINDS[k][0] for k in reasons if k in KINDS)
    if not nouns:
        return e
    about = re.compile(r"\b(?:" + nouns + r")\b", re.I)
    lines = []
    for line in e.splitlines():
        if line.lstrip().startswith("|"):
            lines.append(line)
            continue
        parts = re.split(r"(?<=[.!?…])\s+", line)
        kept = [p for p in parts if not (_REFUSE.search(p) and about.search(p))]
        if kept or not line.strip():
            lines.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def merged(earlier: str, final: str, reasons: set[str]) -> str:
    """The final answer after a reminder for a missing deliverable: the earlier answer (« Voici le tableau : … »)
    followed by the new one (« Le brouillon est prêt. »), so the table is not lost. Never after a reminder to read
    or search first, or about figures or language: then the earlier answer was the problem. Not when the new
    answer repeats the earlier one (same table rows, most of its words): the table would appear twice. Sentences
    of the earlier answer that refuse the deliverable then made are dropped."""
    e, f = (earlier or "").strip(), (final or "").strip()
    substance = len(e) >= 160 or bool(re.search(r"(?m)^\s*(?:\|.*\||[-*•]\s|\d+[.)]\s)", e))
    if not substance or not reasons or not reasons <= _ADDITIVE or e in f or _covered(e, f):
        return final
    e = _drop_refusals(e, reasons)
    return e + "\n\n" + f if e else final
