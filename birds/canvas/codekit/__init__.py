"""The code kit: what helps a small model write a beautiful, working page in the canvas.

Three things, all data the harness owns (never the model's text):

- ``kit.css``: Bird's design system for pages (tokens, light / dark through ``prefers-color-scheme``, typography,
  accessible components). The harness adds it to every web page the canvas creates and links it from index.html,
  so the page is themed, readable at 360 px and in dark mode even when the model writes little CSS;
- ``TEMPLATES``: starting points for the frequent families (a landing page, a minisite about a subject, a product
  page, a dashboard, a form, a converter, a calculator, a small game, a portfolio, an event page, a weather page),
  each a working index.html + style.css + script.js built on the kit;
- ``patterns.PATTERNS`` (components: header, hero, cards, SVG charts, sortable table, tabs, modal, quiz, kanban…)
  and ``sources`` (a concise HTML / CSS / JS / accessibility reference, and keyless open APIs with licence, call,
  fields and a sample response, since the preview has no network).

**Bird decides** which ones help (``decide``): one short call, constrained by a JSON schema whose enums are the
catalogue's names, answers ``{"template": "dashboard", "patterns": ["data-table"], "apis": []}``. The answer is
validated (``check``); the keyword rules (``hint``) are only hints in the prompt and the fallback when the call is
unavailable, slow or unusable. ``context`` then writes what the model is shown on the creation turn: the template's
files, the snippets of the chosen patterns, the API entries and the reference.
"""

from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

from .patterns import PATTERNS
from .sources import APIS, LICENCE_SHORT, REF
from .web_patterns import STANDALONE as WEB_PATTERNS
from .web_patterns import snippet

log = logging.getLogger("bird.codekit")

HERE = Path(__file__).resolve().parent
KIT_NAME = "kit.css"
MAX_PATTERNS = 3
MAX_APIS = 2
MAX_TOKENS = 100  # {"template", "patterns", "apis", "images", "subject"}: about 45 tokens
BUDGET_S = 3.0
PROJECT_BUDGET_S = 8.0  # the call that also says « page » or « project »: a cold prompt cache must not decide it
MAX_MESSAGE_CHARS = 400
STOP = ["<|im_end|>", "<|endoftext|>", "\n\n"]
PREFIX = '{"template":'


@dataclass(frozen=True)
class Template:
    name: str
    fr: str
    en: str
    has: tuple[str, ...] = ()  # patterns the template already shows (not repeated in the context)


TEMPLATES: tuple[Template, ...] = (
    Template("landing", "landing page / site vitrine : héros, atouts, avis, appel à l'action",
             "landing page / showcase site: hero, features, testimonial, call to action",
             ("header-nav", "hero", "cards")),
    Template("minisite", "minisite sur un sujet (animal, lieu, thème) : portrait, fiche, sections, chiffres, FAQ",
             "minisite about a subject (animal, place, topic): portrait, fact sheet, sections, figures, FAQ",
             ("header-nav", "hero", "cards", "facts", "kpis", "accordion", "illustration")),
    Template("product", "page produit : visuel, prix, coloris, quantité, ajout au panier",
             "product page: picture, price, colours, quantity, add to cart"),
    Template("dashboard", "tableau de bord : chiffres clés, graphique SVG, tableau",
             "dashboard: key figures, SVG chart, table", ("kpis", "svg-bars")),
    Template("form", "formulaire validé (inscription, contact, réservation)",
             "validated form (sign-up, contact, booking)", ("form-validation",)),
    Template("converter", "convertisseur (devises, unités) : saisie, sélecteurs, résultat en direct",
             "converter (currencies, units): input, selects, live result", ("fetch-fallback",)),
    Template("calculator", "calculatrice ou simulateur : écran, touches, clavier",
             "calculator or simulator: display, keys, keyboard"),
    Template("game", "mini-jeu : score, chrono, record, rejouer",
             "small game: score, timer, best score, play again", ("countdown",)),
    Template("portfolio", "portfolio : projets filtrables, à propos, contact",
             "portfolio: filterable projects, about, contact", ("header-nav", "cards", "timeline", "form-validation")),
    Template("event", "page d'événement : date, compte à rebours, programme en onglets, lieu, billets",
             "event page: date, countdown, programme in tabs, venue, tickets", ("header-nav", "hero", "tabs", "timeline")),
    Template("weather", "page météo : maintenant, courbe des 7 jours, jour par jour (Open-Meteo)",
             "weather page: now, 7-day chart, day by day (Open-Meteo)", ("svg-line", "fetch-fallback")),
)  # fmt: skip
BY_NAME = {t.name: t for t in TEMPLATES}
LABELS = {"landing": ("Landing page", "Landing page"), "minisite": ("Minisite", "Minisite"),
          "product": ("Page produit", "Product page"), "dashboard": ("Tableau de bord", "Dashboard"),
          "form": ("Formulaire", "Form"), "converter": ("Convertisseur", "Converter"),
          "calculator": ("Calculatrice", "Calculator"), "game": ("Mini-jeu", "Small game"),
          "portfolio": ("Portfolio", "Portfolio"), "event": ("Événement", "Event"),
          "weather": ("Météo", "Weather")}  # fmt: skip
NONE = "none"


# ---------------------------------------------------------------- the files


@lru_cache(maxsize=1)
def kit_css() -> str:
    return (HERE / KIT_NAME).read_text(encoding="utf-8")


@lru_cache(maxsize=32)
def template_files(name: str) -> tuple[dict, ...]:
    """The template's files, index.html first: ({'name', 'lang', 'text'}, …)."""
    folder = HERE / "templates" / name
    out = []
    for fname, lang in (("index.html", "html"), ("style.css", "css"), ("script.js", "js")):
        f = folder / fname
        if f.exists():
            out.append({"name": fname, "lang": lang, "text": f.read_text(encoding="utf-8")})
    return tuple(out)


def has_kit(files: list[dict]) -> bool:
    return any(f.get("name") == KIT_NAME for f in files)


_KIT_VARS = re.compile(r"var\(\s*(--(?:bg|surface|card|ink|muted|line|accent|accent-ink|accent-soft|ok|bad))\s*\)")
_KIT_USED = re.compile(r"wrap|card|btn|hero|hero-grid|kpis?|site-head|site-foot|eyebrow|lead|"
                       r"facts|band|split|stack|icon-btn|badge|timeline|toast")  # fmt: skip
_OWN_STYLE = re.compile(r"<style\b[^>]*>([\s\S]*?)</style\s*>", re.I)


def own_design(files: list[dict]) -> bool:
    """Keep authored CSS when generic names like .card and --accent are defined by the site itself."""
    html = [f for f in files if f.get("lang") == "html" or str(f.get("name", "")).lower().endswith(".html")]
    if not html:
        return False
    markup = "\n".join(str(f.get("text") or "") for f in html)
    sheets = [str(f.get("text") or "") for f in files if f.get("lang") == "css" and f.get("name") != KIT_NAME]
    styles = "\n".join(_OWN_STYLE.findall(markup) + sheets)
    styles = drop_self_references(re.sub(r"/\*.*?\*/", "", styles, flags=re.S))
    if "kit.css" in markup or "kit.css" in styles or len(styles.strip()) < 150:
        return False
    css = styles + "\n" + "\n".join(re.findall(r"""\bstyle\s*=\s*["']([^"']*)["']""", markup, re.I))
    defined = set(re.findall(r"(?<![\w-])(--[\w-]+)\s*:\s*[^;}\s]", css))
    if set(_KIT_VARS.findall(css)) - defined:
        return False
    used = {name for attr in re.findall(r"""\bclass\s*=\s*["']([^"']*)["']""", markup, re.I)
            for name in attr.split() if _KIT_USED.fullmatch(name)}
    selectors = (part.rsplit("}", 1)[-1] for part in styles.split("{")[:-1])
    local = {name for selector in selectors for name in re.findall(r"\.([\w-]+)", selector)}
    return len(used - local) < 2


