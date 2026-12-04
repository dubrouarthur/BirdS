# Lien de partage

Une personne connectée partage une conversation sous forme d'**instantané en lecture seule** : une URL que tout le
monde peut ouvrir, sans compte, qui montre la conversation telle qu'elle était au moment du partage. Les messages
écrits ensuite n'y sont jamais. Mieux que ChatGPT sur deux points : **expiration au choix** (1 j, 7 j par défaut,
30 j, jamais) et **révocation en un clic**, avec la liste de ses liens dans Réglages.

## Fichiers

| Où | Quoi |
|---|---|
| `birds/web/share.py` | Instantané (liste autorisée), masquage des données personnelles, routes, page publique `/s/{id}` |
| `birds/web/share_store.py` | `SupabaseShares` (RPC `bird_share`) et `MemoryShares` (même contrat, tests et e2e) |
| `deploy/supabase/migrations/0012_share_links.sql` | Tables `bird.share_links`, `bird.share_daily`, RLS, `public.bird_share(op, uid, args)` |
| `birds/web/workspace/crypto.py` | Types `share` et `share_meta` ajoutés au scellement AES-256-GCM existant |
| `static/share-data.js` | Logique pure : `blocked`, `buttonShown`, `payloadOf`, `fromSnapshot`, `resumeId`, `expiryState`… |
| `static/share.js` | Bouton « Partager » (barre du haut, menu « ⋯ »), dialogue, panneau « Liens partagés », « Reprendre dans Bird » |
| `static/share-page.js` | Rendu de la page publique avec les modules du chat (Markdown, cartes, graphiques) |
| `static/share-i18n.js`, `static/share.css` | Textes FR/EN, styles (clair/sombre, 360 px et bureau) |
| `tests/test_share.py`, `tests/js/share.test.mjs`, `tests/e2e/share.spec.js` | Tests |

## Parcours

1. **« Partager »** (barre du haut d'une conversation qui a une réponse, ou menu « ⋯ » de la barre latérale).
   Déconnecté : le dialogue propose de se connecter. Conversation temporaire, mode sécurisé (page servie par Bird
   local) : pas de bouton, et le serveur refuse aussi (`422 not_shareable`).
2. **Aperçu** : `POST /api/share/preview` renvoie l'instantané exact que le serveur stockera et un rapport : nombre de
   messages, cartes et graphiques, ce qui est exclu, données personnelles repérées. Les e-mails, téléphones, IBAN
   (clé vérifiée) et numéros de carte (Luhn) sont **masqués par défaut** (« [e-mail masqué] »), décochable.
   « Inclure les analyses de mes fichiers » est décoché par défaut.
3. **Durée** (1 j / 7 j / 30 j / jamais) puis **« Créer le lien »** : `POST /api/share` → `/s/<22 caractères>`
   (128 bits aléatoires). Copier, « Envoyer… » (partage natif du système), Ouvrir, Retirer.
4. **Page publique** `/s/{id}` : en-tête Bird, titre, « Instantané du … · les messages suivants ne sont pas inclus »,
   les échanges, puis « Réalisé avec Bird, conçu en France », la phrase de marque et l'énergie totale de la
   conversation. Bouton flottant **« Reprendre dans Bird »** → `/?partage=<id>` : l'instantané devient une nouvelle
   conversation du visiteur, sur son appareil (son énergie n'est pas ajoutée à son empreinte).
5. **Réglages › Liens partagés** : titre, date, expiration, nombre de vues ; copier, « Retirer le lien », « Retirer
   tous mes liens » (confirmation).

## Ce que contient l'instantané (liste autorisée côté serveur)

| Élément | Partagé |
|---|---|
| Question de la personne (`content`) | Oui, masquage des données personnelles par défaut |
| Réponse de Bird (`answer.content`), sources http(s) | Oui |
| Cartes (`answer.widgets`) et graphiques (`answer.charts`) | Oui, **tels que les outils les ont renvoyés** : aucun outil n'est relancé |
| Images web servies par Bird (`/api/img`, `/static/demo/`) | Oui, avec crédit et licence |
| Reçu d'énergie (Wh, CO₂, secondes, jetons) | Oui, chiffres seuls |
| Contenu des pièces jointes (`sent`, `attachments`) | **Jamais** (un repère « Pièce jointe non partagée ») |
| Images envoyées par la personne | **Jamais** |
| Cartes personnelles : brief, souvenirs (`recall`), mémoire | **Jamais** |
| Analyses de fichiers (`datacard`, `workbook`) | Seulement si la case est cochée |
| Étapes et arguments des outils, raisonnement, brouillon d'e-mail, fichiers produits, canevas, autres versions | Non |
| Nom du modèle, point d'accès, machine | **Jamais** |
| Instructions personnelles, mémoire, réglages | **Jamais** (ils ne font pas partie de la conversation) |

## Sécurité

- Création, liste, révocation : même origine, compte connecté (`require_user`), `BIRD_SHARE` ouvert pour la personne,
  `BIRD_DATA_KEY` présente. Limites : 10 créations par heure (serveur), 30 par jour et 200 liens actifs (base),
  60 aperçus par heure, 120 vues par minute et par réseau.
- Au repos : titre et instantané scellés (AES-256-GCM, AAD propriétaire + type + id du lien) ; la base seule ne
  révèle aucun message. Un lien retiré est **supprimé** aussitôt ; un lien expiré l'est à sa première demande et à
  chaque appel de son propriétaire. Suppression du compte : cascade depuis `auth.users`.
- Page publique : CSP stricte du chat sans aucun cadre (`frame-src 'none'`), aucun tiers, `noindex, nofollow,
  noarchive` (balise et en-tête `X-Robots-Tag`), `Cache-Control: private, no-store` (une révocation vaut tout de
  suite), `Referrer-Policy: no-referrer`. L'instantané est embarqué en `application/json` avec `<`, `>`, `&` échappés ;
  le Markdown passe par `markdown.js` (échappement par construction), les cartes par `widgets.js` (nœuds DOM).

## Mise en service

1. Appliquer `deploy/supabase/migrations/0012_share_links.sql` (base de production, par le propriétaire).
2. `BIRD_SHARE=owner` pour tester avec les comptes `BIRD_ADMIN_EMAILS`, puis `BIRD_SHARE=1` pour tous.
   Par défaut `0` : bouton masqué, routes `404 share_off`, liens existants « indisponibles ».

## Limites connues

- Les documents du canevas, les diapos et les fichiers produits ne sont pas encore dans l'instantané (signalés
  « non inclus » dans l'aperçu).
- Le masquage est un filet de secours sur les formats (e-mail, téléphone, IBAN, carte) : un nom ou une adresse
  postale ne sont pas repérés. La personne relit l'aperçu avant de créer le lien.
- Pas encore d'option « zéro connaissance » (chiffrement dans le navigateur, clé dans le fragment `#`).
- Pas de modération ni de signalement sur la page publique ; pas d'interrupteur admin dédié en dehors de `BIRD_SHARE`.
