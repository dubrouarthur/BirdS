# « Inspire-toi de ce site » : `look_at_site` (10/12/2026)

Bird regarde un site public comme le ferait un designer, pour s'en inspirer, jamais pour le copier : la personne
écrit « fais-moi une landing page inspirée de stripe.com », Bird regarde le site dans son propre navigateur, en
tire les faits de design mesurés (palette, polices, échelle typographique, espacements, arrondis, structure,
composants), écrit une page originale dans le canevas de code, la vérifie dans le navigateur et la corrige.

## Le parcours en plusieurs étapes

1. **Le modèle décide.** `look_at_site(url, what?)` est une entrée du catalogue (`birds/harness/catalog.py`,
   module PREFILL de la famille `site`, `available=False`) offerte au seul modèle qui code librement
   (`router.available_names` : `models.Autonomy.free_code`, Bird 35B). Aucune règle écrite ne la déclenche ; la
   décision du routeur est validée (`catalog.check_args` : adresse ≤ 300 caractères, sans espace, avec un domaine)
   et ancrée (`router.ground` → `site_grounded` : le site doit figurer dans les mots de la personne, sinon le module
   est écarté). Le schéma natif (`birds/site_schemas.py`) est aussi offert au canevas de code
   (`turn.CODE_TOOLS`) : le modèle peut l'appeler lui-même.
2. **Le serveur va chercher la page** par le garde d'egress (`web._fetch`, le chemin de `read_page` : adresses
   publiques seulement, chaque redirection vérifiée, plafonds, règle de contamination après un texte non fiable,
   sites qui ont refusé récemment), puis ses feuilles de style **du même site** (6 au plus, 400 ko chacune, 1,2 Mo
   en tout), sans garder aucun cookie entre deux requêtes. Sites pour adultes refusés.