_SELF_REF = re.compile(r"(?<![\w-])(--[\w-]+)\s*:\s*var\(\s*\1\s*\)\s*;?[ \t]*\n?")


def drop_self_references(text: str) -> str:
    """``--bg: var(--bg)``: a custom property defined by itself is a cycle, invalid in CSS, and it voids the kit's
    variable for the whole page (live 28/11/2026: the kanban page's text vanished in dark mode). Such a line never
    means anything else, so it is removed; an empty ``:root {}`` left behind is harmless."""
    return _SELF_REF.sub("", text)


class _PageStyles(HTMLParser):
    """Find real styles, ignoring examples in comments or scripts. Keep the source markup intact."""

    def __init__(self):
        super().__init__()
        self.first = self.kit = None

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag != "style" and (tag != "link" or "stylesheet" not in (fields.get("rel") or "").lower().split()):
            return
        if self.first is None:
            self.first = self.getpos()
        href = fields.get("href") or ""
        if tag == "link" and not self.kit and re.fullmatch(r"(?:(?:\.\.?/)+|/)?kit\.css(?:[?#].*)?", href):
            self.kit = self.getpos(), self.get_starttag_text()


def _link_kit(page: dict) -> str:
    """The preview omits CSS linked only by a sibling. Link the kit before each page's own overrides."""
    html = page["text"]
    styles = _PageStyles()
    try:
        styles.feed(html)
    except (ValueError, AssertionError):
        return html  # malformed declaration in a user page: leave the original intact

    def offset(pos):
        line, column = pos
        return sum(len(s) + 1 for s in html.split("\n", line - 1)[:-1]) + column

    path = "../" * page.get("name", "").count("/") + KIT_NAME
    tag = f'<link rel="stylesheet" href="{path}">'
    if styles.kit:
        pos, previous = styles.kit
        at = offset(pos)
        if html[at:at + len(previous)] != previous:
            return html
        # A copied link may be one directory off. Keep the query, attributes and quote style.
        tag = re.sub(r"""(\shref\s*=\s*['"]?)(?:(?:\.\.?/)+|/)?kit\.css(?=[?#"'\s>])""",
                     lambda m: m[1] + path, previous, count=1, flags=re.I)
        if pos == styles.first:
            return html[:at] + tag + html[at + len(previous):]
        html = html[:at] + html[at + len(previous):]
    if styles.first:
        at = offset(styles.first)
    elif end := re.search(r"</head\s*>", html, re.I):
        at = end.start()
    else:
        start = re.search(r"<head\b[^>]*>", html, re.I) or re.search(r"<html\b[^>]*>", html, re.I)
        at = start.end() if start else 0
    return html[:at] + tag + "\n" + html[at:]


def guard_patch(files: list[dict], base_files: list[dict]) -> list[dict]:
    """A patch turn on a kit page: the files the model rewrote, without self-defined custom properties (the same
    cycle as on creation). kit.css itself is never taken from the model (``code.merge`` refuses a file not shown)."""
    if not has_kit(base_files):
        return files
    bird = any(f.get("name") == KIT_NAME and "kit.css — le kit de Bird" in f["text"][:200] for f in base_files)
    out = []
    for f in files:
        if f.get("lang") in ("css", "html") and f.get("name") != KIT_NAME:
            text = _link_kit(f) if bird and f["lang"] == "html" and not own_design([f]) else f["text"]
            f = dict(f, text=drop_self_references(text))
        out.append(f)
    return out


def apply_kit(files: list[dict]) -> list[dict]:
    """Add the kit once and link it from each HTML page. Pure: new dicts."""
    # a kit.css the model wrote itself (against the rule) is not Bird's: dropped, Bird's own is added below
    out = [dict(f) for f in files if f.get("name") != KIT_NAME or f.get("text") == kit_css()]
    for f in out:
        if f.get("lang") in ("css", "html") and f.get("name") != KIT_NAME:
            f["text"] = drop_self_references(f["text"])
    entry = next((f for f in out if f.get("name", "").lower() == "index.html"), None) or next(
        (f for f in out if f.get("lang") == "html"), None
    )
    if entry is None:
        return out
    for f in out:
        if f is entry or (f.get("lang") == "html" and not own_design([f])):
            f["text"] = _link_kit(f)
    if not has_kit(out):
        out.insert(out.index(entry) + 1, {"name": KIT_NAME, "lang": "css", "text": kit_css()})
    return out


# ---------------------------------------------------------------- the rules (hints and fallback)


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c)).replace("’", "'")


