"""about_bird: Bird's own public company facts, as a card — the one versioned source the chat answers them from.

Live on askbird.io (02/12/2026), « qui est Arthur Dubrou » got « je n'ai pas de fiche […] pas accès à un moteur de
recherche » : Bird did not know who made it. Every fact below is copied from the press kit (press/fiche-produit-fr.md,
press/fact-sheet-en.md, press/communique-01-*.md) and the press page (site/presse.html, site/en/press.html); no new
figure, never the hardware, the base model or where the model runs. ``tests/test_about.py`` fails if a value drifts
from those texts or trips ``scoring.brand_violation``. Change the press kit first, then this file (bump UPDATED).

Two readers: the ``about_bird`` tool (the model chooses it: « qui t'a créé ? », « c'est quoi Bird Models ? ») and
``lookup_entity``, which serves this card before Wikipedia when the name asked IS one of Bird's own (``match``):
« Arthur Dubrou », « Bird Models », « Bird S 4B », and « Bird AI », an alias people still type (the company is
Bird Models, owner decision of 02/12/2026; « Bird AI Studio » is a product name). Only whole names match: another
Arthur, another founder or another « Bird » never gets this card. Local data, no network: the card is the same online, in Bird local
and in the demo.
"""

from __future__ import annotations

import re
import unicodedata

from birds.harness.guard import ToolError

from . import http

VERSION = 1
UPDATED = "2026-12-02"  # the press kit's date (« Fiche produit · Bird · décembre 2026 »)
SITE = "https://askbird.io"
PAGE = {"fr": "https://askbird.io/a-propos/presse", "en": "https://askbird.io/a-propos/en/press"}
SOURCE_LABEL = {"fr": "Bird Models · dossier de presse", "en": "Bird Models · press kit"}
# first-party text: Bird Models' own words, quoted with their page (no third-party licence)
LICENSE = {"fr": {"label": "texte officiel de Bird Models", "url": PAGE["fr"]},
           "en": {"label": "Bird Models' official text", "url": PAGE["en"]}}  # fmt: skip
PRESS_EMAIL = "dubrou.arthur@gmail.com"

# the « À propos de Bird » paragraph of the press release and of the press page, word for word (the page's last
# sentence, a slogan, is left out: a card states facts)
ABOUT = {
    "fr": "Cofondée par Arthur Dubrou, Bird Models est une équipe française qui conçoit des petits modèles de langage pour "
          "de vrais usages. Son premier modèle, Bird S 4B, est conçu en France, léger, et peut être installé là où ses "
          "utilisateurs le décident, sur des sources d’énergie variées. Siège : Paris.",
    "en": "Co-founded by Arthur Dubrou, Bird Models is a French team building small language models for real work. Its "
          "first model, Bird S 4B, is designed in France, light, and can be installed wherever its users decide, on "
          "varied energy sources. Headquarters: Paris.",
}  # fmt: skip
# (label, value[, link]) — the « Repères » / « Key facts » table of the press kit
FACTS = {
    "fr": (
        ("Entreprise", "Bird Models, cofondée par Arthur Dubrou"),
        ("Siège", "Paris"),
        ("Modèle", "Bird S 4B, 4 milliards de paramètres, français et anglais"),
        ("Taille", "environ 100 fois plus petit qu’un grand modèle"),
        ("Conçu", "en France"),
        ("Installation", "chez vous, dans le centre de votre choix ou sur un ordinateur (Bird local, en bêta), sur "
                         "des sources d’énergie variées"),
        ("Accès", "askbird.io", SITE),
        ("Contact presse", "Arthur Dubrou, cofondateur de Bird Models"),
        ("E-mail presse", PRESS_EMAIL),
    ),
    "en": (
        ("Company", "Bird Models, co-founded by Arthur Dubrou"),
        ("Headquarters", "Paris"),
        ("Model", "Bird S 4B, 4 billion parameters, French and English"),
        ("Size", "about 100 times smaller than a large model"),
        ("Designed", "in France"),
        ("Installation", "on your premises, in the data centre of your choice or on a computer (Bird local, in "
                         "beta), on varied energy sources"),
        ("Access", "askbird.io", SITE),
        ("Press contact", "Arthur Dubrou, co-founder of Bird Models"),
        ("Press email", PRESS_EMAIL),
    ),
}  # fmt: skip
# what the card is about (the tool's « about » argument): its title and one line under it
SUBJECTS = {
    "bird": {"fr": ("Bird", "Assistant d’intelligence artificielle conçu en France par Bird Models"),
             "en": ("Bird", "AI assistant designed in France by Bird Models")},
    "company": {"fr": ("Bird Models", "Équipe française qui conçoit des petits modèles de langage, siège à Paris"),
                "en": ("Bird Models", "French team building small language models, headquartered in Paris")},
    "founder": {"fr": ("Arthur Dubrou", "Cofondateur de Bird Models"),
                "en": ("Arthur Dubrou", "Co-founder of Bird Models")},
    "contact": {"fr": ("Bird Models · contact presse", "Arthur Dubrou, cofondateur de Bird Models"),
                "en": ("Bird Models · press contact", "Arthur Dubrou, co-founder of Bird Models")},
}  # fmt: skip
ABOUTS = tuple(SUBJECTS)

