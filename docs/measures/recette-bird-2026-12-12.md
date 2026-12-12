# Bird · Recette du 12 décembre 2026

## Ce que les essais établissent

| Parcours | En production | Essai complémentaire |
|---|---|---|
| Atelier et code | Après correction de l’authentification du relais, deux sessions ont obtenu 13 réponses HTTP 200 du modèle, dont deux fins de génération. Deux réponses 401 avaient précédé le correctif. | Avec le vrai programme Qwen Code 0.29.9 et Git en local, création, exécution, modification, reprise depuis un autre processus et lecture de documentation. Le modèle et la machine distante sont simulés dans cet essai. |
| Photos de la tour Eiffel | Deux images de Wikimedia Commons ont pu être récupérées et décodées. | Chromium, avec les réponses publiques enregistrées, vérifie les crédits, le cadrage sur téléphone et le cas où une page est écartée. Une adresse non vérifiée ne prouve aucun refus du site. |
| Excel | Sur deux tours avec le modèle, un budget passe de 260 à 270 avec une formule de somme et un graphique. | La grille est testée au-delà des 160 premières lignes, après annulation, changement de valeur répété et réponse invalide. Le fichier exporté est rouvert avec openpyxl. |
| PowerPoint | Après correction du nombre de diapositives, un essai du modèle passe de quatre à cinq diapositives, modifie le chiffre demandé et insère le budget avant le calendrier. | Les dernières améliorations graphiques ont été contrôlées en rejouant le code de génération puis en examinant les rendus LibreOffice. Les formes et graphiques restent modifiables. |
| Word | Deux générations ont révélé un total absent et une introduction modifiée. | Après correction, le code produit par le modèle a été rejoué localement. Les totaux passent de 120 000 à 130 000 euros et le texte protégé reste en place. |
| Connecteurs | Le catalogue contient 36 entrées dans 10 catégories. Les 11 services sans compte ont répondu à la découverte des outils. | Les échanges OAuth et les erreurs sont testés avec des doubles. La découverte des outils ne valide pas toutes les opérations de chaque fournisseur. |
| Academy et À propos | Les 55 leçons sont accessibles en français et en anglais, l’examen présente 30 questions et les deux pages de présentation proposent un formulaire de contact. | Les évaluations, la reprise, la vérification du certificat et les erreurs du formulaire sont testées dans Chromium. L’envoi du formulaire est simulé. |

## Scénarios de régression à conserver

- **Atelier** — `tests/test_atelier_qwen_cli.py` vérifie deux commits et un troisième tour de lecture sans nouveau commit. `tests/test_engine_execute.py` vérifie les lectures concurrentes. `tests/test_atelier_turn.py` couvre le filtrage des liens signés. La recherche doit être demandée explicitement. Les outils web de Bird traitent les requêtes. Les commandes du projet ne disposent pas d’un accès Internet général.
- **Classeur** — `tests/e2e/workbook_preview.spec.js` attend 93 en B512 pendant l’aperçu puis 10 après annulation. B511 conserve 77. Après trois échecs de chargement, la personne peut réessayer. Sur un historique incomplet, seul le téléchargement explicite de la dernière version valide est proposé. La copie laisse intact le journal local.
- **Documents et code** — `tests/e2e/doc_review.spec.js`, `tests/e2e/canvas_code_git.spec.js` et `tests/test_office_revision.py` contrôlent notamment le ciblage d’une révision, le retour arrière et l’export. La publication GitHub du scénario navigateur est simulée.
- **Recherche et apprentissage** — `tests/e2e/chat_free_pictures.spec.js`, `tests/e2e/connectors_chat.spec.js` et `tests/e2e/academy_exam.spec.js` utilisent leurs serveurs de test. Chaque script décrit son lancement.

## Points restant à vérifier

1. Refaire le trajet complet chat authentifié, VM Railway neuve, tâche, fermeture de l’onglet et contrôle du contenu des deux commits sur le service déployé. Les journaux du relais valident le transport et la génération. Ils ne donnent pas cette preuve fonctionnelle. Le script isolé `scripts/atelier_chat_smoke.py` exige une configuration serveur et un environnement de test autorisé.
2. Vérifier la reprise après interruption définitive du processus. Le reçu privé d’une tâche déjà démarrée permet de retrouver son résultat pendant quinze minutes. Il ne maintient pas un processus arrêté en vie.
3. Tester des opérations de lecture avec les comptes des fournisseurs protégés. Ne conserver ni jetons, ni contenu personnel dans la recette.
4. Réduire le temps d’ouverture des très grands classeurs. Sur la machine de test, la première lecture de 50 000 lignes a pris environ 15 à 17 secondes. Le défilement a parfois dépassé 50 ms pour une tâche du navigateur sous charge. Le serveur relit le fichier à chaque plage demandée.

