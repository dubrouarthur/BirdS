"""When the canvas opens, from the user's own words only (never the model's): a deck, a document, a web page or
visual code, a diagram. And on a later turn, whether the words ask to change the artifact already open.

Deterministic and conservative: an ordinary office prompt (« rédige un mail », « résume ce document »,
« comment ajouter une diapo dans PowerPoint ? ») never opens it. A how-to question is not a request for a file.
"""

from __future__ import annotations

import re

# Creation verbs only. A request opener (« peux-tu », « can you », « il me faut ») is not one: « peux-tu vérifier ce
# rapport ? » asks about a document, it does not ask for one. A verb right after a determiner is a noun (« le code »).
_MAKE = (
    r"(?<![\w’'-])(?<!\ble )(?<!\bla )(?<!\bun )(?<!\bune )(?<!\bdu )(?<!\bce )(?<!\bmon )(?<!\bton )(?<!\bthe )"
    r"(?<!\bmy )(?<!\ba )"
    r"(?:fai[st]|faire|faites|cr[ée]e[rz]?|pr[ée]pare[rz]?|g[ée]n[èe]re[rz]?|r[ée]dige[rz]?|[ée]cri[st]|[ée]crire|"
    r"[ée]crivez|monte[rz]?|construi[st]|con[cç]oi[st]|produi[st]|d[ée]veloppe[rz]?|code[rz]?|programme[rz]?|"
    r"dessine[rz]?|r[ée]alise[rz]?|propose[rz]?|mets?(?:-moi|-nous)? en forme|transforme[rz]?|"
    r"make|create|build|prepare|draft|write|design|generate|code|turn|draw)"
    r"(?:-(?:moi|nous|lui|en|le|la|les))?"
)
# Between the verb and the noun: determiners, numbers, a few adjectives, « pour lundi » — never another noun
# (« fais une LISTE des slides », « rédige une RÉPONSE au rapport », « prépare un DISCOURS de 2 minutes »).
_FILL = (
    r"(?:l['’]|(?:une?|des|du|le|la|les|mon|ma|mes|notre|nos|ton|ta|tes|votre|vos|ce|cet|cette|ces|a|an|the|my|"
    r"our|this|some|moi|nous|me|m['’]|vite|rapidement|\d{1,3}|deux|trois|quatre|cinq|six|sept|huit|dix|"
    r"petite?s?|courte?s?|nouvel(?:le)?s?|nouveaux?|belles?|beaux?|jolie?s?|vraie?s?|simples?|rapides?|"
    r"compl[eè]te?s?|short|new|quick|nice|simple|full|small|pour (?:demain|lundi|mardi|mercredi|jeudi|vendredi|"
    r"ce soir|la r[ée]union|le comit[ée])|for (?:tomorrow|monday|the meeting))\s+)"
)
_DECK = (r"(?:pr[ée]sentations?|diaporamas?|diapos?(?:itives?)?|slides?|decks?|pitch(?:\s+deck)?|keynote|"
         r"powerpoint|power\s?point|pptx|support(?:s)? de pr[ée]sentation|transparents|presentation)")  # fmt: skip
# Nouns that name a written document. Ambiguous ones are left out (« un discours de 2 MINUTES », « la POLITIQUE de
# remboursement en deux phrases », « un BRIEF pour le photographe en 3 lignes », « un DOSSIER de retraite »).
_DOC = (r"(?:documents?(?:\s+word)?|rapports?|report|note de synth[èe]se|note d['’]information|notes? de cadrage|"
        r"compte[- ]rendus?|comptes[- ]rendus|m[ée]mos?|memo|livre blanc|white ?paper|guide (?:pratique|utilisateur|"
        r"d['’]utilisation|de bonnes pratiques|d['’]accueil)|cahier des charges|proposition commerciale|"
        r"business plan|plan d['’]action|dossier de presse|fiche (?:projet|produit|de poste|technique|pratique)|"
        r"charte|r[èe]glement int[ée]rieur|one[- ]pager|word|docx)")  # fmt: skip
_WEB = (r"(?:page (?:web|html|d['’]accueil)|landing(?: page)?|site (?:web|vitrine|internet)|(?:mini|petit)[- ]?sites?|one[- ]page|website|web ?page|html|css|"
        r"formulaire html|maquette (?:html|web)|prototype (?:html|web)|composant (?:html|web|react)|"
        r"svg|logo svg|ic[ôo]ne svg|animation css|mini[- ]jeu|jeu (?:en|html|javascript|js)|calculatrice|"
        r"compte [àa] rebours|countdown|horloge (?:en|html|js)|widget (?:html|web)|"
        r"visualisation interactive|tableau de bord html|dashboard html|javascript|\bjs\b|"
        r"(?:petite |mini[- ])?(?:application|appli|app) (?:web|html|javascript|js)|web ?app)")  # fmt: skip
# the page families of the code kit (birds/canvas/codekit), named as such (live 28/11/2026: « Fais une page produit… »,
# « Crée une page météo… », « Code un formulaire d'inscription… » were answered in the chat). Unlike _WEB, these
# names also fit another tool or file (« un tableau de bord en Excel », « un quiz en PDF », « un kanban dans
# Notion »): they open the code canvas only when nothing else is named (_ELSEWHERE, _OTHER_FILE).
_PAGE_FAMILY = (r"(?:page (?:produit|de produit|de tarifs?|tarifs|de prix|m[ée]t[ée]o|portfolio|perso(?:nnelle)?|"
        r"d['’][ée]v[ée]nement|de (?:vente|connexion|contact|r[ée]servation|inscription))|"
        r"formulaire (?:d['’]inscription|de contact|de connexion|de r[ée]servation|interactif|web|en ligne)|"
        r"(?:application |appli |app |tableau |outil )?kanban|quiz|"
        r"tableau de bord|"
        # a small app named by what it does (audit 4): « une mini-app minuteur Pomodoro », « un chronomètre »; like
        # every family here, never when a tool or file is named (« un minuteur dans Excel », « … Google Sheets »)
        r"mini[- ]?(?:apps?|applis?|applications?)|minuteurs?|chronom[èe]tres?|pomodoros?|timers?|stopwatch(?:es)?|"
        r"calculators?)")  # fmt: skip
_ELSEWHERE = re.compile(r"\b(?:pdf|word|docx|power ?bi|looker|tableau software|google (?:sheets?|docs?|slides|forms?)|"
                        r"notion|trello|jira|canva|figma|shopify|wordpress|wix|odoo|sharepoint)\b", re.I)  # fmt: skip
