# Échanges parfaits — ancrage et citations (02/12/2026)

Zone « grounding-citations » de l'audit « les échanges avec Bird doivent être parfaits ». Huit défauts confirmés sur
le code réel et sur les réponses enregistrées du vrai modèle (`docs/measures/local-practical-2026-11-28.json`).

Mesures sans modèle ni réseau, sur des jeux fixes :

- `scripts/bench_exchange_grounding.py` (familles `grounding_*` de `scripts/trigger_bench.py`) ;
- `scripts/measure_grounding.py`, lancé sur l'arbre d'avant (`git archive HEAD` de `e80f939`, `--tree`) puis sur
  celui d'après : mêmes cas, mêmes fonctions du harnais ;
- les 36 réponses enregistrées du modèle (before12, after12, verify12).

## Avant / après

| Mesure (jeu fixe) | Avant | Après |
|---|---|---|
| Réponses ordinaires remplacées par « Je n'ai pas modifié la présentation… » quand un canvas est ouvert (12 cas) | 9/12 (75 %) | **0/12** |
| Fausses annonces de modification d'un canvas détectées (6 cas) | 6/6 | 6/6 |
| Réponses pratiques citant un fichier réécrites en « Je n'ai pas modifié X » (6 cas) | 5/6 (83 %) | **0/6** |
| Annonces de Bird sur un fichier non écrit détectées (4 cas) | 3/4 | **4/4** |
| Phrase passive anglaise (« settings.py is updated… ») | remplacée, **en français** | gardée telle quelle |
| Questions sur le présent qui déclenchent une recherche, routeur coupé (10 cas) | 0/10 | **10/10** |
| Faux déclenchements sur les questions qui n'en ont pas besoin (10 cas) | 0/10 | 0/10 |
| Faux déclenchements sur les 875 « non » des autres familles du banc | — | 2/875 (« combien vaut l'ether en ce moment ? », « est-ce qu'il pleut à Brest en ce moment » : un outil de données y répond, ce qui coche déjà la recherche) |
| `needs_web` du routeur utilisé dans le chat | non (calculé puis ignoré) | oui : élément « recherche web » du plan, rappel unique avant la réponse |
| Citations : réponses dont chaque marque [n] pointe vers la page qui contient la phrase (7 cas R27, pages passées par `guard.wrap_untrusted` comme en production) | **0/7** | **7/7** |
| Réponses enregistrées montrant une ligne de références écrite par le modèle (36) | 14 | **0** |
| … dont une ligne qui nomme un outil (« [1] réponse de l'outil find_places ») | 2 | **0** |
| Banc des déclenchements (`trigger_bench.py`) | 6904/6904 | 6963/6963 (59 cas ajoutés, aucune régression) |

Le 0/7 « avant » sur les citations confirme le défaut n° 3 : en production, chaque `read_page` arrive au modèle
précédé de la note « Donnée externe… », et `source_texts` ne retrouvait aucune page ; l'attribution automatique ne
tournait jamais que pour la fiche d'entité.

## Ce qui a changé

1. **Canvas ouvert** (`birds/canvas/turn.py`, `birds/web/backends.py`). La vérification « changement annoncé mais pas
   fait » ne joue que sur un tour de modification : plan canvas `patch` / `direct` / `reopen`, ou mots qui modifient
   l'élément ouvert (`intents.edit_ask`). `CHANGE_CLAIM` ne compte plus que les annonces de Bird (« j'ai ajouté »,
   « I've updated ») ou sur le livrable (« la présentation a été mise à jour »), une réponse qui s'ouvre sur « C'est
   fait » et « voici la nouvelle version » ; plus jamais « est », « a été », « done » ou « c'est fait » au milieu
   d'une phrase. Une vraie fausse annonce ne remplace que sa phrase (`turn.without_claim`) : le reste de la réponse
   reste.
2. **Fichiers** (`birds/harness/agent.py`). `unmade_claims` ne tourne que sur un tour de fichiers (`file_turn` :
   demande de modification, pièce jointe, fichier nommé dans une demande qui n'est pas une question, ou `read_file`
   dans le tour) et ne compte que les annonces de Bird (« je l'ai intégré », « I've updated », « style.css est
   maintenant à jour »). La phrase de remplacement suit la langue du tour (`run.lang`).
3. **Pages lues** (`birds/web/citations.py`). L'URL d'une page est cherchée dans les premières lignes du message
   d'outil, après la note de donnée externe.
4. **Une seule numérotation** (`birds/harness/tools/web.py`, `citations.reconcile`). `read_page` donne au modèle le
   numéro de la page dans le panneau des sources (« Source à citer : [n] », comme fx, météo, fiche d'entité). Après le
   tour, une marque qui désigne la position d'un résultat de recherche devient le numéro de la page lue depuis ce
   résultat.
5. **Réponse écrite depuis les extraits** (`citations.reconcile`). Quand aucune page n'a été lue, le résultat cité
   (ou celui dont l'extrait porte la phrase) devient une source (`"from": "search"`) : le panneau n'est jamais vide
   pour une réponse venue du web, et « [1] » n'apparaît plus en texte brut.
6. **`needs_web`** (`birds/harness/agent.py`, `birds/harness/plan.py`). Quand le routeur dit `needs_web` sur un tour de
   chat (hors document Office, qui relève d'une autre équipe), et que `web_search` est offert, le plan reçoit
   l'élément « recherche web » : la vérification finale existante rappelle une fois au modèle de chercher avant de
   répondre. Routeur coupé : un filet de secours étroit (`plan.asks_now` : question sur le présent, jamais un
   livrable, un « comment » ni l'agenda de la personne).
7. **Pied de références** (`citations.strip_footer`). Les lignes « [n] … », « Sources : … », « Source : [1] » écrites
   par le modèle à la fin de sa réponse sont retirées ; le numéro d'une vraie source reste en ligne sur la dernière
   phrase. Une ligne qui nomme un outil disparaît toujours.
8. **Marques vérifiées** (`citations.reconcile`). Chaque phrase marquée est confrontée à la page citée (chiffres
   présents et un tiers des mots longs, le seuil « faible » de l'équipe) ; si une autre page la porte, la marque est
   corrigée, sinon retirée ; un numéro qui ne désigne rien est retiré. Les phrases non marquées sont attribuées même
   quand d'autres le sont.

## Limites connues

- Le bac à sable n'atteint pas le modèle : le gain de la consigne « Source à citer : [n] » de `read_page` sur le
  comportement réel du modèle reste à mesurer en évaluation live (cas R27 sur le vrai modèle).
- Quand la recherche n'est pas offerte, la réponse à une question sur le présent ne dit pas encore la date de ses
  connaissances (prompt à mesurer en live avant d'être changé).
