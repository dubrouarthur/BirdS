"""The canvas in demo mode: scripted content (no model), streamed and parsed by the same code as a real turn.

Every scripted figure is marked as an example, and the chat says the content is scripted. Pictures are the drawn
illustrations of birds.canvas.images (labelled as such): the demo never fetches anything.
"""

from __future__ import annotations

import hashlib
import re

from birds.canvas import convert, dsl, images, patch, pictures, turn

from . import canvas_subjects

DECK = {
    "fr": """---
title: {subject}
subtitle: Exemple de démonstration
image: {query}
---
# Sommaire
- Contexte
- Chiffres clés
- Méthode
- Prochaines étapes
# Contexte
- Pourquoi le sujet compte aujourd'hui
- Ce que l'équipe a déjà observé
- Ce qui reste à décider
::: image query="{query}"
:::
# Chiffres clés (exemple)
::: kpi
3 | équipes pilotes
6 semaines | de test
2 | indicateurs suivis
:::
# Aujourd'hui et demain
::: compare
Aujourd'hui | Demain
Outils dispersés | Un seul espace partagé
Suivi à la main | Indicateurs communs
:::
# Méthode
::: steps
Cadrer : objectifs et équipe
Tester : pilote de six semaines
Mesurer : deux indicateurs
Décider : bilan en comité
:::
# Ce qu'on attend
> « Mesurer avant de généraliser. »
> — Principe du pilote
# Prochaines étapes
- Choisir l'équipe pilote
- Fixer les indicateurs
- Planifier le bilan
""",
    "en": """---
title: {subject}
subtitle: Demo example
image: {query}
---
# Agenda
- Context
- Key figures
- Method
- Next steps
# Context
- Why the topic matters now
- What the team has already seen
- What is still to decide
::: image query="{query}"
:::
# Key figures (example)
::: kpi
3 | pilot teams
6 weeks | of testing
2 | indicators followed
:::
# Today and tomorrow
::: compare
Today | Tomorrow
Scattered tools | One shared space
Manual follow-up | Common indicators
:::
# Method
::: steps
Scope: goals and team
Test: six-week pilot
Measure: two indicators
Decide: committee review
:::
# What we expect
> "Measure before rolling out."
> — Pilot principle
# Next steps
- Pick the pilot team
- Set the indicators
- Plan the review
""",
}
# A scripted document per template (the demo « model » picks the template from the words, as the real one
# does from the request): every expected section, with the blocks a document can hold (a key point, a table, a
# picture with its caption, a warning, a footnote). Marked as an example throughout.
DOC_BODIES = {
    "cadrage": [
        ("Contexte", "Le projet répond à un besoin exprimé par les équipes[^1]. Ce document en fixe le cadre.",
         "cle", "Un cadre partagé avant de lancer les travaux."),
        ("Objectifs", "- Clarifier le résultat attendu\n- Fixer les critères de réussite\n- Aligner les équipes", "", ""),
        ("Périmètre", "## Inclus\n- Les équipes pilotes\n- Les outils actuels\n## Exclu\n- La refonte du système "
                      "d'information", "image", ""),
        ("Planning", "| Étape | Échéance | Responsable |\n|---|---|---|\n| Cadrage | Semaine 1 | Chef de projet |\n"
                     "| Pilote | Semaine 3 | Équipe pilote |\n| Bilan | Semaine 6 | Comité |", "", ""),
        ("Risques", "- Disponibilité des équipes\n- Données incomplètes", "attention",
         "Les éléments de cet exemple sont fictifs : à remplacer par les vôtres."),
    ],
    "compte-rendu": [
        ("Participants", "- Équipe projet (exemple)\n- Référent métier (exemple)", "", ""),
        ("Points abordés", "L'équipe a fait le point sur l'avancement[^1].", "", ""),
        ("Décisions", "- Lancer le pilote\n- Revoir le planning dans trois semaines", "cle",
         "Le pilote démarre la semaine prochaine."),
        ("Actions", "| Action | Responsable | Échéance |\n|---|---|---|\n| Préparer le pilote | Équipe projet | "
                    "Semaine 1 |\n| Informer les équipes | Référent | Semaine 2 |", "", ""),
    ],
    "procedure": [
        ("Objet", "Cette procédure décrit les étapes à suivre[^1].", "cle", "Une étape à la fois, dans l'ordre."),
        ("Champ d'application", "- Les équipes concernées\n- Les outils utilisés", "", ""),
        ("Étapes", "1. Préparer\n2. Réaliser\n3. Vérifier\n4. Archiver", "image", ""),
        ("Points de vigilance", "- Vérifier chaque étape avant de passer à la suivante", "attention",
         "Exemple scripté : adaptez chaque étape à votre organisation."),
    ],
    "proposition": [
        ("Votre besoin", "Vous cherchez une solution simple et fiable[^1].", "", ""),
        ("Notre solution", "- Une offre adaptée\n- Un accompagnement dédié\n- Un suivi mensuel", "image", ""),
        ("Bénéfices", "Moins de temps perdu, plus de visibilité.", "cle", "Un interlocuteur unique."),
        ("Tarifs", "| Formule | Contenu | Prix |\n|---|---|---|\n| Essentiel | Exemple | À définir |\n| Complet | "
                   "Exemple | À définir |", "", ""),
        ("Prochaines étapes", "- Un échange pour préciser le besoin\n- Une proposition détaillée", "", ""),
    ],
    "rapport": [
        ("Synthèse", "Ce rapport présente le sujet, les constats et des recommandations[^1].", "cle",
         "Commencer petit, mesurer, puis généraliser."),
        ("Constats", "- Les usages progressent\n- Les attentes des équipes sont claires\n- Le budget reste contraint",
         "image", ""),
        ("Options", "| Option | Avantage | Limite |\n|---|---|---|\n| Pilote court | Rapide | Peu de recul |\n"
                    "| Déploiement large | Effet global | Risque élevé |", "", ""),
        ("Recommandations", "Commencer par un pilote de six semaines, puis décider sur des chiffres mesurés.",
         "attention", "Les éléments de cet exemple sont fictifs : à remplacer par les vôtres."),
        ("Conclusion", "Un pilote court donne les chiffres qui manquent pour décider.", "", ""),
    ],
}  # fmt: skip
# the default English report (« Write a short report on … »): English words in an English chat (review 02/12/2026)
DOC_BODIES_EN = {
    "rapport": [
        ("Summary", "This report presents the topic, the findings and recommendations[^1].", "cle",
         "Start small, measure, then roll out."),
        ("Findings", "- Usage is growing\n- The teams' expectations are clear\n- The budget remains tight", "image", ""),
        ("Options", "| Option | Advantage | Limit |\n|---|---|---|\n| Short pilot | Fast | Little hindsight |\n"
                    "| Wide rollout | Global effect | High risk |", "", ""),
        ("Recommendations", "Start with a six-week pilot, then decide on measured figures.", "attention",
         "The items of this example are fictional: replace them with yours."),
        ("Conclusion", "A short pilot gives the figures needed to decide.", "", ""),
    ],
}  # fmt: skip
LETTER = {
    "fr": "Madame, Monsieur,\n\nPar la présente, je vous fais part de ma demande. Ce courrier est un exemple scripté "
          "(mode démo) : remplacez-le par votre situation.\n\nJe vous remercie de bien vouloir m'en confirmer la "
          "bonne réception.\n\nVeuillez agréer, Madame, Monsieur, mes salutations distinguées.",
    "en": "Dear Sir or Madam,\n\nI am writing to make my request. This letter is a scripted example (demo mode): "
          "replace it with your situation.\n\nThank you for confirming receipt.\n\nYours faithfully,",
}  # fmt: skip