# what the words often say, per name: hints only (shown to the model, and the fallback when its call fails)
_T_HINTS = {
    "weather": r"\b(?:meteo|previsions?|weather|forecast|open-meteo)\b",
    "dashboard": r"\b(?:tableau de bord|dashboard|kpis?|indicateurs|reporting)\b",
    "converter": r"\b(?:convertisseur|conversion|convertir|converter|devises?|currenc\w*)\b",
    "calculator": r"\b(?:calculatrice|calculette|calculator|simulateur|simulator)\b",
    "game": r"\b(?:jeu|jeux|game|mini-jeu|morpion|tic-tac-toe|snake|memory|puzzle|quiz)\b",
    "product": r"\b(?:page produit|fiche produit|product page|e-?commerce|boutique|panier|cart)\b",
    "portfolio": r"\b(?:portfolio|book|cv en ligne)\b",
    "event": r"\b(?:evenement|festival|conference|concert|salon|mariage|billetterie|event|meetup)\b",
    "form": r"\b(?:formulaire|inscription|sign[- ]?up|register|login|connexion)\b",
    "minisite": r"\b(?:mini-?site|petit site|site (?:sur|pour parler|qui presente)|parler (?:de|des|du)|"
    r"presenter (?:les|le|la)|decouvrir)\b",
    "landing": r"\b(?:landing|page d'accueil|site vitrine|vitrine|startup|home ?page|site web|site internet|tarifs?|pricing|"
    r"website|web site)\b",
}
# a showcase is a landing page even when it is called a « mini-site » (« Crée un mini-site vitrine pour ma
# boulangerie à Lyon », the home screen's own example, gave the minisite about an animal: « Nom savant ou
# catégorie », « Habitat », « Régime »): read first
_T_FIRST = (("landing", r"\b(?:vitrine|showcase)\b"),)
# a site « pour mon / ma / notre… » is one's own business (« un site pour mon salon de coiffure »): read after the
# families that name what the page does (« un site pour mon jeu de morpion » stays a game, « … mon tableau de bord »
# a dashboard, a sign-up form a form), before the event, minisite and landing words
_T_DOES = ("weather", "dashboard", "converter", "calculator", "game", "product", "portfolio", "form")
_T_OWN = ("landing", r"\b(?:site|website|site web)\b.{0,24}\b(?:pour|for) (?:mon|ma|mes|notre|nos|my|our)\b")
_T_ORDER = (
    *_T_FIRST,
    *((n, _T_HINTS[n]) for n in _T_DOES),
    _T_OWN,
    *((n, rx) for n, rx in _T_HINTS.items() if n not in _T_DOES),
)
_P_HINTS = {
    "lucide-links": r"\b(?:lucide|icones? (?:de navigation|svg|integrees?)|(?:inline|navigation|svg) icons?)\b",
    "page-nav": r"\b(?:multi[- ]?pages?|(?:plusieurs|several|multiple|[2-9]|[1-9]\d+|deux|trois|quatre|cinq|two|three|four|five) pages)\b",
    "editorial": r"\b(?:editorial\w*|magazine|carnet de voyage|travel journal|photo essay)\b",
    "chapter-map": r"\b(?:sommaire|table des matieres|chapitres|table of contents|chapters|long read)\b",
    "compare-routes": r"\b(?:tableau comparatif|comparaison cote a cote|comparison table|side[- ]by[- ]side comparison)\b",
    "data-table": r"\b(?:tableau de donnees|tri(?:er)?|sort\w*|filtre\w*|filter\w*|recherche)\b",
    "tabs": r"\bonglets?\b|\btabs?\b",
    "modal": r"\b(?:modale?|popup|pop-up|dialog\w*)\b",
    "accordion": r"\b(?:faq|questions frequentes|accordeon)\b",
    "svg-line": r"\b(?:courbe|evolution|line chart|tendance)\b",
    "svg-bars": r"\b(?:histogramme|barres|graphique|chart|ventes)\b",
    "kpis": r"\b(?:chiffres cles|kpis?|indicateurs)\b",
    "pricing": r"\b(?:tarifs?|formules|pricing|abonnements?|plans?)\b",
    "switch": r"\b(?:interrupteur|mensuel|annuel|toggle|switch)\b",
    "timeline": r"\b(?:frise|chronologie|historique|timeline|etapes)\b",
    "quiz": r"\bquiz\b",
    "kanban": r"\bkanban\b",
    "countdown": r"\b(?:minuteur|chrono\w*|compte a rebours|countdown|timer|pomodoro)\b",
    "form-validation": r"\b(?:validation|valider|formulaire)\b",
    "facts": r"\b(?:fiche|carte d'identite)\b",
}
_A_HINTS = {
    "open-meteo": r"\b(?:meteo|previsions?|weather|forecast|open-meteo|temperatures?)\b",
    "frankfurter": r"\b(?:devises?|taux de change|currenc\w*|exchange rate)\b",
    "geo-api-gouv": r"\b(?:communes?|code postal|codes postaux|insee)\b",
    "api-adresse": r"\badresses?\b",
    "wikipedia": r"\b(?:wikipedia|wikipédia|encyclopedie)\b",
    "rest-countries": r"\b(?:pays d'europe|pays du monde|countries|drapeaux)\b",
    "nager-date": r"\b(?:jours? feries?|public holidays?)\b",
}


def hint(words: str) -> dict:
    """The keyword reading of the request: {'template', 'patterns', 'apis', 'images', 'subject'} (a hint, never the
    last word). ``images``: the words ask for pictures (codemedia.wants); ``subject``: the real thing the page is
    about as the words name it (« sur biarritz » → « biarritz »), researched only when Wikipedia has its card."""
    from birds.canvas import codemedia

    w = fold(words)[:MAX_MESSAGE_CHARS]
    template = next((n for n, rx in _T_ORDER if re.search(rx, w)), NONE)
    has = set(BY_NAME[template].has) if template in BY_NAME else set()
    patterns = [n for n, rx in _P_HINTS.items() if n not in has and re.search(rx, w)][:MAX_PATTERNS]
    apis = [n for n, rx in _A_HINTS.items() if re.search(rx, w)][:MAX_APIS]
    images = template != NONE and codemedia.wants(words)
    return {"template": template, "patterns": patterns, "apis": apis, "images": images,
            "subject": subject_hint(words) if template in SUBJECT_TEMPLATES else ""}


# the families a page about a real subject takes (a place, an animal, a monument, an event): the others are about
# the person's own data or tool, never researched
SUBJECT_TEMPLATES = ("minisite", "landing", "event", "portfolio")


def subject_hint(words: str) -> str:
    """« Crée un mini-site sur biarritz avec des images » → « biarritz »: the words after « sur / about », without
    what the page should have; '' for one's own business (« pour ma boulangerie ») or anything that does not look
    like a public name (grounding's own guards, the capital aside: kept only on a real Wikipedia card)."""
    from birds.harness import grounding

    return grounding.hint(words, loose=True)


# ---------------------------------------------------------------- the decision (structured output)


def schema(project: bool = False) -> dict:
    """What the picker must answer: names from the catalogue only (enums), at most 3 patterns and 2 APIs.
    ``project``: a model that works in a loop also says whether the request is a page or a project (``scope``)."""
    out = {
        "type": "object",
        "properties": {
            "template": {"type": "string", "enum": [t.name for t in TEMPLATES] + [NONE]},
            "patterns": {
                "type": "array",
                "items": {"type": "string", "enum": list(PATTERNS)},
                "maxItems": MAX_PATTERNS,
            },  # fmt: skip
            "apis": {"type": "array", "items": {"type": "string", "enum": list(APIS)}, "maxItems": MAX_APIS},
            # free-licence photos of a real subject (asked, or a place, a monument or an animal a photo shows)
            "images": {"type": "boolean"},
            # the real subject to research before writing (a place, an animal, a monument, a public person); "" for
            # one's own business, a tool or fiction
            "subject": {"type": "string", "maxLength": 80},
        },
        "required": ["template", "patterns", "apis", "images", "subject"],
        "additionalProperties": False,
    }
    if project:
        out["properties"]["scope"] = {"type": "string", "enum": list(SCOPES)}
        out["required"] = [*out["required"], "scope"]
    return out


SCOPES = ("page", "project")


def check(obj) -> tuple[dict | None, str]:
    """(clean choice, '') or (None, why). Unknown names are dropped from the lists (a list is a suggestion); an
    unknown template makes the whole answer invalid (it decides what the model is shown)."""
    if not isinstance(obj, dict):
        return None, "not an object"
    t = obj.get("template")
    if t is None:
        t = NONE
    if not isinstance(t, str) or (t not in BY_NAME and t != NONE):
        return None, "unknown template"

    def names(key: str, known, cap: int) -> list[str]:
        raw = obj.get(key) or []
        if isinstance(raw, str):
            raw = [raw]
        if not isinstance(raw, list):
            return []
        out = []
        for x in raw:
            if isinstance(x, str) and x in known and x not in out:
                out.append(x)
        return out[:cap]

    has = set(BY_NAME[t].has) if t in BY_NAME else set()
    patterns = [p for p in names("patterns", PATTERNS, MAX_PATTERNS + 3) if p not in has][:MAX_PATTERNS]
    images = obj.get("images")
    subject = obj.get("subject")
    out = {"template": t, "patterns": patterns, "apis": names("apis", APIS, MAX_APIS)}
    # images / subject: absent from an older answer (the rules then stand in: ``decide``); never on « none »
    out["images"] = (images and t != NONE) if isinstance(images, bool) else None
    out["subject"] = (plain_subject(subject) if t != NONE else "") if isinstance(subject, str) else None
    if obj.get("scope") in SCOPES:  # only asked of a model that works in a loop (``schema(project=True)``)
        out["scope"] = obj["scope"]
    return out, ""