# « une todo list en HTML », « un convertisseur d'unités en JavaScript »: a thing, then the web language it is made in
_IN_WEB = re.compile(r"^.{0,80}?\b(?:en|in|avec|with)\s+(?:html|css|javascript|js|html\s*/\s*css)\b", re.I)
# « Crée un site pour mon café » (the composer's own placeholder, audit 4): a site FOR or ABOUT something is a page to
# build only right after a creation verb. Never as the opening words (« Un site pour apprendre l'anglais ? » asks for an
# address) nor after « propose » (« Propose un site pour réserver un hôtel »: a recommendation); « site » alone stays
# out (« le site de la mairie », « un site classé »)
_SITE_FOR = re.compile(rf"(?P<verb>{_MAKE})\s+{_FILL}{{0,4}}site\s+(?:pour|sur)\s", re.I)


def _site_for(head: str) -> bool:
    m = _SITE_FOR.search(head)
    return bool(m) and not m.group("verb").lower().startswith("propos")


_DIAGRAM = (r"(?:sch[ée]ma(?:\s+(?:de|du|des)\s+(?:processus|fonctionnement|flux|d[ée]cision|architecture|"
            r"principe))?|organigramme|logigramme|diagramme (?:de flux|de processus|de d[ée]cision|d['’]activit[ée]|"
            r"de s[ée]quence)|flow ?chart|flowchart|mind ?map|carte mentale|arbre de d[ée]cision|mermaid|"
            r"process(?:us)? map|cartographie (?:du|des) processus)")  # fmt: skip
_PY = r"(?:script|programme|program|application|outil|tool)\s+(?:en\s+|in\s+)?python|python\s+(?:script|program)"
_HOWTO = re.compile(
    r"^\s*(?:comment|how|pourquoi|why|o[uù] |where|quand|when|est-ce qu|qu['’]est-ce|c['’]est quoi|what is|"
    r"quel(?:le)?s? (?:est|sont)|quels? conseils|des conseils|tips)\b|\b(?:how (?:do|can|to|should)|"
    r"comment (?:faire|on|je|puis|peut|r[ée]ussir|ajouter|ins[ée]rer|cr[ée]er|mettre))\b",
    re.I,
)
# A question anywhere in the sentence (« … des conseils pour le stress ? », « … dure combien de temps ? »).
_QUESTION = re.compile(
    r"\b(?:conseils?(?! (?:municipal|communautaire|d['’]administration|de (?:classe|quartier|direction|surveillance|"
    r"l['’]ordre|d[ée]veloppement)|r[ée]gional|d[ée]partemental|scientifique|syndical|des ministres))|astuces?|tips|advice|avis|combien|c['’]est quoi|qu['’]est-ce|est-ce que|est-il|est-elle|"
    r"faut-il|dois-je|should i|what does|que dit|quels? sont|quelles? sont|(?<!sur )(?<!about )pourquoi|"
    r"(?<!sur )(?<!about )comment (?:faire|on|je|puis|r[ée]ussir))\b",
    re.I,
)
_NOT = re.compile(
    r"\b(?:r[ée]sume[rz]?|r[ée]sum[ée]|traduis|tradui[st]|traduction|translate|relis|relire|corrige ce|"
    r"convertis|convertir|en pdf|lis ce|analyse ce|explique|mail|e-mail|email|courriel|lettre|post linkedin|tweet|"
    r"message|r[ée]ponse (?:au|[àa] la|aux)|reply to|answer to|dire ce que|extrai[rst]e?|compare[rz]?|v[ée]rifie[rz]?|"
    r"check|discours|speech|orale?|je dois (?:faire|pr[ée]senter|donner)|je vais (?:faire|pr[ée]senter)|"
    r"i have to (?:give|make|present))\b",
    re.I,
)
# A short text asked for (« en 3 lignes », « en deux phrases »): an answer in the chat, not a document.
_SHORT = re.compile(r"\ben (?:\d{1,2}|une|deux|trois|quatre|cinq|quelques) (?:lignes?|phrases?|mots)\b|"
                    r"\bin (?:\d{1,2}|one|two|three|a few) (?:lines?|sentences?|words)\b", re.I)  # fmt: skip
_MAKE_RX = re.compile(_MAKE, re.I)
# With files attached, the turn is about them unless it starts with a creation verb (« Fais une présentation de ce
# rapport »), possibly after a polite opener or a first clause (« À partir de ce document, rédige une note … »).
_LEADS = re.compile(
    rf"(?:^|[,.;:]\s*)\W*(?:(?:peux-tu|pourrais-tu|pouvez-vous|pourriez-vous|tu peux|can you|could you|please|"
    rf"merci de|stp)\s+(?:me\s+|m['’]|nous\s+)?)?{_MAKE}\b",
    re.I,
)


def _near(words: str, noun: str, lead: bool = True) -> bool:
    """A creation verb right before the noun, with only determiners, numbers and a few adjectives between
    (« prépare-moi pour lundi une présentation »), or the noun as the first words of the message, then its subject
    (« Une présentation sur le télétravail, 5 slides »). Several needs (« j'ai besoin d'une présentation sur … »)
    name the noun right after."""
    if re.search(rf"{_MAKE}\s+{_FILL}{{0,4}}{noun}\b", words, re.I):
        return True
    if re.search(rf"\b(?:j['’]ai besoin d['’]|il me faut|i need|we need)\s*(?:une?|a|an)\s+{noun}\b"
                 rf"\s+(?:sur|de|about|on|pour|for)\s", words, re.I):  # fmt: skip
        return True
    return lead and bool(
        re.match(
            rf"^\s*(?:une?|des|a|an)?\s*{noun}\b.{{0,24}}?\b(?:sur|about|on|pour|for|:)\s",
            words,
            re.I,
        )
    )


_FILE_FORMAT = re.compile(
    r"\b(?:pptx|docx|xlsx|\.ppt|fichier (?:powerpoint|word|excel|pptx|docx)|(?:en|au) format (?:powerpoint|word|pptx|"
    r"docx)|document word|word document|un word|un powerpoint|a powerpoint|powerpoint file|word file)\b",
    re.I,
)


_WORD_FILE = re.compile(r"\b(?:docx|word|fichier word|format word|document word|word document|word file)\b", re.I)
_OTHER_FILE = re.compile(r"\b(?:pptx|xlsx|\.ppt|powerpoint|power point|excel|tableur|spreadsheet|slides?|diapos?)\b",
                         re.I)  # fmt: skip
_LETTER = re.compile(r"(?:lettres?|courriers?|letters?)", re.I)
_TABLE_APP = re.compile(r"\btableau\b.{0,80}\b(?:tri(?:able)?s? par colonnes?|triables?|filtre de recherche|"
                        r"filtrables?|sortable|recherche instantan[ée]e)", re.I)  # fmt: skip