# « Paul gère le planning », « Anna handles the budget »: who does what (an action of the minutes)
_OWNER = re.compile(r"^(?P<who>[A-ZÀ-Ý][\wÀ-ÿ'’-]+(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]+)?)\s+(?P<verb>gère|g[èe]rera|s['’]occupe(?:ra)?\s+d[eu]s?|"
                    r"prend en charge|pilote|pr[ée]pare|r[ée]dige|envoie|organise|suit|handles?|manages?|"
                    r"owns?|prepares?|takes care of|leads?|sends?|drafts?|organi[sz]es?)\s+(?P<what>.+)$")
# « budget validé », « pilote lancé en mars », « budget approved »: a decision taken
_DECIDED = re.compile(r"\b(?:valid[ée]e?s?|d[ée]cid[ée]e?s?|adopt[ée]e?s?|approuv[ée]e?s?|retenue?s?|lanc[ée]e?s?|"
                      r"act[ée]e?s?|vot[ée]e?s?|sign[ée]e?s?|approved|agreed|decided|adopted|launched|signed)\b", re.I)


_INFINITIVE = {"gère": "Gérer", "gèrera": "Gérer", "gerera": "Gérer", "pilote": "Piloter", "prépare": "Préparer",
               "prepare": "Préparer", "rédige": "Rédiger", "redige": "Rédiger", "envoie": "Envoyer",
               "organise": "Organiser", "suit": "Suivre", "prend en charge": "Prendre en charge"}


def _todo(verb: str, lg: str) -> str:
    """« gère » -> « Gérer », « s'occupe de » -> « S'occuper de », « handles » -> « Handle »: the action's verb."""
    v = re.sub(r"\s+", " ", verb.strip().lower())
    if lg == "en":
        v = re.sub(r"(?<=[^s])s\b", "", v.replace("takes care", "take care"), count=1)
        return v[:1].upper() + v[1:]
    if v.startswith(("s'occupe", "s’occupe")):
        return "S'occuper " + v.split()[-1]
    return _INFINITIVE.get(v, v[:1].upper() + v[1:])


def minutes_from_notes(words: str, lg: str) -> str:
    """The minutes of a meeting from the notes the user typed after « : » (demo mode): each note once, as a decision
    taken (« budget validé »), an action with its owner (« X gère Y ») or else a point discussed.
    Only the user's words: an empty string when there are no notes (the scripted example is used then)."""
    _, colon, tail = str(words or "").partition(":")
    raw = [re.sub(r"\s+", " ", x).strip(" .;-") for x in re.split(r"[,;\n]|\s+(?:et|and)\s+(?=[A-ZÀ-Ý])", tail)]
    raw = [x for x in raw if len(x) > 2]
    items = [x[:1].upper() + x[1:] for x in raw]
    if not colon or len(items) < 2:
        return ""
    fr = lg == "fr"
    # an owner is a name the user capitalised (« Paul gère le planning »), never a note's first word made upper case
    # by us (« budget pilote lancé » is a decision, not « Budget » piloting « lancé »), nor a decision itself
    rows = [m for m in (_OWNER.match(x) for x in raw)
            if m and not _DECIDED.match(m["what"]) and not re.match(r"(?i)d[ée]cisions?\b|decisions?\b", m["who"])]
    owned = {m.string[:1].upper() + m.string[1:] for m in rows}
    decided = [x for x in items if (_DECIDED.search(x) or re.match(r"(?i)d[ée]cisions?\s*:|decisions?\s*:", x))
               and x not in owned]
    points = [x for x in items if x not in owned and x not in decided]  # each note once, in one section
    out = []
    if points:
        out.append(f"# {'Points abordés' if fr else 'Topics discussed'}\n" + "".join(f"- {x}\n" for x in points))
    if decided:
        out.append(f"# {'Décisions' if fr else 'Decisions'}\n" + "".join(f"- {x}\n" for x in decided))
    if rows:
        head = "| Action | Responsable | Échéance |" if fr else "| Action | Owner | Due |"
        due = "À fixer" if fr else "To set"
        body = "".join(f"| {_todo(m['verb'], lg)} {m['what']} | {m['who']} | {due} |\n" for m in rows)
        out.append(f"# {'Actions' if fr else 'Actions'}\n{head}\n|---|---|---|\n{body}")
    return "\n".join(out)


def doc_text(subject: str, query: str, lg: str, words: str) -> str:
    from birds.canvas import templates

    tid = templates.hint(words) or templates.DEFAULT
    head = f"---\ntitle: {subject}\nsubtitle: {'Exemple de démonstration' if lg == 'fr' else 'Demo example'}\n"
    head += f"template: {tid}\n---\n"
    if tid == "lettre":
        return head + f"# {'Lettre' if lg == 'fr' else 'Letter'}\n" + LETTER[lg] + "\n"
    out = [head]
    notes = minutes_from_notes(words, lg) if tid == "compte-rendu" else None
    if notes:  # « … à partir de ces notes : budget validé, Paul gère le planning »: the user's notes, never a script
        head = head.replace("Exemple de démonstration", "D'après vos notes").replace("Demo example", "From your notes")
        return head + notes + "\n"
    bodies = DOC_BODIES_EN.get(tid) or DOC_BODIES_EN["rapport"] if lg == "en" else DOC_BODIES.get(tid, DOC_BODIES["rapport"])
    for title, body, extra, extra_text in bodies:
        out.append(f"# {title}\n{body}\n")
        if extra == "image":
            cap = "Illustration de l'exemple" if lg == "fr" else "Illustration of the example"
            out.append(f'::: image query="{query}" caption="{cap}"\n:::\n')
        elif extra:
            out.append(f"::: {extra}\n{extra_text}\n:::\n")
    out.append("[^1]: Exemple de source (contenu scripté du mode démo).\n" if lg == "fr" else
               "[^1]: Sample source (scripted demo content).\n")
    return "".join(out)