def plain_subject(s: str) -> str:
    """A subject to research: a few plain words, never an address, markup or an instruction."""
    from birds.harness import guard

    s = re.sub(r"(?i)\b(?:https?:)?//\S+", " ", str(s or ""))
    s = re.sub(r"\s+", " ", re.sub(r"[<>*_`#\[\]{}\"]", " ", s)).strip(" .,;:-")[:80]
    if not s or len(s.split()) > 8 or guard.scan_injection(s):
        return ""
    return s


EXAMPLES = [
    ("Crée une landing page pour une boulangerie de quartier",
     {"template": "landing", "patterns": [], "apis": [], "images": False, "subject": ""}),
    ("Fais un minisite sur les manchots empereurs",
     {"template": "minisite", "patterns": ["timeline"], "apis": [], "images": True, "subject": "Manchot empereur"}),
    ("Crée un mini-site sur saint-malo avec des photos",
     {"template": "minisite", "patterns": ["gallery"], "apis": [], "images": True, "subject": "Saint-Malo"}),
    ("Fais une page produit pour ma théière en fonte, avec des photos",
     {"template": "product", "patterns": [], "apis": [], "images": True, "subject": ""}),
    ("Code un tableau de bord des inscriptions avec un tableau triable",
     {"template": "dashboard", "patterns": ["data-table"], "apis": [], "images": False, "subject": ""}),
    ("Fais une page qui affiche les prévisions météo de Lille",
     {"template": "weather", "patterns": [], "apis": ["open-meteo"], "images": False, "subject": ""}),
    ("Fais mon portfolio de graphiste, sans images",
     {"template": "portfolio", "patterns": [], "apis": [], "images": False, "subject": ""}),
    ("Écris un script Python qui renomme des fichiers",
     {"template": "none", "patterns": [], "apis": [], "images": False, "subject": ""}),
]  # fmt: skip

_HEAD = {
    "fr": (
        "Tu choisis, pour la page web que Bird va écrire, le modèle de départ, les composants et les API utiles, ou "
        'aucun. Réponds par UNE ligne JSON : {"template":"…","patterns":["…"],"apis":["…"],"images":true|false,'
        '"subject":"…"}. template "none" si aucun modèle ne convient (un script, un composant isolé, un logo SVG) ; '
        "au plus 3 composants qui manquent au modèle ; une API seulement si la page doit lire des données publiques ; "
        "images true si la personne demande des images ou si la page porte sur un sujet réel qu'une photo montre "
        "(un lieu, un monument, un animal), false si elle n'en veut pas (« sans images ») ou pour un outil ; subject : "
        "le sujet réel à rechercher avant d'écrire, bien orthographié (« Biarritz »), vide pour sa propre entreprise, "
        "un outil ou une fiction. Les indices (règles fixes) peuvent se tromper."
    ),
    "en": (
        "You choose, for the web page Bird is about to write, the starting template, the useful components and APIs, "
        'or none. Answer with ONE JSON line: {"template":"…","patterns":["…"],"apis":["…"],"images":true|false,'
        '"subject":"…"}. template "none" when no template fits (a script, a lone component, an SVG logo); at most 3 '
        "components the template lacks; an API only if the page must read public data; images true when the person "
        "asks for pictures or the page is about a real subject a photo shows (a place, a monument, an animal), false "
        "when they want none (\"no pictures\") or for a tool; subject: the real subject to research before writing, "
        "well spelt (\"Biarritz\"), empty for one's own business, a tool or fiction. Hints (fixed rules) can be "
        "wrong."
    ),
}


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# a model that may write a page entirely its own (models.Autonomy.free_code: Bird 35B): the templates are an aid,
# never a cage; « none » = its own structure, styles, canvas / WebGL, three.js (served by Bird in the preview)
_FREE = {
    "fr": "Création libre : tu peux aussi écrire la page entièrement à ta façon. Réponds template \"none\" pour un jeu, "
          "une simulation, une scène 3D ou WebGL, un shader, une animation, une visualisation animée, ou toute page "
          "au design propre qu'un modèle contraindrait ; un modèle n'est qu'une aide quand la page lui ressemble.",
    "en": "Free creation: you may also write the page entirely your own way. Answer template \"none\" for a game, a "
          "simulation, a 3D or WebGL scene, a shader, an animation, an animated visualisation, or any page with its "
          "own design a template would constrain; a template only helps when the page looks like it.",
}  # fmt: skip
FREE_EXAMPLES = [
    ("Fais un jeu 3D d'hiver avec three.js : bonhomme de neige, contrôles clavier, score",
     {"template": "none", "patterns": [], "apis": [], "images": False, "subject": ""}),
    ("Simulation de fluide en WebGL avec des curseurs de viscosité et de couleur",
     {"template": "none", "patterns": [], "apis": [], "images": False, "subject": ""}),
]  # fmt: skip


# a model that works in a loop (canvas_work.enabled: Bird 35B): the same call also says whether the request is a page
# written at once or a real project built file by file in the work loop (birds/web/canvas_work.py « projet neuf »).
# Owner 10/12/2026: « l'agent a tendance à tout coder dans le index.html […] il se limite souvent à des petits
# projets très minimes ».
_PROJECT = {
    "fr": 'Ajoute "scope" : "project" pour une application ou un site à construire comme un vrai projet (état, '
          "logique, plusieurs vues ou pages, sauvegarde, graphiques, jeu avec niveaux, outil complet, ou quand la "
          'personne parle de projet, de fichiers ou de tests) ; "page" pour une page simple, une page vitrine ou '
          "sur un sujet, un composant isolé, un logo SVG, une petite démo.",
    "en": 'Add "scope": "project" for an app or a site to build as a real project (state, logic, several views or '
          "pages, saving, charts, a game with levels, a full tool, or when the person speaks of a project, files or "
          'tests); "page" for a simple page, a showcase page or a page about a subject, a lone component, an SVG '
          "logo, a small demo.",
}  # fmt: skip
PROJECT_SCOPES = ("page", "page", "page", "page", "project", "page", "page", "page")  # = EXAMPLES, in order
PROJECT_EXAMPLES = [
    ("Fais-moi une appli de suivi d'habitudes avec des séries, des statistiques par semaine et la sauvegarde",
     {"template": "none", "patterns": [], "apis": [], "images": False, "subject": "", "scope": "project"}),
    ("Crée le site de mon cabinet d'architecte : accueil, réalisations, équipe et contact",
     {"template": "landing", "patterns": [], "apis": [], "images": False, "subject": "", "scope": "project"}),
    ("Un bouton qui change de couleur au survol",
     {"template": "none", "patterns": [], "apis": [], "images": False, "subject": "", "scope": "page"}),
]  # fmt: skip


