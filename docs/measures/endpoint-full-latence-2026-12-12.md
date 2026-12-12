# Bird 35B Full · Délai de réponse du 12 décembre 2026

**Premier essai recommandé** — comparer une et deux séquences simultanées sur une réplique isolée. Avec une séquence, la deuxième requête peut attendre la fin d’une génération longue. Le délai jusqu’au premier jeton augmente nettement dans le banc de Bird, tandis que le débit global progresse peu. Les mesures de Hugging Face vont dans le même sens. La capacité à exécuter deux longues générations sur cette carte reste à démontrer.

Ce relevé utilise la configuration et les séries historiques de l’[API de gestion Hugging Face](https://api.endpoints.huggingface.cloud/openapi.json), les fichiers du modèle et le [banc précédent](inference-full-gguf-2026-12-12.md). L’endpoint était en pause, sans réplique prête. Aucune reprise, modification de configuration ou nouvelle inférence n’a été effectuée.

## Configuration observée

AWS us-east-1, une A100 de 80 Go, minimum 0 et maximum 1 réplique, mise à zéro après 15 minutes. La [pause administrative](https://huggingface.co/docs/huggingface_hub/guides/inference_endpoints#pause-or-scale-to-zero) demande une reprise explicite. Après une mise à zéro automatique, le premier appel peut payer le démarrage de la réplique. Mesurer ce cas séparément. Maintenir une réplique active pendant certaines heures engagerait un coût et laisserait inchangé le temps de calcul à chaud.

Le serveur PyTorch multimodal déclare la tâche `image-text-to-text` et l’image `vllm/vllm-openai:qwen4`. La configuration correspond au relevé précédent.

```text
-tp 1 --trust-remote-code --served-model-name bird-35b --max-model-len 65536 --max-num-seqs 1 --max-num-batched-tokens 4096 --gpu-memory-utilization 0.94 --enable-auto-tool-choice --tool-call-parser qwen4 --reasoning-parser qwen4
```

Le modèle servi est [bird-35b-v3-full à la révision 7afd703b](https://huggingface.co/adubrou/bird-35b-v3-full/blob/7afd703b980b44428595c05de4bc94b2b085f4ca/config.json). Le dépôt de l’adaptateur `bird-35b-v3` est distinct. La limite effective de **65 536 jetons** inclut texte, images et sortie. Les 160 000 du précédent serveur Q8 et les 1 048 576 positions théoriques du fichier de configuration ne décrivent pas la capacité du Full déployé. Le rapport initial indique `BIRD_MODEL_35B_CONTEXT=65536` et `BIRD_ENGINE_PROFILE=bird-35b`. Ces réglages applicatifs n’ont pas été relus lors de cet audit.

## Deux indications d’une attente en file

### 1. Banc client, réplique chaude

Le [second banc Full](hf-bird-full-repeat-2026-12-12.json) contient 36 générations de 64 jetons, trois passages par condition, graine 20261213. Chaque ligne donne les moyennes du temps au premier jeton et le débit cumulé des réponses. Le premier passage sur un texte nouveau s’effectue sur une réplique déjà prête.

| Texte | 1 client | 2 clients simultanés | Débit cumulé avec 1 puis 2 clients |
|---|---:|---:|---:|
| Nouveau, environ 191 jetons | 198 ms | 530 ms | 91,9 puis 96,3 jetons/s |
| Rejeu court | 208 ms | 533 ms | — |
| Nouveau, environ 5 862 jetons | 478 ms | 889 ms | 65,4 puis 70,3 jetons/s |
| Rejeu long | 277 ms | 550 ms | — |

Sur les textes nouveaux, le délai moyen est multiplié par 2,68 et 1,86 pour un débit cumulé en hausse de 4,7 % et 7,6 %. Le temps pour terminer tout le lot passe de 696 à 1 330 ms sur le texte court et de 979 à 1 821 ms sur le texte long. Ces petits échantillons établissent un écart, sans permettre une estimation fiable du 95e centile. Le banc ne renseigne ni le temps en file ni le nombre de jetons réutilisés.

### 2. Séries historiques de l’endpoint

Relevé de 16 h 18 à 16 h 47 UTC par intervalles de 30 secondes, sur une réplique. Parmi les 58 points de la série `inference/ttft`, 27 ont une valeur strictement positive. Les 31 points vides ou à zéro sont exclus. Les chiffres suivants sont les médianes de ces intervalles, sans pondération par nombre de requêtes. Les temps côté serveur et ceux du client du banc n’ont pas le même périmètre.

| File signalée par `inference/requests.waiting` | Intervalles | Premier jeton | Entre deux jetons | Utilisation GPU |
|---|---:|---:|---:|---:|
| Zéro | 22 | 204 ms | 8,14 ms | 17,1 % |
| Positive | 5 | 362 ms | 8,14 ms | 61,2 % |

À 16 h 24 min 30 s, le premier jeton atteint 1 323 ms, contre 8,17 ms entre jetons. L’activité GPU atteint 97,4 %, la part utilisée du cache de clés et valeurs (KV) 10,7 % et le taux de réutilisation des préfixes 95,4 %. Dans la même période, un relevé plus fin toutes les 5 secondes donne sept points consécutifs à une séquence active entre 16 h 24 min 25 s et 16 h 24 min 55 s. La file moyenne atteint 1,2 requête, le GPU 100 % et le KV 12 %. Deux réponses HTTP 499 apparaissent à 16 h 24 min 35 s. À 16 h 25, la série `response-elapsed` donne 31,53 s avec un HTTP 200. Sans corrélation par identifiant, on ne peut pas attribuer ces événements à une même demande.

Sur les 29 minutes, les compteurs toutes routes confondues totalisent 290 réponses 200, trois 404 et deux 499. Aucun 429 ni 5xx observé dans cette fenêtre. Les refus par le relais ou le chat doivent être examinés séparément. Un 499 signale une fermeture côté client ou intermédiaire.

**La durée d’une réponse longue mérite sa propre mesure.** À cadence constante de 8,14 ms entre jetons, 1 000 jetons supplémentaires coûtent environ 8,1 s. Le temps avant le premier texte visible peut inclure le raisonnement et plusieurs appels d’outils. Le scénario Office du banc précédent prenait 8,44 s pour trois générations et deux outils sur un poste de test. Il faut distinguer admission, démarrage de l’Atelier, attente du [relais](../../birds/workshop/relay.py), premier jeton du serveur, premier texte affiché et durée des outils. Le relais prévoit par défaut un créneau global et un par machine, avec 90 s d’attente maximale. Vérifier les valeurs actives avant tout essai. Trente Ateliers n’impliquent pas trente générations concurrentes.

## Capacité mémoire et choix des réglages

- L’[index des poids](https://huggingface.co/adubrou/bird-35b-v3-full/blob/7afd703b980b44428595c05de4bc94b2b085f4ca/model.safetensors.index.json) recense 1 466 tenseurs dans 33 fichiers pour 113 646 523 896 octets, soit 105,84 Gio. Le modèle `Qwen4MoeForConditionalGeneration` sélectionne 8 experts sur 256 par jeton et utilise un expert partagé. Les 128 fragments de la table des n-grammes représentent environ 38,15 Gio par extrapolation des 120 premiers fragments. Le rapport de lancement mesurait 66,27 Gio chargés sur le GPU avec cette table en mémoire hôte.
- Les ratios maximums observés sur 30 secondes sont proches de 94 % pour la mémoire GPU et 96,3 % pour la mémoire hôte. Le serveur réserve son espace d’exécution en amont. L’utilisation KV mesure la fraction occupée de son propre cache. La mémoire hôte peut englober du cache système. Vérifier les défauts de page et la mémoire réellement disponible avant d’envisager un déport supplémentaire.
- Sur 40 couches, 30 emploient l’attention linéaire et 10 l’attention complète. Une estimation dense simplifiée en BF16 donne `10 × 2 (K, V) × 2 têtes × 256 × 2 octets = 20 480 octets` par jeton, soit 1,25 Gio pour 65 536 jetons et 2,50 Gio pour deux séquences aussi longues. Ce calcul exclut l’indexeur, les états récurrents, les points de reprise du cache, l’alignement des blocs, les activations, les images et les graphes CUDA. La [mise en œuvre amont](https://github.com/vllm-project/vllm/blob/926d5b192cb02c7aa6d46535c6791408bf7fca71/vllm/models/qwen4_exp/nvidia/model.py#L312-L326) illustre la spécificité de cette architecture hybride. Le tag de l’image reste mutable. Relever son empreinte exacte et les capacités KV annoncées au démarrage avant de conclure.
- Conserver le routage des outils, les parseurs Qwen 4, la vision, la précision des poids, le contexte et les limites de sortie. La réutilisation de préfixes est déjà visible. Stabiliser l’ordre des outils et les instructions communes avant les données variables, dans le respect de l’isolation des comptes. Une baisse globale de la fenêtre ou une hausse du taux de réservation GPU ne sont pas justifiées par ce relevé.

## Essai à autoriser et retour arrière

1. Figer la révision des poids et l’empreinte de l’image. Sur une copie isolée, comparer A, configuration ci-dessus, à B, seul changement `--max-num-seqs 2`. Conserver 4 096 jetons par lot. Reproduire le [banc](../../scripts/bench_inference.py) avec les mêmes graines, alterner l’ordre A/B, distinguer démarrage, texte inédit et rejeu. Conserver le relais inchangé pendant la mesure directe.
2. Associer une rédaction longue à une question courte, puis deux contextes de 32 000 et 60 000 jetons avec sortie dans le budget. Tester une image avec montant connu, un appel d’outil et sa reprise, le scénario Word et PowerPoint avec ouverture des fichiers. Contrôler identité du modèle, dépassements de contexte, capacité KV annoncée, mémoire des graphes, recalculs et préemptions. Recueillir au moins 100 observations individuelles par scénario principal pour estimer les centiles.
3. En cas de pression mémoire, refaire la paire avec `--max-num-batched-tokens 2048`. Si le coût dominant reste la lecture d’un long texte isolé et que la mémoire le permet, comparer ensuite 8 192 à 4 096. Une entrée neuve de 5 863 jetons demande au minimum trois, deux ou un lot respectivement à 2 048, 4 096 ou 8 192. Surveiller en parallèle le délai entre jetons des réponses en cours.
4. Seuils de décision proposés pour B — baisse de 15 % ou plus du 95e centile du premier jeton en concurrence, hausse inférieure ou égale à 10 % du délai isolé et de l’intervalle entre jetons, aucune nouvelle erreur mémoire, préemption ou régression fonctionnelle. Mesurer ensuite le chat de bout en bout avant d’envisager un autre réglage des créneaux du relais.
5. Si un seuil échoue, interrompre le trafic d’essai, revenir à A avec les mêmes poids et la même image, vérifier le contexte et les outils puis remettre la copie en pause. L’endpoint de production, le registre et les profils applicatifs restent inchangés pendant ces essais.

## Essai Office supplémentaire avec le Full actif

Le Full était de nouveau actif lors de ce second relevé. Le banc a envoyé des demandes synthétiques à l’API Office locale avec un compte de test, le vrai CLI Qwen Code 0.29.9, le relais local et le modèle Hugging Face en service. Les hôtes Microsoft, le stockage et le transport vers la machine étaient simulés. Les temps incluent le démarrage du CLI sur le poste de test. Ils excluent l’admission sur Railway et l’écriture dans Excel.

La demande française de création d’un budget de courses pour quatre personnes a été saisie dans une interface anglaise. Deux essais ont donné une erreur HTTP 422. Le CLI, limité localement à 16 384 jetons, demandait un seul jeton de sortie au relais. Le serveur vLLM renvoyait bien HTTP 200, avec une fin par limite de longueur après ce seul jeton. L’appel direct sans CLI ne reproduisait pas la coupure.

Le volet utilise maintenant le contexte déclaré du modèle, dans la limite du réglage de l’Atelier. Sur le Full, cela donne 65 536 jetons et un plafond de 8 192 en sortie. Un test du vrai CLI contrôle le plafond demandé, car le double du modèle peut ignorer cette limite et masquer le défaut. La température des propositions Office est réglée à 0,1. Les budgets en euros peuvent être proposés sous forme de catégories et de nombres. Bird construit les adresses et la somme, puis valide toutes les opérations. Des essais intermédiaires ont encore rencontré une proposition invalide et un dépassement du délai du banc.

| Dernière série avec le Full | Résultat observé |
|---|---|
| Même demande de budget, cinq passages | 5 réponses en français, 5 lots de huit actions acceptés. Durées de 3,74 à 5,91 s. Médiane 4,69 s. Génération au relais de 1,38 à 1,57 s. |
| Excel, formule demandée au tour suivant | Somme de B2 à B3 en B4 sur la feuille active, HTTP 200 en 4,14 s. |
| Word, titre et tableau de deux dépenses | Contenu et actions acceptés, HTTP 200 en 3,51 s. |
| PowerPoint, diapositive sur deux dépenses | Titre et corps acceptés, HTTP 200 en 3,72 s. Le test ne mesure pas l’esthétique de la diapositive. |
| Excel, question sur le total de 42,50 € et 124 € | Le modèle a produit 166,50 € sans modification après deux appels du calculateur. Le parcours a rendu HTTP 503. Le relevé ne permet pas de trancher la cause exacte. |

Après ce dernier incident, Bird joint au modèle le total exact des montants affichés d’une seule colonne lorsque les valeurs et unités sont non ambiguës. Une nouvelle tentative réussie du même calcul lève désormais son erreur antérieure. Les erreurs non résolues bloquent toujours la livraison.

Le nouvel essai avec le Full et Qwen Code a renvoyé HTTP 200 en 3,842 s pour « Quel est le total ? » sur les deux montants. Bird a répondu « Le total de la sélection est de 166,50 EUR. » sans action d’écriture. Ce passage confirme la correction sur ce cas avec le relais local. Les deux endpoints ont ensuite été contrôlés en pause avec zéro réplique. Aucun réglage vLLM ni poids du modèle n’a changé.
