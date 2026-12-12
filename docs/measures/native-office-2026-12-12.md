# Production Office par code dans Bird

## Constat

Sur mobile, l’en-tête « Présentation · 7 diapositives · 3 mises en page » et l’action « Image de couverture » identifient le canevas historique. La capture seule ne permet pas de retrouver la branche exacte de cette conversation. En production, le mode équipe a effectivement livré un canevas après deux rejets du script pour des listes trop longues.

Le format natif ne suffit pas à garantir la qualité. Avant les corrections, le chat en mode automatique a produit un PPTX avec script intégré, sans illustration ni référence et avec un texte de remplissage.

## Parcours vérifiés

Le chat Bird 35B avec Runner propose les outils natifs de création. Le service transmet les ressources autorisées, exécute le script, contrôle le paquet Office et rend l’aperçu. Une nouvelle version repart du script du fichier reconnu. Les imports et les anciens canevas gardent leur propre chemin de révision.

Le mode équipe vérifie les faits avant la composition. Le rédacteur reçoit les éléments dédoublonnés et le nombre de diapositives disponible après la couverture. Les références et les chiffres retenus sont vérifiés dans le fichier. Quand la production native n’aboutit pas, une version simplifiée peut encore être signalée et fournie.

Le parcours Qwen Code de l’Atelier reçoit les mêmes outils par MCP selon les droits de la session. Le chat courant dispose de son propre agent et ne lance pas systématiquement ce CLI. Les mesures ne couvrent pas les profils 4B, Studio ou sans Runner.

## Mesures du 12 décembre 2026

Requête identique en français, « Fais une présentation sur la tour Eiffel ». Sessions publiques temporaires, Bird 35B Fast. Les délais vont jusqu’à la réponse qui contient le fichier. Les trois fichiers ont été relus avec les mêmes 14 contrôles, y compris le contrôle rédactionnel ajouté après le dernier essai. Une observation par version ne permet pas de conclure à un gain de vitesse.

| Version et parcours | Réponse | Contrôles | Observation |
|---|---:|---:|---|
| 2005e31, automatique | 37,6 s | 9/14 | Huit diapositives. Photo, crédit et sources absents. Titre générique et texte de remplissage. |
| d472bcb, automatique | 36,2 s | 14/14 | Six diapositives. Photo créditée, graphique PowerPoint éditable, chronologie et source. Un premier essai corrigé. |
| fe9af1b, équipe | 30,4 s | 13/14 | Six diapositives natives dès le premier script après quatre lectures web infructueuses. La comparaison reformule seulement le titre et la conclusion se limite aux coordonnées. |

Le dernier cas passe les treize contrôles initiaux. Le quatorzième déclenche désormais une demande de correction sur ses diapositives 5 et 6. Les contacts explicitement demandés restent autorisés. Ces tests détectent des défauts ciblés et ne certifient ni la justesse historique ni l’intérêt pédagogique.

## Révisions, Word et Qwen Code

- Sur un autre essai en sept diapositives, changement du seul titre de couverture en 12,3 s. Les six autres images rendues sont identiques octet par octet. La photo et les sources sont conservées.
- La fiche Word illustrée a d’abord pris deux pages. Le contrôle de longueur et les extraits ciblés ont permis d’obtenir une page, sa photo et sa frise. Une génération a ensuite attribué la décision de 1910 à un usage pendant la guerre de 1914. La consigne demande désormais de vérifier l’ordre causal. Une relecture factuelle reste nécessaire.
- Le CLI Qwen Code 0.29.9, le relais et le Runner locaux ont été exercés avec une session de test et le véritable endpoint Hugging Face. Le banc limitait MCP à la création de présentation. Le dernier essai commercial a produit en un appel d’outil quatre diapositives, dont une courbe PowerPoint modifiable avec 250, 380 et 405 commandes. La hausse de 62 % est exacte. Ce test n’atteste pas le démarrage d’une VM Railway en production.
- Lors d’un essai de dessin libre, les légendes du schéma se recouvraient et les deux états représentaient mal le déplacement demandé. Les alertes donnent maintenant les textes en cause. Le test de révision vérifie le changement d’une légende, la conservation de la couverture et les notes. Il ne valide pas la physique d’un schéma.
- Le réveil du modèle a occasionné deux échecs et un essai à 118,4 s. Plus tard, à 14 h UTC, le service Hugging Face a signalé un endpoint en pause, distinct du démarrage à froid. Les deux tentatives Word suivantes n’ont pas produit de fichier.

## Rejouer

Le banc utilise le Full par défaut et vérifie le modèle déclaré par le service. Pour les anciens relevés Fast, préciser le modèle. Un flux qui change de modèle est rejeté. Le mode local sans option ne sollicite aucun modèle.

```sh
.venv/bin/python scripts/bench_office_chat.py --case eiffel --live
.venv/bin/python scripts/bench_office_chat.py --case eiffel --replay /chemin/prive/eiffel.jsonl
.venv/bin/python scripts/bench_office_chat.py --model bird-35b-fast --case eiffel --replay /chemin/prive/eiffel-fast.jsonl
.venv/bin/python -m pytest -q tests/test_native_office_routing.py tests/test_crew_native.py tests/test_deck_freeform.py tests/test_bench_office_chat.py
```

Le test en ligne sollicite le service. Le rejeu lit les octets du fichier, les métadonnées et les aperçus sans exécuter le code enregistré. Le rapport du banc ne conserve que des compteurs. Les événements bruts et les identifiants de session restent hors du dépôt.