# Only an explicit authoring command can start a web project ahead of the general
# agent. A website mentioned as the subject of a report, a quotation or an audit
# must stay in the chat. A short title may precede the request ("Brand — Build …").
_PAGE_COMMAND = re.compile(
    rf"\s+{_FILL}{{0,5}}(?:(?:responsive|interacti(?:f|ve)|[ée]l[ée]gante?|single[- ](?:page|file)|offline) ){{0,3}}"
    r"(?:mini[- ]?site|site (?:web|vitrine|internet|pour|sur|en html)|web ?site|landing page|web ?page|"
    r"page (?:web|html|d['’]accueil)|html page|(?:seul |unique )?fichier html|(?:single[- ]|one )?html file)\b",
    re.I,
)
_OTHER_OUTPUT = re.compile(rf"\b(?:{_DOC}|{_DECK}|classeur|workbook)\b", re.I)


def new_web_page(words: str) -> bool:
    w = " ".join(words.split())
    if (_HOWTO.search(w) or _SHORT.search(w) or _ELSEWHERE.search(w) or _OTHER_FILE.search(w)
            or _OTHER_OUTPUT.search(w)):
        return False
    title = re.match(r"[\w '’&-]{1,72}(?:\s+[-–—]|:)\s+", w)
    if title and not (_LEADS.match(w) or _NOT.search(title[0]) or re.search(r"\banaly[sz]", title[0], re.I)):
        w = w[title.end():]
    if not w[:1].isalpha():
        return False
    lead = _LEADS.match(w)
    return bool(lead and not re.search(r"\bpropose", lead[0], re.I) and _PAGE_COMMAND.match(w, lead.end()))


def ask(words: str, attached: bool = False) -> str | None:
    """'deck' | 'doc' | 'code' | 'diagram' | None, from the user's own words. A hint, never the last word: when it
    says None the turn is an ordinary one, where the model may still call its trained make_slides / make_document
    tool (the canvas adopts the file). ``attached``: files came with the message; the canvas then needs a creation
    verb in the lead (« fais une présentation de ce rapport »), never a question about them."""
    w = (words or "").strip()
    if not w or len(w) > 4000 or _HOWTO.search(w[:160]):
        return None
    head = w[:400]
    if _QUESTION.search(head) or _SHORT.search(head):
        return None
    if attached and not _LEADS.search(head[:160]):
        return None
    if _near(head, _DIAGRAM):
        return "diagram"
    if _near(head, _WEB) or _site_for(head) or (
        _MAKE_RX.search(head) and re.search(r"\b(?:page|site)\b.{0,30}\b(?:html|css|javascript)\b", head, re.I)
    ) or (_LEADS.search(head[:80]) and _IN_WEB.search(head) and not _NOT.search(head)):
        return "code"
    if re.search(_PY, head, re.I) and _MAKE_RX.search(head):
        return "code"
    if _near(head, _PAGE_FAMILY) and not _OTHER_FILE.search(head) and not _ELSEWHERE.search(head):
        return "code"
    if _MAKE_RX.search(head[:80]) and _TABLE_APP.search(head) and not _OTHER_FILE.search(head):
        return "code"  # « un tableau des pays avec tri par colonne et un filtre de recherche »: an interactive table
    if _WORD_FILE.search(head) and not _OTHER_FILE.search(head) and not _NOT.search(_LETTER.sub(" ", head)):
        # a Word document (« rédige un document Word », « une lettre en Word »): the canvas is the document and
        # its card downloads the .docx — one deliverable, one card (the trained tool's file would be a second one)
        if _near(head, _DOC, lead=False) or _near(head, _LETTER.pattern, lead=False):
            return "doc"
    veto = _NOT.search(head)
    if veto and re.match(r"compar|expli", veto.group(0), re.I) and _near(head, _DECK):
        noun = re.search(_DECK, head, re.I)
        if noun and veto.start() > noun.end():
            veto = None  # « une présentation qui compare A et B »: what the deck does, not a request to compare
    if veto or _FILE_FORMAT.search(head):
        return None  # a named file format (« une présentation pptx ») is a file: the trained tool makes it
    if _near(head, _DECK):
        return "deck"
    if _near(head, _DOC, lead=False):
        return "doc"
    return None


_EDIT = re.compile(
    r"\b(?:ajoute[rz]?|rajoute[rz]?|ins[èe]re[rz]?|remplace[rz]?|modifie[rz]?|change[rz]?|supprime[rz]?|enl[èe]ve[rz]?|"
    r"retire[rz]?|efface[rz]?|raccourci[st]?|r[ée]dui[st]|all[èe]ge[rz]?|condense[rz]?|d[ée]veloppe[rz]?|"
    r"approfondi[st]|compl[èe]te[rz]?|enrichi[st]|reformule[rz]?|r[ée][ée]cri[st]|retravaille[rz]?|am[ée]liore[rz]?|"
    r"simplifie[rz]?|corrige[rz]?|r[ée]pare[rz]?|ajuste[rz]?|mets?|mettre|d[ée]place[rz]?|inverse[rz]?|permute[rz]?|"
    r"passe[rz]?|"
    r"renomme[rz]?|duplique[rz]?|traduis|tradui[st]|illustre[rz]?|colore[rz]?|agrandi[st]|centre[rz]?|rends|"
    r"int[èée]gre[rz]?|incorpore[rz]?|reprends|reprendre|[ée]toffe[rz]?|transforme[rz]?|"
    r"add|insert|replace|change|remove|delete|shorten|expand|rewrite|improve|simplify|fix|move|swap|rename|"
    r"translate|integrate|incorporate|include|update|put|illustrate|"
    r"(?:sans|without|no) (?:images?|photos?|pictures?|illustrations?)|"
    r"(?:il faudrait|il manque|j.aimerais|je voudrais|i.d like|we need) (?:des |une |un |plus d.|some |more )?"
    r"(?:images?|photos?|illustrations?|visuels?|pictures?)|make it|plus (?:court|long|concis|clair|simple|visuel|pro|formel|d[ée]taill[ée]|percutant)e?s?|"
    r"moins (?:long|de texte|technique)|shorter|longer|more|less)\b",
    re.I,
)
# What names a part of the artifact, per kind: « la slide 3 », « le titre », « le bouton », « la colonne B ».
_ABOUT_COMMON = (r"blocs?|block|titres?|sous-titres?|images?|photos?|illustrations?|th[èe]mes?|couleurs?|style|polices?|"
                 r"title|picture|theme|colou?rs?|font|b\d{1,3}")  # fmt: skip