# every layout of birds/canvas/layouts.py once (demo prompt « galerie des mises en page »): screenshots and tests
GALLERY = """---
title: Toutes les mises en page
subtitle: Galerie de démonstration (contenu scripté)
image: paysage de montagne
---
# Sommaire
- Le contexte
- Les chiffres
- La méthode
- La suite
# Première partie
# Message clé
La légèreté ouvre la voie : un modèle qui s'installe où l'on veut.
# Les points
- Un modèle conçu en France
- Installé sur vos serveurs ou dans le nuage
- Des sources d'énergie variées
- Une interface simple
# Une longue liste {columns}
- Accueil
- Recherche
- Documents
- Diapositives
- Tableaux
- Graphiques
- Cartes
- Agents
# Un chiffre clé
::: kpi
92 % | des équipes satisfaites (exemple) | +6 pts
:::
# Chiffres clés
::: kpi
3 | équipes pilotes
6 semaines | de test
2 | indicateurs
:::
# Avant / après
::: compare
Avant | Après
Papier | Numérique
Lent | Rapide
:::
# Trois options
::: compare
Option A | Option B | Option C
Rapide | Équilibrée | Complète
Peu chère | Coût moyen | Plus chère
:::
# Calendrier
::: timeline
Janvier : cadrage
Mars : pilote
Juin : bilan
Septembre : déploiement
:::
# Méthode
::: steps
Cadrer : objectifs
Tester : pilote
Mesurer : indicateurs
Décider : comité
:::
# Ce qu'on attend
> « Mesurer avant de généraliser. »
> — Principe du pilote
# Sur le terrain
- Des équipes formées en deux jours
- Un pilote suivi chaque semaine
- Des retours partagés
::: image query="atelier équipe"
:::
# En ville {image-left}
- Des trajets plus courts
- Moins de voitures
- Plus de vélos
::: image query="vélo en ville"
:::
# Plein cadre
La forêt, notre meilleure alliée.
::: image query="forêt"
:::
# Galerie
::: image query="mer"
:::
::: image query="montagne"
:::
::: image query="ville"
:::
# Évolution (exemple)
::: chart type=bar unit="%"
2023: 12
2024: 18
2025: 26
:::
La part progresse chaque année.
# Tableau
| Option | Coût | Délai |
|---|---|---|
| Pilote | 20 k€ | 6 semaines |
| Déploiement | 120 k€ | 6 mois |
# L'équipe
::: cards
Alice : cheffe de projet
Bruno : données
Chloé : design
:::
# Exemple de code
::: code lang=python
print("Bonjour")
:::
# Merci
- Des questions ?
- contact : l'équipe projet
"""
PAGE_HTML = """<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{subject}</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<header>
  <h1>{subject}</h1>
  <p class="lead">{lead}</p>
  <button id="cta" type="button">{cta}</button>
  <p>{clicks} <span id="count">0</span></p>
</header>
<section>
  <div class="card"><b>{c1}</b>{c1t}</div>
  <div class="card"><b>{c2}</b>{c2t}</div>
  <div class="card"><b>{c3}</b>{c3t}</div>
</section>
<script src="script.js"></script>
</body>
</html>"""
PAGE_CSS = """:root { --ink: #14213d; --accent: #1e5bd8; --soft: #eef3fd; }
* { box-sizing: border-box; }
body { margin: 0; font-family: system-ui, sans-serif; color: var(--ink); background: #fff; }
header { padding: 56px 24px 40px; background: linear-gradient(135deg, var(--soft), #fff); text-align: center; }
h1 { font-size: clamp(28px, 6vw, 44px); margin: 0 0 12px; }
p.lead { font-size: 18px; color: #4a5568; max-width: 560px; margin: 0 auto 24px; }
button { font: inherit; padding: 12px 22px; border: 0; border-radius: 999px; background: var(--accent);
  color: #fff; cursor: pointer; }
section { display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  padding: 32px 24px; max-width: 900px; margin: 0 auto; }
.card { padding: 20px; border-radius: 14px; background: var(--soft); }
.card b { display: block; margin-bottom: 6px; }
#count { font-weight: 700; }
@media (prefers-color-scheme: dark) {
  :root { --ink: #e6ebf5; --soft: #1b2436; }
  body { background: #0f1522; }
  header { background: linear-gradient(135deg, var(--soft), #0f1522); }
  p.lead { color: #aab4c8; }
}"""
PAGE_JS = """let n = 0;
const count = document.getElementById("count");
document.getElementById("cta").addEventListener("click", () => {
  n += 1;
  count.textContent = n;
  console.log("clic", n);
});"""
PAGE_TEXT = {
    "fr": {"lead": "Une page d'exemple, écrite en démo : HTML, CSS et JavaScript en trois fichiers.",
           "cta": "Essayer", "clicks": "Clics :", "c1": "Rapide", "c1t": "Aucune ressource externe.",
           "c2": "Lisible", "c2t": "Trois fichiers courts à relire.", "c3": "Sûr", "c3t": "Aperçu isolé, sans réseau."},
    "en": {"lead": "A sample page, written in demo mode: HTML, CSS and JavaScript in three files.",
           "cta": "Try it", "clicks": "Clicks:", "c1": "Fast", "c1t": "No external resource.",
           "c2": "Readable", "c2t": "Three short files to review.", "c3": "Safe", "c3t": "Isolated preview, no network."},
}  # fmt: skip
FLOW = {
    "fr": """flowchart TD
  A[Demande reçue] --> B{Informations complètes ?}
  B -->|oui| C[Analyse]
  B -->|non| D[Relance du demandeur]
  D --> B
  C --> E{Validation ?}
  E -->|oui| F[Mise en œuvre]
  E -->|non| G[Clôture motivée]
  F --> H[Bilan]""",
    "en": """flowchart TD
  A[Request received] --> B{Complete information?}
  B -->|yes| C[Analysis]
  B -->|no| D[Follow up with requester]
  D --> B
  C --> E{Approved?}
  E -->|yes| F[Implementation]
  E -->|no| G[Reasoned closure]
  F --> H[Review]""",
}
DEMO_LIMIT = {
    "fr": "En mode démo, je sais ajouter une diapositive ou une section, raccourcir, changer le thème, déplacer, "
    "dupliquer, supprimer ou changer une image. Le vrai modèle fait le reste.",
    "en": "In demo mode I can add a slide or a section, shorten, change the theme, move, duplicate, delete or change "
    "a picture. The real model does the rest.",
}


