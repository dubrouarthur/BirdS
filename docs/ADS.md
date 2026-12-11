# Bird Ads — la publicité contextuelle de Bird

Ajout du 09/12/2026. **Désactivé par défaut** (`BIRD_ADS=0`). Code : `birds/web/ads.py` (appariement, garde, jeton,
magasins), `birds/web/ads_api.py` (routes, page `/ads`, routes de la console), `birds/web/static/ads.js` et `ads.css`
(la carte), `birds/web/admin/` (onglet « Annonces ») ; base : `deploy/supabase/migrations/0014_ads.sql` ; tests :
`tests/test_ads.py`, `tests/js/ads.test.mjs`, `deploy/supabase/smoke/0014_ads_smoke.sql`.

## Le principe

Une carte sobre, étiquetée « Sponsorisé », **sous** la réponse de Bird, quand le message s'y prête. Une seule règle
décide de tout : **l'annonce est choisie par le serveur d'après les mots du message en cours, et seulement eux.**

- Pas de profil, pas d'historique, pas de centre d'intérêt déduit, pas de cookie publicitaire, pas de traceur.
- Le navigateur ne contacte aucun tiers (CSP inchangée) : le choix, le comptage et le clic passent par Bird.
- Le modèle ne voit jamais les annonces ; rien n'est inséré dans son texte ni dans son contexte. Ce n'est pas un
  outil du modèle : aucune entrée au catalogue, rien au banc des déclenchements.
- Avec un affichage ou un clic, on n'enregistre que : la campagne, le jour, le type (`view` / `click`).

## Les tarifs

| Événement | Coût | Quand il est compté |
|---|---|---|
| Affichage | **1 crédit** | la page signale que la carte a réellement été vue (au moins la moitié visible pendant 1 s, onglet au premier plan) |
| Clic | **3 crédits** | au passage par `/api/ads/go`, une seule fois par annonce affichée |

Une campagne à moins de 3 crédits n'est plus diffusée (elle ne pourrait pas payer un clic) ; le solde ne descend
jamais sous zéro. **L'achat de crédits est en bêta : les crédits sont attribués par le propriétaire dans la
console.** Il n'y a aucun parcours de paiement, et la page `/ads` le dit.

## Qui voit une annonce

Seulement un visiteur sans compte ou un compte gratuit, sur le modèle hébergé. **Jamais** :

| Cas | Où c'est décidé |
|---|---|
| offre Pro (et tout palier autre que `free`) | serveur (`audience`, compte lu à chaque demande) |
| conversation temporaire | page (ne demande pas) et serveur (`temporary`) |
| Bird local et mode sécurisé | page (mode `local`) et serveur (`app.state.bird_local`, `local_llm`) |
| serveur personnel du visiteur (mode `user`) | page et serveur |
| mode démo | serveur, sauf `BIRD_ADS_DEMO=1` (captures d'écran) |
| Bird AI Studio (un agent répond) | page et serveur (`studio`) |
| API Bird (`/v1`) | aucune route de l'API n'appelle Bird Ads |
| mission d'équipe, réponse en erreur ou arrêtée | page (`asks`) |

Rythme (`ads.py`) : une annonce au plus par réponse, au plus une toutes les **3** réponses (donc jamais deux réponses
de suite), **4** au plus par conversation, **12** au plus par jour et par adresse réseau.

## Les sujets tenus à l'écart

`ads.sensitive(message)` refuse toute annonce quand le message touche : santé (deuil compris), argent personnel et
dettes, politique (immigration, conflits), religion, sexualité, mineurs et enfants, justice (violences, drogues,
armes), détresse. La liste (`SENSITIVE`, FR + EN, formes normalisées, `*` pour une terminaison libre) est volontairement
large : un faux positif coûte une annonce, un faux négatif met une publicité à côté d'une difficulté. S'y ajoutent :
un message vide, un message long (plus de 600 caractères ou plus de 6 retours à la ligne : un document collé), une
adresse e-mail ou une longue suite de chiffres (donnée personnelle). **Dans le doute, pas d'annonce.**

La même liste refuse une campagne dont un mot-clé viserait ces sujets (`sensitive_keyword`).

Bird n'a pas aujourd'hui de couche de sécurité côté serveur qui classe les messages du chat ; quand il y en aura une,
son signal devra s'ajouter ici (`Ads.pick`).

## L'appariement

`tokens_of` : minuscules, accents retirés, tout ce qui n'est ni lettre ni chiffre sépare les mots. Un mot-clé est
trouvé s'il apparaît en **mots entiers** (une expression : ses mots à la suite, dans l'ordre) ; un pluriel simple en
`s` / `x` est replié des deux côtés (« vélos » = « vélo »). Score d'une campagne : la somme des longueurs (en mots) de
ses mots-clés trouvés. On prend le meilleur score ; à égalité, la campagne servie le moins récemment par ce processus,
puis l'identifiant. Sans correspondance, **pas d'annonce** (aucun inventaire « par défaut »). Déterministe et testé.

