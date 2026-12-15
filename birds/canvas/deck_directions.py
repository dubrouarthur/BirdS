"""Short, source-free composition cues for newly requested presentations.

The topic and audience select local examples, never a slide count, a data
point, a tool call or a hard-coded layout. No request text is echoed.
"""

from __future__ import annotations

import re
import unicodedata

_EDIT = re.compile(
    r"\b(?:modifi\w*|retouch\w*|refais|corrig\w*|edite\w*|repren\w*|remplace\w*|ajoute\w*|tradui\w*|"
    r"version precedente|fichier joint|ci[- ]joint|jointe?s?|pj|existant\w*|charte|maquette|gabarit|"
    r"modele fourni|ce modele|a partir (?:du|de ce) fichier|revise|edit|restyle|fix|redo|replace|"
    r"update|change|add|translate|attached|attachment|previous|existing|template|brand (?:book|guide\w*)|"
    r"same (?:format|style|design)|respecte le plan|follow the outline|sans (?:aucun\w* )?(?:image\w*|photo\w*|"
    r"illustration\w*|visuel\w*)|(?:no|without) (?:any )?(?:photos?|images?|visuals?|illustrations?)|text only|"
    r"texte (?:seul|uniquement))\b|\.(?:pptx?|potx|pdf|docx?|xlsx?)\b"
)
_STYLE = re.compile(
    r"\b(?:couleurs?|palette|logo|marque|brand\w*|styles?|typograph\w*|police|fonts?|theme|fond|background|"
    r"colou?rs?|sombre|clair|dark|light|monochrome|noir|blanc|bleu\w*|rouge|orange|vert\w*|violet|rose|"
    r"black|white|blue|red|green|pink|purple|minimal\w*|epure\w*|sobre|motif|identite visuelle)\b|#[0-9a-f]{3,8}\b"
)

_LANDMARK = (
    r"chateaux?|tour eiffel|eiffel tower|castles?|patrimoine gothique|gothic heritage|"
    r"(?:architecture|art|cathedrales?|eglises?|rosaces?) gothiques?|gothic (?:architecture|art|cathedrals?|"
    r"church(?:es)?|rose windows?)|vitraux (?:de|des) (?:la )?cathedrales?|cathedral stained glass"
)