_ABOUT = {
    "deck": re.compile(
        rf"\b(?:{_ABOUT_COMMON}|slides?|diapos?(?:itives?)?|transparents?|pr[ée]sentation|deck|graphiques?|"
        r"courbes?|graphes?|histogrammes?|camemberts?|charts?|graphs?|"
        r"tableaux?|chiffres|conclusion|introduction|intro|sommaire|points?|puces?|citations?|chart|table|"
        r"bullets?|quote)\b",
        re.I,
    ),
    "doc": re.compile(
        rf"\b(?:{_ABOUT_COMMON}|sections?|parties|partie|paragraphes?|chapitres?|document|rapport|note|"
        r"graphiques?|tableaux?|chiffres|conclusion|introduction|intro|sommaire|encadr[ée]s?|listes?|chart|table|"
        # a chart by any of its names is a part of the document (« ajoute une courbe de … » made a chart in the chat)
        r"courbes?|graphes?|histogrammes?|camemberts?|charts?|graphs?|"
        r"section|paragraph|report)\b",
        re.I,
    ),
    "code": re.compile(
        rf"\b(?:{_ABOUT_COMMON}|code|bouton|boutons|page|formulaire|script|fonction|erreur|bug|pied de page|"
        r"en-t[êe]te|menu|fond|marges?|n[œo]uds?|[ée]tapes?|fl[èe]ches?|sch[ée]ma|button|form|function|error|"
        # the page itself and what it is made of (owner's report 29/11/2026: « ajoute une section sur … », « ok
        # ajoute le au site web » on an open page were not edits of it)
        r"site|sites|website|sections?|contenu|content|texte|text|html|css|galerie|gallery|faq|"
        r"footer|header|background|node|diagram)\b",
        re.I,
    ),
    "sheet": re.compile(
        rf"\b(?:{_ABOUT_COMMON}|cellules?|colonnes?|lignes?|tableau|formules?|totaux|total|cell|column|row|"
        r"formula|sheet)\b",
        re.I,
    ),
}
_NEW_SUBJECT = re.compile(r"\b(?:sur|about|concernant|à propos de)\b\s+(?!(?:la|le|les|cette|ce|this|the)\b)\w", re.I)
_LANGS = r"(?:anglais|fran[çc]ais|english|french|espagnol|spanish|allemand|german|italien|italian)"
# « Change rien, c'est bien », « Ne mets pas… », « Non attends, laisse »: not a change of a short, unnamed thing
_HOLD = re.compile(r"\b(?:ne|n['’]|rien|pas|aucun|non|attends?|laisse|nothing|don['’]?t|do\s+not|no need|never mind|"
                   r"c['’]est (?:bien|bon|parfait)|it['’]s (?:fine|good))\b|\?", re.I)  # fmt: skip


# the artifact itself, or a numbered part of it: what a request must name to reopen a closed panel (« la slide 3 »,
# « le document », « ajoute une diapositive »), never a word any message uses (titre, style, chiffres, points)
_NAMED_PART = re.compile(
    r"\b(?:slides?|diapos?(?:itives?)?|transparents?|sections?|chapitres?|cellules?|colonnes?|b\d{1,3})\b|"
    r"\b(?:partie|paragraphe|ligne|[ée]tape)\s+\d+\b|"
    r"\b(?:la|le|les|l['’]|cette|ce|cet|ma|mon|au|aux|du|the|this|my|into|to)\s*(?:pr[ée]sentation|deck|document|rapport|note|page|"
    r"code|script|sch[ée]ma|diagramme|tableur|feuille|landing|site|presentation|report|diagram|spreadsheet)\b",
    re.I,
)
# what an artifact of any kind is made of: a demonstrative or possessive before another noun (« ce mail », « ma
# réunion », « ce paragraphe » on a deck) points the edit at something else than the artifact
_THIS = re.compile(r"\b(?:ce|cet|cette|ces|mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos|votre|vos|this|that|my|your)"
                   r"\s+([\w-]+)", re.I)  # fmt: skip
_OF_ARTIFACT = re.compile(r"(?:texte|contenu|version|fichier|text|content|version|file)$", re.I)


def _foreign_object(w: str, kind: str) -> bool:
    """« Améliore le style de ce mail », « Change le titre de ma réunion »: the words name another object."""
    about = _ABOUT.get(_family(kind), _ABOUT["deck"])
    for m in _THIS.finditer(w):
        noun = m.group(1)
        if not (about.fullmatch(noun) or _NAMED_PART.search("la " + noun) or _OF_ARTIFACT.match(noun)):
            return True
    return False


_VIEW_CHANGE = re.compile(
    r"\b(?:cam[ée]ra|vue (?:arri[èe]re|de (?:dos|dessus)|[àa] la (?:premi[èe]re|troisi[èe]me) personne)|"
    r"over[- ]the[- ]shoulder|(?:first|third)[- ]person|chase cam|jouabilit[ée]|commandes du jeu|touches du clavier|"
    r"(?:game|player|keyboard|touch) controls|gameplay)\b", re.I)
_GAME_SUBJECT = re.compile(r"\b(?:jeu|joueur|personnage|avatar|v[ée]hicule|game|player|character|vehicle)\b", re.I)
_HANDLING = re.compile(
    r"\b(?:de dos|derri[èe]re|point de vue|piloter|diriger|manier|contr[oô]ler|behind|steer|handle)\b", re.I)
_REQUEST_CHANGE = re.compile(
    r"\b(?:il (?:me )?fau(?:t|drait)|j['’]aimerais|je (?:veux|voudrais)|on (?:doit|devrait)|"
    r"mets?|place|d[ée]place|recule|change|inverse|am[ée]liore|passe|corrige|rends?|affiche|montre|"
    r"trop (?:dur|difficile|rapide|lent|sensible|proche|loin)|(?:i|we) (?:need|want)|i['’]d like|"
    r"move|show|make|put|fix|switch|adjust|zoom|too (?:hard|fast|slow|sensitive|close|far))\b", re.I)