## Le parcours d'une annonce

1. La réponse est terminée. La page (`ads.js`, chargée seulement si `/api/health` annonce `ads`) envoie
   `POST /api/ads/pick` : le message en cours, la langue, `temporary`, `studio`, le rang de la réponse et ce que la
   conversation a déjà montré (`shown`, `last`).
2. Le serveur vérifie le public, le rythme, la garde, le plafond par adresse, puis apparie. Il répond
   `{ad: null, why}` ou la carte (annonceur, titre, texte, hôte du lien) avec un **jeton signé** (HMAC-SHA-256, clé
   dérivée de `BIRD_SIGNING_SECRET`, 30 minutes) qui ne contient que l'identifiant de campagne et un nombre aléatoire.
3. La page dessine la carte avec `textContent` (jamais de HTML), puis signale l'affichage réel :
   `POST /api/ads/seen {token}` → 1 crédit, une fois par jeton.
4. Le lien de la carte est `GET /api/ads/go?t=<jeton>` : 3 crédits une fois par jeton, puis `302` vers le lien
   **enregistré** de la campagne. Aucun paramètre de la requête ne choisit la destination. Jeton falsifié : `404`.
   Jeton expiré : la personne est quand même conduite chez l'annonceur, sans débit. Campagne arrêtée ou refusée
   depuis, ou base injoignable : retour à Bird (`/`), sans débit.

Intégrité : signature comparée en temps constant (`tokens.verify`), dédoublonnage par (nombre aléatoire, type) dans le
magasin, limites de débit (`guard_request` sur `pick` et `seen`, 30 clics par minute et par réseau sur `go`), même
origine exigée sur `pick` et `seen`. **Fermé en cas de panne** : magasin injoignable ou réponse inattendue → pas
d'annonce, pas de débit.

La carte porte « Pourquoi cette annonce ? » (choisie d'après les mots du dernier message, ni profil ni historique ni
traceur) et « Masquer ». Lien : `rel="noopener noreferrer sponsored nofollow"`, `Referrer-Policy: no-referrer`.

## Les campagnes et la console

Une campagne : annonceur (≤ 40 caractères), titre (≤ 60), texte (≤ 140), lien `https` (hôte public simple, sans
identifiant ni port), 2 à 20 mots-clés (FR / EN, enregistrés sous leur forme normalisée), langue (`fr`, `en`, `both`),
statut, solde. Textes en clair uniquement.

Statuts : `pending` (à la création, toujours) → `active` (validée par le propriétaire) ↔ `paused`, ou `rejected`.
**Rien n'est affiché sans validation.**

Onglet « Annonces » de `/admin` (visible avec `BIRD_ADS=1`), derrière la session d'administration ; chaque écriture
exige la même origine et l'en-tête `X-Bird-Admin: 1`, et laisse une ligne d'audit (`ads_create`, `ads_update`,
`ads_active`, `ads_paused`, `ads_rejected`, `ads_pending`, `ads_credits`) :

