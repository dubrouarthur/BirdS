"""The demo's scripted content for the home screen's public-subject examples (quick-actions, 02/12/2026): the Eiffel
Tower deck, the French Revolution report, the Loire castles mini-site, in French and in English.

The demo has no model and no network: without this, those examples got the generic business-pilot deck and memo
(review 02/12/2026). The content keeps to well-known, stable facts (dates, names, heights) and says on its cover and
in its footnote that it is a scripted demo example; with the real model, Bird reads Wikipedia first and cites it
(research before writing). Pictures stay the drawn illustrations of birds.canvas.images, labelled as such.
"""

from __future__ import annotations

import re
import unicodedata


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c)).replace("’", "'")).strip()


NOTE = {
    "fr": "Exemple de démonstration (contenu scripté) : avec le vrai modèle, Bird lit Wikipédia et cite ses sources.",
    "en": "Demo example (scripted content): with the real model, Bird reads Wikipedia and cites its sources.",
}

DECKS = {
    ("tour eiffel", "eiffel tower"): {
        "fr": """---
title: La tour Eiffel
subtitle: {note}
image: tour Eiffel
---
# Sommaire
- Une tour pour l'Exposition de 1889
- Les chiffres clés
- Une construction éclair
- De la polémique au symbole
# Une tour pour l'Exposition de 1889
- Construite par l'entreprise de Gustave Eiffel pour l'Exposition universelle de 1889
- L'exposition marque le centenaire de la Révolution française
- Sur le Champ-de-Mars, dans le 7e arrondissement de Paris
::: image query="tour Eiffel"
:::
# Les chiffres clés
::: kpi
330 m | de hauteur aujourd'hui
18 000 | pièces métalliques
2,5 millions | de rivets
:::
# Une construction éclair
::: timeline
1887 : début du chantier
31 mars 1889 : inauguration
1930 : dépassée en hauteur par le Chrysler Building
:::
# De la polémique au symbole
::: compare
En 1887 | Aujourd'hui
Des artistes protestent contre la tour | Le symbole de Paris dans le monde
Prévue pour vingt ans seulement | Sauvée par ses antennes de radio
:::
# À retenir
- Une prouesse d'ingénieurs : Maurice Koechlin et Émile Nouguier, avec l'architecte Stephen Sauvestre
- Repeinte environ tous les sept ans
- Plus haut monument du monde jusqu'en 1930
""",
        "en": """---
title: The Eiffel Tower
subtitle: {note}
image: Eiffel Tower
---
# Agenda
- A tower for the 1889 World's Fair
- Key figures
- A record-fast build
- From controversy to icon
# A tower for the 1889 World's Fair
- Built by Gustave Eiffel's company for the 1889 Exposition Universelle
- The fair marked the centenary of the French Revolution
- On the Champ-de-Mars, in Paris's 7th arrondissement
::: image query="Eiffel Tower"
:::
# Key figures
::: kpi
330 m | tall today
18,000 | metal parts
2.5 million | rivets
:::
# A record-fast build
::: timeline
1887 : construction starts
31 March 1889 : inauguration
1930 : overtaken in height by the Chrysler Building
:::
# From controversy to icon
::: compare
In 1887 | Today
Artists protest against the tower | The symbol of Paris worldwide
Meant to stand for twenty years | Saved by its radio antennas
:::
# Key takeaways
- An engineering feat: Maurice Koechlin and Émile Nouguier, with the architect Stephen Sauvestre
- Repainted about every seven years
- The world's tallest structure until 1930
""",
    },
}