def interactive_edit(words: str, doc: dict) -> bool:
    """A view or handling request can refer to an active game without naming the project or a file."""
    if not words or len(words) > 480:
        return False
    w = own_words_of(words).strip()
    # « contrôler les factures » and « piloter une équipe » can follow a game too.
    if not (_VIEW_CHANGE.search(w) or _HANDLING.search(w) and _GAME_SUBJECT.search(w)):
        return False
    if not _REQUEST_CHANGE.search(w):
        return False
    # « my character » belongs to the game. Keep vetoes for « my meeting » etc.
    subject = _THIS.sub(lambda m: m[1] if _GAME_SUBJECT.fullmatch(m[1]) else m[0], w)
    if (_HOLD.search(w.rstrip(" ?")) or _QUESTION.search(w) or edit_veto(subject, "code") or ask(w)
            or re.search(r"\b(?:nouveau|nouvelle|autre|another|new|photo|vid[ée]o|image|webcam|microphone|"
                         r"mail|rendez-vous|agenda|acheter|buy|t[ée]l[ée]phone|laptop|phone)\b", w, re.I)):
        return False
    from . import code, codeinside

    scene = codeinside.facts(code.files_of(doc))
    return bool(scene["three"] or scene["surface"] in ("webgl", "webgl2")
                or scene["loop"] and (scene["controls"] or scene["surface"] == "canvas"))


def edit_ask(words: str, kind: str, targeted: bool = False, shown: bool = True) -> bool:
    """The words change the artifact already open: an edit verb about a part of it (a slide, a section, the picture,
    the theme, the button), or any instruction sent from a block (« Demander à Bird »). A short edit that names
    nothing (« plus court », « et en anglais ? ») counts only while the panel is shown: once it is closed, « mets un
    rappel lundi » is an ordinary turn (``shown``: the panel is shown, or the artifact was made or changed by the turn
    just before)."""
    w = (words or "").strip()
    if not w:
        return False
    if targeted:
        return True
    if len(w) > 1200 or _HOWTO.search(w[:120]) and not re.search(r"\b(?:peux-tu|can you)\b", w[:60], re.I):
        return False
    from birds.harness.router import own_words

    w = own_words(w) or w  # « améliore ce mail : Bonjour Paul, … »: the pasted text is not the instruction
    if kind in ("deck", "doc") and shown and _ADD_FACT.search(w) and not _HOLD.search(w) and len(w) <= 400:
        # « ajoute que le budget évoluera de 100 à 120 » (owner report): a fact for the open document (« le budget »
        # is what the sentence is about, not another object)
        return True
    if _foreign_object(w, kind) and not _NAMED_PART.search(w):
        return False  # « améliore le style de ce mail », « change le titre de ma réunion de demain »
    if kind in ("deck", "doc") and _MOVE_NUM.search(w) and (
            len(_BARE_NUMS.findall(w)) >= 2 or _TO_PLACE.search(w)) and all(  # fmt: skip
            _ITSELF.fullmatch(m.group(1)) for m in _THIS.finditer(w)) and not move_object(w):
        # « inverse la 3 et la 4 », « déplace la 3 après la 5 », « déplace la 7 en 2 »: the slides, by number; on a
        # phone too, whose sheet is closed to type (revue 03/12/2026). The number right after the verb: « déplace le
        # rendez-vous de la 2 à la 4 », « échange la 4 et la 5 de mon tableau Excel », « déplace le 15 en 16 » (a
        # date) are not the slides (contre-revue 03/12/2026)
        return True
    if not shown and not _NAMED_PART.search(w):
        return False  # a closed panel reopens only for the artifact or a numbered part of it, by name
    if kind in ("deck", "doc") and picture_treatment(w):
        return True  # « floute l'image de la diapo 2 »: a picture of it (the model answers: no picture filter)
    if kind in ("deck", "doc") and _PICTURE.search(w) and _NAMED_PART.search(w) and re.search(
            r"\b(?:use|utilise[rz]?|reprends|reprendre|copie[rz]?|copy)\b", w, re.I):  # fmt: skip
        return True  # "use the picture of slide 3 on the cover": a picture of it, copied (patch._copy_of)
    lang_only = re.search(rf"^\W*(?:et\s+)?(?:en|in)\s+{_LANGS}\b", w, re.I)
    if not _EDIT.search(w) and not lang_only and not (_family(kind) == "code" and _CODE_IT.search(w)):
        return False
    created = ask(w)
    if created and created != _family(kind) and _NEW_SUBJECT.search(w):
        return False  # « fais une présentation sur le vélo » while a document is open: a new artifact
    if (
        created == _family(kind)
        and _NEW_SUBJECT.search(w)
        and not re.search(
            r"\b(?:la|cette|this|the)\s+"
            r"(?:pr[ée]sentation|deck|page)",
            w,
            re.I,
        )
    ):
        return False  # « fais une autre présentation sur X »
    about = _ABOUT.get(_family(kind), _ABOUT["deck"])
    if about.search(w):
        return True
    if not shown:
        return False
    if re.search(r"\b(?:plus|moins|shorter|longer)\b", w, re.I) and len(w.split()) <= 6 and not _HOLD.search(
        w.replace("?", "")
    ):
        return True  # « plus court », « un peu moins long »
    if re.search(r"[«\"“'‘].+[»\"”'’]", w) or _HOLD.search(w.rstrip(" ?") if lang_only else w):
        return False  # « traduis 'bonjour' en japonais »: its own object; « change rien, c'est bien »
    if re.search(rf"\b(?:en|in)\s+{_LANGS}\b", w, re.I):
        return len(w.split()) <= 6  # « et en anglais ? », « traduis-la en anglais »
    if _MOVE_VERB.search(w) and len(_BARE_NUMS.findall(w)) >= 2 and not move_object(w):
        # « inverse la 3 et la 4 dans la liste » while the deck is shown: the slides shown, by number; never « move
        # the meeting from the 3 to the 5 » (another object named, contre-revue 03/12/2026)
        return True
    if not _EDIT.search(_WEAK_EDIT.sub(" ", w)) and not _IT.search(w):
        return False  # « put the kettle on », « intègre une équipe »: these verbs need the artifact or « ça »
    return len(w.split()) <= 4  # « raccourcis », « mets-le en bleu », « simplifie » while it is shown


# « ajoute que … », « précise que … », "mention that …": a fact to write into the open deliverable (the model places
# it: docops ``@append`` to the section it concerns), never a chat answer
_ADD_FACT = re.compile(r"^\W*(?:(?:ok|oui|et|alors|stp|svp|merci|please|and|also|aussi)[\s,!.]+){0,2}"
                       r"(?:peux-tu\s+|tu peux\s+|can you\s+)?(?:ajoute[rz]?|rajoute[rz]?|pr[ée]cise[rz]?|"
                       r"indique[rz]?|mentionne[rz]?|signale[rz]?|[ée]cri[st]|add|mention|state|write)"
                       r"(?:-y)?\s+(?:aussi\s+|also\s+|bien\s+)?(?:qu['’]|que\b|that\b)", re.I)  # fmt: skip
