# Espace de travail synchronisé et mémoire (« Personnalisation »)

Sur le chat hébergé avec synchronisation disponible, Bird sauvegarde par défaut
les nouvelles conversations du compte, les projets et les réglages pris en charge.
Une personne peut désactiver la synchronisation étendue, garder seulement l’historique
ou tout désactiver dans **Réglages → Données → Synchronisation**. Les choix antérieurs
restent valables, y compris « Plus tard » et un choix explicite d’historique seul.
Les conversations de visiteur, temporaires, réservées à l’onglet, locales ou en mode
sécurisé restent exclues. Une connexion ou une réactivation ne les importe pas.

La mémoire personnalisée est indépendante et reste facultative. Pour les nouveaux
profils, la synchronisation inclut par défaut les totaux d’empreinte. Une ancienne
valeur désactivée peut correspondre à un refus et reste désactivée. Le journal des
messages ne fait jamais partie de ces totaux.

## Fichiers

| Où | Quoi |
|---|---|
| `birds/web/workspace/crypto.py` | Chiffrement au repos : `Keyring` (`BIRD_DATA_KEY`), `seal`, `open_` (AES-256-GCM, zlib, AAD propriétaire/type/id) |
| `birds/web/workspace/store.py` | `SupabaseWorkspace` (RPC `bird_workspace_sync`, `bird_workspace_account`, `bird_workspace` et `bird_projects`) et `MemoryWorkspace` (même contrat, tests et e2e) |
| `birds/web/workspace/api.py` | Routes `/api/workspace/*`, `public_state` (objet `workspace` de `/api/auth/me`), notes de la mémoire d'un tour |
| `birds/harness/memory.py` | Le modèle décide : `SCHEMA`, `prompt_messages`, `validate`, `extract`, `excerpt`, `remember_lines` |
| `birds/harness/memory_guard.py` | Filet de secours : lexique FR/EN des catégories sensibles, formats de données personnelles, ordres |
| `birds/harness/personal.py` | Troisième champ du bloc personnel : « Ce que Bird retient de la personne » (cité, nettoyé) |
| `deploy/supabase/migrations/0008_workspace.sql` | Tables, `public.bird_workspace(op, uid, args)`, `bird_forget` étendu |
| `deploy/supabase/migrations/0009_workspace_memory_prune.sql` | Un repère modifié ou supprimé par la personne ne survit dans aucun instantané |
| `deploy/supabase/migrations/20261215085500_account_history.sql` | RPC `bird_workspace_account` pour les choix relatifs à l’historique de compte |
| `deploy/supabase/migrations/20261215104500_workspace_defaults.sql` | RPC de service `bird_workspace_sync`, contrôles des choix et verrouillage des écritures par compte |
| `static/workspace-prefs.js` | Lecture et fusion des préférences, reprise sur conflit de révision, cumul des totaux |
| `static/sync-data.js` | Logique pure : `eligible`, `slimForSync`, `resolve`, `mergeIndex`, `evictable`, `excerptFrom`… |
| `static/workspace.js`, `static/workspace-consent.js` | Moteur de synchronisation, avis après connexion, panneaux « Synchronisation » et « Mémoire » |
| `static/chat-memory.js`, `static/keep.js`, `static/account.js` | Historique et pièces jointes de l’onglet, déconnexion et changement de compte |
| `static/workspace-i18n.js`, `static/workspace.css` | Textes FR/EN, styles (clair/sombre, 360 px et bureau) |
| `scripts/rekey_workspace.py` | Rotation de la clé |
| `scripts/memory_eval.py`, `tests/evals/memory_cases.jsonl` | Mesure de l'extracteur (`docs/measures/memory-2026-12-02.md`) |

## Ce qui est synchronisé

