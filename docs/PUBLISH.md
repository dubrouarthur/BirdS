# Publier une app créée dans Bird

Un bouton **« Publier »** sur une app construite dans le canevas. Une fenêtre avec au plus trois lignes, chacune
connectée au moment où elle sert :

1. **Mettre en ligne** (Vercel, obligatoire) ;
2. **Garder les données** (Supabase, le compte de la personne ; seulement quand l'app a un plan de données valide,
   `bird.data.json` ; voir « Garder les données » plus bas) ;
3. **Garder le code** (GitHub, facultatif ; réutilise la connexion GitHub existante : un compte déjà connecté
   apparaît connecté tout de suite).

Puis la carte signée **« Ce qui sera publié »**, la progression réelle, la vérification faite par le serveur, la puce
**« En ligne »**, et le bloc **Publication** dans Réglages › Connecteurs.

## La fonction est dormante tant que ses réglages sont absents

Sans `BIRD_VERCEL_CLIENT_ID` **et** `BIRD_VERCEL_CLIENT_SECRET` : aucune route (404 `publish_off`), aucun bouton,
aucun bloc dans Réglages, aucun module au catalogue. La page l'apprend par deux réponses qui existent déjà
(`POST /api/code/project/config` et `GET /api/connectors/catalog` portent `publish: true` seulement quand la fonction
est active) : en production, aucune route nouvelle n'est appelée et rien ne change à l'écran tant que le propriétaire n'a rien réglé.
Testé : `tests/test_publish_web.py` (`test_everything_is_dormant…`, `test_the_app_factory_keeps…`).

