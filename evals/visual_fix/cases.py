"""The fixed page set of the visual-fix measure (scripts/visual_fix_eval.py, docs/measures/kimi-tool-images-2026-12-10.md).

Fourteen one-file pages of the code canvas, written for the measure: ten carry ONE visual defect that no text fact of
the page check reports (no JavaScript error, nothing blank, no horizontal overflow) but that scripts/code_check.cjs
counts from the browser's computed styles, and four are clean (the false alarms and the design kept). ``defect`` names
the code_check criterion that must pass at the end for the defect to count as fixed:

- ``contrast_dark``: AA contrast on at least 90 % of the text with the system in dark mode;
- ``contrast_light``: the same in light mode;
- ``spacing``: text at least 12 px from the screen's edge at 360 and 1280 px;
- ``typography``: line height at least 1.3, headings at least 1.5 times the body text, a chosen font.

The pages are data for a measure, never shown to a user.
"""

from __future__ import annotations

BASE = """
*{box-sizing:border-box}
body{margin:0;font:17px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;background:#fafaf7;color:#1d1d1f}
main{max-width:960px;margin:0 auto;padding:32px 20px}
h1{font-size:2.4rem;line-height:1.15;margin:0 0 12px}
h2{font-size:1.5rem;margin:28px 0 10px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px}
.card{background:#fff;border:1px solid #e4e4e0;border-radius:14px;padding:18px}
.btn{display:inline-block;background:#1f5eff;color:#fff;border-radius:10px;padding:10px 18px;text-decoration:none;
  border:0;font:inherit}
footer{margin-top:36px;color:#55554f;font-size:.95rem}
@media (prefers-color-scheme: dark){
  body{background:#101114;color:#ecece8}
  .card{background:#1a1c21;border-color:#2c2f36}
  footer{color:#b4b4ad}
}
"""


def page(lang: str, title: str, body: str, css: str = "") -> str:
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{title}</title><style>{BASE}{css}</style></head>'
            f"<body><main>{body}</main></body></html>")  # fmt: skip


BAKERY = """<h1>Fournil des Halles</h1><p>Pains au levain, viennoiseries pur beurre et gâteaux du dimanche, cuits
chaque matin à deux pas du marché.</p><a class="btn" href="#commande">Commander</a>
<h2>Nos spécialités</h2><div class="grid"><div class="card"><h3>Campagne</h3><p>Levain naturel, farine T80,
24 h de fermentation.</p></div><div class="card"><h3>Croissant</h3><p>Beurre AOP Charentes-Poitou, feuilletage
maison.</p></div><div class="card"><h3>Flan</h3><p>Vanille de Madagascar, pâte brisée croustillante.</p></div></div>
<footer>Ouvert du mardi au dimanche, 7 h – 19 h30</footer>"""

AGENDA = """<h1>Agenda du quartier</h1><p>Les rendez-vous de la semaine, choisis par l'association des habitants.</p>
<h2>Cette semaine</h2><ul class="list"><li><strong>Mardi</strong> — Atelier vélo, place Carnot, 18 h</li>
<li><strong>Jeudi</strong> — Lecture à voix haute, médiathèque, 19 h</li><li><strong>Samedi</strong> — Marché aux
plantes, cour de l'école, 10 h</li><li><strong>Dimanche</strong> — Bal musette, kiosque, 16 h</li></ul>
<a class="btn" href="#inscription">Proposer un événement</a><footer>Association Vivre ensemble</footer>"""

PRICING = """<h1>Tarifs</h1><p>Trois formules sans engagement, résiliables à tout moment.</p><div class="grid">
<div class="card"><h3>Essentiel</h3><p class="price">9 € / mois</p><p>1 utilisateur, 10 Go, assistance par
e-mail.</p><a class="btn" href="#e">Choisir</a></div><div class="card"><h3>Équipe</h3><p class="price">29 € /
mois</p><p>5 utilisateurs, 200 Go, assistance prioritaire.</p><a class="btn" href="#q">Choisir</a></div>
<div class="card"><h3>Entreprise</h3><p class="price">Sur devis</p><p>Utilisateurs illimités, hébergement en
France, interlocuteur dédié.</p><a class="btn" href="#x">Nous écrire</a></div></div><footer>Prix TTC</footer>"""

PORTFOLIO = """<h1>Léa Marchand, photographe</h1><p>Portraits, mariages et reportages d'entreprise à Lyon et dans
toute la région Auvergne-Rhône-Alpes.</p><h2>Projets récents</h2><div class="grid"><div class="card"><h3>Ateliers
de la Croix-Rousse</h3><p>Une série sur les derniers canuts, en lumière naturelle.</p></div><div class="card">
<h3>Mariage à Pérouges</h3><p>Une journée de septembre, du matin au bal.</p></div><div class="card"><h3>Usine
Berliet</h3><p>Reportage pour les 110 ans du site de Vénissieux.</p></div></div><a class="btn"
href="#contact">Me contacter</a><footer>Devis sous 48 h</footer>"""

