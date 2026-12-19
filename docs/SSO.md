# Connexion avec Google et Microsoft (SSO) — ajout du 02/12/2026

Bird ouvre ses comptes gratuits **sans envoyer un seul e-mail** : « Continuer avec Google » et « Continuer avec
Microsoft » dans la fiche de connexion (barre latérale → « Créer un compte ») et dans la carte qui remplace la limite
sans compte. Pas de SMTP à brancher, pas de mot de passe de plus pour la personne, un clic. Le code par e-mail
(`docs/QUOTAS.md` § 15) reste disponible pour plus tard, derrière `BIRD_AUTH_EMAIL=1`.

## Comment ça marche

Tout passe par le serveur de Bird ; la page ne contacte jamais Supabase ni le fournisseur (CSP stricte inchangée :
ce ne sont que des navigations de premier niveau).

1. Le bouton est un lien vers `GET /api/auth/sso/{google|azure}?next=/chemin`. Le serveur tire un `code_verifier`
   PKCE et un `state`, les range dans un cookie signé et court (`bird_sso` : HttpOnly, SameSite=Lax,
   `Path=/api/auth/sso`, 10 minutes, Secure en HTTPS), puis répond 302 vers
   `{SUPABASE_URL}/auth/v1/authorize?provider=…&redirect_to=https://<hôte>/api/auth/sso/callback?state=…&code_challenge=…&code_challenge_method=s256`
   (`scopes=email` en plus pour Microsoft).
2. Supabase envoie la personne chez Google ou Microsoft (écran de consentement), puis la renvoie vers
   `/api/auth/sso/callback?state=…&code=…`.
3. Le serveur compare le `state` au cookie (temps constant), échange le code **côté serveur**
   (`POST /auth/v1/token?grant_type=pkce` avec `auth_code` + `code_verifier`, clé publishable), puis ouvre **la même
   session `bird_s`** que le code par e-mail (profil `bird_member`, palier, quotas par personne), efface le cookie
   d'état et renvoie vers la page d'origine avec `?signin=ok`. La page lit ce paramètre une fois, l'efface de
   l'adresse, souhaite la bienvenue et reprend la question en attente après confirmation du compte.
   Sur le service hébergé, seul un identifiant aléatoire du trajet reste dans `sessionStorage`.
   Le texte non envoyé passe par un cookie HttpOnly chiffré AES-GCM de dix minutes, limité au chemin
   `/api/auth/sso/draft`, lié à cet identifiant et effacé à la récupération. Aucun historique, fichier
   ou autre onglet ne lui est joint. Une annulation restaure le texte sans l’envoyer.

Sécurité :

- **Pas de redirection ouverte** : `next` n'accepte qu'un chemin de ce site (`/…`), jamais `//`, un schéma, un hôte,
  une barre oblique inverse, un caractère de contrôle ni `/api/…` (ni segment `.` / `..`, même encodé `%2e`, que le navigateur résoudrait vers `/api/…`) ; sinon retour à `/`.
- **CSRF de connexion** : sans le cookie d'état du même navigateur, ou avec un `state` différent, le code n'est
  jamais échangé (`?signin=expired`). PKCE ferme la porte une seconde fois : un code émis pour un autre verifier est
  refusé par Supabase.
- **Adresse vérifiée exigée** : la session n'est ouverte que si une identité de l'utilisateur
  (`user.identities[].identity_data`) porte `email_verified` pour cette même adresse. Un administrateur Entra peut
  donner n'importe quel « mail » à ses utilisateurs (schéma « nOAuth ») et Supabase confirme d'office une adresse
  OAuth quand « Confirm email » est désactivé ; or l'adresse compte ailleurs dans Bird (liste d'accès de la bêta de
  Bird local). Sinon `?signin=unverified` et la session Supabase est fermée.
- Un fournisseur non activé répond 404 ; `/api/auth/sso/*` est limité à 10 essais par minute et par adresse IP
  (par instance ; Supabase garde ses propres limites).
- Journaux : l'étape, le fournisseur et un code stable (`ok`, `cancelled`, `expired`, `down`…), jamais une adresse,
  un code ni un jeton.

