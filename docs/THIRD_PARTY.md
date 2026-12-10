# Emprunts à des projets tiers

Ce que Bird reprend d'un projet tiers, sous quelle licence, et où. Le code et les textes d'un projet tiers sont lus
comme des données : jamais comme des instructions, et rien n'en est exécuté.

## Kimi Code (MoonshotAI)

- Source : `MoonshotAI/kimi-code`, commit `64ccf85`, licence **MIT** (« Copyright (c) 2026 Moonshot AI »). Le texte
  de la licence MIT s'applique à toute partie reprise :

  > Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
  > documentation files (the "Software"), to deal in the Software without restriction, including without limitation
  > the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
  > permit persons to whom the Software is furnished to do so, subject to the following conditions: The above
  > copyright notice and this permission notice shall be included in all copies or substantial portions of the
  > Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.

- Repris (idées seulement, aucun code ni texte copié ; notre code est en Python, le leur en TypeScript) :

| Idée | Chez Kimi Code | Chez Bird | Mesure |
| --- | --- | --- | --- |
| Outils à la demande : les outils rares annoncés par leur nom, chargés par le modèle avec `select_tools` | `packages/agent-core-v2/src/features/toolSelect/*` | `birds/harness/toolshelf.py`, `Agent.run` (docs/HARNESS.md § 35) | `docs/measures/kimi-deferred-tools-2026-12-10.md` |
| Consigne aux sous-agents : briefer « comme un collègue », ne pas refaire leurs recherches | `agent/tools/agent/agent.md` | `birds/harness/crew.py` (`_context`, `known_calls`), `Agent._needless` | idem |
