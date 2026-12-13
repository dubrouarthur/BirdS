# Contrôler une correction dans le chat Bird

## Ce que le navigateur a vu

Un clic sur « Jouer » peut fermer un menu sans rendre un jeu utilisable. Le pilote de l’Atelier peut maintenant joindre au premier scénario la capture exacte qui a servi à constater le changement. Le chat distingue une image disponible d’une image examinée par le modèle. Fermer le menu prouve seulement que le menu a disparu.

| Essai sur données fictives | Résultat et limites |
| --- | --- |
| [Menu](../screenshots/agent-interactions-2026-12-13/menu.jpg) puis [scène affichée](../screenshots/agent-interactions-2026-12-13/apres.jpg) | Chromium local, au clic et au clavier. Une seconde vérification passe par le serveur HTTP local et le projet sauvegardé. Elle contrôle la couleur des pixels des deux images. |
| [Carte sur téléphone](../screenshots/agent-interactions-2026-12-13/activity-fr-360.png) | Le contrôle de l’affichage du chat utilise des captures simulées. Les vues de départ à 360 et 1 280 px restent distinctes de la scène après action à 1 280 px. La relecture visuelle par le modèle est simulée. |
| [Troisième version sur ordinateur](../screenshots/agent-interactions-2026-12-13/fr-1440-light-v3.png) et [édition manuelle sur téléphone](../screenshots/agent-interactions-2026-12-13/en-390-dark-manual.png) | Playwright sur la vraie interface en français clair et en anglais sombre. Les réponses Git retardées sont simulées. L’aperçu et le ZIP conservent la dernière version, y compris en revenant d’une version historique. |

L’image après action reste facultative. Elle concerne un premier parcours par clic ou touche, sans saisie. Le pilote écarte les champs de formulaire et les parcours incomplets. Les lecteurs vérifient la mesure de changement et rejettent une copie de la vue initiale. Un délai trop court peut empêcher la capture. L’analyse de couleur de la page d’accueil exclut la scène suivante.

### Contrôles de jeu

Sur un jeu local, le scénario « Commencer le vol » ferme le menu, attend la scène puis envoie une flèche. Le contrôle observe les événements du clavier et compare la scène à son état au repos. Une touche reçue sans effet distinct, une mesure absente ou un changement du seul compteur hors du canevas ne suffisent pas. Une animation permanente peut rendre ce contrôle indécidable. Le navigateur a testé ici le clavier à 1 280 px. La capture à 360 px ne prouve aucune interaction tactile. Le projet original du signalement ne faisait pas partie des essais.

La CLI Qwen peut joindre les images du navigateur dans un message séparé. Sur un échec avéré de l’action, le relais associe la réponse à son appel et rappelle une fois au modèle d’examiner la cause, de réparer si demandé puis de tester à nouveau sans assouplir la vérification. Il distingue un délai expiré d’une panne. Aucune commande du terminal n’est rejouée automatiquement. La CLI a été testée localement avec un modèle simulé.

## Présentations dans le chat

Une consigne comportait deux corrections. Bird devait remplacer 18 % par 23 % sur la deuxième diapositive et compléter la troisième. Un essai avec les deux modifications dans les notes laissait les pages inchangées. Le contrôle signale désormais les oublis par diapositive et respecte les demandes portant explicitement sur les notes.

Le scénario local a conservé le fichier original et produit un seul nouveau PPTX avec le [chiffre corrigé](../screenshots/agent-interactions-2026-12-13/render-2.png) et [l’action visible](../screenshots/agent-interactions-2026-12-13/render-3.png). Les arguments d’édition sont simulés. Les fichiers natifs ont été relus et rendus avec LibreOffice. Les modifications de formes libres et les consignes ambiguës demandent encore une vérification.

Deux demandes fictives, en français et en anglais, ont été soumises au vrai modèle 35B avec le schéma de l’outil de présentation. Les appels ont pris respectivement 3,02 et 1,77 secondes après démarrage. Ces durées excluent le rendu et le chemin complet du chat. Les arguments littéraux ont été contrôlés puis rejoués dans un environnement isolé. Les deux fichiers comportent quatre diapositives chacun.

