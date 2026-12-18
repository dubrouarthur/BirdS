# « Partiellement fait » sous une présentation livrée, « null » sur la carte d'inscription (18/12/2026)

## Ce qui s'est passé en production

Compte de test, release 2f633737, « Fais une présentation sur un jardin partagé idéal, avec des images. » : la
présentation est livrée (10 diapositives, 4 images BirdImage, rendu vérifié, 0 défaut), mais la liste de tâches du
modèle (`todo_write`) garde « Construire la présentation PowerPoint » en cours. La page affiche alors « Partiellement
fait : Construire la présentation PowerPoint manque. » sous le fichier livré.

Cause : la liste du modèle est affichée telle qu'il l'a laissée (« the model owns its tasks ») ; rien ne lui demandait
de cocher la dernière tâche. Le harnais ne signalait que le cas inverse (liste complète, fichier manquant).

Même jour, visiteur sans compte : la carte « Continuez avec un compte gratuit » affichait le mot « null » sous son
titre. La ligne courte de l'offre est vide quand l'offre ne donne ni nombre de messages ni crédits ; `replaceChildren`
écrit alors `null` en texte.

## Correctifs

- `agent.py` : quand la réponse est prête, qu'aucun fichier demandé ne manque et que la liste du modèle a encore des
  tâches non cochées, le modèle est renvoyé **une fois** vers sa liste (`agentfirst.TODO_LEFT`, comme `GATE_TODO` de la
  boucle de travail du canevas) : il coche ce qui est fait, ou termine, ou dit ce qui reste, puis redonne sa réponse.
  Pas de renvoi pour une réponse qui pose une question, ni quand un fichier manque (son propre rappel existe déjà).
- `account.js` : les parties vides de la carte sont retirées avant l'affichage (même règle que `activity.js` et
  `canvas-publish.js`).

## Mesures

| | Avant | Après |
| --- | --- | --- |
| Liste du modèle laissée non cochée à côté d'une réponse finie, production (3 présentations avec liste) | 1/3 (« Partiellement fait » faux) | 0/1 (Monaco, ci-dessous) |
| Conversation scriptée (`tests/test_agent_first.py`) : tâche laissée en cours | « Partiellement fait » | renvoyée une fois, cochée, plan final 2/2 |
| Liste cochée, ou réponse qui pose une question | fin du tour | fin du tour, aucun renvoi (2 cas) |
| Carte d'inscription, vrai navigateur, offre sans nombre ni crédits (fixture `account_server.py`, bureau clair et 360 px sombre) | « null » affiché 2/2 | 0/2 |

Production après (release 3732a6bb) : « Fais une présentation sur Monaco avec des images. » (compte de test) — liste
4/4 cochée par le modèle, 4 images BirdImage, aucun dessin, 9 diapositives. La fenêtre de connexion du compte de test
(`BIRD_QA_EMAIL_WINDOW`) s'est refermée avant de rejouer la présentation du jardin avec ce compte.

Suite complète : 22 168 réussis, les 20 échecs connus inchangés ; banc des déclenchements 38564/38567 ; ruff et tests
JavaScript verts.
