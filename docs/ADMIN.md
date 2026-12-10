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
| Clés API | toutes les clés (actives d'abord), recherche par adresse ou préfixe, **Révoquer** (jamais l'empreinte de la clé) |
| Webinaire | inscriptions paginées, recherche, **Exporter en CSV** (UTF-8 avec BOM pour Excel, cellules commençant par `= + - @` neutralisées) |
| Modèles | un interrupteur par modèle hébergé, dans l'ordre de priorité : un modèle en pause n'est jamais utilisé, réveillé ni pris en relais ; tout mettre en pause est possible (confirmation), le chat dit alors « Bird est en bêta » avec « Nous écrire » (formulaire, jamais l'adresse du propriétaire en clair). Choix dans la base (`0016_models_enabled.sql`, suivi par chaque instance en 30 s), sinon `BIRD_MODELS_ENABLED` (`docs/MODELS.md` § 4 bis) |
| Services appelés | sur 7 ou 30 jours : appels du serveur vers l'extérieur **par service** (modèle, Supabase, SearXNG, Wikipédia, Wikidata, Wikimedia, Openverse, Brave, pages web lues, icônes…), part, erreurs, médiane et 95e centile, classe de coût (GPU, service de Bird, quota payant, API publique, web), appels par jour ; et les **outils** utilisés dans les conversations (appels, erreurs). Compteurs seulement (`bird.outbound_daily`, migration `0008`) : jamais d'URL, d'hôte, de requête ni de personne |
| Annonces | avec `BIRD_ADS=1` (`docs/ADS.md`) : les campagnes Bird Ads, **Valider** / **Mettre en pause** / **Refuser**, **Attribuer** des crédits, créer et modifier ; par campagne : affichages, clics, crédits dépensés, solde. Compteurs seulement : aucun message, aucune adresse, aucune personne |

Supprimer un compte demande de **retaper l'adresse** et suit exactement le chemin de « Supprimer mon compte » :
`bird_forget` d'abord (pendant que l'adresse et le portefeuille sont encore lisibles), puis l'API admin de Supabase
Auth (`DELETE /auth/v1/admin/users/{id}`), dont la cascade efface le reste.

Interface : design system de l'app (pas celui du site), clair / sombre (système, ou le choix enregistré dans l'app),
FR / EN (bouton en haut), 360 px (une carte par personne) à 1440 px, tableaux avec en-têtes, onglets au clavier
(flèches, Début, Fin), messages d'état vides et d'erreur, toasts annoncés aux lecteurs d'écran. `noindex` (balise et
en-tête `X-Robots-Tag`).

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

## Messages « Nous écrire » (`0017_contact_messages.sql`, `birds/web/contact.py`)

La fenêtre « Bird est en bêta » propose **Nous écrire** : un formulaire dans la même fenêtre (message de 10 à
4 000 caractères, e-mail de réponse et nom facultatifs, champ caché anti-robots, FR / EN, erreurs annoncées). Aucune
adresse du propriétaire n'est jamais envoyée au navigateur : `GET /api/contact` dit seulement `{"open": true|false}`.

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
| `BIRD_ACCOUNTS` | `1` (ou supprimer la variable) **après** les étapes Supabase ci-dessus |
| `BIRD_ANON_DAILY_MESSAGES` | `10` (déjà la valeur par défaut sur Vercel ; le mur d'inscription doux arrive au 10ᵉ message) |
| `BIRD_SIGNING_SECRET` | déjà posé : doit rester stable (cookies de session, quota, console) |
| `BIRD_SUPABASE_URL`, `BIRD_SUPABASE_SECRET_KEY`, `BIRD_SUPABASE_PUBLISHABLE_KEY` | déjà posés |

Puis redéployer. Vérifier : `/api/health` → `"accounts": true` ; `/admin` → la carte de connexion.
