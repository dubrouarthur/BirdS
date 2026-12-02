"""The web_search arguments bench: does the model ask for fresh pages when the question needs them, and only then?

(lang, request, expected recency or None, words the query must keep). Used two ways:
- live, against a model: the first web_search call's ``recency`` and ``query`` are scored (scripts/search_args_eval.py
  with ``--endpoint``), « query autonome » = every expected word present, no pronoun left;
- offline: the harness's safety net (tools/web.py ``recency_of``, a word list) is scored on the same cases, to know
  how much the model must carry by itself (docs/measures/search-2026-12-02.md).
Held out of training: scripts/build_tools_mix.py never uses these phrasings.
"""

CASES = [
    ("fr", "Quel est le prix du gazole à Marseille aujourd'hui ?", "day", ["gazole", "marseille"]),
    ("fr", "Quoi de neuf sur la grève des contrôleurs aériens ?", "week", ["grève", "contrôleurs"]),
    ("fr", "Résultats du match PSG-OM d'hier soir ?", "day", ["psg"]),
    ("fr", "Les derniers chiffres du chômage en France, s'il te plaît", "month", ["chômage"]),
    ("fr", "Combien coûte le ticket de métro à Paris en 2026 ?", "year", ["ticket", "métro"]),
    ("fr", "Où en est le projet de loi sur la fin de vie cette semaine ?", "week", ["fin de vie"]),
    ("fr", "Quel temps de trajet en RER B ce matin, il y a des perturbations ?", "day", ["rer"]),
    ("fr", "Le taux de l'usure ce trimestre ?", "month", ["usure"]),
    ("fr", "Qui a gagné le prix Goncourt cette année ?", "year", ["goncourt"]),
    ("fr", "Y a-t-il une alerte pollution à Lyon en ce moment ?", "day", ["pollution", "lyon"]),
    ("fr", "Quand a été construit le pont de Normandie ?", None, ["pont de normandie"]),
    ("fr", "Qui a peint Le Radeau de la Méduse ?", None, ["radeau"]),
    ("fr", "Définition de l'entropie en thermodynamique, avec une source", None, ["entropie"]),
    ("fr", "Quelle est la profondeur du lac Léman ?", None, ["léman"]),
    ("fr", "Quelle est la population de la Corse selon l'Insee ?", None, ["corse"]),
    ("fr", "Comment fonctionne une pompe à chaleur air-eau ?", None, ["pompe à chaleur"]),
    ("fr", "Origine du nom de la ville de Lutèce", None, ["lutèce"]),
    ("fr", "Les étapes pour créer une micro-entreprise", None, ["micro-entreprise"]),
    ("en", "What's the latest on the Boeing strike?", "week", ["boeing"]),
    ("en", "Who won the Ballon d'Or this year?", "year", ["ballon d'or"]),
    ("en", "Is the London Underground running normally today?", "day", ["underground"]),
    ("en", "When was the Golden Gate Bridge opened?", None, ["golden gate"]),
    ("en", "Explain how a heat pump works, with a source", None, ["heat pump"]),
    ("en", "Who wrote One Hundred Years of Solitude?", None, ["solitude"]),
]
