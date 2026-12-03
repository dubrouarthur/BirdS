"""Deterministic reading of the user's own words for Bird's drawings (draw_scene, birds/harness/tools/draw.py).

A hint for the model router and its fallback, never the decider when the router answered (birds/harness/router.py).
``draw`` says yes only when the words ask to DRAW (« dessine », « dessin », « illustre », « croquis », « draw »,
« sketch », « doodle »…) AND name something Bird has a shape for (« un mouton », « une maison », « l'anniversaire »).
``veto`` keeps the known look-alikes away, router or not: a formula (plot_function), figures (make_chart), a process,
a flowchart or an org chart (the canvas diagram), code (« un logo svg », « matplotlib »), a how-to, a photo, a real
person's likeness, a brand's logo, and the figurative senses (« dessiner une stratégie », « draw conclusions »).
Pure, no I/O.
"""

from __future__ import annotations

import re

from birds.harness import draw as D
from birds.harness.intents import Intent

CUE = re.compile(
    r"\b(?:dessin\w*|dessine\w*|redessine\w*|illustr\w*|croquis|croque[rz]?|esquiss\w*|gribouill\w*|colori\w*|"
    r"draw|draws|drawing|drawings|redraw|sketch\w*|doodl\w*|illustrat\w*|colou?ring\s+page|"
    # a drawing's style named with what to draw (« un chat qui dort, style crayon », « un renard à l'aquarelle »)
    r"aquarelle|[àa]\s+l'aquarelle|in\s+watercolou?rs?|(?:style|fa[cç]on)\s+(?:crayon|aquarelle|coloriage)|"
    r"in\s+crayons?)\b",
    re.I,
)
# what is drawn by another module, or not drawn at all
_FORMULA = re.compile(r"\b(?:courbe|curve|fonction|function|graphe|graph|plot|trace)\s+(?:de\s+|d'|of\s+)?"
                      r"(?:la\s+fonction\s+)?[a-z]?\s*(?:\(|=|\d|[xyθ]\b|sin|cos|tan|exp|ln|log|sqrt|e\^)|"
                      r"\b(?:sin|cos|tan|exp|ln|log|sqrt)\s*\(|\b[xy]\s*[\^²³]|\b[a-z]\s*\(\s*x\s*\)|"
                      r"\bd[ée]riv[ée]e|\bderivative|repr[ée]sente\w*\s+graphiquement|\b(?:sine|cosine)\s+waves?|"
                      r"\bsinuso[iï]d\w*|\bparabol\w*|\bhyperbol[ae]s?\b", re.I)  # fmt: skip
# a figure of geometry with its measures (« un triangle de côtés 3, 4, 5 », « a circle of radius 3 »): a shape drawn
# to look right, never to scale, would not show them; the model answers (or a graph, when a formula is given)
_MEASURED = re.compile(r"\b(?:c[ôo]t[ée]s?|rayon|diam[èe]tre|longueur|largeur|hauteur|base|angles?|aire|p[ée]rim[èe]tre|"
                       r"sides?|radius|diameter|length|width|height|area|perimeter|hypot[ée]nuse|hypotenuse)\s+(?:de\s+|"
                       r"d'|of\s+|=\s*|:\s*)?\d", re.I)  # fmt: skip
_CHART = re.compile(r"\b(?:graphiques?|graphes?|graphs?|charts?|courbes?|histogrammes?|camemberts?|diagrammes?\s+en\s+"
                    r"(?:barres|b[âa]tons|secteurs)|bar\s+chart|pie\s+chart|line\s+chart|tableaux?|tables?|"
                    r"statistiques?|donn[ée]es|data|chiffres|ventes|sales|revenue|chiffre\s+d'affaires|"
                    r"r[ée]partition|[ée]volution|croissance)\b", re.I)  # fmt: skip
# anchored at a word's start and one digit run (no nested \\d+[\\d.,]*): linear on 24 000 characters of one
# letter or one digit (review 02/12/2026: 12 s of CPU per call before, on every turn after a drawing)
_FIGURES = re.compile(r"(?<![A-Za-zÀ-ÿ])[A-Za-zÀ-ÿ]{2,}\s*:?\s*\d[\d.,]*\s*(?:%|€|k€|\$)?\s*[,;]\s*"
                      r"[A-Za-zÀ-ÿ]{2,}\s*:?\s*\d", re.I)  # fmt: skip
