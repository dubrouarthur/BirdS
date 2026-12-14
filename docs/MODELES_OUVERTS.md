# BirdAgent — comparaison des modèles et choix pour Max

Relevé du 14 décembre 2026 dans le [catalogue public Hugging Face Inference Providers](https://router.huggingface.co/v1/models). **Aucune inférence lancée pour ce relevé.** Le catalogue signalait toutes les routes des tableaux en ligne avec appels d’outils et sorties structurées. Les modalités d’entrée sont déclarées au niveau du modèle. La prise en charge effective par le fournisseur et le client Bird reste à tester. Tous ces modèles produisent du texte. La lecture d’images peut aider à contrôler le rendu d’un document.

## Capacités et coût indicatif

Prix en dollars américains par million de jetons. Contexte et sortie maximale sont les limites publiées par la route, susceptibles de changer. La sortie doit aussi tenir dans le contexte disponible. Bird peut appliquer des plafonds plus bas.

| Route exacte | Entrée | Contexte | Sortie max. | Prix entrée | Lecture du cache | Prix sortie | 1 000 appels types |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `openai/gpt-oss-120b:deepinfra` | Texte | 131 072 | 117 964 | 0,037 | 0,0185 | 0,17 | 0,71 $ |
| `deepseek-ai/DeepSeek-V4.1-Flash-1214:cloudflare` | Texte, image | 1 048 576 | 943 718 | 0,15 | 0,003 | 0,60 | 2,70 $ |
| `Qwen/Qwen3-Coder-480B-A35B-Instruct:deepinfra` | Texte | 262 144 | 65 536 | 0,30 | 0,10 | 1,00 | 5,00 $ |
| `Qwen/Qwen3-VL-235B-A22B-Instruct:deepinfra` | Texte, image | 262 144 | 16 384 | 0,20 | 0,11 | 0,88 | 3,76 $ |

Un appel type comprend 10 000 jetons d’entrée sans cache et 2 000 jetons de sortie facturés. Pour 1 000 appels, multiplier le prix d’entrée par 10 et ajouter deux fois le prix de sortie. Cette estimation exclut les reprises, l’exécution des outils, le stockage, les éventuels frais annexes et les taxes. Vérifier les [conditions de facturation HF](https://huggingface.co/docs/inference-providers/pricing#pay-as-you-go-details) et le champ `providers[].pricing` avant tout chiffrage commercial.

## Choix par tâche et licences des poids

- **[GPT-OSS 120B](https://huggingface.co/openai/gpt-oss-120b/blob/b5c939de8f754692c1647ca79fbf85e8c1e70f8a/README.md)** · [Apache 2.0](https://huggingface.co/openai/gpt-oss-120b/blob/b5c939de8f754692c1647ca79fbf85e8c1e70f8a/LICENSE). Point de comparaison économique pour rédiger une note en français et piloter des outils. Le raisonnement est obligatoire selon le catalogue, avec trois niveaux. En auto-hébergement, vérifier la prise en charge du format Harmony.
- **[DeepSeek V4.1 Flash 1214](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214/blob/1589ebaad349c28fa53ee02584ff0b48c1728522/README.md)** · [MIT](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214/blob/1589ebaad349c28fa53ee02584ff0b48c1728522/LICENSE). Candidat pour croiser plusieurs pièces et organiser des lectures parallèles. Vérifier les citations, la fidélité aux chiffres et l’ordre des opérations qui modifient un fichier. Le catalogue indique un raisonnement désactivable.
- **[Qwen3 Coder 480B](https://huggingface.co/Qwen/Qwen3-Coder-480B-A35B-Instruct/blob/9d90cf8fca1bf7b7acca42d3fc9ae694a2194069/README.md)** · [Apache 2.0](https://huggingface.co/Qwen/Qwen3-Coder-480B-A35B-Instruct/blob/9d90cf8fca1bf7b7acca42d3fc9ae694a2194069/LICENSE). Candidat pour modifier un projet sur plusieurs tours et corriger une interaction en échec. Contrôler le décodage des appels d’outils. Il lui faut des assertions et observations textuelles pour exploiter un test navigateur.
- **[Qwen3 VL 235B](https://huggingface.co/Qwen/Qwen3-VL-235B-A22B-Instruct/blob/710c13861be6c466e66de3f484069440b8f31389/README.md)** · Apache 2.0 selon la fiche officielle. Aucun fichier `LICENSE` distinct trouvé dans cette révision. Candidat pour relire les rendus Word, PowerPoint et les captures mobile. Comparer les erreurs visuelles détectées aux défauts réellement présents et vérifier les valeurs source séparément.

Les deux routes Qwen ne déclarent pas `reasoning_effort` dans leurs paramètres acceptés lors du relevé. Ne pas leur imposer le réglage de GPT-OSS. [Mistral Large 4](https://huggingface.co/mistralai/Mistral-Large-4-1T-A52B/blob/6c0166e17ab8a3d504ff1553804abec9fb0993dc/LICENSE) reste hors de cette sélection limitée aux licences Apache 2.0 et MIT car son éditeur utilise une licence modifiée, la Mistral Ecosystem Open-Weight License. Les conditions de traitement des données par le service d’inférence doivent être examinées séparément des licences des poids.

## Offre Max — modèles MIT de plus de 1 000 milliards de paramètres

**Premier choix proposé pour Max, DeepSeek-V4-Pro-0813.** La version officielle remplace la préversion au même prix sur DeepInfra. Elle permet un réglage fin du raisonnement et sa licence couvre explicitement les poids. Les trois routes ci-dessous sont limitées au texte dans le catalogue HF. Les tarifs et la définition d’un appel type sont ceux du premier tableau.

| Route exacte | Contexte | Sortie max. | Prix entrée | Lecture du cache | Prix sortie | 1 000 appels types |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `deepseek-ai/DeepSeek-V4-Pro-0813:deepinfra` | 1 048 576 | 393 216 | 1,30 | 0,10 | 2,60 | 18,20 $ |
| `deepseek-ai/DeepSeek-V4-Pro:deepinfra` | 1 048 576 | 393 216 | 1,30 | 0,10 | 2,60 | 18,20 $ |
| `XiaomiMiMo/MiMo-V2.6-Pro-RL:deepinfra` | 1 048 576 | 943 718 | 0,387 | 0,00324 | 0,783 | 5,436 $ |

- **[DeepSeek-V4-Pro-0813](https://huggingface.co/deepseek-ai/DeepSeek-V4-Pro-0813/blob/72e1d3230f6c080a530b0a1d46f8eb4602340597/README.md)** · [MIT](https://huggingface.co/deepseek-ai/DeepSeek-V4-Pro-0813/blob/72e1d3230f6c080a530b0a1d46f8eb4602340597/LICENSE). Le [total Safetensors publié par HF](https://huggingface.co/api/models/deepseek-ai/DeepSeek-V4-Pro-0813/revision/72e1d3230f6c080a530b0a1d46f8eb4602340597?expand=safetensors) est d’environ 1 650,50 milliards de paramètres pour cette révision avec module DSpark. Le nombre actif par jeton n’est pas précisé. Le routeur indique `none`, `low`, `high`, `max`, avec `high` par défaut. Pour l’hébergement local, l’éditeur recommande `temperature=1` et `top_p=0.95` en mode agent.
- **[DeepSeek-V4-Pro](https://huggingface.co/deepseek-ai/DeepSeek-V4-Pro/blob/b5968e9190ef611bbf34a7229255be88a0e937c1/README.md)** · [MIT](https://huggingface.co/deepseek-ai/DeepSeek-V4-Pro/blob/b5968e9190ef611bbf34a7229255be88a0e937c1/LICENSE). La fiche de la préversion annonce 1 600 milliards de paramètres dont 49 milliards actifs. Le routeur indique `none`, `high`, `xhigh`, avec `high` par défaut. Adapter les valeurs avant toute bascule d’une version à l’autre. Pour les deux versions, conserver les mentions de copyright et d’autorisation dans les copies ou parties substantielles distribuées.
- **[Xiaomi MiMo-V2.6-Pro-RL](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Pro-RL/blob/c8cea722e6b03e0358b9e0ae3684b6d9c6fa01e8/README.md)** · MIT selon la fiche, sans fichier `LICENSE` distinct trouvé dans cette révision. L’éditeur annonce 1 020 milliards de paramètres, dont 42 milliards actifs. La route DeepInfra déclare `reasoning` mais aucun `reasoning_effort`. Elle mérite un essai à budget égal sur le code et les documents français. Ne pas promettre les entrées multimodales de la fiche sur cette route.

## Comparaison hors sélection MIT et Apache

Même source et mêmes unités que ci-dessus. Ces deux routes acceptent uniquement le texte et imposent le raisonnement. Pour limiter le coût, fixer explicitement le niveau et le plafond de sortie. Une relecture de captures exige une autre route compatible avec les images et autorisée par le projet.

| Route exacte | Contexte | Sortie max. | Prix entrée | Lecture du cache | Prix sortie | 1 000 appels types |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `Qwen/Qwen3.8-2.4T-A95B:fireworks-ai` | 1 000 000 | 900 000 | 2,00 | 0,25 | 6,00 | 32,00 $ |
| `zai-org/GLM-5.3:cloudflare` | 1 048 576 | 943 718 | 0,56 | 0,104 | 1,76 | 9,12 $ |

**[Qwen3.8-2.4T-A95B](https://huggingface.co/Qwen/Qwen3.8-2.4T-A95B/blob/4f885e51d6bbfee5866446d56d3f96f336c39723/README.md)** compte environ 2 400 milliards de paramètres, dont 95 milliards actifs. Le routeur indique `low`, `medium` et `xhigh`, avec `xhigh` par défaut. La version officielle Qwen3.8-Max décrite dans la fiche possède des capacités supplémentaires, notamment la vision, absentes de cette route.

- La [Qwen3.8-Max License](https://huggingface.co/Qwen/Qwen3.8-2.4T-A95B/blob/4f885e51d6bbfee5866446d56d3f96f336c39723/LICENSE) autorise l’exploitation commerciale sous conditions. Au-delà de 100 millions d’utilisateurs actifs mensuels ou de 20 millions USD de recettes mensuelles pour le produit ou service concerné, le nom du modèle doit apparaître bien en vue dans l’interface.
- Si le licencié ou une société affiliée exerce une activité de fourniture de modèles ou d’assistant IA pour le code ou la bureautique, une licence distincte est requise avant usage commercial au-delà de 50 millions USD de chiffre d’affaires cumulé du groupe sur 12 mois glissants. L’exception d’usage interne exclut la mise à disposition du modèle, de ses résultats ou de ses capacités à des tiers. Le simple relais échappe à la définition de fourniture de modèles. **Bird peut néanmoins relever de la définition distincte d’assistant IA pour le travail.**

**[GLM-5.3](https://huggingface.co/zai-org/GLM-5.3/blob/ba32f8c19c8738e2c57c71798c601d477a7bf844/README.md)** compte environ 753,33 milliards de paramètres selon le [total Safetensors publié par HF](https://huggingface.co/api/models/zai-org/GLM-5.3/revision/ba32f8c19c8738e2c57c71798c601d477a7bf844?expand=safetensors). Ce total ne renseigne pas le nombre de paramètres actifs par jeton. Les niveaux sont `low`, `high` et `max`, avec `max` par défaut.

- La [GLM-5.3 License](https://huggingface.co/zai-org/GLM-5.3/blob/ba32f8c19c8738e2c57c71798c601d477a7bf844/LICENSE) autorise l’exploitation commerciale sous conditions. Si le licencié ou une société affiliée exerce une activité de fourniture de modèles, un contrôle de sécurité de Z.AI doit être réussi avant usage commercial au-delà de 10 milliards USD de chiffre d’affaires cumulé du groupe sur 12 mois glissants. Le simple relais de requêtes et les produits finaux où le modèle est uniquement intégré à des fonctions ou cadres spécifiques sont exclus de cette définition.

Les deux licences imposent de conserver les mentions de copyright et d’autorisation dans les copies ou parties substantielles du logiciel. Vérifier séparément les contrats de service applicables à BirdCloud et les règles de redistribution pour une installation autonome. Ces seuils décrivent le texte des licences, sans présumer du statut de Bird.

## Mesures avant activation

1. Sur données fictives, vérifier chaque [route isolément](ATELIER_CLOUD.md#plusieurs-modèles-dans-hermes-agent), sans repli. Tester un outil, la réutilisation de son résultat puis une sortie structurée. Pour la vision, inclure une image dont le contenu ne figure nulle part dans le texte.
2. Donner les deux mêmes consignes françaises aux candidats. Noter les fichiers rouverts avec le [banc bureautique](../scripts/bench_office_delivery.py) et les interactions à 360 et 1 280 px avec le [banc de code](../scripts/bench_code_delivery.cjs) dans un environnement isolé. Faire relire à l’aveugle le français et la mise en page.
3. Comparer le taux de livraisons correctes, les oublis au second tour, la latence et la dépense totale par succès. Les chiffres du catalogue ne permettent pas de départager les modèles sur ces critères.