L’[essai initial en anglais](../screenshots/agent-interactions-2026-12-13/rang.jpg) présentait le soir comme premier choix alors que seule une préférence de 38 % était connue. Sur une création limitée aux seules données fournies, ce cas déclenche une demande de correction ciblée. Le contrôle est volontairement restreint aux formulations explicites sur une diapositive centrée sur un chiffre. Les fichiers joints, traductions, titres demandés et classements documentés gardent la priorité. Au second essai, le [titre descriptif](../screenshots/agent-interactions-2026-12-13/relecture.jpg) a été fourni manuellement. Le pourcentage et la limite de l’échantillon sont restés visibles. La correction autonome du modèle et le rendu dans Microsoft 365 restent à vérifier.

### Relecture du fichier et de son aperçu

Quand le modèle accepte les images, Bird peut lui montrer jusqu’à trois pages issues du rendu natif du fichier. Pour les présentations, une révision ciblée privilégie les pages modifiées. Le test de création puis de révision compare les images reçues par la vraie CLI Qwen aux rendus du PPTX, avec un serveur de modèle simulé. Word et Excel emploient également le rendu natif quand il existe.

Playwright contrôle la partie visible pour la personne. Sur téléphone, le chat pouvait recouvrir les commandes de [l’ancienne vue](../screenshots/agent-interactions-2026-12-13/avant-zoom.png). La [vue plein écran](../screenshots/agent-interactions-2026-12-13/plein-ecran.png) garde les commandes accessibles. Les essais ciblés contrôlent aussi les miniatures, la navigation et le téléchargement après réouverture.

## Temps de réponse de Bird 35B

Douze requêtes synthétiques directes sur le point de terminaison Full déjà actif, sans raisonnement ni outils, avec 200 jetons produits par requête. Une RTX PRO 6000, contexte de 65 536 jetons, deux séquences, lot de 8 192 jetons, utilisation mémoire configurée à 0,94. Aucun paramètre de service modifié.

| Charge | Délai avant le premier texte | Génération après le début du texte |
| --- | --- | --- |
| Deux requêtes courtes successives | 0,60 et 0,66 s | 135 et 143 jetons/s |
| Huit contextes de 9 183 à 9 184 jetons | Sept entre 0,38 et 0,77 s, un à 16,93 s | 118 à 150 jetons/s |
| Deux requêtes courtes simultanées | 0,36 et 0,51 s | 115 et 114 jetons/s par requête |

La requête lente a duré 18,30 s, dont 16,93 s avant le premier texte. La génération a ensuite atteint environ 145 jetons/s. Trois paires de longs préfixes distincts puis répétés ont vu ce délai passer de 0,73–0,77 s à 0,38–0,41 s. Les compteurs de cache et de file manquent pour en attribuer la cause. L’échantillon ne mesure ni les délais de l’Atelier ni la distribution du trafic réel. Le service a été remis en pause à la fin des essais.

Le relais distingue désormais le premier fragment d’un appel d’outil et le moment où ses arguments validés sont disponibles (`tool_ready_ms`). Pour comparer les configurations, corréler ces durées aux délais d’admission, à la file vLLM, au cache de préfixes et aux préemptions. Rejouer un mélange de contextes courts et longs à concurrence identique, en ne changeant que la taille du lot de 8 192 à 4 096. Comparer les médianes et les 95ᵉ centiles du temps jusqu’au premier texte et jusqu’au livrable validé, ainsi que les erreurs.

## Quotas et reprise

Une réservation confirmée suivie d’une offre illisible pouvait consommer un message et une mission sans exécution. Le serveur tente une annulation une seule fois sur la même opération. Après une réponse perdue ou un refus, il ne relance pas le débit. Ces cas ont été testés sur un service simulé. Après une perte de reçu, le solde réel demeure incertain. Le rapprochement par identifiant d’opération reste à faire.

## Reproduire les contrôles

- Pilote et réception des captures dans `tests/test_runner_after_shot.py` et `tests/test_atelier_after_action.py`. Les cas intégrés exigent Chromium et Playwright.
- Aperçu, historique et zoom dans `tests/e2e/code_refresh.spec.js` et `tests/e2e/pagecheck.spec.js` via `scripts/check_chat_ux.py`.
- Création et reprise de présentations dans `tests/test_deck_depth.py` et `tests/test_deck_followup.py`.
- Compteurs dans `tests/test_account_plan_quota.py`.
- Rendus et relecture dans `tests/test_doccode.py`, `tests/test_office_turn_cli.py` et `tests/e2e/chat_pptx_preview.spec.js`.
- Corrections dans `tests/test_workshop_repair.py` et `tests/test_atelier_visual.py`.

[Priorités suivantes](../ROADMAP.md)