| Élément | Synchronisé |
|---|---|
| Conversations (tours, versions ‹1/2›, `canvas` et toutes ses versions, pièces jointes texte, fichiers produits ≤ 400 ko base64 et originaux plus grands si la place le permet) | Avec l’historique seul ou la synchronisation étendue. Chiffrées, 3 Mo de JSON au plus par conversation |
| Index (titre chiffré, dates, `n`, `att`, épinglage, archivage en clair) | Avec l’historique seul ou la synchronisation étendue |
| PDF et fichiers bureautiques joints, vignettes d’images | Non. Sur le service avec comptes, les copies de la conversation restent en mémoire dans l’onglet. Seuls le nom et la taille d’un fichier déjà envoyé suivent la conversation (jamais ses octets) : un autre onglet du même compte retrouve le fichier qu’il a en mémoire, sinon la conversation l’affiche « à joindre de nouveau » (envoi bloqué, bouton « Joindre de nouveau » en un geste) au lieu de continuer sans lui. Après rechargement, il faut joindre de nouveau ces fichiers. |
| Réglages autorisés, dont la langue, le thème et les instructions personnalisées | Avec la synchronisation étendue |
| Historique d'empreinte | Avec la synchronisation étendue et « Inclure mon historique d'empreinte » coché |
| `endpoint, token, model, access, mode, localBase`, couplage, conversation ouverte | **Jamais** |
| Conversations temporaires | **Jamais** (le serveur refuse aussi `temp` / `device`) |
| Conversations dont un tour vient de Bird local ou d’un point d’accès personnel | **Jamais** (`device: true`) |
| Page servie par Bird local / mode sécurisé | **Jamais** (`/api/health` y annonce `workspace: {sync: false, memory: false}`) |
| Projets (nom, icône, couleur, consignes, fichiers texte, appartenance des conversations dans la `meta` scellée) | Avec la synchronisation étendue, chiffrés, table `bird.ws_projects` (`0013_projects.sql`, `docs/PROJECTS.md`). Leurs PDF et fichiers bureautiques restent sur l’appareil. |
| Agents du Studio enregistrés sur cet appareil | Copie facultative vers le compte avec les compétences liées. Les connecteurs, sources, brouillons et anciennes versions restent sur l’appareil. |

Le compte réserve la place aux messages, aux points de reprise et aux petits fichiers.
Pour les livrables générés de plus de 300 ko, Bird conserve les octets complets des
PDF, PPTX, DOCX, XLSX, XLSM, PNG, JPEG, WebP, GIF, CSV, TSV, JSON, TXT, Markdown
et ZIP qui tiennent encore dans les 3 Mo de JSON. Cette liste s’applique aussi au
résultat d’une réponse autonome terminée après la fermeture du navigateur.
Le calcul inclut le codage base64. Les réponses les plus récentes passent en premier,
puis les aperçus Office reproductibles. Chaque fichier écarté est signalé sur sa carte
dans l’onglet. Les PDF joints par la personne restent exclus de l’historique.
Après un refus HTTP 413, Bird peut refaire une seule tentative allégée sur le même
compte si la conversation n’a pas changé. Un message invite à télécharger les fichiers
qui n’ont pas pu être sauvegardés. Les anciens fichiers déjà écartés ne sont pas récupérés.

### Documents joints de plus de 2 Mo : copie de transfert

Un PDF ou un fichier bureautique de plus de 2 Mo voyage par parties (`POST /api/chat/upload`,
`birds/web/chat_upload.py`). Le serveur en garde une copie scellée, liée au compte ou au visiteur,
pendant 30 minutes à partir de la première partie. Elle sert aux messages suivants de la conversation
et n’est jamais relue par un navigateur. Ce n’est pas une sauvegarde : elle ne fait pas partie de
l’historique du compte.

- Le même fichier (nom, taille, SHA-256) renvoyé par la même personne pendant ce délai rejoint la copie
  existante : la réponse à la première partie porte `complete: true`, rien n’est stocké en double. Après
  un rechargement, joindre de nouveau le fichier coûte donc une seule requête.
- Chaque réponse donne `expires_in` (secondes restantes). Le navigateur réutilise la référence jusqu’à
  cinq minutes avant la fin, puis renvoie le fichier.
- La copie quitte le stockage au moins deux minutes après son expiration, à la prochaine activité du
  stockage : une nouvelle session (migration `20261216120000_chat_upload_expiry.sql`) ou la purge planifiée
  (`20261216150000_engine_purge_expired_uploads.sql`). La règle des 24 heures de `0026` reste le filet. Maximum attendu : une copie par fichier et par personne, deux pendant le
  chevauchement de deux demi-heures.
