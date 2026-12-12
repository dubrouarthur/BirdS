# Contrôle des sandboxes de Bird

## Utilisation observée le 12 décembre 2026

Quatre événements de fin de tour de l’Atelier ont été retrouvés dans les journaux de production sur une fenêtre d’environ 70 minutes. Trois tours ont enregistré des changements. Un seul a terminé sans incident déclaré. L’échantillon ne permet pas de calculer un taux de réussite représentatif du chat ou de l’ensemble des utilisateurs.

| État du tour | Durée | Étapes | Commits | Diagnostic disponible |
|---|---:|---:|---:|---|
| Terminé | 62,86 s | 11 | 1 | Aucun incident signalé |
| Partiel | 83,98 s | 15 | 1 | Échec d’écriture de fichier |
| Partiel | 88,26 s | 6 | 1 | Commande terminée avec un code non nul |
| Repli avant le lancement | 0,61 s | 0 | 0 | Limite de deux machines du compte. Le résultat ultérieur de l’agent classique est inconnu. |

Un échec d’outil peut concerner le programme testé, la commande ou son environnement. Les événements ne contiennent ni chemin, ni argument, ni erreur brute. Pour établir la cause, reproduire chaque famille d’erreur sur des fichiers de test. Vérifier la réouverture des fichiers et l’interaction demandée avant de compter une réussite.

## Places, facturation et isolation

- Vercel indique une limite de 30 machines partagées et de 2 par compte, sans réserve, avec 15 minutes d’inactivité. La capacité du serveur d’inférence se mesure séparément.
- À 20 h 52 UTC, le registre Bird indiquait 2 machines prêtes et 11 rangées. Le compteur d’échecs du cycle de vie était à zéro. À 21 h 04, les 2 fiches restaient « prêtes » après au moins 20 minutes sans utilisation.
- Le [pilote](../../birds/workshop/railway.py) transmet le délai d’inactivité à Railway. Le [gestionnaire](../../birds/workshop/lifecycle.py) vérifie une machine avant réutilisation et tente le rangement si le quota est atteint. Aucun appel périodique de réconciliation n’a été identifié dans la configuration Vercel du dépôt. Le panneau Session consulte aussi l’état du Runner. Un enregistrement en base ne prouve ni que la machine existe encore ni qu’elle est facturée.
- Le connecteur Railway de cette session donne accès au projet mais ne fournit pas le contrôle individuel des sandboxes. Le jeton de gestion est absent de la session. Aucune machine de production créée ou détruite pour ce contrôle, aucun changement des limites ni de l’accès réseau.

## Vérifications reproductibles

Sur les 713 tests de 26 suites, 686 ont réussi en plusieurs passages et 27 restent à exécuter dans un environnement adapté. Le premier passage a donné 633 réussites et 80 tests ignorés. Les reprises ci-dessous ciblent ces tests. Les trois tests du rapport sont comptés séparément.

| Reprise | Résultat et périmètre |
|---|---|
| PostgreSQL | 21 réussites sur PostgreSQL 16.2 local, avec Railway simulé. Pour 30 comptes simultanés, la 31e demande attend. Une seule des huit demandes concurrentes récupère une place libérée. Pour un compte et huit projets, deux passent et six attendent. Base de test arrêtée. |
| Graphiques | 5 réussites avec Seaborn et Matplotlib, y compris les pièces jointes générées, la non-duplication et la gestion des erreurs. |
| Navigateur et agent | 27 réussites en plusieurs passages. Le CLI Qwen Code 0.29.9 et Chromium ont exercé un projet Git de trois fichiers, une erreur au clic, un débordement à 360 px, une correction et une nouvelle vérification. Le modèle a été simulé. |
| Isolation et fournisseur | 26 tests ont besoin d’espaces de noms Linux, de l’isolation réseau ou des utilisateurs distincts du Runner. Un autre exige de vraies machines Railway. L’isolation de production reste à contrôler sur une machine de test. |

Le navigateur a demandé un chemin temporaire plus court pour son socket Unix et un processus de récupération des sous-processus terminés. Le préchauffage de la page vide a été limité à 1,5 s. Trois parcours ont atteint le délai sous charge et ont réussi avec le rendu logiciel 2D de Chromium 156, en gardant les 14 s du contrôle. Ces adaptations locales ne changent pas le Runner livré. Le délai des interactions sous charge reste à mesurer sur Railway.

Le [rapport local](../../scripts/atelier_report.py) traite des lignes JSON issues de la fonction de journalisation de l’Atelier. Il ne restitue que des compteurs et durées par catégorie. Utiliser une seule fenêtre de journaux sans doublons. Les étiquettes libres sont exclues. Une ligne invalide est comptée à part. Le 95e centile reste vide sous 20 observations pour une catégorie donnée.

```sh
python -I scripts/atelier_report.py < tours-atelier.jsonl
```

## Prochaine vérification sur Railway

1. Utiliser un compte de test standard et un projet sans secrets. Créer un premier état Git, corriger une interaction et vérifier la deuxième version dans le navigateur.
2. Contrôler le refus du réseau par défaut puis le comportement de la politique web choisie par l’utilisateur. Vérifier l’absence de partage entre deux comptes de test.
3. Comparer les états fournisseur et Bird à 15 puis 20 minutes, sans relancer la machine. Vérifier qu’une tâche active reste intacte et que la place libérée peut être réutilisée.
4. Mesurer progressivement le temps de préparation, le délai de l’inférence, la durée des outils et le coût par résultat validé. Commencer par une machine avant de tester une charge supérieure.