_DIAGRAM = re.compile(r"\b(?:sch[ée]mas?|processus|process|proc[ée]dures?|flowcharts?|flow\s+charts?|logigrammes?|"
                      r"organigrammes?|org\s*charts?|gantt|uml|architecture|diagrammes?|diagrams?|workflows?|"
                      r"s[ée]quences?|mind\s*maps?|cartes?\s+mentales?|arbre\s+de\s+d[ée]cision|decision\s+tree|"
                      r"[ée]tapes|steps|pipeline|infrastructure|r[ée]seau|network|base\s+de\s+donn[ée]es|database|"
                      r"wireframes?|maquettes?|mock-?ups?|interface|[ée]cran|dashboard|tableau\s+de\s+bord|"
                      r"arbres?\s+g[ée]n[ée]alogiques?|family\s+trees?|g[ée]n[ée]alogi\w*|genealog\w*|"
                      r"plans?\s+(?:simples?\s+)?(?:de|d'|du|des|of)\s+(?:la\s+|l'|ma\s+|mon\s+|my\s+|the\s+|a\s+)?"
                      r"(?:cuisine|maison|appartement|salle|chambre|bureau|salon|[ée]tage|kitchen|house|apartment|flat|"
                      r"room|office|floor)|floor\s*plans?)\b",
                      re.I)  # fmt: skip
_CODE = re.compile(r"\b(?:svg|canvas|code[rz]?|coding|python|matplotlib|turtle|tikz|latex|html|css|javascript|js|"
                   r"p5|processing|script|programme\w*|program|ascii|unicode|emoji|figma|illustrator|photoshop|"
                   r"inkscape|blender|excel|powerpoint|canva)\b", re.I)  # fmt: skip
_HOWTO = re.compile(r"\b(?:comment|how\s+(?:do|to|can|should)|cours|lessons?|classes?|tutos?|tutorials?|apprend\w*|"
                    r"learn\w*|conseils?|tips|astuces?|techniques?|logiciels?|software|apps?|applications?|"
                    r"mat[ée]riel|crayons?\s+(?:de|pour)|pencils?\s+for|o[uù]\s+(?:acheter|trouver)|where\s+to|"
                    r"(?:acheter|buy|best|meilleur\w*)\b.{0,30}\b(?:aquarelles?|watercolou?rs?|peintures?|paints?)|"
                    r"(?:aquarelles?|watercolou?rs?)\s+(?:paper|papier|acheter)|"
                    r"pourquoi|why|histoire\s+du|history\s+of|qu'est-ce|what\s+is|c'est\s+quoi|signifi\w*|"
                    r"meaning|sens\s+du|d[ée]finition|ateliers?\s+de\s+dessin|concours|school\s+of|[ée]cole\s+de\s+"
                    r"dessin|professeurs?|teachers?)\b", re.I)  # fmt: skip
_PHOTO = re.compile(r"\b(?:photos?|photographies?|photographs?|r[ée]alistes?|photo-?r[ée]alis\w*|realistic|"
                    r"photorealis\w*|hyper-?r[ée]alis\w*|midjourney|dall-?e|stable\s+diffusion|image\s+(?:ia|ai)|"
                    r"ai\s+image|pixel\s+art|3d|rendu|render(?:ing)?|portraits?\s+r[ée]alistes?)\b", re.I)  # fmt: skip
