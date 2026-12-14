# Bird Runner et les sandboxes de BirdCloud

**Bird Runner exécute les commandes.** L’application peut joindre le Runner mutualisé (« Calcul ») ou celui d’une machine privée (« Atelier »). Les deux parlent le [même protocole](../birds/harness/runner.py). Un abonnement ouvre l’accès à l’Atelier pour les tâches compatibles. Lire un message ou ouvrir le panneau Session ne réserve aucune machine.

## Politique d’accès

| Compte | Exécution du code |
| --- | --- |
| Visiteur ou Free | Calcul, si l’outil est autorisé et le Runner configuré. Chaque session a son dossier. |
| Essential, Plus, Pro | Atelier par compte et projet pour les tours éligibles. |
| Max | Même fonctionnement. Avec `BIRD_ATELIER_MAX=1` et du crédit, la machine de code peut disposer de 8 Go et de quatre exécutions au premier plan. Le budget de l’agent reste inchangé. |

L’offre doit provenir du [compte vérifié côté serveur](../birds/web/cloud_pricing.py). Un libellé de modèle, un ancien lien Office ou un plan déclaré par le navigateur ne suffisent jamais pour réserver une machine. Une offre inconnue ne doit accorder aucun droit payant.

Dans **Administration → Abonnements → Modifier l’offre → Atelier de code**, Automatique applique la règle du tableau. Sur les comptes payants, Atelier partagé désactive la VM et Sandbox dédiée la rend obligatoire pour exécuter le code du projet. Les utilisateurs peuvent toujours modifier le projet en cas d’indisponibilité. Une VM privée indiquée comme indisponible ne doit jamais déclencher une copie du projet vers le partagé.

Pour chaque offre payante, le plafond de machines privées par compte peut être réglé de 1 à 10. Les valeurs par défaut sont de 2 pour Essentiel et Plus, 4 pour Premium et 6 pour Max. La capacité de la flotte reste distincte. Un mode privé obligatoire refuse le passage au service partagé. En mode automatique, un repli est possible avant le début des travaux. La session affiche l’état de l’exécution du tour et le motif connu, par exemple la limite du compte ou le manque de capacité.

Trois accès sont distincts. Le [relais du modèle](../birds/workshop/relay_gate.py) reste joignable sans les registres. Le réglage du projet autorise ou coupe les téléchargements npm et PyPI pour la tâche suivante, avec une clé de machine distincte. Les lectures web suivent les [autorisations de Bird](../tests/test_project_web.py). Elles ne donnent pas au terminal un accès général à Internet. Les vérifications Chromium restent isolées. Les [tests du relais](../tests/test_atelier_relay_gate.py) vérifient les trois versions de Runner autorisées et refusent les versions inconnues.

## Chemin d’un projet de code dans le chat

```mermaid
flowchart TD
    A["Compte, offre, solde et modèle vérifiés"] --> B{"Projet autorisé sur VM ?"}
    B -->|Non| C{"Dédiée obligatoire ou reprise privée ?"}
    B -->|Oui| D{"Profil du relais natif ?"}
    D -->|Oui| E["Atelier avec relais Qwen Code"]
    D -->|Non| F["Agent web et outils du projet"]
    E --> G["Manager.ensure par compte et projet"]
    F --> G
    G --> H{"Machine prête et isolation vérifiée ?"}
    H -->|Oui| I["Commandes, fichiers et Chromium sur VM privée"]
    H -->|Non, avant lancement| C
    C -->|Oui| K["Édition seule et état indisponible"]
    C -->|Non| J{"Runner partagé vérifié ?"}
    J -->|Oui| L["Runner partagé dans une session séparée"]
    J -->|Non| K
    I --> M["Version Git conservée et preuves du contrôle"]
    L --> M
    I -->|Réponse perdue| N["Vérifier le résultat sans rejouer la commande"]
```

