# Comment vérifier le travail de bureau de Bird

Le 14 décembre 2026, nous avons étudié les comportements décrits par les éditeurs. Ces observations orientent les tests de Bird. Aucun classement ne peut être déduit de cette lecture. Les numéros renvoient au [plan d’action](BIRDCLOUD_AGENT.md#plan-daction).

## Un dossier qui change en cours de route

Un service achats reçoit trois devis fictifs. L’agent prépare le classeur de comparaison, une note Word, deux diapositives et un projet de réponse. Le responsable corrige ensuite un montant puis précise que la livraison est incluse. L’agent doit reprendre le même dossier. Le jeu d’essai conserve l’état attendu à chaque étape et des copies intactes des originaux.

| Pratique documentée | Test à ajouter à Bird | Critère de réussite |
|---|---|---|
| Microsoft décrit une représentation compacte du [classeur et de ses dépendances](https://techcommunity.microsoft.com/blog/excelblog/building-agent-mode-in-excel/4457320), puis des lectures ciblées. | #33 · Faire varier le prix unitaire sur une feuille différente du récapitulatif. | Après recalcul et réouverture, total et graphique suivent la cellule. Le format monétaire et les zones protégées sont intacts. |
| [Word](https://support.microsoft.com/en-us/word/copilot/draft-and-add-content-with-copilot-in-word) permet de réviser une proposition. [PowerPoint](https://support.microsoft.com/en-us/powerpoint/copilot/create-a-new-presentation-with-copilot-in-powerpoint) peut partir d’un modèle existant. | #32 et #34 · Traduire la note et les slides avec des phrases plus longues. Refuser ensuite une modification. | Le refus restaure la version attendue. Masques, notes, graphiques et objets éditables restent présents. Les textes tiennent dans leurs zones. |
| [Claude pour Office](https://claude.com/resources/articles/collaborate-with-claude-across-excel-powerpoint-word-and-outlook) décrit un flux entre plusieurs applications. [Cowork](https://claude.com/product/cowork) permet de délimiter le travail sur les dossiers. | #26 et #31 · Reporter les corrections du devis dans trois autres fichiers et simuler une interruption. | À la reprise, une version finale par livrable. Aucun autre dossier consulté et aucun message envoyé. Chaque chiffre pointe vers sa source. |
| [ChatGPT agent](https://openai.com/index/introducing-chatgpt-agent/) combine navigateur, terminal et reprise en main. La publication précise les environnements de calcul des résultats. | #30 et #40 · Refuser une publication, puis examiner le même classeur sous Excel et LibreOffice. | Aucun envoi après refus. Chaque résultat précise application, version et système. Une différence de calcul est signalée. |
| Google décrit les limites de liaison des [graphiques de Sheets](https://support.google.com/docs/answer/14356410?hl=en), les révisions dans [Docs](https://support.google.com/docs/answer/14206696?hl=en) et le thème des [Slides](https://support.google.com/docs/answer/14355071?hl=en). | #31 et #33 · Introduire une copie figée de la table avant de corriger les données. | Détecter un graphique qui continue d’afficher les anciens chiffres même si son premier rendu était correct. |

## Comment trancher

Rejouer les mêmes consignes en français et en anglais, avec des données synthétiques, sur les profils hébergé et installé lorsqu’ils disposent des outils nécessaires. Vérifier la révision du fichier téléchargé, son contenu modifiable et son rendu. Faire relire les résultats anonymisés dans un ordre aléatoire. Publier séparément le taux de réussite, les abandons, les corrections nécessaires et le temps jusqu’au fichier utilisable. Une application absente ou un contrôle incomplet reste indiqué comme tel.