def catalogue_text(lang: str = "fr", free: bool = False, project: bool = False) -> str:
    lg = "en" if lang == "en" else "fr"
    head = _HEAD[lg] + (" " + _FREE[lg] if free else "") + (" " + _PROJECT[lg] if project else "")
    lines = [head, "Modèles :" if lg == "fr" else "Templates:"]
    lines += [f"- {t.name} : {t.fr if lg == 'fr' else t.en}" for t in TEMPLATES]
    lines.append("Composants :" if lg == "fr" else "Components:")
    lines += [f"- {n} : {p[lg]}" for n, p in PATTERNS.items()]
    lines.append("API (sans clé) :" if lg == "fr" else "APIs (keyless):")
    lines += [f"- {n} : {a[lg]}" for n, a in APIS.items()]
    lines.append("Exemples :" if lg == "fr" else "Examples:")
    if project:
        shown = [(q, {**a, "scope": sc}) for (q, a), sc in zip(EXAMPLES, PROJECT_SCOPES, strict=True)]
        shown += [(q, {**a, "scope": "page"}) for q, a in (FREE_EXAMPLES if free else [])] + PROJECT_EXAMPLES
    else:
        shown = EXAMPLES + (FREE_EXAMPLES if free else [])
    lines += [f"« {q} » → {_dump(a)}" for q, a in shown]
    return "\n".join(lines)


def messages(words: str, *, hints: dict | None = None, lang: str = "fr", free: bool = False,
             project: bool = False) -> list[dict]:
    lg = "en" if lang == "en" else "fr"
    sep = ": " if lg == "en" else " : "
    turn = [("Hints" if lg == "en" else "Indices") + sep + _dump(hints if hints is not None else hint(words)),
            "Message" + sep + " ".join(str(words or "").split())[:MAX_MESSAGE_CHARS]]  # fmt: skip
    return [{"role": "system", "content": catalogue_text(lg, free, project)},
            {"role": "user", "content": "\n".join(turn)}]


def build_prompt(tok, words: str, *, hints=None, lang: str = "fr", structured: str = "", free: bool = False,
                 project: bool = False) -> str:
    from birds.render import prompt as render_prompt

    p = render_prompt(tok, messages(words, hints=hints, lang=lang, free=free, project=project), [], False)
    return p if structured else p + PREFIX


@dataclass
class Picked:
    template: str = NONE
    patterns: list[str] = field(default_factory=list)
    apis: list[str] = field(default_factory=list)
    images: bool = False  # free-licence photos searched before writing (canvas_web.plan_code_pictures)
    subject: str = ""  # the real subject researched before writing (agent._ground)
    scope: str = ""  # page | project (asked of a model that works in a loop only); "" = not asked or no answer
    source: str = "hint"  # model | hint (rules: no call) | fallback (the call failed or was unusable)
    meta: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        out = {"template": self.template, "patterns": list(self.patterns), "apis": list(self.apis),
               "images": bool(self.images), "subject": self.subject, "source": self.source}  # fmt: skip
        if self.scope:  # never on the small model's path (not asked): its kit stays as it was
            out["scope"] = self.scope
        return out


def decide(llm, tok, words: str, *, lang: str = "fr", mode: str = "hybrid", structured: str = "",
           budget: float = BUDGET_S, cache_salt: str | None = None, free: bool = False,
           project: bool = False) -> Picked:  # fmt: skip
    """One picker call. Never raises: any failure gives the rules' choice with ``source == "fallback"``. ``free``:
    the model may answer « none » for a page entirely its own (_FREE). ``project``: it also says « page » or
    « project » (_PROJECT); a failed call says neither (the page written at once stays the safety net)."""
    base = hint(words)
    if project:  # live 10/12/2026: the first call of this prompt took more than 3 s (cold cache) and fell back
        budget = max(budget, PROJECT_BUDGET_S)
    meta: dict = {"mode": mode, "structured": structured or "prompt", "hint": base}
    if mode == "rules" or llm is None:
        return Picked(**base, source="hint", meta=meta)
    from birds.harness.router import parse_raw, structured_extra

    prompt = build_prompt(tok, words, hints=base, lang=lang, structured=structured, free=free, project=project)
    extra = {"temperature": 0, **structured_extra(structured, schema(project))}
    if cache_salt:
        extra["cache_salt"] = cache_salt
    t0 = time.monotonic()
    try:
        out = llm.generate(prompt, MAX_TOKENS + (10 if project else 0), STOP, deadline=t0 + budget, extra=extra)
    except Exception as e:  # noqa: BLE001 - an endpoint error or a client bug: the rules then
        meta.update({"fallback": getattr(e, "kind", type(e).__name__), "seconds": round(time.monotonic() - t0, 3)})
        return Picked(**base, source="fallback", meta=meta)
    meta["seconds"] = round(time.monotonic() - t0, 3)
    meta["usage"] = {k: out.get(k) for k in ("prompt_tokens", "completion_tokens", "cached_tokens") if k in out}
    try:
        obj = parse_raw(out.get("text") or "", "" if structured else PREFIX)
    except ValueError:
        meta.update({"fallback": "invalid_json"})
        return Picked(**base, source="fallback", meta=meta)
    got, why = check(obj)
    if got is None:
        meta.update({"fallback": why})
        return Picked(**base, source="fallback", meta=meta)
    for k in ("images", "subject"):  # an answer without them (an older prompt): the rules' reading stands in
        if got.get(k) is None:
            got[k] = base[k] if got["template"] != NONE else type(base[k])()
    from birds.canvas import codemedia

    # « sans images », « sans les photos », « pas d'images »: the person's words always win over a guess
    if _NO_PICTURES.search(fold(words)) or codemedia.refused(words):
        got["images"] = False
    return Picked(**got, source="model", meta=meta)


_NO_PICTURES = re.compile(r"\b(?:sans|without|no|pas\s+d'?|pas\s+de|aucune?)\s*(?:aucune\s+|les\s+|des\s+|the\s+|any\s+)?"
                          r"(?:images?|photos?|pictures?|illustrations?)\b")


def resolve_mode(cfg=None, llm=None, *, deadline: float | None = None) -> tuple[str, str]:
    """(mode, structured kind): the module router's setting (``BIRD_ROUTER``); regex means rules only."""
    from birds.harness import router

    mode, kind = router.resolve_mode(cfg, llm, deadline=deadline)
    return ("rules" if mode == "regex" else mode), kind


# ---------------------------------------------------------------- what the model is shown

_KIT_CLASSES = (".wrap .section .band .grid .grid.two .split .stack .row .card .btn .btn.ghost .btn.soft .icon-btn "
                ".badge .site-head .bar .brand .nav .menu-btn .hero .hero-grid .eyebrow .lead .actions .kpis .kpi "
                "(.label .value .delta .up .down) .facts .art (--tone) .field .input .err .hint .check .switch .status "
                ".table .scroll .num .chart (.bar .line .area .dot .grid-line) .tabs .modal .acc .timeline .note "
                ".toast .source .site-foot .muted .small .center .sr-only")  # fmt: skip