DEMO_LIMIT_CODE = {
    "fr": "En mode démo, je sais changer la couleur d'accent, adapter la page au mobile, ajouter le mode sombre, le "
    "focus clavier, des animations douces ou un peu d'interaction, et corriger les erreurs. Le vrai modèle fait le reste.",
    "en": "In demo mode I can change the accent colour, fit the page to mobile, add dark mode, keyboard focus, subtle "
    "animations or some interaction, and fix errors. The real model does the rest.",
}


def limit_text(p: turn.Plan, lg: str) -> str:
    """What the demo says when it cannot script an edit: what it CAN do, for the kind of artifact shown."""
    return (DEMO_LIMIT_CODE if (p.base or {}).get("kind") == "code" else DEMO_LIMIT)[lg]


# what the demo scripts on a page (DEMO_LIMIT_CODE), offered as clickable next steps
LIMIT_CODE_STEPS = {
    "fr": [("Ajoute le mode sombre", "Ajoute le mode sombre à la page."),
           ("Adapte au mobile", "Adapte la page au mobile."),
           ("Change la couleur d'accent", "Mets la couleur d'accent en vert.")],
    "en": [("Add dark mode", "Add dark mode to the page."),
           ("Fit it to mobile", "Fit the page to mobile."),
           ("Change the accent colour", "Make the accent colour green.")],
}  # fmt: skip


def limit_steps(p: turn.Plan, lg: str, words: str = "") -> list[tuple[str, str, str]] | None:
    """2-3 concrete next steps that the demo CAN do on the element shown, so a limit answer is never a dead end
    (CLAUDE.md: continuity of exchanges). The deck or document: nextsteps.demo, fitted to its current version."""
    kind = (p.base or {}).get("kind") or p.kind
    if kind == "code":
        return [(a, b, "") for a, b in LIMIT_CODE_STEPS[lg]]
    if kind in ("deck", "doc"):
        from birds.harness import nextsteps

        steps = nextsteps.demo(kind, lg, doc=p.base if isinstance(p.base, dict) else None, words=words)
        return [(x["label"], x["prompt"], "") for x in steps][:3] or None
    return None


def _q(text: str) -> str:
    return re.sub(r"[\"\n]", " ", text)[:60].strip()


def kit_page(p: turn.Plan, words: str, subject: str, lg: str = "fr") -> str:
    """A new page in demo mode: the code kit's template the rules choose (codekit.hint), its title and heading set to
    the subject, as the « model » would write it (kit.css is then added by the harness, as on a real turn). The
    historical demo page stays for « landing page » (tests/e2e/canvas_code.spec.js drives it)."""
    from birds.canvas import codekit

    if re.search(intents_py(), words, re.I):
        return ""
    picked = codekit.hint(words)
    t = picked["template"]
    if t not in codekit.BY_NAME or (t == "landing" and re.search(r"\blanding page\b", words, re.I)):
        return ""
    p.kit = {**picked, "source": "hint"}
    out = []
    for f in codekit.template_files(t):
        text = f["text"]
        filled = canvas_subjects.site(subject, lg)
        if f["name"] == "index.html" and t == "minisite" and filled:
            text = filled  # a home-screen subject (« les châteaux de la Loire »): its scripted page, not the frame
        elif f["name"] == "index.html":
            text = re.sub(r"<title>[^<]*</title>", lambda _m: f"<title>{_html(subject)}</title>", text, count=1)
            text = re.sub(r"(<h1\b[^>]*>)[^<]*(</h1>)", lambda m: m.group(1) + _html(subject) + m.group(2), text,
                          count=1)  # fmt: skip
            # the name in the header too (« Atelier Lumen », « Marque »): the page reads as the one asked for
            text = re.sub(r"(<a class=\"brand\"[^>]*>(?:<span[^>]*>[^<]*</span>)?\s*(?:[^\w\s<&]\s)?)[^<]*(</a>)",
                          lambda m: m.group(1) + _html(subject) + m.group(2), text, count=1)  # fmt: skip
        out.append(f"```{f['lang']} {f['name']}\n{text.rstrip()}\n```\n")
    return "".join(out)


def intents_py() -> str:
    from birds.canvas import intents

    return intents._PY