| Réglage | Rôle |
| --- | --- |
| `BIRD_VERCEL_CLIENT_ID`, `BIRD_VERCEL_CLIENT_SECRET` | l'intégration Vercel de Bird ; les deux activent la fonction |
| `BIRD_VERCEL_INTEGRATION_SLUG` | le nom court de l'intégration dans l'adresse d'installation (défaut `askbird`) |
| `BIRD_VERCEL_STATE_OPTIONAL=1` | **dangereux, provisoire, jamais durable en production** : accepte un retour sans `state`, sur le cookie HttpOnly seul. L'accord n'est alors plus lié à l'onglet qui l'a demandé (un code obtenu ailleurs pourrait être rattaché au compte d'une personne qui vient de cliquer « Connecter Vercel »). À n'utiliser que le temps de corriger l'adresse d'installation si la sonde montre que `state` ne revient pas ; à retirer ensuite |
| `BIRD_PUBLISH_BETA_EMAILS` | bêta : liste d'adresses séparées par des virgules (casse ignorée). Tant qu'elle est posée, seuls ces comptes connectés voient « Publier » ; pour tous les autres, mêmes réponses que fonction éteinte (404 `publish_off`, pas de bouton, pas de bloc dans Réglages). Absente ou vide : ouverte à tous les comptes |
| `BIRD_PUBLISH_LIMIT` | nombre d'apps par compte (défaut 10, de 1 à 200) : compte tout ce qui n'est pas « retiré du web » (en ligne, à vérifier, publication interrompue), vérifié à la carte **et** à l'exécution |
| `BIRD_PUBLIC_URL`, `BIRD_STUDIO_KEY` | déjà utilisés par GitHub : adresse publique pour le retour OAuth, clé de scellement |

Aucune migration n'est nécessaire : la connexion est un enregistrement scellé du magasin de connecteurs existant
(`public.bird_connectors`, identifiant `publish-vercel`), jamais listé parmi les connecteurs du chat.
Une migration **facultative** est fournie, non appliquée : `deploy/supabase/migrations/20261217100000_publish_quota.sql`
sort l'enregistrement du quota de 20 connecteurs (dans les deux sens). Sans elle tout fonctionne ; l'enregistrement
compte simplement pour un des 20. Le plan
d'accès (`Access`) n'a pas de drapeau « publier » : il demanderait une migration ; la limite passe par
`BIRD_PUBLISH_LIMIT`.

## Étapes à faire une fois par le propriétaire

1. Sur vercel.com, dans l'équipe de Bird : **Integrations Console → Create Integration**, type **intégration
   « Vercel API »** (pas une intégration « native » de marketplace).
2. **Redirect URL**, exactement : `https://<domaine de Bird>/api/publish/vercel/oauth/callback`
   (soit `{BIRD_PUBLIC_URL}/api/publish/vercel/oauth/callback` ; ajouter celle de la préproduction si besoin,
   et `http://127.0.0.1:<port>/api/publish/vercel/oauth/callback` pour un essai local).
3. Permissions demandées : lire et écrire les **projets** et les **déploiements** ; lire l'équipe ou l'utilisateur
   (pour afficher « espace … »). Activer les **jetons de courte durée** si la console le propose.
4. Poser `BIRD_VERCEL_CLIENT_ID`, `BIRD_VERCEL_CLIENT_SECRET` et `BIRD_VERCEL_INTEGRATION_SLUG` sur un environnement
   de test, puis lancer la sonde sur un compte Vercel jetable, **hors de l'équipe de Bird** :

   ```
   .venv/bin/python -I scripts/publish_probe.py --redirect https://<domaine>/api/publish/vercel/oauth/callback
   ```

   Elle parcourt la vraie chaîne (adresse d'installation, échange du code, jeton court, création du projet, envoi
   d'un fichier, déploiement, état, vérification de la page, suppression du projet, retrait de l'installation) et
   affiche chaque inconnue du lot 0 : CONFIRMED / NOT CONFIRMED / TO CHECK BY HAND. Reporter le résultat ci-dessous.
5. Seulement ensuite, poser les réglages en production.

## Comment ça marche

Le contrat est celui de GitHub (`birds/web/codegit_web.py`) : **préparer** rend une carte et un jeton signé valable
10 minutes ; **exécuter** refuse tout ce qui ne correspond plus à la carte.

| Route | Rôle |
| --- | --- |
| `GET /api/publish/config` | fonction active, compte présent, connexion Vercel (nom de l'espace, « Créé par Bird ») |
| `POST /api/publish/status` | la publication d'un projet : en ligne ou non, retard, versions |
| `GET /api/publish/vercel/oauth/start` | ouvre l'accord chez Vercel (nouvel onglet, navigation de premier niveau) |
| `GET /api/publish/vercel/oauth/callback` | échange le code, scelle l'enregistrement, page d'atterrissage sans jeton |
| `POST /api/publish/vercel/disconnect` | `{confirm: true}` : retire l'accès chez Vercel (au mieux) et l'enregistrement |
| `POST /api/publish/prepare` | la carte « Ce qui sera publié » + `confirm` signé (ou `blocked` si une clé est trouvée) |
| `POST /api/publish/run` | publie ; flux NDJSON des étapes réelles `project`, `upload`, `deploy`, `verify` |
| `POST /api/publish/unpublish` | retire l'app du web (carte signée `action: unpublish`) |

- **Compte Bird obligatoire** (401 `account_required`) ; écriture seulement depuis la même origine ; le projet d'une
  autre personne est introuvable (404).
- **OAuth** : `state` signé lié au compte et à un nonce posé en cookie HttpOnly sur le chemin du retour ; un
  changement de compte pendant l'accord arrête tout avant l'échange. `/oauth/start` ne pose ce cookie que pour une
  navigation venue de Bird (`Sec-Fetch-Site` `same-origin` ou absent) : une autre page ne peut pas le planter. Tout
  refus (pas de compte, autre origine, trop d'essais, accord refusé, lien expiré) est dit sur la page de l'onglet,
  dans la langue et le thème de Bird, et la fenêtre « Publier » le reprend (annulé / expiré / non abouti).
- **Fichiers servis tels quels** : chaque déploiement fixe `projectSettings` (`framework: null`, `buildCommand: ""`,
  `installCommand: ""`, `outputDirectory: "."`) pour qu'un dossier `public/` ou un script `build` ne change pas ce
  qui est servi. Si Vercel refuse ces réglages : un arbre simple repart avec `framework: null` seul ; un arbre qui
  contient `package.json`, `vercel.json` ou `public/` n'est pas publié (`vercel_settings`).
- **Adresse attribuée** : Bird attend `READY` **et** `aliasAssigned` avant de lire la page ; `aliasError` arrête
  (`vercel_alias`, la version précédente reste en ligne) ; la lecture est réessayée tant que la page servie n'est
  pas octet pour octet celle envoyée.
- **Autre connexion** : `meta["publish"]` garde l'empreinte de l'installation. Après une reconnexion à un autre
  compte Vercel, « Retirer du web » refuse (`other_connection`, jamais « retirée » sur un 404 avalé) et « Publier »
  repasse par une carte « nouvelle app » qui le dit. Une mise à jour dont le projet a disparu s'arrête
  (`vercel_gone`) : rien n'est créé sans une nouvelle carte.
- **Première publication interrompue** : l'identifiant du projet est gardé dès sa création (état `pending`) ; la
  reprise met à jour ce projet, il compte dans la limite et peut être retiré.
- **Déconnexion pendant une publication** : la fin de la publication relit l'enregistrement et ne réécrit jamais le
  secret scellé ; une déconnexion ou une reconnexion faite entre-temps reste. La liste « Créé par Bird » est tenue
  sous 3000 octets (lignes compactes, les apps retirées les plus anciennes sortent d'abord).
- **Refus 403** : Bird lit `projectSelection` de l'installation (`GET /v1/integrations/configuration/{id}`).
  « Autorisez Tous les projets » (`vercel_scope`) n'est dit que si elle vaut `selected` ; sinon `vercel_forbidden` :
  un refus dont Bird ne connaît pas la raison, dit tel quel. Ce que Vercel répond (statut, code, phrase sans
  identifiant) et tout refus du point de jeton (type de demande, mot d'erreur) vont au journal `birds.publish`.
  D'après la documentation, le jeton rendu par `/v2/oauth/access_token` (échange du code ou `client_credentials`)
  s'utilise tel quel en `Authorization: Bearer`, et `teamId` en paramètre cible l'espace ; elle ne dit pas ce qui
  cause un 403 à la création d'un projet.
- **Jeton** : un refus du jeton de courte durée (`invalid_grant`…) lit « connexion expirée » ; une panne passagère
  du point de jeton lit « Vercel ne répond pas » ; le jeton d'installation n'est réessayé que si Vercel dit ne pas
  connaître ce type de demande.
- **Secrets** : le jeton d'installation est scellé côté serveur (`studio/seal.py`) ; il n'atteint ni le navigateur
  ni le modèle. Les réponses ne portent qu'un nom d'espace et des adresses.
- **Sorties** : uniquement `api.vercel.com` et l'adresse `*.vercel.app` rendue par Vercel pour la vérification, par
  le garde d'egress (hôte exact, https, pas de redirection suivie). Le navigateur ne contacte aucun tiers : la CSP
  est inchangée.
- **Clés dans les fichiers** : toute clé d'allure secrète bloque la publication (pas de jeton signé, 422
  `secret_found` à l'exécution). Les fichiers exécutables demandent une case cochée (409 `ack_required`). Les
  fichiers cachés ne sont pas publiés ; `index.html` est requis.
- **Carte périmée** : nouvelle version du projet, autre nom, autre connexion → 409 `confirm_stale` ; jeton expiré
  ou falsifié → 400 `confirm_invalid`.
- **Vérification** : après le déploiement, le serveur lit la page à son adresse. « En ligne » n'est affiché que si
  elle répond 200 ; sinon l'état est « adresse non confirmée » (jamais « En ligne »). L'adresse affichée est celle
  que Vercel a rendue, jamais une adresse devinée.
- **Continuité** : `meta["publish"]` du projet garde l'adresse, l'état et les versions publiées (30 au plus) ; la
  puce du canevas passe de « Publier » à « En ligne » ou « En ligne · N versions de retard » ; le panneau Session
  affiche « En ligne sur … » ; Réglages › Connecteurs liste « Créé par Bird » et propose « Déconnecter » derrière une
  confirmation.

- **Nouvelle version** : dès que Bird a une version de plus que ce qui est en ligne, la puce dit
  « N versions à publier » (sur une rangée étroite : le pictogramme et le nombre) ; un clic ouvre la carte de la nouvelle version (même projet Vercel, même adresse).
- **Carte « En ligne » dans le chat** : sous la carte de l'app, à chaque tour qui la fait évoluer : l'adresse, le
  retard, et les suites « Publier la nouvelle version », « Ouvrir », « Gérer ». Rien n'est ajouté tant que l'app
  n'est pas en ligne.
- **« Gérer »** : onglet Versions (ce qui est en ligne, « Revenir à cette version » : repasse par la carte signée et
  crée une nouvelle publication de l'ancienne version) et onglet Réglages (adresse, hébergement, « Retirer du web »
  et « Déconnecter Vercel », chacun derrière une confirmation dont « Annuler » reçoit le focus). « Retirer du web »
  supprime le projet chez Vercel avec sa propre carte signée (`action: unpublish`) ; l'app et l'historique restent
  dans Bird.

Pas encore livré : le module de catalogue `publish_app` (le modèle n'ouvre donc pas encore l'entrée « Publier » ; tout
passe par les boutons).

Fichiers : `birds/web/publish_vercel.py` (client Vercel), `birds/web/publish_web.py` (routes),
`birds/web/publish_git.py` (le trajet par le dépôt GitHub), `birds/web/publish_data.py`,
`birds/web/publish_supabase.py` et `birds/web/publish_data_web.py` (les données, Supabase),
`birds/web/static/canvas-publish*.js|css` (dont `canvas-publish-manage.js`), `publish-settings.js`, `publish-done.js|css`.

## Par le dépôt GitHub de la personne

Demande du propriétaire : « il faudrait que le push se fasse via le github repo de l'utilisateur s'il est bien
configuré ». Quand le projet de code est relié à un dépôt (`meta["github"]` : « Connecter un dépôt », ou un
« Publier sur GitHub » précédent) et que la connexion GitHub du compte Bird répond, « Publier » :

1. **pousse la version publiée** sur la branche reliée, avec le push existant (`push_files` du MCP GitHub,
   `codegit_github.py`) : un commit **de plus**, jamais forcé ;
2. **met en ligne depuis le dépôt** : déploiement `gitSource: {type: "github", org, repo, ref, sha}` au commit que
   Bird vient de pousser, mêmes réglages « fichiers servis tels quels ». Aucun fichier n'est alors envoyé à Vercel par
   Bird. Le projet Vercel n'est **jamais relié** au dépôt (pas de `gitRepository` à sa création) : relié, Vercel
   mettrait en ligne de lui-même chaque push sur ce dépôt (un collaborateur, « Publier sur GitHub »…) sans carte ni
   recherche de clés, et ce lien survivrait à « Déconnecter ». Seul Bird déploie ce projet, version par version.

La carte signée porte le trajet (ligne **Trajet** : « Via votre dépôt owner/name, branche main » ou « Envoi direct »,
avec la raison quand un dépôt est relié mais ne sert pas). Cette ligne n'existe que quand un dépôt est en jeu : sans
dépôt relié, la carte est celle d'avant. `run` suit le trajet de la carte et refuse (409
`confirm_stale`) si le projet est relié à un autre dépôt entre-temps. La publication garde le commit poussé
(`versions[].commit`, `versions[].route`, `publish.github` : dépôt, branche, commit, « relié »), et « Gérer » l'affiche.
Le nombre de « versions à publier » ne change pas de logique : il compare les versions de Bird à celle en ligne ; un
push ne crée aucune version dans Bird.

Règles tenues (`birds/web/publish_git.py`) :

- **Jamais par-dessus un commit que Bird ne connaît pas.** Avant d'écrire, Bird lit le dernier commit de la branche
  (`list_branches`). Il doit être le commit que Bird a copié, ou celui de son propre dernier push
  (`meta["github"]["sha"]`, gardé désormais aussi par « Publier sur GitHub »). Sinon (`git_diverged`) : rien n'est
  envoyé, la carte dit « Envoi direct » et pourquoi. Un commit fait sur GitHub entre la carte et le clic a le même
  effet à l'exécution.
- **Après l'envoi, Bird vérifie où son commit est posé** (`list_commits`) : sur le commit qu'il a lu, ou la mise en
  ligne se fait par envoi direct (`git_moved`). Quelqu'un a poussé entre la lecture et le push (quelques instants) :
  `push_files` a mis le commit de Bird au-dessus d'un contenu que Bird n'a jamais lu, donc Bird ne prétend plus
  savoir ce que le dépôt contient (`exact` faux) : les publications suivantes y enregistrent la version et mettent en
  ligne par envoi direct. Une réponse que GitHub ne donne pas clairement compte comme un tel déplacement.
- **Une réponse perdue n'est jamais dite « rien n'a été modifié » sans le savoir.** Délai, coupure : Bird relit la
  branche. Son commit y est (posé sur le commit lu, avec le message de la version) : la publication continue comme
  si la réponse était venue, et Bird garde ce commit. Rien n'a bougé : `git_push` (« rien n'y a été modifié »).
  Autre chose : `git_unsure` (« vérifiez-la sur GitHub »), envoi direct.
- **Un lien enregistré avant que Bird garde le commit qu'il pousse** (`meta["github"]` sans `sha`, laissé par un
  ancien « Publier sur GitHub ») n'est pas pris en charge par le serveur : la carte n'a pas de ligne Trajet et la
  fenêtre garde son propre envoi « Garder le code », comme avant (`git_legacy` n'est dit qu'à l'exécution, si le
  lien change entre la carte et le clic).
- **Vercel ne déploie depuis le dépôt que s'il contient la version à l'identique.** `push_files` n'envoie que du
  texte et ne supprime rien : `exact` (tous les fichiers de la version y sont, tels quels) et `extra` (ce que le
  dépôt contient en plus : un fichier supprimé dans Bird, le README créé par GitHub) sont tenus à chaque push. La
  carte nomme **tout** ce qui sera en ligne en plus (« Aussi dans le dépôt, donc en ligne : … », fichiers cachés
  compris) : au-delà de 20, envoi direct. Un binaire nouveau ou modifié, un dépôt existant sur lequel Bird a poussé
  sans l'avoir lu, ou un `package.json` / `vercel.json` / `public/` en plus : la version est poussée, la mise en
  ligne se fait par envoi direct (`git_inexact`).
- **Ce que Vercel servirait du dépôt passe les mêmes contrôles que les fichiers publiés.** Les fichiers cachés de
  la version et les fichiers en plus que le dépôt contient déjà sont lus : une clé (y compris une clé secrète
  Supabase ou `service_role`) dans la version : ni poussée d'ici, ni déployée depuis le dépôt (`git_secret`) ; une
  clé dans un fichier que le dépôt contient déjà : la version y est enregistrée, l'app est mise en ligne par envoi
  direct, sans ce fichier (`git_repo_secret`) ; un programme : la même case « J'ai vérifié, publier quand même » que
  pour les fichiers publiés.
- **Les fichiers cachés partent dans le dépôt avec la version** quand elle y est enregistrée : la carte le dit sur la
  ligne Trajet (« Aussi dans votre dépôt, non publiés : … », « et N autres »), jamais « Restent chez vous ».
- **Repli, toujours dit en une phrase, jamais un échec de publication** : Vercel refuse le déploiement depuis le
  dépôt, ou la construction échoue (`git_vercel` : « Vercel n'a pas pu mettre l'app en ligne depuis le dépôt … Si
  l'application GitHub de Vercel n'a pas accès à ce dépôt, autorisez-la, puis publiez à nouveau. ») ; un refus
  `scope` / `forbidden` peut viser l'espace Vercel lui-même : il est dit sans conseil que la suite contredirait
  (`git_refused`) ; GitHub refuse le push (`git_push`) ; connexion GitHub à refaire (`git_lost`) ; GitHub injoignable
  (`git_unreachable`) ; branche introuvable (`git_branch`) ; trop gros pour un push (`git_large`). Une connexion
  Vercel perdue, une limite de débit ou d'offre ne sont jamais prises pour « dépôt illisible ».
- **La case « Enregistrer chaque version publiée dans … »** est sur la ligne 3 et sur la carte (« Enregistrer cette
  version dans … »), aussi quand la fenêtre va droit à la carte (puce « N versions à publier », chat). Le choix est
  gardé pour le projet (`publish.code`) : décochée, rien n'est écrit dans le dépôt, la carte la propose de nouveau ;
  une fenêtre suivante part de ce choix.
- **Inchangé** : sans dépôt relié (la fenêtre propose toujours « Garder le code », facultatif, qui crée un dépôt
  privé une fois l'app en ligne ; les publications suivantes passent alors par lui) ; sans connexion GitHub sur le
  compte ; « Revenir à cette version » (rien n'est écrit dans le dépôt).
- **Sorties** : `api.githubcopilot.com` (MCP GitHub, par sa politique d'egress existante) s'ajoute à
  `api.vercel.com` et à l'adresse publiée. Le jeton GitHub reste scellé côté serveur.

**Confirmé par la documentation de Vercel** (recherche du 17/12/2026 dans la documentation publiée ; Bird ne se sert
plus de `gitRepository`) :
`POST /v11/projects` accepte `gitRepository: {repo: "<owner>/<repo>", type: "github"}` et rend un objet `link`
(`type`, `org`, `repo`, `productionBranch`…) ; ses erreurs documentées sont 400 (valeur invalide), 401, 402, 403,
409 (nom déjà pris) ; `POST /v13/deployments` accepte `gitSource` (« cannot be used in combination with files »),
l'exemple GitHub étant `{type: "github", org, repo, ref}`, avec `sha` et `repoId` cités parmi ses champs ; la
documentation demande que l'application GitHub de Vercel soit installée sur le compte GitHub visé.

**À vérifier sur un vrai compte** (rien de ceci n'a été joué ailleurs que contre les faux) :

- **qu'un projet non relié au dépôt accepte un déploiement `gitSource`** avec un jeton d'**intégration** : c'est
  désormais le seul cas (Bird ne relie jamais). Sinon chaque publication par le dépôt se replie sur l'envoi direct,
  dit en une phrase ; la documentation de Vercel n'a pas pu être relue sur ce point lors de la revue du 17/12/2026
  (site non joignable depuis l'environnement de travail) ;
- ce que Vercel répond quand son application GitHub ne voit pas le dépôt (Bird traite les refus 400/404 et toute
  construction en échec comme « dépôt illisible », un 403 `scope`/`forbidden` sans conseil ; le faux répond 400) ;
- que `sha` est honoré avec `org`/`repo` (sinon Vercel déploierait la tête de la branche : la lecture de la page par
  Bird, octet pour octet, le montrerait) ;
- si la personne relie elle-même le projet au dépôt chez Vercel, Vercel déploie aussi chaque push de lui-même : c'est
  son réglage, Bird ne le fait pas et ne le défait pas ;
- si Vercel sert les fichiers cachés d'un dépôt (la carte les nomme dans tous les cas) ;
- la forme de `list_branches` du vrai MCP GitHub (`commit.sha`) : sans elle, Bird dit `git_branch` et envoie en direct ;
- la forme de `list_commits` du vrai MCP GitHub (`sha`, `commit.message`, `parents` présent ou non : sans `parents`,
  le parent est le commit suivant de la liste) : une forme non lue compte comme « déplacé » (`git_moved`), sûr mais
  le trajet par le dépôt est alors perdu pour ce dépôt.

Tests : `tests/test_publish_git.py` (33), `tests/js/canvas-publish.test.mjs`, et le parcours dans un vrai navigateur
`scripts/publish_e2e_git.js` (`tests/test_publish_e2e.py` : la case de la carte décochée puis cochée de nouveau, le
choix gardé d'une fenêtre à l'autre).

## Garder les données (Supabase)

Demande du propriétaire : « pourquoi ça ne me propose pas Supabase avec Vercel ? ». Quand une app doit garder des
données, « Publier » propose de connecter **le compte Supabase de la personne** et prépare la base de l'app **dans
son compte** : un de ses projets, ou un projet que Bird crée pour elle. Bird n'héberge la base de personne.

### Quand la ligne 2 apparaît : un fait du projet, jamais la prose du modèle

Rien de fiable ne décrivait déjà les données d'une app (recherche dans ce document, `docs/CODE_PROJECTS.md` et le
canevas de code : aucune description de données ; `birds/harness/analysis/planner.py` est l'analyse de tableaux,
sans rapport). L'app le dit donc par **un petit fichier à la racine du projet**, versionné avec le reste,
`bird.data.json`, que le serveur lit avec un schéma strict (`birds/web/publish_data.py`) :

```json
{"version": 1,
 "tables": [{"name": "guests", "access": "public-read",
             "columns": [{"name": "name", "type": "text", "required": true},
                         {"name": "plus_one", "type": "boolean"}]},
            {"name": "notes", "access": "owner-only", "columns": [{"name": "body", "type": "text"}]}]}
```

- 1 à 12 tables, 1 à 30 colonnes chacune ; noms `^[a-z][a-z0-9_]{0,39}$`, jamais `pg_…`, jamais en double (clés
  JSON en double refusées aussi) ; types `text`, `number`, `integer`, `boolean`, `date`, `datetime`, `json` ;
  `required` booléen ; aucune autre clé.
- `access` : `public-read` (tout le monde lit ; une personne connectée écrit ses propres lignes) ou `owner-only`
  (une personne connectée lit et écrit ses lignes, jamais celles des autres).
- Bird ajoute à chaque table `id` (uuid), `created_at` et `user_id` (`auth.uid()` par défaut) : ils ne se déclarent pas.
- Fichier absent, illisible, plus de 20 ko ou hors schéma : **pas de plan**, pas de ligne 2, la publication est
  exactement celle d'avant.

Le plan est relu à chaque étape à partir de la version publiée (statut, carte, exécution) ; la carte signée porte
l'empreinte du projet choisi, du SQL de chaque table et de ce qui sera fait à chacune.

**Le prompt d'écriture du code n'a pas été modifié.** Le banc des déclenchements mesure le routage, pas le fait que
le modèle de code écrive un `bird.data.json` valide ; aucune mesure de cet effet n'est possible ici, donc la phrase
n'est pas ajoutée (banc relancé, inchangé : 38564/38567). Aujourd'hui le fichier est écrit par la personne, ou par
le modèle s'il le décide avec son outil de fichiers habituel. Étape suivante : une phrase dans le prompt d'écriture
du code, des exemples d'entraînement et des cas d'évaluation qui vérifient `publish_data.parse(...) is not None`
pour une app qui garde des données et l'absence du fichier pour une page statique, mesurés avant / après.

### Réglages et étapes du propriétaire

| Réglage | Rôle |
| --- | --- |
| `BIRD_SUPABASE_OAUTH_CLIENT_ID`, `BIRD_SUPABASE_OAUTH_CLIENT_SECRET` | l'« OAuth app » Supabase de Bird (Management API) ; sans les deux, la ligne 2 n'existe nulle part, chaque route ci-dessous répond 404 `publish_off` et aucune réponse ne parle de données |

`BIRD_SUPABASE_URL` / `BIRD_SUPABASE_SECRET_KEY` sont la base de Bird lui-même : ce code ne les lit jamais.

1. Dans le tableau de bord Supabase de l'organisation de Bird : **OAuth Apps → Add application**.
2. Adresse de retour, exactement : `https://www.askbird.io/api/publish/supabase/oauth/callback`
   (`BIRD_PUBLIC_URL` + `/api/publish/supabase/oauth/callback` ; ajouter celle d'un essai local au besoin).
3. Portées (« Scopes are configured when you create your OAuth app », le paramètre `scope` de l'adresse d'accord
   est noté obsolète) : **Organizations Read**, **Projects Read + Write**, **Database Write**, **Secrets Read**,
   **Auth Read + Write** (en place, vérifié par le propriétaire le 17/12/2026 ; sert à régler l'adresse du site et les
   adresses de retour de connexion du projet de la personne, `PATCH /v1/projects/{ref}/config/auth`, lot en cours).
   Une connexion faite avant l'ajout d'une portée garde son ancien jeton : la personne relance « Connecter Supabase »
   depuis Bird pour en obtenir un nouveau.
4. Rien d'autre : la connexion est un enregistrement scellé du magasin de connecteurs existant (identifiant
   `publish-supabase`, que la migration facultative du quota sort déjà du compte des 20).

### Comment ça marche

| Route | Rôle |
| --- | --- |
| `GET /api/publish/supabase/oauth/start` | ouvre l'accord chez Supabase (nouvel onglet ; `state` signé, nonce et vérificateur PKCE en cookies HttpOnly sur le chemin du retour) |
| `GET /api/publish/supabase/oauth/callback` | vérifie compte, `state`, PKCE ; échange le code ; scelle accès + renouvellement ; page d'atterrissage sans jeton |
| `POST /api/publish/supabase/projects` | organisations et projets de la personne (nom, région, utilisable maintenant ou non) ; aucune clé |
| `POST /api/publish/supabase/regions` | `{org}` : les régions que Supabase propose pour un nouveau projet, lues à chaque fois |
| `POST /api/publish/supabase/disconnect` | `{confirm: true}` : révoque l'accès chez Supabase (au mieux) et supprime l'enregistrement |
| `POST /api/publish/status` | ajoute `data: {tables}` quand le plan de la version est valide (la dernière, ou `head` : celle dont parle la fenêtre, « Revenir à cette version »), et `supabase: {offered, connected, org}` |
| `POST /api/publish/prepare` | `data: {ref}` ou `data: {org, region}` ; la carte ajoute sa rangée `data` (projet, tables, action, accès) |
| `POST /api/publish/run` | l'étape `data` d'abord (`done/total` = tables), puis le trajet habituel |

- **La personne choisit**, jamais le modèle : un de ses projets actifs, ou « Nouveau projet, créé par Bird »
  (organisation, région proposée par Supabase). Un projet qui n'est pas actif (en pause, en démarrage…) est listé, grisé, « indisponible ». Pour une app déjà en ligne, la
  fenêtre va droit à la carte seulement si le projet est celui que l'app utilise déjà ; « Changer » sur la carte
  revient au choix, pour la même version (un retour à une version reste ce retour). Les régions que Supabase n'a pas
  pu donner sont dites sur la ligne 2 avec « Réessayer », jamais gardées comme « aucune région ».
- **La carte liste exactement les tables** : pour chacune `à créer`, `colonnes ajoutées : …`, `règle de lecture mise
  à jour` (qui la lit change), `déjà prête` ou `existe déjà, non créée par Bird` (ce dernier cas **bloque**
  « Publier », rien n'est touché, « Choisir un autre projet »), qui la lit, ses colonnes ; « Sécurité au niveau des
  lignes activée sur chaque table. Rien de ce qui existe n'est supprimé ni modifié. » (quand une règle de lecture
  change : « … Rien n'est supprimé ; seule la règle de lecture posée par Bird change, là où c'est indiqué. ») ; le fichier ajouté à l'app ; pour un nouveau projet, le mot de passe généré et
  gardé nulle part et « Un projet de plus sur votre compte Supabase, selon leurs conditions » avec le lien
  https://supabase.com/pricing (aucun chiffre).
- **SQL écrit par le serveur, depuis le plan validé seulement** (`publish_data.table_sql`) : un bloc `do $bird$ … $bird$`
  par table (appliqué entier ou pas du tout) : `create table if not exists`, `add column if not exists` (nullable :
  une ligne existante n'est jamais refusée), `enable row level security`, quatre politiques `bird_read`,
  `bird_insert`, `bird_update`, `bird_delete` créées si absentes (écriture toujours `(select auth.uid()) = "user_id"`),
  `bird_read` remise à l'accès du plan si elle existe déjà (`alter policy` : ses rôles et sa condition, jamais un
  `drop` ; une table passée de `public-read` à `owner-only` n'est plus lisible par `anon`), les `grant` qu'elles
  demandent, et le commentaire `bird:1` qui marque une table de Bird. Identifiants en liste blanche **et** entre
  guillemets, revérifiés au dernier moment ; aucun `drop`, `truncate`, `delete`, changement de
  type ni `create or replace` (test de propriété sur 300 plans aléatoires et sur des noms hostiles).
- **L'étape des données passe avant toute mise en ligne** : projet créé si la carte le dit (gardé aussitôt : une
  reprise le réutilise, jamais un second), attente qu'il soit `ACTIVE_HEALTHY` (5 min au plus), lecture de ce qui
  existe, contrôle que rien n'a changé depuis la carte (`confirm_stale`), les tables une à une, **la vérification
  par Bird** (chaque table présente, marquée, RLS active, colonnes là, et qui la lit : rôles et condition de
  `bird_read` lus dans `pg_policies`), puis la clé publique.
- **Échec : rien n'est mis en ligne, et c'est dit** — la raison, « Le projet Supabase « … » a été créé dans votre
  compte. » le cas échéant, « Tables prêtes : … », « Non créées : … », « L'app n'a pas été mise en ligne. » (ou « la
  version précédente reste en ligne », seulement quand une version de l'app est vraiment en ligne). Si c'est Vercel
  qui échoue après, une note dit que les tables sont prêtes et que l'app n'est pas en ligne (pour une app déjà en
  ligne : que cette version ne l'a pas été). « Réessayer » et « Choisir un autre projet ».
- **Ce que reçoit l'app** : `bird.supabase.json`, ajouté aux fichiers publiés (pas au dépôt : une app reliée à un
  dépôt est alors mise en ligne par envoi direct, et la carte le dit) :
  `{"url": "https://<ref>.supabase.co", "publishableKey": "sb_publishable_…", "tables": [...]}`. Jamais la clé
  secrète, jamais `service_role`, jamais le mot de passe (Bird n'en garde aucun). La clé est lue d'abord **sans**
  `reveal` ; `reveal=true` n'est demandé que si la valeur publique n'y est pas, et seule la clé publique est gardée
  (l'ancienne clé `anon` à défaut, vérifiée comme un JWT de rôle `anon`). Le fichier passe encore la recherche de
  clés secrètes avant d'être publié.
- **Navigateur** : les pages de Bird ne contactent aucun tiers (CSP inchangée ; l'accord s'ouvre dans un onglet que
  la personne ouvre). L'app publiée, sur le domaine Vercel de la personne, peut appeler son projet Supabase depuis le
  navigateur : c'est son domaine, pas celui de Bird.
- **Sorties de Bird** : `api.supabase.com` seulement (garde d'egress, hôte exact) ; jamais `<ref>.supabase.co`.
- **Jetons** : accès et renouvellement scellés ensemble (`studio/seal.py`, lié au compte et à
  `https://api.supabase.com`), renouvelés 90 s avant la fin, un renouvellement à la fois par compte, scellés de
  nouveau ; un renouvellement refusé lit « La connexion à Supabase a expiré » et la ligne 2 propose « Reconnecter ».
  Rien de tout cela n'atteint une réponse, un événement, le modèle ou le journal (testé : `no_secret`).
- **Réglages › Connecteurs** : Supabase à côté de Vercel (« Connecté · organisation … »), ce à quoi il sert, le
  lien vers ses conditions, « Déconnecter » derrière une confirmation : projets, tables et apps en ligne inchangés.
- **« Gérer »** : la ligne « Données · Supabase · <projet> » et ses tables, quand la version en ligne utilise ces
  données (`publication.data.used` ; le projet reste connu pour la ligne 2) ; « Retirer du web » rappelle alors que
  les données restent dans le projet Supabase. Réglages redessine Vercel et Supabase depuis le même état : un
  « Déconnecter » de l'un ne fait jamais réapparaître l'autre comme connecté.

### Points de l'API Management utilisés

Tous sur `https://api.supabase.com`, d'après le document OpenAPI publié (https://api.supabase.com/api/v1-json) et le
guide « Build a Supabase OAuth integration », lus le 17/12/2026.

| Appel | Pour | Confirmé par la documentation |
| --- | --- | --- |
| `GET /v1/oauth/authorize` | l'accord (`client_id`, `redirect_uri`, `response_type=code`, `state`, `code_challenge`, `code_challenge_method=S256`) | paramètres et PKCE recommandé (guide) ; marqué bêta |
| `POST /v1/oauth/token` | `authorization_code` + `code_verifier`, puis `refresh_token` ; formulaire, identifiants en Basic | corps `OAuthTokenBody`, réponse `access_token`, `refresh_token`, `expires_in`, `scope`, `project_refs` ; Basic (guide) |
| `POST /v1/oauth/revoke` | « Déconnecter » : `{client_id, client_secret, refresh_token}` → 204 | schéma `OAuthRevokeTokenBody` |
| `GET /v1/organizations` | le choix d'organisation (portée `organizations:read`) | réponse `[{slug, name}]` |
| `GET /v1/projects` | les projets de la personne (`projects:read`) | `ref`, `organization_slug`, `name`, `region`, `status` |
| `GET /v1/projects/{ref}` | état d'un projet, attente `ACTIVE_HEALTHY` | énumération `status` (`COMING_UP`, `INIT_FAILED`, `INACTIVE`…) |
| `GET /v1/projects/available-regions?organization_slug=` | régions d'un nouveau projet (`organizations:read`, bêta) | `all.smartGroup`, `recommendations.smartGroup` ; codes « pas une API stable », donc lus, jamais écrits en dur |
| `POST /v1/projects` | nouveau projet : `name`, `organization_slug`, `db_pass`, `region_selection: {type: "smartGroup", code}` (`projects:write`) | champs requis `db_pass`, `name`, `organization_slug` ; 201 ; 402 (offre) ; sans `desired_instance_size` = la plus petite taille |
| `GET /v1/projects/{ref}/api-keys` puis `?reveal=true` | la clé publique (`secrets:read`) | `[{type: legacy/publishable/secret, name, api_key}]` ; `reveal=true` montre les valeurs secrètes (guide des clés) |
| `POST /v1/projects/{ref}/database/query` | `{query, read_only}` : lecture de l'existant, puis un bloc par table (`database:write`, bêta, « experimental ») | 201 ; 500 « Failed to run sql query » |

**À vérifier sur un vrai compte** (rien de ceci n'a été joué ailleurs que contre le faux Supabase) :

- l'enregistrement de l'OAuth app avec ces quatre portées, et un accord sans paramètre `scope` ;
- le statut du point de jeton (200 documenté, Bird accepte 200/201), la durée `expires_in`, la rotation du jeton de
  renouvellement (le faux le fait tourner ; Bird rescelle toujours les deux) ;
- l'accès « limité à certains projets » (`project_refs`, bêta privée) : liste réduite, création refusée (dite
  « Supabase a refusé cette action ») ;
- la création d'un projet : temps avant `ACTIVE_HEALTHY` (Bird attend 5 min puis le dit ; la reprise réutilise le
  projet), statut renvoyé quand l'offre gratuite n'admet pas un projet de plus (Bird lit 402 ; un autre code serait
  dit « Supabase a refusé cette demande ») ;
- `database/query` : un bloc `do` accepté tel quel, le format des lignes lues (`json_agg` rendu en liste ou en texte :
  les deux sont lus), le statut d'une erreur SQL ;
- sur un projet neuf : `gen_random_uuid()`, `auth.uid()`, `auth.users`, les rôles `anon` et `authenticated` (décrits par la
  documentation de Supabase, jamais essayés ici) et l'effet des `grant` explicites ;
- la valeur de la clé publique **sans** `reveal` (sinon Bird demande `reveal=true`, testé contre le faux) ;
- la révocation à « Déconnecter » (204 attendu ; un échec n'empêche pas la suppression chez Bird) ;
- `alter policy … to … using (…)` dans le bloc `do`, et la forme de `pg_policies.roles` / `qual` lue par Bird
  (rôles exactement `anon, authenticated` et condition `true` ; ou `authenticated` et une condition qui cite
  `auth.uid()` et `user_id`) : le faux imite Postgres, jamais essayé sur un vrai projet.

**Pas encore fait** : le réglage de Supabase Auth pour l'app (adresse du site, fournisseurs de connexion) n'est pas
touché par Bird ; une table `owner-only`, et l'écriture partout, demandent une personne connectée par Supabase Auth
dans l'app publiée. La phrase du prompt d'écriture du code (plus haut). Le module de catalogue (le modèle ne déclenche
rien : « Publier » reste un bouton).

Tests : `tests/test_publish_data.py` (82 : schéma, SQL par propriétés et noms hostiles, OAuth + PKCE et ses refus,
jeton expiré renouvelé, projets et régions, carte, étape des données, échecs, reprise sans second projet, conflit,
clés, déconnexion, aucun secret dans aucune réponse ni aucun événement, dormance, règle de lecture qui change,
statut d'une version, messages selon ce qui est en ligne), `tests/js/canvas-publish.test.mjs`,
et le parcours dans un vrai navigateur `scripts/publish_e2e_data.js` (`tests/test_publish_e2e.py`).

## Phrases sur le prix

Aucun chiffre de prix ni de quota n'est affirmé. Phrases utilisées (français, parité anglaise), chacune avec le
lien « Voir les conditions de Vercel » (https://vercel.com/pricing, nouvel onglet) :

- « avec Vercel, un hébergeur. Gratuit sur l'offre gratuite de Vercel, selon leurs conditions. »
- « L'offre gratuite de Vercel, selon leurs conditions. »
- « Sur votre compte, jamais via Bird : ce qui dépasse l'offre gratuite de Vercel, selon leurs conditions. »
- « Gratuit sur l'offre gratuite de Vercel, selon leurs conditions. » · « Rien n'est facturé par Bird. »

## Vérifié / non vérifié

**Vérifié ici** : tout le parcours contre un **faux** Vercel fidèle à la documentation officielle
(`tests/publish_fakes.py`) : routes, refus, scellement, hôtes de sortie, et le parcours complet dans un vrai
navigateur (`tests/test_publish_e2e.py`, `scripts/publish_e2e.js`).

**Vérifié sur une vraie base Supabase** (17/12/2026, projet de Bird, API Management) : le SQL de
`publish_data.table_sql` / `look_sql` (release 6d729cbb) passé dans un seul bloc `do` qui finit par `raise exception`,
donc entièrement annulé (0 relation de test restante, vérifié après). Tables créées deux fois de suite sans erreur
(idempotent), RLS active, politiques « lecture publique » et « chacun ses lignes » relues telles que Bird les lit,
`anon` ne peut rien écrire (42501), un compte connecté n'écrit que ses propres lignes (42501 sinon), colonne
obligatoire absente refusée (23502), passage de « lecture publique » à « chacun ses lignes » avec ajout de colonne
accepté.

**Vu en production par le propriétaire** (17/12/2026, rapporté, non rejoué ici) : l'adresse d'installation, le renvoi
de `state`, l'échange du code et l'enregistrement de la connexion fonctionnent.

**Non vérifié sur le vrai service** ; la sonde les tranche :

- (a) une intégration non revue peut être installée par un compte hors de l'équipe de Bird ;
- (b) la forme de l'adresse d'installation `https://vercel.com/integrations/<slug>/new?state=…` et le renvoi de `state` ;
- (c) les permissions exactes pour créer projets et déploiements ;
- (d) une installation limitée à « certains projets » couvre un projet créé par l'intégration ;
- (e) la forme des fichiers par empreinte (`{file, sha, size}`), les versions des routes de suppression de projet
  (`DELETE /v9/projects/{id}`) et de retrait d'installation (`DELETE /v1/integrations/configuration/{id}`) ;
- (f) le domaine de production rendu quand `<nom>.vercel.app` est déjà pris (lu dans `alias` du déploiement) ;
- vérifié en production (2026-12-17) : Vercel refuse `ssoProtection` à une intégration ; le projet est créé sans, et son adresse de production est publique (page vérifiée par Bird) ;
- le jeton de courte durée (`grant_type=client_credentials` + `installation_id`) ; à défaut Bird utilise le jeton
  scellé de l'installation ;
- le nom de l'espace (`GET /v2/teams/{id}`, `GET /v2/user`) : sans droit, la ligne reste « Connecté » sans nom ;
- `projectSettings` avec `buildCommand: ""` / `installCommand: ""` / `outputDirectory: "."` : la documentation décrit
  ces surcharges, la forme « chaîne vide » n'est pas confirmée (la sonde déploie un arbre avec `public/`, un script
  `build` qui échoue et un fichier vide) ;
- `aliasAssigned` dans la réponse de `GET /v13/deployments/{id}` (sans ce champ, Bird lit la liste `alias` et s'en
  remet à sa propre lecture de la page) ;
- le paramètre `next` du retour (Bird finit sur sa page et ne le suit pas) ; l'adresse de retour enregistrée doit
  être exactement `BIRD_PUBLIC_URL` + `/api/publish/vercel/oauth/callback` (même hôte que la page : `www` compris) ;
- les codes d'erreur du point de jeton (seul `invalid_grant` est lu comme « connexion expirée ») ;
- la cause du 403 vu en production à la création d'un projet (installation « tous les projets », droits projets et
  déploiements en lecture-écriture) : inconnue à ce jour, le journal la donnera au prochain essai.

## Essayer en local

```
.venv/bin/python scripts/publish_demo.py --port 9591 --github      # la vraie app + un faux Vercel, rien ne sort
BIRD_URL=http://127.0.0.1:9591/ SHOTS=/tmp/shots SIZES=1280,360 SCHEMES=light,dark node scripts/publish_e2e.js
BIRD_URL=http://127.0.0.1:9591/ SHOTS=/tmp/shots SIZES=1280,360 SCHEMES=light,dark node scripts/publish_e2e_git.js   # par le dépôt (faux GitHub)
# les données : relancer la démo avec --data (faux Supabase), puis
BIRD_URL=http://127.0.0.1:9591/ SHOTS=/tmp/shots SIZES=1280,360 SCHEMES=light,dark node scripts/publish_e2e_data.js
```