# « … en 2 », « … to 2 », « … en 3e position » closing a move: the place it goes (patch._POSITION)
_TO_PLACE = re.compile(r"(?:\b(?:en|to|at|in)\s+(?:(?:position|place|rang)\s+)?\d{1,2}(?:e|ème|eme|re|er|nd|rd|th|st)?"
                       r"(?:\s+(?:position|place|rang))?|\bau d[ée]but|[àa] la fin|\ben (?:premier|dernier|t[êe]te)|"
                       r"\b(?:at|to) the (?:start|beginning|end))\s*[.!]?\s*$", re.I)  # fmt: skip
# the deliverable itself after « ma », « cette », « my »: « inverse la 3 et la 4 de ma présentation »
_ITSELF = re.compile(r"(?:pr[ée]sentation|deck|diapos?(?:itives?)?|slides?|diaporama|document|doc|rapport|note|"
                     r"report|presentation)", re.I)  # fmt: skip
# the move of a numbered part, the number right after the verb: « déplace la 7 », « inverse la diapo 3 », « move
# slide 7 », « swap 3 and 4 »; never « le 15 » alone (a date: « déplace le 15 en 16 »)
_MOVE_NUM = re.compile(r"\b(?:d[ée]place[rz]?|inverse[rz]?|[ée]change[rz]?|permute[rz]?|move|swap)(?:-la|-le)?\s+"
                       r"(?:(?:(?:la|les|l['’]|the|le)\s+)?(?:diapos?(?:itives?)?|slides?|sections?|parties|partie|pages?)"
                       r"\s+(?:n°\s*)?|(?:la|l['’]|the)\s*)?\d{1,2}\b", re.I)  # fmt: skip
_MOVE_VERB = re.compile(r"\b(?:d[ée]place[rz]?|inverse[rz]?|[ée]change[rz]?|permute[rz]?|move|swap)\b", re.I)
# What a move names right after its verb (« déplace le rendez-vous de la 2 à la 4 », "move the meeting from the 3 to
# the 5", « inverse les lignes 2 et 3 »): its object, read by ``move_object``
_MOVE_OBJ = re.compile(
    r"\b(?:d[ée]place[rz]?|d[ée]cale[rz]?|inverse[rz]?|[ée]change[rz]?|permute[rz]?|bouge[rz]?|mets?|mettre|"
    r"passe[rz]?|move|swap|shift|put)\s+"
    r"(?:(?P<det>le|la|les|l['’]|un|une|des|du|mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos|votre|vos|ce|cet|cette|"
    r"ces|the|a|an|my|your|our|his|her|their|this|that|these|those)\s*)?"
    r"(?P<w1>[\w’'-]+)(?:\s+(?P<w2>[\w’'-]+))?(?:\s+(?P<w3>[\w’'-]+))?", re.I)  # fmt: skip
# what a deck or a document is made of, and the words that point at one of its parts (an ordinal, a pronoun)
_OWN_PART = re.compile(
    r"(?:slides?|diapos?(?:itives?)?|transparents?|sections?|parties|partie|parts?|pages?|blocs?|blocks?|"
    r"paragraphes?|paragraphs?|chapitres?|chapters?|images?|photos?|pictures?|illustrations?|visuels?|graphiques?|"
    r"charts?|graphs?|courbes?|histogrammes?|camemberts?|tableaux?|tables?|titres?|titles?|sous-titres?|subtitles?|"
    r"couverture|cover|textes?|text|contenus?|content|listes?|lists?|puces?|bullets?|points?|citations?|quotes?|"
    r"kpis?|chiffres?|figures?|conclusion|introduction|intro|sommaire|colonnes?|columns?|logos?|l[ée]gendes?|"
    r"captions?|encadr[ée]s?|callouts?|[ée]l[ée]ments?|elements?|items?|cartes|cards|pr[ée]sentation|presentation|"
    r"deck|document|doc|rapport|report|diaporama|th[èe]mes?|themes?|couleurs?|colou?rs?|polices?|fonts?|"
    r"celle|celui|celles|ceux|elles?|it|them|one|ones|autres?|others?|m[êe]mes?|same|tout|toutes?|tous|all|"
    r"premi[èe]re?|derni[èe]re?|avant-derni[èe]re?|deuxi[èe]me|seconde?|troisi[èe]me|quatri[èe]me|cinqui[èe]me|"
    r"sixi[èe]me|first|second|third|fourth|fifth|sixth|last|penultimate|next|previous|suivante?|pr[ée]c[ée]dente?|"
    r"deux|trois|quatre|cinq|two|three|four|five|en|au|aux|[àa]|apr[èe]s|avant|to|at|in|after|before|back|up|down)",
    re.I,
)
# a number that is an hour or a date, not a slide: « le 3 pm meeting », « la 15 h »
_CLOCK_AFTER = re.compile(r"^(?:pm|am|h|heures?|o['’]clock|h\d\d)$", re.I)


# a treatment of a picture already shown: « l'image de la diapo 1 en noir et blanc », « floute la photo », "make the
# cover photo black and white". The canvas has no picture filter: never the accent colour, the theme or a new search
# (contre-revue 03/12/2026: « … en noir et blanc » set the accent colour to black)
_PICTURE = re.compile(r"\b(?:images?|photos?|illustrations?|visuels?|pictures?|pics?|photographs?)\b", re.I)
_TREATMENT = re.compile(r"\b(?:noir (?:et|&) blanc|n\s?&\s?b|black (?:and|&) white|b\s?&\s?w|monochrome|grayscale|"
                        r"greyscale|gr[ae]y ?scale|niveaux de gris|s[ée]pia|flou[ste]?|floute[rz]?|"
                        r"blur(?:s|red|ring|ry)?|d[ée]satur\w*|desaturat\w*)\b", re.I)  # fmt: skip
# the verbs that ask the treatment: an edit verb (``_EDIT``) or one of its own (« floute », "blur", "make", "turn")
_TREAT_VERB = re.compile(r"\b(?:floute[rz]?|blur|d[ée]satur\w*|desaturate|make|turn|rends|rendre)\b", re.I)
# a picture said to be blurred, not one to blur: « la photo de la diapo 2 est floue, remplace-la », "the picture is
# blurry", « remplace la photo floue » (contre-revue des restes 03/12/2026: a replacement became « no filter »)
_BLUR_SAID = re.compile(r"\b(?:est|sont|semble|semblent|para[iî]t|[ée]tait|is|are|looks?|seems?|was|were|trop|too|"
                        r"un peu|a bit|very|tr[èe]s|assez|quite)\s+(?:\w+\s+)?(?:flou(?:e|s|es)?|blurr?(?:y|ed))\b|"
                        r"\b(?:images?|photos?|illustrations?|visuels?)\s+floue?s?\b|"
                        r"\bblurr?(?:y|ed)\s+(?:images?|photos?|pictures?|pics?)\b", re.I)  # fmt: skip