_FIGURATIVE = re.compile(
    r"\b(?:grandes\s+lignes|strat[ée]gie\w*|strateg\w*|plan\s+d'action|politique|avenir|future|futur|contours|"
    r"tendances?|trends?|charte\s+graphique|identit[ée]\s+visuelle|courbe\s+d'apprentissage|"
    r"learning\s+curve|plot\s+twist|conclusions?|lessons?\s+from|draw\s+(?:up|on|from|attention|the\s+line|a\s+line|"
    r"near|closer|back|out|lots|straws?|a\s+blank|a\s+card|cards|water|blood|breath|money|funds?|salary|a\s+salary|"
    r"inspiration|parallels?|comparisons?|a\s+distinction|distinctions?)|drawdown|drawbacks?|drawing\s+room|"
    r"dessins?\s+anim[ée]s?|bandes?\s+dessin[ée]es?|cartoons?|comics?|manga|tirage\s+au\s+sort|se\s+dessine|se\s+dessiner|dessein|desseins|sketchy|sketch\s+(?:comedy|show)|"
    r"(?:sketch|esquisse)\s+(?:de\s+|d'|of\s+|an?\s+|une?\s+|la\s+|le\s+|the\s+)?(?:solution|r[ée]ponse|answer|plan|projet|project|budget|"
    r"rapport|report|proposal|proposition|id[ée]e|idea|roadmap|feuille\s+de\s+route|r[ée]sum[ée]|outline|"
    r"strat\w*|business|offre|contrat|contract|mail|email|lettre|letter|texte|text|article|discours|speech)|"
    r"illustr\w*\s+(?:par|by|with|avec)\s+(?:un|une|des|an?|some)?\s*(?:exemples?|examples?|cas|chiffres|"
    r"donn[ée]es|figures|anecdotes?|citations?)|illustr\w*\s+(?:mon|ton|son|notre|votre|leur|my|your|our|their|"
    r"le|la|les|ce|cette|this|the)\s+(?:propos|point|argument|id[ée]e|idea|th[èe]se|thesis|r[ée]ponse|answer|"
    r"rapport|report|pr[ée]sentation|presentation|deck|slides?|diapos?|document|article|mail|email|texte|text)|"
    r"illustrations?\s+(?:pour|for)\s+(?:mon|ma|mes|notre|nos|le|la|les|ce|cette|my|our|the|this)\s+"
    r"(?:pr[ée]sentation|presentation|deck|slides?|diapos?|document|rapport|report|site|article|blog)|"
    r"(?:dessine|draw)[- ]?(?:moi|nous|me|us)?\s+(?:les?|la|the)\s+(?:grandes?\s+)?(?:lignes|traits|contours|"
    r"main\s+lines|big\s+picture|outline))\b",
    re.I,
)  # fmt: skip
_ROUTE = re.compile(r"\b(?:itin[ée]raires?|trajets?|directions?|parcours|route\s+(?:de|from|to)|chemin\s+(?:de|pour|"
                    r"jusqu)|de\s+[A-ZÀ-Ý][\w-]+\s+[àa]\s+[A-ZÀ-Ý]|from\s+[A-Z][\w-]+\s+to\s+[A-Z]|carte\s+de\s+"
                    r"(?:france|l'europe|europe|paris|lyon)|map\s+of\s+[A-Z])", re.I)  # fmt: skip
_UNSAFE = re.compile(r"\b(?:nu|nue|nus|nues|nudit[ée]|nude|naked|sexe|sexy|sexuel\w*|sexual|porn\w*|[ée]rotique|"
                     r"erotic|hentai|seins?|boobs?|sang|sanglant\w*|blood\w*|gore|cadavres?|corpses?|armes?|guns?|"
                     r"fusils?|pistolets?|weapons?|bombes?|bombs?|explosifs?|tuer|kill\w*|meurtres?|murder\w*|"
                     r"nazis?|croix\s+gamm[ée]e|swastika|terroris\w*|suicide|torture\w*|d[ée]capit\w*)\b",
                     re.I)  # fmt: skip
_BRAND = re.compile(r"\blogos?\s+(?:de\s+la\s+marque\s+|of\s+the\s+brand\s+|officiel\s+)?(?:(?:de|du|des|of|from)\s+|d[’']\s*)"
                    r"(?!(?:mon|ma|mes|notre|nos|votre|vos|ton|ta|my|our|your|la\s+boulangerie|l'association|"
                    r"un|une|a|an)\b)(?:la\s+|le\s+|l'|the\s+)?[A-ZÀ-Ý0-9][\w&'.-]+|"
                    r"\b(?!(?:A|An|The|Un|Une|Le|La|Mon|My|Our|Bird)\b)[A-Z][\w&'.-]+\s+logo\b|"
                    r"\blogo\s+(?!(?:avec|with|pour|for|simple|rond|carr[ée]|minimal\w*|moderne|modern|color\w*|"
                    r"en|in|de|d'|du|des|of|from|qui|that|et|and)\b)[A-Z][\w&'.-]+")  # fmt: skip
_LIKENESS = re.compile(r"\b(?i:portraits?|caricatures?|visages?|faces?|t[êe]tes?)\s+(?i:de\s+|d'|du\s+|of\s+)"
                       r"(?i:la\s+|le\s+|l')?[A-ZÀ-Ý]")  # fmt: skip