Erreurs, dites calmement là où sont les boutons :

| Retour | Cas | Phrase |
|---|---|---|
| `cancelled` | la personne a refusé sur l'écran du fournisseur (`access_denied`) | « Connexion annulée. Vous pouvez réessayer quand vous voulez. » |
| `expired` | cookie d'état absent ou expiré, `state` différent, code déjà utilisé | « La connexion a pris un peu trop de temps. Un clic de plus et c'est bon. » |
| `unverified` | le fournisseur n'a pas vérifié l'adresse (Microsoft professionnel sans `xms_edov`) : Bird refuse la session et la ferme chez Supabase | « Ce compte n'a pas confirmé votre adresse e-mail. Essayez avec un autre compte, Google par exemple. » |
| `down`, `failed` | Supabase injoignable, réponse inattendue, erreur du fournisseur | « La connexion est momentanément indisponible. Réessayez dans un instant. » |
| `busy` | trop d'essais d'un coup | « Beaucoup d'essais d'un coup. Réessayez dans quelques minutes. » |

## Comptes liés : une adresse, un compte

Une même adresse vérifiée = **un seul utilisateur Supabase**, quel que soit le chemin : code par e-mail, Google ou
Microsoft. Supabase relie automatiquement une nouvelle identité (Google, Microsoft) à l'utilisateur existant qui a la
même adresse **vérifiée** (« automatic identity linking ») : même `auth.users.id`, donc même profil, même palier
(Pro reste Pro), mêmes compteurs du jour, mêmes brouillons du Studio. Rien à faire côté Bird, qui ne connaît que
l'identifiant Supabase. Google et Microsoft (comptes professionnels comme personnels) renvoient une adresse vérifiée ;
une identité dont l'adresse n'est pas vérifiée n'est pas reliée par Supabase, et Bird n'ouvre pas de session pour
elle (voir Sécurité).
Supprimer son compte (Réglages → Votre compte) supprime l'utilisateur et toutes ses identités.

Ce que Supabase garde en plus pour une connexion Google / Microsoft : l'identité du fournisseur (`auth.identities` :
identifiant chez le fournisseur, adresse, nom, photo de profil éventuelle). Bird n'en lit que l'adresse ; tout est
effacé avec le compte. La petite ligne de la fiche le dit.

## Réglages côté Bird

| Variable | Valeur | Effet |
|---|---|---|
| `BIRD_ACCOUNTS` | `1` | Comptes actifs (avec `BIRD_SUPABASE_URL`, `BIRD_SUPABASE_SECRET_KEY` et une clé de signature stable `BIRD_SIGNING_SECRET`). |
| `BIRD_SSO_PROVIDERS` | `google,azure` | Fournisseurs proposés (`azure` = Microsoft ; `apple` possible, voir plus bas). Seuls ceux-là ont un bouton ; les autres répondent 404. |
| `BIRD_AUTH_EMAIL` | vide | Code par e-mail : proposé sans fournisseur SSO, **masqué dès qu'un fournisseur est posé** (`/api/auth/start` et `/verify` répondent 404). `1` garde les deux (une fois le SMTP branché), `0` le coupe. |
| `BIRD_SUPABASE_PUBLISHABLE_KEY` | `sb_publishable_…` | Recommandée : l'échange du code part avec cette clé (sinon la clé secrète, côté serveur). |

`/api/health` annonce `"auth": {"email": false, "sso": ["google", "azure"]}` : la page ne dessine que ces boutons.

## Étapes pour le propriétaire

Projet Supabase : `rolzufidmhwvaqebohvq` (URL `https://rolzufidmhwvaqebohvq.supabase.co`). URL de retour des
fournisseurs (la même pour Google et Microsoft) : **`https://rolzufidmhwvaqebohvq.supabase.co/auth/v1/callback`**.

### 1. Google — Google Cloud Console

