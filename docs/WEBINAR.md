# Inscription au webinaire

Sur le site « À propos » (`/a-propos/`, accueil FR et EN) : un lien « S’inscrire au webinaire » dans le héros et une
section `#webinaire` avec un formulaire (e-mail, nom et organisation facultatifs, consentement explicite).

## Parcours des données

Navigateur → `POST /api/webinar` (même origine, 5 essais par minute et par adresse, champ piège « website ») →
serveur Bird → `public.bird_webinar_register(reg jsonb)` sur la base Supabase de Bird avec la **clé secrète côté
serveur** (`BIRD_SUPABASE_URL`, `BIRD_SUPABASE_SECRET_KEY`, déjà posées en production). La page ne parle jamais à
Supabase (CSP), la clé ne sort jamais du serveur, rien n’est journalisé. La réponse est identique pour une adresse
nouvelle ou déjà inscrite (pas d’énumération). Sans base configurée, `GET /api/webinar` répond `{"open": false}` et le
formulaire affiche « Les inscriptions ouvrent très bientôt ».

## Table

`bird.webinar_registrations` (schéma privé, RLS sans politique : illisible avec une clé publique), une ligne par
(webinaire, e-mail), e-mail en minuscules, date du consentement. Migration : `deploy/supabase/migrations/0002_webinar_registrations.sql`.

Lire les inscrits (tableau de bord Supabase → SQL) :

```sql
select email, name, organisation, lang, created_at from bird.webinar_registrations
where webinar = 'lancement' order by created_at;
```

Désinscrire : `delete from bird.webinar_registrations where email = lower('…');`

## RGPD

Finalité unique (envoyer l’invitation), consentement case à cocher, minimisation (e-mail seul obligatoire), données
jamais revendues, effacement sur simple demande. À supprimer après l’événement si aucune autre finalité n’est consentie.