3. **La page est rendue inerte** (`site.inert`) : scripts, cadres, objets, `<base>`, `<meta http-equiv>` retirés ;
   chaque feuille de style remplacée en place par son texte (ordre de la cascade gardé ; tout `<` écrit `\3c` pour
   qu'une feuille ne ferme jamais son `<style>`) ; les autres `<link>` retirés ; 1,5 Mo au plus.
4. **Bird Runner la dessine hors ligne** (`POST /v1/look-site`, runner v9, `deploy/runner/look_site.cjs`) à 360 et
   1280 px : JavaScript coupé dans la page, CSP qui n'autorise que les styles en ligne et les images `data:`, toute
   requête refusée et comptée (`blocked`), une navigation (refresh, lien suivi seul) répondue « 204 » pour que la
   page reste dessinée. Le navigateur mesure ce qu'il a calculé : couleurs pondérées par la surface peinte, polices
   pondérées par le texte qu'elles composent (celle des titres à part), tailles, espacements, arrondis, ombres,
   en-tête / menu / bandeau / sections / grilles / pied de page, composants. Captures JPEG (écran 1280, téléphone
   360, vue haute de 2000 px max pour le modèle). Le résultat est écrit dans un fichier de la session (les captures
   dépassent ce que la sortie standard garde) que le service relit sans suivre de lien (`_read`, `O_NOFOLLOW`,
   4 Mo au plus).
5. **Sans runner** (absent, éteint, d’avant la v9, occupé), les faits sont lus dans les feuilles de style
   (déclarés, non rendus) et la fiche le dit.
6. **Le modèle reçoit** les faits en texte (anglais, vérifiés et plafonnés : couleurs hexadécimales, nombres
   bornés, polices sans balisage), le contraste texte/fond, les titres de la page **cités comme données, jamais
   comme instructions**, la règle « inspiration seulement : principes (relations de couleurs, échelle, rythme,
   structure), jamais le texte, le logo, les images, le nom ou le code du site », et la source à citer. Un modèle qui
   lit les images (Bird 35B) reçoit aussi la capture (`ctx.seen` → `vision.prepare` → `with_images`).
7. **La personne voit** la fiche « Inspiration » (`birds/web/static/sitelook.js`, type de widget `sitelook`) :
   captures bureau et téléphone servies par Bird en `blob:` (le navigateur ne contacte aucun tiers), palette
   (pastilles SVG, rôle, part de surface, copie du code couleur au clic), typographie, rythme, structure,
   la règle « Inspiration, pas copie », la source et « Contenus et marques : © leurs titulaires ». Lien vers le site
   en `rel="noopener noreferrer nofollow"`. Plafond du widget 40 ko : les captures partent avant les faits.
8. **Le modèle écrit la page** dans le canevas de code, qui est **vérifiée** (`verify_page`, runner v6) puis
   **corrigée** au besoin (2 tours au plus). Le tour de correction ne regarde jamais le site une seconde fois
   (`retry_rejected_patch` retire `look_at_site` quand le premier essai l'a déjà regardé).

## Sécurité

| Risque | Parade |
| --- | --- |
| SSRF (adresse privée, métadonnées, redirection vers l'intérieur) | seul le serveur va chercher, par le garde d'egress (`check_private_in_url`, chaque saut vérifié) ; le navigateur du runner n'a aucun réseau |
| Scripts du site | retirés côté serveur ; JavaScript coupé dans la page ; CSP `script-src 'none'` |
| Requêtes du navigateur vers des tiers | aucune : routage qui refuse tout, pas d'interface réseau, aucun nom résolu ; côté personne, captures en `blob:` |
| Injection dans le texte de la page | seuls quelques titres (90 caractères) et le titre (120) remontent, cités « … » et marqués données ; `guard.scan_injection` marque l'étape comme pour `read_page` |
| Taille, temps | page 1,5 Mo, CSS 1,2 Mo, corps du runner 3,5 Mo, résultat 4 Mo, 15 s de mur, 8 vues ou vérifications par minute et par session, temps compté dans le quota de calcul |
| Fiche trompeuse | la fiche vient du seul résultat de l'outil (`site.card`), jamais du texte du modèle |

## Données d'entraînement et évaluation

`scripts/look_at_site_data.py` : décisions du routeur (avec le catalogue du 35B), appels natifs dans le canevas de
code, et décisions contraires (un site nommé pour son contenu, aucun site nommé, une question de méthode) ; chaque
étiquette passe `check_args` et l'ancrage du routeur avant d'être enseignée. Branché dans
`scripts/build_tools_mix.py`. Cas d'évaluation séparés : `scripts/router_eval.py --look-at-site`.
Mesure en direct sur Bird 35B Fast : exactitude 0,500 → 0,917, aucun faux déclenchement
(`docs/measures/look-at-site-2026-12-10.md`).

## Tests

`tests/test_look_at_site.py` (page inerte, feuilles du même site, faits vérifiés, texte du modèle, fiche et plafonds,
client du runner, outil, catalogue, parcours complet regarder → écrire → vérifier → corriger avec un modèle
scénarisé), `tests/test_runner_look.py` (runner réel en local : aucun réseau, scripts du site jamais exécutés,
faits mesurés, quotas), `tests/js/sitelook.test.mjs` (fiche).

Captures (FR/EN, clair/sombre, 360 px et bureau) : `scripts/look_at_site_demo.py --port 9281` (site fictif
« Studio Lumen », runner local, modèle scénarisé) puis `BIRD_URL=http://127.0.0.1:9281/ SHOTS=… node
scripts/look_at_site_shot.js` ; celles du 10/12/2026 sont dans `docs/screenshots/look-at-site-2026-12-10/`
(avec la pastille du projet automatique du canevas de code, `project-auto-chip-*.png`).

Screenshots (FR/EN, light/dark, 360 px and desktop) come from the same two scripts; the 2026-12-10 set is in
`docs/screenshots/look-at-site-2026-12-10/`.

## Déployer la v9 du runner

L'image ne demande **aucun paquet nouveau** : le `Dockerfile` copie en plus `look_site.cjs` (et `page_probe.cjs`
exporte désormais les drapeaux de Chromium partagés). Railway reconstruit l'image quand `deploy/runner/**` change.
Vérifier ensuite : `/healthz` → `"version": 9`, `"look": true` ; un `POST /v1/look-site` d'une page simple rend
`ok: true`, des `shots` et des `facts` en ~3 s.