_KIT = {
    "fr": "[Kit de Bird] kit.css est fourni et relié par Bird (ne l'écris pas, garde <link rel=\"stylesheet\" "
          "href=\"kit.css\"> avant style.css) : thème clair / sombre automatique, variables --bg --surface --card "
          "--ink --muted --line --accent --accent-ink --accent-soft --ok --bad, et les classes " + _KIT_CLASSES +
          ". Le kit ne fournit aucune fonction JavaScript. Distingue les noms des éléments et des fonctions. "
          "Dans style.css, seulement ce qui distingue la page, avec ces variables (ne les redéclare pas ; jamais "
          "de couleur de fond ou de texte en dur : le mode sombre doit suivre).",
    "en": "[Bird's kit] kit.css is provided and linked by Bird (do not write it, keep <link rel=\"stylesheet\" "
          "href=\"kit.css\"> before style.css): automatic light / dark theme, variables --bg --surface --card --ink "
          "--muted --line --accent --accent-ink --accent-soft --ok --bad, and the classes " + _KIT_CLASSES +
          ". The kit supplies no JavaScript functions. Use distinct names for elements and functions. "
          "In style.css, only what sets the page apart, with these variables (do not redeclare them; never a "
          "hard-coded background or text colour: dark mode must follow).",
}  # fmt: skip
_RULES = {
    "fr": "Règles : remplace tous les textes d'exemple par le vrai contenu de la demande (les « Faits établis » "
          "fournis quand ils sont là, cités par leur numéro, sinon des faits sûrs ; « à compléter » pour un chiffre "
          "qu'aucune source ne donne) ; images : si [Images trouvées par Bird] est là, utilise exactement ces fichiers "
          "(la première en image du haut à la place de .art, les autres en galerie), sinon illustre avec .art (emoji "
          "ou SVG dessiné) ; jamais d'adresse d'image ni de police en ligne (http…) : l'aperçu n'a pas de réseau ; une "
          "API se lit avec fetch dans try/catch, avec ses données d'exemple embarquées et la note « Aperçu hors "
          "ligne : données d'exemple » quand elle échoue ; cite la source et la licence des données en pied de page.",
    "en": "Rules: replace every sample text with the request's real content (the \"Established facts\" given when "
          "they are there, cited by number, otherwise sure facts; \"to be completed\" for a figure no source gives); "
          "pictures: when [Pictures found by Bird] is there, use exactly these files (the first one as the top picture "
          "instead of .art, the others in a gallery), otherwise illustrate with .art (an emoji or a drawn SVG); never "
          "an online picture or font address (http…): the preview has no network; read an API with fetch in "
          "try/catch, with its sample data embedded and the note \"Offline preview: sample data\" when it fails; "
          "credit the data's source and licence in the footer.",
}  # fmt: skip


