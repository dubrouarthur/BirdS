# Qualité de Bird · campagne du 19 décembre 2026

Les tests de régression et les essais de génération ont des dénominateurs différents. Aucun des deux ne constitue un classement officiel.

## Contrôles de régression

Depuis la racine du dépôt, sur un environnement de développement isolé, créer un rapport neuf.

```sh
.venv/bin/python -IB scripts/bird_benchmark.py --run all --json /tmp/bird-quality.json
.venv/bin/python -IB scripts/bird_benchmark.py --run docquality translate codeflow gitflow
```

Le catalogue passe de 409 à 482 scénarios. Douze nouveaux contrôles ouvrent les documents Office après écriture ou mutation. Les autres ajouts couvrent la traduction et les relances, les preuves du navigateur, les changements GitHub et 36 parcours existants ajoutés à la campagne. Chaque scénario exige la réussite de toutes ses variantes, y compris les préparations et nettoyages. Les variantes ne gonflent pas son poids. Le rapport donne les échecs par nom. Il calcule la moyenne des taux par famille uniquement si le catalogue entier a été exécuté et mesuré.

La partie navigateur se lance séparément avec `scripts/check_chat_ux.py`. Elle utilise un serveur local de démonstration. La suite GitHub simule l’API distante. La disponibilité ponctuelle du site ne suffit pas à valider une VM privée.

## Essais avec un modèle

[Documents, données et barème](../bench/documents/README.md) · [Code, données et graphique](https://github.com/dubrouarthur/Bird-Harness/blob/v0.1.2/bench/qwen.md)

Sur six demandes synthétiques de documents, trois essais par demande et par configuration, la consigne générale de relecture coûte plus cher que la référence. La mesure porte sur des fichiers natifs rouverts. Elle ne juge pas la beauté du résultat. Le contrôle final de présence d’un paquet Office dans le terminal distingue les fichiers absents des réponses textuelles. L’incitation supplémentaire à la réparation reste expérimentale. Le chemin de génération Office natif du site dispose de ses propres contrôles de contenu.

Sur neuf tâches de Terminal-Bench 2.1 rejouées trois fois, Bird a réussi 10 essais sur 27. Sur les 17 échecs, 9 se terminent juste après une modification et l’épuisement des 25 commandes. Cette association motive un prochain test de réserve pour la dernière vérification. La comparaison doit conserver les mêmes tâches, modèle, effort, outils et limites, puis s’étendre à des tâches inédites. Les résultats actuels proviennent d’un environnement adapté et n’incluent pas DeepSWE.

Le score 70/30 des documents compare uniquement les candidats mesurés dans les mêmes conditions. Une différence de prix de référence ou de chronométrage interdit de mélanger ces scores à ceux de Harness Hub. Un essai avec un fichier absent est un échec. Un essai de régression sans appel au modèle ne rapporte ni tarif ni vitesse d’inférence.
