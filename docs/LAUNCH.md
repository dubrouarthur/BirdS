# Ouverture officielle (carte de lancement)

Bird ouvre officiellement le **mardi 15 décembre 2026 à 19 h (heure de Paris)**.

## Règle

- La carte s'affiche **uniquement dans le chat**, jamais sur le site corporate (`/a-propos/`).
- Elle s'affiche **seulement si le modèle hébergé est hors service** (point de déploiement Hugging Face en pause, en
  erreur ou injoignable : `model_state = "down"` dans `/api/health`). Un endpoint qui tourne (`ready`) ou qui se
  réveille après une mise à zéro (`waking`) ne se cache jamais derrière elle.
  Une machine qui démarre (sonde expirée, 502/503/504, première sonde en cours) se lit `waking` : la fenêtre
  d'attente et son mini-jeu s'affichent à la place (`docs/WAKING.md`).
- Elle est **retirée dès le 14 décembre à 0 h (Paris)** (`BIRD_LAUNCH_HIDE_AT`, choix du propriétaire), quel que soit l'état du modèle, et ne revient jamais après l'ouverture. Elle disparaît d'elle-même à cet instant : le serveur cesse d'envoyer `launch` et la page redemande l'état du modèle
  à zéro, puis chaque minute tant que la carte est visible.
- Mode démo, Bird local et « Mon endpoint » ne l'affichent pas.

## Ce que voit la personne

Sur le chat vide : le symbole Bird, « Bird ouvre officiellement le mardi 15 décembre à 19 h. », le slogan, un compte
à rebours (jours · h · min · s, chiffres tabulaires, lu à la minute par les lecteurs d'écran), « Ajouter à mon agenda »
(fichier .ics construit dans le navigateur, rappel 15 min avant, rien n'est envoyé), « Utiliser Bird local dès
maintenant » quand Bird local est proposé, « Découvrir Bird ». Si un message part quand même, la carte d'erreur dit la
date d'ouverture (ton calme, pas de rouge) et « Me prévenir » l'enverra dès que le modèle répond.

## Réglage

`BIRD_LAUNCH_AT` : instant ISO 8601 **avec son décalage** (défaut `2026-12-15T19:00:00+01:00`) ; `off` désactive.
Un instant sans décalage est refusé (il serait lu en UTC sur Vercel, une heure d'écart).

## Code et tests

`birds/web/settings.py` (`launch_at`), `birds/web/server.py` (`launch` dans `/api/health`),
`birds/web/static/launch.js`, `launch-data.js`, `launch-i18n.js`, `launch.css` ; tests `tests/test_launch.py`,
`tests/js/launch.test.mjs`.

`BIRD_LAUNCH_HIDE_AT` : instant de retrait de la carte (défaut `2026-12-14T00:00:00+01:00`) ; jamais plus tard que
l'ouverture elle-même.
