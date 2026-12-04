"""Spelling family of the trigger bench (scripts/trigger_bench.py): a near typo of a name, and the citation tokens.

Owner report of 04/12/2026 (« Qui était george brassen ? » → « … [n] »), pure functions, no network:

- ``TYPO_YES`` / ``TYPO_NO``: the shape of a typo (``spelling.typo_of``): the same words, each a letter or two away,
  the first letter right (a silent « h » aside). A different word count, a longer surname or a short word is not
  one. Whether the typo is corrected also needs the name to be famous (Wikidata sitelinks: entity._lookup, measured
  by scripts/spelling_eval.py on recorded-shape answers);
- ``TOKEN_YES`` / ``TOKEN_NO``: an answer holding a citation template's token (« [n] », « [ ] », « [source] ») is
  changed by ``citations.strip_placeholders``; a task list, a link, code, a real mark, data and real bracket text
  (« x[n] », « […] », « Oui [x] Non [ ] », review of 04/12/2026) are left alone.
"""

from __future__ import annotations

TYPO_YES = [
    ("george brassen", "Georges Brassens"),
    ("victor ugo", "Victor Hugo"),
    ("einstien", "Einstein"),
    ("marseil", "Marseille"),
    ("emanuel macron", "Emmanuel Macron"),
    ("georges pompidoo", "Georges Pompidou"),
    ("edit piaf", "Édith Piaf"),
    ("bordeau", "Bordeaux"),
    ("napoleon bonapart", "Napoléon Bonaparte"),
    ("louis vuiton", "Louis Vuitton"),
    ("airbuss", "Airbus"),
    ("charles de gaule", "Charles de Gaulle"),
    ("strasbour", "Strasbourg"),
    ("micheal jackson", "Michael Jackson"),
]
TYPO_NO = [
    ("arthur dubrou", "Arthur du Roi"),
    ("Jean Dupont", "Jean Dupontel"),
    ("Anne Roux", "Anne Rouxel"),
    ("Luc Moreau", "Luc Moreno"),
    ("Marie Curie", "Marie Curie"),
    ("moliere", "Molière"),
    ("leonard de vinci", "Léonard de Vinci"),  # accents only: the same name, nothing to correct
    ("Paul Martin", "Paul Morin"),
    ("einstien", "Albert Einstein"),
    ("tom", "tim"),
    ("lyon", "Lyons-la-Forêt"),
    ("paris", "Pâris"),
    ("Jean Moulin", "Jean Moulin (homme politique)"),
    ("orange", "Orano"),
]

TOKEN_YES = [
    "Je n'ai rien trouvé de fiable sur « george brassen » [n].",
    "Il est né à Sète [ ].",
    "Selon la source [source], il a écrit 200 chansons.",
    "Un fait [?].",
    "Voir la note [réf.].",
    "Marseille compte 870 000 habitants [^n].",
    "He was born in Sète [n].",
    "Le taux est de 2 % [n].",
    "Il est né à Sète [Source].",
    "Il est né à Sète [citation nécessaire].",
    "Il est né à Sète [#].",
    "Il est né [n][1].",
    "[Georges Brassens](https://fr.wikipedia.org/wiki/Georges_Brassens) est né [n].",
    "Il est né à Sète.\n[n] Wikipédia",
]
TOKEN_NO = [
    "- [ ] relire\n- [x] envoyer",
    "1. [ ] premier point",
    "Voir [x](https://exemple.fr).",
    "Le code `a[n] = 0` initialise.",
    "```\nx[n] = y[n-1]\n```",
    "Paris compte 2,1 millions d'habitants [1].",
    "[1] Source : Insee",
    "Il est né à Sète.",
    # review of 04/12/2026: real bracket text in an answer or a document is never a token
    "Victor Hugo est né en 1802[k].",
    "Le taux est de 2 % [x].",
    "je suis venu […] et vu",
    "Le signal x[n] vaut 0.",
    "La DFT X[k] = somme.",
    "Concentration [X] en mol/L",
    "Formulaire : Oui [x] Non [ ]",
    "Cocher : [ ] Oui",
    "Remplissez le champ Nom : [...]",
    "Écrire [no] pour refuser",
    "tableau a[1-n]",
    "Voir [Wikipédia][n]",
    'Voici le JSON : {"key_points": [ ]}',
    '{"m": ["a", [ ]]}',
    "m = [n] if ok else [ ]",
    '{"summary": "Un texte.", "key_points": []}',
]


def typo(pair) -> bool:
    from birds.harness import spelling

    return spelling.typo_of(*pair)


def token(answer: str) -> bool:
    from birds.web.citations import strip_placeholders

    return strip_placeholders(answer)[1] > 0