DOCS = {
    ("revolution francaise", "french revolution"): {
        "fr": """---
title: La Révolution française
subtitle: {note}
template: rapport
---
# Synthèse
De 1789 à 1799, la Révolution française met fin à la monarchie absolue et aux privilèges, proclame les droits de \
l'homme et fonde la République[^1].
::: cle
Dix ans qui ont changé la France : de la prise de la Bastille au coup d'État de Bonaparte.
:::
# Les grandes dates
| Date | Événement |
|---|---|
| 5 mai 1789 | Ouverture des États généraux à Versailles |
| 14 juillet 1789 | Prise de la Bastille |
| 26 août 1789 | Déclaration des droits de l'homme et du citoyen |
| 21 septembre 1792 | Abolition de la royauté |
| 21 janvier 1793 | Exécution de Louis XVI |
| 9 novembre 1799 | Coup d'État du 18 Brumaire |
# Les étapes
- 1789 : les États généraux deviennent Assemblée nationale ; nuit du 4 août, abolition des privilèges
- 1791 : une monarchie constitutionnelle
- 1792 : la Ire République
- 1793-1794 : la Terreur, jusqu'à la chute de Robespierre (27 juillet 1794)
- 1795-1799 : le Directoire
::: image query="Révolution française" caption="Illustration dessinée par Bird (démo)"
:::
# Ce qui en reste
- La Déclaration des droits de l'homme et du citoyen
- Les départements (1790) et le système métrique
- La devise « Liberté, égalité, fraternité »
# Conclusion
La Révolution ouvre l'histoire de la France contemporaine : ses principes inspirent encore nos institutions.
[^1]: Exemple de démonstration (contenu scripté). Avec le vrai modèle, Bird lit d'abord Wikipédia et cite ses sources.
""",
        "en": """---
title: The French Revolution
subtitle: {note}
template: rapport
---
# Summary
From 1789 to 1799, the French Revolution ended absolute monarchy and privileges, proclaimed the rights of man and \
founded the Republic[^1].
::: cle
Ten years that changed France: from the storming of the Bastille to Bonaparte's coup.
:::
# Key dates
| Date | Event |
|---|---|
| 5 May 1789 | The Estates General open at Versailles |
| 14 July 1789 | Storming of the Bastille |
| 26 August 1789 | Declaration of the Rights of Man and of the Citizen |
| 21 September 1792 | The monarchy is abolished |
| 21 January 1793 | Execution of Louis XVI |
| 9 November 1799 | Coup of 18 Brumaire |
# The stages
- 1789: the Estates General become the National Assembly; on the night of 4 August, privileges are abolished
- 1791: a constitutional monarchy
- 1792: the First Republic
- 1793-1794: the Terror, until Robespierre's fall (27 July 1794)
- 1795-1799: the Directory
::: image query="French Revolution" caption="Illustration drawn by Bird (demo)"
:::
# Legacy
- The Declaration of the Rights of Man and of the Citizen
- The departments (1790) and the metric system
- The motto "Liberty, equality, fraternity"
# Conclusion
The Revolution opens the history of modern France: its principles still shape the country's institutions.
[^1]: Demo example (scripted content). With the real model, Bird reads Wikipedia first and cites its sources.
""",
    },
}

SITES = {
    ("chateaux de la loire", "castles of the loire", "loire valley castles", "loire castles", "chateaux of the loire"): {
        "fr": {
            "title": "Les châteaux de la Loire", "nav": ("Portrait", "Châteaux", "Chiffres", "Questions"),
            "eyebrow": "Val de Loire · patrimoine mondial de l'Unesco",
            "h1": "Les châteaux de la Loire, la Renaissance au fil de l'eau",
            "lead": "Entre Sully-sur-Loire et Chalonnes-sur-Loire, des rois de France y ont vécu et fait bâtir des "
                    "résidences qui comptent parmi les plus belles d'Europe.",
            "cta": ("Découvrir", "Questions"), "art": "Illustration des châteaux de la Loire",
            "caption": "Illustration dessinée dans la page.", "portrait": "Portrait",
            "portrait_p": "Aux XVe et XVIe siècles, la cour de France séjourne souvent dans la vallée de la Loire. "
                          "Les rois y font construire ou embellir des châteaux, de Chambord à Amboise.",
            "facts": (("Région", "Centre-Val de Loire et Pays de la Loire"), ("Unesco", "inscrit en 2000"),
                      ("Fleuve", "la Loire et ses affluents"), ("Époque phare", "la Renaissance")),
            "castles": "Trois châteaux à connaître",
            "cards": (("🏰", "Chambord", "Commencé en 1519 sous François Ier, célèbre pour son escalier à double "
                       "révolution."),
                      ("🌉", "Chenonceau", "Le château qui enjambe le Cher, surnommé « le château des Dames »."),
                      ("🎨", "Amboise", "Léonard de Vinci, invité de François Ier, repose dans sa chapelle "
                       "Saint-Hubert.")),
            "kpis_h": "En chiffres", "kpis": (("Inscription à l'Unesco", "2000"),
                                              ("Vallée classée", "280 km"), ("Début de Chambord", "1519")),
            "faq_h": "Questions fréquentes",
            "faq": (("Pourquoi tant de châteaux sur la Loire ?", "Les rois de France et leur cour y ont résidé aux "
                     "XVe et XVIe siècles : nobles et financiers ont suivi et bâti à leur tour."),
                    ("Quel est le plus grand ?", "Chambord, le plus vaste des châteaux de la Loire.")),
            "foot": "Exemple de démonstration (contenu scripté) : avec le vrai modèle, Bird lit Wikipédia "
                    "(CC BY-SA 4.0) et cite ses sources.",
        },
        "en": {
            "title": "The castles of the Loire Valley", "nav": ("Portrait", "Castles", "Figures", "Questions"),
            "eyebrow": "Loire Valley · Unesco World Heritage",
            "h1": "The castles of the Loire, the Renaissance by the river",
            "lead": "Between Sully-sur-Loire and Chalonnes-sur-Loire, French kings lived and built residences that "
                    "rank among the finest in Europe.",
            "cta": ("Discover", "Questions"), "art": "Illustration of the Loire castles",
            "caption": "Illustration drawn in the page.", "portrait": "Portrait",
            "portrait_p": "In the 15th and 16th centuries the French court often stayed in the Loire Valley. Kings "
                          "built or embellished castles there, from Chambord to Amboise.",
            "facts": (("Region", "Centre-Val de Loire and Pays de la Loire"), ("Unesco", "listed in 2000"),
                      ("River", "the Loire and its tributaries"), ("Golden age", "the Renaissance")),
            "castles": "Three castles to know",
            "cards": (("🏰", "Chambord", "Begun in 1519 under Francis I, famous for its double-helix staircase."),
                      ("🌉", "Chenonceau", "The castle spanning the Cher river, nicknamed \"the Ladies' castle\"."),
                      ("🎨", "Amboise", "Leonardo da Vinci, a guest of Francis I, rests in its Saint-Hubert "
                       "chapel.")),
            "kpis_h": "In figures", "kpis": (("Unesco listing", "2000"), ("Listed valley", "280 km"),
                                             ("Chambord begun", "1519")),
            "faq_h": "Frequently asked questions",
            "faq": (("Why so many castles on the Loire?", "French kings and their court lived there in the 15th "
                     "and 16th centuries: nobles and financiers followed and built their own."),
                    ("Which is the largest?", "Chambord, the largest of the Loire castles.")),
            "foot": "Demo example (scripted content): with the real model, Bird reads Wikipedia (CC BY-SA 4.0) and "
                    "cites its sources.",
        },
    },
}  # fmt: skip