| Route | Rôle |
|---|---|
| `GET /api/admin/ads` | campagnes avec affichages, clics, crédits dépensés, solde ; totaux |
| `POST /api/admin/ads` | créer (en attente, solde 0) |
| `POST /api/admin/ads/{id}` | modifier (statut, solde et compteurs conservés) |
| `POST /api/admin/ads/{id}/status` | valider, mettre en pause, refuser, remettre en attente |
| `POST /api/admin/ads/{id}/credits` | attribuer des crédits (un nombre négatif en retire, jamais sous zéro) |

Parcours du propriétaire : « Nouvelle campagne » → relire → « Valider » → saisir un nombre de crédits →
« Attribuer ». La campagne est diffusée dans la minute (liste des campagnes gardée 30 s par instance).

## Variables d'environnement

| Variable | Défaut | Effet |
|---|---|---|
| `BIRD_ADS` | `0` | `1` : active Bird Ads (routes, page `/ads`, onglet « Annonces »). Sans base Supabase (`BIRD_SUPABASE_URL`, `BIRD_SUPABASE_SECRET_KEY`) ou sans clé de signature stable (`BIRD_SIGNING_SECRET`), aucune annonce n'est servie |
| `BIRD_ADS_DEMO` | `0` | avec `BIRD_ADS=1` : campagnes d'exemple fictives en mémoire (rien en base) et annonces aussi en mode démo ; pour les captures et les essais locaux uniquement |
| `BIRD_ADS_CONTACT` | — | adresse e-mail ou lien `https` du bouton « Écrire à l'équipe » de `/ads` ; sans elle, pas de bouton |

Mise en service : appliquer `0014_ads.sql` (voir `docs/MIGRATIONS_PENDING.md`), poser `BIRD_ADS=1`, créer et valider
une campagne, lui attribuer des crédits.

Essai local : `BIRD_ADS=1 BIRD_ADS_DEMO=1 BIRD_ADMIN_CODE=<16 caractères au moins> .venv/bin/python scripts/serve.py
--demo`, puis demander « Quel vélo électrique choisir pour aller au travail ? ».

## Ce qui est stocké (`0014_ads.sql`)

- `bird.ad_campaigns` : la campagne, son solde, ses totaux ;
- `bird.ad_daily` : affichages, clics, crédits par campagne et par jour ;
- `bird.ad_events` : (nombre aléatoire du jeton, type), gardé deux jours, uniquement pour ne débiter qu'une fois.

RLS activée sans politique, aucun droit pour `anon` / `authenticated`, un point d'entrée `public.bird_ads(op, args)`
(`security definer`, `search_path` vide) réservé à `service_role`.

## Ce qui n'est pas mesuré

- Aucune mesure par personne : ni visiteur unique, ni fréquence par personne, ni conversion après le clic.
- Le message, le mot-clé trouvé, l'adresse, le compte et la conversation ne sont ni enregistrés ni journalisés
  (journal : `{"event": "ads", "kind", "ok", "charged"}`).
- Pas de détail par mot-clé, par heure ou par région ; `bird.ad_daily` n'est pas encore affiché dans la console
  (totaux par campagne seulement).
- Le plafond par adresse et l'ordre « servie le moins récemment » sont tenus par instance (en mémoire) ; le rythme par
  conversation est tenu par la page et vérifié par le serveur sur ce qu'elle déclare. Un rechargement de la page
  remet ce rythme à zéro ; le plafond par adresse reste.

## Limites connues

- La garde est une liste de mots, pas un classifieur : elle est large par prudence et peut refuser des messages
  anodins (« prêt », « traitement de texte », « police d'écriture »).
- Un client qui appelle `pick` hors du navigateur peut obtenir des jetons ; le plafond par adresse et par jour borne
  ce qu'il peut faire dépenser à une campagne, sans l'empêcher tout à fait.
- Pas d'espace annonceur en libre-service ni de paiement : tout passe par le propriétaire pendant la bêta.
