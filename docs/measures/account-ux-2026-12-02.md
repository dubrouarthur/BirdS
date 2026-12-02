# Comptes, Clés API et console : passe UX et audit (2 décembre 2026)

Dix constats confirmés sur la zone « compte » (panneau, mur d'inscription, Réglages → Clés API, console du
propriétaire, specs e2e). Mesures avant / après sur le même banc : `tests/fixtures/account_server.py`
(`--messages 1` pour le mur, `--api` pour les Clés API), Chromium via Playwright, 360 × 780 (DPR 2) et 1440 × 900,
clair et sombre, français et anglais. « Avant » = l'arbre de `8cfcd8e` extrait à part ; « après » = cette branche.

## Chiffres

| Mesure | Avant | Après |
| --- | --- | --- |
| Mur d'inscription, 360 px : hauteur de la carte | 807 px (1,03 écran) | 502 px (0,64 écran) |
| Mur, 360 px : haut de la carte (barre du haut à 61 px) | 57 px (titre sous la barre) | 235 px |
| Mur, 360 px : blocs visibles | 8 | 6 |
| Mur : bouton ↓ « Aller à la fin » visible sur la carte | oui | non |
| Mur, 1440 px : hauteur | 503 px | 469 px |
| Réglages après déconnexion (poste partagé) | « SOLDE 12 500 crédits », clés, mouvements | section « connectez-vous », aucun solde |
| Réglages après connexion depuis la section | « connectez-vous » jusqu'au rechargement | carte de demande tout de suite |
| Section Clés API déconnectée : titre (cible d'aria-labelledby) | absent | présent, + bouton « Se connecter » |
| Console, 360 px : bandeau des compteurs | ≈ 1 écran (5 cartes) | 39 px (bande compacte, fondu en fin) |
| Console, 360 px : carte d'un compte | ≈ 8 lignes | 235 px (adresse, une ligne discrète, actions) |
| Console, 360 px : onglets coupés | « Webi… » | aucun (« Clés ») |
| sso.spec.js, aller-retour Google complet | bloqué (ERR_TUNNEL_CONNECTION_FAILED) | 128 vérifications OK |
| quota.spec.js à 360 px | 9 échecs (ligne courte du pied) | OK |
| Charge statique de la page | 2 704 835 o (plafond 2 708 335) | 2 715 000 o (plafond 2 718 500) |

## Ce qui a changé, constat par constat

1. **Déconnexion → solde de la personne précédente.** `account.js` émet `bird:account` quand l'adresse change
   (chargement, code, retour SSO, déconnexion, suppression) ; `api-keys.js` garde la réponse avec son
   propriétaire, l'oublie (`forgetApiKeys`, compteur de génération pour une réponse encore en route) et redessine la
   section ouverte. Logique pure `keepView` testée (tests/js/api-keys.test.mjs).
2. **Connexion → « connectez-vous » jusqu'au rechargement.** Une réponse « signed_out » n'est jamais gardée ; même
   mécanisme qu'en 1.
3. **Section déconnectée muette.** Titre h3, accroche, une ligne, bouton « Se connecter » qui ouvre le panneau.
4. **« Se connecter » pour les membres qui reviennent.** Barre latérale « Se connecter » / « Sign in » ; panneau
   « Connectez-vous ou créez un compte » / « Sign in or create an account » ; « Créer un compte gratuit » reste sur
   la ligne d'approche et le mur.
5. **Identité connectée.** `Member.public()` renvoie `name` (user_metadata full_name/name, nettoyé, 60 car. max,
   jamais une adresse) et `provider` ; gardés dans le cookie signé et relus à chaque vérification Supabase. Barre
   latérale : disque d'initiales + nom (adresse en infobulle) ; panneau : nom, adresse, « Compte gratuit · Connecté
   avec Google » et le texte de confidentialité SSO (qui mentionne le nom), cohérent avec l'écran de connexion.
6. **Adresse coupée au milieu du domaine.** `local<wbr>@domaine` et `overflow-wrap: break-word` (panneau et étape
   du code).
7. **Mur trop haut sur téléphone.** Sur ≤ 640 px : pas de marque, une ligne « 100 messages par jour et 10 missions
   du Mode Agent, gratuitement. » au lieu de l'accroche et de la liste ; « Ce que Bird garde » replié sous les
   conditions (tous écrans) ; phrase « Votre message partira dès la connexion. » ; « Ou revenez… » en ligne discrète ;
   ↓ masqué pendant le mur ; défilement « start » quand la carte ne tient pas (marge sous la barre).
8. **Admin : retrait en un clic.** « Autorisé » / « Demandé » sont des badges ; l'action est un bouton à côté.
   Retirer Bird local passe par un `<dialog>` (focus sur « Annuler », Échap annule) ; autoriser, retirer et changer
   d'offre ont « Annuler » dans le toast (re-POST de la valeur précédente). La révocation de clé utilise le même
   dialogue au lieu de `window.confirm`.
9. **Admin à 360 px.** Onglets entiers, compteurs en bande compacte, champs secondaires regroupés en une ligne.
10. **sso.spec.js.** Le clic est vérifié seul (href, aria-busy, brouillon gardé) avec la navigation retenue ; le saut
    vers Supabase est fait à la main (`page.request`, sans suivre la redirection), puis la page va sur `redirect_to`
    avec le code. Aucune requête du navigateur vers Supabase (route avortée). quota.spec.js accepte la ligne courte.

## Vérifications

- `ruff check birds tests scripts` : OK. `node --test tests/js/*.mjs` : 361 OK.
- `pytest -n 8 --ignore=tests/test_core.py` : 5775 OK, 2 échecs hors zone : `test_quota_api::
  test_never_on_the_endpoint_of_the_user` échoue aussi sur `8cfcd8e` (antérieur), `test_crew::
  test_deck_runs_in_parallel_within_the_limits` passe seul (sensible à la charge de la machine).
- `scripts/trigger_bench.py` : 11142/11142 (aucun changement de routage).
- e2e : account.spec, account_api.spec (nouveau), sso.spec, admin.spec, quota.spec : toutes vertes aux quatre
  configurations ; captures regardées (mur 360 clair, mur 1440 sombre, code faux 360 sombre, panneau membre SSO
  360 sombre et 1440 clair, Clés API déconnectée / membre / après déconnexion, dialogue admin 1440 sombre, console
  360 clair).

## Restes connus

- L'accroche du mur dit « des 1 messages » quand le quota anonyme vaut 1 (fixture seulement : la production en
  donne 10) ; pas de forme au singulier pour cette clé.