def _find(table: dict, subject: str):
    s = _fold(subject)
    return next((v for keys, v in table.items() if any(k in s for k in keys)), None)


def deck(subject: str, lg: str) -> str:
    """The scripted deck of a home-screen subject, or ''."""
    hit = _find(DECKS, subject)
    return hit[lg].replace("{note}", NOTE[lg]) if hit else ""


def doc(subject: str, lg: str) -> str:
    """The scripted report of a home-screen subject, or ''."""
    hit = _find(DOCS, subject)
    return hit[lg].replace("{note}", NOTE[lg]) if hit else ""


def _e(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def site(subject: str, lg: str) -> str:
    """The minisite template's index.html filled for a home-screen subject (same structure and classes), or ''."""
    hit = _find(SITES, subject)
    if not hit:
        return ""
    c = hit[lg]
    nav = "".join(f'<a href="#{a}">{_e(t)}</a>' for a, t in zip(("portrait", "vie", "chiffres", "faq"), c["nav"], strict=True))
    facts = "\n".join(f"      <dt>{_e(k)}</dt><dd>{_e(v)}</dd>" for k, v in c["facts"])
    cards = "\n".join(f'        <article class="card"><div class="icon" aria-hidden="true">{i}</div><h3>{_e(h)}</h3>'
                      f'<p class="muted">{_e(p)}</p></article>' for i, h, p in c["cards"])  # fmt: skip
    kpis = "\n".join(f'      <div class="card kpi"><p class="label">{_e(k)}</p><p class="value">{_e(v)}</p></div>'
                     for k, v in c["kpis"])  # fmt: skip
    faq = "\n".join(f'      <details class="acc"><summary>{_e(q)}</summary><p>{_e(a)}</p></details>'
                    for q, a in c["faq"])  # fmt: skip
    return f"""<!doctype html>
<html lang="{lg}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(c["title"])}</title>
<link rel="stylesheet" href="kit.css">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="site-head">
  <div class="wrap bar">
    <a class="brand" href="#top"><span aria-hidden="true">🏰</span> {_e(c["title"])}</a>
    <button class="menu-btn" type="button" aria-expanded="false" aria-controls="nav">Menu</button>
    <nav id="nav" class="nav" aria-label="Sections">
      {nav}
    </nav>
  </div>
</header>
<main id="top">
  <section class="hero">
    <div class="wrap hero-grid">
      <div>
        <p class="eyebrow">{_e(c["eyebrow"])}</p>
        <h1>{_e(c["h1"])}</h1>
        <p class="lead">{_e(c["lead"])}</p>
        <div class="actions"><a class="btn" href="#portrait">{_e(c["cta"][0])}</a><a class="btn ghost" href="#faq">{_e(c["cta"][1])}</a></div>
      </div>
      <figure>
        <div class="art" style="--tone:#3b6ea5" role="img" aria-label="{_e(c["art"])}">🏰</div>
        <figcaption>{_e(c["caption"])}</figcaption>
      </figure>
    </div>
  </section>
  <section id="portrait" class="wrap section split">
    <div>
      <h2>{_e(c["portrait"])}</h2>
      <p>{_e(c["portrait_p"])}</p>
    </div>
    <dl class="facts card">
{facts}
    </dl>
  </section>
  <section id="vie" class="band section">
    <div class="wrap">
      <h2>{_e(c["castles"])}</h2>
      <div class="grid">
{cards}
      </div>
    </div>
  </section>
  <section id="chiffres" class="wrap section">
    <h2>{_e(c["kpis_h"])}</h2>
    <div class="kpis">
{kpis}
    </div>
  </section>
  <section id="faq" class="band section">
    <div class="wrap">
      <h2>{_e(c["faq_h"])}</h2>
{faq}
    </div>
  </section>
</main>
<footer class="site-foot"><div class="wrap">{_e(c["foot"])} · © <span id="year"></span></div></footer>
<script src="script.js"></script>
</body>
</html>"""
