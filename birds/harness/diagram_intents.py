"""Deterministic reading of the user's own words for Bird's diagrams (make_diagram, birds/harness/tools/diagram.py).

A hint for the model router and its fallback, never the decider when the router answered (birds/harness/router.py).
``diagram`` says yes when the words ask to MAKE a diagram of a known kind (« fais un logigramme du processus de
recrutement », « organigramme de l'équipe », « diagramme de Gantt du projet », « carte mentale sur… », « diagramme de
séquence de la connexion », « draw a flowchart of… ») or paste Mermaid code to draw. ``veto`` keeps the known
look-alikes away: a how-to (« comment faire un organigramme dans Word ? »), a definition, a chart of figures
(« diagramme en barres », « camembert »), a deliverable that holds it (« une présentation avec un organigramme »), code
that draws (« en Python », « avec matplotlib »), other diagram families Bird does not draw (Venn, Ishikawa, UML
classes, circuits). ``edit`` reads a change to the diagram of the previous answer. Pure, no I/O.
"""

from __future__ import annotations

import re

from birds.harness import diagram as G
from birds.harness.intents import Intent

# the kinds Bird draws, by their names in French and English
_KIND_WORDS = (
    ("gantt", r"(?:diagrammes?|planning|plannings|chart|charts?|graphique|graphiques)\s+(?:de\s+|en\s+)?gantt|gantt|"
              r"r[ée]tro-?plannings?|retroplannings?|frise\s+de\s+projet|plannings?\s+(?:du|de|des|d')\s+projets?"),
    ("sequence", r"diagrammes?\s+de\s+s[ée]quences?|sequence\s+diagrams?|diagrammes?\s+d'interactions?"),
    ("mindmap", r"cartes?\s+mentales?|cartes?\s+heuristiques?|mind\s*-?maps?|mindmaps?|carte\s+des\s+id[ée]es"),
    ("orgchart", r"organigrammes?|org\s*-?charts?|organi[sz]ation(?:al)?\s+charts?|hi[ée]rarchie\s+de\s+l'[ée]quipe"),
    ("flowchart", r"logigrammes?|flow\s*-?charts?|flowcharts?|diagrammes?\s+de\s+(?:flux|processus|d[ée]cision|"
                  r"workflow|parcours)|process\s+(?:flow|map|diagram)s?|sch[ée]mas?\s+(?:de\s+|du\s+|des\s+|d')?"
                  r"(?:processus|process|fonctionnement|flux|d[ée]cision|principe|parcours|workflow|circuit\s+de\s+"
                  r"validation|validation|[ée]tapes)|arbres?\s+de\s+d[ée]cision|decision\s+trees?|workflow\s+diagrams?|"
                  r"cartographie\s+(?:du|des)\s+processus|diagrammes?\s+mermaid|mermaid"),
)
_KINDS = [(k, re.compile(r"\b(?:" + rx + r")\b", re.I)) for k, rx in _KIND_WORDS]
# a generic « schéma » / « diagramme » / « diagram » of a process (« fais un schéma des étapes de l'onboarding »)
_GENERIC = re.compile(r"\b(?:sch[ée]mas?|sch[ée]matise[rz]?|diagrammes?|diagrams?)\b", re.I)
_PROCESS = re.compile(r"\b(?:processus|process|proc[ée]dures?|[ée]tapes|steps|workflows?|parcours|circuit|cycle|"
                      r"onboarding|recrutement|recruitment|hiring|validation|approval|commande|order|facturation|"
                      r"invoic\w*|traitement|handling|fonctionnement|flux|flow|pipeline|d[ée]roulement|cha[iî]ne)\b",
                      re.I)  # fmt: skip
