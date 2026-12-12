# Qui termine un travail dans Bird ?

## Constat du 12 décembre 2026

Le chat déléguait le code au CLI de l’Atelier pour les administrateurs. Les essais MCP de création Word et PowerPoint passaient en isolation, mais le chat ne lançait pas ce parcours. L’application envoyait aussi un bloc-notes vide pour toute conversation ordinaire. Le traiter comme un document à consulter excluait le parcours le plus courant.

Le CLI de l’image reste Qwen Code 0.29.9. Le modèle d’inférence est Bird 35B Fast. La comparaison porte sur [Qwen Code v1.0.0-preview.2](https://github.com/QwenLM/qwen-code/tree/2949d6b9fe1f3e122b16dcdc14639a7afe2cf4df), en particulier `model-settled.ts`, `query-hook-continuation.ts`, `goalLoopHook.ts` et `chatCompletionsStreamRespFactory.ts`. Dans cette préversion, le contrôle d’un objectif actif via `update_goal` est propre au mode Goal. Bird ne simule pas cet outil dans le CLI déployé.

## Contrat

* Le CLI choisit les actions, leurs corrections et le moment de sa réponse finale. Un fichier enregistré, un plan coché, un message de sous-agent ou la fermeture du flux HTTP ne termine pas le travail.
* Le relais vérifie le motif de fin du modèle. Bird contrôle la réponse principale, la session, la sortie du lanceur et du processus. Les limites de temps, un arrêt demandé, une perte du flux ou un résultat manquant ne sont jamais promus en succès.
* Une exécution lancée, même de statut incertain, ne repart pas dans un autre moteur. Le repli avant démarrage reste possible, par exemple si la machine manque ou si l’envoi de la configuration a échoué.
* Le chat restitue les fichiers natifs vérifiés de la session et leurs aperçus. Les illustrations publiques passent par les outils de Bird avec la licence et le crédit. Le CLI documentaire n’a ni shell, ni accès direct au Web, ni accès au dépôt du compte.
* La file attend si une sauvegarde reste incertaine, si le tour a été interrompu ou si le modèle attend une précision. Une question reste une question dans l’historique.

## Accès et limites

Pour les comptes connectés, y compris gratuits, régler `BIRD_ATELIER=1` et `BIRD_ENGINE_MODES=atelier,work-docs`. La variante `atelier,work-docs:owner` réserve uniquement les documents aux administrateurs. Retirer `work-docs` désactive ce parcours sans toucher au code. Le retour au périmètre antérieur utilise `BIRD_ATELIER=owner` et `BIRD_ENGINE_MODES=atelier:owner`. Une modification de configuration Vercel demande un nouveau déploiement.

Le code concerne les projets appartenant au compte. Pour Word et PowerPoint, le parcours traite une création explicite sur un premier message autonome, y compris les deux formats ensemble et plusieurs corrections au sein du tour. Les modifications d’un fichier déjà joint, Excel, Studio, les demandes avec connecteurs et les confirmations explicites conservent leurs parcours spécialisés. Le plafond initial de deux machines pour le service est relevé à trente dans le [lot capacité](feuille-de-route-bird-2026-12-12.md#capacité-et-attente). Le plafond par compte reste de deux.

## Contrôles

* Avec `BIRD_TEST_QWEN_CLI` pointant sur `cli-entry.js` de la version 0.29.9, lancer `python -m pytest -q tests/test_atelier_qwen_cli.py tests/test_office_turn_cli.py tests/test_atelier_plan.py tests/test_qwen_terminal.py tests/test_office_backend.py tests/test_office_turn.py`. Le modèle, l’identité et le transport de la VM sont simulés. Le CLI, le relais, MCP, les bibliothèques Office et le Runner documentaire fonctionnent réellement.
* Le scénario mixte crée un PowerPoint avec graphique, rejette une révision qui cite une image absente, répare le script, puis crée une note Word avec tableau. Avec LibreOffice, les deux versions de la présentation et la note ont chacune leur aperçu. Un autre scénario demande un calcul après la rédaction et vérifie que le CLI reçoit le résultat avant de conclure.
* La suite documentaire isolée avec LibreOffice a réussi 1 275 tests. Le lot Atelier avec PostgreSQL local, Chromium et le CLI a réussi 733 tests. 13 cas ont été ignorés faute d’isolation Linux disponible sur l’hôte. Les lots se recoupent avec les contrôles ciblés. Ces chiffres ne mesurent pas la qualité du modèle distant.
* Les contrôles navigateur portent sur la file, la persistance d’une question et la reprise de projet. Le compte gratuit et les flux de chat sont simulés. Pour la production, vérifier séparément la disponibilité du modèle dans `/api/health`. Le champ `upstream` du relais confirme seulement sa configuration.

## Essais ponctuels sur Bird 35B Fast

L’endpoint Hugging Face a été réactivé le temps des mesures puis remis en pause, état confirmé par l’API avec zéro réplique prête. Il a fallu **269 secondes** entre la reprise et la première disponibilité de l’API du modèle. La première lecture du contexte a ensuite représenté **61,4 secondes** sur les 69,6 secondes de la première demande. Ces chiffres proviennent d’une reprise après une pause explicite et ne constituent pas une estimation du temps moyen du service.

Le banc utilise le CLI 0.29.9, les vraies réponses du modèle, un relais local et un compte gratuit simulé. Le matériel de test remplace la VM distante et limite les actions aux outils nécessaires. Le test documentaire reçoit le flux SSE, limite les scripts à des appels simples avec arguments littéraux et n’autorise ni réseau direct ni images. Le test de fichiers contrôle chaque action avant de la transmettre au CLI. Il ne valide pas une VM Railway en production.

| Essai | Observation |
|---|---|
| Créer un fichier puis modifier sa couleur au tour suivant | Écriture, réponse finale, lecture, modification, seconde réponse finale. Cinq générations. Le contenu exact et les deux fins du CLI sont vérifiés. |
| Préparer un PowerPoint et une note Word pour un comité à partir de trois mois de commandes | Les deux formats arrivent en trois générations. 69,6 s au premier passage, 8,3 s sur la répétition à chaud. La recommandation du deuxième passage restait trop vague. |
| Même demande après révision des consignes | 12,9 s, trois générations, aucun appel en erreur. Quatre diapositives avec un graphique natif de 250, 380 et 405 commandes. Le tableau Word reprend les trois valeurs. La note identifie les écarts de 130 et 25. Contrôle du rendu avec LibreOffice. |
| Calcul de 18 % de 2 400 000 sur le chat public temporaire | Résultat exact de 432 000 reçu en 14,9 s. Cet essai public ne passe pas par une session connectée. |

Une itération intermédiaire a aussi abouti après trois erreurs, dont un refus propre au banc. La présentation finale reprenait encore le titre de couverture sur la deuxième diapositive. Après les mesures, le retour des outils a été modifié pour signaler au CLI les titres identiques et certaines conclusions circulaires, en lui laissant la décision de réviser. Cette dernière modification a été testée avec un modèle simulé.