- Le portefeuille en mémoire date ses mouvements en secondes : la page l'accepte désormais (sinon « 1970 »).

## Revue indépendante (même jour)

- « Connecté avec Google » suivait `app_metadata.provider` de Supabase, c'est-à-dire la **première** façon dont le
  compte a été créé : un compte Google connecté plus tard avec le code e-mail affichait quand même « Connecté avec
  Google ». `sign_in(…, via=)` retient désormais la façon dont **cette** session a été ouverte (« email » pour le code,
  le fournisseur pour le SSO), gardée dans le cookie et jamais remplacée par une vérification Supabase
  (`test_signed_in_with_names_how_this_session_opened_not_how_the_account_was_made`). Le texte de confidentialité du
  panneau mentionne le nom dès qu'un nom est affiché.
- Console : « Annuler » après un retrait de Bird local disait « est revenu comme avant », faux (les installations
  révoquées ne reviennent pas). Toasts dédiés : « peut de nouveau installer Bird local (ses anciennes installations
  restent révoquées) » / « Bird local retiré à … » ; vérifié dans admin.spec.js.
- Clés API : une réponse abandonnée (personne changée en cours de requête) remettait `asking` à null et effaçait la
  requête de la personne suivante (deux requêtes en parallèle possibles) ; corrigé.
- Mur sur téléphone, limite du **réseau** (scope « address ») : l'accroche qui explique pourquoi la carte apparaît
  (« Beaucoup de messages sont partis de votre réseau… ») n'est plus masquée ; seule la liste cède la place à la
  ligne d'offre.
- e2e relancées sur des ports propres (d'autres passes font tourner l'ancien code sur 19464 / 19481) : account 198,
  account_api 56, sso 128, admin 144, quota 144 vérifications, toutes vertes.
