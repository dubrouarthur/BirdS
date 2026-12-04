# Mes comptes en 2 minutes

Joignez votre FEC (Fichier des Écritures Comptables) : Bird en fait un bilan express en quelques secondes.
La « Carte comptes » montre les soldes intermédiaires de gestion (SIG) en cascade, la trésorerie mois par mois, les
délais clients et fournisseurs (DSO, DPO), les dix premiers clients et fournisseurs, et le contrôle débit = crédit
de chaque journal. Tout est calculé par Bird à partir de vos écritures. Rien n'est estimé, et rien ne quitte le
serveur. C'est une lecture de gestion de vos propres comptes, pas une liasse fiscale : la carte affiche sa méthode.

## Le parcours

1. **Lecture** (`birds/harness/analysis/ledger_fec.py`). Le FEC est reconnu par son en-tête, jamais par son nom :
   - les 18 colonnes de l'article A47 A-1 du LPF, ou la variante Montant + Sens ;
   - séparateur tabulation, barre verticale ou point-virgule ;
   - encodage UTF-8 (avec ou sans BOM), sinon Windows-1252 ;
   - montants « 1 234,56 », « 1234.56 », « 1.234,56 » ou « 50,00- ».

   Bird lit le fichier ligne par ligne, sans le charger en mémoire, jusqu'à 200 000 lignes et 80 Mo. Au-delà, il le
   dit (`too_long`). Les montants sont gardés en centimes entiers : aucun total ne passe par un nombre à virgule.
2. **Moteur** (`ledger_sig.py`, `ledger_report.py`). Il ne dépend d'aucun modèle et calcule tout :
   - **SIG** : chaque compte des classes 6 et 7 est rangé dans une rubrique d'après son plus long préfixe
     (`RULES`, version `MAPPING_VERSION = "pcg-sig-2026.1"`), puis la cascade du PCG est calculée : marge
     commerciale, production, valeur ajoutée, EBE, résultat d'exploitation, RCAI, résultat exceptionnel, résultat
     net.
   - **Contrôles comptables** (`identities`), vérifiés sur chaque fichier : le résultat net doit valoir
     classe 7 − classe 6, et l'EBE doit retrouver sa formule.
   - **Trésorerie** : le solde des comptes 512, mois par mois, à partir de l'à-nouveau.
   - **DSO** : encours clients 411 à la clôture ÷ flux facturés TTC × jours de l'exercice. **DPO** : le même calcul
     sur les fournisseurs 401.
   - **Tiers** : les dix premiers clients et fournisseurs, par compte auxiliaire (sinon par compte), à-nouveaux
     exclus. Pour chacun, sa plus grosse écriture et sa ligne dans le FEC.
   - **Équilibre** : débit = crédit par journal et par écriture. Un écart n'est jamais masqué : il ouvre la carte,
     avec le journal, l'écriture et la ligne du FEC.
3. **Plan** (`ledger_planner.py`). Le modèle choisit seulement l'angle du tour :
   - un appel en sortie structurée, avec un schéma `{"intent": …}` à neuf valeurs (`overview`, `sig`, `cash`,
     `tiers`, `balance`, `compare`, `export`, `slides`, `none`) ;
   - les règles fixes servent d'indice dans le prompt et de secours si le point d'accès ne répond pas ;
   - un « none » du modèle est une décision : le tour part ailleurs.
4. **Commentaire vérifié** (`ledger_check.py`, `reconcile_figures`). Le modèle commente à partir d'une note qui
   contient les chiffres de la carte. Chaque nombre de sa réponse est ensuite rapproché des chiffres du moteur :
   - une phrase qui porte un chiffre que le moteur n'a pas produit est retirée ;
   - si la réponse ne tient plus, elle est remplacée par le texte du harnais.

   La carte affiche le résultat : « n chiffres vérifiés ». La fonction est générique et réutilisable par le chantier
   « zéro chiffre inventé ».
5. **Carte et suites** (`birds/web/static/ledger.js`, `ledger.css`) :
   - **affichage** : clair et sombre, de 360 px au bureau, accessible (structure `details` et `summary`, courbe
     `role="img"` avec un libellé, couleurs forcées, mouvement réduit) ;
   - **source** : « Votre FEC, exercice N · n écritures, m lignes » ;
   - **suites** : jusqu'à trois puces, « Comparer à N-1 », « 3 diapos pour le CA » et « Exporter en .xlsx avec
     formules ». Si le FEC est déséquilibré, « Voir les écritures déséquilibrées » vient en premier.
6. **Export** (`ledger_hooks.export_xlsx`). Le fichier `comptes-AAAA.xlsx` est produit par l'export xlsx existant
   (`office.build_xlsx`) :
   - des formules vivantes : chaque solde de la cascade se recalcule (`=B3-B4-B5`), et le DSO et le DPO aussi
     (`=ROUND(Bx/By*Bz,1)`) ;
   - la trésorerie mois par mois et, si un FEC N-1 est joint, sa colonne ;
   - la version de la table PCG → SIG.

## Comparer à N-1

Joignez les deux FEC. Bird les range lui-même par date de clôture, et le plus ancien devient N-1.

L'évolution en pourcentage n'est donnée que si les deux valeurs sont positives : jamais un « +250 % » sur une perte.
Si un seul FEC est joint, la carte propose de joindre l'autre.

## Mesures (04/12/2026)

| Mesure | Avant | Après |
|---|---|---|
| Banc des déclenchements (`scripts/trigger_bench.py`) | 14 691 / 14 691 | 14 729 / 14 729 (+ famille `ledger` 38 / 38) |
| Évaluation, règles seules (`scripts/ledger_eval.py --rules`) | — | intention 39 / 40 ; moteur exact 5 / 5, contrôles comptables 5 / 5 |

Le seul cas manqué par les règles (« est-ce que je gagne de l'argent ? ») revient au modèle : la mesure en ligne
reste à faire avec `BIRD_BASE_URL=… scripts/ledger_eval.py`.

Données d'entraînement : la sous-famille `ledger` de la famille work, soit 150 exemples (111 FR, 39 EN).
- Générateur : `birds/synth/ledger_examples.py`.
- Jeu complet : `docs/data/ledger/train.jsonl`.
- Échantillon et manifeste : à côté, dans `docs/data/ledger/`.
- Les cas d'évaluation et du banc n'y entrent jamais (porte `work_contam`).

Fixtures : `tests/fixtures/data/make_fec_fixtures.py` produit cinq FEC dont les totaux ont été calculés à la main
(`tests/test_ledger.py`) :
- un atelier sur 2025 et 2024, la seconde année en perte avec un découvert ;
- un cabinet en barre verticale et Windows-1252 ;
- une épicerie au journal des ventes déséquilibré de 100 € ;
- une PME en Montant + Sens, sur un exercice décalé.

## Limites connues

- Les DSO et DPO sont calculés sur les flux TTC facturés de l'exercice : c'est une approximation de gestion, pas le
  délai légal de la LME.
- Pas de ratios sectoriels (ESANE) pour le moment.
- En ligne, la taille des pièces jointes est plafonnée par l'hébergeur. Les gros FEC passent par Bird local.
- Une écriture n'est pas encore cliquable jusqu'à sa ligne : la carte indique la ligne du FEC en texte.
- Les diapos suivent le parcours habituel des présentations, avec les chiffres de la carte.
