# Unsloth Studio : ce que Bird a déjà, ce qui manque — 10/12/2026

Source : la liste de fonctions publique d'Unsloth Studio (README et documentation `unsloth.ai/docs`, pages Studio,
Chat, Sandboxing, Data Recipes). **Idées seulement** : l'interface de Studio est sous AGPL-3.0, aucun code, texte ni
dessin n'en est repris ; tout ce qui est ajouté ici est écrit pour Bird.

| Fonction (Unsloth Studio) | Dans Bird | Où | Écart |
|---|---|---|---|
| Appels d'outils fiables, « auto-réparés » | Oui | `birds/harness/repair.py` (appels illisibles récupérés, noms d'outils inventés résolus, arguments renommés), routeur à sortie structurée | — |
| Exécution de code en bac à sable | Oui | `run_python` sur le Bird Runner (`birds/harness/runner.py`) ; mode sécurisé isolé par l'OS (`docs/SECURE_MODE.md`) | Pas de niveaux « faible / élevé » visibles : Bird n'a qu'un niveau, isolé |
| Recherche web privée qui lit les pages | Oui | `web_search` + `read_page` côté serveur derrière le garde d'egress, CSP stricte | — |
| Recherche approfondie | Oui | `birds/harness/research.py`, `research_report.py` (plan, lectures, citations vérifiées, rapport plein écran) | — |
| **Compaction automatique / contexte glissant** | **Partiel → fait** | Avant : coupe à hystérésis + note extractive (`history.py`), sans appel au modèle, sans signe dans l'interface | **Ajouté** : faits retenus par le modèle et vérifiés (`compaction.py`), badge « Contexte résumé » ; 2/16 → 15/16 réponses justes sur 16 questions (`compaction-2026-12-10.md`) |
| RAG sur fichiers (PDF, DOCX, CSV…) | Oui | `read_file`, API `documents/ask` citée (`birds/web/api_docs.py`), tableurs et documents du canevas | Pas d'index persistant sur un grand dossier (hors mode sécurisé) |
| Vision | Oui (35B) | `birds/harness/vision.py`, images lues par Bird 35B | — |
| Voix : synthèse | Oui | « Lire à voix haute », voix de l'appareil seulement (`personal.js`) | — |
| Voix : dictée (speech-to-text) | Non | — | Candidat : dictée sur l'appareil (API du navigateur hors ligne quand elle l'est), jamais d'envoi audio à un tiers |
| API compatible OpenAI | Oui | `/api/v1/chat/completions` (`birds/web/api_v1.py`), console API, clés | — |
| Profil « lean » pour petits contextes | Partiel | Bird local mesure le contexte et la vitesse du serveur (`capacity.py`) : niveaux de réflexion permis, budget d'historique borné, Hirondelle sans contrôles (`reflexion.lean`) | Pas de version courte des instructions système ; la compaction par faits réduit déjà le besoin (2 000 jetons : 0/16 → 15/16) |
| Paramètres d'inférence réglés par modèle | Oui | profils de `birds/harness/models.py` (gabarit, réflexion, effort) | — |
| Brancher un fournisseur (vLLM, llama.cpp, Ollama…) | Oui | Bird local : vLLM, llama.cpp, Ollama lus par `capacity.read_context` | — |
| Export GGUF | Oui (distribution) | `install.sh` / `install.ps1` téléchargent le modèle, `docs/LOCAL.md` | Pas d'export depuis l'interface (Bird n'entraîne pas côté utilisateur) |
| Accès depuis d'autres appareils (LAN, HTTPS) | Non, par choix | Bird local n'écoute que 127.0.0.1 (`docs/LOCAL.md`) | Voulu (sécurité par défaut) ; le mode en ligne couvre le téléphone |
| Comparer deux modèles côte à côte | Non | Sélecteur de modèle, bascule automatique (`docs/MODELS.md`) | Candidat : « Comparer » une réponse 4B / 35B (deux versions dans le même tour, déjà paginées) |
| Data Recipes (jeux de données depuis PDF/CSV) | Interne | `birds/synth/` (données d'entraînement, outils du dépôt) | Pas de fonction pour les utilisateurs ; hors cœur de Bird |
| Pilotage du navigateur / de l'ordinateur | Mode sécurisé seulement | `docs/SECURE_MODE.md` | Voulu : seul le mode sécurisé touche l'ordinateur |
| MCP | Oui | « Studio et MCP » (`studio*.js`, serveurs MCP en ligne) | — |

## Fait dans cette session

1. **Faits retenus par le modèle dans les longues conversations** (compaction) : appel court et vérifié par bloc de
   tours retirés, gardé en cache pour ne pas casser le cache de préfixe ; badge « Contexte résumé » (FR/EN, clair/sombre,
   360 px et bureau). Mesuré en live sur Bird 35B.

Non fait (pour plus tard, dans l'ordre) : dictée sur l'appareil ; « Comparer » deux modèles sur une réponse ; version
courte des instructions système pour les très petits contextes (à mesurer contre la compaction).

---

**EN summary.** Bird already covers most of Unsloth Studio's chat features (repaired tool calls, sandboxed code on the
Bird Runner and an OS-isolated secure mode, server-side web search that reads pages, deep research with checked
citations, document Q&A, vision on 35B, on-device read-aloud, OpenAI-compatible API, per-model inference profiles,
local providers, GGUF download). The weak spot was long conversations: dropped turns were summarised extractively
only, with nothing shown to the person. Added: model-written facts for each dropped block, checked in code against the
turn they cite, cached per block (prefix cache kept), plus a quiet « Context summarised » badge. Live on Bird 35B, 16
probes over 8 long conversations: correct answers 2/16 → 15/16 (6k history budget) and 0/16 → 15/16 (2k), for about
+90 context tokens per conversation and one ~0.4 s call per block. Not done: on-device dictation, side-by-side model
compare, a shorter system prompt for tiny contexts. Unsloth's AGPL UI was not copied; ideas only.
