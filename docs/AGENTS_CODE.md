# BirdAgent et les agents de code

Lecture du 14 décembre 2026 à partir de BirdS `cc099a51`. Les numéros renvoient au [plan d’action de BirdCloud et BirdAgent](BIRDCLOUD_AGENT.md#plan-daction). Les propositions ci-dessous sont des critères de vérification. La feuille de route conserve les priorités et les statuts.

## Décision proposée pour la boucle de correction

**Bloquer un effet de bord déjà exécuté, changer de méthode quand une tentative ne fait plus progresser la tâche, puis vérifier la version remise à l’utilisateur.** Une nouvelle exécution des mêmes tests peut être indispensable après une correction.

À la révision étudiée, Bird distingue les appels par révision dans [la boucle de travail](../birds/canvas/work.py). Un autre compteur, `mem["errors"][sig]`, cumule les erreurs de commande à partir des dernières lignes normalisées. Le [test des trois échecs](../tests/test_code_loops.py) attend un arrêt même si des éditions ont eu lieu entre les essais. Sur les diapositives, [le contrôle de conception](../birds/harness/tools/deckcheck.py) sait déjà produire le fichier si la proposition revient inchangée et signaler ses limites.

Le correctif `78801b79` distingue désormais les échecs par commande, répertoire et test, puis remet le compteur à zéro après un succès. Les autres propositions restent à évaluer.

Pour #04, #08, #09 et #10, distinguer trois situations dans un même projet.

| Situation observée | Décision proposée | Preuve attendue |
| --- | --- | --- |
| Après une coupure, le fournisseur rejoue un appel d’écriture déjà acquitté. | Retrouver son reçu lié au compte et à la mission. Si les arguments ont changé sous le même identifiant, suspendre l’action. | Une seule écriture et un seul débit. Si l’effet reste incertain, vérifier l’état avant toute nouvelle tentative. |
| Le même contrôle échoue deux fois sur la même cible, sans progrès. | Renvoyer le diagnostic précis et demander une autre méthode. Limiter les essais par objectif et conserver un plafond global. | Une nouvelle hypothèse testée ou un bilan partiel. Une modification sans rapport ne réinitialise pas le budget. |
| Le même test est relancé après une correction. | Vérifier les mêmes assertions sur la nouvelle révision. Comparer les résultats intermédiaires. | Passer de cinq erreurs à une est un progrès. Supprimer l’assertion en échec ne valide rien. |

## Huit références vérifiées

### Gemini CLI et OpenHands · Détecter un cycle

**Gemini CLI** construit une [empreinte du nom et des arguments](https://github.com/google-gemini/gemini-cli/blob/1ae374fd57f77d95d0860c506b7e0c235cc0e085/packages/core/src/services/loopDetectionService.ts#L174-L178). Son [détecteur d’appels](https://github.com/google-gemini/gemini-cli/blob/1ae374fd57f77d95d0860c506b7e0c235cc0e085/packages/core/src/services/loopDetectionService.ts#L313-L349) cherche cinq répétitions d’une séquence de un à cinq appels. Un [test cible l’alternance de deux lectures](https://github.com/google-gemini/gemini-cli/blob/1ae374fd57f77d95d0860c506b7e0c235cc0e085/packages/core/src/services/loopDetectionService.test.ts#L179-L203). Pour Bird, reconnaître une alternance entre recherche et lecture sans nouvelle information. Deux lectures d’un fichier qui a changé doivent rester possibles (#10, #39).

**OpenHands SDK** distingue [action et observation répétées, erreurs et monologue](https://github.com/OpenHands/software-agent-sdk/blob/0a3fbc051814450694df10970af345fa08d5544b/openhands-sdk/openhands/sdk/conversation/stuck_detector.py#L133-L179). Il [signale une série d’erreurs une fois](https://github.com/OpenHands/software-agent-sdk/blob/0a3fbc051814450694df10970af345fa08d5544b/openhands-sdk/openhands/sdk/conversation/stuck_detector.py#L357-L404) avant de déclarer le blocage à la répétition suivante. Une [reprise ouvre une nouvelle fenêtre](https://github.com/OpenHands/software-agent-sdk/blob/0a3fbc051814450694df10970af345fa08d5544b/openhands-sdk/openhands/sdk/conversation/stuck_detector.py#L56-L64). Pour Bird, conserver les échecs comme preuves et permettre à l’agent d’essayer la piste fournie par l’utilisateur sans se bloquer immédiatement (#01, #04, #10).

### Qwen Code et Aider · Savoir quand réessayer

**Qwen Code 0.29.9** est la version de repli prévue par le [script d’installation de l’Atelier](../deploy/atelier/engine/install.sh). Une [note de conception datée du 25 novembre](https://github.com/QwenLM/qwen-code/blob/ac1e0c8e26e91133d3c8bf8fa01ced7d8561c742/docs/design/2026-11-25-remove-loop-detection.md#L5-L21) explique le retrait des arrêts heuristiques. Elle [conserve les contrôles de rejeu et le plafond explicite](https://github.com/QwenLM/qwen-code/blob/ac1e0c8e26e91133d3c8bf8fa01ced7d8561c742/docs/design/2026-11-25-remove-loop-detection.md#L78-L99). Le code [normalise les arguments en préservant l’ordre des listes](https://github.com/QwenLM/qwen-code/blob/ac1e0c8e26e91133d3c8bf8fa01ced7d8561c742/packages/core/src/tools/tool-call-repeat-key.ts#L37-L51) et [revient au compteur confirmé lors d’une nouvelle tentative du flux](https://github.com/QwenLM/qwen-code/blob/ac1e0c8e26e91133d3c8bf8fa01ced7d8561c742/packages/core/src/services/turn-tool-call-cap.ts#L39-L58). Pour Bird, séparer l’identité de l’appel, le résultat de l’opération et le reçu de facturation. Une empreinte identique peut aussi correspondre à deux actions volontaires (#10, #14, #18).

**Aider** peut [exécuter la commande de tests configurée après une modification](https://github.com/Aider-AI/aider/blob/5dc9490bb35f9729ef2c95d00a19ccd30c26339c/aider/website/docs/usage/lint-test.md#L60-L73). Il [propose la correction et renvoie le diagnostic au modèle](https://github.com/Aider-AI/aider/blob/5dc9490bb35f9729ef2c95d00a19ccd30c26339c/aider/coders/base_coder.py#L1599-L1623). Pour Bird, joindre l’assertion fautive, la valeur attendue et la valeur observée. Un test de démarrage réussi laisse le parcours utilisateur à vérifier (#03, #04, #09, #36).

### Cline et Claude Code · Montrer et reprendre un changement

**Cline** documente un [dépôt Git séparé avec un coût de stockage](https://github.com/cline/cline/blob/df56020eed56a6f375e39f04746968d41d0b4df6/docs/core-workflows/checkpoints.mdx#L15-L38) et [trois choix de restauration](https://github.com/cline/cline/blob/df56020eed56a6f375e39f04746968d41d0b4df6/docs/core-workflows/checkpoints.mdx#L48-L64) pour les fichiers, la conversation ou les deux. Son SDK [prépare une transaction](https://github.com/cline/cline/blob/df56020eed56a6f375e39f04746968d41d0b4df6/sdk/packages/core/src/session/session-versioning-service.ts#L278-L305) et [tente de revenir en arrière en cas d’erreur](https://github.com/cline/cline/blob/df56020eed56a6f375e39f04746968d41d0b4df6/sdk/packages/core/src/session/session-versioning-service.ts#L347-L367). Pour Bird, afficher la révision, proposer une comparaison et restaurer dans une copie si le fichier original a changé (#01, #05, #07, #30).

**Claude Code** documente dans le [module public de comparaison](https://github.com/anthropics/claude-code/blob/2c55fe5e315d38e9e8c85c6858621949471dbddf/mods/diff/README.md#L143-L147) un rafraîchissement après une édition appliquée et après une commande même interrompue, car des fichiers peuvent avoir changé. Le [module de politique d’organisation](https://github.com/anthropics/claude-code/blob/2c55fe5e315d38e9e8c85c6858621949471dbddf/mods/sec-default/hooks/policy/stop.ts#L66-L76) repère une extension obligatoire défaillante et [intervient avant un appel d’outil](https://github.com/anthropics/claude-code/blob/2c55fe5e315d38e9e8c85c6858621949471dbddf/mods/sec-default/hooks/register.ts#L73-L96). Pour Bird, relire les fichiers après interruption avant d’annoncer un résultat et bloquer l’action protégée si le contrôle obligatoire est indisponible (#02, #05, #08, #28).

### Codex et OpenCode · Limiter une autorisation

**Codex** évalue [la politique d’approbation et le confinement](https://github.com/openai/codex/blob/982d987bbb76b2a5a66a4c9574657c63c1b9649d/codex-rs/core/src/safety.rs#L67-L124). Pour un déplacement, [la source et la destination sont contrôlées](https://github.com/openai/codex/blob/982d987bbb76b2a5a66a4c9574657c63c1b9649d/codex-rs/core/src/safety.rs#L159-L176). Des [tests couvrent les écritures hors périmètre et la lecture seule](https://github.com/openai/codex/blob/982d987bbb76b2a5a66a4c9574657c63c1b9649d/codex-rs/core/src/safety_tests.rs#L295-L368). Pour Bird, vérifier les deux emplacements lors d’un export et réévaluer les droits au moment de publier (#12, #22, #26, #30).

**OpenCode** documente une [demande par défaut après trois appels identiques](https://github.com/anomalyco/opencode/blob/4f815268a6a4203b89fe489ce5d4d9e8224e671b/services/site/src/docs/v1/content/permissions.mdx#L167-L178) et [trois réponses possibles](https://github.com/anomalyco/opencode/blob/4f815268a6a4203b89fe489ce5d4d9e8224e671b/services/site/src/docs/v1/content/permissions.mdx#L195-L203). Pour Bird, afficher l’action et sa cible, avec autorisation ponctuelle, autorisation limitée à la session pour un périmètre précis ou refus. Garder une confirmation ponctuelle pour les opérations irréversibles (#23, #27, #29, #30).

## Cas à rejouer sur Bird

| Tâches | Cas d’acceptation proposé |
| --- | --- |
| #01 à #10 | Couper la connexion pendant une modification, ouvrir une autre révision puis reprendre. Contrôler le brouillon, la position de la page, le fichier réellement remis et le résultat de chaque action. |
| #11 à #20 | Rejouer deux demandes concurrentes à la clôture du mois avec un changement de prix. Vérifier la réservation, le coût des images, les compteurs manquants, les ressources de la machine et la libération du solde après annulation. |
| #21 à #30 | Ouvrir deux projets homonymes sur deux appareils, révoquer un accès avant publication puis reprendre en local. Vérifier les destinations autorisées, les verrous et l’absence de secrets dans les fichiers partagés. |
| #31 à #36 | Corriger une dépense dans un classeur, recalculer puis répercuter la correction dans Word, PowerPoint, PDF et le brouillon d’e-mail. Rouvrir les fichiers, contrôler les objets et faire rejouer le parcours web au clavier et au tactile. |
| #37 à #40 | Rejouer une procédure anonymisée et approuvée avec les mêmes outils, limites et données. Examiner les livrables à l’aveugle et publier les échecs, les coûts complets et la latence au 95e centile. |

## Périmètre des sources

Lecture du code, des tests et des guides officiels aux révisions indiquées dans les liens. Aucun agent tiers exécuté et aucun code tiers intégré. Les modules publics de Claude Code ne décrivent qu’une partie du produit. Le guide OpenCode décrit le comportement prévu. Le SDK OpenHands a son propre dépôt. Le script de Bird peut charger une autre compilation de Qwen Code. Ces sources ne permettent pas de conclure à une supériorité sur les tâches de bureau.

Étoiles relevées le **14 décembre 2026 à 16 h 15 UTC** via le champ GitHub `stargazers_count`. Les liens API renvoient des valeurs évolutives. Cet indicateur mesure uniquement l’intérêt pour le dépôt.

| Dépôt GitHub | Étoiles |
| --- | ---: |
| [Aider-AI/aider](https://api.github.com/repos/Aider-AI/aider) | 50 470 |
| [anthropics/claude-code](https://api.github.com/repos/anthropics/claude-code) | 159 263 |
| [anomalyco/opencode](https://api.github.com/repos/anomalyco/opencode) | 233 019 |
| [cline/cline](https://api.github.com/repos/cline/cline) | 72 247 |
| [google-gemini/gemini-cli](https://api.github.com/repos/google-gemini/gemini-cli) | 109 964 |
| [openai/codex](https://api.github.com/repos/openai/codex) | 138 456 |
| [OpenHands/software-agent-sdk](https://api.github.com/repos/OpenHands/software-agent-sdk) | 1 509 |
| [QwenLM/qwen-code](https://api.github.com/repos/QwenLM/qwen-code) | 31 376 |
