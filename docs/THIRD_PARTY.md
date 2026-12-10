# Code et idées tiers

Ce que Bird reprend de projets tiers : code copié (avec son en-tête de licence d'origine) ou idée portée (écrite pour
Bird, sans code copié). Chaque entrée renvoie aux fichiers concernés.

| Projet | Licence | Repris | Où dans Bird |
| --- | --- | --- | --- |
| Kimi Code (Moonshot AI) | MIT | Idée : les images (captures, rendus) rendues au modèle **dans le résultat d'un outil**, nativement, et non seulement sur le message de la personne (`inToolResult: "native"` de leur couche de protocole). Aucun code copié : port en Python, écrit pour Bird, avec un budget d'images et des data URL seulement. | `birds/harness/toolresult.py`, `birds/harness/chatroute.py` (`openai_messages`, `tool_image_budget`), `birds/canvas/pagecheck.py` (`look`, `exchange`) ; mesure `docs/measures/kimi-tool-images-2026-12-10.md` |

Licence MIT de Kimi Code : « Permission is hereby granted, free of charge, to any person obtaining a copy of this
software… » ; le texte complet accompagne leur dépôt. Une reprise de code (et non d'idée) recopierait ce texte dans
l'en-tête du fichier repris.
