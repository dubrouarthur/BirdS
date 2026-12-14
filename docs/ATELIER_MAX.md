# Atelier privé du forfait Max

Le forfait Max à 100 € par mois peut donner accès à un Atelier plus puissant pour les projets de code dans le chat. Ce profil est **désactivé par défaut**. Le catalogue et le serveur de facturation gèrent le prix et les crédits. Le moteur de l’Atelier ne fixe aucun tarif.

## Conditions d’accès

L’opérateur doit activer `BIRD_ATELIER_MAX=1` sur le serveur. Les contrôles existants restent obligatoires, notamment la connexion au compte, le déploiement autorisé de l’Atelier, le modèle pris en charge par le relais et la propriété du projet. Les clients Office et les routes sans Atelier privé conservent leurs ressources habituelles.

Au lancement de la tâche et à chaque nouvelle requête du panneau Session, Bird consulte `request.app.state.cloud_offer(request)` avec la requête HTTP authentifiée. L’offre vérifiée par le serveur doit désigner le même compte, porter l’identifiant exact `max` et comporter un solde `remaining_micros` entier strictement positif. Une erreur de lecture, un solde nul ou une autre offre n’accorde aucune capacité supplémentaire. Les contrôles de facturation du chat peuvent également refuser la requête. Le contenu du message, le nom du projet, le niveau déclaré par le navigateur et les en-têtes ne déterminent jamais cette attribution.

## Plafonds

| Ressource par machine | Standard par défaut | Max |
| --- | --- | --- |
| Mémoire demandée au fournisseur | 4 Go | 8 Go |
| Requêtes simultanées du moteur | 2 | 4 |
| Commandes de premier plan simultanées par session | 2 | 4 |
| Mémoire par processus | 1 536 Mo | 1 536 Mo |
| Processeurs virtuels | 2 | 2 |
| Durée maximale d’une tâche de fond | 7 200 s | 1 800 s |

Les quatre places sont partagées avec les autres opérations du moteur. Le parallélisme effectif dépend de la charge et des dépendances entre actions. Les tâches de fond conservent leur limite distincte. La capacité du modèle, les accès réseau, les permissions et les plafonds de fichiers ne changent pas.

Pour Max, Bird borne un tour à 60 générations, 120 appels d’outils et 1 800 secondes. Un plafond inférieur configuré par l’opérateur ou imposé par le temps restant prévaut. La vérification du solde donne une condition d’accès. Les coûts réels de la machine restent à mesurer séparément des jetons facturés.

## Isolation et reprise

Bird démarre ces machines à la demande. Les profils utilisent des identifiants de machine distincts et partagent les plafonds de compte et de flotte. Une machine Max ne rejoint jamais la réserve chaude standard. Un changement de forfait laisse les tâches déjà lancées se terminer. La machine précédente compte toujours dans les plafonds jusqu’à son arrêt. Les fichiers enregistrés et leurs révisions restent dans le même dépôt Git. Les processus en cours et les fichiers temporaires restent sur leur machine d’origine.

Pour désactiver le profil, retirer `BIRD_ATELIER_MAX` ou lui donner la valeur `0`. La reprise peut encore récupérer le résultat d’une tâche précise à partir de son reçu scellé, après contrôle du compte, du projet, de la branche, de la révision et de l’identité de la machine. Cette consultation ne démarre aucune machine et ne renouvelle aucune tâche.

## Vérification hors ligne

Exécuter `.venv/bin/python -I -m pytest -q tests/test_atelier_max.py` pour vérifier les droits, la demande de ressources, les plafonds et la reprise avec des comptes fictifs, un stockage en mémoire et un fournisseur simulé. La charge réelle, les coûts du fournisseur et le débit à quatre commandes restent à mesurer sur un déploiement de test autorisé.
