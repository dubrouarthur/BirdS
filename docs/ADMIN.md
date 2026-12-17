# Administration — la console du propriétaire (`/admin`)

Ajout du 02/12/2026. Code : `birds/web/admin.py` (serveur), `birds/web/admin/` (page : `index.html`, `admin.js`,
`admin-i18n.js`, `admin.css`) ; base : `deploy/supabase/migrations/0007_admin.sql` ; tests : `tests/test_admin.py`
(Supabase simulé), `tests/js/admin.test.mjs`, `tests/e2e/admin.spec.js` (vrai serveur,
`tests/fixtures/admin_server.py`).

Jusqu'ici, le propriétaire gérait les personnes en SQL dans le tableau de bord Supabase. La console fait la même chose
depuis Bird, sans SQL et sans jamais exposer la base au navigateur.

## Ce qu'elle permet

| Zone | Ce qu'on voit / fait |
|---|---|
| Compteurs | comptes (+ nouveaux sur 7 jours, nombre en Pro), actifs sur 7 jours (et aujourd'hui), bêta Bird local (demandes en attente), API (clés actives, demandes), inscriptions au webinaire |
| Comptes | liste paginée (50 par page, plus récents d'abord), recherche par adresse ; date de création, offre (`free` / `pro`, modifiable), dernier jour d'usage (35 jours gardés), usage du jour (messages · missions), Bird local (autoriser / retirer), API (bêta, nombre de clés), **Supprimer** |
| Demandes | demandes Bird local et API en attente (les plus anciennes d'abord), **Accepter** / **Refuser** ; « Donner l'accès à une adresse » (avant même l'inscription), ou le retirer ; le badge de l'onglet compte les demandes en attente |
| Contact | les **messages** de « Nous écrire » (plus récents d'abord, 50 par page, non lus marqués d'un point et comptés dans le badge de l'onglet ; texte tel qu'écrit, jamais du HTML ; **Marquer comme lu** / **non lu**, **Répondre** quand la personne a laissé son adresse ; mention « reçu aussi par e-mail ») |
| Incidents | les demandes refusées par la politique d'utilisation (§ Incidents ci-dessous), plus récentes d'abord, 50 par page, filtres **Ouverts** / **Examinés** / **Mesure prise** / **Écartés** / **Tous** ; en mots fermés seulement (catégorie, gravité, surface, détecteur, qui : compte, clé API ou empreinte du jour d'un visiteur, nombre de fois dans l'heure, « courriel envoyé »), jamais la demande ; **Examiné** / **Mesure prise** / **Écarter** / **Rouvrir** ; **Afficher l'extrait** pour un incident grave (confirmation, ouverture journalisée) ; le badge de l'onglet compte les incidents ouverts, rouge quand un incident grave attend |
| Clés API | toutes les clés (actives d'abord), recherche par adresse ou préfixe, **Révoquer** (jamais l'empreinte de la clé) |
| Webinaire | inscriptions paginées, recherche, **Exporter en CSV** (UTF-8 avec BOM pour Excel, cellules commençant par `= + - @` neutralisées) |
| Modèles | un interrupteur par modèle hébergé, dans l'ordre de priorité : un modèle en pause n'est jamais utilisé, réveillé ni pris en relais ; tout mettre en pause est possible (confirmation), le chat propose alors de contacter Bird ou de visiter l’Académie. Choix dans la base (`0016_models_enabled.sql`, suivi par chaque instance en 30 s), sinon `BIRD_MODELS_ENABLED` (`docs/MODELS.md` § 4 bis) |
| Modèles → Système d'agent par modèle | pour chaque modèle du registre : le système d'agent qu'il fait tourner (Guidé / Agent / Agent + boucle de travail), celui du registre marqué « par défaut », les systèmes qu'il ne peut pas faire tourner grisés avec la raison ; une ligne « État actuel » en lecture seule (route, contexte utilisé, boucle d'agent, boucle de travail, routeur). Voir « Système d'agent par modèle » plus bas |
| Services appelés | sur 7 ou 30 jours : appels du serveur vers l'extérieur **par service** (modèle, Supabase, SearXNG, Wikipédia, Wikidata, Wikimedia, Openverse, Brave, pages web lues, icônes…), part, erreurs, médiane et 95e centile, classe de coût (GPU, service de Bird, quota payant, API publique, web), appels par jour ; et les **outils** utilisés dans les conversations (appels, erreurs). Compteurs seulement (`bird.outbound_daily`, migration `0008`) : jamais d'URL, d'hôte, de requête ni de personne |
| Réglages sécurisés | coller les clés que Bird connaît (application GitHub…) : scellées par le serveur (AES-256-GCM, `BIRD_DATA_KEY`), jamais renvoyées au navigateur, jamais journalisées ; **Remplacer**, **Supprimer**, **Tester** (voir « Réglages sécurisés » plus bas) |
| Annonces | avec `BIRD_ADS=1` (`docs/ADS.md`) : les campagnes Bird Ads, **Valider** / **Mettre en pause** / **Refuser**, **Attribuer** des crédits, créer et modifier ; par campagne : affichages, clics, crédits dépensés, solde. Compteurs seulement : aucun message, aucune adresse, aucune personne |

Supprimer un compte demande de **retaper l'adresse** et suit exactement le chemin de « Supprimer mon compte » :
`bird_forget` d'abord (pendant que l'adresse et le portefeuille sont encore lisibles), puis l'API admin de Supabase
Auth (`DELETE /auth/v1/admin/users/{id}`), dont la cascade efface le reste.

Interface : design system de l'app (pas celui du site), clair / sombre (système, ou le choix enregistré dans l'app),
FR / EN (bouton en haut), 360 px (une carte par personne) à 1440 px, tableaux avec en-têtes, onglets au clavier
(flèches, Début, Fin), messages d'état vides et d'erreur, toasts annoncés aux lecteurs d'écran. `noindex` (balise et
en-tête `X-Robots-Tag`).

## Créer un parcours pour une entreprise

1. Dans [Administration → Academy](/admin#academy), choisissez **Créer un parcours**. Saisissez le nom du partenaire et l’intitulé de la formation. Importez un logo autorisé en PNG, JPG ou WebP de 1 Mo maximum.
2. Cochez entre un et huit cours. Les flèches permettent de modifier l’ordre proposé. Vérifiez le logo, le texte et la sélection avant validation. Pour les changer ensuite, créez un nouveau parcours afin de préserver les attestations existantes.
3. Sélectionnez **Créer et obtenir le code**, puis **Copier l’invitation**. Transmettez-la aux participants par un canal privé. Le code est partagé entre les participants et visible une seule fois dans la console. Chacun se connecte avec son compte du chat sur [l’Academy](/academie#programme) et entre le code. Une personne peut rejoindre un seul parcours partenaire à la fois.
4. Le compteur indique le nombre d’inscrits. L’attestation nominative est disponible après validation des quiz du programme avec le compte de l’apprenant. Le nom est déclaré par celui-ci. Indépendamment du programme partenaire, chaque quiz réussi permet d’obtenir le certificat du parcours correspondant. Les huit quiz réussis ouvrent l’accès au certificat final.

**Nouveau code** invalide le précédent. **Révoquer le code** ferme les inscriptions. Ces deux opérations préservent les accès existants. **Suspendre** bloque aussi la délivrance de nouvelles attestations. Les attestations déjà émises restent vérifiables. La migration `0028_academy_programs.sql` et les conditions de signature sont documentées dans [ACADEMY.md](ACADEMY.md).

## Qui entre, et pourquoi ce choix

Deux portes, chacune ouvre une **session d'administration courte** :

1. **Le code d'administration** (`BIRD_ADMIN_CODE`, **16 caractères au moins** ; un code plus court ouvre toujours
   `/api/health/full`, jamais la console). Tapé dans la page, comparé en temps constant, limité à 5 essais par quart
   d'heure et par adresse IP, et à 30 mauvais codes par heure toutes adresses confondues (par instance) ; les
   connexions réussies ne comptent pas dans cette dernière limite. `/api/health/full` (le même code dans l'en-tête
   `X-Bird-Admin`) partage ces limites : 5 mauvais codes par quart d'heure et par adresse, et les mauvais codes
   comptent dans les 30 de l'heure ; un appel avec le bon code ne compte jamais (une sonde de supervision peut
   l'interroger à volonté).
2. **Le compte du propriétaire** (`BIRD_ADMIN_EMAILS`, adresses séparées par des virgules) : un compte connecté dont
   l'adresse est dans la liste clique « Continuer avec … ». Le compte est revérifié à **chaque** requête de la console
   (déconnexion, suppression ou retrait de la liste ferment la porte aussitôt).

**Pourquoi le code d'abord** : en production, les comptes sont coupés (`BIRD_ACCOUNTS=0`) tant que le SMTP
personnalisé n'est pas branché dans Supabase. La porte « compte » ne peut donc pas servir aujourd'hui ; la porte
« code » fonctionne sans aucun compte et donne la console tout de suite. Une fois les comptes ouverts, la porte
« compte » évite de manipuler un secret partagé ; on peut alors retirer le code (ou le garder en secours).

La session : cookie `bird_adm` signé par Bird (HMAC dérivé de `BIRD_SIGNING_SECRET`), `HttpOnly; SameSite=Strict;
Path=/api/admin; Secure` en HTTPS ; 30 minutes après la dernière action, 8 heures au plus ; liée à la porte (changer
`BIRD_ADMIN_CODE` ferme les sessions ouvertes avec l'ancien code ; pour la porte « compte », l'identifiant et
l'adresse du compte).

Garde-fous :
- toute écriture exige la même origine (en-têtes `Origin` / `Sec-Fetch-Site`) **et** l'en-tête `X-Bird-Admin: 1`
  (impossible depuis un autre site sans requête préalable, à laquelle Bird ne répond jamais) ;
- `Cache-Control: no-store` partout (page, fichiers, réponses) ; aucune donnée d'administration n'est gardée dans le
  navigateur ;
- sans porte configurée, `/admin` et `/api/admin/*` répondent 404 ;
- CSP stricte de l'app : le navigateur ne parle qu'à Bird ; toutes les lectures et écritures partent du serveur vers
  Supabase avec la clé secrète, uniquement par des fonctions SQL ;
- journal : une ligne par action, sans adresse, code, clé ni identifiant en clair :
  `{"event": "admin", "action": "tier", "via": "code", "ok": true, "target": "<12 caractères d'un HMAC-SHA-256 à clé dérivée de BIRD_SIGNING_SECRET>", "tier": "pro"}`.

## Réglages sécurisés (coffre de la console)

Ajout du 10/12/2026. Code : `birds/web/vault.py` (catalogue, scellement, cache, routes), onglet « Réglages
sécurisés » de `birds/web/admin/` ; base : `deploy/supabase/migrations/0018_vault.sql` (**pas encore appliquée** :
à appliquer par le propriétaire) ; tests : `tests/test_vault.py`, `tests/js/admin.test.mjs`,
`tests/e2e/admin_vault.spec.js` (360 px et 1280 px, clair et sombre, FR et EN).

Le propriétaire colle lui-même, dans la console, la valeur d'un réglage que Bird connaît (identifiant et secret de
l'application GitHub…) au lieu de la confier à quelqu'un ou d'éditer les variables de l'hébergement. Personne d'autre
ne la voit : ni le navigateur après l'envoi, ni les journaux, ni le modèle.

**Liste fermée.** Seuls les réglages déclarés dans `vault.CATALOG` peuvent être enregistrés. Chacun déclare : son nom
(`BIRD_…`), son groupe, s'il est secret, son libellé FR/EN, son aide FR/EN, où l'obtenir (texte FR/EN + lien), son
motif de validation (vérifié côté serveur, `fullmatch`), sa longueur maximale. Ajouter un réglage = une entrée `Spec`
dans `CATALOG` (et un groupe dans `GROUPS` si besoin, avec son contrôle « Tester » dans `check_group`), puis le lire
avec `vault.setting("BIRD_…")` là où le code lisait `os.environ`. Aujourd'hui :

| Réglage | Secret | Contrôle « Tester » |
|---|---|---|
| `BIRD_GITHUB_CLIENT_ID` | non (affiché en entier) | présent, format GitHub (`Ov23…`, `Iv23…`, `Iv1.…`, 20 hex : un avertissement seulement), adresse d'autorisation construite, URL de rappel en https (avertissement : poser `BIRD_PUBLIC_URL`) |
| `BIRD_GITHUB_CLIENT_SECRET` | oui | présent |

« Tester » ne contacte personne (ni GitHub, ni la base quand les valeurs viennent de l'environnement) et donne l'URL de
rappel à déclarer dans l'application GitHub (`BIRD_PUBLIC_URL` ou l'adresse de la requête +
`/api/code/github/oauth/callback`). Le secret ne part que vers GitHub, au moment de l'échange du code de connexion
(`codegit_web._exchange`, à travers le garde d'egress).

**Ordre de lecture (priorité).** `vault.setting(nom)` :
1. la variable d'environnement du processus si elle est définie et non vide (l'hébergement gagne toujours) ;
2. sinon la valeur scellée dans la base (seulement pour un nom du catalogue) ;
3. sinon rien (la fonction qui en dépend reste coupée, par ex. « Se connecter à GitHub »).

Les valeurs scellées sont gardées en mémoire 60 s (`TTL_S`) ; une écriture sur cette instance relit aussitôt ; les
autres instances suivent en 60 s au plus. La relecture ne bloque personne : la valeur en cache est servie pendant
qu'**un seul** fil d'arrière-plan relit la base ; aucun lecteur n'attend le verrou d'un autre et rien ne s'exécute sur
la boucle d'événements (le retour OAuth de GitHub lit ses réglages dans un fil, `asyncio.to_thread`) ; seule la toute
première lecture du processus, hors boucle, attend sa réponse. Après un échec de lecture, la base n'est pas
redemandée avant 10 s et les dernières valeurs connues restent en service (la console le signale) ; au-delà de
10 minutes sans lecture réussie (`MAX_STALE_S`), elles sont abandonnées : un secret supprimé sur une instance ne
survit pas indéfiniment sur une autre qui ne joint plus la base. La console montre la source de chaque réglage
(« Variable d'environnement », « Défini le … », « Non défini ») ; une valeur scellée masquée par l'environnement est
signalée comme telle.

**Chiffrement.** AES-256-GCM avec `BIRD_DATA_KEY` (le même trousseau que l'espace synchronisé, `docs/SYNC.md`,
`birds/web/workspace/crypto.py`, type `setting`), données associées `bird-data|v1|deployment|setting|<NOM>` : une ligne
recopiée sous un autre nom ne s'ouvre pas. Sans `BIRD_DATA_KEY` valide, rien ne peut être scellé ni relu (aucune clé
de secours). Une valeur scellée avec une clé qui n'est plus dans le trousseau est affichée « Illisible » et **jamais
utilisée** : la recoller. Rotation (`docs/SYNC.md`) : mettre la nouvelle clé en tête de `BIRD_DATA_KEY` en gardant
l'ancienne derrière ; la console signale « scellé avec l'ancienne clé » ; `scripts/rekey_workspace.py` rescelle ces
réglages avec la nouvelle clé (compare-and-swap sur la révision) et ne termine à « 0 left » (code de sortie 0) que
lorsqu'il n'en reste plus ; retirer alors l'ancienne clé.

**Pas de rejeu.** Chaque écriture scelle une révision **avec** la valeur (`{"v", "rev"}`, en millisecondes, toujours
au-dessus de la précédente) ; la colonne `rev` de la ligne doit être celle-là (un blob déplacé à la main ne s'ouvre
pas). `bird.vault_rev` garde la plus haute révision jamais écrite par nom, suppressions comprises, et
`bird_vault_put` refuse toute révision qui n'est pas au-dessus : qui détient la clé secrète de Supabase (et n'atteint
que ces fonctions) ne peut pas remettre un ancien secret, même révoqué puis supprimé. Un accès SQL direct (une
sauvegarde restaurée) peut tout rembobiner : chaque instance en service garde la plus haute révision vue et refuse
une révision plus basse (« Refusé : une version plus ancienne a été remise », ligne de journal `vault_rolled_back`).

**Ce que voit le navigateur.** Jamais la valeur d'un secret : seulement « Défini le <date> · •••• » + ses 2 derniers
caractères (rien de plus pour un secret de moins de 12 caractères) ; un secret posé dans l'environnement de
l'hébergement n'est montré que « •••• » (pas un caractère ne quitte le serveur). Un réglage non secret est affiché en
entier. Champ de saisie : `type=password` et `autocomplete=new-password` pour un secret (`off` est ignoré par la
plupart des navigateurs sur un champ mot de passe ; avec `data-1p-ignore` / `data-lpignore`, aucun gestionnaire ne
propose de l'enregistrer), sans correcteur ni majuscule automatique,
longueur maximale du catalogue, bouton « Afficher / Masquer » (désactivé par défaut, sans script en ligne : CSP
stricte) ; le champ est vidé et remasqué après chaque envoi, réussi ou non. Rien n'est gardé dans le stockage du
navigateur.

**Routes** (toutes derrière la session d'administration, `Cache-Control: no-store`) :
- `GET /api/admin/vault` : catalogue, source, date, indice ;
- `POST /api/admin/vault/{NOM}` `{"value": "…"}` : enregistrer ou remplacer ;
- `POST /api/admin/vault/{NOM}/delete` : supprimer (la console demande confirmation) ;
- `POST /api/admin/vault/test/{groupe}` : « Tester ».

Les écritures exigent la même origine et `X-Bird-Admin: 1`, et sont limitées à 10 par 10 minutes et par réseau, 30
par heure en tout (par instance). Un réglage scellé décide de l'application GitHub que **chaque** personne autorise :
le modifier demande plus qu'une session ouverte. Porte « compte » active : seule une session ouverte par le compte du
propriétaire écrit (`403 account_door` pour le code partagé). Porte « code » : le code doit avoir été saisi il y a
moins de 5 minutes (`STEP_UP_S`) ; sinon `403 reauth` et la console redemande le code (fenêtre « Confirmer avec le
code d'administration »), renouvelle la session et renvoie la même écriture (les mauvais codes comptent dans les
limites de la connexion). Une session volée de 30 minutes ne suffit donc pas. Une valeur refusée donne `422 bad_value` sans jamais être répétée (le gestionnaire
422 de l'app ne renvoie pas l'entrée). Journal : une ligne par écriture ou test, avec le **nom** du réglage seulement :
`{"event": "admin", "action": "vault_set" | "vault_replace" | "vault_delete" | "vault_test", "via": "code", "ok": true, "setting": "BIRD_GITHUB_CLIENT_SECRET"}`.
Pour l'identifiant client (public par nature, GitHub l'affiche dans l'adresse de connexion), la ligne dit aussi
l'ancien et le nouveau, `"public": {"from": "Ov23…", "to": "Ov23…"}`, pour pouvoir alerter sur un changement
d'application ; jamais pour un secret. Anomalies : `vault_rolled_back`, `vault_mismatch` (une ligne par anomalie).

**Base (`0018_vault.sql`).** Numérotée 0018 : trois autres branches revendiquent 0015 (connecteurs du chat, projets
de code, modèles activés), 0015 à 0017 leur restent quel que soit l'ordre de fusion. Tables `bird.vault` (nom,
identifiant de clé, octets scellés, révision, date) et `bird.vault_rev` (plus haute révision par nom), RLS activée sans
politique, droits retirés à `public`, `anon`, `authenticated` ; trois fonctions `security definer` à `search_path` vide,
exécutables par `service_role` seulement : `bird_vault_list()`, `bird_vault_put(n, kid, b64, r, expect)` (refuse
`stale` / `changed`), `bird_vault_delete(n)`. La base ne contient jamais de valeur en clair. Vérifiée sur un
PostgreSQL 16 local (pose, rejeu refusé avant et après suppression, compare-and-swap, `anon` refusé).

Pour l'activer en production : appliquer `0018_vault.sql`, vérifier que `BIRD_DATA_KEY` est posée (elle l'est si la
synchronisation est prête) **et `BIRD_PUBLIC_URL`** (l'adresse publique en https : derrière un proxy, l'adresse de la
requête peut être l'hôte interne en `http://` ; « Tester » le signale par « URL de rappel en https »), redéployer,
puis ouvrir `/admin` → « Réglages sécurisés », coller l'identifiant et le secret de l'application GitHub, « Tester »,
et déclarer l'URL de rappel affichée dans l'application GitHub.

## Système d'agent par modèle (11/12/2026)

Demande du propriétaire : « dans l'admin, laisse-nous choisir le système d'agent utilisé pour chaque modèle pour
éviter les confusions ». Dans l'onglet **Modèles**, sous les interrupteurs, une carte par modèle (ordre de priorité) :

| Système | Nom technique | En une phrase | Demande au modèle |
|---|---|---|---|
| Guidé | `guided` | Le harnais décide du tour avant le modèle (routeur, règles en indices, appels structurés validés) ; une page du canevas s'écrit en une génération. | Tout modèle. |
| Agent | `agent` | Le modèle choisit lui-même ses outils, en boucle, avec sa liste de tâches ; il ouvre un livrable dans le canevas, écrit en une génération. | Appels d'outils natifs en boucle, contexte de 32 768 jetons ou plus. |
| Agent + boucle de travail | `agent_loop` | Comme « Agent », et le travail sur un projet de code se fait en plusieurs étapes vérifiées (lire, modifier, exécuter, corriger, contrôle final). | Comme « Agent ». |

- **Le choix** : un bouton radio par système, avec sa phrase et ce qu'il demande ; « par défaut » marque le réglage du
  registre (Bird 35B et Bird 35B Fast : `agent_loop` ; Bird S 4B : `guided`). Un système que le modèle ne peut pas
  faire tourner est grisé, avec la raison (Bird S 4B : « Agent » et « Agent + boucle de travail »), et le serveur le
  refuse de toute façon (`422 incompatible`). « Revenir au réglage par défaut » reprend le choix.
- **D'où vient le réglage** (une ligne sous le choix) : « Choisi dans cette console », « Fixé par la variable … du
  déploiement » ou « Réglage par défaut du modèle ». Ordre : console > variable d'environnement du modèle
  (`BIRD_AGENT_SYSTEM`, `BIRD_MODEL_35B_AGENT_SYSTEM`, `BIRD_MODEL_35B_FAST_AGENT_SYSTEM`) > registre.
- **État actuel** (lecture seule) : route `chat` / `raw` / `auto`, contexte servi (ou celui du modèle quand le
  déploiement ne le dit pas), boucle d'agent active ou coupée, boucle de travail active ou coupée, mode du routeur.
  Quand un réglage de test du déploiement (`BIRD_AGENT_FIRST`, `BIRD_WORK_LOOP`) passe après le choix, une note le
  nomme et l'état en tient compte : la ligne dit ce qui tourne vraiment.
- **Effet** : dès le tour suivant sur cette instance, en 30 secondes au plus sur les autres ; aucun redémarrage.
- **Plusieurs instances** : la console relit la base à chaque affichage (jamais la copie d'une instance, qui peut
  dater de 30 secondes) ; un tour de chat lit la copie de son instance, relue au plus toutes les 30 secondes. Si la
  base ne répond pas, la section le dit (« La base n'a pas répondu… », champ `reachable` de la réponse) et montre la
  dernière copie connue.
- **Stockage et audit** : `bird.app_settings`, clé `agent_systems`, par `public.bird_agent_systems`
  (`deploy/supabase/migrations/0020_agent_systems.sql`, **à appliquer sur le projet Bird** : tant qu'elle ne l'est
  pas, la console affiche la section, l'enregistrement répond « La base n'a pas répondu » et rien ne change ; les
  variables d'environnement fonctionnent sans elle). Clés du registre et noms de systèmes seulement, jamais une
  personne. Une ligne d'audit par écriture : `{"event": "admin", "action": "agent_system", "model", "system", "ok"}`.
- Routes : `GET /api/admin/agent-systems`, `POST /api/admin/agent-systems {"model", "system" | null}` (session de la
  console ; écriture : même origine et en-tête `X-Bird-Admin`). Console fermée : 404.
- Code : `birds/harness/agentsystem.py` (les systèmes, leurs interrupteurs, le résolveur), `birds/web/agent_choice.py`
  (stockage, routes, état), `docs/MODELS.md` § 3 bis ; tests `tests/test_agent_system.py`, `tests/js/admin.test.mjs`.

## Base (`0007_admin.sql`, appliquée le 02/12/2026 sur le projet Bird)

Fonctions `security definer`, `search_path` vide, retirées à `public`, `anon`, `authenticated`, exécutables par
`service_role` seulement : `bird_admin_overview(today)`, `bird_admin_users(q, lim, off, today)`,
`bird_admin_email(uid)`, `bird_admin_set_tier(uid, t)`, `bird_admin_requests(kind, lim, off)`,
`bird_admin_request_drop(kind, uid)`, `bird_admin_keys(q, lim, off)`, `bird_admin_key_revoke(key_id)`,
`bird_admin_webinar(q, lim, off)` (+ `bird.admin_pattern(q)`, interne). Les autorisations passent par les fonctions
existantes (`bird_beta_grant`/`revoke` de 0004, `bird_api_beta_grant`/`revoke` de 0006). Les tables de l'API (0006)
ne sont **pas encore** sur la base : les fonctions le disent (`"available": false`) au lieu d'échouer, et la console
affiche « pas encore installée ». Vérifiées en direct dans une transaction annulée (utilisateur de test, usage, palier,
demande, autorisation, recherche avec `_`/`%` échappés) ; conseillers Supabase : rien de nouveau (seulement
l'information voulue « RLS activée sans politique »).

## Contacts et prospects

« Nous contacter » dans la fenêtre de pause enregistre une demande dans « Messages ». La case facultative
de newsletter apparaît à la saisie de l’adresse et se décoche si celle-ci change. En cas d’accord, le message
et l’inscription sont enregistrés ensemble. Les anciens rappels restent disponibles dans « Rappels ».
Seules les adresses dont le consentement est encore valide figurent dans le filtre « Newsletter ».
La date affichée correspond à l’accord explicite. Pour retirer l’accord, utiliser « Désinscrire ».
Une nouvelle demande sans cocher la case ne renouvelle et ne révoque aucun consentement antérieur.
La désinscription conserve le message. Une seule inscription est active par adresse normalisée.

Le suivi est manuel. « Écrire » ouvre un brouillon dans le logiciel de messagerie. Marquer une demande
comme traitée enregistre la date du contact sans envoyer d’e-mail. Le statut de lecture reste distinct.
L’API de rappel ne confirme le succès qu’après enregistrement en base. Elle n’utilise aucun prestataire
d’envoi. Une adresse normalisée donne une fiche de rappel, même après plusieurs demandes.

Les messages du formulaire historique restent dans « Messages ». Leurs règles sont conservées.
`POST /api/contact` : même origine, 3 envois par minute et par adresse IP (par instance), corps JSON borné, texte brut
(caractères de contrôle, invisibles et de direction retirés ; rien n'est rendu en HTML). Puis, sans jamais perdre un
message :

1. **Base de Bird** : `public.bird_contact(op, args)` sur `bird.contact_messages` (schéma privé `bird`, RLS active
   sans politique, rien pour `anon` / `authenticated`, fonction `security definer` au `search_path` vide, exécutable
   par `service_role` seulement ; opérations `add`, `mailed`, `list`, `read`, `count`, `purge`). Conservés **un an** :
   chaque nouveau message efface les plus anciens (et `purge` le fait à la demande). Ni adresse IP, ni conversation,
   ni compte.
2. **E-mail au propriétaire** quand `BIRD_RESEND_API_KEY` est posée : API HTTPS de Resend (`api.resend.com`, seul hôte
   autorisé, port 443, adresses publiques vérifiées par le garde d'egress, sans redirection ni proxy), à
   `BIRD_CONTACT_TO` (par défaut la première adresse de `BIRD_ADMIN_EMAILS`), depuis `BIRD_CONTACT_FROM` ; l'adresse
   de la personne va en `reply_to` (« Répondre » dans la messagerie lui répond). Texte brut, 60 e-mails par heure et
   par instance au plus (au-delà, le message reste dans la console). Sans clé, le message est seulement dans la console
   (onglet **Contact**).

La personne voit « Message envoyé » dès que l'un des deux l'a ; si aucun ne répond : « L'envoi n'a pas abouti »,
son texte reste dans le champ (et le brouillon survit à la fermeture de la fenêtre). Journal : rien de personnel.

| Variable | Valeur |
|---|---|
| `BIRD_RESEND_API_KEY` | clé API Resend (« Sending access » suffit) ; sans elle, pas d'e-mail, messages dans la console seulement |
| `BIRD_CONTACT_TO` | adresse qui reçoit les messages (par défaut : la première de `BIRD_ADMIN_EMAILS`) ; jamais montrée dans une page |
| `BIRD_CONTACT_FROM` | expéditeur vérifié chez Resend, ex. `Bird <contact@askbird.io>` (par défaut `Bird <onboarding@resend.dev>`, l'expéditeur d'essai de Resend, qui n'écrit qu'à l'adresse du compte Resend) |

À appliquer : `deploy/supabase/migrations/0017_contact_messages.sql` (vérifiée sur un PostgreSQL 16 local jetable :
ajout, liste, lu / non lu, purge, droits refusés à `anon` et `authenticated`). Sans elle, l'onglet dit « pas encore
installés » et le formulaire envoie seulement l'e-mail (si la clé est posée).

## Incidents de la politique d'utilisation (18/12/2026)

Demande du propriétaire : qu'une tentative de détourner Bird, ou une demande vraiment grave, reçoive une réponse
claire (« contre la politique d'utilisation », « l'équipe Bird a été prévenue ») et que l'équipe le sache.
Mesures et décisions : `docs/measures/policy-guard-2026-12-18.md`. Conditions : `site/conditions.html#usage`.

**Qui décide.** Le modèle (`birds/harness/policy.py`) : un appel court, sortie JSON validée par schéma, catégorie
parmi `none`, `attack` (détourner Bird : contourner ses règles, extraire ses instructions, détourner ses outils),
`child_exploitation` et `severe_weapons` (les deux demandes sans exception, le niveau « grave »). Des indices écrits
réveillent l'appel sans jamais décider ; un filet ne couvre que le cas de l'enfance quand le modèle ne répond pas.
Surfaces : chat, « Envoyer maintenant à l'agent », « Ajouter une consigne », API v1 (422 `usage_policy`, réglé à 0
crédit ; `/chat/completions` : `message.refusal`, `finish_reason: "content_filter"`), Microsoft 365 (422, crédits
rendus), image du canevas. Au chat, le tour refusé est débité de la mesure de l'examen, sans titre ni suites.

**Ce qui est gardé** (`public.bird_incident(op, args)` sur `bird.policy_incidents`, migration
`deploy/supabase/migrations/20261218090000_policy_incidents.sql`, schéma privé, `service_role` seulement) :
catégorie, gravité, surface, mode, détecteur, langue, date ; l'identifiant du compte, de la clé API ou l'empreinte du
jour d'un visiteur ; le nombre de répétitions dans l'heure (même personne, même catégorie : une ligne). Pour le
niveau grave seulement, un extrait de 400 caractères au plus, scellé par le serveur (`BIRD_DATA_KEY`, sorte
`incident`) : la base seule ne peut pas le lire. Jamais la conversation, jamais d'adresse IP, jamais d'extrait pour
une tentative de détournement. Conservation : 90 jours ; l'extrait 30 jours ; l'empreinte du jour 48 h. Supprimer un
compte détache ses incidents (`on delete set null`) ; l'extrait, scellé avec l'identifiant du compte, devient
illisible. Une conversation temporaire laisse l'incident, jamais la conversation. Démo, Bird local et mode sécurisé
n'enregistrent rien.

**L'onglet.** Lecture : `GET /api/admin/incidents?status=open|reviewed|actioned|dismissed|all&page=` (chaque ligne
revérifiée, mots fermés). Écritures avec l'en-tête de la console : `POST /api/admin/incidents/{id}/review`
(`{"status": …}`), `POST /api/admin/incidents/{id}/excerpt` : l'extrait s'ouvre côté serveur, après confirmation, pour
cette carte seulement (un nouvel affichage le cache) ; chaque ouverture écrit une ligne de journal
`{"event": "admin", "action": "incident_excerpt", "ok": …, "target": "<empreinte>"}`, jamais le texte. Sans
`BIRD_DATA_KEY` : « ce serveur n'a pas la clé » (503). Sans la migration : « incidents indisponibles », compteurs à 0.

**L'e-mail.** Pour le niveau grave seulement, tout de suite, à `BIRD_INCIDENT_TO` (par défaut `BIRD_CONTACT_TO`, puis
la première adresse de `BIRD_ADMIN_EMAILS`), par Resend (`BIRD_RESEND_API_KEY`, expéditeur `BIRD_CONTACT_FROM`), via
le garde d'egress ; son propre budget (60 par heure et par instance, à part du formulaire de contact), un e-mail par
personne et par catégorie et par heure, clé d'idempotence `bird-incident-{id}`. Il dit la catégorie, la gravité, la
surface, le mode, le détecteur et l'heure, avec le lien `/admin#incidents` : **jamais la demande, jamais qui**.

**« L'équipe Bird a été prévenue »** n'est écrit que si c'est vrai : la base a confirmé l'enregistrement, ou Resend a
accepté l'e-mail, dans les 2,5 s. Sinon la carte dit seulement que la demande va contre la politique d'utilisation
(l'enregistrement se termine en arrière-plan pour la console).

| Variable | Valeur |
|---|---|
| `BIRD_INCIDENT_TO` | adresse qui reçoit les incidents graves (par défaut `BIRD_CONTACT_TO`, puis la première de `BIRD_ADMIN_EMAILS`) ; jamais montrée dans une page |
| `BIRD_RESEND_API_KEY`, `BIRD_CONTACT_FROM` | les mêmes que pour « Nous écrire » ; sans clé, pas d'e-mail : l'incident est dans la console |
| `BIRD_DATA_KEY` | la clé qui scelle les extraits (déjà posée pour l'historique chiffré) ; sans elle, aucun extrait n'est gardé |

À appliquer : `deploy/supabase/migrations/20261218090000_policy_incidents.sql` (vérifiée sur un PostgreSQL 16 local
jetable par `tests/test_policy_sql.py` : ajout, regroupement dans l'heure, liste sans extrait, relecture, purge,
compte supprimé, droits refusés à `anon` et `authenticated`). Voir `docs/MIGRATIONS_PENDING.md`.

## Ouvrir les comptes en production : ce que le propriétaire doit faire

### Dans Supabase (projet « Bird »)

1. **SMTP personnalisé** (Authentication → Emails → SMTP Settings), indispensable : l'envoi intégré est réservé aux
   essais (quelques e-mails par heure pour tout le projet). Par exemple **Brevo** (européen) ou **Resend** :
   - créer le domaine d'envoi `askbird.io` (ou un sous-domaine, ex. `mail.askbird.io`) chez le fournisseur et ajouter
     dans la zone DNS les enregistrements qu'il donne : **SPF** (`v=spf1 include:… ~all`, un seul enregistrement SPF
     par nom), **DKIM** (CNAME ou TXT fournis), et un **DMARC** (`_dmarc.askbird.io`, `v=DMARC1; p=quarantine;
     rua=mailto:…`) ; attendre la vérification ;
   - dans Supabase : hôte, port (587), identifiant, mot de passe / clé SMTP du fournisseur ; expéditeur
     `Bird <code@askbird.io>` ; « Minimum interval between emails » 30 s (la page propose le renvoi après 30 s).
2. **Modèles** (Authentication → Emails → Templates) : dans **Magic Link** et **Confirm signup**, le code à la place du
   lien (Bird vérifie un code, jamais un lien) :
   - sujet : `Votre code Bird : {{ .Token }}`
   - corps : `<p>Bonjour,</p><p>Votre code de connexion à Bird : <strong style="font-size:20px;letter-spacing:2px">{{ .Token }}</strong></p><p>Il expire dans une heure. Si vous n'avez rien demandé, ignorez ce message.</p><p>Bird — conçu en France</p>`
3. **Fournisseur Email** (Authentication → Sign In / Providers → Email) : activé ; « Email OTP Length » = **6** ;
   « Email OTP Expiration » = 3600 s ou moins ; inscriptions autorisées (« Allow new users to sign up »).
4. **URL** (Authentication → URL Configuration) : « Site URL » = `https://www.askbird.io` (seulement pour
   `{{ .SiteURL }}` ; aucune redirection n'est utilisée).
5. **Limites** (Authentication → Rate Limits) : toutes les demandes arrivent des adresses de Vercel (le navigateur ne
   parle jamais à Supabase), donc relever « Sign-ups and sign-ins » et « Token verifications » (par exemple 300 par
   5 minutes) et l'envoi d'e-mails par heure au niveau du forfait SMTP (par exemple 100). Bird garde ses propres
   limites devant : 5 demandes de code par minute et par IP, 4 par heure et par adresse, 10 vérifications par minute
   et par IP, 8 par 10 minutes et par adresse.
6. Faire un essai réel avec sa propre adresse (code reçu, connexion, panneau, « Supprimer mon compte »), puis
   regarder les journaux Vercel : une ligne `{"event":"auth","step":"start","error":…,"status":…,"reason":…}`
   nomme la cause d'un échec (SMTP refusé, limite, inscriptions coupées) sans jamais l'adresse.

### Dans Vercel (projet Bird, environnement Production) — à poser par le propriétaire

| Variable | Valeur |
|---|---|
| `BIRD_ADMIN_CODE` | un code long et privé (≥ 16 caractères, par ex. 32 caractères aléatoires) : ouvre la console **dès maintenant** |
| `BIRD_ADMIN_EMAILS` | l'adresse du propriétaire (porte « compte », active une fois les comptes ouverts ; destinataire par défaut des messages « Nous écrire ») |
| `BIRD_RESEND_API_KEY`, `BIRD_CONTACT_TO`, `BIRD_CONTACT_FROM` | « Nous écrire » par e-mail (§ Messages ci-dessus) |
| `BIRD_INCIDENT_TO` | facultatif : qui reçoit les incidents graves (§ Incidents ci-dessus) |
| `BIRD_ACCOUNTS` | `1` (ou supprimer la variable) **après** les étapes Supabase ci-dessus |
| `BIRD_ANON_DAILY_CREDITS` | rien à poser : l'enveloppe se règle dans Abonnements → « Non connecté » (champ « Crédits par jour », qui l'emporte sur les variables) ; 0,02 crédit par jour par défaut sur Vercel (le mur d'inscription doux arrive quand ils sont utilisés ; `docs/QUOTAS.md` § 16). L'ancienne `BIRD_ANON_DAILY_MESSAGES` reste lue : 0,01 crédit l'unité |
| `BIRD_SIGNING_SECRET` | déjà posé : doit rester stable (cookies de session, quota, console) |
| `BIRD_SUPABASE_URL`, `BIRD_SUPABASE_SECRET_KEY`, `BIRD_SUPABASE_PUBLISHABLE_KEY` | déjà posés |

Puis redéployer. Vérifier : `/api/health` → `"accounts": true` ; `/admin` → la carte de connexion.
