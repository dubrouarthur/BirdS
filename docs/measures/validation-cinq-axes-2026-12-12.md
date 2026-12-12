# Bird · Ce qui a été vérifié le 12 décembre 2026

[Feuille de route et critères de réussite](feuille-de-route-bird-2026-12-12.md)

## Connexions et catalogue

Une personne qui avait déjà connecté GitHub pouvait encore se voir demander un jeton. Le catalogue et le sélecteur de dépôts cherchaient chacun l’accès à leur façon. Le chat, les projets et la publication consultent désormais la même connexion. La publication garde son étape de confirmation. Une autre connexion au moment de publier invalide la préparation.

Les tests couvrent un compte, le stockage local, le refus, la déconnexion, le changement de compte et une panne de stockage. Le fournisseur d’identité est simulé. Il reste à faire un essai sur un dépôt privé autorisé et à vérifier le retrait des droits chez GitHub. Les agents personnalisés du Studio ont encore leur propre configuration.

Le [catalogue](../MCP.md) passe de 60 à 74 services. Pour les 14 ajouts, la vérification distante couvre 17 outils listés sur trois serveurs publics et la découverte OAuth de onze autres services. Aucun accès privé n’a été accordé pendant cet essai. La recherche distingue une demande de prise de rendez-vous d’une recherche de notes et privilégie Dropbox pour « search my files ».

## Cinq axes

| Axe | Résultat observé | Suite |
|---|---|---|
| Agent | La mention « Présentation prête » suivie d’une question ne suffit plus à faire valider une remise sans fichier. Les vérifications incomplètes sont signalées. Essais locaux avec Qwen Code 0.29.9 et modèle simulé. | Rejouer les demandes complexes avec le Full et mesurer le délai jusqu’au livrable vérifié. |
| Atelier | Sur un extrait de 13 événements en 24 h, 8 tours terminés (médiane 65,74 s), 3 partiels malgré un commit (88,26 s), 2 replis (capacité et relais absent). | Reproduire les erreurs de commande et d’écriture. Vérifier les états distants avant toute correction du registre. |
| Documents | Word et PowerPoint préviennent avant de perdre un changement. Les changements de conversation pendant la sauvegarde sont protégés. Dans Excel, le parcours couvre modification, graphique, export et réouverture. | Vérifier les éditions concurrentes et les coupures réseau. |
| Interface | À 920 × 620, la flèche vers le bas pouvait masquer « Ouvrir dans le Classeur ». Elle s’efface si elle recouvre une commande. La feuille de style initiale passe de 83 604 à 78 107 octets avant compression. | Tester un rapport de 20 pages et un classeur de 50 000 lignes dans une conversation longue. |
| Mobile | À 320 px, la zone tactile mesurée passe de 30 × 44 à 43 × 44 px. La connexion GitHub reste accessible en paysage à 740 × 360 px. Tests sous Chromium avec tailles d’écran simulées. | Tester le clavier réel sur iOS et Android et le zoom sur le texte d’une diapositive. |

L’échantillon Atelier ne suffit pas pour estimer un taux de réussite global ou un 95e centile. La vérification du registre a utilisé PostgreSQL local. Aucun changement de machine Railway ni de registre de production. Une ligne marquée prête ne prouve pas qu’une machine est facturée.

## Qualité des présentations

Le banc d’essai a relu une présentation de référence sur la tour Eiffel puis trois copies dégradées volontairement.

| Variante | Avant | Après |
|---|---:|---:|
| Original | 14/14 | 14/14 |
| Source déplacée sur une autre diapositive | 14/14 | 13/14 |
| Deux contenus supprimés | 14/14 | 12/14 |
| Hauteur visible changée de 330 m à 33 000 m | 14/14 | 13/14 |

Les contrôles mesurent la présence de contenu éditable, le rattachement des sources et la cohérence interne des chiffres. Ils ne valident pas la véracité des données externes. Le [banc d’essai](../../scripts/bench_office_chat.py) distingue le Full du Fast. Ces vérifications n’ont pas nécessité de relancer les GPU.

Les 30 suites de parcours du chat ont été exécutées en plusieurs lots, avec reprise des parcours concernés après correction. La suite JavaScript a validé 1 378 tests en série. Un premier essai en parallèle a mesuré 30,8 ms pour le rendu de réponses longues, au-dessus du seuil de 30 ms. Le seuil est inchangé. Le temps de rendu local ne mesure pas la vitesse d’inférence.