# a new picture, searched: « mets une image en noir et blanc sur la diapo 5 », "add a black and white photo of a bike"
_NEW_PICTURE = re.compile(r"\b(?:une?|des|a|an|another|new|nouvelles?|autres?)\s+(?:(?:black (?:and|&) white|b&w|"
                          r"sepia|blurr?(?:y|ed))\s+)?(?:images?|photos?|illustrations?|visuels?|pictures?|pics?|"
                          r"photographs?)\b", re.I)  # fmt: skip


def picture_treatment(words: str) -> bool:
    """A picture named and a treatment of it asked (« passe la photo de couverture en noir et blanc »), by a verb;
    never a remark (« j'aime les photos en noir et blanc »), a picture said to be blurred (« la photo est floue,
    remplace-la ») or a new picture (« mets une image en noir et blanc sur la diapo 5 »: searched)."""
    w = words or ""
    if not _PICTURE.search(w) or _NEW_PICTURE.search(w):
        return False
    if not _TREAT_VERB.search(w):
        w = _BLUR_SAID.sub(" ", w)  # (« rends la photo floue » keeps its blur)
    return bool(_TREATMENT.search(w) and (_EDIT.search(w) or _TREAT_VERB.search(w)))


def move_object(words: str) -> str:
    """The object a move or a swap names when it is not a part of the deck or the document (« déplace le rendez-vous
    de la 2 à la 4 » -> « rendez-vous », "Move the meeting from the 3 to the 5" -> "meeting", « inverse les lignes
    2 et 3 » -> « lignes »), or ''. A word that may be a slide's title is not judged here (``patch.direct_ops`` reads
    the titles); without a determiner, only a word right before a number counts (« swap lines 2 and 3 »)."""
    for m in _MOVE_OBJ.finditer(words or ""):
        w1, w2, w3 = m.group("w1"), m.group("w2") or "", m.group("w3") or ""
        if w1.isdigit():
            if m.group("det") and _CLOCK_AFTER.match(w2):
                return f"{w1} {w2}"  # « move the 3 pm meeting to the 5 »
            continue
        if not w1.isalpha() and not re.fullmatch(r"[\w-]+", w1) or _OWN_PART.fullmatch(w1):
            continue
        if not m.group("det") and not w2.isdigit():
            continue  # « mets vite la 3 en 2 », « passe en thème Nuit »: no object named
        if any(_OWN_PART.fullmatch(x) for x in (w2, w3) if x and not x.isdigit()) and not re.fullmatch(
                r"(?:de|du|des|d['’]|of|from|en|au|[àa]|to|at|in|after|apr[èe]s|avant|before)", w2, re.I):  # fmt: skip
            continue  # « the cost slide », « the meeting slide »: a slide named by its subject
        return w1
    return ""
# (« the 2 and the 4 »: « an » of « and » is no year, contre-revue 03/12/2026)
_BARE_NUMS = re.compile(r"\b(?:la|le|l['’]|the|et|and|apr[èe]s|avant|after|before)\s+\d{1,2}\b(?!\s*(?:%|€|(?:h|heures?|"
                        r"euros?|ans?|jours?|minutes?|pm|am)\b))", re.I)  # fmt: skip
# verbs that change an artifact only when it (or « ça ») is named: alone they are everyday words
_WEAK_EDIT = re.compile(r"\b(?:int[èée]gre[rz]?|incorpore[rz]?|reprends|reprendre|integrate|incorporate|include|"
                        r"update|put)\b", re.I)  # fmt: skip
_IT = re.compile(r"(?:\b|-)(?:le|la|les|l['’]|[çc]a|cela|ceci|it|that|this)\b", re.I)
# « code le résultat … dans le code du site », « code ça » on an open page: « code » as the verb of an edit
_CODE_IT = re.compile(r"^\W*(?:ok\W+|alors\W+|maintenant\W+)?code[rsz]?\s+(?:le|la|les|l['’]|[çc]a|cela|ceci|"
                      r"tout|it|that|this)\b", re.I)  # fmt: skip


# The design vocabulary of an edit (colours, brand, fonts, layout, a component): with a deliverable open, a hint that
# the message changes its look or its structure (birds/canvas/intent.py then says how). A hint, never the decider.
_DESIGN = re.compile(
    r"\b(?:couleurs?|colou?rs?|charte(?:\s+graphique)?|polices?|fonts?|typo(?:graphie)?|typography|logo|brand|"
    r"colonnes?|columns?|jauges?|gauges?|tarifs?|pricing|frises?|timeline|en-t[êe]te|header|[ée]pur[ée]e?|"
    r"a[ée]r[ée]e?|airy|cleaner|minimalist[ea]?|minimal|compacte?|mise en page|layout|design|look|habillage|"
    r"mod[èe]le|template|palette|accent|th[èe]me|theme|faq|[ée]quipe|team|cartes|cards|tableau|table|"
    r"[ée]tapes|steps|indicateurs?|kpis?|"
    r"violet|violette|bleu marine|navy|bordeaux|turquoise|teal|purple|dor[ée]e?|gold|rouge|red|vert|green|"
    r"orange|bleu|blue|rose|pink|noir|black|gris|grey|gray|"
    r"poppins|inter|source serif|montserrat|roboto|helvetica|arial|garamond|georgia|lato|open sans|playfair)"
    r"(?![\w-])|#[0-9a-f]{3}(?:[0-9a-f]{3})?(?![\w-])",
    re.I,
)
_DESIGN_VERB = re.compile(
    r"\b(?:(?:re)?mets?|(?:re)?mettre|passe[rz]?|change[rz]?|utilise[rz]?|applique[rz]?|ajoute[rz]?|rajoute[rz]?|"
    r"transforme[rz]?|rends|fais|remplace[rz]?|use|apply|put|make|add|turn|switch|set)\b|^\W*(?:en|in)\s|"
    r"#[0-9a-f]{3}", re.I)  # fmt: skip
# a question about colours or fonts, not a change: « quelle police pour un CV ? », « c'est quoi Poppins »
_DESIGN_QUESTION = re.compile(
    r"^\W*(?:quel(?:le)?s?|qu['’]est-ce|c['’]est quoi|comment|pourquoi|est-ce que|which|what|how|why|is|are|do|"
    r"does)\b|\?\s*$", re.I)  # fmt: skip


