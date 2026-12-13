# Bird Benchmark

Le catalogue relie **100 scénarios hors ligne** à 100 fonctions pytest distinctes. La commande permet de contrôler un parcours après un correctif et de rejouer le même périmètre sur une révision ultérieure.

Les tests réutilisent les données de démonstration du dépôt, les modèles simulés et les contrôles de fichiers natifs déjà disponibles. Les contrôles web de ce catalogue portent sur le traitement des preuves et des actions. Pour mesurer la qualité du modèle en service, il faut une campagne distincte, par exemple avec `scripts/harness_eval.py` et les scénarios de `tests/scenarios/`. Le benchmark ne certifie ni le rendu dans un navigateur réel ni l’intégration dans un client Microsoft 365.

## Exécution

Depuis la racine du dépôt avec l’environnement de développement de Bird et pytest installés, vérifier les références ou parcourir les objectifs sans exécuter les tests.

```sh
.venv/bin/python -I scripts/bird_benchmark.py --check
.venv/bin/python -I scripts/bird_benchmark.py --list web atelier
```

Pour reproduire une sélection de quatre scénarios et conserver un rapport, choisir un nom de fichier libre. Les sélecteurs désignent une famille ou un identifiant exact. Leur union est exécutée une seule fois dans l’ordre du catalogue.

```sh
.venv/bin/python -I scripts/bird_benchmark.py --run agent.plan chat.memoire web.menu excel.cycle --json bilan.json
```

| Familles | Parcours couverts | Scénarios |
| --- | --- | ---: |
| `agent` · `chat` | Appels interrompus, autonomie, historique, reprise et annulation | 20 |
| `atelier` · `web` | Édition de code, Git, permissions web, vérifications et captures | 20 |
| `word` · `pdf` | Révision du texte, structure, fidélité des traductions et masquage | 15 |
| `slides` · `excel` | Éléments natifs, liens, révisions, formules et graphiques | 20 |
| `office` · `images` | Appairage, validation des actions et choix de la bonne photo | 10 |
| `academie` · `studio` · `service` | Quiz, progression, connecteurs, contacts, droits et API | 15 |

Pour un passage complet dans un environnement isolé sans secrets ni accès réseau, utiliser explicitement `--run all`. Le lanceur fournit un dossier personnel temporaire, remplace les variables d’environnement pour pytest et désactive le chargement automatique de ses extensions tierces. L’isolation réseau relève de la machine d’exécution.

## Contrôle continu

1. Vérifier `tests/test_bird_benchmark.py` à chaque évolution du catalogue. Ce module contrôle les références sans lancer la campagne.
2. Sur un changement ciblé, lancer les familles touchées avec `--run`. Archiver le rapport JSON avec la révision testée. Une campagne interrompue sans rapport ne prouve aucun succès.
3. Pour ajouter un cas dans [le catalogue](../../tests/data/bird_benchmark.tsv), conserver les identifiants existants et ajouter un objectif observable, une fonction de test déjà présente et un identifiant stable du type `famille.parcours`. Séparer les trois champs par une tabulation, dans l’ordre de l’en-tête. Le contrôle statique refuse les références absentes, ambiguës ou réutilisées. Seule l’exécution valide la collecte et les assertions pytest.

Chaque fonction compte une fois, quel que soit le nombre de variantes. Le champ `variants` donne leur nombre collecté. La préparation, l’appel et le nettoyage doivent réussir pour chaque variante. Un échec classe le scénario en `failed`. Une absence de collecte, une étape manquante, un test ignoré ou marqué en échec attendu donne `incomplete`. Une erreur pytest ou un scénario non validé donne un code de sortie non nul.

Le résultat `ok` ne concerne que la sélection. Lire `selected` et `catalog_size` ensemble avant de comparer deux campagnes. Les messages, arguments des outils et traces d’erreurs ne figurent pas dans le JSON.
