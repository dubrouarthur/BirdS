# Systèmes — audit 4 (03/12/2026) : mesures avant / après

Jeu fixe : `scripts/trigger_bench.py` (banc des déclenchements), les reproductions de l'audit (rejouées en tests),
la démo (`scripts/serve.py --demo`, port 9604) à 1280 et 360 px, clair et sombre. Aucun appel au modèle en ligne.

## Routage (indice, le modèle décide en ligne)

`birds/canvas/intents.py` `_WEB` : une petite application nommée par ce qu'elle fait (« mini-app », « minuteur »,
« chronomètre », « Pomodoro », « timer ») ouvre le canevas de code. 11 cas ajoutés au banc (5 à ouvrir, 6 à ne
jamais ouvrir : la méthode Pomodoro expliquée, « mets un minuteur de 10 minutes », « j'ai chronométré… »).

| Banc | Avant (nouveaux cas, ancien code) | Après |
| --- | --- | --- |
| `canvas` | 162/167 (5 manqués / 39, 0 faux / 128) | 167/167 |
| Total | 14 555/14 560 | **14 560/14 560** |
| Total des cas existants | 14 467/14 467 | 14 467/14 467 (aucune régression) |

## Démo : jamais d'impasse

| Cas | Avant | Après |
| --- | --- | --- |
| « Crée une mini-app minuteur Pomodoro » | intro générique « Je suis Bird… », sans canevas ni puce | page dans le canevas (v1), 3 puces |
| Intro générique (« Bonjour ») | « Essayez un exemple… » sans puce | 3 puces (site web, présentation, mini-app), chacune ouvre le canevas (test) |
| Retouche que la démo ne sait pas scripter (« Ajoute un graphique des trajets par mode ») | texte de limite, aucune suite | 2-3 puces qui font chacune une nouvelle version (test) |

Captures : `scratchpad/audit4/systems/{intro,miniapp,decklimit}-{1280,360}-{light,dark}.png`.

### Revue adverse (même jour)

| Constat | Avant | Après |
| --- | --- | --- |
| « Crée un minuteur dans Excel », « … Pomodoro dans Google Sheets », « … dans Notion », « chronomètre en PDF » | canevas de code ouvert (les noms de minuteur étaient dans `_WEB`, sans veto) | aucun canevas : ces noms passent dans `_PAGE_FAMILY`, qui se tait quand un outil ou un fichier est nommé |
| Banc `canvas` (cas de la revue ajoutés, code du constructeur) | 167/171 (4 faux) | **176/176** (+5 cas : 3 à ne jamais ouvrir en anglais, 2 à ouvrir) |
| Total du banc | 14 608/14 612 | **14 657/14 657** |
| Puce d'intro « Une mini-app » (« minuteur Pomodoro ») | page d'exemple « Essayer / Clics : 0 » titrée Pomodoro | « Crée une mini-app calculatrice » : la calculatrice du kit, qui calcule (test) |
| Puce d'intro « Un site web » (« landing page pour une boulangerie ») | même page d'exemple « Clics : 0 » | « Crée un site vitrine pour une boulangerie » : la vitrine du kit (test) |
| Anglais : « Create a calculator mini-app », « Make a stopwatch » | pas de canevas | canevas de code (parité) |

Captures : `scratchpad/audit4/systems-review/`.

## Systèmes

| Constat | Avant | Après |
| --- | --- | --- |
| Mémoire : « mémoire désactivée » pendant la passe du modèle | notes réécrites : `['m6XGXKZiQgyVQ', 'mperso1']` | aucune note, 204 `X-Bird-Memory: conflict` |
| Mémoire : note saisie pendant la passe | perdue | gardée ; la passe est abandonnée |
| Mémoire : usages comptés pendant la passe | remis à l'ancienne valeur | jamais en recul (max) |
| `fetch_bytes` face à un serveur qui égrène ses en-têtes (timeout = 3 s) | tenu 89,0 s | 6,0 s (2 × délai) |
| Hôte A + AAAA (OVH), sans sortie IPv6 | une seule adresse essayée : l'IPv6 → échec | IPv4 d'abord, puis chaque adresse validée |
| `/api/title` après le plafond du jour | 10 appels au modèle de 8 000 caractères | 0 sans ticket ; 1 par tour admis, 600 caractères |
| `/api/endpoint/test` (modèle hébergé) | 20/min (limite générale) | 3/min par réseau |
| `accounts.Window` après 5 001 clés | toutes les fenêtres remises à zéro | une clé pleine reste pleine ; /64 = une clé |
| Export du compte, magasin en panne au milieu | 200 + JSON tronqué invalide | JSON valide marqué `incomplete`, toast « Export incomplet » ; panne d'emblée : 502 propre |
| Brouillon du Studio en échec | 1 message débité | rendu (compte ou magasin partagé) |
| Bird local : cours d'actions et d'indices, ligne Marchés du brief | indisponibles (pas de clé) | relais `POST /api/quote/relay` (jeton, limites) |
| `stop_previous_vllm` | tue tout processus dont la commande contient « vllm serve » | seulement le vLLM de Bird (pid, venv) et ses moteurs |
| `pytest -n 6 tests/test_web.py`, 5 passages | échecs intermittents des tests de l'installateur | 0 échec de l'installateur (un échec de chrono sur `rich.test.mjs` sous charge, hors périmètre) |
| Courses après `search.reset_state()` | compteurs `{'ok': 1}` 0,7 s après | `{}` |