# Ordered by specificity of the brief. Layout methods are for the native writer only.
_DIRECTIONS = (
    (r"gantt|feuille de route|roadmaps?|planning|jalons?|calendrier|milestones?|project plan", "copper", "roadmap",
     "Distingue les tâches parallèles des dépendances indiquées. Trace les durées documentées sur un axe commun.",
     "Separate parallel work from dependencies. Map documented durations to a shared time axis."),
    (r"heat ?maps?|carte de chaleur|matrice (?:de donnees|chiffree)", "iris", "heatmap",
     "Si les cellules sont comparables, montre le motif de la matrice sur une même échelle, avec les valeurs et unités.",
     "If cells are comparable, reveal the matrix pattern on one scale, keeping values and units visible."),
    (r"avant[- /]+apres|before[- /]+after|dumbbell", "citron", "dumbbell",
     "Aligne les deux états. Si les mesures sont comparables, montre les écarts sans en déduire une cause.",
     "Align both states. If measurements are comparable, show the differences without inferring a cause."),
    (r"atelier|formation|pedagog\w*|tutoriel|training|workshop|lesson|onboarding|exercices?|cours", "orchid", "steps",
     "Pars d’une situation à résoudre. Décompose le geste, puis propose une mise en pratique avec son corrigé.",
     "Start with a situation to solve. Demonstrate the steps, then pair a practice task with its solution."),
    (r"compar\w*|choisir|arbitr\w*|options?|versus|vs|choos\w*|trade[- ]offs?", "atlas", "compare",
     "Pose le choix. Aligne les options sur les mêmes critères et montre quel critère ferait basculer la décision.",
     "Frame the choice. Compare options on matching criteria and show which condition changes the decision."),
    (r"architecture logicielle|logiciels?|api|cloud|informatique|software|pipeline|flux|process\w*|workflow|system design",
     "prism", "flow",
     "Suis un exemple de bout en bout. Légende les échanges du schéma et montre où une défaillance se manifeste.",
     "Trace one example end to end. Label each handoff in the diagram and locate the first sign of failure."),
    (r"resultats?|financ\w*|ventes?|trimestr\w*|chiffre d'affaires|marges?|budget|sales|revenues?|earnings|quarter\w*",
     "tide", "chart",
     "Ouvre sur l’écart le plus utile. Graphique pour la tendance, tableau pour les montants exacts. Garde unités et périodes.",
     "Lead with the most useful variance. Chart the trend and tabulate exact amounts. Keep units and periods visible."),
    (_LANDMARK, "print", "timeline",
     "Garde le nom du monument dans le titre. Relie dates et tournants.",
     "Keep the landmark in the title. Pair dates with turning points."),
    (r"fleurs?|floral\w*|flowers?|pollen\w*|pollini\w*|botan\w*|abeilles?|bees?", "orchid", "custom",
     "Passe de la plante au détail. Utilise un schéma légendé pour montrer le mécanisme étudié.",
     "Move from the whole plant to the detail. Label a diagram of the mechanism being studied."),
    (r"verre|vitraux|vitrail|glass|optique|optics", "prism", "steps",
     "Montre les changements de matière ou de lumière étape par étape et légende un exemple.",
     "Show how material or light changes step by step and caption an example."),
    (r"ocres?|ochre|sables?|dunes?|deserts?", "dune", "image_text",
     "Relie un détail de texture au paysage. Distingue les observations des hypothèses.",
     "Connect a detail of texture to the whole landscape. Separate observations from hypotheses."),
    (r"histoire|histori\w*|history|monuments?|patrimoine|muse\w*|heritage|louvre|gravure\w*|engrav\w*", "copper", "timeline",
     "Ouvre sur un détail documenté. Relie les dates aux tournants et termine sur ce qui subsiste aujourd’hui.",
     "Open with a documented detail. Pair dates with turning points and end with what survives today."),
    (r"voyages?|itineraire|territoires?|travel|routes?|destinations?|touris\w*|oceans?|littoral|coastal|mers?", "lagoon", "image_text",
     "Organise un parcours par lieux. Alterne vue d’ensemble et détail légendé pour distinguer chaque étape.",
     "Build a route through places. Alternate an overview with captioned details that distinguish each stop."),
    (r"climat\w*|energie|energy|biodivers\w*|environnement\w*|environment\w*|ecologi\w*|forests?|forets?|paysages?", "alpine", "custom",
     "Pars d’un phénomène observable. Schématise le mécanisme avec des légendes et distingue mesure et projection.",
     "Start from an observable phenomenon. Label the mechanism in a diagram and separate measurements from projections."),
    (r"scien\w*|biolog\w*|physi\w*|chimie|chemistry|astronom\w*", "night", "custom",
     "Pose une question observable. Légende un schéma pour expliquer le phénomène et distingue faits et hypothèses.",
     "Ask an observable question. Label a diagram to explain the phenomenon and separate observations from hypotheses."),
    (r"arts?|artistes?|artists?|musi\w*|jazz|opera|cinema|films?|peinture|painting|theatre", "rosewood", "two_columns",
     "Pars d’une œuvre précise puis rapproche deux détails. Distingue les éléments documentés de leur interprétation.",
     "Open with a specific work, then juxtapose two details. Distinguish documented features from interpretation."),
    (r"mode|luxe|collection\w*|sacs?|maroquinerie|fashion|luxury|portfolio|photograph\w*|exposition", "linen", "image_text",
     "Compose une ouverture visuelle puis isole un détail de matière ou de fabrication. Légende les visuels disponibles.",
     "Open with a visual spread, then isolate a material or craft detail. Caption the available images."),
    (r"cuisine|gastronom\w*|restaurant\w*|alimentation|food|recettes?|recipes?|agricult\w*", "dune", "steps",
     "Suis la transformation d’un ingrédient au résultat. Fais ressortir le geste décisif avec un détail légendé.",
     "Follow an ingredient through to the result. Highlight the decisive technique in a captioned detail."),
    (r"pitch|invest\w*|produits?|products?|lancement|launch|start[- ]?up\w*", "signal", "two_columns",
     "Montre le problème d’un utilisateur, puis l’usage concret du produit. Sépare les preuves disponibles des hypothèses.",
     "Show a user’s problem, then the product in use. Keep demonstrated outcomes separate from assumptions."),
    (r"direction|comex|codir|board|executive\w*|decision\w*", "copper", "compare",
     "Commence par la décision attendue, expose le compromis et isole les points ouverts.",
     "Start with the decision required, show the trade-off and isolate open questions."),
)
_AUDIENCES = (
    (r"comex|codir|comite de direction|dirigeants?|board|executives?|leadership",
     "Pour la direction, explicite l’impact et le point à trancher.",
     "For executives, make the impact and the decision explicit."),
    (r"enfants?|eleves?|debutants?|college|lycee|kids|students?|beginners?|classroom",
     "Pour les novices, explique le vocabulaire en situation et vérifie la compréhension par une question.",
     "For beginners, explain terms in context and check understanding with a question."),
    (r"ingenieurs?|developpeurs?|techniciens?|engineers?|developers?|technical teams?",
     "Pour l’équipe technique, précise les prérequis, les limites et un test concret.",
     "For the technical team, identify prerequisites, limitations and a concrete test."),
)


# Public About labels (site/assets/home.js). Recreate the native artwork with
# the matching palette and default cover, never the sample title or its data.
_COVERS = {
    "alpine": ("les forets d'altitude", "alpine forests"),
    "orchid": ("la forme des fleurs", "flower shapes"),
    "prism": ("le verre en couleurs", "coloured glass"),
    "copper": ("l'art de la gravure", "the art of engraving"),
    "modern": ("une saison au jardin", "a season in the garden"),
    "dune": ("terres d'ocre", "ochre landscapes"),
    "signal": ("affiches en ville", "city posters"),
    "lagoon": ("jardins du littoral", "coastal gardens"),
}
_GALLERY = re.compile(
    r"\b(?:galerie|gallery|page a[ -]propos|l'a[ -]propos|a[ -]propos (?:de )?bird|about page|bird(?:'s)? about)\b"
)
_REFERENCE = re.compile(
    r"\b(?:(?:same )?(?:style|design|couverture|cover|theme|look)|comme|like|inspired by|inspiree? de)"
    r"(?: (?:de|du|of|as|the|la|le)){0,3}[ :'\"-]*$"
)


