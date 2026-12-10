"""The component registry: every block a deck, a document or a site can hold, with the words that name it and what it
falls back to. One entry per component; a new one is an entry here, training examples (scripts/build_tools_mix.py,
task « design ») and eval cases (tests/fixtures/design_edit_cases.json), never a special case in a parser.

Before (89a9d9d): a ``::: jauge`` block the model wrote was read as plain text with a repair nobody saw, and a known
block whose lines did not parse (``::: timeline`` without dates) came out EMPTY, a title alone. Now an unknown name
resolves through the aliases to the nearest component that exists (a gauge is shown as a KPI, a FAQ as a list,
pricing as a table), the repair is listed in the version (« bloc “jauge” affiché comme indicateur »), and a block
whose body has text never comes out empty (``dsl.directive_part`` keeps the lines as text).

Data-bearing fallbacks (kpi, table) still go through the figures check of the turn: a number the request or the
research does not trace is never shown as a fact.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Component:
    name: str
    kinds: tuple[str, ...]  # deck, doc, site
    part: str  # the part type it is drawn as (dsl.PART_TYPES)
    label: dict = field(default_factory=dict)  # {"fr", "en"}: how a repair or a chip names it
    aliases: tuple[str, ...] = ()
    needs_data: bool = False  # figures or prices: never invented (figures check, « [à compléter] »)
    layout: str = ""  # a doc component that is a layout of its section (columns)
    pattern: str = ""  # a site component: the codekit pattern it maps to


_DS = ("deck", "doc", "site")
REGISTRY: tuple[Component, ...] = (
    # the 14 part types of dsl.PART_TYPES, drawn by today's code
    Component("text", _DS, "text", {"fr": "texte", "en": "text"}, ("texte", "paragraphe", "paragraph")),
    Component("list", _DS, "list", {"fr": "liste", "en": "list"}, ("liste", "puces", "bullets")),
    Component("kpi", _DS, "kpi", {"fr": "indicateur", "en": "KPI"},
              ("kpis", "indicateurs", "chiffres cles", "chiffres-cles", "stats", "metrics"), needs_data=True),
    Component("image", _DS, "image", {"fr": "image", "en": "picture"}, ("photo", "illustration", "visuel")),
    Component("chart", _DS, "chart", {"fr": "graphique", "en": "chart"}, ("graphique", "graph", "courbe",
              "diagramme"), needs_data=True),  # fmt: skip
    Component("table", _DS, "table", {"fr": "tableau", "en": "table"}, ("tableau", "grid"), needs_data=True),
    Component("timeline", _DS, "timeline", {"fr": "frise", "en": "timeline"}, ("frise", "chronologie",
              "roadmap", "feuille de route", "planning", "calendrier")),  # fmt: skip
    Component("quote", _DS, "quote", {"fr": "citation", "en": "quote"}, ("citation", "temoignage", "testimonial")),
    Component("code", ("deck", "doc"), "code", {"fr": "code", "en": "code"}, ()),
    Component("callout", _DS, "callout", {"fr": "encadré", "en": "callout"}, ("encadre", "a retenir", "note",
              "alerte", "astuce")),  # fmt: skip
    Component("heading", ("doc",), "heading", {"fr": "sous-titre", "en": "subheading"}, ("sous-titre", "intertitre")),
    Component("compare", _DS, "compare", {"fr": "comparaison", "en": "comparison"}, ("comparaison", "versus", "vs",
              "avant apres", "avant-apres")),  # fmt: skip
    Component("steps", _DS, "steps", {"fr": "étapes", "en": "steps"}, ("etapes", "processus", "process", "methode")),
    Component("cards", _DS, "cards", {"fr": "cartes", "en": "cards"}, ("cartes", "piliers", "pillars", "features",
              "atouts", "benefices", "benefits")),  # fmt: skip
    # new in the MVP: data-only conversions onto the renderers above
    Component("columns", ("deck", "doc"), "compare", {"fr": "deux colonnes", "en": "two columns"},
              ("colonnes", "deux colonnes", "two columns", "2 colonnes", "2 columns"), layout="columns"),
    Component("pricing", _DS, "table", {"fr": "tarifs", "en": "pricing"},
              ("tarifs", "tarif", "prix", "offres", "formules", "grille tarifaire", "prices"), needs_data=True,
              pattern="pricing"),  # fmt: skip
    # names the model or a person uses for which a nearby component exists
    Component("gauge", _DS, "kpi", {"fr": "jauge", "en": "gauge"}, ("jauge", "jauges", "compteur", "counter",
              "progress", "progression", "barre de progression", "meter"), needs_data=True),  # fmt: skip
    Component("team", _DS, "cards", {"fr": "équipe", "en": "team"}, ("equipe", "membres", "members", "people")),
    Component("faq", _DS, "list", {"fr": "FAQ", "en": "FAQ"}, ("questions frequentes", "questions-reponses",
              "q&r", "q&a")),  # fmt: skip
    Component("gallery", ("deck", "site"), "image", {"fr": "galerie", "en": "gallery"}, ("galerie", "grille d'images",
              "mosaique", "portfolio")),  # fmt: skip
    # the free canvas of the larger model (birds/canvas/free.py): a sidebar and an exercise with its answer, read only
    # on its turns (dsl.FREE_PARSE), never offered nor named by a word here (the small model's path is unchanged)
    Component("aside", ("doc",), "aside", {"fr": "encadré latéral", "en": "sidebar"}),
    Component("exercise", ("doc",), "exercise", {"fr": "exercice", "en": "exercise"}),
)
FREE = ("aside", "exercise")
BY_NAME = {c.name: c for c in REGISTRY}
PART_OF = {c.name: c.part for c in REGISTRY}
MAX_ENUM = 12  # the EditIntent schema offers at most this many components (a 4B model reads short enums well)
# the components EditIntent may add or convert to, per kind, most useful first (≤ 12)
OFFERED = {
    "deck": ("kpi", "chart", "table", "timeline", "compare", "steps", "cards", "quote", "image", "gauge", "pricing",
             "team"),
    "doc": ("columns", "table", "chart", "kpi", "timeline", "callout", "list", "quote", "image", "pricing", "steps",
            "faq"),
    "site": ("pricing", "faq", "team", "gallery", "timeline", "cards", "compare", "quote", "kpi", "steps"),
}  # fmt: skip


def fold(text: object) -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[\s_]+", " ", s).strip()


_ALIASES = {fold(a): c.name for c in REGISTRY if c.name not in FREE for a in (c.name, *c.aliases)}


def of(word: object) -> Component | None:
    """The component a word names (« jauge », « tarifs », « Team »), or None."""
    w = fold(word)
    hit = _ALIASES.get(w) or _ALIASES.get(w.replace("-", " ")) or _ALIASES.get(w.rstrip("s"))
    return BY_NAME.get(hit) if hit else None


def offered(kind: str) -> tuple[str, ...]:
    return OFFERED.get("site" if kind == "code" else kind, OFFERED["deck"])[:MAX_ENUM]


def note(c: Component, word: str) -> dict:
    """The repair a fallback lists in the version (FR/EN): « bloc “jauge” affiché comme indicateur »."""
    shown = BY_NAME[c.part] if c.part in BY_NAME else c
    return {"fr": f"bloc « {word} » affiché comme {shown.label.get('fr', shown.name)}",
            "en": f"“{word}” block shown as a {shown.label.get('en', shown.name)}"}  # fmt: skip


def mentioned(words: str, kind: str) -> Component | None:
    """The first offered component the words name (« ajoute une section tarifs » -> pricing), longest alias first."""
    w = fold(words)
    names = set(offered(kind))
    best = None
    for alias, name in sorted(_ALIASES.items(), key=lambda kv: -len(kv[0])):
        m = re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", w) if name in names and len(alias) >= 3 else None
        if m:
            # « un tableau des tarifs »: the specific component (pricing) before the generic one (table)
            key = (name in GENERIC, m.start())
            if best is None or key < best[0]:
                best = (key, name)
    return BY_NAME[best[1]] if best else None


_ACCENTS = {"a": "[aàâä]", "e": "[eéèêë]", "i": "[iîï]", "o": "[oôö]", "u": "[uùûü]", "c": "[cç]"}
# where the block goes is not what it is about: « … à la fin », « … après la diapo 2 », « … dans la présentation »
_PLACE = re.compile(r"\s+(?:(?:tout\s+)?[àa]\s+la\s+(?:toute\s+)?fin|en\s+(?:toute\s+)?fin|au\s+d[ée]but|en\s+(?:dernier|premier)|"
                    r"(?:apr[èe]s|avant|dans|sur)\s+(?:la|le|l['’]|cette|ce)\s*(?:diapo\w*|slide|section|page|"
                    r"pr[ée]sentation|document|deck|site)\b.*|(?:at|to)\s+the\s+(?:very\s+)?(?:end|start|beginning)|"
                    r"(?:after|before|in|on|to)\s+(?:the|this)\s+(?:slide|section|page|deck|presentation|document|site)\b.*)$",
                    re.I)


def subject_of(words: str, c: Component) -> str:
    """What the block is about, in the request's own words: « ajoute une jauge du taux de remplissage » -> « taux de
    remplissage », « add a gauge of the fill rate » -> « fill rate »; '' when the words name none (the component's
    own name is the title then). Never invented: a span of the request, its placement (« à la fin ») left out."""
    for alias in sorted((c.name, *c.aliases), key=len, reverse=True):
        pat = "".join(_ACCENTS.get(ch, re.escape(ch)) for ch in fold(alias))
        art = r"(?:(?:les|la|le)\s+|l['’]\s*)?"
        m = re.search(rf"(?<![\w]){pat}s?\s+(?:de\s+la\s+|de\s+l['’]\s*|du\s+|des\s+|de\s+|d['’]\s*|sur\s+{art}|"
                      rf"(?:of|on|about)\s+(?:the\s+)?)"
                      rf"(?P<s>[^.,;:!?\n]{{2,60}})", str(words or ""), re.I)  # fmt: skip
        if m:
            s = _PLACE.sub("", m.group("s").strip()).strip(" '’\"«»")
            # « du taux de remplissage de 80 % »: the figure is the block's value, not its title
            s = re.sub(r"\s+(?:de|à|a|at|of|:)?\s*[-+]?\d[\d\s.,]*\s*%\s*$", "", s).strip()
            if re.match(r"(?i)(?:diapo\w*|slides?|sections?|pages?)\s+\d+\b", s):
                return ""  # « sur la diapo 3 »: where, not what
            return s if re.search(r"[A-Za-zÀ-ÿ]{3}", s) else ""
    return ""


# the generic parts: named in many asks whose content the model writes (« un tableau des actions »)
GENERIC = frozenset({"text", "list", "table", "kpi", "chart", "image", "callout", "heading", "quote", "code"})


def placeholder_part(c: Component, lang: str = "fr", label: str = "") -> dict:
    """A data-bearing component added with no figures given: its shape with « [à compléter] » cells, never an
    invented number (CLAUDE.md: nothing invented). ``label``: what it measures, in the request's words."""
    blank = "[to be completed]" if lang == "en" else "[à compléter]"
    if c.name == "pricing":
        head = ["Offer", "Price", "Includes"] if lang == "en" else ["Formule", "Prix", "Inclus"]
        names = ["Essential", "Pro", "Team"] if lang == "en" else ["Essentiel", "Pro", "Équipe"]
        return {"t": "table", "rows": [head, *[[n, blank, blank] for n in names]]}
    if c.part == "kpi":
        return {"t": "kpi", "items": [{"value": blank, "label": label or c.label.get("en" if lang == "en" else "fr", ""),
                                       "delta": ""}]}  # fmt: skip
    if c.part == "table":
        return {"t": "table", "rows": [["", ""], [blank, blank]]}
    if c.part == "chart":
        return {"t": "table", "rows": [["", ""], [blank, blank]]}
    return {"t": "text", "text": blank}