1. <https://console.cloud.google.com/> → créer (ou choisir) un projet « Bird ».
2. **APIs & Services → OAuth consent screen** (« Google Auth Platform ») :
   - type d'utilisateur **External** ; nom de l'application « Bird » ; e-mail d'assistance ; logo Bird (facultatif,
     mais le logo déclenche une vérification de la marque par Google) ;
   - domaine de l'application : page d'accueil `https://www.askbird.io`, règles de confidentialité et conditions
     d'utilisation (pages du site) ; **domaines autorisés** : `askbird.io` et `supabase.co` ;
   - champs d'application (scopes) : `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile` (non
     sensibles : pas de vérification lourde) ;
   - **Publier l'application** (« In production ») : en mode « Testing », seuls les comptes de test peuvent se
     connecter.
3. **APIs & Services → Credentials → Create credentials → OAuth client ID** :
   - type **Web application**, nom « Bird — Supabase » ;
   - **Authorized JavaScript origins** : `https://www.askbird.io` (et `https://askbird.io`) ;
   - **Authorized redirect URIs** : `https://rolzufidmhwvaqebohvq.supabase.co/auth/v1/callback` ;
   - noter le **Client ID** et le **Client secret**.

### 2. Microsoft — Microsoft Entra ID (portail Azure)

1. <https://entra.microsoft.com/> → **Identité → Applications → Inscriptions d'applications → Nouvelle
   inscription**.
2. Nom « Bird » ; **types de comptes pris en charge** : « Comptes dans un annuaire organisationnel (tout annuaire
   Microsoft Entra ID — multilocataire) et comptes Microsoft personnels (Skype, Xbox, Outlook.com) » ;
   **URI de redirection** : plateforme **Web**, `https://rolzufidmhwvaqebohvq.supabase.co/auth/v1/callback`.
3. Noter l'**ID d'application (client)** de la page Vue d'ensemble.
4. **Certificats et secrets → Nouveau secret client** (durée 24 mois max, **noter la date d'expiration** : la connexion
   Microsoft s'arrête le jour où il expire) → copier la **Valeur** (pas l'ID du secret).
5. **Autorisations d'API** : Microsoft Graph délégué `email`, `openid`, `profile`, `User.Read` (présents par défaut
   ou à ajouter).
6. Recommandé par Supabase : **Configuration du jeton → Ajouter une revendication facultative** → type ID →
   `xms_edov` (l'adresse est vérifiée par le domaine) ; **sans elle, les adresses professionnelles arrivent non
   vérifiées et Bird refuse la connexion** (`?signin=unverified`) ; les comptes Microsoft personnels passent.
7. Facultatif : **Personnalisation et propriétés** → logo, URL de la page d'accueil, et vérification de l'éditeur
   (« publisher verification ») pour que l'écran de consentement n'affiche pas « non vérifié ».

### 3. Supabase — activer les fournisseurs

Tableau de bord du projet → **Authentication → Sign In / Providers** (« Auth Providers ») :

- **Google** : activer, coller le Client ID et le Client secret de l'étape 1, enregistrer. (« Skip nonce check » :
  laisser désactivé.)
- **Azure** (Microsoft) : activer, **Application (client) ID** et **Secret Value** de l'étape 2 ; **Azure Tenant
  URL** : laisser vide (équivaut à `https://login.microsoftonline.com/common` : comptes pro et personnels).
- Vérifier que l'URL de rappel affichée par Supabase est bien
  `https://rolzufidmhwvaqebohvq.supabase.co/auth/v1/callback` (celle collée chez Google et Microsoft).
- **Authentication → Sign In / Providers → User Signups** : « Allow new users to sign up » activé ; laisser
  « Allow manual linking » désactivé (le lien automatique par adresse vérifiée suffit).
- **Email** (même page) : laisser **« Confirm email » activé**. Bird refuse de toute façon une adresse qu'aucun
  fournisseur n'a vérifiée, mais c'est la défense de Supabase contre les adresses OAuth non vérifiées.

### 4. Supabase — URL autorisées pour le retour

**Authentication → URL Configuration** :

