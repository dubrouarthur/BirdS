# Bird AI Studio — passe de fluidité (02/12/2026)

« Encore très poussif » : le serveur répondait déjà en 2 à 30 ms par point d'entrée ; la lenteur venait du rendu
(le *Tester* reconstruit 241 fois par tour, le Markdown de chaque tour refait à chaque morceau, le focus perdu),
de deux pièces cassées (interrupteurs invisibles, menu de l'agent rogné) et de la friction (formulaire vierge,
dialogues, enregistrement manuel, outils MCP décochés). Méthode et scripts identiques avant / après, Chromium sans
tête, serveur de démo, faux serveur MCP `tests/fixtures/fake_mcp.py` (SSE + jeton).

- Avant : le dépôt principal (Studio d'origine), `scripts/serve.py --demo --port 9791`.
- Après : cette branche, `--port 9781`.
- `scripts/studio_perf.js` (flux simulé dans la page : 241 morceaux de ≈ 4 caractères toutes les 12 ms, 8 tours ;
  frappe à 360 px avec 2 800 caractères de consignes, 120 touches).

## Tester (flux simulé)

| Tour | Mise en page + style avant | après | Tâches > 50 ms avant | après | Saccades avant | après | Flux / à l'écran avant | après |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 261 ms | 98 ms | 1 (61 ms) | 0 | 3 | 0 | 3,35 / 3,37 s | 3,50 / 3,52 s |
| 2 | 343 ms | 77 ms | 0 | 0 | 0 | 1 | 3,27 / 3,29 s | 3,31 / 3,31 s |
| 3 | 347 ms | 90 ms | 0 | 0 | 0 | 1 | 3,25 / 3,26 s | 3,57 / 3,58 s |
| 4 | 492 ms | 86 ms | 0 | 0 | 0 | 4 | 3,25 / 3,26 s | 3,31 / 3,32 s |
| 5 | 619 ms | 110 ms | 1 (70 ms) | 0 | 1 | 2 | 3,54 / 3,54 s | 3,55 / 3,56 s |
| 6 | 501 ms | 120 ms | 0 | 0 | 0 | 2 | 3,34 / 3,34 s | 3,33 / 3,34 s |
| 7 | 936 ms | 114 ms | 0 | 0 | 4 | 0 | 3,87 / 3,89 s | 3,21 / 3,21 s |
| 8 | 1 200 ms | 115 ms | 0 | 0 | 1 | 1 | 3,99 / 4,01 s | 3,20 / 3,21 s |

Avant, le coût croît avec l'historique et finit par ralentir le flux lui-même (les minuteries du flux simulé
attendent le fil principal : 3,99 s au tour 8 pour 241 × 12 ms) ; après, il reste plat (77 à 120 ms) et l'écran suit
le flux à 10 ms près. Les saccades (0 à 4 par tour) sont du même ordre avant et après dans ce navigateur sans tête : à
revoir sur un vrai appareil. Pendant un flux (tour 4), remonter le fil : avant ramené à 1 437 px, après 0 (il reste) ;
une réponse sélectionnée : avant 0 caractère, après 905 (gardée).

Une première mesure, avec `Date.now()` côté Playwright (avant le passage à `performance.now()` dans la page) et avant
`content-visibility` et le pas de 32 ms, donnait 144 à 272 ms par tour : ce sont ces deux derniers changements qui
ont fait passer sous 150 ms.

## Frappe (360 px, 2 800 caractères)

| | Avant | Après | Cible |
| --- | ---: | ---: | ---: |
| Mutations DOM par touche (médiane) | 4 | 0 | ≤ 1 |
| Gestionnaire, p95 | 0,6 ms | 0,2 ms | < 0,3 ms |
| Gestionnaire, max | 1,7 ms | 0,3 ms | < 4 ms |

## Ouverture et chat

