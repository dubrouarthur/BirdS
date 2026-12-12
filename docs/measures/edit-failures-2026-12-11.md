# Modifications refusées en boucle, jeu qui démarre perdu : cause, correctifs, mesures (11/12/2026)

Signalement du propriétaire (production, modèle « Bird 35B Fast », « crée un mini jeu en 3d un mini gta… », projet
« Mini GTA 3D », `index.html` d'environ 232 lignes) : la vue de travail montrait en boucle « A lu index.html » puis
« Modification non appliquée : index.html » / « L'outil a répondu par une erreur : rien d'autre n'a été fait. », au
moins 4 fois la même modification (`edits: [{"old": " for (let i = -2; i < 14; i++) {", "new": " for (let i = 0; i < 6;
i++) {"}]`), sur une carte titrée « serveur MCP · avec votre accord » ; le jeu livré affichait COLLISION au départ,
vitesse 0.

## 1. La cause, avec ses preuves

Journal d'audit de production (Vercel, requête `sd6dt-…`, relevé à 20:49 UTC par l'agent précédent ; les longueurs
sont celles que `guard.short_args` journalise) :

| Heure (UTC) | Appel | Arguments (caractères) | Résultat |
| --- | --- | --- | --- |
| 20:45:00 | project_write index.html | content ≥ 301 | écrit |
| 20:45:36, 20:45:55 | check_page | checks 301 | 31,6 s puis 15,7 s |
| 20:45:58 | project_edit | edits **88** | `edit_failed`, **239** caractères rendus au modèle |
| 20:46:00 | project_read | **from_line 2, to_line 2** | une seule ligne relue |
| 20:46:02 | project_edit | edits **88** | `edit_failed`, **239** |
| 20:46:04 | project_edit | edits **84** | `edit_failed`, **239** |
| 20:46:06 | project_read | from_line 2, to_line 2 | 240 caractères |
| 20:46:46 | project_edit | edits 164 | appliquée |

Ce que ces nombres établissent (recalculé ici avec le code de `01b2f3d`, `guard.wrap_untrusted` en français) :

- `edits` = 88 est exactement `[{"old": "  for (let i = -2; i < 14; i++) {", "new": "  for (let i = 0; i < 6; i++) {"}]`
  (2 espaces) ; 84, la même chose sans espace. Le modèle n'a changé que l'indentation entre ses essais.
- Les 239 caractères rendus au modèle correspondent à **deux messages seulement** de l'ancien `exactedit` :
  « `old` matches **4** times (lines NN, NN, NN, NNN): add a line of context… » (4 occurrences, trois numéros à deux
  chiffres et un à trois) ou « `old` is not in the file, but `new` already is: this change looks done already. Read
  the file (project_read) to check before editing again. ». Un vrai « introuvable » montre les lignes proches et fait
  au moins 298 caractères ; 2 ou 3 occurrences donnent 232 / 237. Le journal ne garde pas le texte : les deux restent
  possibles. La boucle `for` réécrite à l'identique 4 fois (rangées de bâtiments, de rues, de voitures) est la plus
  probable : le modèle venait d'écrire le fichier.
- **Dans les deux cas l'erreur ne montrait aucune ligne du fichier** et ne donnait aucun moyen de désigner une des
  occurrences ; la seconde affirmait même « déjà fait » et renvoyait relire le fichier. Le modèle a relu (une seule
  ligne, la 2), renvoyé le même appel avec une autre indentation (qui ne change rien : la correspondance exacte est
  une sous-chaîne), et au 3e échec la consigne STOP disait encore « read the file again (project_read) ». La page,
  elle, n'avait que « rien d'autre n'a été fait » sous une carte « serveur MCP » (le texte du serveur distant).
- Le jeu démarrait sur COLLISION parce que la voiture était placée dans un obstacle ; aucune vérification ne le
  voyait : les vérifications du modèle appuyaient sur des touches puis attendaient un texte (« COLLISION ») déjà
  présent au chargement, donc réussies quoi que fassent les touches.

## 2. Ce qui change (fichiers de ce lot)

- `birds/canvas/exactedit.py` (agent précédent, revu) : plusieurs occurrences → chaque occurrence montrée avec sa
  ligne avant / après, numérotée, et l'argument qui tranche : `"line": N` (ou `replace_all`). Une ligne citée entière
  une seule fois parmi des lignes plus longues qui la contiennent est celle visée. « `new` déjà présent » → la ligne où
  il est ET les lignes les plus proches de `old` ; plus jamais « c'est déjà fait, relisez ». Chaque erreur dit : « The
  file has not changed: do not read it again. ». Indentation tabulation / espaces réécrite à celle du fichier.
