# Bird peut-il terminer le travail sans relance ?

La [grille de huit missions](COMPARAISON-AGENTS.md) fixe le barème avant la comparaison. Les essais suivants évaluent Bird. Aucune exécution concurrente, notation à l’aveugle ou mesure comparative de coût n’a encore eu lieu.

## Ce que les outils publics nous apprennent

| Référence examinée | Pratique documentée | Essai à exiger de Bird |
| --- | --- | --- |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent/blob/d64a09f5465fc07990ae74aba088cab718726f38/agent/verification_stop.py#L169-L240) | Un contrôle optionnel, désactivé par défaut dans la révision examinée, cherche une preuve de vérification postérieure à la dernière modification. | Modifier une page déjà validée, rendre son bouton inopérant et vérifier que l’ancien succès ne suffit plus. |
| [Anthropic, présentations](https://github.com/anthropics/skills/blob/c82f95bc9d46711013adb11f692bcd915f559ce0/skills/pptx/SKILL.md#L195-L253) et [tableurs](https://github.com/anthropics/skills/blob/c82f95bc9d46711013adb11f692bcd915f559ce0/skills/xlsx/SKILL.md#L23-L57) | Vérifier le contenu, examiner le rendu, corriger et contrôler de nouveau. Recalculer les formules. | Changer une donnée source, rouvrir le classeur et contrôler la valeur recalculée, le graphique de la présentation et la lisibilité des pages. |
| [Codex, revue de code](https://github.com/openai/codex/blob/f03392deb3fbe16306b951378896e81e5c55b6e4/codex-rs/prompts/templates/review/rubric.md#L10-L27) | Prioriser les défauts introduits par une modification dont on peut démontrer l’effet. | Conserver pour chaque panne un exemple réduit, un résultat avant correction et un test rejouable. |

Ces sources décrivent des mécanismes ou des instructions publiés. Elles ne donnent pas la fréquence de réussite des produits.

## Correctifs et preuves locales

Révision [556af2b4](https://github.com/dubrouarthur/BirdS/commit/556af2b4f6c5643730da72f36a4f61fa3d4e92a6). Le contrôle local a réussi avec 1 078 tests Python, 32 ignorés, 1 614 tests JavaScript et 409 scénarios hors ligne sur 409. Ces suites se recouvrent. Les essais ci-dessous utilisent des réponses du modèle préparées, avec les outils de Bird.

- **Fichier manquant.** Une demande de note et de classeur produisait un DOCX seul, même lorsque la réponse affirmait que les deux fichiers étaient prêts. Dans la reproduction, Bird est passé de deux à quatre appels au modèle et livre le DOCX et le XLSX. La reprise porte uniquement sur les formats explicitement demandés et jamais tentés après une première livraison. Elle est bornée, respecte les confirmations et n’autorise pas de réécrire les fichiers déjà livrés. Une autre vérification avec Bird Runner local rouvre un classeur et une présentation et compare les quatre valeurs du graphique natif à celles du classeur, 42, 59, 51 et 76.
- **Années inventées.** Sur les deux scripts du [cas Studio Frêne](AUDIT-2026-12-15-0821.md), le contrôle précédent laissait passer les années. Le nouveau signale 2026 aux pages 1, 2 et 4 du premier script et 2027 aux pages 3 et 4 du second. Les corrections simulées conservent les huit valeurs. Ce contrôle vise les séries trimestrielles données explicitement sans année et ne valide pas toute chronologie historique.
- **Mini-site incomplet.** Le navigateur ne signalait aucune erreur JavaScript alors que le style et le script ne contenaient que des commentaires. Le nouveau contrôle signale les deux dépendances à compléter et refuse une réparation qui se contente de retirer le script. Après correction simulée, le clic sur « Découvrir » affiche « Chambord » sous Chromium à 360 et 1 280 px. Ce résultat porte sur cette page de test.

## Essais sur le site publié

Le domaine www.askbird.io servait la révision 556af2b4. Deux requêtes de génération sur Bird35B en mode visiteur avec données synthétiques, dans deux conversations temporaires. Le client de test a reçu un premier refus HTTP 409 avant toute génération faute d’avoir indiqué le modèle affiché. Après vérification du modèle par défaut et transmission de son identifiant comme dans le site, les deux requêtes ont été admises. Solde visiteur passé de deux à zéro. Aucun autre quota utilisé.

### Mission 1, non réussie en production

La demande et le ZIP sont ceux du protocole. Après 42,8 s, deux fichiers réels et modifiables. Leur réouverture permet de distinguer quatre résultats.

| Contrôle | Constat |
| --- | --- |
| Structure | Deux feuilles, quinze formules, trois diapositives et un graphique natif avec les deux séries demandées. |
| Chiffres | 380 de ventes, 370 d’objectif, 140 de bénéfice et 36,84 % de marge dans la présentation. Le classeur calcule bien 140 / 380, mais le format affiche 36,8 % malgré l’affirmation du chat. |
| Recalcul indépendant | Après modification de 105 en 115 dans une copie, LibreOffice donne 390 de ventes, 150 de bénéfice et +20 d’écart. |
| Interprétation | La page 2 affirme que les ventes sont sous l’objectif au T1 et au T2. Or T1 vaut 105 pour 100. Seul T2 est en dessous. Le graphique est exact, le commentaire est faux. |

Le contrôle des formats manquants n’a pas eu à intervenir. Sa reconnaissance prudente des consignes ignore les demandes contenant une négation telle que « Ne suppose aucune devise ». Il reste à mieux séparer les contraintes de présentation des annulations de livrables.

### Mission 4, validation partielle

Le premier tour a émis six fichiers dans le canevas et demandé la continuation de la tâche après 207 s. Ce client d’essai n’a pas transmis le signal de continuation. Il ne permet donc pas de conclure à un arrêt de Bird dans le site. Ni réponse terminale, ni second tour avec ajout du filtre. La prochaine mesure doit conserver la séquence automatique dans le navigateur et vérifier la reprise effective.

La dernière version intermédiaire a été ouverte sous Chromium avec une origine de test et le réseau extérieur bloqué. À 360 px au tactile et 1 280 px au clavier, saisie de quatre opérations, puis rechargement. Mars conserve +50 et avril −10. Les trois catégories de mars sont visibles. Zéro erreur JavaScript, zéro dépassement horizontal et aucune requête extérieure. Le test ne prouve pas l’exactitude des barres du graphique.

## Correctifs issus de ces deux conversations

- **Précision.** Les formats explicites de pourcentage permettent désormais zéro, une ou deux décimales. Pour les instructions simples en français et anglais, le format générique reprend la précision demandée et la conserve lors d’une révision. Les formules restent inchangées. Les formats explicites par colonne priment. Les précisions mixtes demandent encore une sélection explicite du modèle.
- **Interprétation du graphique.** Sur une présentation neuve, le contrôle lit les séries du graphique et signale une contradiction dans un commentaire explicite de comparaison trimestrielle entre ventes et objectif. Il cible les libellés simples en français et anglais. Il ne garantit pas la justesse de tous les titres, projections ou phrases complexes.

En local, les scripts des deux fichiers issus du site ont été rejoués dans Bird Runner. Le classeur conserve ses quinze formules. Un premier rendu intégré du classeur a échoué avec une erreur générique de LibreOffice. L’export PDF indépendant effectué ensuite avec LibreOffice affiche bien 36,84 %. La première tentative de livraison de la présentation signale précisément le T1. Après remplacement du commentaire fourni par le test, le contrôle accepte les trois pages sans défaut signalé. Les six valeurs natives sont identiques. La page corrigée a été revue après export PDF. Ce rejeu vérifie le mécanisme de correction, la capacité du modèle à le réussir seul reste à mesurer.

## Ordre de travail pour la comparaison

1. **Terminer et prouver.** Vérifier les fichiers réellement disponibles, après réouverture, les calculs, les interactions et le rendu de la dernière version. Conserver les échecs au premier passage même si l’agent se corrige.
2. **Reprendre sans perte.** Couper successivement navigateur, fournisseur et machine de test. Vérifier la dernière sauvegarde du compte, les changements après compactage et la non-répétition des actions. Mesurer les interventions demandées à l’utilisateur.
3. **Répercuter une correction entre fichiers.** Tester la transformation d’une nouvelle donnée en mise à jour cohérente du classeur, du graphique, du commentaire et du rapport, avec aperçu des différences et conservation des retouches manuelles.
4. **Comparer à l’aveugle.** Exécuter trois fois les huit missions par configuration et par série. Commencer à modèle identique quand il est accessible, puis comparer les produits dans leurs réglages usuels. Vérifier les résultats sur des cas inédits avant de revendiquer une avance. Publier aussi les cas perdus, les temps, le coût par succès et les notes visuelles.

## Vérification de la seconde correction

Le second contrôle local a réussi avec 1 087 tests Python, 32 ignorés, 1 614 tests JavaScript et 409 scénarios hors ligne sur 409. Les deux tests de précision ajoutés à la liste de publication pendant cette exécution ont été lancés séparément avec leurs variantes. La suite ciblée a réussi en deux groupes de 69 et 2 tests, dont les deux contrôles LibreOffice. Ces totaux se recouvrent. Les deux requêtes visiteur étant consommées, les corrections de précision et de commentaire n’ont pas été rejouées avec une nouvelle génération sur le site.
