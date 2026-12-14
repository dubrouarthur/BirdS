# BirdCloud — coût des images

Relevé public du 14 décembre 2026. **Pour les formats actuels de Bird, prévoir environ 0,02 USD par création et 0,03 USD par retouche avec le fournisseur par défaut.** La lecture d’une pièce jointe ou d’une capture par le modèle relève des jetons d’entrée. L’estimateur ne débite aucun compte.

## Que mesure-t-on ?

| Parcours | Mesure disponible | Traitement |
| --- | --- | --- |
| Photo jointe, capture Playwright, aperçu de document envoyé au modèle | Jetons du fournisseur pour la requête multimodale | Les images font partie des `prompt_tokens`. Aucun tarif de génération à ajouter. Un rendu local sans appel au modèle ne déclenche aucun coût de modèle. |
| OCR séparé, notamment pour un PDF scanné | Jetons d’entrée et de sortie de chaque appel de lecture | Les inclure une fois. Le [serveur de chat](../birds/web/backends.py) les ajoute au bilan ou produit directement le reçu OCR. Une lecture sans compteurs valides rend le total estimatif et le [suivi privé](../birds/web/cloud_usage.py) l’exclut des jetons mesurés. |
| Génération ou retouche par l’outil | Sortie validée, route et unités déclarées ou dimensions originales | Estimer séparément le coût fournisseur par sortie. Les jetons du modèle qui a demandé l’outil restent dans son propre reçu. Réinsérer un même JPEG dans deux diapositives ne déclenche aucune création. |
| GPU d’une instance dédiée ou autre fournisseur | Temps de réponse observé, sans temps GPU attribuable | Coût inconnu sans barème et activité réelle de l’instance. Les secondes réseau incluent potentiellement file d’attente, chargement, transfert et reprise. Elles ne mesurent ni les secondes GPU ni les Wh. |

Le [navigateur de l’Atelier](../birds/workshop/preview_stdio.py) n’envoie les captures au modèle que lorsque la vision est active. Le [relais](../birds/workshop/relay.py) recueille les compteurs d’inférence. Un même visuel présent dans plusieurs requêtes peut contribuer à plusieurs reçus légitimes. Les jetons de préfixe en cache sont inclus dans le total d’entrée. Ne pas additionner deux reçus cumulatifs successifs du même tour.

## Sources et hypothèses de calcul

