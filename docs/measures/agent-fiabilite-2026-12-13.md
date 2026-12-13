# Bird vérifie les demandes en plusieurs parties

13 décembre 2026 · Agent, Atelier, chat et fichiers Office

## Publication vérifiée

Le [commit de publication](https://github.com/dubrouarthur/BirdS/commit/15653b3d17bc3633b2c57f8869c57946946e0e74) est servi sur www.askbird.io. À 17 h 11 à Paris, Vercel confirmait cette révision et le service public annonçait le panneau Session actif. Les sept fichiers du panneau, du dialogue et du chargement à la demande étaient identiques à la copie testée sous `/static/v/e2d996763328/`. Les trois endpoints GPU étaient en pause. Aucun essai avec un compte réel ou un modèle en ligne n’a été effectué pendant cette validation.

## Résultats observés

| Demande ou incident | Ce que Bird vérifie |
| --- | --- |
| Comparer deux villes et résumer | Un refus donne 0/2. Une comparaison seule peut valider 1/2. Les titres, arguments d’outils et extraits de code ne suffisent plus. Ce contrôle textuel ne juge pas la pertinence du contenu. |
| Finir un plan | Un prérequis ouvert, absent, ambigu ou cyclique empêche de comptabiliser la tâche qui en dépend. Les autres tâches restent indépendantes. Le bilan conserve des compteurs. |
| Vérifier le code | Une suite vide, une simple collecte de tests ou une erreur masquée par une autre commande ne prouvent pas la réussite. Un succès sans rapport ne supprime pas le signalement. |
| Changer la couleur, les textes et les photos | Le raccourci de retouche des photos laisse les demandes composées au parcours complet. Une correction conserve la révision du projet et les crédits. |
| Contrôler plusieurs interactions | Jusqu’à trois parcours distincts sont rejoués dans la dernière vérification de la page. Un clic qui ne change rien ne confirme pas une action demandée. |
| Ajouter des lignes dans Excel ou PowerPoint | Les contrôles portent sur le lot avant insertion. Une ligne invalide ne doit pas laisser les premières lignes ajoutées ou perdre des valeurs dans une fusion. Les opérations refusées sont signalées même lorsque d’autres ont réussi. |
| Envoyer un message en connexion lente | Une feuille de style de widget qui ne répond plus cesse de bloquer le premier envoi après 2,5 s. Le navigateur peut finir de l’appliquer plus tard. Le test retient volontairement finance.css jusqu’à la réponse du chat à 320 px. |

## Un mini-site en trois tours

La [version 2](../screenshots/agent-fiabilite-2026-12-13/fr-1440-light-v2.png) introduit la couleur orange dans le code. Seule la bordure change. La [version 3](../screenshots/agent-fiabilite-2026-12-13/fr-1440-light-v3.png) montre effectivement le bandeau orange, [aussi sur téléphone](../screenshots/agent-fiabilite-2026-12-13/en-390-dark-v3.png). Playwright lit la couleur calculée, change de version, suit les liens et contrôle l’archive. Les trois réponses du modèle sont simulées, le rendu et le téléchargement sont réels.

Pour les demandes visuelles reconnues, Bird rapproche les contrôles du contenu exact de la révision affichée, après le passage des photos et des crédits. Le navigateur isolé compare les pixels à la couleur de fond calculée. Il cherche une image décodée, visible et une légende associée si elle est demandée. Il signale les débordements horizontaux. Les tests incluent cinq pages à 360 et 1 280 px, une image absente, une légende invisible et une modification concurrente du projet.

La vérification est bornée à six pages HTML par passage et à 4 Mo de médias enregistrés. Une vue manquante, un temps insuffisant ou un changement de version laissent un contrôle à faire. La détection d’une photo ne garantit ni son sujet ni sa nouveauté. La mesure de fond vise les aplats de couleur et laisse les scènes 3D à contrôler. Les entrées de la vérification finale sont retirées du dossier temporaire à la lecture par le pilote. Si le pilote ne démarre pas, le nettoyage du runner prend le relais.

## L’accès Web du projet

Depuis **Projet de code → Environnement → Accès Web de Bird**, le propriétaire choisit le mode pour la prochaine tâche du projet. Le mode initial est **Sur demande**. Le mode automatique autorise une recherche sur des mots filtrés du dernier message et la lecture de pages HTTPS publiques. Les réglages du terminal sont distincts. Voir [le fonctionnement et les prochaines étapes](../atelier-environnement-projet.md).

[Ordinateur](../screenshots/agent-fiabilite-2026-12-13/1440-auto.png) · [Téléphone](../screenshots/agent-fiabilite-2026-12-13/360-auto.png) · [Domaines en français](../screenshots/agent-fiabilite-2026-12-13/360-hosts.png) · [Domaines en anglais](../screenshots/agent-fiabilite-2026-12-13/768-hosts.png)

## Principes adaptés

- [Gemini CLI, détection des répétitions](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/services/loopDetectionService.ts) et [suivi des tâches](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/tools/write-todos.ts). Bird rapproche les arguments, les fichiers et les résultats de deux contrôles. À résultat identique, l’outil suggère de changer de correction ou de parcours. Un vrai changement relance la mesure.
- [Qwen Code, gestion des dépendances](https://github.com/QwenLM/qwen-code/blob/main/packages/core/src/tools/todoWrite.ts). Bird lit les prérequis de la liste de tâches confirmée par la CLI et recalcule ce qui peut être considéré comme terminé.
- Les deux dépôts publient une licence Apache 2.0, [Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/main/LICENSE) et [Qwen Code](https://github.com/QwenLM/qwen-code/blob/main/LICENSE). L’implémentation est propre à Bird. La CLI réellement exécutée dans les tests est Qwen Code 0.29.9. Le fichier du [paquet sur la branche principale](https://github.com/QwenLM/qwen-code/blob/main/packages/cli/package.json) indiquait 0.29.10 lors de la consultation.

## Portée de la validation

L’ensemble des 1 472 tests JavaScript est passé. Les scénarios Playwright ciblés de Session, du contrôle de page et du changement de version sont passés en français et anglais. Le contrôle par l’outil de la CLI a distingué un fond orange sur ordinateur et noir sur mobile après relance. Un premier passage sous charge n’avait pas confirmé la couleur sur ordinateur. Le navigateur a alors signalé un contrôle incomplet. Les 193 tests ciblés sur la copie de publication sont passés. Ruff a validé le code Python.

Le banc de déclenchement passe 38 565 cas sur 38 565. Les tests d’intégration de l’Atelier lancent la CLI et Chromium en local avec des réponses de modèle scénarisées. Les outils de recherche et lecture Web, la machine distante et le compte sont simulés. Les tests de documents rouvrent les fichiers natifs en local. Il reste à réaliser le parcours avec le modèle actif, une machine distante et les applications Microsoft 365.

Les résultats des différentes suites se recouvrent. La suite ciblée a réussi 651 tests et en a ignoré quatre. Le noyau local ne permet pas de confirmer deux protections d’isolation du runner, et les vérifications facultatives avec Seaborn et Matplotlib nécessitent ces bibliothèques. Le contrôle complémentaire de 78 tests sur les interfaces navigateur et la CLI a réussi après relance isolée. Les délais sous forte charge et les exécutions interrompues restent à surveiller.