1. [Le serveur](../birds/web/server.py) appelle [`atelier_turn.bind`](../birds/web/atelier_turn.py) pour un compte connecté si le déploiement ouvre l’Atelier. Le [relais Qwen Code](../birds/workshop/relay.py) utilise un profil fixe, `bird-35b-fast` ou `bird-35b`. Pour Bird35B via Hugging Face et les modèles externes éligibles, le [sélecteur de Runner](../birds/web/project_runner.py) conserve le modèle demandé et rattache les outils de la boucle classique à la VM. Les clés d’inférence restent côté serveur.
2. [`canvas_work.run_new` et `run_work`](../birds/web/canvas_work.py) tentent l’Atelier avant la boucle classique. `attempt` conserve le parcours classique en cas de contenu signalé comme non fiable, de confirmation par commande ou de Studio. `drive` contrôle le propriétaire, le temps restant, le relais et le stockage. [`manager_connect`](../birds/workshop/workspace.py) appelle [`Manager.ensure`](../birds/workshop/lifecycle.py). Le lancement exige notamment un réseau isolé, des sessions séparées, un relais compatible et un moteur vérifié.
3. **En mode automatique, le passage au partagé est possible avant le lancement** si la capacité manque ou si la préparation échoue. La boucle classique utilise les [outils du projet](../birds/web/codegit_tools.py) avec sa propre copie des fichiers. Une annulation arrête le tour. Après une tentative de lancement au résultat incertain, Bird ne rejoue aucune commande sur le partagé.

4. La reprise conserve le type de machine. Quand le dépôt doit être restauré sur une autre instance, une preuve liée au propriétaire et au projet empêche de réattribuer un instantané privé. Les identifiants de processus de l’ancienne VM ne sont pas réutilisés. Un ancien instantané privé sans cette preuve ne peut pas restaurer un dépôt disparu.
5. Les états du chat décrivent la machine vérifiée pour le tour courant. Une ligne en base ou la réponse du relais d’inférence ne prouve pas qu’une VM exécute du code. [Essais et limites](measures/fiabilite-bird-2026-12-14.md).

## Que deviennent les données ?

| | Calcul | Atelier |
| --- | --- | --- |
| Ressources | Service commun. Dossier temporaire par session, nettoyage après inactivité (30 min par défaut). | Machine réservée au couple compte-projet. Nouvelle session à chaque tour. |
| Attribution | Adresse configurée par l’opérateur. Le [service](../deploy/runner/runner.py) expose l’isolation effective via `/healthz`. | Réutilisation de la machine du projet, attribution exclusive d’une machine vierge préchauffée ou création à la demande. Les machines Max renforcées sont créées à la demande. |
| Réseau | Pas d’accès direct au réseau dans le profil isolé. | Accès aux registres npm et PyPI via une passerelle si autorisé. Les [lectures Web](../birds/envs/public_web.py) passent par Bird. La clé du modèle reste au relais. |

Sur le Runner partagé, contrôler séparément `network=isolated` et `sessions=separated`. Un dossier par session ne prouve pas l’isolation des processus. Le réglage `RUNNER_STRICT` vérifie la possibilité de couper le réseau.

Le projet Git fait foi. L’Atelier [synchronise les changements](../birds/envs/sync.py), vérifie la révision acceptée et associe les captures à cette révision. À la mise en veille, le gestionnaire détruit la machine attribuée. Une nouvelle machine repart des fichiers enregistrés. Les processus et les fichiers non récupérés peuvent disparaître. Un [reçu de reprise](../birds/web/atelier_resume.py) permet de retrouver une tâche sur sa machine d’origine si le propriétaire, la branche et la révision correspondent, même après un changement d’offre.

## Points à contrôler lors d’un changement d’offre

- **Session** — [`/api/session/state`](../birds/web/session_web.py) consulte `peek` sans allouer de machine. Le modèle du prochain tour peut changer. Vérifier la route effective dans `engine_mode` ou `atelier_fallback`.
- **Documents du chat** — [Le lanceur privé](../birds/web/office_turn.py) traite certaines créations et révisions Word ou PowerPoint. Les [scripts Office](../birds/canvas/officecode.py) utilisent le Runner de la [configuration de l’outil](../birds/engine/execute.py), qui peut différer de celui du lanceur.
- **Complément Microsoft 365** — [Cette entrée](../birds/web/ms365_api.py) vérifie séparément le droit Office et le quota. Pour Free, le parcours appelle directement le modèle autorisé avec le contexte fourni, sans machine ni outils. En mode privé, le complément et le chat utilisent une clé de projet Office par compte et une session distincte par tour.
- **Changement de formule** — tester Free → payant → Free avec le même projet. Vérifier le refus d’une nouvelle réservation après rétrogradation, la récupération du travail précédent, la saturation du parc et l’absence de double exécution après une coupure.

Tests locaux de référence — [routage](../tests/test_atelier_turn.py), [réserve de machines](../tests/test_workshop_pool.py), [Max](../tests/test_atelier_max.py), [reprise](../tests/test_atelier_resume.py), [Office](../tests/test_ms365_api.py). Ils ne certifient pas l’état de la flotte en production.