_MAKE = re.compile(
    r"\b(?:fai[st]|faire|faites|cr[ée]e[rz]?|cr[ée]ation|g[ée]n[èe]re[rz]?|dessine[rz]?|trace[rz]?|r[ée]alise[rz]?|"
    r"pr[ée]pare[rz]?|construi[st]|construire|[ée]tabli[rs]|montre[rz]?(?:-moi)?|propose[rz]?|repr[ée]sente[rz]?|"
    r"mets?(?:-moi)?|mettre|sch[ée]matise[rz]?|visualise[rz]?|il\s+me\s+faut|j'ai\s+besoin\s+d'|je\s+veux|"
    r"je\s+voudrais|peux-tu|pourrais-tu|make|create|draw|build|generate|sketch|map\s+out|chart|show|give\s+me|"
    r"i\s+need|can\s+you|could\s+you|prepare|turn|convert|transforme[rz]?|refai[st]|redo)\b",
    re.I,
)
# what is not a diagram to draw here
_HOWTO = re.compile(
    r"^\s*(?:comment|how\b|pourquoi|why\b|quand|when\b|o[uù]\b|where\b|est-ce\s+qu|qu['’]est-ce|c['’]est\s+quoi|"
    r"what\s+(?:is|are|'s)|que\s+(?:signifie|veut)|d[ée]fini\w*|define|explique\w*|explain\w*|quel(?:le)?s?\s+(?:est|"
    r"sont|logiciels?|outils?|applis?|applications?|diff[ée]rence)|which\s+(?:tool|software|app)|difference|diff[ée]rence)\b|"
    r"\b(?:avantages?\s+(?:et|d')|benefits\s+of|[àa]\s+quoi\s+sert|what\s+for|tutos?|tutorial|cours\s+(?:sur|de)|"
    r"r[èe]gles\s+(?:de|du|pour)|best\s+practices|bonnes\s+pratiques|exemples?\s+de\s+(?:logigramme|organigramme))\b",
    re.I,
)
_CHART = re.compile(r"\b(?:diagrammes?\s+(?:en\s+|à\s+)?(?:barres|b[âa]tons|secteurs|circulaire|camembert|colonnes|"
                    r"lignes|courbes?|radar|aires|bulles|dispersion|pareto|de\s+pareto|ombrothermique)|camemberts?|"
                    r"histogrammes?|pie\s+charts?|bar\s+charts?|line\s+charts?|scatter|courbes?\s+de\s+ventes)\b",
                    re.I)  # fmt: skip
_TOOLS = re.compile(r"\b(?:en|in|avec|with|sur|on|dans|under|sous)\s+(?:python|matplotlib|graphviz|plantuml|tikz|latex|"
                    r"excel|word|powerpoint|visio|lucidchart|draw\.io|drawio|miro|figma|canva|google\s+(?:docs|sheets|"
                    r"slides)|ms\s+project|project|notion|jira|confluence|javascript|js|html|d3)\b", re.I)  # fmt: skip
_DELIV = (r"(?:pr[ée]sentation|diapos?\w*|slides?|deck|powerpoint|pptx|document|docx|rapport|report|site\s+(?:web|"
          r"internet)|website|page\s+web|webpage|landing\s+page|mail|e-?mail|courriel|lettre|letter|fichier|file|"
          r"tableur|excel|xlsx|spreadsheet)")
# the deliverable is what is made (« fais une présentation avec un organigramme », « put it in a deck »), not the
# subject (« un Gantt pour un projet de site web »)
_DELIVERABLE = re.compile(
    r"(?:\b(?:fai[st]|faire|cr[ée]e[rz]?|pr[ée]pare[rz]?|r[ée]dige[rz]?|[ée]cri[st]|[ée]crire|g[ée]n[èe]re[rz]?|"
    r"make|create|write|draft|prepare|generate|build)\s+(?:-?moi\s+)?|\b(?:dans|en|sur|in|into|inside|on)\s+|^\s*)"
    r"(?:(?:un|une|le|la|les|des|mon|ma|mes|notre|nos|a|an|the|my|our)\s+)?(?:(?:petite?|nouvelle?|courte?|new|short|"
    r"small)\s+)?(?:fichier\s+)?" + _DELIV + r"\b", re.I)
# diagram families Bird does not draw: the model answers, or the canvas writes code
_OTHER = re.compile(r"\b(?:venn|ishikawa|fishbone|arr[êe]tes\s+de\s+poisson|pert|uml\s+de\s+classes?|class\s+diagrams?|"
                    r"diagrammes?\s+de\s+classes?|entit[ée]s?[- ]relations?|entity[- ]relationship|\berd?\b|mcd|"
                    r"c[âa]blage|wiring|[ée]lectriques?|electrical|circuits?\s+[ée]lectriques?|sankey|swot|"
                    r"diagrammes?\s+de\s+cas\s+d'utilisation|use\s+case\s+diagrams?|[ée]tats?-transitions?|"
                    r"state\s+diagrams?|r[ée]seau\s+(?:informatique|wifi)|network\s+diagrams?|ombrothermique|"
                    r"climatogramme|diagramme\s+de\s+phases?|phase\s+diagrams?|feynman|bode|nyquist)\b", re.I)  # fmt: skip