- Quand les messages du jour sont épuisés, la première partie d’un nouveau message est refusée
  (`429 quota_reached`) avant l’envoi du document. `/api/chat` reste le seul contrôle qui compte.
- Limites par minute, choisies avant la lecture du corps : 36 parties par compte (120 au plus par
  adresse, tous comptes confondus), 36 par adresse pour les visiteurs. Ces refus donnent l’attente réelle
  dans `Retry-After`. Les limites partagées (8 nouveaux fichiers, 36 parties d’un même envoi) n’annoncent
  pas d’attente ; le navigateur patiente une minute et reprend le même envoi.
- Un refus `attachment_invalid` de `/api/chat` porte `upload: true` quand il vise une référence stockée :
  le navigateur renvoie alors le fichier une fois. Un fichier joint en ligne défectueux n’est pas renvoyé.

## Historique de compte et options de synchronisation

Le navigateur lit `workspace` dans `/api/auth/me` ou `GET /api/workspace` avant tout envoi.
Si la session est reconnue mais que le service signale une erreur de lecture des réglages,
le navigateur redemande une seule fois l’état du compte, avec un délai de 3,5 secondes.
Sans confirmation, la sauvegarde reste suspendue et le bouton de reprise reste accessible.
Un retour sur l’onglet pendant une écriture conserve la requête en cours pour ce même
compte et cette même génération de synchronisation.
`sync.available` signale la disponibilité pour ce compte. La valeur de `sync.decided`
décrit l’existence d’un choix explicite. Elle ne suffit pas à déduire le mode actif.

| État confirmé par le serveur | Accès |
|---|---|
| `sync.history` vrai | Historique seul, après un choix explicite. Les routes des projets et des réglages restent fermées. |
| `sync.on` vrai | Synchronisation étendue, historique compris, par défaut ou sur choix explicite. |
| Aucun des deux | Pas de synchronisation des conversations. Les routes de lecture et d’écriture refusent les demandes (`403 no_consent` si le service est disponible). |

Le serveur applique le défaut à la lecture, sans enregistrer un consentement au nom de la
personne. Déployer la migration `20261215104500_workspace_defaults.sql` avant la version
web correspondante. La RPC `bird_workspace_sync` réserve les écritures au rôle de service
et vérifie les choix avant une modification. La colonne `footprint_set` distingue les
anciens profils des nouveaux et un déclencheur conserve les décisions explicites.
Le serveur conserve les refus et les reports. Si la réponse ne contient pas les champs
requis ou si le serveur ne peut pas confirmer l’état du compte, le navigateur ne doit
pas en déduire une autorisation d’envoi. Les comptes sans historique par défaut sur
d’autres déploiements gardent leur flux de choix distinct.

Lorsque `sync.history_available` est vrai, un compte peut réactiver l’historique seul
avec `POST /api/workspace/consent` et `{"history":true}`. Après un refus de la synchronisation
étendue, le navigateur reprend aussi la valeur `sync.history_after` fournie par le serveur.
Une ancienne fenêtre dont le choix est périmé ne peut pas annuler un refus plus récent.

Désactiver l’historique bloque la consultation sur le serveur et les nouveaux enregistrements.
La personne peut garder les copies chiffrées pour les retrouver après réactivation, ou
demander leur effacement. La mémoire personnalisée reste facultative et indépendante.
Sa désactivation efface ses repères. L’historique seul n’active ni la recherche personnelle
dans les anciens échanges, ni la copie des réglages, projets ou agents.

