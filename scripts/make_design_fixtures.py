"""Writes the fixed eval sets of the design edits (run once; the JSON files are the reference, kept in git):

- tests/fixtures/design_edit_cases.json: A. routing, ~120 asks (FR/EN) on an open deck, document or page, with the
  outcome the turn must have (applied by code, a question with chips, a patch the model writes, or nothing);
- tests/fixtures/design_intent_gold.json: B. the gold EditIntent of ~80 asks (action, target, component, layout,
  style), the eval phrasings held out of the training mix (scripts/build_tools_mix.py, task « design »).

    .venv/bin/python scripts/make_design_fixtures.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Slides are numbered as the person sees them (birds/canvas/patch.first_no, audit 03/12/2026): the cover is slide
# 1, so « la diapo 3 » is the second block (b2) and the gold targets below follow that numbering.

# ---- A. routing. (words, lang, kind, expect, group); expect: applied | asked | patch | none
# « audit »: the design asks the owner's brief (03/12/2026) lists, before handled only as a free rewrite or not at all
A = [
    ("Change les couleurs : violet #6D28D9 et police Poppins", "fr", "deck", "applied", "audit"),
    ("Mets les couleurs de ma marque", "fr", "deck", "asked", "audit"),
    ("Mets la diapo 4 en deux colonnes", "fr", "deck", "applied", "audit"),
    ("Mets la diapo 3 en deux colonnes", "fr", "deck", "applied", "audit"),  # has a picture: nearest layout + chip
    ("Mets la section Analyse sur deux colonnes", "fr", "doc", "applied", "audit"),
    ("Ajoute une section tarifs", "fr", "code", "patch", "audit"),
    ("Ajoute une jauge du taux de remplissage", "fr", "deck", "applied", "audit"),
    ("Transforme la diapo 4 en frise", "fr", "deck", "applied", "audit"),
    ("rends le tout plus épuré", "fr", "deck", "applied", "audit"),
    ("Utilise la police Montserrat pour les titres", "fr", "doc", "applied", "audit"),
    ("Passe le site en violet #6D28D9", "fr", "code", "applied", "audit"),
    ("violet #6D28D9, mets la diapo 4 en deux colonnes et ajoute une jauge", "fr", "deck", "applied", "audit"),
    ("change le design", "fr", "deck", "asked", "audit"),
    # deck × colour / font / layout / component / restyle
    ("Mets du bleu marine et de l'or", "fr", "deck", "applied", "deck"),
    ("Couleur principale #1E3A8A", "fr", "deck", "applied", "deck"),
    ("Police des titres : Source Serif 4", "fr", "deck", "applied", "deck"),
    ("Mets la police Inter partout", "fr", "deck", "applied", "deck"),
    ("Mets l'image à gauche sur la diapo 3", "fr", "deck", "applied", "deck"),
    ("Transforme la diapo 2 en cartes", "fr", "deck", "applied", "deck"),
    ("Ajoute une section tarifs à la fin", "fr", "deck", "applied", "deck"),
    ("Ajoute une frise chronologique", "fr", "deck", "patch", "deck"),
    ("Rends la présentation plus aérée", "fr", "deck", "applied", "deck"),
    ("Mise en page plus compacte", "fr", "deck", "applied", "deck"),
    ("Applique ma charte : #0B6E4F et #F2C14E", "fr", "deck", "applied", "deck"),
    ("Passe en thème nuit", "fr", "deck", "applied", "deck"),
    ("Mets les couleurs en rouge", "fr", "deck", "applied", "deck"),
    ("Transforme la diapo 4 en tableau", "fr", "deck", "applied", "deck"),
    # doc
    ("Mets la police Source Serif 4", "fr", "doc", "applied", "doc"),
    ("Couleurs de la charte : #7F1D1D", "fr", "doc", "applied", "doc"),
    ("Passe la section 2 en deux colonnes", "fr", "doc", "applied", "doc"),
    ("Mets la section 4 en deux colonnes", "fr", "doc", "asked", "doc"),  # too short: said, with a chip
    ("Ajoute un tableau des tarifs", "fr", "doc", "applied", "doc"),
    ("Rends le document plus aéré", "fr", "doc", "applied", "doc"),
    ("Transforme la section 3 en frise", "fr", "doc", "applied", "doc"),
    ("Mets les titres en Poppins", "fr", "doc", "applied", "doc"),
    ("Change la couleur d'accent en turquoise", "fr", "doc", "applied", "doc"),
    ("Mets les couleurs de notre charte", "fr", "doc", "asked", "doc"),
    # site
    ("Mets les couleurs de la page en vert #2E7D32", "fr", "code", "applied", "site"),
    ("Ajoute une FAQ", "fr", "code", "patch", "site"),
    ("Ajoute une section équipe", "fr", "code", "patch", "site"),
    ("Couleur d'accent #DB2777", "fr", "code", "applied", "site"),
    # ---- English
    ("Change the colours: purple #6D28D9 and Poppins font", "en", "deck", "applied", "audit"),
    ("Use my brand colours", "en", "deck", "asked", "audit"),
    ("Put slide 4 in two columns", "en", "deck", "applied", "audit"),
    ("Put slide 3 in two columns", "en", "deck", "applied", "audit"),
    ("Put the Analyse section in two columns", "en", "doc", "applied", "audit"),
    ("Add a pricing section", "en", "code", "patch", "audit"),
    ("Add a gauge of the occupancy rate", "en", "deck", "applied", "audit"),
    ("Turn slide 4 into a timeline", "en", "deck", "applied", "audit"),
    ("Make it cleaner and more minimalist", "en", "deck", "applied", "audit"),
    ("Use the Montserrat font for the headings", "en", "doc", "applied", "audit"),
    ("Make the site purple #6D28D9", "en", "code", "applied", "audit"),
    ("purple #6D28D9, put slide 4 in two columns and add a gauge", "en", "deck", "applied", "audit"),
    ("change the design", "en", "deck", "asked", "audit"),
    ("Use navy and gold for the colours", "en", "deck", "applied", "deck"),
    ("Main colour #1E3A8A", "en", "deck", "applied", "deck"),
    ("Headings font: Source Serif 4", "en", "deck", "applied", "deck"),
    ("Use the Inter font everywhere", "en", "deck", "applied", "deck"),
    ("Put the picture on the left on slide 3", "en", "deck", "applied", "deck"),
    ("Turn slide 2 into cards", "en", "deck", "applied", "deck"),
    ("Add a pricing section at the end", "en", "deck", "applied", "deck"),
    ("Add a timeline", "en", "deck", "patch", "deck"),
    ("Make the deck more airy", "en", "deck", "applied", "deck"),
    ("Apply my brand: #0B6E4F and #F2C14E", "en", "deck", "applied", "deck"),
    ("Use the night theme", "en", "deck", "applied", "deck"),
    ("Turn slide 4 into a table", "en", "deck", "applied", "deck"),
    ("Use the Source Serif 4 font", "en", "doc", "applied", "doc"),
    ("Brand colours: #7F1D1D", "en", "doc", "applied", "doc"),
    ("Put section 2 in two columns", "en", "doc", "applied", "doc"),
    ("Add a pricing table", "en", "doc", "applied", "doc"),
    ("Make the document more airy", "en", "doc", "applied", "doc"),
    ("Turn section 3 into a timeline", "en", "doc", "applied", "doc"),
    ("Put the headings in Poppins", "en", "doc", "applied", "doc"),
    ("Change the accent colour to teal", "en", "doc", "applied", "doc"),
    ("Make the page colours green #2E7D32", "en", "code", "applied", "site"),
    ("Add a FAQ", "en", "code", "patch", "site"),
    ("Accent colour #DB2777", "en", "code", "applied", "site"),
    # one element's colour: the model's patch (never the brand accent on everything)
    ("Mets le titre en vert", "fr", "code", "rewrite", "element"),
    ("Make the title green", "en", "deck", "rewrite", "element"),
    # ---- negatives: questions, other edits, other objects: no design change
    ("Quelle police pour un CV ?", "fr", "doc", "none", "negative"),
    ("c'est quoi Poppins", "fr", "deck", "none", "negative"),
    ("Quelles couleurs pour un logo de boulangerie ?", "fr", "deck", "none", "negative"),
    ("Ne change pas les couleurs", "fr", "deck", "none", "negative"),
    ("Mets un rappel dans mon agenda lundi à 9h", "fr", "deck", "none", "negative"),
    ("Résume ce document en trois points", "fr", "doc", "none", "negative"),
    ("intègre une équipe", "fr", "code", "none", "negative"),
    ("Quelle est la couleur du ciel ?", "fr", "deck", "none", "negative"),
    ("raccourcis la diapo 3", "fr", "deck", "none", "negative"),
    ("Merci, c'est parfait", "fr", "deck", "none", "negative"),
    ("What font should I use for a wedding invitation?", "en", "doc", "none", "negative"),
    ("what is Poppins", "en", "deck", "none", "negative"),
    ("Which colours go well with navy?", "en", "deck", "none", "negative"),
    ("Don't change the colours", "en", "deck", "none", "negative"),
    ("Set a reminder for Monday at 9", "en", "deck", "none", "negative"),
    ("Summarise this document in three points", "en", "doc", "none", "negative"),
    ("join a team", "en", "code", "none", "negative"),
    ("What colour is the sky?", "en", "deck", "none", "negative"),
    ("shorten slide 3", "en", "deck", "none", "negative"),
    ("Thanks, that's perfect", "en", "deck", "none", "negative"),
]

# ---- B. gold intents (on the fixture deck b1..b5 and document b1..b4 of scripts/bench_design_flex.py)
B = [
    ("Change les couleurs : violet #6D28D9 et police Poppins", "deck",
     {"action": "restyle", "style": {"accent": "#6D28D9", "font": "Poppins"}}),
    ("Mets la diapo 4 en deux colonnes", "deck", {"action": "relayout", "target": "b3", "layout": "columns"}),
    ("Ajoute une section tarifs", "deck", {"action": "add", "component": "pricing"}),
    ("Transforme la diapo 4 en frise", "deck", {"action": "component", "target": "b3", "component": "timeline"}),
    ("rends le tout plus épuré", "deck", {"action": "restyle", "style": {"density": "airy"}}),
    ("Mise en page plus compacte", "deck", {"action": "restyle", "style": {"density": "compact"}}),
    ("Couleur principale #1E3A8A", "deck", {"action": "restyle", "style": {"accent": "#1E3A8A"}}),
    ("Mets du bleu marine", "deck", {"action": "restyle", "style": {"accent": "#1E3A5F"}}),
    ("Police des titres : Source Serif 4", "deck", {"action": "restyle", "style": {"font": "Source Serif 4"}}),
    ("Mets la police Inter partout", "deck", {"action": "restyle", "style": {"font": "Inter"}}),
    ("Utilise la police Montserrat", "deck", {"action": "restyle", "style": {"font": "Poppins"}}),
    ("Mets l'image à gauche sur la diapo 3", "deck", {"action": "relayout", "target": "b2", "layout": "image-left"}),
    ("Mets l'image à droite sur la diapo 3", "deck", {"action": "relayout", "target": "b2", "layout": "image-right"}),
    ("Transforme la diapo 2 en cartes", "deck", {"action": "component", "target": "b1", "component": "cards"}),
    ("Transforme la diapo 4 en tableau", "deck", {"action": "component", "target": "b3", "component": "table"}),
    ("Transforme la diapo 4 en étapes", "deck", {"action": "component", "target": "b3", "component": "steps"}),
    ("Ajoute une jauge du taux de remplissage", "deck", {"action": "add", "component": "gauge"}),
    ("Ajoute une frise chronologique", "deck", {"action": "add", "component": "timeline"}),
    ("Ajoute une section équipe", "deck", {"action": "add", "component": "team"}),
    ("Passe en thème nuit", "deck", {"action": "restyle", "style": {"base": "night"}}),
    ("Passe en thème moderne", "deck", {"action": "restyle", "style": {"base": "modern"}}),
    ("Applique ma charte : #0B6E4F et #F2C14E", "deck", {"action": "restyle", "style": {"accent": "#0B6E4F"}}),
    ("Mets la diapo 2 en deux colonnes", "deck", {"action": "relayout", "target": "b1", "layout": "columns"}),
    ("Mets la diapo 6 en intercalaire", "deck", {"action": "relayout", "target": "b5", "layout": "section"}),
    ("Raccourcis la diapo 3", "deck", {"action": "other", "target": "b2"}),
    ("Développe la conclusion", "deck", {"action": "other"}),
    ("Traduis tout en anglais", "deck", {"action": "other"}),
    ("Rends le ton plus percutant", "deck", {"action": "other"}),
    ("Mets la section Analyse sur deux colonnes", "doc", {"action": "relayout", "target": "b2", "layout": "columns"}),
    ("Passe la section 2 en deux colonnes", "doc", {"action": "relayout", "target": "b2", "layout": "columns"}),
    ("Remets la section 2 sur une seule colonne", "doc", {"action": "relayout", "target": "b2", "layout": "flow"}),
    ("Mets la police Source Serif 4", "doc", {"action": "restyle", "style": {"font": "Source Serif 4"}}),
    ("Couleurs de la charte : #7F1D1D", "doc", {"action": "restyle", "style": {"accent": "#7F1D1D"}}),
    ("Ajoute un tableau des tarifs", "doc", {"action": "add", "component": "pricing"}),
    ("Rends le document plus aéré", "doc", {"action": "restyle", "style": {"density": "airy"}}),
    ("Transforme la section 3 en frise", "doc", {"action": "component", "target": "b3", "component": "timeline"}),
    ("Mets les titres en Poppins", "doc", {"action": "restyle", "style": {"font": "Poppins"}}),
    ("Change la couleur d'accent en turquoise", "doc", {"action": "restyle", "style": {"accent": "#0D9488"}}),
    ("Ajoute une FAQ à la fin", "doc", {"action": "add", "component": "faq"}),
    ("Corrige les fautes de la section 1", "doc", {"action": "other", "target": "b1"}),
    ("Ajoute un encadré à retenir", "doc", {"action": "add", "component": "callout"}),
    # English
    ("Change the colours: purple #6D28D9 and Poppins font", "deck",
     {"action": "restyle", "style": {"accent": "#6D28D9", "font": "Poppins"}}),
    ("Put slide 4 in two columns", "deck", {"action": "relayout", "target": "b3", "layout": "columns"}),
    ("Add a pricing section", "deck", {"action": "add", "component": "pricing"}),
    ("Turn slide 4 into a timeline", "deck", {"action": "component", "target": "b3", "component": "timeline"}),
    ("Make it cleaner and more minimalist", "deck", {"action": "restyle", "style": {"density": "airy"}}),
    ("Make the layout more compact", "deck", {"action": "restyle", "style": {"density": "compact"}}),
    ("Main colour #1E3A8A", "deck", {"action": "restyle", "style": {"accent": "#1E3A8A"}}),
    ("Use navy", "deck", {"action": "restyle", "style": {"accent": "#1E3A5F"}}),
    ("Headings font: Source Serif 4", "deck", {"action": "restyle", "style": {"font": "Source Serif 4"}}),
    ("Use the Inter font everywhere", "deck", {"action": "restyle", "style": {"font": "Inter"}}),
    ("Use the Montserrat font", "deck", {"action": "restyle", "style": {"font": "Poppins"}}),
    ("Put the picture on the left on slide 3", "deck", {"action": "relayout", "target": "b2", "layout": "image-left"}),
    ("Turn slide 2 into cards", "deck", {"action": "component", "target": "b1", "component": "cards"}),
    ("Turn slide 4 into a table", "deck", {"action": "component", "target": "b3", "component": "table"}),
    ("Add a gauge of the occupancy rate", "deck", {"action": "add", "component": "gauge"}),
    ("Add a timeline", "deck", {"action": "add", "component": "timeline"}),
    ("Add a team section", "deck", {"action": "add", "component": "team"}),
    ("Use the night theme", "deck", {"action": "restyle", "style": {"base": "night"}}),
    ("Apply my brand: #0B6E4F and #F2C14E", "deck", {"action": "restyle", "style": {"accent": "#0B6E4F"}}),
    ("Put slide 2 in two columns", "deck", {"action": "relayout", "target": "b1", "layout": "columns"}),
    ("Shorten slide 3", "deck", {"action": "other", "target": "b2"}),
    ("Expand the conclusion", "deck", {"action": "other"}),
    ("Translate everything into French", "deck", {"action": "other"}),
    ("Put the Analyse section in two columns", "doc", {"action": "relayout", "target": "b2", "layout": "columns"}),
    ("Put section 2 in two columns", "doc", {"action": "relayout", "target": "b2", "layout": "columns"}),
    ("Use the Source Serif 4 font", "doc", {"action": "restyle", "style": {"font": "Source Serif 4"}}),
    ("Brand colours: #7F1D1D", "doc", {"action": "restyle", "style": {"accent": "#7F1D1D"}}),
    ("Add a pricing table", "doc", {"action": "add", "component": "pricing"}),
    ("Make the document more airy", "doc", {"action": "restyle", "style": {"density": "airy"}}),
    ("Turn section 3 into a timeline", "doc", {"action": "component", "target": "b3", "component": "timeline"}),
    ("Put the headings in Poppins", "doc", {"action": "restyle", "style": {"font": "Poppins"}}),
    ("Change the accent colour to teal", "doc", {"action": "restyle", "style": {"accent": "#0D9488"}}),
    ("Add a FAQ at the end", "doc", {"action": "add", "component": "faq"}),
    ("Fix the typos in section 1", "doc", {"action": "other", "target": "b1"}),
    ("Make section 4 more formal", "doc", {"action": "other", "target": "b4"}),
    ("Add a key takeaway callout", "doc", {"action": "add", "component": "callout"}),
    ("Rewrite the introduction", "doc", {"action": "other", "target": "b1"}),
    ("Make the conclusion shorter", "doc", {"action": "other", "target": "b4"}),
    ("Delete slide 5", "deck", {"action": "delete", "target": "b4"}),
]  # fmt: skip


def main() -> None:
    out = ROOT / "tests" / "fixtures"
    (out / "design_edit_cases.json").write_text(json.dumps(
        {"about": "A. design edits routing (scripts/bench_design_flex.py); expect: applied | asked | patch | none",
         "cases": [{"words": w, "lang": lg, "kind": k, "expect": e, "group": g} for w, lg, k, e, g in A]},
        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")  # fmt: skip
    (out / "design_intent_gold.json").write_text(json.dumps(
        {"about": "B. gold EditIntents (scripts/bench_design_flex.py); held out of the training mix",
         "cases": [{"words": w, "kind": k, "gold": g} for w, k, g in B]},
        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")  # fmt: skip
    print(len(A), "routing cases,", len(B), "gold intents")


if __name__ == "__main__":
    main()
