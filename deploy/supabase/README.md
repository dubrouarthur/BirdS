# Base de données de Bird (Supabase, Paris)

Projet « Bird », organisation « Bird Models », région `eu-west-3` (Paris). Créé le 30/11/2026.
Première brique : le compteur partagé du quota quotidien sans compte (`docs/QUOTAS.md`, étage 2). Les comptes,
abonnements et le partage de livrables viendront sur cette même base.

## Ce qui est en place

- `migrations/0001_quota_counters.sql` (appliquée) : schéma privé `bird`, table `bird.quota_counters`
  (sécurité par ligne activée, aucune politique : illisible avec une clé publique), fonction
  `public.bird_quota(cmds jsonb)` que seul le rôle `service_role` peut appeler.
- Aucune donnée personnelle : les clés des compteurs sont des empreintes HMAC qui changent chaque jour
  (jamais d'adresse IP, de compte ni de contenu de message) ; chaque ligne expire au plus tard le surlendemain et les
  lignes expirées sont supprimées à chaque appel.

## Brancher le serveur (Vercel)

| Variable | Valeur |
|---|---|
| `BIRD_SUPABASE_URL` | l'adresse du projet (`https://<ref>.supabase.co`) |
| `BIRD_SUPABASE_SECRET_KEY` | la clé **secrète** du projet (Supabase → Project Settings → API Keys → `sb_secret_…`), côté serveur uniquement |

Sans ces deux variables, rien ne change : le quota reste sur le cookie signé. Base en panne ou lente : le tour passe.
La clé secrète ne doit jamais être mise dans le dépôt, dans le navigateur ni dans une conversation.

## Vérifier

```sql
select public.bird_quota('[["INCRBY","t:check",1],["EXPIREAT","t:check",4102444800],["GET","t:check"]]'::jsonb);
-- [1, 1, "1"]
delete from bird.quota_counters where name like 't:%';
```
