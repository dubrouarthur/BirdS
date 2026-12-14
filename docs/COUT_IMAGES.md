# BirdCloud — coût des images

**BirdImage et le texte partagent le même budget mensuel.** Le compte affiche un seul pourcentage de consommation. Le nombre d’images peut compléter le relevé, sans seconde jauge. Chaque création ou retouche validée contribue au total une seule fois, en plus des jetons utilisés pour la demande. Ce suivi ne déclenche aucun paiement.

## Que mesure-t-on ?

| Parcours | Mesure disponible | Traitement |
| --- | --- | --- |
| Photo jointe, capture Playwright, aperçu de document envoyé au modèle | Jetons du fournisseur pour la requête multimodale | Les images font partie des `prompt_tokens`. Aucun tarif de génération à ajouter. Un rendu local sans appel au modèle ne déclenche aucun coût de modèle. |
| OCR séparé, notamment pour un PDF scanné | Jetons d’entrée et de sortie de chaque appel de lecture | Les inclure une fois. Le [serveur de chat](../birds/web/backends.py) les ajoute au bilan ou produit directement le reçu OCR. Une lecture sans compteurs valides rend le total estimatif et le [suivi privé](../birds/web/cloud_usage.py) l’exclut des jetons mesurés. |
| Génération ou retouche par l’outil | Sortie validée, route et unités déclarées ou dimensions originales | Estimer séparément le coût fournisseur par sortie. Le reçu du tour réunit les jetons mesurés et le montant des images. Réinsérer un même JPEG dans deux diapositives ne déclenche aucune création. |
| GPU d’une instance dédiée ou autre fournisseur | Temps de réponse observé, sans temps GPU attribuable | Coût inconnu sans barème et activité réelle de l’instance. Les secondes réseau incluent potentiellement file d’attente, chargement, transfert et reprise. Elles ne mesurent ni les secondes GPU ni les Wh. |

Le [navigateur de l’Atelier](../birds/workshop/preview_stdio.py) n’envoie les captures au modèle que lorsque la vision est active. Le [relais](../birds/workshop/relay.py) recueille les compteurs d’inférence. Un même visuel présent dans plusieurs requêtes peut contribuer à plusieurs reçus légitimes. Les jetons de préfixe en cache sont inclus dans le total d’entrée. Ne pas additionner deux reçus cumulatifs successifs du même tour.

## Sources et hypothèses de calcul