Hugging Face [indique appliquer les prix du fournisseur sans majoration](https://huggingface.co/docs/inference-providers/pricing#pay-as-you-go-details). Son catalogue confirme les routes ci-dessous. Les prix proviennent des fiches fal, qui publient aussi [la méthode de tarification des sorties](https://fal.ai/docs/documentation/model-apis/pricing).

| Opération | Modèle et correspondance publique HF | Route fal et prix par mégapixel de sortie |
| --- | --- | --- |
| Création | [Qwen/Qwen-Image-2512](https://huggingface.co/api/models/Qwen/Qwen-Image-2512?expand=inferenceProviderMapping) | [fal-ai/qwen-image-2512](https://fal.ai/models/fal-ai/qwen-image-2512) · 0,02 USD, arrondi au mégapixel supérieur |
| Retouche | [Qwen/Qwen-Image-Edit-2511](https://huggingface.co/api/models/Qwen/Qwen-Image-Edit-2511?expand=inferenceProviderMapping) | [fal-ai/qwen-image-edit-plus](https://fal.ai/models/fal-ai/qwen-image-edit-plus) · 0,03 USD |

L’[estimateur](../birds/web/image_costs.py) utilise en priorité l’en-tête `X-Fal-Billable-Units` de la réponse réussie sur la route HF/fal. Le [contrat observé en décembre](IMAGES.md) mentionne une unité par image. Une valeur ambiguë, fractionnaire ou hors plage laisse le coût inconnu. Sans cet en-tête, Bird applique la convention de l’[exemple de calcul publié par fal](https://fal.ai/docs/documentation/serverless/publishing-to-marketplace#common-patterns) et arrondit `largeur × hauteur / (1024 × 1024)` à l’entier supérieur. Cette convention reste une hypothèse, notamment pour la retouche dont la fiche ne précise pas l’arrondi.

Les cinq dimensions demandées par Bird tiennent dans une unité. À prix public, 80 créations et 20 retouches d’une unité représentent 2,20 USD. L’estimateur renvoie des microdollars entiers. Les remises, crédits du compte, taxes ou différences de traitement du fournisseur demandent un rapprochement avec le relevé HF. Sans barème configuré, un autre modèle, hôte ou fournisseur laisse le tarif inconnu.

La [migration du suivi BirdCloud](../deploy/supabase/migrations/20261214182000_birdcloud_usage.sql) distingue ce coût de l’estimation commerciale. Elle simule une parité de 1 USD pour 1 EUR et un coefficient de 6, soit 0,12 crédit à la création et 0,18 crédit à la retouche par unité au tarif automatique. Ces hypothèses internes ne constituent ni un cours de change observé ni un prix facturé par fal.

## Tarifs configurables

Dans **Admin → Images**, sélectionner le modèle et renseigner séparément les coûts fournisseur HT et les tarifs de consommation de la création et de la retouche, par mégapixel. Un montant explicite a priorité sur le tarif de référence. Au changement de modèle, vérifier la nouvelle paire de valeurs. Même si les deux opérations partagent le même modèle, la présence de références distingue une retouche.

La [nouvelle borne du suivi](../deploy/supabase/migrations/20261214223000_birdcloud_image_margin.sql) accepte un prix explicite si le coût ne dépasse pas 0,178 € par crédit. Ce seuil découle du [calcul de la recharge minimale](BIRDCLOUD_AGENT.md#tarification-proposée). Pour des coûts HT de 0,02 € et 0,03 €, les minimums sont 0,112360 et 0,168540 crédit. Une saisie inférieure d’un microcrédit est refusée. Le contrôle de publication tient aussi compte de chaque offre et de la contribution des comptes gratuits.

Le mode automatique conserve le coefficient historique ×6. Le serveur lit le montant personnalisé quand il est présent. Les anciens reçus sans montant explicite conservent leur décompte d’origine, y compris après reconnexion. Aucun solde passé n’est recalculé. Un coût absent reste inconnu. Le suivi ne déclenche aucun paiement.

## Mesure privée côté serveur

Le [générateur](../birds/harness/imagegen.py) décode l’image et relève ses dimensions avant le redimensionnement local. L’[outil](../birds/harness/tools/image.py) appelle l’observateur facultatif `Caller.on_image(route, provider=…, width=…, height=…, attempts=…)` une fois par résultat validé. La référence de route porte l’identifiant d’endpoint, le type, le modèle, le fournisseur configuré, la reconnaissance du routeur HF et les unités déclarées. Aucune description, photo, donnée de compte, URL, clé ni valeur brute d’en-tête n’est transmise à l’observateur. Il reste privé à la requête. Seule la route effective différencie une création d’une retouche de photo qui peut aussi commencer en version 1.

- Plusieurs photos de référence pour une retouche et deux tentatives pour une sortie aboutie comptent chacune pour **une sortie**. Un refus, un quota épuisé, un contenu illisible ou une erreur du fournisseur ne prouvent aucune sortie. Après une coupure ambiguë, le relevé du fournisseur fait foi.
- Si l’enregistrement local échoue après validation, l’observation fournisseur reste acquise et le quota de livraison est rendu. Une erreur de l’observateur n’empêche pas la livraison.
- Pour agréger les observations, garder distincts le nombre de sorties, la somme estimée en USD et le nombre de coûts inconnus. Préserver ces compteurs lors de la reprise signée d’un tour. Le test d’image déclenché dans l’administration est extérieur au parcours de chat.

Les [tests de non-régression](../tests/test_image_costs.py) emploient des JPEG synthétiques et un fournisseur HTTP en mémoire. Aucun appel d’inférence payant, relevé de compte ou GPU de production n’a été utilisé pour cet audit.
