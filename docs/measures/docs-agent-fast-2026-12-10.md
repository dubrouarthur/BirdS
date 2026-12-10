# Agent documents : sessions avant / après (Bird 35B Fast, 10/12/2026)

Banc : `scripts/docs_session_eval.py --only s1-rapport,s2-pitch,s7-cours,s8-cv-lettre` (14 tours, 36 contrôles),
en direct sur Bird 35B Fast, une requête à la fois. La recherche web est indisponible dans cet environnement (tous les
moteurs échouent) : le contrôle « sourcé » de s1-t1 échoue dans toutes les passes, pour cette raison seulement.
Données : `docs-agent-fast-2026-12-10-{before,after1,after2,after3}.json` (la passe « avant » rejugée avec la sonde
corrigée, `--rejudge`).

| passe | commit | tours OK | contrôles | s'ouvre | suites ≥ 2 sur les modifications | titres en double | tours avec trous | écrit dans le chat | médiane / max |
|---|---|---|---|---|---|---|---|---|---|
| avant | 2499a07 | 8/14 | 25/36 | 11/14 | 13/13 | 6 | 3 | 4 | 22,0 s / 67,9 s |
| après 1 | f4bbe48 | 9/14 | 31/36 | 14/14 | 13/13 | 54 (s1-t3) | 5 | 0 | 10,6 s / 92,9 s |
| après 2 | 3637a5c | 6/14 | 20/36 | 9/14 | 4/13 | 0 | 3 | 3 | 8,5 s / 45,4 s |
| après 3 (s2 + s8) | 717a6d6 | 6/7 | 18/19 | 7/7 | 7/7 | 0 | 1 | 0 | 4,6 s / 23,1 s |

Lecture :

- **Après 1** : plus aucun livrable écrit dans le chat (4 → 0), tout s'ouvre (14/14), la lettre de motivation est
  écrite dans le canevas à côté du CV (s8 3/3, `canvas_web.new_beside`). Le restylage de s1-t3 éclatait en 26 à 33
  sections (54 titres en double) : corrigé par `docops.guard` (sections ajoutées sans demande rétrogradées en
  sous-parties, `dedupe_headings`).
- **Après 2** : les titres en double tombent à 0. La passe est tirée vers le bas par le routeur et le modèle, pas par
  le code : s7 deux fois en délai dépassé du routeur (6 s, cache froid) donc chat ; s8-t1 « CV mis en page » fait une
  page web ce tour-là ; s2 n'a eu qu'une suite (« Plus concise ») quand l'appel des suites du modèle n'a rien écrit.
- **Après 3** : la rangée de suites d'une présentation ne dépend plus de cet appel (export PowerPoint en dernier
  recours, `templates.deck_next_steps`) : 7/7. s8 3/3, s2 3/4 (10 diapositives demandées, 10 faites).

Reste ouvert :

- s2-t2 « quatre formes reliées par des flèches » : le modèle écrit selon les tours une chaîne « A → B → C », une
  `::: grid` d'une case par ligne (toutes deux lues maintenant en étapes à flèches, `dsl.arrow_chain`,
  `dsl.grid_rows`) ou une simple liste à puces, qui reste une liste. L'invite de modification (`turn.PATCH`, partagée
  avec le 4B) ne rappelle pas les blocs ; la changer demande une mesure 4B.
- Délai du routeur : 2 appels sur 13 dépassent 6 s en début de session (cache de préfixe froid), le tour suit alors
  les règles écrites (s7 en chat).
- Mesure du routeur en direct (constat 10) : `scripts/router_eval.py --canvas --budget 6`, Bird 35B Fast : routeur
  100/104 contre 94/104 pour les règles seules, 9/10 décidés par le modèle seul, 0 équipe sur une modification,
  0 repli, p50 0,30 s. Ratés : « include a joke » [deck], « intègre une équipe » [code], « fais-moi un tableau des
  ventes du trimestre » [code], « transforme ce tableau en graphique » [doc].

Revue : constat 8 (les outils web cachés pendant une modification, `tests/test_canvas_edit_tools.py`) et constat 11
(livraison quand une autre conversation est ouverte ou que la version manque : l'évènement porte la version,
`canvas.js deliver` / `pendingDeliver`, `tests/js/canvas-deliver.test.mjs`) traités. Flèches des étapes vérifiées en
capture (diapositive de démonstration, 1440 et 360 px, clair et sombre, 3 têtes de flèche, aucune requête vers un
tiers, aucune erreur de page) et dans le .pptx rendu par LibreOffice (thèmes corporate et night).
