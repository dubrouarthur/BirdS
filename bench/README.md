# Évaluation de Bird

Le [suivi des itérations](https://github.com/dubrouarthur/Bird-Harness/blob/main/bench/campaign/README.md) contient les résultats par tâche, le coût des appels, les graphiques et les limites de comparaison. Le graphique compare les mêmes 18 tâches de terminal et 8 demandes de documents, avec un et trois essais par demande respectivement. Les nouveaux cas et les diagnostics Git sont comptés séparément. Ces essais locaux ne confèrent aucun rang sur Harness Hub.

| Campagne Qwen4-35B-A3B | Code | PowerPoint | Word |
|---|---:|---:|---:|
| Références historiques | 8/18 | 8/12 | 6/12 |
| 20 | 7/18 | 7/12 | 6/12 |

La référence du code est 67378cc dans Bird-Harness. La référence Office est la série 2 standard. L’essai 20 n’a récupéré aucune des trois demandes ayant atteint deux fois la limite de génération sans sortie. La révision [21](https://github.com/dubrouarthur/Bird-Harness/tree/2aa1d6956af362ad4e7b0d86b20b6e64d6e7781b) abandonne cet appel supplémentaire. Elle utilise la reprise déjà disponible pour demander un test réduit, sans rejouer une écriture ni une commande non confirmée. Ses essais avec modèle sont en cours.

Les deux éditions partagent la boucle de travail des projets de code. Le terminal autonome prend aussi en charge une vérification facultative du chemin et du contenu d’un fichier commité. Les tests de contrôleur avec dépôt synthétique donnent 17/17 avec une contrainte explicite, 15/17 sans elle. Le terminal, les outils autorisés et l’hébergement du site diffèrent. Les résultats du terminal ne mesurent pas les performances en ligne.
