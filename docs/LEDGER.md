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

Joignez les deux FEC. Bird les range lui-même par date de clôture, et le plus ancien devient N-1 s'il clôt juste
avant l'ouverture du plus récent (45 jours au plus) ; sinon la carte le nomme « exercice antérieur ». Deux FEC nommés
selon la règle légale (`SIRENFECAAAAMMJJ`) avec deux SIREN différents ne sont jamais comparés.

L'évolution en pourcentage n'est donnée que si les deux valeurs sont positives : jamais un « +250 % » sur une perte.
Si un seul FEC est joint, la carte propose de joindre l'autre.

## Robustesse (revue du 04/12/2026)

- **Un FEC joint plus tôt ne prend jamais la main** sur un fichier que le message apporte : il faut alors nommer les
  comptes (« mes comptes », « le FEC », « ma compta »…). Sans fichier nouveau, seuls les mots des comptes (EBE,
  trésorerie, DSO, débit = crédit) ou un tour « comptes » juste avant le rappellent. « ça » n'est jamais « CA » ; un
  graphique que la carte ne trace pas (« le CA par mois ») revient au module de données ou au modèle.
- Le planificateur voit la liste des autres fichiers joints au message ; un FEC joint plus tôt n'est lu (ou repris du
  cache, par chemin, taille et date) qu'une fois un angle choisi. Un tour suivant coûte 1 ms au lieu de 5 s sur
  200 000 lignes.
- **Contrôle des chiffres par unité** : un montant en € n'est cherché que parmi les montants, un % parmi les parts
  (ou, après « progresse », « hausse », « vs »…, parmi les évolutions N-1), des jours parmi DSO / DPO, des mois parmi
  les mois de l'exercice. Les numéros de ligne, l'année et les 365 jours ne valent jamais un montant. Une phrase qui
  chiffre une notion que Bird ne calcule pas (BFR, CAF, seuil de rentabilité, « 2 mois de salaires »…) est retirée.
- **Lignes illisibles** : bandeau en tête de carte, dans la note du modèle et dans le texte de Bird ; si aucune ligne
  ne se lit, une erreur précise (« dates illisibles, ligne 2 »). Les dates avec heure (« 15/01/2025 00:00 ») sont lues.
- **Libellé contenant le séparateur** : la ligne est recollée sur la colonne de texte qui le contient (la lecture
  qui donne montants, dates et compte valides l'emporte), sinon écartée et signalée ; jamais de colonnes décalées.
- **Écritures de clôture** (classes 6 et 7 soldées en 120 / 129) : détectées, retirées des soldes intermédiaires et
  signalées sur la carte.
- Les libellés venus du fichier (clients, journaux, numéros) entrent dans la note du modèle entre « », coupés à 40
  caractères, sans crochets ni caractères de contrôle.
- « 1.234 » et « 1,234 » seuls se lisent 1 234 € (séparateur de milliers), jamais 12,34 €.

## Mesures (04/12/2026)

| Mesure | Avant | Après |
|---|---|---|
| Banc des déclenchements (`scripts/trigger_bench.py`) | 14 691 / 14 691 | 14 729 / 14 729 (+ famille `ledger` 38 / 38) |
| Évaluation, règles seules (`scripts/ledger_eval.py --rules`) | — | intention 39 / 40 ; moteur exact 5 / 5, contrôles comptables 5 / 5 |
| Après la revue : banc des déclenchements | 14 729 / 14 729 | 14 754 / 14 754 (famille `ledger` 63 / 63 : 28 oui, 35 non) |
| Après la revue : évaluation, règles seules | 39 / 40 | 47 / 48 (8 cas « autre fichier joint », graphique, merci) |

Le seul cas manqué par les règles (« est-ce que je gagne de l'argent ? ») revient au modèle : la mesure en ligne
reste à faire avec `BIRD_BASE_URL=… scripts/ledger_eval.py`.

Données d'entraînement : la sous-famille `ledger` de la famille work, soit 150 exemples (108 FR, 42 EN), dont des messages accompagnés d'un autre fichier (`others` dans le
prompt du planificateur) et des demandes que la carte ne sert pas.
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
