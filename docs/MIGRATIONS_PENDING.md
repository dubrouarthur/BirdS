# Migrations en attente (base de production)

Ce que le propriétaire doit **relire puis appliquer lui-même** sur la base Supabase de production après la fusion de
`merge/next3` (« Vos droits et démarches », « Lien de partage », « Projets »). Aucune de ces migrations n'a été
appliquée en production : elles ont été vérifiées uniquement sur un Postgres 16 local jetable.

Les migrations `0001` à `0011` sont supposées déjà en place. Si ce n'est pas le cas, les appliquer d'abord, dans
l'ordre des numéros.

## À appliquer, dans cet ordre

| Ordre | Fichier | Ce qu'il fait |
|---|---|---|
| 1 | `deploy/supabase/migrations/0012_share_links.sql` | « Lien de partage » : tables `bird.share_links` (instantané scellé AES-256-GCM par le serveur, titre compris ; id aléatoire de 128 bits, expiration, compteur de vues) et `bird.share_daily` (plafond de liens par jour). RLS activée, **aucune politique**, `revoke all` pour `anon` et `authenticated`. Point d'entrée unique `public.bird_share(op, uid, args)` (`security definer`, `search_path` vide), exécutable par `service_role` seul ; opérations `create`, `list`, `get`, `revoke`, `revoke_all`, `revoke_conv`, `kill`. |
| 2 | `deploy/supabase/migrations/0013_projects.sql` | « Projets » : table `bird.ws_projects` (corps scellé par le serveur, révision, horodatage client, pierres tombales gardées 90 jours). RLS activée, aucune politique, `revoke all` pour les rôles clients. Point d'entrée `public.bird_projects(op, uid, args)` (`service_role` seul ; `proj_list`, `proj_get`, `proj_put`, `proj_delete`, `proj_wipe`, `proj_rekey_page`, `proj_rekey_put`). **Redéfinit `public.bird_forget`** : la version de `0009` plus l'effacement des projets et des liens de partage (chaque table testée par `to_regclass`, donc sans erreur si `0012` manque). |
| 3 | `deploy/supabase/migrations/0014_ads.sql` | « Bird Ads » (`docs/ADS.md`, ajout du 09/12/2026, sans lien avec `merge/next3`) : tables `bird.ad_campaigns` (campagnes, statut, solde, totaux), `bird.ad_daily` (compteurs par campagne et par jour) et `bird.ad_events` (nombre aléatoire du jeton + type, deux jours, pour ne débiter qu'une fois ; aucun message, aucune adresse, aucun compte). RLS activée, aucune politique, `revoke all` pour les rôles clients. Point d'entrée `public.bird_ads(op, args)` (`service_role` seul ; `active`, `charge`, `list`, `create`, `update`, `status`, `grant`). Indépendante des autres ; idempotente. Vérifiée sur un Postgres 16 local jetable avec `deploy/supabase/smoke/0014_ads_smoke.sql` (appliquée deux fois, puis le test) ; **jamais appliquée en production**. Tant qu'elle n'est pas appliquée, laisser `BIRD_ADS=0` (avec `BIRD_ADS=1` sans elle : aucune annonce, la console répond 503). |
| 4 | `deploy/supabase/migrations/0019_chat_connectors.sql` | Connecteurs MCP du chat (`docs/MCP.md`, ajout du 10/12/2026) : table `studio.chat_connectors` (adresse, libellé, type d'accès, outils, valeur **scellée** par le serveur seulement, 20 par personne, cascade à la suppression du compte). RLS activée, aucune politique, `revoke all` pour les rôles clients. Point d'entrée `public.bird_connectors(op, owner, args)` (`service_role` seul ; `list`, `secrets`, `save`, `delete`, `swap_secret`). Demande le schéma `studio` de `0003_studio.sql`. Idempotente ; vérifiée sur un Postgres 16 local jetable avec `deploy/supabase/smoke/0019_chat_connectors_smoke.sql` (appliquée deux fois, puis le test) ; **jamais appliquée en production**. Sans elle, une personne connectée ne peut pas enregistrer de connecteur (réponse « momentanément indisponible ») ; sans compte, rien ne change. |
| 5 | `deploy/supabase/migrations/0021_image_endpoints.sql` | Génération d'image (`docs/IMAGES.md`, ajout du 11/12/2026) : la liste des endpoints d'image choisie dans la console (`/admin/images`), une ligne de `bird.app_settings` (clé `image_endpoints`, 12 entrées au plus, jamais de clé : seulement le nom de la variable d'environnement). Point d'entrée `public.bird_image_endpoints(op, value)` (`service_role` seul ; `get`, `set`). Idempotente ; **jamais appliquée en production, non essayée sur un Postgres**. Sans elle, la console affiche « La base de données n'a pas répondu » et la configuration de l'environnement (`HF_TOKEN`, `BIRD_IMAGE_*`) s'applique : la génération d'image fonctionne. |
| 6 | `deploy/supabase/migrations/20261216120000_environment_machine_races.sql` | Machines des sandbox privées (ajout du 16/12/2026) : redéfinit `public.bird_environments` (celle de `0023`, à appliquer après elle) avec deux gardes. `machine_update` ne ranime plus une ligne rangée ou en échec (`stored`, `unavailable`) vers `preparing` ou `ready` : seul `machine_claim`, qui vérifie les plafonds, le fait. `machine_delete` accepte un `nonce` et ne retire alors que la ligne observée. Aucune table ni colonne modifiée ; idempotente (`create or replace function`). Vérifiée sur un Postgres 16 local jetable (appliquée deux fois, puis `tests/test_workshop*.py` et `tests/test_sandbox_lifecycle_races.py` avec `BIRD_TEST_PG`) ; **jamais appliquée en production**. Tant qu'elle manque, le code Python garde ses propres vérifications (nonce relu avant d'écrire), mais la fenêtre de course reste ouverte côté base. |
| 7 | `deploy/supabase/migrations/20261218090000_policy_incidents.sql` | Incidents de la politique d'utilisation (ajout du 17/12/2026) : table `bird.policy_incidents` (catégorie `attack`, `child_exploitation` ou `severe_weapons`, gravité, surface, mode, détecteur ; compte en `on delete set null`, clé d'API sans clé étrangère ou empreinte du jour ; extrait **scellé** pour le palier grave seulement). RLS activée, aucune politique, `revoke all` pour les rôles clients. Point d'entrée `public.bird_incident(op, args)` (`service_role` seul ; `add`, `mailed`, `list`, `excerpt`, `count`, `review`, `purge`), dédoublonnage dans l'heure sous verrou consultatif, conservation 90 jours / extrait 30 jours / empreinte 48 h appliquée à chaque écriture. Indépendante des autres ; idempotente. Vérifiée sur un Postgres 16 local jetable avec `deploy/supabase/smoke/20261218090000_policy_incidents_smoke.sql` et `tests/test_policy_sql.py` ; **jamais appliquée en production**. Sans elle : la garde refuse toujours, aucun incident n'est enregistré, la fiche ne prétend pas que l'équipe a été prévenue (sauf e-mail accepté), la console affiche « indisponible ». |

Pourquoi deux numéros : les deux branches avaient chacune créé une migration `0012` (`0012_share_links.sql` et
`0012_projects.sql`, fichiers différents, même numéro). À la fusion, « Projets » est devenu `0013_projects.sql` ;
aucun contenu n'a été retiré, seul `bird_forget` efface en plus les liens de partage.

Les deux fichiers sont idempotents (`create … if not exists`, `create or replace function`) : les rejouer ne change
rien. Ils n'ont pas de dépendance l'un envers l'autre, mais `0013` doit passer **après** `0012` pour que la dernière
version de `bird_forget` soit la sienne.

## Vérifications faites (Postgres 16 local, jamais la production)

- `0001` → `0013` appliquées dans l'ordre sur une base vierge, puis **une seconde fois** : aucune erreur.
- `deploy/supabase/smoke/0012_share_links_smoke.sql` : toutes les vérifications passent.
- `deploy/supabase/smoke/0013_projects_smoke.sql` (nouveau) : écriture, lecture, dernière écriture gagnante, quota,
  cloisonnement entre deux personnes, pierre tombale, page de rechiffrement, `bird_forget` qui efface projets **et**
  liens de partage, RLS active sans politique, aucun droit pour `anon` / `authenticated`. Tout dans une transaction
  annulée à la fin.
- `0013` appliquée seule (sans `0012`) : `bird_forget` fonctionne.

Pour rejouer : préparer un Postgres jetable comme indiqué en tête de `0012_share_links_smoke.sql`, appliquer les
migrations dans l'ordre, puis les deux fichiers de `deploy/supabase/smoke/`.

## Ce qui se passe tant que rien n'est appliqué

- **Lien de partage** : désactivé par défaut (`BIRD_SHARE=0`) : bouton masqué, routes `404 share_off`, page d'un lien
  « indisponible ». Ne pas passer `BIRD_SHARE` à `owner` puis `1` avant d'avoir appliqué `0012` : sans la table, la
  création d'un lien répondrait `502 store_error` (message clair dans l'interface, jamais de 500).
  Mise en service complète : `docs/SHARE.md`, section « Mise en service ».
