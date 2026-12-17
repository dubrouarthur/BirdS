# Base de données de Bird (Supabase, Paris)

Projet « Bird », organisation « Bird Models », région `eu-west-3` (Paris). Créé le 30/11/2026.
Première brique : le compteur partagé du quota quotidien sans compte (`docs/QUOTAS.md`, étage 2). Depuis le
02/12/2026 : les comptes gratuits (`docs/QUOTAS.md` § 15). Abonnements, Bird AI Studio et partage de livrables
viendront sur cette même base.

## Ce qui est en place

- `migrations/20261218090000_policy_incidents.sql` (**pas encore appliquée**, écrite le 17/12/2026) : les incidents
  de la politique d'utilisation (`birds/web/incidents.py`, onglet « Incidents » de `/admin`, `docs/ADMIN.md`). Table
  privée `bird.policy_incidents` (catégorie, gravité, surface, mode, détecteur, langue ; identifiant de compte avec
  `on delete set null`, identifiant de clé d'API sans clé étrangère, ou empreinte du jour d'un visiteur ; pour le
  palier grave seulement, un extrait de 400 caractères **scellé par le serveur** avec `BIRD_DATA_KEY`, type
  `incident`). RLS activée sans politique ; un seul point d'entrée `public.bird_incident(op, args)` (`add`,
  `mailed`, `list`, `excerpt`, `count`, `review`, `purge`), `security definer`, `service_role` seulement. Une même
  personne et une même catégorie dans l'heure : un compteur `hits`, pas une ligne de plus (verrou consultatif).
  Conservation appliquée à chaque écriture : lignes 90 jours, extrait 30 jours, empreinte 48 h, clé de dédoublonnage
  2 h. Vérifiée sur un Postgres 16 local jetable (appliquée deux fois, puis
  `smoke/20261218090000_policy_incidents_smoke.sql` et `tests/test_policy_sql.py` avec `BIRD_TEST_PG`). Sans elle, la
  garde refuse quand même les demandes, mais rien n'est enregistré et la fiche ne dit pas que l'équipe est prévenue.

- `migrations/20261213004000_contact_message_newsletter.sql` complète la migration des rappels.
  Elle permet un accord facultatif à la newsletter avec un message de contact. Appliquer cette migration
  avant de publier le formulaire pour enregistrer le message et le consentement dans une même transaction.
- `migrations/20261212225025_contact_reminders.sql` ajoute à la boîte de réception existante le type de
  demande, le suivi des rappels et le consentement à la newsletter. L’accès se fait par `bird_contact_inbox`
  avec le rôle de service. Le formulaire de message et la fonction `bird_contact` de la migration 0017 restent
  intacts. Le contrôle `smoke/20261212225025_contact_reminders_smoke.sql` s’exécute dans une transaction
  annulée. Les adresses de rappel ne sont pas inscrites par défaut. Voir aussi `docs/ADMIN.md`.

- `migrations/0001_quota_counters.sql` (appliquée) : schéma privé `bird`, table `bird.quota_counters`
  (sécurité par ligne activée, aucune politique : illisible avec une clé publique), fonction
  `public.bird_quota(cmds jsonb)` que seul le rôle `service_role` peut appeler.
