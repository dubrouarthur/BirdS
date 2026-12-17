# Génération d'image (`generate_image`)

« Génère une image d'un chat astronaute » : Bird crée l'image, l'affiche dans une fiche soignée, et la fait évoluer
au fil de l'échange (« plus réaliste, au coucher du soleil » → version 2 du même élément). Le modèle décide d'appeler
l'outil et rédige la description ; le harnais exécute, vérifie, compte et affiche. L'image vient toujours du résultat
de l'outil, jamais du texte du modèle.

En attendant un modèle d'image hébergé par Bird, le service par défaut est **Hugging Face Inference Providers** avec
**Qwen/Qwen-Image-2512** (licence Apache-2.0). L'endpoint se change dans la console (`/admin/images`) ou par
l'environnement, sans toucher au code.

## 1. Vue d'ensemble

| Élément | Fichier |
|---|---|
| Schéma de l'outil, textes FR/EN | `birds/image_schemas.py` (ajouté à `EXTRA_TOOLS` dans `birds/tools.py`) |
| Fournisseurs, endpoints, métadonnées, règles de contenu, quota | `birds/harness/imagegen.py` |
| L'outil (fiche, versions, refus, quota) | `birds/harness/tools/image.py` |
| Entrée de catalogue (routeur guidé) | `birds/harness/catalog.py` (`generate_image`, famille `image`) |
| Fiche vérifiée avant de quitter le serveur, appelant du quota | `birds/web/images_web.py` |
| Console « Génération d'image — endpoints » | `birds/web/admin_images.py`, `birds/web/admin_images_static/` |
| Fiche dans le chat | `birds/web/static/image-card.js`, `image-card.css` ; plusieurs images d'une réponse : `image-set.js` (carrousel) |
| Migration (liste partagée entre instances) | `deploy/supabase/migrations/0021_image_endpoints.sql` |
| Jeu d'évaluation et exemples d'entraînement | `scripts/bench_image.py` |
| Tests | `tests/test_imagegen.py`, `tests/test_admin_images.py`, `tests/js/image-card.test.mjs`, `tests/js/image-set.test.mjs`, `tests/e2e/image_carousel.spec.js` |

## 2. Contrat du fournisseur (vérifié le 11/12/2026)

Correspondance modèle → fournisseur : `GET https://huggingface.co/api/models/Qwen/Qwen-Image-2512?expand[]=inferenceProviderMapping`
répond `fal-ai` (`providerId` `fal-ai/qwen-image-2512`, tâche `text-to-image`, statut `live`). Bird garde cette
correspondance en dur pour le modèle par défaut (aucun appel au Hub) ; pour un autre modèle, elle est lue une fois par
heure.

Appel (un seul hôte, `router.huggingface.co`) :

```
POST https://router.huggingface.co/fal-ai/fal-ai/qwen-image-2512
Authorization: Bearer <jeton Hugging Face>
Content-Type: application/json

{"prompt": "...", "image_size": {"width": 1024, "height": 1024}, "seed": 42, "negative_prompt": "...",
 "num_inference_steps": 20, "sync_mode": true, "output_format": "jpeg", "enable_safety_checker": true}
```

Réponse `200` en 3 à 4 s pour 512 × 512 en 20 étapes :

```
{"images": [{"url": "data:image/jpeg;base64,...", "width": 512, "height": 512, "content_type": "image/jpeg"}],
 "seed": 42, "has_nsfw_concepts": [false], "timings": {"inference": 2.4}, "prompt": "..."}
```

- `sync_mode: true` : l'image revient **dans la réponse** (URI `data:`). Sans lui, la réponse donne une adresse
  `https://v3b.fal.media/...` : un second hôte à autoriser. Bird envoie toujours `sync_mode`.
- `has_nsfw_concepts: [true]` : image retenue par le filtre du fournisseur → fiche « Image non générée », rien compté.
- `prompt` manquant : `422` avec `{"detail": [{"type": "missing", "loc": ["body", "prompt"]}]}`, non facturé.
- En-tête `X-Fal-Billable-Units: 1` par image.

Les deux autres types d'endpoint :

| Type | Appel | Réponse lue |
|---|---|---|
| `openai_images` (API d'images compatible OpenAI) | `POST {base}/images/generations` `{"model", "prompt", "size": "1024x1024", "n": 1, "response_format": "b64_json"}` | `data[0].b64_json` (ou `data[0].url` en https, relu par le garde d'egress) |
| `hf_endpoint` (Inference Endpoint dédié) et fournisseur `hf-inference` | `POST {base}` `{"inputs": "...", "parameters": {"width", "height", "seed", "negative_prompt", "num_inference_steps"}}` | les octets de l'image (`image/png` ou `image/jpeg`) |