D’après le relevé public du 14 décembre 2026, Hugging Face [indique appliquer les prix du fournisseur sans majoration](https://huggingface.co/docs/inference-providers/pricing#pay-as-you-go-details). Son catalogue confirme les routes ci-dessous. Les prix proviennent des fiches fal, qui publient aussi [la méthode de tarification des sorties](https://fal.ai/docs/documentation/model-apis/pricing).

| Opération | Modèle et correspondance publique HF | Route fal et prix par mégapixel de sortie |
| --- | --- | --- |
| Création | [Qwen/Qwen-Image-2512](https://huggingface.co/api/models/Qwen/Qwen-Image-2512?expand=inferenceProviderMapping) | [fal-ai/qwen-image-2512](https://fal.ai/models/fal-ai/qwen-image-2512) · 0,02 USD, arrondi au mégapixel supérieur |
| Retouche | [Qwen/Qwen-Image-Edit-2511](https://huggingface.co/api/models/Qwen/Qwen-Image-Edit-2511?expand=inferenceProviderMapping) | [fal-ai/qwen-image-edit-plus](https://fal.ai/models/fal-ai/qwen-image-edit-plus) · 0,03 USD |

L’[estimateur](../birds/web/image_costs.py) utilise en priorité l’en-tête `X-Fal-Billable-Units` de la réponse réussie sur la route HF/fal. Le [contrat observé en décembre](IMAGES.md) mentionne une unité par image. Une valeur ambiguë, fractionnaire ou hors plage laisse le coût inconnu. Sans cet en-tête, Bird applique la convention de l’[exemple de calcul publié par fal](https://fal.ai/docs/documentation/serverless/publishing-to-marketplace#common-patterns) et arrondit `largeur × hauteur / (1024 × 1024)` à l’entier supérieur. Cette convention reste une hypothèse, notamment pour la retouche dont la fiche ne précise pas l’arrondi.

Les cinq dimensions demandées par Bird tiennent dans une unité. À prix public, 80 créations et 20 retouches d’une unité représentent 2,20 USD. Le tarif automatique repose sur ces montants en dollars et une parité de calcul de 1 USD pour 1 EUR. Les remises, crédits du compte, taxes ou différences de traitement du fournisseur demandent un rapprochement avec le relevé HF. Sans barème configuré, un autre modèle, hôte ou fournisseur laisse le tarif inconnu.

Le tarif automatique de birdimage est de **0,05 crédit par unité de création** et **0,075 crédit par unité de retouche**. Le calcul multiplie le coût estimé par 2,5. Avec une TVA de 20 % et la parité de calcul ci-dessus, la marge brute indicative en recharge est de 52 % dans les deux cas. Le taux de change réel et les frais du fournisseur peuvent modifier cette marge.

Le serveur transmet le débit de chaque tour dans `image_amount_micros`. Un prix saisi dans l’administration reste prioritaire, même s’il correspond à l’ancien tarif de 0,12 ou 0,18 crédit. Les anciens reçus qui omettent le débit conservent leur interprétation historique en base, avec un multiplicateur de 6.

## Tarifs configurables

Dans **Admin → Générateurs d’image**, sélectionner le fournisseur actif puis régler séparément le coût fournisseur HT et le débit en crédits par mégapixel pour la création et la retouche. Chaque paire doit contenir deux montants positifs. Effacer les deux valeurs rétablit le tarif automatique lorsqu’il existe. Vérifier les deux opérations lors d’un changement de fournisseur.

Hors abonnement, 1 crédit correspond à 1 € TTC. Avec 20 % de TVA, la [marge brute indicative](BIRDCLOUD_AGENT.md#recharge-et-marge-par-usage) vaut `1 − coût fournisseur HT ÷ (débit en crédits / 1,20)`. L’objectif de 60 % donne une suggestion de 0,06 crédit pour un coût de 0,02 € HT. La suggestion n’écrase jamais le prix saisi. Un tarif à perte reste autorisé. Pour les forfaits, la [simulation](BIRDCLOUD_AGENT.md#marge-par-forfait) utilise le prix mensuel et les coûts réels par crédit des usages accessibles.

La console lit les tarifs effectifs dans le champ privé `image_rates` de `/api/admin/birdcloud/pricing`. La liste contient une paire coût et débit par mégapixel pour la création puis la retouche si elle est prise en charge. Une liste vide indique une génération désactivée. Une valeur `null` signale un tarif ou un réglage inconnu et rend la simulation partielle. La lecture ne lance aucune génération.

La [migration de marge indicative](../deploy/supabase/migrations/20261214224000_birdcloud_advisory_margin.sql) est nécessaire pour enregistrer les débits explicites sous l’ancien seuil. Elle conserve le calcul historique des reçus sans montant explicite. Aucun ancien solde n’est recalculé.

## Vérification du débit mensuel

Le [test du chat avec PostgreSQL](../tests/test_monthly_chat_image_sql.py) utilise une base jetable et des fournisseurs simulés. Son barème de test conserve les anciens prix de jetons. Les 20 000 jetons d’entrée et 2 000 de sortie valent ensemble 0,011520 crédit.

| Scénario testé | Coût fournisseur de l’image | Débit image | Débit total du tour |
|---|---|---|---|
| Création au tarif automatique | 0,02 € HT | 0,050000 crédit | 0,061520 crédit |
| Création avec l’ancien tarif saisi dans l’administration | 0,02 € HT | 0,120000 crédit | 0,131520 crédit |
| Création à perte | 0,02 € HT | 0,000001 crédit | 0,011521 crédit |

Pour chacun des trois tarifs, le test vérifie qu’un solde épuisé bloque la demande suivante avant tout nouvel appel. Relire le flux ou renvoyer le même reçu laisse le solde inchangé. Ces contrôles locaux ne confirment aucun déploiement.

## Mesure privée côté serveur

Le [générateur](../birds/harness/imagegen.py) décode l’image et relève ses dimensions avant le redimensionnement local. L’[outil](../birds/harness/tools/image.py) appelle l’observateur facultatif `Caller.on_image(route, provider=…, width=…, height=…, attempts=…)` une fois par résultat validé. La référence de route porte l’identifiant d’endpoint, le type, le modèle, le fournisseur configuré, la reconnaissance du routeur HF et les unités déclarées. Aucune description, photo, donnée de compte, URL, clé ni valeur brute d’en-tête n’est transmise à l’observateur. Il reste privé à la requête. Seule la route effective différencie une création d’une retouche de photo qui peut aussi commencer en version 1.

- Plusieurs photos de référence pour une retouche et deux tentatives pour une sortie aboutie comptent chacune pour **une sortie**. Un refus, un quota épuisé, un contenu illisible ou une erreur du fournisseur ne prouvent aucune sortie. Après une coupure ambiguë, le relevé du fournisseur fait foi.
- Si l’enregistrement local échoue après validation, l’observation fournisseur reste acquise et le quota de livraison est rendu. Une erreur de l’observateur n’empêche pas la livraison.
- Pour agréger les observations, garder distincts le nombre de sorties, le coût fournisseur estimé, le débit en crédits et le nombre de coûts inconnus. Préserver ces compteurs lors de la reprise signée d’un tour. Le test d’image déclenché dans l’administration est extérieur au parcours de chat.

Les [tests de non-régression](../tests/test_image_costs.py) emploient des JPEG synthétiques et un fournisseur HTTP en mémoire. Aucun appel d’inférence payant, relevé de compte ou GPU de production n’a été utilisé pour cet audit.
