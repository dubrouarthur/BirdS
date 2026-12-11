# Documents, présentations, tableaux : vrais fichiers modifiés, continuité de l'élément (11/12/2026)

Modèle : Bird 35B Fast (`bird-35b-fast`). Jeu fixe : `evals/office_edit/cases.json` (9 sessions, 14 tours) et ses
fichiers `evals/office_edit/fixtures/`. Banc : `scripts/documents_journeys.py` (la vraie application, `/api/chat`, un
Bird Runner local ; chaque fichier produit est rouvert avec python-pptx / python-docx / openpyxl, rien n'est jugé à
la main). Données : `documents-2026-12-11.json`.

## Ce qui est mesuré, et ce qui ne l'est pas

- **Avant** : les fichiers produits ce matin par les cinq sessions A à E (parcours réels,
  `docs/audit/2026-12-11/parcours-reels.txt`), relus par le banc. Les deux cas du propriétaire (P, F) viennent de ses
  captures de production : ils n'ont pas été rejoués.
- **Après, en réel : aucun tour.** Tout l'après-midi le point d'accès a répondu
  `400 Bad Request: The endpoint is paused, ask a maintainer to restart it` (5 essais, le dernier à 18 h 10 UTC).
  Ce n'est pas une mise en veille : il ne se réveille pas tout seul. Le banc a été lancé de bout en bout sur la
  session P pour vérifier qu'il tourne : l'application répond « Bird est en maintenance », 0/8 contrôle.
- **Après, hors ligne** : tests avec un modèle scripté (ci-dessous). Ils prouvent la mécanique du harnais, pas le
  choix du modèle. Les chiffres « après » restent à mesurer dès que le point d'accès est relancé :

      .venv/bin/python scripts/documents_journeys.py --label after --out out/documents

## Avant (fichiers de ce matin, relus par le banc)

| Tour | Demande (abrégée) | Secondes | Contrôles réussis | Ce que montre le fichier |
| --- | --- | --- | --- | --- |
| A t1 | pptx joint : titre diapo 3, diapo risques, thème bleu | 9,8 | 1/6 | fichier refait : 10 diapos, 1 seule disposition (5 à l'origine), 0 tableau, 0 image, 0 note |
| A t2 | supprimer la dernière diapo, 3 lignes de plus au tableau | 1,7 | 1/2 | diapo supprimée ; pas de tableau, étape perdue sans un mot |
| B t1 | docx joint : Acme → Orion, conclusion, 2e ligne du tableau | 15,9 | 3/5 | 0 « Acme », conclusion présente ; 0 tableau (1 à l'origine) |
| C t1 | xlsx joint : colonne marge, ligne de total, graphique | 3,8 | 1/4 | fichier inchangé : 0 formule de marge, 0 total, 0 graphique |
| D t1 | présentation de 8 diapos (cybersécurité) | 18,1 | 2/3 | 11 diapos pour 8 demandées |
| D t2 | raccourcir la diapo 4, ajouter une conclusion | 5,1 | 1/1 | conclusion ajoutée ; « Les risques business » en double (non contrôlé par le banc) |
| D t3 | exporter en PowerPoint | 0,6 | 1/1 | fichier rendu, 10 diapos |
| E t1 | rapport Word de 2 pages avec tableau | 39,0 | 1/2 | 2 tableaux ; hors de la fourchette de 500 à 1 100 mots que le banc prend pour 2 pages |
| E t2 | ajouter une section risques | 8,1 | 0/0 | aucun contrôle décidable sur le seul fichier |

Total : **11/24** contrôles décidables sur les fichiers. Les contrôles qui demandent le flux d'événements (même
fichier, même élément en version suivante, pas de confirmation « instructions ») ne sont pas comptés ici.

Cas du propriétaire, en production (non rejoués) :

- **P** « je voudrais apprendre le piano trouve moi des app » puis « ajoute une ligne » : un second élément d'un
  autre type (canevas « Tableau » v1, 6 lignes) à côté du tableur « Apprendre-le-piano » resté à 5 lignes.
- **F** « Fais une présentation sur la tour Eiffel » : 3 diapos en 16 s, sous-titre « … », 2 diapos maigres.

## Cause du changement de type (P), lue dans le code

Le tableau d'une réponse ouvert dans le tableur est un CSV gardé avec les documents de la conversation
(`app.js`, « bird:table-workbook »). Au message suivant, seul le planificateur du classeur (un appel structuré
court, 4 s) pouvait le modifier. S'il répond « none », dépasse son délai sur l'unique créneau partagé, ou passe la
main, le tour revient à la boucle d'agent — qui ne savait rien du classeur et n'avait aucun outil pour le changer :
`create_in_canvas(kind=sheet)`, `make_sheet` ou un tableau en texte étaient ses seules façons d'« ajouter une
ligne ». Cette lecture n'a pas pu être confirmée par une trace réelle (point d'accès en pause).