# a page entirely the model's own (``free``: codekit « none » for a model with Autonomy.free_code): no kit.css, no
# template; what the preview gives it, the bar its own design meets, the facts of the preview frame, and the same
# rules on facts and data as the kit's. Code review 10/12/2026 (docs/CANVAS.md § 20): with only « ton propre design »
# and no brief, Bird 35B wrote Arial pages with no dark theme (2/15), contrast 2.1-3.9, prompt() as the kanban's
# input, ``ctx.fillStyle = var(--primary)``, a 100 ms tick counted as seconds and « © 2023 »: each a fact it was
# never given. These are facts and a bar for the model, never rules the harness enforces: the model writes the page.
_FREE_KIT = {
    "fr": "[Création libre] Tu écris la page entière à ta façon : ta structure, ton propre système de design (aucune "
          "feuille de style imposée), canvas 2D, WebGL ou WebGL2, SVG, animations requestAnimationFrame. Sauf exemple "
          "court ou fichier unique demandé, sépare structure, styles et interactions. Bibliothèques "
          "fournies hors ligne par Bird : three.js 0.187 (import * as THREE from \"three\" ; extensions "
          "« three/addons/… » : OrbitControls, PointerLockControls, EffectComposer, UnrealBloomPass, ImprovedNoise, "
          "SimplexNoise, RoundedBoxGeometry, Sky, GPUComputationRenderer, Line2…) et lil-gui (import GUI from "
          "\"lil-gui\") ; aucune autre bibliothèque en ligne. Écris le programme en entier, jouable ou utilisable tout "
          "de suite : commandes clavier, souris et tactile, réglages visibles, redimensionnement, 360 px comme grand "
          "écran. Dans ta réflexion, liste d'abord chaque fonction demandée, l'état, les événements et la mise en page "
          "de 360 px au grand écran ; le code final s'écrit dans la réponse.",
    "en": "[Free creation] You write the whole page your own way: your structure, your own design system (no style "
          "sheet imposed), 2D canvas, WebGL or WebGL2, SVG, requestAnimationFrame animations. Separate structure, "
          "styles and interactions except for short examples or single-file requests. Libraries Bird serves offline: "
          "three.js 0.187 (import * as THREE from \"three\"; addons \"three/addons/…\": OrbitControls, "
          "PointerLockControls, EffectComposer, UnrealBloomPass, ImprovedNoise, SimplexNoise, RoundedBoxGeometry, Sky, "
          "GPUComputationRenderer, Line2…) and lil-gui (import GUI from \"lil-gui\"); no other online library. Write "
          "the whole program, playable or usable at once: keyboard, mouse and touch controls, visible settings, "
          "resizing, 360 px as well as a large screen. In your reasoning, first list every feature asked for, the "
          "state, the events and the layout from 360 px to a large screen; the final code goes in the answer.",
}  # fmt: skip
_FREE_LEAN = {
    "fr": "[Création libre] Tu écris la page entière à ta façon (structure, design, technique). Extensions three.js "
          "fournies : OrbitControls, PointerLockControls, EffectComposer, UnrealBloomPass, ImprovedNoise, "
          "SimplexNoise, RoundedBoxGeometry, Sky, GPUComputationRenderer, Line2… ; lil-gui : import GUI from "
          "\"lil-gui\". Écris le programme en entier, jouable ou utilisable tout de suite.",
    "en": "[Free creation] You write the whole page your own way (structure, design, technique). three.js addons "
          "served: OrbitControls, PointerLockControls, EffectComposer, UnrealBloomPass, ImprovedNoise, SimplexNoise, "
          "RoundedBoxGeometry, Sky, GPUComputationRenderer, Line2…; lil-gui: import GUI from \"lil-gui\". Write the "
          "whole program, playable or usable at once.",
}  # fmt: skip
_FREE_DESIGN = {
    "fr": "[Qualité attendue] Une page ou une application (pas un jeu plein écran ni une scène 3D) a le niveau d'un "
          "produit fini : un système de design déclaré une fois en variables CSS dans :root (fond, surface, texte, "
          "texte secondaire, accent, bordure) et redéfini dans @media (prefers-color-scheme: dark), pour un thème "
          "clair et un thème sombre ; contraste AA (4,5:1) pour tout texte et tout bouton, dans les deux thèmes ; "
          "typographie locale adaptée au sujet (Georgia ou serif, system-ui, ui-monospace) et une échelle de tailles "
          "fluide (clamp) ; espacements réguliers ; varie la composition selon le sujet (ouverture de magazine, "
          "index, récit illustré…) avec une action claire. Sur plusieurs pages, relie le CSS partagé par chemin "
          "relatif, conserve la navigation au clavier et marque le lien actif avec aria-current=\"page\". "
          "Une application s'ouvre sur un état utile (des éléments de départ "
          "vraisemblables, jamais un écran vide) ; un tableau a son thead, des lignes alternées, les nombres alignés "
          "à droite, et défile horizontalement à 360 px ; focus visible ; un graphique est dessiné dans son "
          "conteneur, à sa largeur.",
    "en": "[Expected quality] A page or an app (not a full-screen game or a 3D scene) is at the level of a finished "
          "product: a design system declared once as CSS variables in :root (background, surface, text, secondary "
          "text, accent, border) and redefined in @media (prefers-color-scheme: dark), for a light and a dark theme; "
          "AA contrast (4.5:1) for every text and every button, in both themes; local type chosen for the subject "
          "(Georgia or serif, system-ui, ui-monospace) and a fluid type scale (clamp); regular spacing "
          "and a layout suited to the subject (magazine opening, index, visual story…) with one clear action. "
          "On multi-page sites, link shared CSS with relative paths, keep navigation keyboard-accessible "
          "and mark the active link with aria-current=\"page\". An app opens on a "
          "useful state (plausible starting items, never an empty screen); a table has its thead, striped rows, "
          "numbers aligned right, and scrolls horizontally at 360 px; visible focus; a chart is drawn inside its "
          "container, at its width.",
}  # fmt: skip
# facts of the preview frame (canvas_web.FRAME_HTML, FRAME_CSP), not style rules
_FRAME_FACTS = {
    "fr": "[Aperçu de Bird] Ce que fait le cadre d'aperçu : alert() et confirm() ne bloquent pas (un bandeau ; "
          "confirm répond toujours oui) et prompt() ne demande rien (il rend sa valeur par défaut) : toute saisie "
          "passe par des champs, un formulaire ou un <dialog> dans la page ; var(--x) n'existe qu'en CSS : en "
          "JavaScript, une couleur se lit avec getComputedStyle(document.documentElement).getPropertyValue('--x') ; "
          "le temps se mesure avec performance.now() ou Date (un chrono de 30 s compte de vraies secondes, quelle que "
          "soit la fréquence d'affichage) ; l'année en cours vient de new Date().getFullYear(), jamais écrite en "
          "dur ; un canvas prend la taille de son conteneur × devicePixelRatio et se redessine au redimensionnement ; "
          "les pointer events couvrent souris et tactile, et un glisser-déposer a aussi une voie au clavier ou par "
          "boutons ; une expression saisie s'analyse dans le code (jamais eval ni new Function : une saisie invalide "
          "affiche un message, jamais une erreur) ; un jeu ou une application redémarre sans recharger la page.",
    "en": "[Bird's preview] What the preview frame does: alert() and confirm() do not block (a banner; confirm always "
          "answers yes) and prompt() asks nothing (it returns its default value): every input goes through fields, a "
          "form or a <dialog> in the page; var(--x) only exists in CSS: in JavaScript, read a colour with "
          "getComputedStyle(document.documentElement).getPropertyValue('--x'); time is measured with performance.now() "
          "or Date (a 30 s timer counts real seconds, whatever the frame rate); the current year comes from new "
          "Date().getFullYear(), never written as a literal; a canvas takes its container's size × devicePixelRatio "
          "and redraws on resize; pointer events cover mouse and touch, and a drag and drop also has a keyboard or "
          "button path; a typed expression is parsed in the code (never eval or new Function: an invalid input shows "
          "a message, never an error); a game or an app restarts without reloading the page.",
}  # fmt: skip
# the reference's lines written for kit.css (« le kit le garantit », « var(--ink) ») say what a free page does itself
FREE_REF = {
    "html": {"fr": REF["html"]["text"],
             "en": '<html lang="en">, <meta name="viewport">, a single <h1> then <h2>/<h3> in order; header, nav, '
                   "main, section (with a heading), article, footer; <button type=\"button\"> for an action, <a href> "
                   "to go elsewhere; <label for> for every field; <table> with <thead>/<th> for data; <time "
                   "datetime>."},
    "js": {"fr": REF["js"]["text"],
           "en": "Scripts at the end of body; document.getElementById / querySelector then addEventListener (never "
                 "onclick in the HTML, never eval); textContent for the user's text; Intl.NumberFormat and "
                 "toLocaleDateString in the page's language; fetch in try/catch with sample data; localStorage exists "
                 "in the preview (in memory)."},
    "css": {"fr": "Mise en page : grid (repeat(auto-fit, minmax(min(240px, 100%), 1fr))) et flex avec gap ; tailles "
                  "fluides clamp() ; width: min(1100px, 100% - 32px) ; @media (max-width: 760px) pour empiler ; tes "
                  "propres variables de couleur dans :root, redéfinies dans @media (prefers-color-scheme: dark) ; "
                  "aucune largeur fixe > 360 px sur mobile.",
            "en": "Layout: grid (repeat(auto-fit, minmax(min(240px, 100%), 1fr))) and flex with gap; fluid sizes "
                  "clamp(); width: min(1100px, 100% - 32px); @media (max-width: 760px) to stack; your own colour "
                  "variables in :root, redefined in @media (prefers-color-scheme: dark); no fixed width > 360 px on "
                  "mobile."},
    "a11y": {"fr": "Contraste 4,5:1 vérifié sur tes propres couleurs, dans les deux thèmes ; focus visible ; tout se "
                   "fait au clavier ; aria-label sur un bouton icône ; role=\"img\" + aria-label sur une "
                   "illustration ; aria-live=\"polite\" pour un résultat qui change ; aria-expanded sur un menu ; "
                   "aria-invalid + message sous un champ en erreur ; prefers-reduced-motion respecté.",
             "en": "4.5:1 contrast checked on your own colours, in both themes; visible focus; everything works from "
                   "the keyboard; aria-label on an icon button; role=\"img\" + aria-label on an illustration; "
                   "aria-live=\"polite\" for a result that changes; aria-expanded on a menu; aria-invalid + a "
                   "message under a field in error; prefers-reduced-motion respected."},
}  # fmt: skip
# one rule for data, the kit's (_RULES): a catalogue API is read in try/catch with its sample embedded and labelled,
# never data invented as real (live 10/12/2026: « jamais … API » next to the API's own entry gave a bare fetch, then,
# on « Corriger », a Math.random forecast shown as Paris's)
_FREE_RULES = {
    "fr": "Règles : de vrais contenus (jamais de texte d'exemple) ; jamais d'adresse en ligne pour une image, une "
          "police ou un script : l'aperçu n'a pas de réseau, dessine les images et les sons (SVG, canvas, Web "
          "Audio) ; n'invente jamais de donnée présentée comme réelle (pas de Math.random pour une météo, un taux ou "
          "un prix) ; une API se lit avec fetch dans try/catch, avec sa réponse d'exemple embarquée et la note "
          "visible « Aperçu hors ligne : données d'exemple » quand l'appel échoue (c'est toujours le cas dans "
          "l'aperçu) ; une donnée réelle citée avec sa source et sa licence en pied de page.",
    "en": "Rules: real content (never sample text); never an online address for a picture, a font or a script: the "
          "preview has no network, draw the pictures and sounds (SVG, canvas, Web Audio); never invent data shown as "
          "real (no Math.random for a forecast, a rate or a price); read an API with fetch in try/catch, with its "
          "sample response embedded and the visible note \"Offline preview: sample data\" when the call fails (it "
          "always does in the preview); a real figure credited with its source and licence in the footer.",
}  # fmt: skip


