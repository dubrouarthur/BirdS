# Contrôles de l’agent et latence du Full · 13 décembre 2026

## Ce que Bird peut vérifier après une correction

| Situation | Résultat et preuve |
| --- | --- |
| Un fichier est retouché dans l’Atelier | Le contrôle concerne la page et les fichiers liés réellement lus. Ouvrir une autre page, perdre une largeur ou recevoir une mesure incomplète laisse la vérification à faire. Une modification pendant le rendu reste en attente. [Tests des reprises](../../tests/test_preview_stop.py) |
| Un jeu quitte son menu | Un clic supplémentaire ou la barre d’espace exige un effet observable. Le menu qui disparaît ne suffit plus. Le contrôle distinct des flèches reste actif. [Mesures Playwright](../../tests/test_preview_flow.py) |
| Le contexte du chat est réduit | Le résumé préserve des corrections distinctes, le retour à un ancien montant et les noms de fichiers versionnés. Les notes envoyées avec les images restent séparées des consignes de la personne. Les limites de taille existent toujours. [Cas français et anglais](../../tests/test_compaction_updates.py) |
| Une personne corrige un graphique PowerPoint | Quand le point est identifiable, sa série et sa catégorie doivent porter la nouvelle valeur, même après un tri. [Validation du graphique](../../tests/test_deck_followup.py) et [fichiers natifs](../../tests/test_deckcode.py) |

La reprise de l’Atelier reste limitée à une intervention dans le même tour, avec du temps et des essais disponibles. Les repères temporaires sont des dossiers vides identifiés par une empreinte et un identifiant aléatoire. Ils ne contiennent ni chemin en clair ni saisie. Seule la relecture du projet sauvegardé justifie le résultat final.

### Essai de correction avec Bird 35B

Scénario fictif de l’herbier. Le premier brouillon rouge imposait une largeur de 720 px et le bouton exigeait un double clic. Une conclusion prématurée simulée déclenchait une nouvelle demande après le premier échec de Chromium. La consigne demandait un fond vert, une page adaptée au mobile et un clic simple affichant la valeur saisie.

La liaison directe de l’environnement local isolé a échoué. Le modèle Full a donc reçu séparément la requête de correction enregistrée, avec des chemins fictifs et deux captures. Pour les appels suivants, les réponses aux modifications de fichier ont été simulées sur une copie en mémoire. Les appels choisis par le modèle ont ensuite été rejoués dans Qwen Code 0.29.9 et Chromium avec stockage local de test. L’étape de conclusion et la relecture par modèle de vision étaient simulées. Ce protocole ne constitue pas un essai du chat en production.

| Demande | Appels proposés pour la correction | Résultat du rejeu local |
| --- | --- | --- |
| Français | Deux modifications, puis vérification du même parcours | Débordement à 360 px de 368 à 0 px. Aucun débordement à 1 280 px. Clic réussi. |
| Anglais | Une modification, puis vérification du même parcours | Mêmes mesures. La valeur « Chêne » apparaît après un clic. |

Les deux réponses contenaient un scénario encodé en texte JSON. La CLI l’a restauré avant l’appel à Playwright. [Le test d’intégration](../../tests/test_atelier_visual.py) rejoue cette variante et vérifie que le scénario est aussi exécuté sur la version sauvegardée. Les deux tailles concernent le rendu. Le clic est exécuté à 1 280 px.

Dans un [test tactile distinct](../../tests/e2e/atelier_game_touch.spec.js), le vrai canevas Bird reçoit une application fictive à 360 × 800 px. Le bouton gauche inerte laisse le carré au centre et le score à zéro. Le bouton droit déplace le carré et porte le score à un. Six captures inspectées en français clair et anglais sombre. Ces gestes locaux ne prouvent pas que le navigateur distant exécute déjà les parcours à 360 px.

| Ouverture | Après Gauche, score 0 | Après Droite, score 1 |
| --- | --- | --- |
| ![Jeu avant lancement](2026-12-13/agent-controles/fr-360-light-menu.png) | ![Carré au centre](2026-12-13/agent-controles/fr-360-light-inert.png) | ![Carré déplacé à droite](2026-12-13/agent-controles/fr-360-light-moved.png) |
| [Anglais sombre](2026-12-13/agent-controles/en-360-dark-menu.png) | [Bouton sans effet](2026-12-13/agent-controles/en-360-dark-inert.png) | [Déplacement et point](2026-12-13/agent-controles/en-360-dark-moved.png) |