- **Site URL** : `https://www.askbird.io`
- **Redirect URLs** (liste d'autorisation) : ajouter
  - `https://www.askbird.io/api/auth/sso/callback**`
  - `https://askbird.io/api/auth/sso/callback**`

  **Jamais de joker sur un domaine partagé** (`https://*-dubrou.vercel.app/…`, `https://*.vercel.app/…`) : n'importe
  qui peut créer un projet Vercel nommé `quelquechose-dubrou` ; avec un tel joker, un lien d'autorisation fabriqué
  (son propre `code_challenge`, `redirect_to` vers son domaine) lui ferait recevoir le code d'une personne connectée
  chez Google, qu'il échangerait avec son verifier : prise de compte. Pour essayer un déploiement de
  prévisualisation, ajouter son adresse exacte le temps de l'essai, puis la retirer.

  Le `**` final couvre le `?state=…` que Bird ajoute à l'adresse de retour (`redirect_to` est construit à partir de
  l'hôte de la requête ; les hôtes `*.vercel.app` du projet sont déjà renvoyés en 308 vers `www.askbird.io`). Une adresse absente de la liste est
  remplacée par la Site URL : la personne reviendrait sur l'accueil sans être connectée (`?code=` perdu).

### 5. Vercel — variables d'environnement (Production)

Ne rien poser avant que les étapes 1 à 4 soient faites ; puis, dans Project → Settings → Environment Variables :

| Variable | Valeur |
|---|---|
| `BIRD_ACCOUNTS` | `1` |
| `BIRD_SSO_PROVIDERS` | `google,azure` |
| `BIRD_AUTH_EMAIL` | (ne pas poser : le code par e-mail reste masqué tant qu'il n'y a pas de SMTP) |
| `BIRD_SUPABASE_URL`, `BIRD_SUPABASE_SECRET_KEY`, `BIRD_SUPABASE_PUBLISHABLE_KEY`, `BIRD_SIGNING_SECRET` | déjà posées pour les comptes ; les vérifier |

Puis redéployer et essayer : `https://www.askbird.io` → barre latérale « Créer un compte » → « Continuer avec
Google » → retour connecté sur la conversation, l'adresse dans la barre latérale. Même essai avec Microsoft, puis avec
la même adresse par les deux : un seul compte (Supabase → Authentication → Users : une ligne, deux identités).

### Apple (facultatif)

`BIRD_SSO_PROVIDERS=google,azure,apple` affiche « Continuer avec Apple ». Il faut un compte Apple Developer payant,
un Services ID avec « Sign in with Apple », le domaine `rolzufidmhwvaqebohvq.supabase.co` et l'URL de retour
ci-dessus, une clé `.p8` dont Supabase tire un secret à **renouveler tous les 6 mois**. Apple peut masquer l'adresse
(relais `@privaterelay.appleid.com`) : la personne a alors un compte à part de son adresse réelle.

## Tests

- `tests/test_sso.py` : la redirection vers `authorize` (paramètres, défi S256 RFC 7636, pas de verifier dans
  l'URL), le cookie d'état, le `state` falsifié ou absent (jamais d'échange), le CSRF de connexion entre deux
  navigateurs, l'échange PKCE et la session `bird_s`, le compte unique par adresse (code + Google + Microsoft), le
  consentement refusé, Supabase injoignable, la redirection ouverte refusée, le fournisseur non activé (404), le code
  par e-mail masqué, la limite par adresse. Supabase en mémoire (`tests/fake_supabase.py` : `consent()` et
  `grant_type=pkce`).
- `tests/js/sso.test.mjs` : les façons de se connecter lues dans `/api/health`, le lien du bouton, le retour
  (`?signin=…` lu puis effacé), les phrases, la parité FR/EN.
- `tests/e2e/sso.spec.js` : le vrai serveur (`tests/fixtures/account_server.py --sso google,azure`), le trajet complet
  dans Chrome (Supabase intercepté joue l'écran de consentement), à 360 et 1440 px, clair et sombre, français et
  anglais ; captures `sso-*.png`.

## Connexion de développement

Sur une instance de test locale, définir `BIRD_DEV_MODE=1` et `BIRD_DEV_PASSWORD_EMAIL` avec l’adresse
d’un compte de test confirmé par Supabase Auth sur le domaine réservé `example.invalid`. Utiliser un projet
de test, une clé de signature dédiée et un mot de passe aléatoire. Le panneau du compte affiche alors
« Compte de test · Développement ». Supabase vérifie le mot de passe et Bird ouvre sa session habituelle.
Le formulaire ne crée aucun utilisateur et n’accorde aucun droit supplémentaire.

Le serveur ne monte pas la route sans activation explicite, sur Vercel ou dans un déploiement Railway.
La connexion exige une requête locale directe de même origine, sans en-tête de proxy. Les essais sont
limités par compte et par réseau. Une fois la recette terminée, fermer la session, supprimer le compte
jetable dans le projet de test et relancer sans ces deux variables. Les tests de non-régression figurent
dans `tests/test_dev_password.py`.

## Test ponctuel de l’historique sur un déploiement Google

Pour une boîte de test dédiée portant le suffixe `+bird-qa`, le déploiement
peut ouvrir temporairement la vérification Supabase Auth par e-mail.
`BIRD_QA_EMAIL_WINDOW` contient l’échéance Unix en secondes, le caractère
`:` puis le SHA-256 hexadécimal de l’adresse complète en minuscules sans
espaces aux extrémités. Utiliser un réglage serveur sensible et une durée
inférieure à 24 heures. Aucune adresse dans le dépôt ou les journaux.
Ce réglage est facultatif. Il reste inactif si le fournisseur SSO est absent,
si `BIRD_AUTH_EMAIL` est précisé, si la fenêtre a expiré ou si l’adresse
correspond à un administrateur. Les boutons publics restent identiques.

Le script interactif `.venv/bin/python -I scripts/bird_qa_login.py`
effectue un essai sur www.askbird.io avec une boîte dédiée autorisée.
Par défaut, le script demande un code éphémère remis à cette boîte par Supabase
ou la valeur du paramètre `token` du lien de vérification de ce même projet.
N’envoyez jamais la preuve dans un chat, dans une URL Bird ou en argument
du processus. Un lien est à usage unique. Ne le suivez pas en parallèle.
Ne lancez pas cet essai depuis une CI ni contre la boîte d’un client.

Les routes existantes contrôlent toujours l’origine et les limites.
Supabase doit renvoyer une adresse confirmée et l’identité relue avec le
jeton doit correspondre. Bird signe alors une session de 20 minutes au
plus, bornée par les deux expirations. Aucun renouvellement automatique.
La désactivation du réglage sur le déploiement suivant clôt aussi ces
sessions. Les rôles, les modèles et les quotas restent ceux du compte.
Le client ferme la session en sortie et vérifie que Bird ne présente plus
le compte. Il ne sauvegarde ni identifiants ni cookie sur disque.

### Mot de passe de la boîte de test, dans la même fenêtre

Le fournisseur d’e-mails intégré de Supabase n’envoie que quelques messages par heure. Pour enchaîner
plusieurs sessions de recette, la même fenêtre `BIRD_QA_EMAIL_WINDOW` ouvre aussi
`POST /api/auth/qa/password` (`email`, `password`). La route répond 404 hors fenêtre, pour une autre
adresse, pour un administrateur, sans origine HTTPS identique ou quand le code par e-mail public est actif.
Supabase vérifie le mot de passe ; l’adresse doit être confirmée et l’identité relue doit correspondre.
La session reste celle de la recette : 20 minutes au plus, sans renouvellement, bornée par la fenêtre.
Le mot de passe se pose sur le seul utilisateur de test, dans Supabase Auth ; il n’est jamais dans le dépôt,
dans une variable du déploiement ou dans un journal. Fermer la fenêtre ferme aussi cette entrée.
Tests : `tests/test_bird_qa_login.py`.


#### Client de recette

Dans un terminal interactif, lancer `.venv/bin/python -I scripts/bird_qa_login.py --password`.
Ne saisissez aucun identifiant dans la commande ou son historique.
Le client demande l’adresse dédiée puis le mot de passe en saisie masquée. Le drapeau
ne prend aucune valeur. Aucun lien par e-mail ne sera envoyé, même en cas d’échec.
La vérification de l’identité, du cookie et de la déconnexion est identique à celle du parcours par code.
La commande ne crée ni compte ni fenêtre de connexion. Une erreur 404 peut indiquer une fenêtre fermée.
