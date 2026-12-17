# Publier une app créée dans Bird

Un bouton **« Publier »** sur une app construite dans le canevas. Une fenêtre avec au plus trois lignes, chacune
connectée au moment où elle sert :

1. **Mettre en ligne** (Vercel, obligatoire) ;
2. **Garder les données** (Supabase, seulement quand l'app a un plan de données ; lot 3, pas encore livré) ;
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
passe par les boutons) et les données (Supabase).

Fichiers : `birds/web/publish_vercel.py` (client Vercel), `birds/web/publish_web.py` (routes),
`birds/web/publish_git.py` (le trajet par le dépôt GitHub),
`birds/web/static/canvas-publish*.js|css` (dont `canvas-publish-manage.js`), `publish-settings.js`, `publish-done.js|css`.

## Par le dépôt GitHub de la personne

Demande du propriétaire : « il faudrait que le push se fasse via le github repo de l'utilisateur s'il est bien
configuré ». Quand le projet de code est relié à un dépôt (`meta["github"]` : « Connecter un dépôt », ou un
« Publier sur GitHub » précédent) et que la connexion GitHub du compte Bird répond, « Publier » :

1. **pousse la version publiée** sur la branche reliée, avec le push existant (`push_files` du MCP GitHub,
   `codegit_github.py`) : un commit **de plus**, jamais forcé ;
2. **met en ligne depuis le dépôt** : projet Vercel créé avec `gitRepository: {type: "github", repo: "owner/name"}`,
   déploiement `gitSource: {type: "github", org, repo, ref, sha}` au commit que Bird vient de pousser, mêmes réglages
   « fichiers servis tels quels ». Aucun fichier n'est alors envoyé à Vercel par Bird.

La carte signée porte le trajet (ligne **Trajet** : « Via votre dépôt owner/name, branche main » ou « Envoi direct »,
avec la raison quand un dépôt est relié mais ne sert pas) ; `run` suit le trajet de la carte et refuse (409
`confirm_stale`) si le projet est relié à un autre dépôt entre-temps. La publication garde le commit poussé
(`versions[].commit`, `versions[].route`, `publish.github` : dépôt, branche, commit, « relié »), et « Gérer » l'affiche.
Le nombre de « versions à publier » ne change pas de logique : il compare les versions de Bird à celle en ligne ; un
push ne crée aucune version dans Bird.

Règles tenues (`birds/web/publish_git.py`) :

- **Jamais par-dessus un commit que Bird ne connaît pas.** Avant d'écrire, Bird lit le dernier commit de la branche
  (`list_branches`). Il doit être le commit que Bird a copié, ou celui de son propre dernier push
  (`meta["github"]["sha"]`, gardé désormais aussi par « Publier sur GitHub »). Sinon (`git_diverged`) : rien n'est
  envoyé, la carte dit « Envoi direct » et pourquoi. Un commit fait sur GitHub entre la carte et le clic a le même
  effet à l'exécution. Fenêtre restante : entre cette lecture et le push (quelques instants) ; `push_files` ajoute
  alors son commit au-dessus, sans rien effacer de l'historique.
- **Vercel ne déploie depuis le dépôt que s'il contient la version à l'identique.** `push_files` n'envoie que du
  texte et ne supprime rien : `exact` (tous les fichiers de la version y sont, tels quels) et `extra` (ce que le
  dépôt contient en plus : un fichier supprimé dans Bird, le README créé par GitHub) sont tenus à chaque push. La
  carte nomme ce qui sera en ligne en plus (« Aussi dans le dépôt, donc en ligne : … », fichiers cachés compris). Un
  binaire nouveau ou modifié, un dépôt existant sur lequel Bird a poussé sans l'avoir lu, plus de 20 fichiers en
  plus, ou un `package.json` / `vercel.json` / `public/` en plus : la version est poussée, la mise en ligne se fait
  par envoi direct (`git_inexact`).
- **Un fichier caché qui ressemble à une clé** : ni poussé d'ici, ni déployé depuis le dépôt (`git_secret`).
- **Repli, toujours dit en une phrase, jamais un échec de publication** : Vercel refuse le dépôt à la création du
  projet ou au déploiement, ou la construction depuis le dépôt échoue (`git_vercel` : « … Pour relier les deux,
  autorisez l'application GitHub de Vercel à accéder à ce dépôt, puis publiez à nouveau. ») ; GitHub refuse le push
  ou ne confirme pas le commit (`git_push`) ; connexion GitHub à refaire (`git_lost`) ; GitHub injoignable
  (`git_unreachable`) ; branche introuvable (`git_branch`) ; trop gros pour un push (`git_large`). Une connexion
  Vercel perdue, une limite de débit ou d'offre ne sont jamais prises pour « dépôt illisible ».
- **Inchangé** : sans dépôt relié (la fenêtre propose toujours « Garder le code », facultatif, qui crée un dépôt
  privé une fois l'app en ligne ; les publications suivantes passent alors par lui) ; sans connexion GitHub sur le
  compte ; case « Enregistrer chaque version publiée dans … » décochée (`code: false`) ; « Revenir à cette version »
  (rien n'est écrit dans le dépôt).
- **Sorties** : `api.githubcopilot.com` (MCP GitHub, par sa politique d'egress existante) s'ajoute à
  `api.vercel.com` et à l'adresse publiée. Le jeton GitHub reste scellé côté serveur.

**Confirmé par la documentation de Vercel** (recherche du 17/12/2026 dans la documentation publiée) :
`POST /v11/projects` accepte `gitRepository: {repo: "<owner>/<repo>", type: "github"}` et rend un objet `link`
(`type`, `org`, `repo`, `productionBranch`…) ; ses erreurs documentées sont 400 (valeur invalide), 401, 402, 403,
409 (nom déjà pris) ; `POST /v13/deployments` accepte `gitSource` (« cannot be used in combination with files »),
l'exemple GitHub étant `{type: "github", org, repo, ref}`, avec `sha` et `repoId` cités parmi ses champs ; la
documentation demande que l'application GitHub de Vercel soit installée sur le compte GitHub visé.

**À vérifier sur un vrai compte** (rien de ceci n'a été joué ailleurs que contre les faux) :

- ce que Vercel répond quand son application GitHub ne voit pas le dépôt (Bird traite tout refus 400/403/404 et
  toute construction en échec comme « dépôt illisible » ; le faux répond 400) ;
- qu'un jeton d'**intégration** peut créer un projet relié à un dépôt et déployer avec `gitSource` ;
- que `sha` est honoré avec `org`/`repo` (sinon Vercel déploierait la tête de la branche : la lecture de la page par
  Bird, octet pour octet, le montrerait) ;
- qu'un projet déjà publié par envoi direct accepte un déploiement `gitSource` sans être relié (Bird essaie et se
  replie ; la route documentée pour relier un projet existant n'a pas été trouvée, Bird ne l'appelle pas) ;
- qu'un projet relié ne lance pas, en plus, son propre déploiement automatique au push de Bird (deux déploiements
  du même commit seraient sans effet visible, à constater) ;
- si Vercel sert les fichiers cachés d'un dépôt (la carte les nomme dans tous les cas) ;
- la forme de `list_branches` du vrai MCP GitHub (`commit.sha`) : sans elle, Bird dit `git_branch` et envoie en direct.

Tests : `tests/test_publish_git.py` (24), `tests/js/canvas-publish.test.mjs`, et le parcours dans un vrai navigateur
`scripts/publish_e2e_git.js` (`tests/test_publish_e2e.py`).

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
```
