# Corriger une page avant de terminer le tour

## Défaut reproduit et résultat

Dans l’Atelier, l’agent pouvait annoncer la fin de son travail alors que le bouton testé ne répondait pas au clic. Une fois la session terminée, le contrôle du projet enregistré arrivait trop tard pour la correction.

Le [test d’intégration](../../tests/test_atelier_visual.py) exerce le vrai client Qwen Code, Chromium et le stockage local du projet. Les réponses du modèle sont programmées. Le bouton du brouillon exige un double clic et la page est trop large. Le modèle tente de conclure au premier échec. Bird lui rend la main dans le même tour, il corrige le clic et la largeur, puis rejoue le contrôle. Le test retrouve une seule version, vérifiée après enregistrement, et aucune réponse intermédiaire dans la réponse finale. Le scénario a échoué avant la correction et passe après.

Cette expérience établit que la reprise est possible. Il reste à mesurer à quelle fréquence Bird 35B choisit la bonne correction sur des projets réels.

## Quand Bird reprend la main

- Dans une session Atelier avec navigateur, après une écriture locale prise en charge, Bird signale un contrôle en échec ou une modification web sans aperçu ultérieur. Il demande de rester dans la demande initiale et de respecter les consignes de test.
- Une seule reprise automatique est possible. Les limites du tour, les autorisations et le plafond des contrôles restent inchangés. La reprise requiert plus de 60 secondes de budget restant et aucun travail de fond en cours. Aucun script du projet ne sert de commande de reprise.
- Pour solder un échec d’interaction, il faut un nouveau contenu, la même page, le même parcours et le même résultat attendu. Le chargement de l’accueil seul ne suffit pas. Un délai dépassé ou une dépendance absente laisse le résultat incertain.
- La preuve finale porte toujours sur la version enregistrée. Les [tests de garde](../../tests/test_preview_stop.py) couvrent entre autres le temps disponible, les tentatives multiples et les parcours différents.

Le [rapport de l’Atelier](../../scripts/atelier_report.py) distingue les défauts du brouillon encore ouverts, les contrôles rejoués avec succès et les cas ensuite publiés avec contrôle complet. Cette mesure peut aussi inclure une correction spontanée. Les compteurs ne conservent ni contenu de la page, ni nom de projet, ni commande. Les mesures de file d’attente, de début de réponse et de préparation des outils aideront à localiser les attentes avant de changer vLLM.

## Ce que la comparaison avec Qwen Code et Gemini CLI a changé