def _html(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def scripted(p: turn.Plan, words: str, lang: str) -> str:
    """What the « model » writes in demo mode for this plan."""
    lg = "en" if lang == "en" else "fr"
    subject = convert.subject(words) or ("Projet pilote" if lg == "fr" else "Pilot project")
    if p.mode == "create":
        if p.kind == "deck" and re.search(r"\b(?:mises? en page|layouts?|galerie)\b", words, re.I):
            return GALLERY
        if p.kind == "deck":
            return canvas_subjects.deck(subject, lg) or DECK[lg].format(subject=subject, query=_q(subject))
        if p.kind == "doc":
            return canvas_subjects.doc(subject, lg) or doc_text(subject, _q(subject), lg, words)
        if p.kind == "diagram":
            return f"```mermaid\n{FLOW[lg]}\n```\n"
        page = kit_page(p, words, subject, lg)
        if page:
            return page
        t = PAGE_TEXT[lg]
        html = PAGE_HTML.format(lang=lg, subject=subject, **t)
        return (f"```html index.html\n{html}\n```\n```css style.css\n{PAGE_CSS}\n```\n"
                f"```js script.js\n{PAGE_JS}\n```\n")  # fmt: skip
    base = p.base or {}
    if base.get("kind") == "code":
        from birds.canvas import code as codefiles

        files = {f["name"]: f for f in codefiles.files_of(base)}
        if re.search(r"\b(?:corrige\w*|r[ée]pare\w*|fix\w*)\b", words, re.I):
            # « Corriger avec Bird »: the scripted files are the demo's known-good version
            fixed = {"script.js": ("js", PAGE_JS), "style.css": ("css", PAGE_CSS)}
            out = [f"```{lang_} {name}\n{text}\n```" for name, (lang_, text) in fixed.items()
                   if name in files and files[name]["text"] != text]  # fmt: skip
            return "\n".join(out)
        colors = {"bleu": "#1e5bd8", "blue": "#1e5bd8", "vert": "#0d9488", "green": "#0d9488", "rouge": "#c2410c",
                  "red": "#c2410c", "orange": "#ea580c", "violet": "#6d28d9", "purple": "#6d28d9"}  # fmt: skip
        hit = next((v for k, v in colors.items() if re.search(rf"\b{k}\b", words, re.I)), None)
        for f in files.values():
            if hit and "--accent:" in f["text"]:
                text = re.sub(r"--accent:\s*#[0-9a-fA-F]{3,8}", f"--accent: {hit}", f["text"])
                return f"```{f['lang']} {f['name']}\n{text}\n```"
        return nav_step(files, words) or pattern_step(files, words, lg) or code_step(files, words)
    if re.search(r"\b(?:trois|3|three)\s+blocs?\b|\b(?:3|three)\s+(?:visual\s+)?blocks?\b", words, re.I):
        return in_blocks(base, p.target, lg)
    if re.search(r"\b(?:chiffres?[\s-]cl[ée]s|key\s+figures?)\b", words, re.I):
        title = "Chiffres clés (exemple)" if lg == "fr" else "Key figures (example)"
        return f"@add\n# {title}\n::: kpi\n" + "\n".join(KPI[lg]) + "\n:::\n"
    if p.target and p.variants:
        b = next(x for x in base.get("blocks") or [] if x["id"] == p.target)
        return variants_text(b, lg)
    if p.target:
        b = next(x for x in base.get("blocks") or [] if x["id"] == p.target)
        lines = [f"# {b.get('title') or ''}"]
        for part in b.get("parts") or []:
            if part["t"] == "list":
                lines += [f"- {' '.join(i.split()[:6])}" for i in part["items"][:3]]
            elif part["t"] == "text":
                lines.append(part["text"].split(". ")[0].rstrip(".") + ".")
            else:
                lines += dsl._part_dsl(part)
        return "\n".join(lines)
    if re.search(r"\b(?:plus court|raccourci\w*|r[ée]sum\w*|all[èe]ge\w*|condense\w*|shorter|shorten)\b", words, re.I):
        out = dsl.clone(base)
        for b in out.get("blocks") or []:
            for part in b.get("parts") or []:
                if part["t"] == "list":
                    part["items"] = [i for i in part["items"] if not i.startswith("  ")][:2]
                elif part["t"] == "text":
                    part["text"] = part["text"].split(". ")[0].rstrip(".") + "."
        return dsl.to_dsl(out, ids=True)
    if re.search(r"\b(?:ajoute|rajoute|ins[èe]re|add)\w*\b.{0,50}?\b(?:conclusion|closing|synth[èe]se|wrap[- ]?up)\b",
                 words, re.I):
        # the chip Bird offers itself (nextsteps.DEMO_MORE « Ajoute une diapo de conclusion »): a closing slide or
        # section at the end, drawn from the titles already there, never a refusal of what it just offered (audit 4)
        return conclusion_step(base, lg)
    m = re.search(r"\b(?:ajoute|rajoute|ins[èe]re|add)\w*\b.{0,40}?\b(?:sur|about|on|concernant)\s+(?P<s>[^.?!\n]{2,60})",
                  words, re.I) or re.search(r"\b(?:ajoute|add)\w*\s+(?:une|la|a|the)\s+(?:section|partie)\s+"
                                            r"(?P<s>[^.?!\n]{2,40}?)\s+(?:au|to the)\s+document", words, re.I)  # fmt: skip
    if m:
        # « … sur les coûts à la fin »: where it goes is not its title (the harness places it, patch._default_after)
        title = re.sub(r"\s+(?:(?:tout\s+)?[àa] la (?:toute\s+)?fin|en (?:toute\s+)?fin|au d[ée]but|en (?:dernier|premier)|"
                       r"(?:at|to) the (?:very\s+)?(?:end|start|beginning)|(?:apr[èe]s|avant|after|before)\b.*)$", "",
                       m.group("s").strip(), flags=re.I).strip() or m.group("s").strip()  # fmt: skip
        title = title[:1].upper() + title[1:]
        after = re.search(r"\b(?:apr[èe]s|after)\b", words, re.I)
        head = "" if after else "@add\n"
        if lg == "fr":
            body = f"- {title} : point à préciser\n- Ce qui pourrait arriver\n- Comment le limiter"
        else:
            body = f"- {title}: point to specify\n- What could happen\n- How to limit it"
        return f"{head}# {title}\n{body}\n"
    return ""


_NOT_CONTENT = re.compile(r"^(?:sommaire|agenda|plan|conclusion|closing|synth[èe]se|sources?|annexes?)\b", re.I)


def conclusion_step(base: dict, lg: str) -> str:
    """A closing slide or section added at the end: what to remember (the titles of the version shown), the decision
    expected and the next step. Built from the document itself, never a new fact."""
    titles = [b.get("title") or "" for b in (base.get("blocks") or [])[1 if base.get("kind") == "deck" else 0:]]
    kept = [t.split(" (")[0].strip() for t in titles if t.strip() and not _NOT_CONTENT.search(t.strip())][:3]
    if lg == "fr":
        said = ", ".join(t[:1].lower() + t[1:] for t in kept) or "les points présentés"
        body = f"- À retenir : {said}\n- La décision attendue de l'équipe\n- La prochaine étape et sa date"
    else:
        said = ", ".join(t[:1].lower() + t[1:] for t in kept) or "the points presented"
        body = f"- To remember: {said}\n- The decision expected from the team\n- The next step and its date"
    return f"@add\n# Conclusion\n{body}\n"


# the demo deck's own example figures (DECK): a key-figures section says nothing the demo did not already say
KPI = {"fr": ["3 | équipes pilotes", "6 semaines | de test", "2 | indicateurs suivis"],
       "en": ["3 | pilot teams", "6 weeks | of testing", "2 | indicators followed"]}  # fmt: skip

# the scripted next steps of a demo page (followups.js: Version mobile, Mode sombre, Accessible au clavier,
# Animations douces, Un peu d'interaction): each one adds a short, known-good rule to the file it belongs to
CODE_STEPS = (
    (
        r"\bmobiles?\b|\bt[ée]l[ée]phones?\b|\bphones?\b|\bresponsive\b",
        "style.css",
        "@media (max-width: 600px) {\n  header { padding: 40px 16px 28px; }\n  section { padding: 24px 16px; "
        "grid-template-columns: 1fr; }\n  button { inline-size: 100%; min-block-size: 44px; }\n}",
    ),
    (
        r"\b(?:sombre|dark)\b",
        "style.css",
        "@media (prefers-color-scheme: dark) {\n  :root { --ink: #e6ebf5; --soft: #1b2436; }\n  body { background: "
        "#0f1522; }\n}",
    ),
    (
        r"\b(?:clavier|keyboard|accessib\w*|lecteurs? d'[ée]cran|screen readers?)\b",
        "style.css",
        "button:focus-visible { outline: 3px solid var(--accent); outline-offset: 3px; }\n"
        ".card:focus-within { outline: 2px solid var(--accent); }",
    ),
    (
        r"\banimations?\b|\banim[ée]\w*\b",
        "style.css",
        "@media (prefers-reduced-motion: no-preference) {\n  .card { transition: transform .2s ease, box-shadow .2s "
        "ease; }\n  .card:hover { transform: translateY(-2px); box-shadow: 0 6px 18px rgb(20 33 61 / .12); }\n}",
    ),
    (
        r"\binteracti\w*\b",
        "script.js",
        'document.querySelectorAll(".card").forEach((card) => {\n  card.tabIndex = 0;\n  card.addEventListener('
        '"click", () => card.classList.toggle("is-open"));\n});',
    ),
)


def code_step(files: dict, words: str) -> str:
    """A demo page's next step (CODE_STEPS): the whole file with its new rule, or '' when nothing matches."""
    for pattern, name, rule in CODE_STEPS:
        f = files.get(name)
        if f and re.search(pattern, words, re.I):
            if rule in f["text"]:
                return ""  # already there: nothing new to write
            return f"```{f['lang']} {name}\n{f['text'].rstrip()}\n\n{rule}\n```"
    return section_step(files, words)


def pattern_step(files: dict, words: str, lg: str) -> str:
    """« ajoute une section tarifs » on a kit page in demo mode: the kit's own component (codekit pattern, as the
    model is shown it: intent.site_hint) added before the end of the page, every price « [à compléter] » (the demo
    invents no figure). '' when the words name no component with a kit pattern."""
    from birds.canvas import codekit, components, intent

    c = components.mentioned(words, "site")
    if c is None or not re.search(r"\b(?:ajoute\w*|rajoute\w*|ins[èe]re\w*|add|insert)\b", words, re.I):
        return ""
    name = c.pattern or intent._SITE_PATTERN.get(c.name, c.name)
    p = codekit.PATTERNS.get(name)
    page = next((f for f in files.values() if f["lang"] == "html"), None)
    end = next((t for t in ("</main>", "</body>") if page and t in page["text"]), "")
    if not p or not end:
        return ""
    blank = "[à compléter]" if lg == "fr" else "[to be completed]"
    code = re.sub(r"(<span class=\"value\"[^>]*>)[^<]*(</span>)", rf"\g<1>{blank}\g<2>", p["code"])
    code = re.sub(r"\sdata-month=\"\d+\"", "", code)
    title = c.label.get(lg, c.name)
    title = title[:1].upper() + title[1:]
    line = next(ln for ln in page["text"].split("\n") if end in ln)
    body = "\n".join("  " + ln for ln in code.strip().split("\n"))
    sid = _slug(title)  # an anchor, so the menu can link to it (« Lien « Tarifs » au menu »)
    taken = set(re.findall(r"\bid=\"([^\"]+)\"", page["text"]))
    sid = next(f"{sid}-{n}" if n > 1 else sid for n in range(1, 99) if (f"{sid}-{n}" if n > 1 else sid) not in taken)  # a second « Tarifs »: its own id
    return (f"```html {page['name']}\n<<<<<<< SEARCH\n{line}\n=======\n<section class=\"wrap section\" "
            f"id=\"{sid}\" data-section=\"{c.name}\">\n  <h2>{title}</h2>\n{body}\n</section>\n{line}\n>>>>>>> REPLACE\n```\n")  # fmt: skip


def _slug(text: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40] or "section"


def nav_step(files: dict, words: str) -> str:
    """« Ajoute le lien « Tarifs » au menu de la page » (the step a new section offers, code.section_steps) in demo
    mode: the page with a link to that section in its <nav> (the section gets an id when it has none). ''
    when the words ask no such link, or the page has no menu or no such section."""
    m = re.search(r"\blien\s+«\s*(?P<t>[^»]{1,60}?)\s*»\s+(?:au|dans le)\s+menu|\badd\s+the\s+[“\"](?P<e>[^”\"]{1,60})[”\"]"
                  r"\s+link\s+to\s+the\s+(?:page['’]s\s+)?menu", words, re.I)
    page = next((f for f in files.values() if f["lang"] == "html"), None)
    if not m or not page or "</nav>" not in page["text"]:
        return ""
    import html as _html

    title = (m.group("t") or m.group("e")).strip()
    text = page["text"]
    head = re.search(rf"(<section\b[^>]*>)\s*<h2\b[^>]*>\s*{re.escape(_html.escape(title, quote=False))}\s*</h2>", text, re.I)
    if not head:
        return ""
    tag = head.group(1)
    sid = re.search(r"\bid=\"([^\"]+)\"", tag)
    if sid:
        sid = sid.group(1)
    else:
        sid = _slug(title)
        text = text[: head.start(1)] + tag[:-1] + f' id="{sid}">' + text[head.end(1):]
    if f'href="#{sid}"' in text:
        return ""
    at = text.index("</nav>")
    before = text[:at].rstrip(" \n")
    text = before + f'<a href="#{sid}">{_html.escape(title, quote=False)}</a>' + text[len(before):]
    return f"```html {page['name']}\n{text}\n```"


def section_step(files: dict, words: str) -> str:
    """« ajoute une section sur pourquoi des vélos cargo à Paris » in demo mode: one SEARCH/REPLACE block that adds
    the section, titled with the user's own words, before the end of the page (its text is left for the user: the
    demo invents nothing). '' when the words name no section or the page has no end tag."""
    m = re.search(r"\b(?:section|partie|part)\s+(?:sur|about|on)\s+(?P<t>[^.?!\n]{3,80})", words, re.I)
    page = next((f for f in files.values() if f["lang"] == "html"), None)
    if not m or not page:
        return ""
    end = next((t for t in ("</main>", "</body>") if t in page["text"]), "")
    if not end:
        return ""
    import html as _html

    title = _html.escape(m.group("t").strip().rstrip(" ,;"))
    title = title[:1].upper() + title[1:]
    fr = not re.search(r"\b(?:about|on|add)\b", words, re.I)
    body = "Texte à rédiger : demandez-le à Bird ou écrivez-le ici." if fr else "Text to write: ask Bird or type it here."
    line = next(ln for ln in page["text"].split("\n") if end in ln)
    return (f"```html {page['name']}\n<<<<<<< SEARCH\n{line}\n=======\n<section class=\"why wrap section\">\n  <h2>{title}</h2>\n"
            f"  <p>{body}</p>\n</section>\n{line}\n>>>>>>> REPLACE\n```\n")  # fmt: skip


def _three(b: dict) -> dict | None:
    return next((x for x in b.get("parts") or [] if x["t"] == "list"
                 and len([i for i in x["items"] if i.strip() and not i.startswith("  ")]) >= 3), None)  # fmt: skip


def in_blocks(base: dict, target: str | None = None, lang: str = "fr") -> str:
    """« Structure en trois blocs visuels »: the first slide made of a plain list (or the targeted one) becomes
    three cards, from its own points (nothing is added; each card says it waits for its text). With a target (✦ on
    a slide) only that slide is written, never the whole deck again; a slide without a list of three points: ''
    (the scripted limit text)."""
    out = dsl.clone(base)
    blocks = out.get("blocks") or []
    if target:
        pick = [b for b in blocks if b.get("id") == target and _three(b)]
    else:
        pick = [b for b in blocks[1:] if _three(b)]
    if not pick:
        return ""
    b = pick[0]
    lst = _three(b)
    items = [i.strip() for i in lst["items"] if i.strip() and not i.startswith("  ")][:3]
    wait = "À détailler : demandez-le à Bird ou écrivez-le ici." if lang != "en" else "To detail: ask Bird or type it here."
    b["parts"] = [{"t": "cards", "items": [{"title": i, "text": wait} for i in items]}] + [
        x for x in b["parts"] if x is not lst and x["t"] != "image"]  # fmt: skip
    b.pop("layout", None)
    return dsl.block_dsl(b, ids=True) if target else dsl.to_dsl(out, ids=True)


def variants_text(b: dict, lg: str) -> str:
    """Two scripted rewrites of a section: a concise one (first sentence, two points) and one that leads with a
    key point taken from the section itself (nothing new is said)."""
    short, lead = [f"# {b.get('title') or ''}"], [f"# {b.get('title') or ''}"]
    first = ""
    for part in b.get("parts") or []:
        if part["t"] == "list":
            items = [i.strip() for i in part["items"] if i.strip()]
            first = first or (items[0] if items else "")
            short += [f"- {i}" for i in items[:2]]
            lead += [f"- {i}" for i in items]
        elif part["t"] == "text":
            sentence = part["text"].split(". ")[0].rstrip(".") + "."
            first = first or sentence
            short.append(sentence)
            lead.append(part["text"])
        else:
            lead += dsl._part_dsl(part)
    key = "cle" if lg == "fr" else "key"
    lead[1:1] = [f"::: {key}", first or (b.get("title") or ""), ":::"]
    marker = "@variante" if lg == "fr" else "@variant"
    return f"{marker} 1\n" + "\n".join(short) + f"\n{marker} 2\n" + "\n".join(lead) + "\n"


def _ref(demo_run, p: turn.Plan, doc: dict | None, version: int, variants: bool = False) -> None:
    """The answer's link to the artifact (its version, and for a document the next-step chips; a design edit's own
    chips first, as canvas_web.run_direct gives them)."""
    from types import SimpleNamespace

    from birds.web.canvas_web import ref

    info = {"aid": p.aid, "version": version, "doc": doc or p.base or {}}
    if variants:
        info["variants"] = True
    if p.chips:
        info["next"] = list(p.chips)
    demo_run.adopted = ref(SimpleNamespace(canvas=info))


def asked_count(doc: dict, words: str) -> int:
    """« 3 diapos », « en 4 sections »: the scripted deck or document keeps the count asked, as the real pipeline
    plans it (``progressive.bounds``: the cover excluded, « une couverture et 3 diapositives »), its closing block
    kept last. Audit 03/12/2026: « 3 diapos » gave an 8-slide deck in the demo. A count above what the script holds
    is left as it is (never padded with made-up slides). Returns the count kept (0: none asked or none cut)."""
    from birds.canvas import progressive

    kind = doc.get("kind") or "deck"
    if not progressive._COUNT.search(words or ""):
        return 0
    lo, hi = progressive.bounds(kind, words)
    blocks = doc.get("blocks") or []
    if lo != hi or len(blocks) < hi:
        return 0
    doc["blocks"] = blocks[: hi - 1] + blocks[-1:] if hi >= 2 else blocks[:hi]
    return hi


def run(demo_run, p: turn.Plan, words: str) -> None:
    """One demo canvas turn, start to end (events, answer, usage)."""
    from birds.web.canvas_web import doc_steps, emit_doc

    ctx, lang = demo_run.ctx, demo_run.lang
    lg = "en" if lang == "en" else "fr"
    if p.mode == "create":  # the demo is deterministic: same words, same artifact id
        p.aid = "a" + hashlib.sha256(words.encode("utf-8")).hexdigest()[:12]
    if p.mode == "reopen":
        from birds.web.canvas_web import emit_reopen

        emit_reopen(ctx, p)
        demo_run.finish(p.said)
        return
    if p.mode == "ask":  # one question, no version (a restyle that names no colour: « Mets les couleurs de ma marque »)
        demo_run.finish(p.said, next_steps=[(c["label"], c["prompt"], c.get("kind", "")) for c in p.chips or []] or None)
        return
    if p.mode == "restore":
        from birds.web.canvas_web import emit_restore

        emit_restore(ctx, p)
        _ref(demo_run, p, {}, (p.ops or [{}])[0].get("next") or p.version + 1)
        demo_run.finish(p.said)
        return
    if p.mode == "direct":
        doc, done, failed = patch.apply_all(p.base, p.ops or [])
        said = p.said
        if not any(o.get("op") == "illustrate" for o in p.ops or []) and turn.same_doc(p.base, doc):
            name = turn.NAMES.get(p.kind, turn.NAMES["doc"])[lg]
            demo_run.finish(turn.NOTHING_TO_DO[lg].format(name=name[:1].upper() + name[1:]) if done
                            else limit_text(p, lg), next_steps=limit_steps(p, lg, words))  # fmt: skip
            return
        if any(o.get("op") == "illustrate" for o in p.ops or []):
            from birds.web.canvas_web import illustrate_asked

            said, added = illustrate_asked(ctx, p, doc, "demo", None, lang)  # drawn illustrations in the demo
            if not added:
                demo_run.finish(said)
                return
        else:
            _illustrate(ctx, p, doc, lang)
        emit_doc(ctx, p, doc, "final", lang, label=p.label or p.said, steps=doc_steps(p, doc, lang))
        _ref(demo_run, p, doc, p.version + 1)
        # a design edit's own next steps first (canvas_web.run_direct: run.chips)
        demo_run.finish(said if done else limit_text(p, lg),
                        next_steps=[(c["label"], c["prompt"], c.get("kind", "")) for c in p.chips or []][:3]
                        or (None if done else limit_steps(p, lg, words)))  # fmt: skip
        return
    if p.mode == "patch" and p.hint == turn.TREAT_HINT[lg]:
        # « l'image de la diapo 1 en noir et blanc »: the demo's « model » writes no operation (no picture filter)
        said, chips = turn.treatment_said(words, p.base or {}, lang)
        demo_run.finish(said, next_steps=[(c["label"], c["prompt"], c.get("kind", "")) for c in chips] or None)
        return
    text = scripted(p, words, lang)
    if not text:
        demo_run.finish(limit_text(p, lg), next_steps=limit_steps(p, lg, words))
        return
    demo_run.think("Je rédige le contenu bloc par bloc ; le canevas l'affiche au fur et à mesure.",
                   "I write the content block by block; the canvas shows it as it comes.")  # fmt: skip
    if p.variants:
        base = next(b for b in p.base["blocks"] if b["id"] == p.target)
        found = turn.parse_variants(text, base, lang)
        demo_run.pause(0.4)
        ctx.emit({"type": "canvas", "phase": "variants", "aid": p.aid, "base": p.version, "kind": "doc",
                  "target": p.target, "blocks": found[:2]})  # fmt: skip
        _ref(demo_run, p, None, p.version, variants=True)
        title = base.get("title") or ""
        demo_run.finish(f"Deux variantes de la section « {title} » : choisissez-en une dans le canevas, ou gardez "
                         "l'actuelle." if lg == "fr" else f"Two variants of the section \"{title}\": choose one in "
                         "the canvas, or keep the current one.")  # fmt: skip
        return
    stream = turn.Stream(turn.compute_for(p, words, lang), lambda d: emit_doc(ctx, p, d, "stream", lang))
    for piece in re.findall(r"[^\n]*\n|[^\n]+", text):
        stream.feed(piece)
        demo_run.pause(0.06)
    stream.flush()
    doc = turn.compute_for(p, words, lang)(text)
    if doc is None:
        demo_run.finish(limit_text(p, lg), next_steps=limit_steps(p, lg, words))
        return
    kind = doc.get("kind")
    asked = 0
    if p.mode == "create" and kind in ("deck", "doc"):
        asked = asked_count(doc, words)
        turn.finish_doc(doc, kind, words, lang)
    _illustrate(ctx, p, doc, lang)
    from birds.web.canvas_web import code_changes

    doc.get("code", {}).pop("open", None)
    changes = code_changes(p, doc)
    change = label = ""
    if p.mode == "patch" and kind in ("deck", "doc"):
        settled = turn.settle_patch(p, doc, words, lang)
        if settled is None:  # identical to its base: no version, said plainly
            emit_doc(ctx, p, None, "abort", lang)
            name = turn.NAMES.get(kind, turn.NAMES["doc"])[lg]
            demo_run.finish(turn.UNCHANGED[lg].format(name=name))
            return
        change, label = settled
    if p.mode == "patch" and kind == "code":
        from birds.canvas import code as codefiles

        change = turn.code_change(p.base, doc, lang)  # « Section « Tarifs » ajoutée à la page »
        added = codefiles.added_sections(p.base, doc)
        if added:
            p.chips = codefiles.section_steps(doc, added[0], lang) + list(p.chips or [])
    if changes == []:
        emit_doc(ctx, p, None, "abort", lang)
        demo_run.finish(limit_text(p, lg), next_steps=limit_steps(p, lg, words))
        return
    emit_doc(ctx, p, doc, "final", lang, label="Création" if p.mode == "create" else (label or words[:80]),
             changes=changes, steps=doc_steps(p, doc, lang) if p.mode == "patch" else None)  # fmt: skip
    version = 1 if p.mode == "create" else p.version + 1
    _ref(demo_run, p, doc, version)
    said = turn.chat_text("code" if p.kind == "diagram" else kind, doc, lang,
                          verb="create" if p.mode == "create" else "patch", version=version,
                          changes=changes, change=change)  # fmt: skip
    if asked and kind == "deck":  # the count asked is the content; the card counts the cover too (as the real plan says)
        said += (f"\n\nComme demandé : une couverture et {asked} diapositive{'s' if asked > 1 else ''} de contenu."
                 if lg == "fr" else f"\n\nAs asked: a cover and {asked} content slide{'s' if asked > 1 else ''}.")
    if p.kit is not None and p.mode == "create":
        from birds.canvas import codekit

        line = codekit.kit_line(p.kit, lang)
        said += ("\n\n" + line + ".") if line else ""
    demo_run.extra_completion += len(text) // 4
    from types import SimpleNamespace

    from birds.web.canvas_web import ref

    version = 1 if p.mode == "create" else p.version + 1
    info = {"aid": p.aid, "version": version, "doc": doc}
    if p.chips:  # its own next steps (a section added: its link in the menu), as _ref gives them
        info["next"] = list(p.chips)
    demo_run.adopted = ref(SimpleNamespace(canvas=info))  # the answer's link
    demo_run.finish(said)


def _illustrate(ctx, p: turn.Plan, doc: dict, lang: str) -> None:
    if doc.get("kind") not in ("deck", "doc"):
        return
    from birds.web.canvas_web import place_files

    place_files(ctx, p, doc)  # the conversation's own pictures (a run's figure): the real code, in the demo too
    # a new document: a header picture and figures where its titles show something (birds/canvas/pictures.py),
    # drawn here as labelled demo illustrations
    planned = p.mode == "create" and pictures.plan(doc, lang)
    found = images.resolve(doc, images.finder("demo", theme=doc.get("theme"), lang=lang), limit=turn.IMAGE_LIMIT)
    if planned:
        pictures.prune(doc)
        found = [m for m in found if m["id"] in (doc.get("media") or {})]
    if found:
        ctx.emit({"type": "canvas_media", "aid": p.aid, "media": found})