- `birds/web/codegit_tools.py` : `line` dans le schéma de `project_edit` (entier ≥ 1) et dans sa description.
- `birds/canvas/work.py` : la même erreur une 2e fois sur la même version du projet → « reading the file again cannot
  give another result » ; la consigne STOP (3e) ne renvoie plus relire ; la 5e fin du tour (« stuck »). **Ajouté dans
  ce lot** : la même vérification échouée (mêmes problèmes) après chacune de plusieurs modifications différentes →
  note à la 3e (« ces changements n'atteignent pas la cause : change d'approche »), fin du tour (« no_progress ») à la
  6e. Cas vu en mesure (mb1 ci-dessous) : la voiture reculée de 16 unités, 15 fois, sans rien changer à l'échec.
- `birds/canvas/acceptance.py` : le texte de la page **au chargement, sans aucune entrée**, est donné avec chaque jeu
  de vérifications (« Page text at load, before any input: … A page must not open on an end or a failure… ») et une
  vérification qui agit puis attend un texte déjà là au chargement n'est plus une réussite (« proves nothing »).
- `birds/web/backends.py` : la carte d'un outil du projet de Bird n'est plus celle d'un serveur distant : la vraie
  raison (`project_errors.explain`), « avec votre accord » seulement si la personne a été sollicitée.

### Sans changer Bird Runner

Le correctif de l'agent précédent dans `deploy/runner/check_page.cjs` (faits `text_before` / `text_at_start` lus
juste avant la première étape) est **retiré** (fichier remis à `01b2f3d`) : le runner de production ne peut pas être
redéployé maintenant. Le même fait vient côté serveur, avec le runner v10 tel qu'il est :

1. une vérification du modèle qui ne fait qu'attendre montre déjà la page sans entrée : son `text_after` est pris ;
2. sinon le harnais envoie **seule**, après celles du modèle, une vérification à lui (`AT_LOAD_CHECK` : une attente,
   aucune attente de résultat) et lit son `text_after` ; seulement s'il reste un appel sur les `ROUNDS`.

Ce qui est perdu par rapport au fait lu dans le runner : le texte est coupé à 240 caractères (`text_after` du runner),
sans les valeurs des champs ni le titre ; il est lu environ une seconde après le chargement (ou après les attentes de
la vérification du modèle), pas juste avant la première étape de chaque vérification ; sur une page lourde dont les
vérifications occupent déjà les 3 appels, **aucun fait** ; un appel de plus au runner (quelques secondes) sur une page
légère. Un runner qui enverra ses propres faits (version future) est lu en premier.

Deux essais écartés, mesurés sur le runner seul (sans modèle, page `after2` ci-dessous, 4 vérifications) : la sonde
ajoutée **dans** le premier appel (en dernier : jamais jouée faute de temps, mesure ma1 ; en premier : 5 vérifications
dans 15 s, **0 jouée** sur 2 essais contre 4/4 sans sonde). Le runner partage le temps d'un appel à parts égales : une
vérification de plus prive toutes les autres.

## 3. Mesures

Banc : modèle Bird 35B Fast (un seul créneau, 32k de contexte, partagé avec un autre agent qui mesurait aussi), un
Bird Runner local (code de `deploy/runner/`, `check_page.cjs` de production, Chromium headless). « Avant » = l'arbre
de `01b2f3d` pour les fichiers de ce lot. Huit tours réels en tout : 3 « avant » de l'agent précédent (le 3e
interrompu par sa limite d'usage, écarté), 1 « avant » et **3 « après »** dans ce lot. Les « après » ont tourné avec
la sonde jouée en dernier dans le premier appel (version écartée ensuite, voir ci-dessus) et avec la détection de
l'échec identique déjà en place ; la version finale de la sonde n'a été mesurée que sur le runner seul.

« Jouable » : la page livrée rejouée par nos propres vérifications (`scripts/edit_failures_eval.py`, mêmes contrôles
pour tous) : pas de COLLISION / fin au chargement, et ArrowUp fait réagir la page.

### Demande du propriétaire, tour de création complet (`crée un mini jeu en 3d un mini gta…`)