- **Projets** : la fonction marche entièrement dans le navigateur (sans compte, Bird local, mode non synchronisé).
  Pour une personne en espace synchronisé, l'envoi des projets échoue proprement (`502 store_error`) : le navigateur
  garde ses projets et réessaie plus tard, rien n'est perdu ; « Effacer mes conversations synchronisées » efface
  bien les conversations et le dit (`tests/test_projects.py`). Les projets suivent la personne d'un appareil à
  l'autre dès que `0013` est appliquée.
- **Vos droits et démarches** : **aucune migration SQL**. Le module `find_demarche` reste masqué (retiré des outils
  offerts au modèle) tant que l'index DILA n'est pas importé : `scripts/demarches_import.py` (hebdomadaire, côté
  serveur, par le garde d'egress). Rien à faire en base.

## Après application

1. `0012` puis `0013` appliquées en production par le propriétaire (SQL Editor ou `supabase db push`).
2. Lancer les deux fichiers de `deploy/supabase/smoke/` **sur une base de test**, jamais en production (ils insèrent
   puis annulent des lignes dans `auth.users`).
3. `BIRD_SHARE=owner` pour tester avec les comptes administrateurs, puis `BIRD_SHARE=1`.
4. Effacer ce fichier, ou le vider, une fois les deux migrations en place.