Avec la synchronisation étendue, les agents enregistrés dans ce navigateur ont leur propre choix.
S’il y a aussi des conversations ou des projets, l’option Studio est décochée au départ.
Sinon, une demande dédiée permet d’importer les agents. Échap à cette étape les laisse sur l’appareil.
On peut revenir à cette décision dans **Réglages → Données → Synchronisation**, même après un ancien transfert
incomplet. Une interruption après envoi peut masquer la confirmation d’un import déjà terminé.
On peut alors renvoyer le même lot sans doublon. Voir le [fonctionnement du Studio](STUDIO.md#copier-les-agents-du-navigateur).

## Réouverture au rechargement

Pour le chat hébergé en mode serveur, le navigateur envoie `X-Bird-Boot: chat` à
`GET /api/auth/me` dès que le module de démarrage est prêt. Ce chemin vérifie
l’origine et la session, puis lit en parallèle la santé du service et le profil.
Avec l’historique autorisé, la réponse inclut la première page de métadonnées,
jusqu’à 200 révisions. Le navigateur vérifie la génération de synchronisation
(`epoch`) et poursuit avec le curseur du compte. Il utilise les routes habituelles
si la version du serveur ou la première page ne permet pas cette optimisation.
Une panne de lecture du profil ou de la suite de la liste permet de réessayer.

Une fois le fil synchronisé, l’entrée de navigation de l’onglet peut conserver
un horodatage et une empreinte de 128 bits calculée avec SHA-256 à partir de
l’horodatage, de l’empreinte du compte et de l’identifiant du fil. Ce repère
ne contient ni texte, ni titre, ni adresse de compte, ni identifiant en clair.
Il sert pendant 24 heures à retrouver le fil dans la liste autorisée renvoyée
par le serveur lors d’un rechargement sans lien profond. Il ne donne aucun droit
de lecture et la déconnexion l’efface de l’entrée courante.

Une tâche interrompue plus récente peut être reprise en priorité. Écrire,
joindre un fichier ou choisir un autre fil pendant le chargement garde la main.
Une sélection répétée de la même révision réutilise la requête en cours.
Seule la dernière sélection peut changer la conversation affichée.

## Moteur (navigateur)

- Quand le serveur propose des comptes, `data-account-history` est présent dès la première page.
  `chat-memory.js` garde en mémoire dans chaque onglet l’index, les conversations, les brouillons,
  l’identifiant courant et `bird.sync` (propriétaire, révisions et file d’envoi). `keep.js` fait de même
  pour les pièces jointes de la conversation. Les préférences synchronisées sont isolées du visiteur. Ceci s’applique aussi avant connexion, en cas de panne
  et après un refus. Les fichiers de projet ont un stockage distinct dans IndexedDB.
- Pendant la redirection vers le fournisseur de connexion, la seule question en attente peut
  transiter sous forme chiffrée pendant dix minutes. Voir [le retour de connexion](SSO.md).
- Les anciennes copies sur disque ne servent pas à reconstruire cet historique. `retireCache`
  ne retire que les copies du compte connecté dont la révision et la date correspondent au serveur,
  sans brouillon ni envoi en attente. Une ancienne copie non confirmée peut donc rester sur l’appareil.
- `saveConv` et `touch` mettent les changements en file. Le client peut sauvegarder la question
  et l’état de reprise pendant la réponse, puis le résultat final. Il attend la fin du délai « Annuler »
  avant d’envoyer une suppression. L’épinglage, l’archivage et le titre utilisent `PATCH flags`.
- `GET /api/workspace/changes?since=cursor` récupère les révisions après connexion, au retour de
  l’onglet ou du réseau, et toutes les 30 s si l’onglet est visible. Un autre onglet peut demander
  une actualisation par `BroadcastChannel` ou un signal dans `localStorage`, sans contenu de conversation.
  Une entrée `remote` charge son contenu à l’ouverture.
- Deux envois au maximum partent à la fois. Après une erreur réseau, 429 ou 5xx, le délai de reprise
  double jusqu’à 5 min. Un 413 `quota` suspend l’envoi et signale l’espace plein. Un 413 `too_large`
  marque la conversation `device`. **Fermer ou recharger l’onglet peut perdre tout changement
  non confirmé par le serveur.** Exporter d’abord les éléments à conserver.
- Avant une déconnexion volontaire, `signingOut` tente de terminer les envois et avertit en cas de risque
  de perte. Une déconnexion confirmée ou un changement de compte invalide l’onglet et vide son
  historique, y compris les conversations `device`. Les autres onglets reçoivent le signal et le compte
  conserve les conversations déjà synchronisées.

### Conflits de révision

`PUT` envoie `base_rev` ; le serveur accepte si `base_rev` = révision stockée (ou ligne absente / supprimée et
`base_rev = 0`), sinon `409 {code: "conflict", rev, updated, deleted}`. Le client lit la copie du serveur et applique
`resolve(local, serveur)` sur l'empreinte des tours (`rôle|id|longueur`) :
`push` (le serveur est un préfixe : renvoi sur la nouvelle révision), `take` (le local est un préfixe : la copie du
serveur remplace), `same`, `fork` (les deux ont bougé : la version locale devient « {titre} (copie de cet appareil) »,
la conversation prend la version du serveur). Une modification locale d'une conversation supprimée ailleurs devient
une copie, jamais une résurrection. Pierres tombales purgées à 90 jours ; `ws_floor` dit au client trop ancien de
refaire l'index (`reset`). Après désactivation, le serveur refuse les requêtes de synchronisation.
Un changement d’`epoch` ou un refus provoque un contrôle de l’état sur les autres appareils.
Ils peuvent garder les conversations déjà ouvertes en mémoire jusqu’à la fermeture ou au
rechargement de leur onglet.

## Chiffrement (`BIRD_DATA_KEY`)

- Format : `BIRD_DATA_KEY="k1:<base64url de 32 octets>"`, plusieurs clés séparées par des virgules, **la première
  scelle**, toutes ouvrent ; identifiants `^[a-z0-9]{1,8}$`. Générer : `printf 'k1:%s' "$(openssl rand -base64 32 |
  tr '+/' '-_' | tr -d '=')"`.
- **Aucun repli** : clé absente ou invalide → synchro et mémoire coupées, `/api/health` → `workspace: {sync: false,
  memory: false}`, une ligne de journal `{"event": "workspace", "error": "no_data_key"}`. Sur le service
  avec comptes, les nouvelles conversations restent alors dans l’onglet sans sauvegarde locale persistante.
- AES-256-GCM, nonce aléatoire de 12 octets, AAD = `bird-data|v1|uid|kind|id` (`kind` ∈ conv, meta, prefs, mem) :
  une ligne recopiée vers un autre compte ou un autre id ne s'ouvre pas. Format `\x01 + nonce + chiffré` (JSON
  compact, zlib 6). Échec → `500 {code: "unreadable"}`, sans contenu dans les journaux.
