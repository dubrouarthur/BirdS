"""One optional, offline design example per new interface. Never copy request text into the example."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import fold


@dataclass(frozen=True)
class Direction:
    match: str
    fr: str
    en: str
    css: str
    paper: str = ""
    ink: str = ""


# Pick by use and subject. Structure, hierarchy and interaction should still differ in monochrome.
DIRECTIONS = (
    Direction(
        r"3d|three\.?js|webgl2?",
        "Compose la scène comme un décor en volume, avec premier plan, repères de profondeur, lumière latérale "
        "et ombres de contact. Pour une poursuite, caméra derrière le personnage et cible toujours visible. "
        "Three.js local permet le modelage doux avec three/addons/geometries/RoundedBoxGeometry.js.",
        "Stage foreground, depth cues, side lighting and contact shadows. In a chase, track from behind the "
        "character and keep the target visible. Local Three.js includes three/addons/geometries/RoundedBoxGeometry.js "
        "for softly sculpted props.",
        "canvas{display:block;width:100%;height:100%}.hud{position:absolute;inset:1rem 1rem auto;display:flex;"
        "flex-wrap:wrap;justify-content:space-between;gap:.5rem}",
    ),
    Direction(
        r"jeu|jeux|game|arcade|pixel art|snake|morpion|puzzle",
        "Fais du terrain le point focal. Dessine des silhouettes lisibles avec Path2D ou SVG, un décor en plans "
        "et un score en bord de scène. Donne un retour visuel aux touches et aux gestes.",
        "Lead with the playfield. Draw readable silhouettes using Path2D or SVG, layer the scenery and place the "
        "score at the edge. Give immediate visual feedback for keys and gestures.",
        ".arena{display:grid;grid-template-rows:auto minmax(0,1fr) auto;min-height:90svh}"
        ".arena output{font:bold 1.4rem ui-monospace,monospace;font-variant-numeric:tabular-nums}",
        "#fff3c0", "#381e50",
    ),
    Direction(
        r"dashboard|tableau de bord|reporting|analytics|indicateurs?|kpis?|pilotage",
        "Ouvre sur la tendance décisive. Trace la série en SVG avec unités et libellés directs, puis un tableau "
        "compact et filtrable qui donne accès aux mêmes valeurs. Aligne les chiffres.",
        "Lead with the decisive trend. Label units and values directly on an SVG chart. Provide the same values "
        "in a compact filterable table with aligned figures.",
        ".report{font-variant-numeric:tabular-nums}.report svg{display:block;width:100%;height:auto}"
        ".report td{text-align:end}.report th[scope=row]{text-align:start;font-weight:500}",
        "#f3f6f7", "#122f3d",
    ),
    Direction(
        r"kanban|agenda|planning|gestionnaire|messagerie|calendrier|task manager|planner|calendar|inbox|todo",
        "Fais apparaître directement l'espace de travail. Liste et détail sélectionné côte à côte, puis une "
        "colonne sur mobile. Place les actions près de l'élément actif. Prévois une commande clavier pour chaque geste.",
        "Open on the workspace. Pair the list with the selected detail, stacking on mobile. Keep actions next to "
        "the active item and give every gesture a keyboard equivalent.",
        ".desk{display:grid;align-items:start;gap:1.2rem}.desk>*{min-width:0}"
        "@media(min-width:50rem){.desk{grid-template-columns:16rem minmax(0,1fr)}}",
        "#f3f3eb", "#233b32",
    ),
    Direction(
        r"formulaire|inscription|questionnaire|calculatrice|simulateur|convertisseur|sign[- ]?up|form|calculator|converter",
        "Construis un parcours de saisie lisible. Une colonne courte, les unités accolées aux champs, l'aide et "
        "les erreurs près du libellé, puis le résultat ou l'étape suivante en évidence.",
        "Use a short input column with inline units, help and errors next to each label. Emphasise the computed "
        "result or next step.",
        "form{max-inline-size:34rem;margin-inline:auto;display:grid;gap:1.25rem}"
        "fieldset{min-inline-size:0}output{font-size:clamp(1.6rem,6vw,3rem);overflow-wrap:anywhere}",
        "#fff6ed", "#412347",
    ),
    Direction(
        r"concerts?|festivals?|billetterie|club de musique|line[- ]?up|gigs?|music venue|brutalis\w*",
        "Construis une affiche typographique. Joue sur la taille des noms, un motif géométrique en SVG et une "
        "grille d'horaires à filets épais. Donne un accès immédiat à la programmation.",
        "Build a typographic poster. Contrast large names with a geometric SVG motif and a tightly ruled timetable. "
        "Make the programme immediately accessible.",
        ".poster h1{font:900 clamp(2.6rem,10vw,9rem)/.98 system-ui;letter-spacing:-.05em;overflow-wrap:anywhere}"
        ".set{display:flex;gap:1em;flex-wrap:wrap;border-block-start:3px solid;padding-block:.8em}",
        "#edff72", "#231536",
    ),
    Direction(
        r"portfolio|photograph\w*|galerie|gallery|architect\w*|exposition|exhibition|lookbook",
        "Laisse les œuvres structurer la page. Alterne grand format et diptyque asymétrique avec légendes "
        "numérotées. Sur mobile, conserve l'ordre de lecture et les proportions de chaque image.",
        "Let the work shape the page. Alternate a full-width feature with an asymmetric diptych and numbered "
        "captions. Preserve reading order and original image proportions on mobile.",
        ".folio{display:grid;gap:clamp(1rem,4vw,4rem);align-items:end}.folio figure{margin:0}"
        "@media(min-width:44rem){.folio{grid-template-columns:3fr 2fr}.folio figure:first-child{grid-column:1/-1}}",
        "#f7f5f0", "#252421",
    ),
    Direction(
        r"luxe|couture|maroquinerie|parfum\w*|bijoux|joaillerie|de mode|hermes|luxury|fashion|jewell?ery|fragrance",
        "Compose un catalogue de maison. Un objet en très grand, une légende fine, un titre à empattements et "
        "des détails de matière. Réserve l'accent aux actions et aux repères de collection.",
        "Compose a collection catalogue. Pair a large object study with a fine caption, a serif title and close-ups "
        "of material details. Keep accents for actions and collection markers.",
        ".collection{margin-inline:auto;max-width:76rem;padding:5vw}.collection h1{font:clamp(2rem,7vw,6rem)/1.04 "
        "Georgia,serif;overflow-wrap:anywhere}.collection figcaption{letter-spacing:.07em;margin-block:1rem}",
        "#f8f2e8", "#3b201b",
    ),
    Direction(
        r"boulanger\w*|patisser\w*|restaurant\w*|cafe|bistro\w*|bakery|coffee|brasserie|traiteur",
        "Évoque un menu imprimé. Une illustration de la spécialité, des lignes nom et prix liées par des points, "
        "les horaires et l'adresse à portée de main. Utilise uniquement les informations connues.",
        "Set a printed menu with a custom illustration of the speciality, dotted leaders between items and prices, "
        "and easy access to hours and location. Use known information only.",
        ".menu{font:1.15rem/1.6 Georgia,serif}.dish{display:flex;gap:.5em;align-items:baseline;overflow-wrap:anywhere}"
        ".dish::before{content:'';flex:1;order:1;border-bottom:1px dotted}.dish span:last-child{order:2}",
        "#fff0cd", "#5a2415",
    ),
    Direction(
        r"boutique|produits?|catalogue|panier|shop|e-?commerce|storefront|products?|catalog",
        "Mets ensemble l'article, ses options et le prix. Sur grand écran juxtapose un rail d'achat et une "
        "galerie de détails. Sous le visuel, rapproche les variantes et la commande sur mobile.",
        "Bring the item, options and price together. Pair a purchase rail with a detail gallery on wide screens. "
        "On mobile, group variants and action below the main visual.",
        ".item{display:grid;gap:2rem;align-items:start}.item>*{min-width:0}"
        "@media(min-width:52rem){.item{grid-template-columns:minmax(0,3fr) 2fr}.buy{position:sticky;top:2rem}}",
        "#f5f4ed", "#263326",
    ),
    Direction(
        r"randonnee|itineraires?|voyage\w*|tourisme|travel|hiking|trails?|tourism|guides? de visite",
        "Compose un carnet de route. Un tracé schématique SVG avec étapes numérotées, puis une frise verticale "
        "liant chaque étape à son récit. Garde des liens textuels utilisables sans le dessin.",
        "Compose a route journal. Pair a schematic SVG path with numbered stops and a vertical trail of short "
        "stories. Provide text links that remain usable without the drawing.",
        ".route{border-inline-start:2px solid;padding-inline-start:1.5rem}.route li{margin-block:2rem}"
        ".route li::marker{font:bold 1.1rem ui-monospace,monospace}",
        "#f1f1d8", "#174540",
    ),
    Direction(
        r"documentation|developer\w*|developpeur\w*|tutoriel\w*|tutorials?|api reference",
        "Présente un exemple exécutable dès l'entrée. Place les explications et le code en regard, avec des "
        "ancres de section et la sortie attendue. Le code seul peut défiler horizontalement.",
        "Lead with a runnable example. Pair explanations with source code, section links and expected output. "
        "Keep horizontal scrolling inside the code block.",
        ".lesson{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,22rem),1fr));gap:2rem}"
        ".lesson pre{min-width:0;overflow:auto;padding:1rem;font:1rem/1.6 ui-monospace,monospace}",
        "#eaf2fe", "#1a2141",
    ),
    Direction(
        r"mairie|municipal\w*|collectivite\w*|service public|town hall|city council|public service",
        "Commence par les démarches les plus recherchées. Classe les liens par besoin dans de grandes lignes "
        "textuelles, avec horaires et contact en marge. Garde des libellés complets sur petit écran.",
        "Start with the services residents need most. Group descriptive links in roomy rows by task, with hours "
        "and contact alongside. Keep full labels on small screens.",
        ".services a{display:flex;align-items:center;min-height:3rem;padding-block:.5rem;border-block-end:1px solid;"
        "text-underline-offset:.2em;overflow-wrap:anywhere}",
        "#f3f5ff", "#192a65",
    ),
    Direction(
        r"meteo|weather|temperature\w*|climat\w*|astronom\w*|planetes?|astronomy|planets?",
        "Dessine le phénomène en SVG légendé. Associe au visuel une mesure ou une observation sourcée et sa "
        "description en texte. Réserve l'animation aux changements utiles et propose un état fixe.",
        "Draw a labelled SVG of the phenomenon. Pair it with a sourced measurement or observation and a text "
        "description. Animate meaningful changes only and provide a still state.",
        ".observatory figure{margin:0}.observatory svg{display:block;width:100%;max-height:55svh}"
        ".observatory figcaption{max-width:52ch;margin:1rem auto;line-height:1.55}",
        "#e5f7fb", "#12334c",
    ),
    Direction(
        r"editorial\w*|journal|reportage|actualites|magazine|blog|article|newsletter|newsroom",
        "Ouvre comme un journal. Titre de une, chapô, colonne de lecture et notes en marge. Conserve une mesure "
        "courte et une numérotation discrète des sections.",
        "Open like a newspaper. Lead with a headline, a standfirst, a reading column and marginal notes. Keep a "
        "short line length and quiet section numbers.",
        "article{max-width:65ch;margin-inline:auto;font:1.15rem/1.62 Georgia,serif}"
        "article h2{border-block-start:1px solid;padding-block-start:.7em}article p+p{text-indent:1.4em}",
        "#fbf6ed", "#26222c",
    ),
)

_WEB = re.compile(
    r"\b(?:sites?|minisite|website|pages?|landing|web|html|css|interface|application|app|jeu|game|dashboard|"
    r"portfolio|blog|boutique|formulaire|tableau de bord|simulateur|calculatrice|convertisseur|kanban|"
    r"3d|webgl2?|three\.?js|calculator|converter|webapp|landing page|form|storefront)\b"
)
_REFERENCE = re.compile(
    r"\b(?:maquette fournie|maquette jointe|cette maquette|charte|capture d'ecran|screenshot|mockup|wireframe|"
    r"figma|brand guidelines|design system|pixel perfect|meme style|same style|a l'identique|reproduis|replicate|"
    r"conserve|preserve|existing design|copie le style|inspire[- ]toi de|like this|comme sur|"
    r"maquette de reference|selon (?:la|ma) maquette|reference design|match the design)\b"
)
_NON_WEB = re.compile(r"\b(?:cli|terminal|scraper|scraping|python|powershell|bash|backend|sdk|sql)\b")
_PALETTE = re.compile(
    r"#[a-f\d]{3,8}\b|\b(?:palette|couleurs?|colou?rs?|sombre|dark|clair|light|monochrome|noir|blanc|"
    r"rouge|orange|bleu|vert|rose|violet|jaune|black|white|red|blue|green|pink|purple|yellow)\b"
)


def preserve(words: str) -> bool:
    return bool(_REFERENCE.search(fold(words[:1800])))


def project_prompt(kit: dict | None, words: str, lang: str) -> str:
    """Keep one sample. Add only a composition hint if a component is already present."""
    from .web_patterns import project_example

    if preserve(words):
        return ""
    sample = project_example(kit, lang)
    if sample and "editorial" in ((kit or {}).get("patterns") or []):
        return sample
    idea = suggest(words, lang, short=bool(sample))
    return "\n\n".join(part for part in (idea, sample) if part)


def suggest(words: str, lang: str, *, short: bool = False) -> str:
    """Return a short suggestion from local constants. User choices take precedence over every example."""
    text = fold(words[:1800])
    if not _WEB.search(text) or _NON_WEB.search(text) or preserve(words):
        return ""
    en = lang == "en"
    head = (
        "Optional art direction. Follow the user's choices first. Keep AA contrast, keyboard focus, touch targets "
        "and reduced motion. Check the composition at 360 px and desktop. "
        if en else
        "Piste facultative. Les choix demandés priment. Garde le contraste AA, le focus clavier, les cibles "
        "tactiles et le mouvement réduit. Vérifie la composition à 360 px et sur ordinateur. "
    )
    for item in DIRECTIONS:
        if not re.search(r"\b(?:" + item.match + r")\b", text):
            continue
        if short:
            return ("Optional. " + item.en) if en else ("Piste facultative. " + item.fr)
        palette = ""
        if item.paper and not _PALETTE.search(text):
            palette = (f":root{{--paper:{item.paper};--text:{item.ink}}}"
                       f"@media(prefers-color-scheme:dark){{:root{{--paper:{item.ink};--text:{item.paper}}}}}"
                       "body{background:var(--paper);color:var(--text)}")
        return head + (item.en if en else item.fr) + "\n```css\n" + palette + item.css + "\n```"
    if short:
        return ""
    return head + (
        "Choose a layout from the content itself. A dominant image, a working tool or a reading column call for "
        "different proportions and type. Reserve cards for genuinely repeated items. Draw original details with "
        "inline SVG or CSS. Reuse local assets only."
        if en else
        "Déduis la composition du contenu. Une image dominante, un outil et une colonne de lecture appellent des "
        "proportions et des polices différentes. Réserve les cartes aux éléments répétés. Dessine les détails en "
        "SVG intégré ou CSS. Utilise seulement les ressources locales."
    )