Les résultats des séries ciblées se recoupent. Ils ne doivent pas être additionnés pour annoncer un total de tests distincts. Les contrôles d’isolation Linux nécessitant des espaces de noms séparés restent à exécuter sur un noyau compatible.

## Complément du 12 décembre · Photos, projets et accès aux outils

### Châteaux de la Loire

Pour reproduire le défaut, ouvrir un projet contenant un titre par château et des balises d’image dont les adresses distantes ne sont pas vérifiées. Demander « Ajoute des images libres de droits à la page. » La révision d’un projet Git pouvait passer directement à la génération de code et sauter la recherche. Le cadre isolé bloquait les adresses distantes alors que la réponse affirmait que les images étaient visibles.

- Bird peut traiter une demande simple de photos sans démarrer de machine. Les modifications combinées conservent la boucle de code. Les légendes et crédits proviennent de la recherche d’images. Un résultat manquant ne donne lieu à aucune annonce de réussite. En cas de conflit, la sauvegarde préserve la version concurrente.
- Cinq recherches réelles sur Wikimedia Commons ont fourni des vues de Blois, Chenonceau, Amboise, Chambord et Azay-le-Rideau. Les auteurs et les licences CC BY-SA 3.0 ou 4.0 sont indiqués dans l’exercice de la [leçon Atelier](https://www.askbird.io/academie/travail/atelier#ac-offline). Le guide proposé est un exemple écrit pour cette leçon.
- Avec le serveur de test et les résultats enregistrés, Chromium a vérifié la révision de quatre fiches, la fermeture, le retour au chat et le rechargement. Les octets de chaque JPEG sont identiques dans les données reçues, le canevas et les deux archives téléchargées. Le modèle de cet essai est simulé. Le passage par un compte administrateur de production reste à rejouer.
- Les tests de régression de la sauvegarde, du résultat partiel et du conflit sont dans `tests/test_project_pictures.py`. Les parcours `canvas_code`, `canvas_code_git` et `canvas_frame_images` couvrent l’aperçu au format standard HTML, l’édition, les erreurs, le retour arrière, les exports et le refus des ressources externes. Le test GitHub s’arrête à une publication simulée.

### Connecteurs et navigation

[Accès direct au catalogue](https://www.askbird.io/?connecteurs=1). Le lien ouvre le sélecteur. Il ne demande aucune autorisation chez les fournisseurs. Les 36 services ont été vérifiés en production avec Chromium, en français sur ordinateur et en anglais sur téléphone simulé. Les 35 logos sont servis par Bird. Le badge FR désigne data.gouv.fr. Les profils avec comptes, les autorisations et les reconnexions ont été testés avec des doubles. Les parcours sont dans `connector_marks`, `connectors_chat` et `chat_ux`.

### Atelier et documents

- Les journaux de production ont signalé deux fins de tâche Atelier, avec une version Git enregistrée pour chacune. Ils ne mesurent pas la qualité du rendu. Le test local de reprise utilise Qwen Code 0.29.9, une base PostgreSQL temporaire et un modèle simulé. Une réouverture dans les quinze minutes peut récupérer le résultat si la machine initiale reste disponible. Sur les 596 tests de ce groupe, 583 passent et 13 nécessitent des espaces de noms Linux indisponibles ici.
- Sur un même classeur synthétique de 50 000 lignes de données, la première fenêtre de la grille a pris 9,86 s puis 2,71 s en production. La dernière fenêtre a pris 3,87 s puis 1,98 s. Les empreintes des deux fenêtres sont identiques avant et après. Il s’agit d’un passage par version. L’analyse complète continue après la première réponse. Les classeurs complexes et les exports conservent le traitement complet.
- Dans LibreOffice, une révision Word conserve trois pages, les champs, les en-têtes et les images. Pour PowerPoint, les quatre valeurs d’un graphique en anneau sont lisibles et la révision de 340 à 381 k€ met à jour le graphique et son tableau. Le rendu dans Office pour Windows reste à vérifier.