## Ce qui change

- `birds/harness/workbook/agenttool.py` : outil `edit_workbook` de la boucle d'agent (opérations typées du module
  Classeur, plus `add_rows`), ligne de contexte avec la carte du classeur en A1, renvoi unique d'un
  `create_in_canvas(sheet)` / `make_sheet` quand un tableau est déjà ouvert. Le résultat est la fiche du classeur
  avec son patch appliqué : la page l'ajoute à l'historique du **même** fichier (version suivante, « Annuler »,
  suites cliquables).
- `birds/harness/tools/deckcheck.py` : le deck de l'agent est contrôlé avant d'être construit (sous-titre ou puce
  factice, diapo réduite à son titre, diapo maigre, titre en double, moins de 6 diapos de contenu sans nombre
  demandé) ; les défauts repartent au modèle, 2 tours de correction au plus, puis le fichier est construit sans ce
  qui ne doit jamais partir et le résultat dit ce qui reste faible.
- Outils d'édition du vrai fichier, compte rendu du harnais, pièce jointe de la personne sans confirmation
  « instructions », formules A1 du classeur : faits par le lot interrompu, relus, gardés (tests verts).

## Après, hors ligne (modèle scripté)

`tests/test_table_continuity.py` — 14 tests :

| Cas | Résultat |
| --- | --- |
| P t2, l'agent appelle `edit_workbook` | fiche `workbook`, même nom, version 2, 6 lignes, historique « Fichier d'origine » + 1, aucun canevas, aucun fichier |
| P t2, l'agent tente `create_in_canvas(sheet)` | renvoyé une fois avec le nom du tableau, puis `edit_workbook` : version 2 |
| Tour suivant | repart de la version 2 (journal de patchs du navigateur) : colonne ajoutée = version 3, ligne = version 4 |
| Patch refusé | erreur d'outil avec la raison et la carte du classeur, rien de modifié |
| F, deck de 2 diapos avec sous-titre « … » | refusé avec 4 défauts nommés ; le deck corrigé (7 diapos) est construit, 8 diapos et plus, aucun « … » |
| F, après 2 refus | construit sans le sous-titre factice ni la diapo réduite à son titre, le résultat dit ce qui reste faible |

Suite des fichiers du lot : `713 passed, 1 warning in 41.56s` (20 fichiers de tests nommés), `ruff` propre.
Hors lot, sur les 67 fichiers de tests qui touchent ces modules : 4 échecs qui ne viennent pas de ce lot ou le
dépassent — `test_pyfix` (2, pandas absent), `test_tools_reliability` (`look_at_site` absent de l'audit),
`test_web::test_static_payload_budget` (5 296 165 octets pour un plafond de 5 285 000 ; `officeedit.js` et
`officeedit.css` pèsent 14 646 octets).

## Exemples d'entraînement (`scripts/build_office_edit.py --n 120`)

89 gardés sur 120 (2 refusés par le harnais, 29 doublons) : docx 30, pptx 19, xlsx 23, classeur (`edit_workbook`)
17 ; 59 en français, 30 en anglais. Chaque exemple est une trajectoire exécutée par le harnais. Avant ce lot : 22
gardés sur 60 (la famille pptx entière était refusée : identifiant de titre écrit à la main, `s3.1` au lieu de
`s3.2`). Les demandes du jeu d'évaluation en sont exclues (la porte de contamination a écarté « ajoute une ligne »).

## Reste à faire

1. Relancer le point d'accès puis mesurer les 9 sessions en réel (commande ci-dessus), noter les chiffres ici.
2. Confirmer la cause de P par une trace réelle des deux tours.
3. Le chemin `create_in_canvas(kind=deck)` n'a pas le contrôle du deck (fichiers d'un autre lot).
4. Regarder la fiche du classeur et la fiche de modifications en capture (clair / sombre, 360 px) après un tour réel.
