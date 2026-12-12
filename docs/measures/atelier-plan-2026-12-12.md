# Reprise d’un plan dans l’Atelier

Le 12 décembre 2026, le paquet npm officiel `@qwen-code/qwen-code` publiait la version
`0.29.10` sous le nom `latest`. L’Atelier garde son CLI `0.29.9` et le modèle Bird.
Deux idées viennent de la préversion 1.0 de Qwen Code, la
[vérification de chaque exigence](https://github.com/QwenLM/qwen-code/blob/v1.0.0-preview/packages/core/src/goal/template-renderer.ts)
et la [restauration du travail en cours](https://github.com/QwenLM/qwen-code/blob/v1.0.0-preview/packages/core/src/compression-v2/post-compact-finalize.ts).

## Constat sur le CLI de l’Atelier

Le modèle recevait la consigne de tenir un plan sans pouvoir appeler `todo_write`.
Le test regarde la liste réelle des outils reçue par le relais avec la recherche d’outils désactivée.

| Configuration du tour | Résultat observé |
|---|---|
| Initiale | Le relais reçoit dix outils, dont aucun pour le plan. |
| `tools.todoWrite.enabled` activé seul | Le CLI enregistre le nouvel outil mais le garde en réserve. Le modèle ne le voit toujours pas. |
| Option activée et `todo_write` dans `tools.eager` | Le modèle peut appeler l’outil et mettre à jour le plan. |

## Vérification reproductible

Avec Node, OpenSSL et le paquet `0.29.9` déjà installé, définir `BIRD_TEST_QWEN_CLI` sur le chemin absolu de
`cli-entry.js` puis lancer `python -m pytest -q tests/test_atelier_plan.py`.
Le lanceur, le CLI, le relais et les opérations Git sont réels. Le serveur du modèle renvoie des appels
prédéfinis et les services distants de stockage et de calcul sont simulés localement.

1. Bird écrit un script puis indique une étape cochée sur deux. Le modèle répond « Terminé. ».
   L’Atelier écarte cette conclusion, enregistre la version et propose « Reprendre le plan ».
2. Une autre instance retrouve la même version Git, le compteur et la suggestion de reprise.
3. Le tour suivant relit le fichier dans un nouvel espace, exécute le script et clôt les deux étapes.
   Le projet compte toujours un seul commit.

La progression est déclarée par le modèle. Elle ne prouve pas qu’un test a réussi.
Une erreur de commande ou de sauvegarde conserve son propre diagnostic. Le reçu privé ne retient du plan
que deux nombres aux renouvellements du bail et avant la sauvegarde. Aucun libellé, identifiant de tâche ou
contenu de commande n’y est ajouté. Après une interruption, Bird reconstitue le travail restant à partir des
échanges récents et des fichiers. La reprise demande une action de l’utilisateur.