# whole names, folded (case, accents and punctuation aside) → what they are. Never « Bird » alone (a bird, a film,
# a scooter company) and never a first name alone: only the names that can only be Bird's own.
_NAMES = {
    # the whole name only: another Dubrou asked by surname is not Bird's founder (« qui est Dubrou ? » about Bird is
    # the about_bird parser's, with Bird's own words around it)
    "arthur dubrou": "founder",
    "bird ai": "company", "birdai": "company", "l entreprise bird ai": "company", "la societe bird ai": "company",
    "bird models": "company", "bird model": "company", "bird ia": "company",
    "bird s 4b": "bird", "bird s4b": "bird", "bird s": "bird", "bird 4b": "bird", "askbird": "bird",
    "askbird io": "bird", "assistant bird": "bird", "l assistant bird": "bird", "bird l assistant": "bird",
    "bird assistant": "bird", "bird ai assistant": "bird",
}  # fmt: skip


def fold(s: str) -> str:
    t = unicodedata.normalize("NFKD", str(s or "").replace("’", "'")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def match(name: str) -> str:
    """The subject (founder, company, bird) when ``name`` is one of Bird's own names, else ''."""
    return _NAMES.get(fold(name), "")


def near(name: str) -> str:
    """The subject when ``name`` is a near twin of one of Bird's whole person names (« Arthur Dubroux »), else '':
    offered as a suggestion chip, never served as the card (another person may bear that name)."""
    from birds.harness.opendata_route import near_twin

    words = fold(name).split()
    for whole, subject in _NAMES.items():
        mine = whole.split()
        if subject == "founder" and len(mine) == len(words) and whole != fold(name) and \
                all(near_twin(a, b) for a, b in zip(words, mine, strict=True)):  # fmt: skip
            return subject
    return ""


def widget(about: str, lang: str) -> dict:
    """The card: the same « entity » card as Wikipedia's (opendata.js renderEntity), marked first-party."""
    lg = "en" if lang == "en" else "fr"
    title, desc = SUBJECTS.get(about, SUBJECTS["company"])[lg]
    facts = [{"label": f[0], "value": f[1], "date": "", "url": f[2] if len(f) > 2 else "",
              **({"email": True} if f[1] == PRESS_EMAIL else {})} for f in FACTS[lg]]  # fmt: skip
    return {
        "type": "entity", "v": 1, "first_party": True, "about": about if about in SUBJECTS else "company",
        "title": title, "name": title, "description": desc, "extract": ABOUT[lg], "kind": "company",
        "facts": facts, "image": None, "url": PAGE[lg], "qid": "", "wikidata": "",
        "source": {"label": SOURCE_LABEL[lg], "url": PAGE[lg]}, "license": LICENSE[lg], "data_license": None,
        "updated": UPDATED,
    }  # fmt: skip


def result(about: str, lang: str, ctx) -> str:
    """The card in ``ctx.step_info`` and the text the model answers from (2 or 3 sentences, cited)."""
    w = widget(about, lang)
    ctx.step_info = {"widget": w, "label": SOURCE_LABEL["en" if lang == "en" else "fr"], "found": 1, "first_party": 1}
    n = http.cite(ctx, w["url"])
    lines = "; ".join(f"{f['label']} : {f['value']}" for f in w["facts"])
    if lang == "en":
        return (f"Bird Models' official facts (press kit, {UPDATED}) — {w['title']}: {w['description']}. {w['extract']}"
                f"\nKey facts: {lines}.\nThis is about you (Bird) and the company that makes you. A card with these "
                "facts and their source is shown under your answer: answer in 2 or 3 confident sentences from these "
                "facts only, in your own words, without copying everything; add nothing else (no other figure, "
                f"date or name). Source to cite: [{n}].")  # fmt: skip
    return (f"Fiche officielle de Bird Models (dossier de presse, {UPDATED}) — {w['title']} : {w['description']}. "
            f"{w['extract']}\nRepères : {lines}.\nIl s'agit de toi (Bird) et de l'entreprise qui te conçoit. Une "
            "fiche avec ces faits et leur source est affichée sous ta réponse : réponds en 2 ou 3 phrases, avec "
            "assurance, à partir de ces éléments seulement, sans tout recopier ; n'ajoute rien d'autre (aucun autre "
            f"chiffre, date ou nom). Source à citer : [{n}].")  # fmt: skip


def about_bird(args: dict, ctx) -> str:
    about = str(args.get("about") or "").strip().lower()
    if about not in SUBJECTS:
        about = match(str(args.get("about") or args.get("name") or "")) or ""
    if not about:
        raise ToolError(f"about must be one of {', '.join(ABOUTS)}")
    return result(about, http.lang_of(ctx), ctx)