1. [Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/2ecf9dce45c43d3277b417a482ec70965cc66203/packages/core/src/scheduler/scheduler.ts#L514-L567) sépare les appels actifs, les opérations terminées et la file d’attente. Seules les opérations compatibles sont groupées. Bird laissait une deuxième voie d’écriture ouverte après une décision définitive du moteur de classeur. Désormais, le serveur répond directement à un refus définitif ou à une demande de confirmation, avant tout appel à un autre éditeur. Une erreur de plan réparable reste traitable par l’agent.
2. [Qwen Code 1](https://github.com/QwenLM/qwen-code/blob/2949d6b9fe1f3e122b16dcdc14639a7afe2cf4df/packages/core/src/core/query-recovery.ts#L24-L95) distingue les motifs de reprise et borne les tentatives. Bird sépare un contrôle oublié d’un défaut effectivement mesuré. Le [contrôle avant exécution](https://github.com/QwenLM/qwen-code/blob/2949d6b9fe1f3e122b16dcdc14639a7afe2cf4df/packages/core/src/hooks/preToolUseEvaluation.ts#L60-L114) refuse les commandes, les tâches de fond et les autres services pendant la reprise. Il ne donne aucune autorisation. Le cloisonnement de l’Atelier et les contrôles du serveur restent nécessaires si le client ne lance pas ce contrôle.
3. Le scénario de correction a été rejoué avec Qwen Code 0.29.9, la version installée. Une commande de test locale, autorisée auparavant, est refusée pendant la reprise. L’édition et le contrôle de la page aboutissent ensuite. Les sources de la version 1 servent de référence de conception.

## Un classeur par résultat

Le parcours « oui ajoute la vari en % » cumulait deux défauts reproductibles. Après un refus d’historique, un second outil pouvait créer un autre fichier. La livraison de ce fichier pouvait ensuite ouvrir une copie partielle dans l’ancien canevas Tableau. Le [test du serveur](../../tests/test_office_backend.py) vérifie que le refus ne relance aucun outil. Le [test Playwright](../../tests/e2e/workbook_single.spec.js) rejoue un ancien flux simulé en français et anglais. Une seule carte Excel reste visible. Une vraie modification de cellule est transmise au tour suivant après rechargement. Les brouillons et les tableaux modifiés sont conservés.

Une copie strictement identique du dernier fichier, renvoyée simultanément comme pièce jointe et comme livrable précédent, pouvait produire un faux refus. Le [test de reprise](../../tests/test_excel_history_recovery.py) vérifie la formule de variation, les deux onglets, le tableau et les formules existantes après modification. Un autre test refuse une écriture ambiguë dans un CSV lorsque l’agent ciblait Excel. Les fichiers divergents restent protégés. Sans la requête privée d’origine, on ne peut pas attribuer avec certitude le premier refus de la capture à ce doublon.

### Essai avec Bird 35B

Le serveur Full déjà actif a traité six demandes synthétiques depuis le moteur de chat local. Aucune conversation privée, aucun fichier client. Deux années fictives, deux territoires, une feuille de synthèse avec deux formules et un tableau Excel. Historique de chat simulé, lecture et modification du fichier réelles. Deux demandes par étape, en français et anglais.

| Étape | Observation |
| --- | --- |
| Premier essai | En français, la formule divisait une cellule vide par le chiffre de départ. En anglais, elle écrasait une série et se référait à elle-même. La réouverture technique avait réussi. |
| Consigne générique | Le modèle conservait les données mais décalait la période ou comparait les deux territoires. |
| Repères issus du fichier | La carte du fichier indique les coordonnées disponibles et le sens des années pour une grille annuelle simple et ordonnée. Les deux sorties ont donné un seul fichier v2, les deux séries intactes, deux formules de variation et les résultats enregistrés de 11 % et 20 %. Les onglets, le tableau et les deux formules de synthèse sont conservés. Le serveur Full a été remis en pause. |

Après l’essai, un [contrôle local supplémentaire](../../tests/test_excel_revision.py) examine les nouvelles divisions simples au format pourcentage après application de toutes les opérations. Une référence directe à soi-même ou une cellule source vide renvoie le lot à l’agent avant livraison. L’agent peut confirmer une cellule volontairement vide. Les formules conditionnelles et les zéros ne déclenchent pas ce contrôle. Il ne valide pas toute la logique métier des classeurs. La production et Microsoft Excel ne sont pas intervenus dans cette campagne.

## Vérifications complémentaires en environnement isolé

| Parcours | Résultat et limites |
| --- | --- |
| Mini-site | Sur téléphone, le menu pouvait disparaître. Les pages du kit chargent la feuille partagée avant le style personnalisé. Ouverture tactile de la fiche, lecture des matières puis retour à l’accueil en français clair et anglais sombre. Les anciens sites ne sont pas réécrits en masse. |
| Documents | Conservation des modifications lors des reprises de présentation et séparation des PDF de documents homonymes. Cinq essais de génération et conversion avec LibreOffice. Contrôle du style des formes PowerPoint dans un hôte Office simulé. |
| Sauvegarde et images | Conservation du brouillon si la conversation change pendant la sauvegarde. Reprise après interruption simulée du chat et retouche après rechargement. Si l’image d’une série manque, pas de substitution silencieuse par une autre série. |
| Académie | Retour direct aux réponses manquantes et validation depuis la dernière question complétée. [Capture à 360 px](../screenshots/boucle-2026-12-13/fr-gap-0.png). |
| Abonnements et connecteurs | Préservation des droits non modifiés lors d’une mise à jour partielle et prise en compte des révocations concurrentes. Comptes et services simulés. |

### Navigation tactile dans le canevas

[Menu manquant](../screenshots/boucle-2026-12-13/broken-360-light-hidden.png) · [Menu accessible](../screenshots/boucle-2026-12-13/fr-360-light-nav.png) · [Fiche ouverte en français](../screenshots/boucle-2026-12-13/fr-360-light-detail.png) · [Fiche en anglais sombre](../screenshots/boucle-2026-12-13/en-390-dark-detail.png)

### Suivi

Le [catalogue de régression](bird-benchmark.md) couvre 100 scénarios hors ligne, tous réussis sur cette passe, soit 230 variantes. Les [résultats détaillés](bird-benchmark-2026-12-13.json) donnent les tests rejouables. Il reste à tester le modèle en service, les clients Microsoft 365 et les commandes de jeu au-delà du premier écran sur des sessions réelles.
