# Évaluation de Bird

Le [suivi des itérations](https://github.com/dubrouarthur/Bird-Harness/blob/main/bench/campaign/README.md) sépare les résultats de chaque candidat, les diagnostics Git et la version distribuée. Les tests locaux ne donnent aucun rang officiel.

| Mesure locale | Référence | Essai 20 | Essai 21 | Essai 22 |
|---|---:|---:|---:|---:|
| PowerPoint natif | 8/12 | 7/12 | 5/12 | 8/12 |
| Word natif | 6/12 | 6/12 | 7/12 | 6/12 |
| Export PDF avec contrôles élémentaires | 24/24 | 24/24 | 22/24 | 24/24 |

La série Office reprend les mêmes huit demandes et trois essais chacune. Le contrôle automatique de structure et la conversion PDF sont distincts de la qualité graphique. Le barème historique est conservé pendant sa réévaluation. La comparaison principale du code porte sur 18 tâches de terminal, un essai par tâche. Les cas avec vérificateur interrompu restent identifiés dans le suivi.

## Changements retenus séparément

* Le planificateur tient compte du délai déclaré par le terminal pour une commande sans délai explicite. Le terminal réserve 70 secondes au lieu de 310, marge comprise. Les exécuteurs sans durée déclarée gardent leur réservation. Quatre reproductions à horloge contrôlée passent désormais, contre aucune auparavant.
* Dans le terminal, une application appelante peut fournir un contrat de livraison Git. La vérification compare les fichiers réellement commités, sans toucher à la branche ni à l’index. Sur 17 scénarios, 17 décisions correctes avec contrat fourni et 15 sans contrat. Le texte libre ne crée pas de contrat.
* Dans le chat, une actualisation sans changement d’état garde le focus sur le bouton de reprise. Le sélecteur de modèle et la récupération après coupure sont contrôlés par des tests de navigateur avec services simulés.

Les changements expérimentaux de consignes, de répétition et de génération longue ne font pas partie de cette sélection. L’édition autonome et le site partagent la boucle de travail des projets de code. Leurs outils et leurs conditions d’exécution diffèrent.