def context(picked: Picked | dict | None, lang: str = "fr", *, words: str = "") -> str:
    """The kit's part of the creation turn's message: the kit, the template's files to adapt, the chosen patterns'
    snippets, the APIs' entries, the reference, the rules. Empty for a choice with nothing web in it (a script).
    A page by a model that codes freely (``is_free``, or ``open``: a template it chose itself) gets the free brief in
    place of the kit: the bar its own design meets, the preview's facts, the reference and rules in its words."""
    if picked is None:
        return ""
    c = picked.as_dict() if isinstance(picked, Picked) else dict(picked)
    lg = "en" if lang == "en" else "fr"
    # a template the free-coding model chose itself (``open``) is offered, never imposed: the brief stays the free
    # one, without the kit's wording (code review 10/12/2026); whether a template helps the 35B is left to measure
    # (an eval arm, docs/CANVAS.md § 24)
    free = is_free(c) or bool(c.get("open"))
    # the « lean » arm of the 35B's code turns (birds/harness/codearms.py): the code environment is already in its
    # system message (models.CODE_ENV), so a short free brief and no [Référence] block; the design bar and the
    # preview's facts stay
    lean = free and bool(c.get("lean"))
    parts = [_FREE_LEAN[lg] if lean else _FREE_KIT[lg], _FREE_DESIGN[lg], _FRAME_FACTS[lg]] if free else [_KIT[lg]]
    from . import directions

    reference = free and directions.preserve(words)
    examples = [n for n in c.get("patterns") or [] if n in WEB_PATTERNS]
    if words and not reference and "editorial" not in examples:
        if idea := directions.suggest(words, lg, short=bool(examples)):
            parts.append(idea)
    t = None if reference else c.get("template")
    if t in BY_NAME:
        if free:
            head = (f"[Modèle « {t} »] Exemple proposé, jamais imposé : reprends-en ce qui sert à la demande "
                    "(structure, script) ; ton propre design passe avant :" if lg == "fr"
                    else f"[Template \"{t}\"] An example offered, never imposed: take what serves the request "
                         "(structure, script); your own design comes first:")  # fmt: skip
        else:
            head = (f"[Modèle « {t} »] Point de départ à adapter (structure, classes, script) :" if lg == "fr"
                    else f"[Template \"{t}\"] Starting point to adapt (structure, classes, script):")  # fmt: skip
        files = "\n".join(f"```{f['lang']} {f['name']}\n{f['text'].rstrip()}\n```" for f in template_files(t))
        parts.append(head + "\n" + files)
    for n in ([] if reference else c.get("patterns") or [])[:MAX_PATTERNS]:
        p = PATTERNS.get(n)
        if p:
            label = "Composant"
            if n in WEB_PATTERNS:
                label = "Optional example" if lg == "en" else "Exemple facultatif"
            parts.append(f"[{label} {n}] {p[lg]} :\n```html\n{snippet(p, lg)}\n```")
    parts += [_api_entry(n, lg) for n in (c.get("apis") or [])[:MAX_APIS] if n in APIS]
    if free and not lean:
        sep = " : " if lg == "fr" else ": "
        parts.append(("[Référence] " if lg == "fr" else "[Reference] ")
                     + " ".join(f"{r[lg].capitalize()}{sep}{FREE_REF[k][lg]}" for k, r in REF.items()))  # fmt: skip
    elif not free:
        parts.append("[Référence] " + " ".join(f"{r[lg].capitalize()} : {r['text']}" for r in REF.values()))
    parts.append(_FREE_RULES[lg] if free else _RULES[lg])
    return "\n\n".join(parts)


def free_page(kit: dict | None) -> bool:
    """A page a model wrote freely (``kit.free`` / ``kit.open``: Bird 35B's pages), never the small model's."""
    k = kit or {}
    return bool(k.get("free") or k.get("open"))


def api_context(kit: dict | None, lang: str = "fr") -> str:
    """The data part of an edit of a page a model wrote freely (turn.turn_message, a code patch): the entry of each
    API the model chose for it (``kit.apis``, at most MAX_APIS), then the rule on data. '' for the small model's pages
    and for a page built on no API: its prompt unchanged. An edit or a « Corriger avec Bird » keeps the real sample
    and the note to show, never a guess (live 10/12/2026: the fix of a blocked fetch invented a forecast with
    Math.random). Only the model's own choice is read, never a scan of the page's code."""
    if not free_page(kit):
        return ""
    lg = "en" if lang == "en" else "fr"
    names = [n for n in (kit or {}).get("apis") or [] if n in APIS][:MAX_APIS]
    if not names:
        return ""
    return "\n\n".join([_api_entry(n, lg) for n in names] + [_FREE_RULES[lg]])


_SITE_EDIT = {
    "fr": "Pour une retouche de site, pars de la dernière version et conserve les modifications manuelles. "
          "Suis le CSS réellement chargé sur chaque page visée, jusqu’aux règles qui gagnent en clair et en sombre. "
          "Une variable inutilisée ne prouve rien. Traite aussi les photos et légendes demandées. Vérifie les chemins "
          "relatifs, les textes alternatifs, la navigation et le rendu à 360 et 1280 px. Signale les points non vérifiés.",
    "en": "For a site edit, start from the latest revision and preserve manual changes. Follow the CSS actually loaded "
          "on each requested page through the winning light and dark rules. An unused variable proves nothing. "
          "Include requested photos and captions. Check relative paths, alt text, navigation and layout at 360 and "
          "1280 px. Say what remains unverified.",
}


def edit_context(kit: dict | None, lang: str = "fr") -> str:
    """What an edit of a page (a code patch, « Corriger avec Bird ») is shown besides its files: the preview's facts
    for a page a model wrote freely (``free_page``: Bird 35B), and the data part (``api_context``). '' for the small
    model's kit pages: its prompt unchanged."""
    if not free_page(kit):
        return ""
    lg = "en" if lang == "en" else "fr"
    data = api_context(kit, lg)
    return "\n\n".join([_FRAME_FACTS[lg], _SITE_EDIT[lg]] + ([data] if data else []))


def _api_entry(n: str, lg: str) -> str:
    a = APIS[n]
    w = ("appel", "lire", "réponse d'exemple (à embarquer)") if lg == "fr" else ("call", "read", "sample response (to embed)")
    return (f"[API {n}] {a[lg]} · licence : {a['licence']} · {w[0]} : {a['call']} · {w[1]} : {a['read']} · "
            f"{w[2]} : {a['sample']}")  # fmt: skip


def is_free(picked: Picked | dict | None) -> bool:
    """A page entirely the model's own: « none » chosen by a model allowed free creation (no kit.css added)."""
    c = picked.as_dict() if isinstance(picked, Picked) else dict(picked or {})
    return bool(c.get("free")) and c.get("template") not in BY_NAME


def kit_line(picked: Picked | dict | None, lang: str = "fr") -> str:
    """« Base : modèle Tableau de bord du kit Bird · composants : tableau triable · données : Open-Meteo (CC BY 4.0) »:
    what the chat says the page was built from (only names of the catalogue)."""
    if picked is None:
        return ""
    c = picked.as_dict() if isinstance(picked, Picked) else dict(picked)
    fr = lang != "en"
    bits = []
    if c.get("template") in BY_NAME and not c.get("free"):
        name = LABELS[c["template"]][0 if fr else 1]
        bits.append(f"modèle « {name} » du kit Bird" if fr else f'Bird kit template "{name}"')
    if c.get("patterns"):
        bits.append(("composants : " if fr else "components: ") + ", ".join(c["patterns"]))
    if c.get("apis"):
        bits.append(("données : " if fr else "data: ") + ", ".join(f"{n} ({LICENCE_SHORT[n]})"
                                                                    for n in c["apis"] if n in APIS))  # fmt: skip
    return (("Base : " if fr else "Built on: ") + " · ".join(bits)) if bits else ""


__all__ = ["APIS", "BY_NAME", "KIT_NAME", "NONE", "PATTERNS", "REF", "TEMPLATES", "Picked", "api_context", "apply_kit", "check", "edit_context", "free_page", "guard_patch", "is_free", "own_design",
           "context", "decide", "has_kit", "hint", "kit_css", "kit_line", "messages", "resolve_mode", "schema",
           "template_files"]  # fmt: skip