| Tour | Code | Modifs envoyées | **Modifs refusées** | Vérifs de page | Secondes | Livré | Jouable |
| --- | --- | --- | --- | --- | --- | --- | --- |
| production (propriétaire) | avant | 6 au journal | **3 au journal en 6 s** (≥ 4 vus par le propriétaire) | 6 | — | oui | non (COLLISION au départ) |
| before1 | avant | 3 | 0 | 4 | 161,5 | oui | oui (avancer : vitesse 1) |
| before2 | avant | 13 | 0 | 10 | 584,7 | oui | non (les touches ne font rien) |
| after1 | après | 29 | 0 | 10 | ~470 | non (erreur JS au chargement, fin du tour sur le budget ; le script d'éval a planté au dernier segment) | non |
| after2 | après | 2 | 0 | 3 | 226,6 | oui | oui (avancer ; pas de fin au chargement) |

Temps jusqu'à un jeu jouable livré : avant 161,5 s (1 tour sur 2), après 226,6 s (1 tour sur 2). L'échec de
production (modifications refusées en boucle) **ne s'est reproduit dans aucun tour réel** (0 refus sur 5 tours) : ces
tours ne mesurent pas le correctif lui-même, seulement qu'il ne dégrade rien de visible ; 2 tours par bras ne
départagent pas les temps (écart du même ordre que la variance entre before1 et before2).

### Tour de suite sur la page du signalement (`evals/edit_failures/mini_gta_collision.html`)

La page reconstruite : boucle `for (let i = -2; i < 14; i++)` 4 fois à l'identique, voiture placée dans une voiture
garée. Demande : « Le jeu affiche COLLISION dès le départ… n'en garde que 6. Corrige. »

| Tour | Code | Modifs | Refusées | Vérifs | Secondes | Fin | Page livrée (nos vérifications) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| mb1 | avant | 25 | 0 | 25 | 1 076,8 | budget, 7 segments | **COLLISION au chargement**, la voiture ne bouge pas (départ reculé à z = 392) |
| ma1 | après | 1 | 0 | 2 | **52,0** | réponse | **jouable** : pas de COLLISION, ArrowUp → 9 km/h, score 6 |

Un tour de chaque : le modèle a ici aussi cité la boucle avec son contexte dès le premier essai (0 refus). ma1 n'a
déclenché aucun des nouveaux mécanismes (sa première modification a déplacé les voitures garées) : son gain ne leur
est pas attribuable. mb1 montre la boucle que la nouvelle détection arrête : 24 vérifications de suite au même
échec ; rejouée hors ligne (test ci-dessous), la note tombe à la 3e et le tour s'arrête à la 6e au lieu de la 25e.

### Ce que reçoit le modèle (hors ligne, rejoué sur le cas de production)

4 occurrences, avant : 1 ligne de texte, aucune ligne du fichier. Après (602 caractères) :

    edit 1: `old` matches 4 times (lines 64, 73, 83, 103):
       63  …
       64    for (let i = -2; i < 14; i++) {
       65  …
    ...
    To change one of them, send this same edit with "line": … (for the first one: "line": 64); to change all 4, set
    "replace_all": true. The file has not changed: do not read it again.

et le même appel avec `"line": 83` s'applique (« the match at line 83 was changed »). « `new` déjà là » montre la
ligne où il est et les lignes proches de `old`. La séquence de production rejouée par un modèle scripté
(`tests/test_edit_failures.py`) : 2e refus identique → « reading the file again cannot give another result », 3e →
STOP sans « relire », 5e → fin du tour ; l'erreur suffit pour réussir au 2e appel.

## 4. Tests, lint, banc

- `tests/test_edit_failures.py` (26 tests, 32 cas avec les paramétrages), `tests/test_runner_accept.py` (le jeu qui s'ouvre sur sa collision, joué
  dans Chromium avec le `check_page.cjs` de production), `tests/test_work_qwen.py`, `tests/test_code_path.py` :
  verts, avec les suites voisines (316 tests).
- `ruff check birds tests scripts` : propre. Banc des déclenchements : 38565/38565.
- Suite complète : 12 échecs, aucun dans ce lot (`test_pyfix` ×2, `test_pystate` ×3, `test_tools_mix`,
  `test_tools_reliability` look_at_site, déjà connus ; `test_air`, `test_answers` étiquette de `generate_image`,
  `test_static_css`, `test_web` budget statique : travaux en cours d'autres lots).

## 5. Ce qui reste

- Mesurer en réel la version finale de la sonde (seule, après les vérifications) : 2-3 tours de création.
- Une version de Bird Runner qui lit les faits juste avant la première étape (le correctif retiré de
  `check_page.cjs`, à redéployer quand le runner pourra l'être) rendrait le fait exact et gratuit sur les pages
  lourdes.
- `birds/web/project_errors.py` (autre lot) classe tout message contenant « already is » en « Ce changement est déjà
  présent » : le nouveau message dit seulement que `new` est quelque part et laisse le modèle juger ; la phrase de la
  carte devrait être plus prudente (« le texte de remplacement est déjà présent ailleurs »).
- Re-mesure : `scripts/edit_failures_eval.py --tag <nom>` (tour de suite) ; tour de création :
  `scripts/project_create_eval.py`.