def _gallery_cover(text: str) -> tuple[str, str]:
    """Separate an explicitly named visual reference from the actual topic."""
    if not _GALLERY.search(text):
        return "", text
    matches = [(theme, m) for theme, labels in _COVERS.items() for label in labels
               if (m := re.search(rf"\b{label}\b", text))]
    if not matches:
        return "", text
    if len(matches) != 1 or re.search(r"\b(?:pas|sans|jamais|evite\w*|not|never|avoid|don't|without|instead of)\b", text):
        return "", ""
    theme, match = matches[0]
    before, after = text[:match.start()], text[match.end():]
    lead = _REFERENCE.search(before)
    end = re.match(r"[ '\"-]*(?:cover|design|style)\b", after)
    if not lead and not end:
        return "", text
    topic = (before[:lead.start()] if lead else before) + " " + (after[end.end():] if end else after)
    if _STYLE.search(topic):
        return "", topic
    return theme, topic


def _normal(words: str) -> str:
    words = (words or "")[:4000].replace("’", "'").replace("–", "-").replace("—", "-")
    return " ".join(unicodedata.normalize("NFKD", words).encode("ascii", "ignore").decode().lower().split())


def open_landmark(words: str, title: str) -> bool:
    """Only a bare creation brief whose complete subject matches the generated headline."""
    text, heading = _normal(words).rstrip(".!?"), _normal(title)
    if (not heading or len(words) > 400 or not re.search(rf"\b(?:{_LANDMARK})\b", heading)
            or _EDIT.search(text) or _STYLE.search(text) or _GALLERY.search(text)
            or re.search(r"\b(?:image\w*|photos?|illustr\w*|cover|couverture|dessin\w*|sans|without|"
                         r"chateaux? (?:d'eau|de (?:cartes|sable))|sand castles?)\b", text)):
        return False
    lead = re.match(r"^(?:(?:fais|cree[rz]?|prepare[rz]?|genere[rz]?|make|prepare|create|build)(?:[ -]moi)? )?"
                    r"(?:(?:un|une|des|a) )?(?:presentation|diaporama|slides?|diapositives?|deck|powerpoint|pptx?) "
                    r"(?:(?:de|en|of) [1-9]\d? (?:diapositives?|diapos?|slides?) )?(?:sur|on|about) ", text)
    if not lead:
        return False
    article = r"^(?:(?:les?|la|the) |l')"
    return re.sub(article, "", text[lead.end():]) == re.sub(article, "", heading)


def requested_cover(words: str) -> str:
    """An unambiguous gallery example requested for a new file, never an inferred style."""
    theme, text = _gallery_cover(_normal(words))
    return theme if theme and text and not _EDIT.search(text) else ""


def suggest(words: str, lang: str, *, native: bool = False) -> str:
    """Return a bounded optional suggestion for a trusted creation route."""
    text = _normal(words)
    cover, text = _gallery_cover(text) if native else ("", text)
    if not text or _EDIT.search(text):
        return ""
    fr = lang != "en"
    audience = next((f if fr else e for pattern, f, e in _AUDIENCES if re.search(rf"\b(?:{pattern})\b", text)), "")
    direction = next((row for row in _DIRECTIONS if re.search(rf"\b(?:{row[0]})\b", text)), None)
    if not direction and not audience and not cover:
        return ""
    notes = ["Piste facultative pour la présentation, selon les faits disponibles et les consignes." if fr else
             "Optional presentation approach, subject to the supplied evidence and instructions."]
    if direction:
        _, theme, method, french, english = direction
        notes.append(french if fr else english)
        if native and not cover and not _STYLE.search(text) and not _GALLERY.search(text):
            options = f'theme="{theme}"'
            if theme == "print":
                options += ', motif="auto", d.cover(layout="auto")'
                notes.append("Sans photo pertinente et autorisée, garde l’illustration native. Pas de génération par défaut."
                             if fr else "Without a relevant licensed photo, keep the native illustration. Do not generate by default.")
            notes.append(f'Exemple possible avec {options} et d.{method}.' if fr else
                         f'Possible example with {options} and d.{method}.')
    if cover:
        options = f'theme="{cover}", motif="auto"'
        notes.append(f'Pour la galerie, utilise {options} dans Deck puis d.cover(layout="auto") sans photo '
                     'sauf demande explicite. Garde le sujet et les données demandés.' if fr else
                     f'For the gallery cover use {options} in Deck and d.cover(layout="auto") without a photo '
                     'unless requested. Keep the requested topic and data.')
    if audience:
        notes.append(audience)
    return "\n(" + " ".join(notes) + ")"