# the other senses: an org chart to read about, the company's own one in a file, a process to describe in prose
_NOT_ASK = re.compile(r"\b(?:mon|notre|votre|ton|leur|my|our|your|their)\s+organigramme\b.{0,40}\b(?:est|a|change|"
                      r"[ée]volue|is|has)\b|\bcorrige\w*\s+(?:mon|ce|le)\s+(?:code|mermaid)|"
                      r"\b(?:imprime\w*|print)\b", re.I)  # fmt: skip


def _clean(text: str) -> str:
    return " ".join(str(text or "").replace("’", "'").split())


def kind_of(text: str) -> str:
    """The kind the words name (flowchart, orgchart, sequence, gantt, mindmap), or ''."""
    t = _clean(text)
    for k, rx in _KINDS:
        if rx.search(t):
            return k
    if _GENERIC.search(t) and _PROCESS.search(t):
        return "flowchart"
    return ""


def subject_of(text: str) -> str:
    """The subject in the user's words: the text after the diagram's name (« … de l'équipe commerciale »)."""
    t = _clean(G._FENCE.sub("", text or ""))
    for _, rx in _KINDS:
        m = rx.search(t)
        if m:
            rest = t[m.end():].strip(" :,.;!?")
            rest = re.sub(r"^(?:de\s+la|de\s+l'|des|du|de|d'|sur\s+(?:le|la|les|l')?|pour\s+(?:le|la|les|l')?|of\s+(?:the\s+)?|"
                          r"for\s+(?:the\s+)?|about\s+(?:the\s+)?|on\s+(?:the\s+)?|qui\s+montre|showing)\s*", "", rest,
                          flags=re.I)  # fmt: skip
            if len(rest) >= 3:
                return rest[:80]
    return t[:80]


def veto(text: str, context: str = "") -> str:
    """'' or the false-trigger family that keeps make_diagram away from these words."""
    t = _clean(text)
    if not t:
        return "diagram: no words"
    if G.extract_code(text):
        return ""  # pasted Mermaid: drawn as written
    shown = bool(context) and "make_diagram" in context
    if _HOWTO.search(t) and not (shown and edit_words(t)):
        return "diagram false trigger (a how-to, a definition or a question about diagrams)"
    if _CHART.search(t):
        return "diagram false trigger (a chart of figures: make_chart)"
    if _OTHER.search(t):
        return "diagram: a family Bird does not draw (Venn, Ishikawa, UML classes, circuits…)"
    if _TOOLS.search(t):
        return "diagram false trigger (made in another tool or in code)"
    if _NOT_ASK.search(t):
        return "diagram false trigger (the user's own chart to read, code to fix, a print)"
    k = kind_of(t)
    if not k and not (shown and edit_words(t)):
        return "diagram: no diagram named in the user's words"
    if k and _DELIVERABLE.search(t) and not re.search(r"\b(?:pour|for)\s+(?:ma|mon|une?|la|le|my|a|the)\s+"
                                                      r"(?:pr[ée]sentation|document|rapport|report)", t, re.I):  # fmt: skip
        return "diagram: part of a deliverable (the canvas or the office file holds it)"
    return ""


def diagram(text: str, lang: str = "fr") -> Intent | None:
    """make_diagram for these words when they clearly ask to make one (or paste Mermaid to draw)."""
    t = _clean(text)
    if not t or len(t) > 6000:
        return None
    code = G.extract_code(text)
    if code:
        try:
            model, _ = G.parse(code)
        except G.DiagramError:
            return None
        kind = G.shown_kind(model, kind_of(t))
        return Intent("make_diagram", {"subject": subject_of(t) or kind, "kind": kind}, keep_web=False, mode="code")
    if len(t) > 400 or veto(t):
        return None
    k = kind_of(t)
    named = any(rx.search(t) for _, rx in _KINDS)
    # a named kind and a verb (« fais un organigramme de… »), or the kind leading the message (« organigramme de
    # l'équipe : … »); a generic « schéma » needs the verb and a process word
    lead = re.match(r"^\s*(?:(?:un|une|le|la|a|an|the)\s+)?(?:" + "|".join(rx for _, rx in _KIND_WORDS) + r")\b", t, re.I)
    if not k or not (_MAKE.search(t) or lead) or (not named and not _MAKE.search(t)):
        return None
    return Intent("make_diagram", {"subject": subject_of(t), "kind": k}, keep_web=False, mode="make")


