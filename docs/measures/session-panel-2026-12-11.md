# Panneau Session et modèle d'environnement : mesures (11/12/2026)

Code : `birds/envs/` (`model.py`, `route.py`, `snapshot.py`), `birds/web/session_web.py`,
`birds/web/static/session-panel*.js|css`. Document : `docs/ENVIRONMENTS.md`. Décision :
`docs/audit/2026-12-11/env-DECISION.md` (lots WP-E1 et WP-E2, parties sans changement Railway).

Ce lot ne change **aucun prompt, aucun routage de modèle, aucun outil** : pas de mesure avant / après sur le modèle.
Le banc des déclenchements n'est pas concerné (aucun fichier du harnais touché). Ce qui est mesuré : la route, la
page, et la fidélité du panneau à un tour réel.

## Route `POST /api/session/state` (locale, `TestClient`, dépôt sur disque, 200 appels)

| Cas | médiane | p95 | octets |
|---|---|---|---|
| conversation sans projet (bloc Environnement) | 3,4 ms | 5,2 ms | 505 |
| projet de 4 versions, relié à GitHub (Environnement + Modifications) | 4,8 ms | 6,5 ms | 1 134 |
| le même, etags déjà tenus (`have`) | 4,8 ms | 7,1 ms | 149 |

L'état du runner (`/healthz`) est en cache (60 s ; 15 s quand il ne répond pas) : au plus un appel sortant par minute
et par instance. **Non mesuré** : le p95 sur une préversion Vercel avec le dépôt Supabase (cible de la décision :
< 300 ms) — à faire au déploiement de test.

## Page (Chromium, `scripts/session_panel_rig.py` + `scripts/session_panel_shots.cjs`)

La vraie application (réponses enregistrées, aucun modèle), un vrai projet de 4 versions dans un dépôt jetable, un
faux runner qui ne répond qu'à `/healthz` comme Bird Runner v10. La conversation est posée dans le stockage du
navigateur ; l'état « au travail » est l'état de la page tel que le flux le laisse (tour en cours, tâche de fond).
La fenêtre du modèle (32 768) est ajoutée à `/api/health` par le script, le serveur enregistré n'ayant pas de
registre de modèles.

- **70 contrôles sur 70**, 0 erreur de console, 0 requête vers une autre origine (CSP stricte tenue : une feuille
  et des modules de même origine, aucun style ni gestionnaire en ligne).
- Conversation simple : pastille montée mais cachée, **0 appel** à la route.
- Ouverture du panneau (clic → blocs visibles, instantané déjà tenu) : **55 à 100 ms** selon la vue (cible < 150 ms).
- 1440 px : rail de 320 px, la conversation passe de 1 440 à 1 120 px ; aucun débordement horizontal ; chaque
  contrôle a un nom ; ■ émet `bird:stop` ; à 1 024 px le panneau devient un tiroir ; Échap le ferme et rend le focus
  à la pastille.
- 390 px : feuille modale (`role="dialog"`, `aria-modal`), un seul bloc ouvert, focus retenu, **toutes les cibles
  ≥ 44 px**, Échap ferme.
- Poids ajouté : 69 714 octets sur disque (6 fichiers), **21,8 ko gzip**, chargés après le premier écran
  (`import()`), rien dans le graphe du premier écran.

Captures regardées (`docs/screenshots/session-panel-2026-12-11/`) : `done-` et `work-` × 1440 / 390 × clair / sombre
× FR / EN, la bande `-tall`, le tiroir `drawer-1024`, les blocs un à un à 390 px, la pastille, l'état « Non
configuré » (`no-runner-*`), la conversation simple (`plain-*`). Corrigé après regard : valeur « Outils » tronquée
au milieu (elle passe à la ligne), nom de tâche répété par sa commande, `+N −M` mal aligné dans « Non publié »,
titre de bloc coupé par un long résumé, phrase de lieu affichée sans ordinateur configuré.

## Un tour réel (Bird 35B Fast, point d'accès du jour, application locale sans runner)

« Crée un petit jeu de morpion jouable dans le navigateur, avec un bouton Rejouer. » — 81 s, 5 étapes
(`todo_write`, `project_write`, `project_read` × 2, `todo_write`).

| Ce que dit le tour | Ce que dit le panneau |
|---|---|
| « index.html modifié · +179 −0 », « Projet créé : 1 fichier, 179 lignes (1 étape dans l'historique) » | Modifications `+179 −0`, « Dernière version · Ajouter le jeu de morpion », « Projet non relié à GitHub » |
| « Non vérifié dans le navigateur (Bird Runner n'est pas configuré) » | Environnement « Calcul · Non configuré », « Bird écrit et relit le code, mais ne l'exécute pas. » |
| carte « Morpion · Code · Version 1 » | Livrables « 1 fichier » : Morpion · Code · v1 |
| `project_read` de `index.html`, deux fois | Contexte « Fichiers lus (1) : index.html · lu 2 fois » |

0 écart sur 4. Pastille : absente avant l'envoi, visible à 7 s (première étape sur le projet), `+179 −0` à 71 s
(capture `live-morpion-1440-light-fr.png`).

Deux défauts trouvés par ce passage réel, corrigés et testés :

1. La pastille apparaissait pendant **toute** réponse en cours d'écriture (premier essai : « Calcul · Non
   configuré » à 1 s sur une question ordinaire). `runOf` ne compte plus qu'un tour qui travaille sur un projet ou
   sur l'ordinateur distant (`tests/js/session-panel.test.mjs`, « an ordinary answer being written is not a run »).
2. L'ouverture automatique attendait un projet déjà créé ; un nouveau projet naît après sa première version : elle
   se décide maintenant sur le travail en cours.

Limite constatée, non corrigée ici : **la part du contexte est une estimation** dès que le tour utilise des outils.
L'événement `usage` additionne les prompts de toutes les générations (40 451 jetons pour 6 générations sur ce
tour) ; le panneau en montre la moyenne, marquée « ≈ ». De plus, dans ce lancement local, l'événement nommait le
profil par défaut (`model_id: bird-s-4b`, fenêtre 8 192) alors que le sélecteur affichait Bird 35B Fast : d'où
« ≈ 82 % » au lieu d'environ 21 %. À corriger à la source (boucle de travail) : émettre
`usage.context = {used, window}` — le panneau le lit déjà et affiche alors la valeur exacte, sans « ≈ ».

## Tests

`tests/test_envs_model.py`, `tests/test_envs_route.py`, `tests/test_envs_snapshot.py`,
`tests/test_session_panel_web.py` (dont `tests/js/session-panel.test.mjs`, 14 cas) : voir le compte rendu du lot.