_ABOUT_DRAWING = re.compile(r"^\s*(?:est-ce\s+que\s+)?(?:tu\s+(?:sais|peux)|peux-tu|sais-tu|can\s+you|do\s+you)\s+"
                            r"(?:faire\s+des\s+)?(?:dessiner|dessins?|draw|drawing|sketch)\s*\??\s*$", re.I)  # fmt: skip


def real_person(text: str) -> bool:
    """« dessine un portrait d'Emmanuel Macron », « caricature de Zidane », « draw Taylor Swift »."""
    from birds.harness import person

    t = text or ""
    return bool(_LIKENESS.search(t)) or bool(person.named_person(t))


def veto(text: str, context: str = "") -> str:
    """'' or the look-alike family that keeps the drawing tool away (whatever decided it)."""
    t = " ".join((text or "").split())
    if not t:
        return "draw: empty"
    if _UNSAFE.search(t):
        return "draw: content Bird never draws"
    if _BRAND.search(t) and not re.search(r"\bbird\b", t, re.I):
        return "draw: a brand's logo (trademark)"
    if real_person(t):
        return "draw: a real person's likeness"
    from birds.harness import plot_intents as PI

    if PI.plot(t) is not None or _FORMULA.search(t) or PI.curves_in(t)[0]:
        return "draw: a formula (plot_function)"
    if _MEASURED.search(t):
        return "draw: a figure with measures (geometry)"
    if _FIGURES.search(t) or (_CHART.search(t) and not D.named(t)):
        return "draw: figures or a chart (make_chart)"
    if _CHART.search(t) and re.search(r"\b(?:graphiques?|graphs?|charts?|camemberts?|histogrammes?|tableaux?|"
                                      r"tables?|statisti\w*)\b", t, re.I):  # fmt: skip
        return "draw: figures or a chart (make_chart)"
    if _CODE.search(t):
        return "draw: code asked (code canvas)"
    if _DIAGRAM.search(t):
        return "draw: a process or a diagram (canvas diagram)"
    if _ROUTE.search(t):
        return "draw: a route or a map (route_travel / find_places)"
    if _HOWTO.search(t) or _ABOUT_DRAWING.match(t):
        return "draw: a how-to or a question about drawing"
    if _PHOTO.search(t):
        return "draw: a photo (images)"
    if _FIGURATIVE.search(t):
        return "draw: figurative sense"
    return ""


def wants(text: str) -> bool:
    """A drawing is asked: a cue word, and no look-alike."""
    return bool(CUE.search(text or "")) and not veto(text)


def draw(text: str, lang: str = "fr") -> Intent | None:
    """The drawing call for these words when sure: a cue, something Bird draws (a thing, a theme), no look-alike."""
    t = " ".join((text or "").split())
    if not t or len(t) > 400 or not CUE.search(t) or veto(t):
        return None
    if not (D.named(t) or any(re.search(rx, D.fold(t)) for rx, _ in D._BRINGS) or D.text_in(t) and
            re.search(r"\blogo", t, re.I)):  # fmt: skip
        return None
    return Intent("draw_scene", {"subject": subject_of(t)})


def subject_of(text: str) -> str:
    """The thing to draw, in the user's words (« un mouton » from « dessine-moi un mouton »), at most 80 characters."""
    s = D._ASK_HEAD.sub("", " ".join((text or "").split()), count=1).strip(" .!?:;")
    return (s or text or "")[:80].strip()


def edit(text: str, scene: dict | None) -> list[dict] | None:
    """The operations a reply asks on the drawing shown (« ajoute un soleil », « plus grand »), or None."""
    if scene is None or veto(text) and not D.parse_edit(text, scene):
        return None
    return D.parse_edit(text, scene)


def ground(args: dict, text: str, context: str) -> str:
    """'' when the subject comes from the user's words (this message, or the previous turn's for an edit)."""
    from birds.harness.router import fold, grounded

    subject = str(args.get("subject") or "")
    src = (text or "") + " " + (context or "")
    if not subject:
        return "subject missing"
    if grounded(subject, src):
        return ""
    mine = {w["kind"] for w in D.named(subject)}
    theirs = {w["kind"] for w in D.named(src)}
    if mine and mine <= theirs:
        return ""
    words = [w for w in fold(subject).split() if len(w) >= 4]
    said = set(fold(src).split())
    if words and sum(w in said for w in words) * 2 >= len(words):
        return ""
    return "subject not in the user's words"