## 3. Ce que fait l'outil

Arguments : `prompt` (obligatoire, rédigé en anglais par le modèle, 1 200 caractères au plus), `title` (titre court
dans la langue de la personne), `aspect` (`square` 1024 × 1024, `landscape` 1216 × 832, `portrait` 832 × 1216, `wide`
1344 × 768, `tall` 768 × 1344), `negative_prompt`, `seed`, `edit` (`new` ou `change`).

1. **Règles de contenu** (`imagegen.refusal`) : contenu sexuel ou nudité, toute sexualisation d'une personne mineure,
   violence très crue → fiche « Image non générée », aucun appel au fournisseur. Le modèle refuse d'abord (description
   de l'outil), le filtre du fournisseur passe en dernier (`enable_safety_checker`).
2. **Quota du jour** (`imagegen.Quota`) : par personne et pour le déploiement (§ 5). Épuisé → fiche « Images du jour
   utilisées », aucun appel.
3. **Appel gardé** (`imagegen.generate`) : `guard.check_url` puis `guard.pinned_stream` (https, adresse publique, IP
   épinglée), délai de 75 s (`BIRD_IMAGE_TIMEOUT_S`), réponse plafonnée à 24 Mo. **Une** reprise si le fournisseur se
   réveille (connexion coupée, 500/502/503/504) ; jamais après un délai dépassé ni un 429 (un appel payant n'est pas
   doublé). Erreurs typées (`ImageError.code`) : `not_configured`, `auth`, `busy`, `down`, `timeout`, `unreachable`,
   `bad_answer`, `filtered`, `refused`, `too_large`. Une panne donne la fiche calme « Réessayer » du harnais
   (`toolerrors`), et l'image n'est pas comptée.
4. **Fichier de Bird** (`imagegen.encode`) : l'image est décodée puis réécrite en JPEG (qualité 90) avec, dans son
   EXIF, la description, la graine, le format, le titre, le modèle, la date et l'historique des versions, et la marque
   IPTC « média créé par un algorithme entraîné » (transparence). Nom : `bird-image-<id>-v<n>.jpg`, écrit dans
   `bird_out/` et livré comme tout fichier que Bird fabrique (dans la réponse, gardé par le navigateur).
5. **Fiche** (`ctx.step_info["widget"]`, type `image`) : reconstruite champ par champ par `images_web.card` avant de
   quitter le serveur. Elle ne contient aucune adresse : la page affiche le fichier de la réponse par une adresse
   `blob:` (CSP inchangée, `img-src 'self' blob:`).

### Versions (continuité)

La retouche exige une demande explicite dans le texte de la personne. Le serveur rattache au tour une photo
jointe validée ou, à défaut, la dernière image créée par Bird. Plusieurs photos exigent une consigne collective.
Une transcription, une page PDF ou une pièce Office ne sert jamais de référence. Sur le modèle multimodal,
la décision peut lire les photos directement, sans appel de transcription préalable.

Le service d'édition par défaut utilise Qwen/Qwen-Image-Edit-2511 via Hugging Face et fal.ai.
Les photos sont orientées, redimensionnées à 1 536 pixels au maximum et réencodées sans métadonnées.
Un service compatible OpenAI reçoit les fichiers via /images/edits. En cas d'échec ou d'incompatibilité,
la retouche s'arrête sans réexpédition ni génération de substitution à partir du texte seul.

Pour une retouche, le modèle rappelle l'outil avec `edit: "change"` et la description **complète** de la nouvelle
image. L'outil retrouve la version précédente dans les fichiers de la conversation que la page renvoie
(`.bird_made/`, `birds/web/made.py`), lit ses métadonnées dans le fichier, garde l'identifiant, le format et la graine
(même composition autant que le modèle le permet), et produit la version suivante. « Régénérer » (même description)
tire une nouvelle graine. La fiche affiche « Version 2 », liste les versions précédentes avec leur vignette et
« Reprendre la v1 ».

## 4. La fiche

Image dans un cadre clair ou sombre, texte alternatif « Image générée par IA : titre. résumé de la description »,
légende « BirdImage v1 · licence Apache-2.0 » (la licence vient de `source.license` ; sans licence connue, « BirdImage
v1 » seul ; jamais le fournisseur, même pour une fiche enregistrée avant), actions **Télécharger**,
**Régénérer**, **Varier**, **Agrandir**, versions précédentes, puces de suite (« Plus réaliste », « Au coucher du
soleil », « En aquarelle », « Format paysage »), description envoyée au modèle d'image (repliée, copiable), images
restantes du jour quand il en reste trois ou moins. Squelette animé tant que l'image n'est pas affichée ; états
« Image non générée », « Images du jour utilisées », et « L'image n'est plus sur cet appareil » avec « Recréer
l'image ». 360 px et bureau, clavier et lecteur d'écran. Bird n'a pas de canvas d'image : « Agrandir » ouvre l'image
en grand dans la page.