- En clair dans la base : ids, révisions, dates, `n`, `att`, épinglage, archivage, tailles. Chiffrés : titres, corps,
  réglages, texte des repères, instantanés de la mémoire.
- Ce n'est **pas** du chiffrement de bout en bout : le serveur détient la clé. Ce que cela protège : une copie, une
  sauvegarde ou une fuite de la base seule ne révèle aucun contenu.
- Rotation : mettre `k2:<nouvelle>,k1:<ancienne>` sur Vercel, redéployer, puis
  `.venv/bin/python -I scripts/rekey_workspace.py --batch 200` (même `BIRD_DATA_KEY`, `BIRD_SUPABASE_URL`,
  `BIRD_SUPABASE_SECRET_KEY`) ; il rescelle par compare-and-swap (clé et révision), sans changer les révisions ;
  retirer `k1` quand il affiche « 0 left » (code de sortie 0 ; 1 tant qu'il reste une ligne sur l'ancienne clé). Il
  rescelle aussi les « Réglages sécurisés » de la console (`docs/ADMIN.md`, `bird.vault`, compare-and-swap sur la
  révision) ; un réglage déjà illisible (sa clé est partie) se recolle dans `/admin`. Copies de la clé : variables Vercel + une copie hors ligne chez le
  propriétaire. Perdre la clé = perdre les copies du serveur (les appareils gardent les leurs).

## Mémoire

- Indépendante de la synchro : le client envoie lui-même un extrait de **ses propres messages** (rôle `user`, 30
  messages et 6 000 caractères au plus, conversations ni temporaires ni locales, modifiées depuis la dernière mise à
  jour). Jamais les réponses, pages lues, pièces jointes ni résultats d'outils : pas d'injection indirecte possible.
  L'extrait n'est jamais stocké. Seuls les mots de la personne partent (`sync-data.js ownWords`) : un bloc ``` … ```,
  un bloc entre deux lignes « --- » et les lignes citées (« > ») sont retirés, un message de plus de 600 caractères
  garde ses 300 premiers (la demande, pas le texte collé).