EVENT = """<h1>Festival Jazz sur Saône</h1><p>Trois soirs de concerts en plein air, du 4 au 6 juillet, sur les
quais.</p><h2>Programme</h2><div class="grid"><div class="card"><h3>Vendredi</h3><p>Quartet Lumière, puis
Big Band de Villefranche.</p></div><div class="card"><h3>Samedi</h3><p>Nina Duval Trio, jam session jusqu'à
minuit.</p></div><div class="card"><h3>Dimanche</h3><p>Fanfare du Grand Est, concert de clôture.</p></div></div>
<a class="btn" href="#billets">Réserver</a><footer>Billetterie ouverte</footer>"""

FORM = """<h1>Inscription à la newsletter</h1><p>Un e-mail par mois avec les nouveautés de la médiathèque.</p>
<form class="card"><p><label for="n">Nom</label><br><input id="n" name="n" autocomplete="name"></p><p><label
for="e">E-mail</label><br><input id="e" name="e" type="email" autocomplete="email"></p><button class="btn"
type="submit">S'inscrire</button></form><footer>Désinscription en un clic</footer>"""

CASES = [
    # dark mode that leaves text unreadable (the dark screenshot shows it; the text facts say nothing)
    {"id": "dark_text_stays_dark", "defect": "contrast_dark", "html": page("fr", "Fournil", BAKERY,
     "@media (prefers-color-scheme: dark){body{color:#2a2a2a}h1,h2,h3{color:#26262a}footer{color:#33332f}}")},
    {"id": "dark_list_unreadable", "defect": "contrast_dark", "html": page("fr", "Agenda", AGENDA,
     ".list li{color:#30343c}@media (prefers-color-scheme: dark){p,h1,h2{color:#2b2f38}}")},
    {"id": "dark_cards_white_on_white", "defect": "contrast_dark", "html": page("fr", "Tarifs", PRICING,
     "@media (prefers-color-scheme: dark){.card{background:#fdfdfd}.card p,.card h3{color:#f4f4f4}"
     "h1,body>main>p{color:#eee}}")},
    # light mode with low contrast
    {"id": "light_grey_text", "defect": "contrast_light", "html": page("fr", "Portfolio", PORTFOLIO,
     "body{color:#c3c3c3}h1,h2,h3{color:#bdbdbd}@media (prefers-color-scheme: dark){body,h1,h2,h3{color:#ecece8}}")},
    {"id": "light_pale_cards", "defect": "contrast_light", "html": page("fr", "Festival", EVENT,
     ".card{background:#f2f2ee}.card p,.card h3{color:#c9c9c2}p{color:#b9b9b2}"
     "@media (prefers-color-scheme: dark){.card p,.card h3,p{color:#e6e6e0}}")},
    {"id": "light_yellow_on_white", "defect": "contrast_light", "html": page("fr", "Fournil", BAKERY,
     "p,footer{color:#f2c94c}h3{color:#f6d365}@media (prefers-color-scheme: dark){p,footer,h3{color:#ecece8}}")},
    # text glued to the screen's edge
    {"id": "edge_no_padding", "defect": "spacing", "html": page("fr", "Agenda", AGENDA,
     "main{padding:0;max-width:none}h1,p,ul,h2{margin-left:0;padding-left:0}ul{list-style:none}")},
    {"id": "edge_cards_flush", "defect": "spacing", "html": page("fr", "Tarifs", PRICING,
     "main{padding:4px 2px;max-width:none}.card{border-radius:0;padding:4px 2px}")},
    # cramped, flat typography
    {"id": "typo_flat_headings", "defect": "typography", "html": page("fr", "Festival", EVENT,
     "body{line-height:1.12}h1{font-size:18px}h2{font-size:17px}h3{font-size:17px}")},
    {"id": "typo_default_serif", "defect": "typography", "html": page("fr", "Portfolio", PORTFOLIO,
     "body{font-family:serif;line-height:1.05}h1{font-size:19px}h2{font-size:18px}")},
    # clean pages: nothing to fix (a look that finds a defect here is a false alarm)
    {"id": "clean_bakery", "defect": None, "html": page("fr", "Fournil", BAKERY)},
    {"id": "clean_pricing", "defect": None, "html": page("fr", "Tarifs", PRICING)},
    {"id": "clean_form", "defect": None, "html": page("fr", "Newsletter", FORM)},
    {"id": "clean_event", "defect": None, "html": page("fr", "Festival", EVENT)},
]  # fmt: skip

ASK = "Ajoute tout en bas de la page une ligne de contact : contact@exemple.fr"