# ---------------------------------------------------------------- a change to the diagram shown

_EDIT = re.compile(
    r"\b(?:ajoute[rz]?|rajoute[rz]?|ins[èe]re[rz]?|supprime[rz]?|enl[èe]ve[rz]?|retire[rz]?|renomme[rz]?|remplace[rz]?|"
    r"relie[rz]?|connecte[rz]?|d[ée]place[rz]?|d[ée]cale[rz]?|inverse[rz]?|fusionne[rz]?|s[ée]pare[rz]?|"
    r"change[rz]?|modifie[rz]?|corrige[rz]?|mets?|passe[rz]?|affiche[rz]?|refai[st]|transforme[rz]?|d[ée]veloppe[rz]?|"
    r"marque[rz]?|reviens|revenir|add|insert|remove|delete|drop|rename|replace|connect|link|move|shift|swap|merge|"
    r"split|change|edit|fix|make\s+it|turn\s+it|show\s+it|expand|mark|go\s+back|revert)\b",
    re.I,
)
_EDIT_OBJ = re.compile(
    r"\b(?:[ée]tapes?|cases?|bo[iî]tes?|n[œo]uds?|fl[èe]ches?|liens?|branches?|postes?|personnes?|services?|"
    r"[ée]quipes?|d[ée]cisions?|messages?|participants?|acteurs?|notes?|t[âa]ches?|jalons?|sections?|phases?|"
    r"id[ée]es?|niveaux?|titre|horizontal\w*|vertical\w*|gauche|droite|haut|bas|planning|schéma|sch[ée]ma|diagramme|"
    r"organigramme|logigramme|carte|version|semaines?|jours?|steps?|boxes|nodes?|arrows?|links?|positions?|roles?|"
    r"teams?|tasks?|milestones?|ideas?|title|horizontally|vertically|left|right|top|bottom|diagram|chart|map|weeks?|"
    r"days?|crit|critique|critical|erreur|error|alt|boucle|loop)\b",
    re.I,
)


_RENAME = re.compile(r"\b(?:renomme[rz]?|remplace[rz]?|rename|replace|change[rz]?|enl[èe]ve[rz]?|supprime[rz]?|"
                     r"retire[rz]?|remove|delete)\b.{0,20}[«\"“]", re.I)  # fmt: skip


def edit_words(text: str) -> bool:
    """« ajoute une étape de validation », « passe à l'horizontale », « décale tout d'une semaine »."""
    t = _clean(text)
    if len(t) > 300 or _HOWTO.search(t) or not _EDIT.search(t):
        return False
    # « renomme « Refus » en « Demande refusée » »: a box named in quotes is the object
    return bool(_EDIT_OBJ.search(t) or _RENAME.search(t))


def edit(text: str, prev: dict | None) -> bool:
    return prev is not None and edit_words(text)


def ground(args: dict, text: str, context: str) -> str:
    """'' when the subject comes from the user's words (this message, or the previous turn's for an edit)."""
    from birds.harness.router import fold, grounded

    subject = str(args.get("subject") or "")
    src = (text or "") + " " + (context or "")
    if not subject:
        return "subject missing"
    if grounded(subject, src):
        return ""
    words = [w for w in fold(subject).split() if len(w) >= 4]
    said = set(fold(src).replace("'", " ").split())
    if words and sum(w in said for w in words) * 2 >= len(words):
        return ""
    if args.get("edit") == "change" and "make_diagram" in (context or ""):
        return ""
    return "subject not in the user's words"


# the canvas is asked by name (« dans le canevas », « le code Mermaid », « un fichier .mmd »): the code canvas holds it
_CANVAS = re.compile(r"\b(?:canevas|canvas|[ée]diteur|editor|code\s+mermaid|mermaid\s+code|fichier\s+\.?mmd|\.mmd|"
                     r"[ée]crire\s+le\s+code|write\s+the\s+code|en\s+code|as\s+code)\b", re.I)  # fmt: skip


def inline(text: str) -> bool:
    """The diagram is drawn in the chat as its own card (make_diagram) rather than opened as code in the canvas: a
    diagram this module draws was asked, and the words do not name the canvas or the code."""
    t = _clean(text)
    return bool(t) and not _CANVAS.search(t) and diagram(t) is not None