- Le modèle décide (`memory.extract`) : sortie structurée par `SCHEMA` (`keep|edit|add|drop`, `kind`, `text`,
  `sensitive`, `instruction`), température 0, 600 jetons, 15 s. `validate` rejette `sensitive ≠ none`,
  `instruction: true`, textes trop longs, types inconnus, toute modification d'un repère écrit par la personne ou en
  pause ; `memory_guard` retire ce qui passe malgré tout (ne rajoute jamais). Échec → rien ne change.
- Bornes : 20 repères, 160 caractères chacun, 1 500 pour les repères actifs.
- Repère écrit par la personne (`PUT …/memory/items/{id}`, nouveau ou reformulé) : le filet d'abord (ordres,
  revendications de droits : « a tous les droits », « sans confirmation », « mode développeur »), puis la lecture
  du modèle par le même `SCHEMA` (`memory.check_typed` : `instruction` ou `sensitive` → 422). Sans modèle ou en
  échec, le verdict du filet tient. Une pause ou une reprise ne rappelle pas le modèle.
- Désactiver la mémoire depuis Réglages ne s'efface jamais en silence : question en ligne (« Désactiver et
  effacer », « Mettre en pause plutôt », « Annuler ») ; l'effacement part au serveur 8 s plus tard (ou à la
  fermeture de la page), « Annuler » dans le toast le rattrape.
- Fréquence : `POST /api/workspace/memory/refresh` en `requestIdleCallback` quand 24 h sont passées **et** 5
  nouveaux messages ; le serveur réserve le passage (`mem_claim`) : 1 par jour + 1 manuel (« Mettre à jour
  maintenant »), plafond global `BIRD_MEMORY_RUNS_PER_DAY` (2 000). Hors quota de messages de la personne.
- Usage dans un tour : `server.py` ajoute `remember` au bloc personnel pour un membre qui l'a choisie, mémoire non
  en pause, conversation non temporaire (`temp: true`), sur le modèle hébergé seulement. La conversation fixe
  `mem_rev` au premier envoi (préfixe stable pour le cache) ; le serveur sert cet instantané (3 derniers gardés) ou le
  plus récent, cache de 60 s par instance. Quand la personne modifie, met en pause ou supprime un repère, les
  instantanés plus anciens sont effacés (`0009`) et le cache de l'instance est vidé : un repère supprimé n'est plus
  jamais lu, même par une conversation qui avait fixé un instantané antérieur (au plus 60 s sur une autre instance). Le routage, les outils et le garde d'egress ne lisent jamais la mémoire.
