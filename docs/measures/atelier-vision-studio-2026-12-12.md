# Bird Studio et vérification visuelle dans l’Atelier

## Créer un agent

Dans **Studio → Consignes → Vue en blocs**, écrivez la mission de l’agent, ajoutez des étapes puis choisissez **Tester**. Les deux vues éditent le même brouillon. Une personne peut reprendre le texte et réordonner les étapes au clavier ou à la souris. Les accès restent ceux du Studio.

![Vue en blocs pour un compte rendu de réunion](atelier-vision-2026-12-12/studio.png)

Les étapes guident l’agent. Leur ordre n’impose aucune exécution automatique et la vue ne gère pas encore de branchement conditionnel. Le code est propre à Bird et se charge à l’ouverture. Aucun paquet tiers n’a été ajouté. La [licence Flowise](https://github.com/FlowiseAI/Flowise/blob/68314426eaf58acf21727cdada2d8047797058e7/LICENSE.md) prévoit notamment des exceptions pour les composants d’entreprise. [Langflow](https://github.com/langflow-ai/langflow/blob/main/LICENSE) utilise la licence MIT. Ces projets ont servi de références d’interface.

## Vérifier une page

Sur une machine équipée du navigateur, Qwen Code peut demander à Playwright d’ouvrir une page statique du projet, observer le résultat, corriger les fichiers et contrôler à nouveau le rendu. Le serveur local de l’outil limite cette boucle à trois vérifications par tour. La page s’exécute hors réseau.

Le chat affiche uniquement les captures issues d’un contrôle indépendant de la version Git enregistrée. Le libellé **images vues** exige une réponse visuelle valide. En cas d’indisponibilité ou de temps insuffisant, les mesures du navigateur restent consultables. Les captures sont privées et exclues des partages publics.

[Voir les miniatures sur téléphone](atelier-vision-2026-12-12/captures.png) · [Voir le sommaire de session](atelier-vision-2026-12-12/session.png) · [Voir la fenêtre de pause](atelier-vision-2026-12-12/pause.png)

## Ce que le modèle Full a réellement vu

Chaque essai a utilisé trois captures Playwright d’une page de test, en 360 px clair, 360 px sombre et 1 280 px clair. Les temps incluent l’appel au modèle après disponibilité du service. Le démarrage de l’endpoint a pris 225,5 secondes.

| Épreuve | Résultat sur le modèle Full | Durée |
|---|---|---:|
| Lire un code aléatoire présent uniquement dans les pixels | Les cinq caractères sont exacts | 1,019 s |
| Examiner la [page témoin](atelier-vision-2026-12-12/lisible.jpg) | Aucun défaut signalé | 0,335 s |
| Examiner la [page dégradée](atelier-vision-2026-12-12/chevauchement.jpg) | Chevauchement détecté | 0,328 s |

Un essai par cas permet de vérifier le fonctionnement. Il faudra répéter les mesures sur des projets plus divers pour estimer le taux de détection. L’endpoint a été remis en pause à la fin des essais.

## Portée des tests

Le [scénario Qwen Code](../../tests/test_atelier_visual.py) utilise le CLI installé localement, un dépôt Git temporaire, Chromium et des réponses de modèle prédéfinies. Il vérifie la réception des images, la correction puis la reprise en lecture seule sur la même révision. L’essai réel du modèle ci-dessus est séparé. Le prochain contrôle doit réunir le modèle, le CLI et une machine Railway du parc.

Les [tests Studio](../../tests/e2e/studio.spec.js) utilisent le serveur en mode démo et un connecteur de test. Les parcours couvrent téléphone et ordinateur, français et anglais, clair et sombre. Les captures présentées ici utilisent des données de démonstration.

[Feuille de route et priorités](feuille-de-route-bird-2026-12-12.md#suite-de-laudit-du-studio-et-de-latelier)