### Vérification PowerPoint

| Version initiale | Version corrigée |
| --- | --- |
| ![Nord à 18 %, Sud à 23 %](2026-12-13/agent-controles/nord-18.jpg) | ![Nord et Sud à 23 %](2026-12-13/agent-controles/nord-23.jpg) |

Sur les fichiers de test, la cible Nord devait passer de 18 à 23 %. Une mauvaise révision à 20 % passait parce que Sud affichait déjà 23 %. Cette révision est désormais rejetée. Les fichiers corrigés rouverts contiennent Nord 23 %, Sud 23 %, Ouest 12 %, avec des notes et un classeur incorporé cohérents. Les rendus LibreOffice des diapositives 1 et 3 sont identiques au pixel près. La validation automatique vise les substitutions numériques explicites sur un graphique simple et sans ambiguïté. La validation dans Microsoft 365 reste à faire.

## Avertissement de tokenisation

L’endpoint Full actif pendant la mesure utilisait l’image `vllm/vllm-openai:qwen4`, le contexte maximal 131 072, quatre séquences, 8 192 jetons par lot, le cache de préfixes et le préremplissage par blocs. Le cache KV était en NVFP4. Aucun paramètre de service modifié. Les trois endpoints Bird ont été vérifiés en pause à l’issue du test.

Le [registre vLLM](https://github.com/vllm-project/vllm/blob/926d5b192cb02c7aa6d46535c6791408bf7fca71/vllm/tokenizers/registry.py#L287-L301) affiche l’avertissement selon l’indicateur `is_fast`. Ce code amont illustre la condition, la version précise de l’image déployée reste à confirmer. La [configuration du modèle](https://huggingface.co/adubrou/bird-35b-v3-full/blob/7afd703b980b44428595c05de4bc94b2b085f4ca/tokenizer_config.json) déclare `Qwen4Tokenizer` sans classe rapide associée. Son [implémentation](https://huggingface.co/adubrou/bird-35b-v3-full/blob/7afd703b980b44428595c05de4bc94b2b085f4ca/tokenization_qwen4.py) délègue notamment l’encodage du texte à `tiktoken`.

Mesures HTTP depuis un client réutilisant sa connexion, sur une seule instance. Texte fictif répétitif en français. Génération bornée à 12 jetons, température nulle, réflexion désactivée. Le délai jusqu’au premier contenu exclut les événements de flux vides.

| Route et taille | Durées observées, réseau compris |
| --- | --- |
| `/tokenize`, 44 jetons bruts | 410, 270 et 136 ms |
| `/tokenize`, 8 264 jetons bruts | 176, 388 et 174 ms |
| Chat, 67 jetons d’entrée | 229 puis 316 ms avant le premier contenu |
| Chat, 8 287 jetons d’entrée | 2 597 ms puis 243 ms à répétition immédiate |

Cet échantillon ne mesure ni le temps CPU pur, ni le taux de succès du cache, ni la latence habituelle. Le gain à la répétition justifie de mesurer la stabilité du début des requêtes. Conserver le mode automatique pour la [mise en forme native Qwen4](https://github.com/vllm-project/vllm/blob/926d5b192cb02c7aa6d46535c6791408bf7fca71/vllm/renderers/qwen4.py#L66-L122). Toute alternative devra préserver les identifiants de jetons, les images, les arguments typés des outils et les délimiteurs de raisonnement.

### Suite recommandée

1. Rejouer le même scénario du premier message à la réponse finale sur une instance isolée reliée au modèle. Inclure un échec persistant et vérifier que Bird l’annonce.
2. Mesurer les temps avant le premier contenu, avant le premier outil, dans le navigateur et pendant la génération avec le [banc d’inférence](../../scripts/bench_inference.py). Ajouter des préfixes identiques puis légèrement modifiés, des images et plusieurs clients.
3. Vérifier deux onglets concurrents, le dernier aperçu, le téléchargement et la reprise après interruption d’un lot de documents.