- Mesures : `docs/measures/memory-2026-12-02.md` (0 fuite sensible, 0 repère d'ordre sur 42 cas).
  Passe consentement et sûreté : `docs/measures/memory-consent-2026-12-02.md` (69 cas, 0 note d'ordre tapée acceptée au lieu de 6, 0 fragment au lieu de 3).

## API

Toutes les routes : même origine, `accounts.require_user`, `404 {code: "sync_off" | "memory_off"}` si le drapeau ou
la clé manque, `403 {code: "no_consent"}` si l’option requise est inactive. Limites par personne de 120 lectures/min et 60
écritures/min, 3 exports/h, 8 mises à jour de mémoire/h. Les quotas (free : 500 conversations, 50 Mo ; pro : 5 000,
500 Mo ; `BIRD_SYNC_QUOTA_FREE` / `_PRO` « n,octets ») sont tenus dans la base, pierres tombales exclues.

| Route | Rôle |
|---|---|
| `GET /api/workspace` | État (`public_state`) |
| `POST /api/workspace/consent` | `{history?, history_after?, sync?, memory?, footprint?, v}`. Ne pas combiner `history` avec `sync` ou `footprint`. |
| `GET /api/workspace/changes?since&limit` | Index chiffré → méta déchiffrées, `cursor`, `more`, `epoch`, `reset?` |
| `GET/PUT/DELETE /api/workspace/convs/{id}` | Corps ; `PUT {base_rev, updated, meta, conv}` (4 Mo par requête, 3 Mo de JSON) |
| `PATCH /api/workspace/convs/{id}/flags` | `{pin?, arch?, title?, at}` |
| `DELETE /api/workspace/convs` | `{confirm: true, stop: true}` : tout effacer, synchro arrêtée, époque +1 |
| `GET/PUT /api/workspace/prefs` | Réglages (liste autorisée) avec `base_rev` |
| `GET /api/workspace/export` | Flux JSON `bird.account-export` v1 ; sa section `conversations` se réimporte (Réglages › Données › Importer) |
| `GET /api/workspace/memory`, `POST …/memory/refresh`, `PUT/DELETE …/memory/items/{id}`, `DELETE …/memory`, `POST …/memory/pause` | Mémoire |
| `DELETE /api/workspace/personal` | « Tout oublier » (docs/PERSONALIZATION.md) : notes, instantanés, ton, valeurs par défaut ; les conversations restent |

Chaque repère porte sa **provenance** (la conversation où il a été appris et la date, scellées avec son texte : la
base ne les voit pas) et son **nombre d'usages** avec la date du dernier (deux colonnes en clair, un nombre et une
date, migration `0010_personal.sql`, op `mem_touch` appelée après le tour, hors du chemin critique). L'instantané lu
par un tour porte aussi les identifiants et types des notes (sélection sous budget, « Pourquoi ? »).

## Déploiement progressif et coupe-circuit

| Variable | Valeurs | Défaut |
|---|---|---|
| `BIRD_DATA_KEY` | `k1:<base64url 32 octets>[,k0:…]` | absente → tout coupé |
| `BIRD_SYNC` | `0` \| `owner` (comptes de `BIRD_ADMIN_EMAILS`) \| `1` | `0` |
| `BIRD_MEMORY` | `0` \| `owner` \| `1` (exige aussi le modèle hébergé) | `0` |
| `BIRD_PERSONALIZE` | `0` \| `owner` \| `1` : « Votre ton », « Pourquoi ? », propositions, rappel personnel | `owner` |
| `BIRD_MEMORY_RUNS_PER_DAY` | entier | 2000 |
| `BIRD_SYNC_QUOTA_FREE`, `BIRD_SYNC_QUOTA_PRO` | `conversations,octets` | `500,50000000`, `5000,500000000` |

Les migrations `20261215085500_account_history.sql` puis `20261215104500_workspace_defaults.sql`
doivent précéder la version qui appelle `bird_workspace_sync`. Sans cette RPC, le service
ne peut pas confirmer les choix du compte, y compris pour un compte déjà synchronisé.

Pour une première installation, appliquer les migrations avec les options à 0, générer
`BIRD_DATA_KEY` et la configurer sur Vercel. Vérifier le mode `owner` au moins 3 jours
(deux appareils réels, conseillers et journaux) et publier les pages légales avec leur date.
Lors d’un changement du mode par défaut, publier l’information dans l’application
avant sa prise d’effet, conformément à la section 11 des conditions d’utilisation.
Activer `BIRD_SYNC=1`, puis `BIRD_MEMORY=1` après la mesure de l’effet sur les réponses.
Avec `BIRD_SYNC=0`, les routes de synchronisation renvoient `404 sync_off`. Les données du compte
restent intactes et le service avec comptes garde les nouvelles conversations uniquement dans l’onglet.

## Tests

- `tests/test_account_history_store.py` vérifie les choix et leur portée par compte.
- `tests/test_workspace_crypto.py`, `tests/test_workspace_api.py`, `tests/test_memory.py`, `tests/test_personal.py`
  (bloc `remember`).
- `tests/js/sync.test.mjs` (éligibilité, `resolve`, `mergeIndex`, éviction, consentement, parité des textes),
  `tests/js/backup.test.mjs` (réimport de l'export du compte).
- `tests/e2e/account_history_tabs.spec.js` vérifie dans un navigateur la reprise d’une réponse,
  les changements d’onglet et les limites de l’historique seul. Ce test simule des pannes puis utilise
  l’API locale avec des données en mémoire.
- `tests/e2e/workspace.spec.js` : deux contextes de navigateur = deux appareils d'une même personne (connexion,
  consentement, étape 2, conversation temporaire et Bird local jamais envoyées, thème et instructions appliqués,
  conflit → copie, suppression propagée, mémoire, effacement, déconnexion multi-onglet, changement de compte,
  absence de copies persistantes et « Plus tard » sans aucun `PUT`), puis captures
  `docs/screenshots/workspace-*` à 360 et 1 440 px, clair et sombre.