### Plusieurs images dans une réponse : un carrousel

Quand une même réponse porte deux images prêtes ou plus (par exemple les visuels d'une présentation), elles forment
**une seule fiche** au lieu d'une pile (`image-set.js`, demande du propriétaire le 17/12/2026 : trois fiches empilées
prenaient plusieurs écrans). Le regroupement vient des résultats d'outil de la réponse (les fiches `image` vérifiées
par le serveur), jamais de son texte ; une image seule garde sa fiche, un refus ou un quota reste sa propre fiche.

Une grande image à la fois, son titre dessous, puis sa légende (« BirdImage v1 · licence … », toujours visible
pour l'image affichée) et exactement les actions de la fiche simple, appliquées à cette image (Retoucher, Télécharger,
Régénérer, Varier, Agrandir, versions, puces). Compteur « 1 / 3 », flèches précédent / suivant sur l'image (jamais de
retour au début, pas de défilement automatique), bande de vignettes sous l'image (des points quand la fiche fait moins
de 250 px), glissement au doigt (événements pointeur), flèches du clavier quand le focus est dans le carrousel,
Début / Fin sur les vignettes. « Agrandir » passe d'une image à l'autre du groupe et le carrousel suit. Les diapositives
partagent une même case de grille et un même cadre, aussi haut que l'image la plus haute et aussi large que la plus
large : la fiche garde sa hauteur en changeant d'image, et une image en paysage n'est pas réduite à la largeur d'un
portrait. Accessibilité : région `aria-roledescription` « carrousel », chaque diapositive un groupe « 2 sur 3 :
titre », annonce polie du changement, cibles de 44 px. L'image affichée est gardée quand la réponse est redessinée ;
« Livrables » amène la diapositive de l'image demandée. Une image régénérée ou retouchée arrive, comme avant, dans
la réponse suivante avec ses versions. À l'impression, toutes les images sont listées ; l'export texte aussi.