- Aucune donnée personnelle : les clés des compteurs sont des empreintes HMAC qui changent chaque jour
  (jamais d'adresse IP, de compte ni de contenu de message) ; chaque ligne expire au plus tard le surlendemain et les
  lignes expirées sont supprimées à chaque appel.

- `migrations/0003_accounts.sql` (appliquée le 02/12/2026) : les comptes gratuits (`docs/QUOTAS.md` § 15).
  Tables `bird.profiles` (`id` = `auth.users.id`, `created_at`, `tier` `free` par défaut, `display_name` facultatif)
  et `bird.usage_daily` (`user_id`, `day`, `messages`, `agent` ; 35 jours au plus), toutes deux
  `references auth.users (id) on delete cascade`, sécurité par ligne activée **sans politique** ; fonctions
  `public.bird_member(uid)`, `public.bird_usage(uid, d, dm, da, cap_m, cap_a)` (comptage atomique dans les plafonds),
  `public.bird_forget(uid)`, exécutables par `service_role` seulement. Vérifiées en direct (création d'un utilisateur
  de test dans une transaction, débit, refus au plafond, remboursement, cascade à la suppression) ; conseillers
  Supabase : aucune alerte de sécurité ni de performance hormis l'information « RLS activée sans politique », voulue.

- `migrations/0004_local_beta.sql` (appliquée le 02/12/2026) : la bêta fermée de Bird local (`docs/LOCAL.md`).
  `bird.beta_access` (liste par e-mail), `bird.beta_requests` (liste d'attente), `bird.local_installs` (une ligne par
  installation : hash du jeton de relais, révocable) ; fonctions `bird_beta_status`, `bird_beta_request`,
  `bird_relay_issue`, `bird_relay_check` (serveur), `bird_beta_grant`, `bird_beta_revoke` (administration en SQL) ;
  `bird_forget` efface aussi la liste d'attente et les installations. Vérifiées en direct, conseillers propres.

- `migrations/0007_admin.sql` (appliquée le 02/12/2026) : la console du propriétaire `/admin` (`docs/ADMIN.md`).
  Lectures entre personnes (compteurs, comptes paginés et recherchés, demandes en attente, clés, webinaire), palier
  d'une personne, refus d'une demande, révocation d'une clé par son id ; `security definer`, `service_role` seulement.
  Les fonctions qui lisent les tables de l'API (0006, pas encore appliquée) répondent `"available": false` tant
  qu'elles manquent. Vérifiées en direct dans une transaction annulée ; conseillers inchangés.
- `migrations/0006_api_beta_keys_wallet.sql` : **pas encore appliquée** sur le projet (à appliquer avec la mise en
  service de l'API). Depuis le 02/12/2026, le serveur appelle `bird_forget` **avant** la suppression Auth : la ligne
  d'invitation API (par adresse) et le solde restant (ligne anonyme `wallet_closures`) sont donc bien traités.

- `migrations/0008_outbound_daily.sql` (appliquée le 02/12/2026, nom `outbound_daily`) : `bird.outbound_daily` (jour,
  `service` | `tool`, nom, appels, erreurs, histogramme de latence en 8 tranches ; 60 jours au plus), fonctions
  `bird_outbound_add(d, rows)` (chaque instance y ajoute ses compteurs au plus une fois par minute) et
  `bird_admin_outbound(today, days)` (la console, « Services appelés »), `service_role` seulement. Aucune URL, aucun
  hôte, aucune requête, aucune personne. Essayée dans une transaction annulée avant l'application ; conseillers
  inchangés (« RLS activée sans politique », voulu).
- `migrations/0008_workspace.sql` (appliquée le 02/12/2026, migrations `workspace` et `workspace_consents_pk`) :
  l'espace synchronisé et la mémoire (`docs/SYNC.md`). Colonnes de consentement sur `bird.profiles` (`sync_on`,
  `memory_on`, `memory_paused`, `ws_epoch`, `ws_floor`, `ws_asked`, `ws_later_at`, `footprint_sync`…), tables
  `bird.consents` (journal des choix), `bird.ws_convs` (une ligne par conversation : `rev`, dates, compteurs et marques
  en clair ; titre `meta` et corps `body` **scellés par le serveur** avec `BIRD_DATA_KEY`, AES-256-GCM), `bird.ws_prefs`,
  `bird.memory_items`, `bird.memory_state`, `bird.memory_snapshots` (3 dernières), `bird.memory_runs_daily` ; séquence
  `bird.ws_rev` ; une seule entrée `public.bird_workspace(op, uid, args)` (`security definer`, `search_path = ''`,
  `service_role` seulement) ; `bird_forget` efface aussi tout cela (et garde les gardes `to_regclass` pour l'API).
  Vérifiée en direct dans une transaction annulée (utilisateur de test : `put`, conflit 409, quota, drapeaux, pierre
  tombale puis `changes`, purge à 90 jours puis `reset`, réglages et leur conflit, export, `wipe` qui fait avancer
  l'époque, `mem_claim` 1 par jour + 1 manuel + plafond global, mémoire et instantanés, `rekey_page`, `bird_forget`,
  cascade à la suppression de l'utilisateur). Conseillers : sécurité, seule l'information « RLS activée sans
  politique » (voulue) ; performance, une clé primaire ajoutée à `bird.consents` (`workspace_consents_pk`), reste un
  index neuf pas encore utilisé.
  **La clé `BIRD_DATA_KEY` n'est pas dans la base** : elle vit dans les variables Vercel et dans une copie hors ligne
  chez le propriétaire. La perdre rend illisibles les copies du serveur (les appareils gardent les leurs). Rotation :
  `docs/SYNC.md` § Chiffrement (`scripts/rekey_workspace.py`).
- `migrations/0009_workspace_memory_prune.sql` (appliquée le 02/12/2026, migration `workspace_memory_prune`) : dans
  `bird_workspace`, `mem_item_put` / `mem_item_delete` (un repère modifié, mis en pause ou supprimé par la personne)
  effacent tous les instantanés plus anciens ; `mem_set` (passage du modèle) garde les 3 derniers. Appliquée en
  remplaçant cette seule clause dans la fonction en production (droits inchangés : `service_role` seulement),
  vérifiée dans une transaction annulée ; conseillers inchangés.

- `migrations/0027_academy_progress.sql` ajoute la reprise de Bird Academy sur le compte du chat
  (`docs/ACADEMY.md` § 6.4). La table privée `bird.academy_progress` contient au plus une ligne par compte et
  dépend de `auth.users` par suppression en cascade. Seul `service_role` a accès aux données via la fonction
  `public.bird_academy_progress` (`security invoker`, RLS activée). Le serveur fournit l'identifiant de la
  session authentifiée. La remise à zéro efface le contenu et conserve les compteurs de version et d'effacement.
  Le test `tests/test_academy_progress_sql.py` vérifie les droits, deux écritures concurrentes, la remise à
  zéro et la suppression du compte sur un PostgreSQL jetable (`BIRD_TEST_PG`).

- `migrations/0028_academy_programs.sql` ajoute les programmes partenaires (`docs/ACADEMY.md` § 6.5).
  Les deux tables privées ont la sécurité par ligne activée. La fonction
  `public.bird_academy_programs(p_op, p_uid, p_args)` s'exécute avec les droits de l'appelant, réservés à
  `service_role`. Dans `bird.academy_programs`, seuls l'état actif et l'empreinte HMAC du code sont modifiables
  par ce rôle. Le logo est un PNG normalisé par Bird. La table `bird.academy_enrollments` lie l'identifiant du
  compte à un seul programme. Le départ supprime l'inscription et la suppression du compte la supprime en cascade.
  La liste administrateur ne contient qu'un effectif par programme. Aucune attestation nominative n'est enregistrée.
  Le renouvellement de `BIRD_SIGNING_SECRET` nécessite de régénérer les codes et invalide les anciennes signatures.
  Les tests `tests/test_academy_programs_sql.py` et `tests/test_academy_programs.py` couvrent les autorisations,
  l'inscription, les actions de gestion et la vérification d'une attestation sur PostgreSQL jetable (`BIRD_TEST_PG`).

Administration : la console `/admin` remplace le SQL à la main (`docs/ADMIN.md`).

## Comptes : réglages du tableau de bord (à faire par le propriétaire)

La liste complète et à jour (SMTP, SPF/DKIM, modèles, limites, variables Vercel) est dans `docs/ADMIN.md` § « Ouvrir
les comptes en production ».

Bird envoie et vérifie un **code à 6 chiffres** par e-mail (pas de lien magique), toujours depuis son serveur.

1. **Authentication → Emails → Templates** : dans « Magic Link » **et** « Confirm signup » (le premier code d'une
   nouvelle adresse peut partir avec ce modèle), mettre le code à la place du lien, par exemple :
   sujet `Votre code Bird : {{ .Token }}`, corps `<p>Votre code de connexion à Bird : <strong>{{ .Token }}</strong></p>
   <p>Il expire dans une heure. Si vous n'avez rien demandé, ignorez ce message.</p>`.
2. **Authentication → Sign In / Providers → Email** : fournisseur e-mail activé, « Email OTP Length » = **6** (la page
   attend 6 chiffres), « Email OTP Expiration » = 3600 s ou moins.
3. **SMTP personnalisé — indispensable en production** (Authentication → Emails → SMTP Settings) : l'envoi intégré de
   Supabase est réservé aux essais (quelques e-mails par heure pour tout le projet). Un fournisseur européen (Brevo,
   Scaleway TEM, Mailjet…) avec un domaine d'envoi vérifié (SPF, DKIM), expéditeur par exemple `Bird <code@…>`.
4. **Authentication → Rate Limits** : toutes les demandes arrivent des adresses de Vercel (le navigateur ne parle
   jamais à Supabase) ; relever « sign-ups and sign-ins » et « token verifications » (par adresse IP), et l'envoi
   d'e-mails par heure une fois le SMTP branché. Bird applique déjà ses propres limites par personne et par e-mail.
5. **Authentication → URL Configuration** : « Site URL » = l'adresse publique de Bird (utilisée seulement par
   `{{ .SiteURL }}` dans les modèles ; aucune redirection n'est utilisée).

## Tables par personne : le modèle à suivre (Bird AI Studio, partages…)

Le serveur sait qui est connecté : `from birds.web.accounts import current_user, require_user`.
`current_user(request) -> User | None`, `require_user(request) -> User` (sinon 401 `signed_out`) ; `User.id` est
l'`uuid` de `auth.users`, `User.email`, `User.tier`. Une table qui appartient à une personne :

```sql
create table if not exists bird.<chose> (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null references auth.users (id) on delete cascade,  -- supprimer le compte efface tout
  created_at timestamptz not null default now(),
  -- … colonnes bornées par des check (longueurs, valeurs permises)
);
create index if not exists <chose>_owner on bird.<chose> (owner);      -- clé étrangère indexée (conseiller)
alter table bird.<chose> enable row level security;                    -- aucune politique : illisible hors serveur
revoke all on bird.<chose> from public, anon, authenticated;
```

Accès uniquement par le serveur (clé secrète), via des fonctions `security definer set search_path = ''` qui prennent
`owner` en premier argument et filtrent dessus, avec `revoke all … from public, anon, authenticated` puis
`grant execute … to service_role` (comme `bird_usage`). Le serveur passe toujours `require_user(request).id`, jamais
un identifiant venu de la page. Ajouter la table à `bird_forget` si elle ne dépend pas de `auth.users` par cascade.
Après chaque migration : enregistrer le fichier ici, appliquer, lancer les conseillers (sécurité et performance).

## Brancher le serveur (Vercel)

| Variable | Valeur |
|---|---|
| `BIRD_SUPABASE_URL` | l'adresse du projet (`https://<ref>.supabase.co`) |
| `BIRD_SUPABASE_SECRET_KEY` | la clé **secrète** du projet (Supabase → Project Settings → API Keys → `sb_secret_…`), côté serveur uniquement |
| `BIRD_SUPABASE_PUBLISHABLE_KEY` | la clé **publishable** (`sb_publishable_…`) : le serveur l'utilise pour les appels Auth de la personne (comptes). Facultative (à défaut, la clé secrète) mais recommandée |

Sans ces deux variables, rien ne change : le quota reste sur le cookie signé. Base en panne ou lente : le tour passe.
La clé secrète ne doit jamais être mise dans le dépôt, dans le navigateur ni dans une conversation.

## Vérifier

```sql
select public.bird_quota('[["INCRBY","t:check",1],["EXPIREAT","t:check",4102444800],["GET","t:check"]]'::jsonb);
-- [1, 1, "1"]
delete from bird.quota_counters where name like 't:%';
```