| | Avant | Après |
| --- | ---: | ---: |
| Clic Studio → liste peinte, 12 agents (5 ouvertures) | 64, 14, 23, 9, 27 ms | 87, 25, 8, 15, 13 ms |
| Chat sans agent : requêtes Studio | 5 (pick, data, lib, i18n, `/api/studio`) | 5 (pick, data, lib, chip-i18n, `/api/studio?library=1`) |
| Chat sans agent : octets Studio (transférés) | 22,0 ko | 22,8 ko |
| `studio.css` dans `first-screen.css` | oui | non (studio-chip.css, 2,2 ko gz) |
| Premier mot du *Tester* en démo | ≈ 750 ms | < 350 ms (test) |

La première ouverture après coup (87 ms) charge `studio.css` ; les suivantes sont sous 30 ms.

## Parcours

| | Avant | Après |
| --- | ---: | ---: |
| Du chat à un agent testé et utilisé (ordinateur) | 31 clics + 9 champs | 4 clics (e2e : ≤ 5) |
| Agent utile avec un outil MCP, depuis le chat | 9 clics hors URL et jeton | 6 (Studio, modèle, Avancé, + serveur, « Ajouter à l’agent », Utiliser) |
| Brouillon après rechargement | perdu | repris, sur son adresse |
| Focus après Publier, bascule de volet, dialogue | `BODY` | le bouton, l'onglet, le déclencheur |

## Tests

- `tests/e2e/studio.spec.js` : 4 configurations (1440 clair FR, 1440 sombre EN, 360 clair FR, 360 sombre EN),
  158 vérifications, « all good ».
- `tests/js/studio.test.mjs` : 16 tests ; `tests/test_studio.py` : 53 tests.
- `scripts/studio_draft_eval.py` (script) : schéma 100 %, outils 100 %, aucun serveur inventé 100 %, injection 100 %.
- `scripts/trigger_bench.py` : 6 904 / 6 904.

Captures regardées : `studio2/after/` du bloc-notes de la session (liste, modèles, espace de travail, Avancé, MCP sur
place, Tester en flux, historique et diff, menu de l'agent) à 1440 clair, 1440 sombre et 360.

## Revue (02/12/2026, second passage)

| | Avant la revue | Après |
| --- | --- | --- |
| Échap dans un champ de l'espace de travail | quitte le Studio pour le chat | lâche le champ, le volet garde le focus |
| Échap pendant une réponse de *Tester* | quitte le Studio | arrête la réponse |
| *Améliorer* en démo (« plus formel et ajoute la météo ») | nom, consignes et amorces remplacés par la phrase | agent gardé, règle ajoutée, météo ajoutée |
| *Améliorer* quand le modèle échoue | agent remplacé par le script | 502 `draft_failed`, agent intact |
| `_scrub` sur « Ne demande jamais de mot de passe ni de clé API » | « … de mot de clé » | inchangé |
| `/api/studio/draft` avec `BIRD_ACCESS_CODE`, sans code | 200, modèle appelé | 401, modèle non appelé |
| Brouillons au-delà du quota du jour (2 messages) | illimités (10/min) | 200, 200, 429 `quota_reached` |
| Modèle ouvert puis quitté 3 fois | 3 brouillons « Comptes rendus » | aucun |
| Focus après une amorce de *Tester* / *Améliorer* / *Utiliser* (1440) | `BODY` / `BODY` / `BODY` | la case de test / la case *Améliorer* / la saisie du chat |
| Nom de l'agent à 360 px | ≈ 98 px (« Rédacteu… ») | 320 px, sa propre ligne |
| Premier champ à 360 px | < 200 px | 216 px (la ligne du nom ; seuil e2e 230) |
| *Suivant* du navigateur après *Retour* | `#studio` affiché sur le chat | la liste, puis l'agent |
| Refreshs MCP en arrière-plan d'une liste ancienne | un fil par tour, une heure durant | un à la fois, une minute de pause après un échec |
| `draft_eval`, *Améliorer* garde l'agent (7 cas) | 0 % | 100 % |

e2e : 4 configurations, 206 vérifications, « all good » (ports libres choisis par le script). `tests/test_studio.py` :
59 ; `tests/js/studio.test.mjs` : 17. Captures regardées : `studio3/e2e/` et `studio3/shots/` (agent vierge et
« Nom requis », modèles repliés en grille, bandeau du brouillon dépassé, *Améliorer* en diff) à 1440 clair et 360
sombre.