Deux doigts zooment la page comme partout ailleurs (`touch-action: pan-y pinch-zoom`) : un second doigt, ou le
navigateur qui reprend le geste, annule le glissement, et sur une page zoomée un mouvement de côté déplace la page au
lieu de changer d'image. Une touche flèche ne fait jamais tomber le focus sur la page : il passe au même bouton de la
nouvelle image ou, s'il y est replié (« Description » fermée, versions masquées), à ce qui le déplie. « Agrandir »
garde un seul cadre pour le groupe (aussi large que l'image la plus large, aussi haut que la plus haute, chacune
ajustée à l'écran) : précédent / suivant restent en place d'une image à l'autre. En couleurs forcées, la vignette
courante garde un anneau épais et son point la couleur de surbrillance du système. Quand la réponse est redessinée,
la bande ramène la vignette courante dans sa vue.

**Nom public.** Partout où une personne lit le nom du modèle d'image (fiche, ligne d'étapes, crédits écrits dans les
documents, offres, console), c'est « BirdImage v1 » : `IMAGE_PUBLIC_NAME` dans `birds/harness/imagegen.py` (serveur),
`birds/web/static/answers-i18n.js` (chat) et `birds/web/admin/cloud-margin.js` (console), que
`tests/test_image_public_name.py` garde égaux. L'étape d'une image dit ce qui a été fait (« Image créée · BirdImage
v1 · version 2 », « Image non générée ») et n'affiche ni le texte que l'outil rend au modèle (ses consignes,
l'identifiant interne, le nom du fichier) ni le service qui l'a dessinée. Les textes lus par le modèle (résultat de
l'outil, notes de l'agent, défaut renvoyé quand un document Word laisse de côté l'image trouvée :
`office_media.model_alt`) et les données (`source.model`, libellé de l'endpoint par défaut, métadonnées du fichier)
gardent l'identifiant interne `IMAGE_BRAND` (« birdimage ») : les changer serait un changement de prompt, à mesurer
avant / après. La console lit ce libellé, comme celui d'une liste enregistrée avant le changement de nom, en « BirdImage
v1 » (`imageEndpointLabel`) et le réenregistre en identifiant interne quand on le garde. « Générée par IA » reste là
où il informe : le texte alternatif, la copie de la fiche, les crédits des documents (« Illustration générée par IA ·
BirdImage v1 », EN « AI-generated illustration · BirdImage v1 », pour l'image du tour comme pour une image précédente :
`office_media.ai_credit`) et les métadonnées du fichier téléchargé (marque IPTC « trainedAlgorithmicMedia »,
`ai_generated` dans la description EXIF). Dans un document Word ou PowerPoint, l'image est réencodée sans ces
métadonnées : le crédit et le texte alternatif le disent à leur place.

## 5. Configuration

| Variable | Rôle | Défaut |
|---|---|---|
| `HF_TOKEN` | La clé du service par défaut (jeton Hugging Face avec le droit « Inference Providers »). Environnement uniquement. Sans elle, l'outil n'est pas proposé. | — |
| `BIRD_IMAGE` | `0` coupe la génération d'image. | activée si une clé est présente |
| `BIRD_IMAGE_KIND`, `BIRD_IMAGE_BASE_URL`, `BIRD_IMAGE_MODEL`, `BIRD_IMAGE_KEY_ENV`, `BIRD_IMAGE_LABEL`, `BIRD_IMAGE_PROVIDER`, `BIRD_IMAGE_LICENSE` | Un endpoint décrit par l'environnement (même configuration que la console, sans base de données). `BIRD_IMAGE_KEY_ENV` est le **nom** de la variable qui porte la clé : `HF_TOKEN` ou un nom en `BIRD_IMAGE_…`. `HF_TOKEN` n'est envoyé qu'aux hôtes de Hugging Face (`*.huggingface.co`, `*.endpoints.huggingface.cloud`) : une entrée qui le nomme avec une autre adresse est refusée (`key_host`) à l'enregistrement et de nouveau à l'appel ; un autre service reçoit sa propre variable `BIRD_IMAGE_…`. | endpoint par défaut |
| `BIRD_IMAGE_ENDPOINTS` | Une liste JSON d'endpoints (mêmes champs que la console). | — |
| `BIRD_IMAGE_TIMEOUT_S` | Délai d'un appel. | 75 |
| Visiteurs | Un compte est obligatoire. L’ancienne variable `BIRD_ANON_DAILY_IMAGES` est ignorée. | 0 |
| `BIRD_USER_DAILY_IMAGES` | Compte gratuit. Une valeur supérieure à 1 est ramenée à 1, 0 désactive la création. | 1 |
| `BIRD_PRO_DAILY_IMAGES` | Même règle pour un compte Pro. | 1 |
| `BIRD_TOTAL_DAILY_IMAGES` | Plafond du déploiement, par jour (`0` : pas de plafond global). | 2000 |

Ordre des sources : liste enregistrée dans la console, sinon l'environnement, sinon l'endpoint par défaut. L'endpoint
utilisé est celui **par défaut**, s'il est activé et que sa clé est présente ; sinon le premier activé dont la clé est
présente.

**Hôtes à autoriser en sortie** : `router.huggingface.co` (le seul pour le service par défaut) ; `huggingface.co`
seulement pour un modèle Inference Providers autre que celui par défaut (lecture de la correspondance) ; l'hôte de
tout endpoint ajouté dans la console. `fal.media` n'est pas nécessaire (`sync_mode`).

Création et retouche partagent la même image quotidienne par compte dans le fuseau `BIRD_QUOTA_TZ`.
Réutiliser une illustration dans un document ne débite rien. Un compte connecté dont l’adresse vérifiée
figure dans `BIRD_ADMIN_EMAILS` est exempt du plafond individuel. Le plafond de dépense global reste en vigueur.
Le serveur réserve le quota avant l’appel et le restitue en cas d’échec du fournisseur. Si le compteur
partagé est configuré et ne répond plus, la génération est suspendue pour éviter les doubles dépenses.
Seule une empreinte à clé identifie le compte dans le compteur.

## 6. Console : « Génération d'image — endpoints » (`/admin/images`)

Réservée à la session d'administration (404 console fermée, 401 hors session ; toute écriture demande la même origine
et l'en-tête `X-Bird-Admin`). Chaque action laisse une ligne d'audit.

- La liste : nom, type (« Hugging Face Inference Providers », « API d'images compatible OpenAI », « Hugging Face
  Inference Endpoint (dédié) »), adresse de base, modèle, **nom** de la variable de la clé avec « Clé présente » ou
  « Clé absente », activé, par défaut, « Utilisé par le chat ».
- Ajouter, modifier, activer ou désactiver, choisir par défaut, supprimer, revenir à l'environnement.
- **Tester** : une petite image (512 × 512, 20 étapes), affichée avec sa durée, ou l'erreur en clair. Un test à la
  fois (8 s d'écart), 20 par heure et par instance au plus : chaque test est une vraie image facturée.
- Une clé n'est jamais saisie, stockée, renvoyée ni journalisée : le corps d'une entrée n'a aucun champ pour elle.
- Adresse validée par les règles de sortie à l'enregistrement (https, adresse publique, hors liste noire) puis à
  chaque appel.

Routes : `GET /api/admin/images`, `PUT /api/admin/images/{id}`, `POST …/{id}/enabled`, `POST …/{id}/default`,
`DELETE …/{id}`, `POST …/{id}/test`, `POST /api/admin/images/reset`.

Stockage : une ligne de `bird.app_settings` (clé `image_endpoints`), lue au plus toutes les 30 s par chaque instance,
par la fonction `public.bird_image_endpoints(op, value)` (`service_role` seul). Migration
`0021_image_endpoints.sql`, idempotente, **à appliquer en production** ; sans elle, la console affiche « La base de
données n'a pas répondu » et l'environnement s'applique. Sans base de données, la liste reste sur l'instance.

## 7. Le modèle décide

Aucune règle écrite à la main ne déclenche l'outil. Sur Bird 35B et 35B Fast (agent d'abord), le modèle reçoit
l'outil en function calling natif ; sur le modèle guidé, le routeur le choisit dans le catalogue (sortie structurée
validée par schéma). `scripts/bench_image.py` porte le jeu fixe (16 demandes à créer, 24 faux amis, 6 retouches,
3 refus) et les 49 exemples d'entraînement (routeur et appels natifs) ; `--live` mesure la décision du modèle sans
générer d'image.

Frontière connue avec `draw_scene` (dessins de Bird à partir de ses formes) : « dessine … » reste un dessin ;
« image », « photo », « visuel », « illustration réaliste » vont à `generate_image`. Sur le chemin guidé, les indices
du dessin se déclenchent encore sur « illustration » et « style aquarelle » : à corriger par les exemples
d'entraînement, pas par une règle de plus.

## 8. Mesures (11/12/2026)

Voir `docs/HARNESS.md` § 35 pour les chiffres : tests, banc des déclenchements, audit de fiabilité, vérifications en
direct sur Bird 35B Fast.

## 9. Branchements dans les fichiers partagés

- `birds/tools.py` : `EXTRA_TOOLS += IMAGE_SCHEMAS`.
- `birds/harness/catalog.py` : le module `generate_image`, sa longueur de description, sa vérification d'argument.
- `birds/harness/router.py` : `available_names` (proposé seulement si configuré), `previous_summary` (image affichée).
- `birds/harness/toolerrors.py` : `WHAT["generate_image"]`.
- `birds/web/server.py` : import de l'outil, `held` sans clé, `TOOL_TEXT`, `tools_info`, montage du quota et de la
  console, appelant du quota autour du tour.
- `birds/web/widgets.py` : type `image` (vérifié par `images_web.card`, plafond 16 Ko).
- `birds/web/settings.py` : les quatre quotas.
- `birds/web/static/widgets.js` : import, `...IMAGE_RENDER`, texte de copie ; `groupImages` et `...IMAGE_SET_RENDER` (carrousel).
- `birds/web/static/turns.js`, `session-actions.js` : « Livrables » appelle `_reveal` d'une diapositive avant de la montrer.
- `scripts/tools_audit.py` : le cas `generate_image` de l'audit de fiabilité.

À faire par les propriétaires des fichiers non modifiés ici :

- `birds/harness/tools/__init__.py` : `from birds.harness.tools.image import generate_image` et
  `"generate_image": generate_image` dans `TOOLS` (aujourd'hui l'outil s'enregistre lui-même à l'import).
- `birds/web/admin/admin.js` (ou `index.html`) : un lien vers `/admin/images` dans l'onglet Modèles, par exemple
  `<a class="btn btn-quiet" href="/admin/images">Génération d'image</a>`.
- `birds/web/static/answers-i18n.js` : `"tool.generate_image"` et `"live.generate_image"` (FR et EN) ; aujourd'hui
  `image-card.js` les ajoute au chargement des fiches.
- `birds/web/static/core.js` : une icône `generate_image` dans `ICONS` (l'icône générique sert en attendant).
- `birds/web/static/lazy.js` et `birds/web/share.py` (`CARD_SHEETS`) : `image-card.css` (la fiche charge sa feuille
  elle-même en attendant ; une conversation partagée n'a pas encore le style de la fiche).