def design_hint(words: str, kind: str, shown: bool = True) -> bool:
    """The words change the look or the structure of the open deliverable (« mets les couleurs de ma marque »,
    « police Poppins », « la diapo 3 en deux colonnes », « ajoute une section tarifs »). Never a question (« quelle
    police pour un logo ? »), never with nothing open (``kind`` empty), never on a closed panel unless a part of the
    deliverable is named."""
    w = own_words_of(words or "").strip()
    if not w or not kind or kind == "sheet" or len(w) > 400:
        return False
    if _DESIGN_QUESTION.search(w) and not re.search(r"\b(?:peux-tu|pourrais-tu|can you|could you)\b", w, re.I):
        return False
    if not shown and not _NAMED_PART.search(w):
        return False
    if _HOLD.search(w.replace("?", "")) and re.search(r"\b(?:ne|n['’]|pas|don['’]?t|rien)\b", w, re.I):
        return False  # « ne change pas les couleurs »
    if not _DESIGN.search(w) or picture_treatment(w):
        return False  # (« l'image de la diapo 1 en noir et blanc »: a picture's treatment, never the colours)
    # a verb of change, or a short style phrase (« police Poppins », « violet #6D28D9 »): « intègre une équipe » or
    # « la team de demain » are not design edits
    return bool(_DESIGN_VERB.search(w) or (len(w.split()) <= 8 and _STRONG_DESIGN.search(w)))


_STRONG_DESIGN = re.compile(r"\b(?:couleurs?|colou?rs?|polices?|fonts?|typo\w*|palette|charte|th[èe]me|theme|compact\w*|mise en page|layout|airy|minimal\w*|"
                            r"colonnes?|columns?|[ée]pur[ée]e?|a[ée]r[ée]e?)\b|#[0-9a-f]{3}", re.I)  # fmt: skip


def edit_like(words: str, kind: str = "") -> bool:
    """The words carry an edit verb (« ajoute », « intègre », « mets à jour », « code ça »): with an artifact open,
    a follow-up that may change it. A hint only (the router decides, see ``router`` ``canvas``)."""
    w = own_words_of(words)
    return bool(_EDIT.search(w) or ((not kind or _family(kind) == "code") and _CODE_IT.search(w)))


def edit_veto(words: str, kind: str) -> str:
    """Why the words can NOT be an edit of the open artifact, even when the model says so ('' when they can): a
    how-to question, another object named (« ce mail », « ma réunion »), a new artifact of another kind on its own
    subject. The safety net under the router's ``canvas: edit``."""
    w = own_words_of(words)
    if not w.strip():
        return "empty"
    if _HOWTO.search(w[:120]) and not re.search(r"\b(?:peux-tu|can you)\b", w[:60], re.I):
        return "how-to question"
    if _foreign_object(w, kind) and not _NAMED_PART.search(w):
        return "another object"
    created = ask(w)
    if created and created != _family(kind) and _NEW_SUBJECT.search(w):
        return "a new artifact"
    return ""


def own_words_of(words: str) -> str:
    from birds.harness.router import own_words

    w = (words or "").strip()
    return own_words(w) or w


def _family(kind: str) -> str:
    return {"diagram": "code"}.get(kind, kind)


# « annule », « reviens à la version précédente », « restaure la v2 », « undo », « go back to version 2 »: a version the
# canvas already holds becomes the newest again (the browser has every version; the server names the one to restore)
_RESTORE = re.compile(
    r"^\W*(?:(?:s['’]il te pla[iî]t|stp|please)\s*,?\s*)?(?:"
    r"annule[rz]?(?:\s+(?:[çc]a|cela|(?:la|ta)\s+derni[èe]re\s+(?:modification|modif|action|version)|"
    r"(?:le|ton)\s+dernier\s+changement|les?\s+changements?))?|"
    r"undo(?:\s+(?:that|it|the\s+last\s+(?:change|edit)))?|revert(?:\s+(?:that|it|the\s+last\s+change))?|"
    r"(?:reviens|revenir|retourne[rz]?|retour|repasse[rz]?|go\s+back|revert|roll\s*back|switch\s+back)\s+"
    r"(?:(?:à|a|au|en|sur|to)\s+)?(?:la\s+|the\s+)?(?P<rel>version\s+(?:pr[ée]c[ée]dente|d['’]avant|"
    r"d['’]origine|initiale)|previous\s+version|version\s+before|original\s+version|"
    r"(?:v|version\s*)(?P<n>\d{1,3}))|"
    r"restaure[rz]?\s+(?:la\s+)?(?:version\s+(?:pr[ée]c[ée]dente|d['’]avant)|(?:v|version\s*)(?P<n2>\d{1,3}))|"
    r"restore\s+(?:the\s+)?(?:previous\s+version|(?:v|version\s*)(?P<n3>\d{1,3}))"
    r")\s*[.!]*\s*(?:s['’]il te pla[iî]t|stp|please)?\W*$",
    re.I,
)


def restore_ask(words: str, versions: list[tuple[int, str]], current: int) -> int | None:
    """The version a typed undo or restore names (« annule » / « reviens à la version précédente »: the one before
    ``current``; « reviens à la v2 »: 2; « version d'origine »: the first), when the browser holds it and it is not
    the one shown; else None. A hint the words alone settle (a short, whole sentence), never a guess."""
    m = _RESTORE.match(str(words or "").strip())
    if not m or not versions:
        return None
    nums = [n for n, _ in versions]
    said = m.group("n") or m.group("n2") or m.group("n3")
    if said:
        n = int(said)
    elif m.group("rel") and re.search(r"origin|initial", m.group("rel"), re.I):
        n = nums[0]
    else:
        before = [x for x in nums if x < current]
        n = before[-1] if before else None
    return n if n in nums and n != current else None


_TRANSLATE = re.compile(r"\b(?:tradui[st]?|traduire|traduction|translate|translation|passe[rz]?|mets?|r[ée][ée]cri[st]|"
                        r"rewrite|write)\b[^.?!]{0,60}?\b(?:en|in|into)\s+(?P<l>anglais|english|fran[çc]ais|french)\b",
                        re.I)  # fmt: skip


def translate_to(words: str) -> str | None:
    """The language a translation ask names, when the document format has it (« traduis en anglais » -> 'en',
    « translate it into French » -> 'fr'), else None: the new version's ``lang`` (exports, dates) follows it."""
    m = _TRANSLATE.search(str(words or ""))
    if not m:
        return None
    return "en" if m.group("l").lower() in ("anglais", "english") else "fr"
