# Fichiers réels : plan avec identifiants, et documents écrits en code (Bird 35B, 10/12/2026)

Code : `birds/canvas/officemap.py` (plan et opérations par identifiant), `birds/canvas/officecode.py` (le fichier
écrit par un script Python exécuté sur le Bird Runner). Spécification : `docs/CANVAS.md` § 21. Les chiffres des
demandes sont des données de test.

## 1. Modifier un fichier réel par identifiant (`scripts/officemap_live.py`)

Trois fichiers réels construits par le script avec leurs styles (rapport .docx, deck .pptx, budget .xlsx), huit
demandes de modification. « Avant » : le modèle reçoit le texte du fichier et le réécrit ; « après » : il reçoit le
plan avec identifiants et répond des opérations JSON validées par schéma, appliquées sur place.
Fichier : `officemap-live-2026-12-10.json`.

| 8 modifications, Bird 35B | Avant (réécriture du texte) | Après (opérations par identifiant) |
| --- | --- | --- |
| Changement demandé présent | 8 / 8 | 7 / 8 |
| Opérations valides par schéma | sans objet | 8 / 8 |
| Styles gardés (gras, taille, formats de nombre, formules) | 0 / 8 | 7 / 8 |
| Reste du fichier inchangé | non mesuré (fichier reconstruit depuis le texte) | 7 / 8 |
| Durée moyenne | 0,6 s | 0,4 s |

Le plan liste toujours les notes de chaque diapo (même vides) : sans cela, la demande « écris dans les notes » n'avait
pas d'identifiant (7 / 8 valides avant cette correction, 8 / 8 après).

## 2. Documents écrits en code (`scripts/officecode_live.py`)

Les quatre demandes fixes nommées par la décision du 10/12 : deck avec un schéma en formes et flèches, rapport avec
tableau et graphique, budget avec formules, modification d'un .docx joint. « Avant » : la même demande en une requête
à l'application construite depuis l'environnement (chaîne actuelle : outils `office`, canevas DSL, pièce jointe
lue par `read_file`). « Après » : le modèle écrit le script, contrôlé (`check_code`) puis exécuté sur un Bird Runner
lancé localement (`deploy/runner/runner.py`, le service de l'image), fichier validé (s'ouvre, ≤ 20 Mo, sans macro,
plan lisible), une erreur renvoyée une fois au modèle. Fichiers : `officecode-live-2026-12-10-{before,after}.json`.

| Bird 35B, 4 demandes | Avant | Après |
| --- | --- | --- |
| Fichier réel livré et rouvert | 1 / 4 (le tableur) | 4 / 4 |
| Deck : diapos / formes dessinées / flèches | aperçu canevas, aucun fichier ; la DSL ne dessine ni forme ni flèche | 5 / 8 / 4 |
| Rapport : tableau / graphique | aucun fichier (outil `office` avec recherche web, indisponible dans ce bac à sable) | 1 / 1 (image matplotlib) |
| Budget : formules | 9 | 10 (revenus, total, reste à vivre, % de chaque poste) |
| .docx joint : demandes faites (« double », ligne 2026, conclusion en italique) | 0 / 3 (réponse dans le chat) | 3 / 3 |
| .docx joint : titre, gras 13 pt, puce, style du tableau gardés | sans objet | 4 / 4 |
| Pages LibreOffice | 1 | 5 + 1 + 1 + 1 |
| Durée moyenne | 3,5 s | 4,4 s |

Premier passage « après » : 3 / 4, le contrôle du script refusait à tort un morceau de formule (`f"=B4/B{r}"` contient
la chaîne « /B10 ») comme chemin absolu. Le contrôle ne refuse plus que les chemins système, `~/`, `../` et les
adresses (test ajouté) ; second passage 4 / 4, sans autoréparation nécessaire.

Rendus LibreOffice regardés (`--out`) : schéma en quatre ellipses reliées par quatre flèches, rapport avec tableau et
graphique en barres, budget aux totaux en couleur, .docx modifié à l'identique hors des trois changements.

## Ce qui reste

- **Allure** : sans aide, le modèle part du gabarit nu de python-pptx (titre noir sur blanc) et choisit des couleurs
  au hasard (texte blanc sur bleu vif sous 4,5 dans le schéma, barres primaires, flèche de ruissellement dans le
  mauvais sens). Suite : un module d'aides Bird dans le runner (thème et palette Bird, contraste AA vérifié, flèches
  et connecteurs) et un contrôle de contraste du fichier dans `validate`.
- **Branchement dans l'interface** : onglet « Code », source corrigée par différences à chaque suite, nouvelle
  version, aperçu dans les visionneuses de Bird ; et choix de ce chemin par le routeur (aujourd'hui l'outil
  `office` reçoit la plupart des demandes).
