# Documents, présentations, tableaux : vrais fichiers modifiés, continuité de l'élément (11/12/2026)

Modèle : Bird 35B Fast (`bird-35b-fast`). Jeu fixe : `evals/office_edit/cases.json` (9 sessions, 14 tours) et ses
fichiers `evals/office_edit/fixtures/`. Banc : `scripts/documents_journeys.py` (la vraie application, `/api/chat`, un
Bird Runner local ; chaque fichier produit est rouvert avec python-pptx / python-docx / openpyxl, rien n'est jugé à
la main). Données : `documents-2026-12-11.json`.

## Ce qui est mesuré, et ce qui ne l'est pas

- **Avant** : les fichiers produits ce matin par les cinq sessions A à E (parcours réels,
  `docs/audit/2026-12-11/parcours-reels.txt`), relus par le banc. Les deux cas du propriétaire (P, F) viennent de ses
  captures de production : ils n'ont pas été rejoués.
- **Après, en réel, l'après-midi : aucun tour** (mesuré le soir : section « Après, en réel » en fin de page). Tout l'après-midi le point d'accès a répondu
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

1. Mesurer en réel les 6 sessions restantes (B, C, D, E, G, H) : seules P, F, A et excel-charts l'ont été (ci-dessous).
2. Fait : cause de P confirmée par deux traces réelles (section « Après, en réel »).
3. Le chemin `create_in_canvas(kind=deck)` n'a pas le contrôle du deck (fichiers d'un autre lot).
4. Regarder la fiche du classeur et la fiche de modifications en capture (clair / sombre, 360 px) après un tour réel.

## Après, en réel (11/12/2026, 18 h 40 – 19 h 20 UTC, point d'accès relancé)

Jeu réduit demandé par le propriétaire : sessions P, F, A et « excel-charts » (tours 1-2, `evals/agent_journeys`,
fixture `evals/agent_journeys/fixtures/ventes-2025.xlsx` créée pour l'occasion). Un seul créneau de génération partagé
avec trois autres agents. Données de chaque passage : `documents-2026-12-11.json`, clé `live` (13 passages, dans
l'ordre). Deux tours de correction au plus par session, puis arrêt.

Limites de la machine de mesure, dites telles quelles :

- **Pas de web** (Wikipédia, Wikidata et la recherche sont refusés par le réseau de la machine). P t1 n'a donc jamais
  rendu de tableau (0/1 à chaque passage, réponse en liste « de mémoire ») : le tableau du propriétaire (5 lignes, sa
  capture) est ouvert à la place (`table_if_none`). Pour F, le résumé de la page Wikipédia « Tour Eiffel » est servi
  par un enregistrement tapé à la main (`evals/office_edit/fixtures/encyclopedia_tour_eiffel.json`), seulement quand
  le vrai appel échoue ; la recherche web reste en panne, « plusieurs sources » n'est donc pas jugé.
- **Créneau partagé** : un appel court en attente dépasse son délai (choix du Mode Réflexion 2,5 s, auto-vérification
  8 s) et un délai dépassé fait basculer tout le tour sur le modèle de secours — ici le même point d'accès sous le
  profil du 4B. 5 tours ont été mesurés ainsi avant `--shared-slot` (délais relevés, pas de bascule sur délai) ;
  ils sont marqués « bascule ».

| Session, passage | Boucle ? | Secondes | Appels modèle | Jetons lus / écrits | Contrôles | Ce que montre le fichier ou la trace |
| --- | --- | --- | --- | --- | --- | --- |
| P t2, avant (r0, bascule) | planificateur puis boucle | 118,8 | 7 | 18 255 / 728 | 6/7 | classeur v2 (formule en C7) **et** la boucle refait le travail : `run_python`, `echo … >> Apprendre-le-piano.csv`, un second fichier CSV livré + 3 fiches terminal |
| P t2, avant (r0b) | planificateur puis boucle | 13,3 | 6 | 13 122 / 304 | 7/7 | classeur v2 ; la boucle relit le fichier et lance `run_python` (1 fiche terminal en trop) |
| P t2, tour 1 (r1) | résumé seul | 4,7 | 4 | 6 373 / 108 | 7/7 | classeur v2, formule `=MOYENNE(C2:C6)` = 19,792 en C7, aucun outil, aucune autre fiche ; pas de libellé en A7 |
| P t2, tour 2 (r1b, bascule) | résumé seul | 52,5 | 3 | 4 835 / 142 | 6/7 | libellé « Prix moyen » en A7 + formule en C7 ; le contrôle « une ligne de plus » comptait mal une ligne de total libellée (corrigé dans le banc) |
| P t2, tour 2 (r2) | résumé + auto-vérification | 8,2 | 7 | 10 421 / 338 | 7/7 | classeur v2 juste, mais l'auto-vérification lance une recherche web et la réponse dit « je n'ai pas de prix moyen à donner » sous la fiche qui le porte |
| P t2, tour 2 (r2b) | résumé seul | 7,0 | 3 | 5 307 / 82 | 7/7 | même tableau, version 2, 7 lignes, « Prix moyen » en A7, formule en C7, aucun second élément ; la réponse dit ce qui est fait |
| F, avant (r0, sans fiche) | oui | 17,2 | 10 | 54 637 / 637 | 0/6 | aucun deck : 5 outils en échec (réseau), un paragraphe « de mémoire » |
| F, avant (r0F) | oui | 35,8 | 10 | 58 017 / 1 474 | 0/6 | `make_slides` (4 diapos) renvoyé par le contrôle du deck, puis **`make_document`** : un .docx livré, la réponse dit « présentation : 4 diapos » ; fiche encyclopédique dans le chat |
| F, tour 1 (r1b) | oui | 4,7 | 4 | 13 857 / 151 | 0/6 | aucun deck : la fiche lue, deux phrases de réponse |
| F, tour 1 (r1F) | oui | 17,5 | 8 | 43 343 / 1 137 | 5/6 | `make_slides` ×2 (1 renvoi) : 11 diapos (titre, sommaire, 7 de contenu, sources, merci), pas de fiche dans le chat ; le 6e contrôle comptait la diapo « Sources » comme maigre (corrigé dans le banc) |
| F, tour 2 (r2) | oui | 4,9 | 4 | 14 122 / 214 | 0/6 | aucun deck de nouveau : deux phrases et la fiche |
| F, tour 2 (r2b) | oui | 25,5 | 7 | 37 116 / 1 305 | 6/6 | `make_slides` ×3 (2 renvois) : 11 diapos, 7 de contenu, aucune diapo vide ni factice, pas de fiche dans le chat |
| A t1, avant (r0, bascule) | oui | 43,0 | non compté | non compté | 7/7 | fichier d'origine modifié (v2) : 7 diapos, 5 dispositions, tableau, image, groupe, 6 notes gardés ; puce « Risques à compléter » |
| A t2, avant (r0, bascule) | oui | 46,5 | non compté | non compté | 3/3 | v3 : dernière diapo supprimée, tableau 5 → 8 lignes (3 vides) ; compte rendu dit deux fois |
| A t1 (r2) | oui | 13,6 | 7 | 45 129 / 488 | 7/7 | v2 juste ; la réponse finit par « Le fichier n'est pas encore créé » sous le fichier livré |
| A t2 (r2) | oui | 10,1 | 7 | 38 849 / 640 | 3/3 | v3, un seul compte rendu |
| A t1 (r2A) | oui | 13,1 | 5 | 27 127 / 445 | 7/7 | v2 : titre « Budget 2027 », diapo « Les risques » en 4 avec 3 vraies puces, thème et fond bleus ; « La nouvelle version est jointe. » |
| A t2 (r2A) | oui | 34,7 | 6 | 36 562 / 440 | 3/3 | v3 : 6 diapos, tableau à 8 lignes (3 vides), image, groupe et 5 notes gardés ; un premier appel aux mauvais identifiants, refusé puis corrigé, dit en tête de réponse |
| excel t1, avant (r0X, bascule) | planificateur | 31,4 | 6 | 8 122 / 520 | 2/4 | feuille « Synthèse » = copie des valeurs de Ventes ; ni total par région, ni part, ni graphique, sans le dire |
| excel t2, avant (r0X, bascule) | planificateur | 24,4 | 3 | 4 818 / 349 | 4/6 | 2 graphiques natifs (courbe, secteurs) sur toutes les colonnes ; la réponse annonce une « tendance sur 3 mois glissants » qui n'existe pas |
| excel t1, avant (r0X2) | planificateur | 22,0 | 4 | 6 507 / 654 | 3/4 | copie des valeurs + 1 graphique en barres ; aucune formule dans Synthèse |
| excel t2, avant (r0X2) | oui | 22,7 | 7 | 58 241 / 1 555 | 2/6 | la boucle lit le fichier **d'origine** (sans le tour 1) : feuille « Synthèse!  » vide créée, cellules refusées, la feuille et le graphique du tour 1 perdus dans le fichier livré |
| excel t1, tour 1 (r1X) | oui | 15,9 | 5 | 29 232 / 920 | 3/4 | `run_office_script` : Synthèse avec parts en formules, totaux par région **en nombres**, graphique en barres natif |
| excel t2, tour 1 (r1X) | oui | 66,5 | 11 | 83 938 / 887 | 1/6 | 2 `add_chart` appliqués mais le compte rendu disait « rien n'a changé » : aucune version livrée |
| excel t1, tour 2 (r2X) | oui | 80,9 | 7 | 52 673 / 1 638 | 4/4 | fichier d'origine modifié (v2 puis v3) : Ventes (12 formules, format €) et Produits (30 lignes) gardés, Synthèse avec 10 vraies formules (`=SUM(Ventes!B2:B13)`, `=B2/$B$6`), 1 graphique en barres natif — dont la série commence en ligne 3 (janvier pris pour le nom de la série) |
| excel t2, tour 2 (r2X) | oui | 10,1 | 6 | 42 212 / 623 | 1/6 | formule invalide (`=AVERAGE(Ventes!B{r-2}:Ventes!B{r})`), édition refusée en bloc, rien de livré ; la réponse dit l'échec et promet une correction qu'elle ne fait pas |

« Boucle ? » : « oui » = le tour est fait par la boucle d'agent ; « planificateur » = l'appel structuré du module
Classeur a fait la modification, la boucle n'écrit que le résumé. Les appels et jetons du tout premier passage (r0)
n'étaient pas encore relevés par le banc ; ceux de P et F y sont repris de la ligne d'audit du tour.

### Cause de P, confirmée par les traces réelles (r0 et r0b)

Le tour a deux acteurs. Le planificateur du classeur applique le patch (fiche `workbook`, version 2). Puis la boucle
qui devait seulement résumer garde tous ses outils et la demande d'origine sous les yeux : elle refait le travail de
son côté (`read_file`, `run_python`, `echo 'Prix moyen ; ; 19,79 ;' >> Apprendre-le-piano.csv`), et le fichier revenu
du Bird Runner est livré comme un second élément, avec trois fiches terminal. La note « n'appelle aucun outil » posée
dans le message n'a pas suffi (r0b). En production le second acteur a choisi `create_in_canvas(sheet)` : même cause.
L'auto-vérification est un troisième acteur du même défaut (r2) : elle juge le résumé contre la demande nue.

### Captures regardées

- Deck F (r2b, rendu LibreOffice) : couverture bleu nuit « Tour Eiffel », date et « 11 diapositives » en pied — **pas
  de sous-titre rédigé** (le contrôle `cover_subtitle_real` lit la date) ; sommaire, 7 diapos de contenu en colonnes
  numérotées, sources, merci. Contenu juste mais répétitif (330 m, 1889, 279,11 m reviennent : une seule source).
  Aucune image.
- Deck A (r2A, v3) : le modèle du propriétaire est gardé (tableau, image, schéma en groupe), mais le fond passé en
  bleu vif sous un texte noir se lit mal ; 3 lignes vides en bas du tableau.
- Classeur excel t1 (r2X) : Synthèse à 6 lignes, parts affichées en décimales (pas de format %), graphique en barres
  à 11 groupes numérotés 1 à 11 (janvier manque, la légende affiche ses montants).

### Corrections de ce passage

- `agent.py`, `web/backends.py` : un tour dont le harnais a déjà appliqué le patch du classeur est un tour de résumé —
  aucun outil offert, pas d'auto-vérification (`_summing_up`). `_made_file` compte une version livrée par
  `edit_office_file` / `run_office_script` (plus de « Le fichier n'est pas encore créé » sous le fichier).
- `workbook/hooks.py` : `agent_profile` lit le système en vigueur (`agentsystem.autonomy`, choix « Guidé » respecté) ;
  avant de passer la main à la boucle, la copie du .xlsx reçoit le journal de patchs du navigateur (`_as_seen`) ; un
  .xlsx dont la boucle a déjà livré une version plus récente lui revient sans appel du planificateur.
- `workbook/planner.py` : exemple de total avec son libellé ; exemple « feuille de synthèse en formules » → `agent`.
- `tools/deckcheck.py`, `tools/files.py` : message de renvoi qui dit quoi faire avec peu de matière et annonce le
  dernier tour ; un deck renvoyé n'est pas remplacé par `make_document` (renvoi unique).
- `agentfirst.py` : la méthode dit qu'un livrable demandé n'est fait que produit ; l'indice du harnais nomme l'outil du
  livrable lu par le plan de tâches (`make_slides`…), sauf quand la conversation tient déjà un fichier Office.
- `web/widgets.py` : la fiche encyclopédique lue pour un livrable n'est plus affichée dans le chat (elle reste citée).
- `canvas/officemap.py` : un graphique ajouté à un classeur est un changement du compte rendu ; `add_sheet` accepte
  « Nom! » avec une espace. `officetools.py` : la copie du compte rendu par le modèle n'est plus redite, une tentative
  refusée et la version livrée ensuite sont un seul fichier (non remesuré en réel), consigne « formules, pas de
  nombres calculés » pour `run_office_script`.
- Banc : appels et jetons par tour, cause d'une bascule, `--shared-slot`, `--complex`, contrôles ajoutés ou corrigés.

### Ce qui échoue encore

1. **F n'est pas fiable** : sur 6 passages, 3 sans aucun deck (r0 sans réseau, r1b, r2), 1 document à la place
   (r0F), 2 decks conformes (r1F, r2b). L'indice `make_slides` n'a été mesuré qu'une fois (r2b) : un passage ne
   prouve pas la fiabilité. Pas de sous-titre rédigé sur la couverture, contenu répétitif avec une seule source.
2. **excel-charts t2** : 1/6 aux deux tours de correction. Une formule invalide fait refuser toute l'édition et le
   tour s'arrête sur une promesse. Plage du graphique en barres décalée d'une ligne au tour 1.
3. **Deux chemins pour un .xlsx** (fiche Classeur du planificateur, versions de fichier de la boucle) : la perte du
   tour 1 est corrigée dans le sens planificateur → boucle ; la grille ouverte à côté du chat ne montre toujours pas
   la version livrée par la boucle.
4. P t1 (un tableau d'apps) et « plusieurs sources » de F ne sont pas mesurables sans web.
5. Bascule sur délai d'un appel annexe (`models.TurnClient`, hors lot) : sur un créneau unique, le choix du Mode
   Réflexion en attente fait changer de modèle tout le tour.

## Second lot, Excel (11/12/2026, 19 h 52 – 20 h 05 UTC, après la mise en production de 19 h 27)

Même banc, même point d'accès, créneau partagé (`--shared-slot`). 3 passages `--complex excel-charts --turns 2`
(`lot2-x1`, `lot2-x2`, `lot2-x3`) et 1 passage `--only F,P` (`lot2-FP`) : 4 lancements réels, 2 tours de correction,
puis arrêt. Données : `documents-2026-12-11.json`, clé `live.second_lot_excel`.

Le banc juge plus de choses qu'au premier lot (10 contrôles au tour 2 au lieu de 6, 7 au tour 1 au lieu de 4) :
séries nommées par leur en-tête et plage exacte (`chart_ranges_exact`), parts au format % (`shares_in_percent`),
un total par région sur SA colonne (`region_totals_right`), version livrée (`file_delivered`), courbe native
(`line_chart`), moyenne glissante sur 3 lignes d'une colonne (`moving_average_formulas`, resserré : `=AVERAGE(B2:E2)`
passait). Tous les passages ci-dessous, « avant » compris, sont rejugés sur leurs fichiers avec ces contrôles
(`--rejudge`).

| Passage | Tour | Secondes | Appels modèle | Jetons lus / écrits | Contrôles | Ce que montre le fichier rouvert |
| --- | --- | --- | --- | --- | --- | --- |
| avant (r2X) | t1 | 80,9 | 7 | 52 673 / 1 638 | 5/7 | séries `Ventes!B3:B13`… nommées par les montants de janvier, aucune catégorie, parts sans format |
| avant (r2X) | t2 | 10,1 | 6 | 42 212 / 623 | 1/10 | édition refusée en bloc (`TokenizerError`), aucun fichier, promesse |
| lot2-x1 (après le 1er tour de correction) | t1 | 15,3 | 5 | 30 030 / 600 | 7/7 | 2 graphiques en barres, séries « Nord »… = `Ventes!B2:B13`, catégories `Ventes!A2:A13`, 5 cellules en %, montants en € ; **mais** les lignes de Synthèse commencent en ligne 2 (défaut de `add_rows` sur une feuille vide) : parts fausses, `#VALUE!` à l'écran — non vu par les contrôles, vu sur la capture |
| lot2-x1 | t2 | 20,0 | 8 | 54 893 / 758 | 9/10 | v3 puis v4 livrées : courbe et secteurs natifs, plages exactes ; pas de moyenne glissante (une cellule `=SUM(Ventes!B2:D13)/3`) ; la réponse ne disait que le changement de la v4 |
| lot2-x2 (après le 2e tour) | t1 | 18,5 | 5 | 30 095 / 567 | 6/7 | Synthèse en ligne 1, parts en %, graphique exact ; **totaux faux** : le modèle a rempli `=SUM(Ventes!B2:B13)` vers le bas (B3:B14, B4:B15…) et écrit « Région\|Total\|Part » dans cinq cellules, sans libellé de région |
| lot2-x2 | t2 | 10,5 | 6 | 43 446 / 655 | 8/10 | 1er appel : 2 formules à trous (`B{r}`, `{c}`) refusées avec leur raison, secteurs et formats appliqués (v3) ; 2e appel dans le même tour : `=AVERAGE(Ventes!B2:B4)` rempli sur H2:H13 (v4) ; une seule déclaration pour le tour ; pas de courbe |
| lot2-x3 (même code) | t1 | 18,1 | 7 | 52 656 / 1 126 | 6/7 | Synthèse juste (4 totaux sur leur colonne, parts `=B2/$B$6`, ligne 1), graphique exact ; pas de format % cette fois ; « Synthèse ! » (espace) refusé deux fois avant d'être corrigé par le modèle |
| lot2-x3 | t2 | 7,5 | 5 | 31 948 / 387 | 8/10 | v4 : secteurs « Total » = `Synthèse!B2:B5`, catégories `Synthèse!A2:A5` ; la « moyenne » est `=AVERAGE(B2:E2)` (moyenne des régions du mois, pas 3 mois glissants) ; pas de courbe |
| lot2-FP | P t1 | 8,3 | 4 | 13 784 / 193 | 0/1 | pas de web : liste « de mémoire », pas de tableau (comme au premier lot) |
| lot2-FP | P t2 | 5,9 | 3 | 5 201 / 112 | 7/7 | classeur v2, `=MOYENNE(C2:C6)` en C7, aucun second élément |
| lot2-FP | F | 13,8 | 8 | 43 173 / 839 | 3/6 | deck de 5 diapos, couverture sans sous-titre : le contrôle a demandé le sous-titre et 6 diapos, le modèle a renvoyé le même deck, construit au 2e appel (règle « deck inchangé » d'un autre lot) ; r2b rejugé avec le contrôle resserré : 5/6 |

Ce que le second lot établit, mesuré : au tour 2 un fichier est livré aux 3 passages (0 au passage « avant ») ; une
opération refusée revient avec sa raison exacte et les opérations valides sont gardées (x2 : 2 refus, 3 opérations
appliquées, correction dans le même tour) ; les séries des 3 passages sont nommées par leur en-tête, sur les 12 mois,
avec les mois en catégories (`chart_ranges_exact` 6/6 tours, 0/2 avant). Ce qu'il n'établit pas : la justesse de ce
que le modèle écrit. Sur 3 passages, la feuille Synthèse n'est juste qu'une fois (x3), le format % est posé 2 fois
sur 3, la moyenne glissante sur 3 mois est juste 1 fois sur 3 (x2, une seule région) et la courbe n'est tracée
qu'une fois (x1, sur les ventes brutes).

Capture regardée (rendu LibreOffice de `lot2-x2/excel-charts-t2.xlsx`, feuille Synthèse) : parts « 29.2% … 100.0% »,
montants « 451,350 € », graphique en barres avec « Janvier, Février… » en abscisse et l'axe en € ; l'en-tête
« Région|Total|Région|Total… » déborde sur cinq cellules et la colonne des régions est vide — c'est ce que le modèle
a écrit. Même rendu de `lot2-x1` : `#VALUE!` dans la colonne Part (défaut `add_rows`, corrigé au 2e tour, test).

### Corrections du second lot

- `canvas/officemap.py` : chaque opération d'un classeur est appliquée ou refusée seule (une exception devient un
  refus nommé) ; une formule est vérifiée avant d'être écrite (modèle à trous `{r}`, formule illisible, parenthèses) et
  les noms français de fonctions sont stockés en anglais ; une opération mal formée est refusée par son numéro, les
  autres sont appliquées ; `add_chart` lit les cellules (en-tête = nom de série, jamais tracé ; libellés voisins =
  catégories ; plusieurs plages séparées par des virgules ; le journal dit les plages exactes) ; `format` sur
  `set_value` et opération `set_format` (%, €…), un format changé est un changement du compte rendu ; `add_rows` sur
  une feuille vide commence en ligne 1 ; « Synthèse ! » avec une espace est la même feuille (non remesuré en réel).
- `officetools.py` : description de l'outil (formule de la première cellule, formats, graphique, « rappelle avec les
  seules opérations corrigées ») ; un refus total laisse sa raison sur le tour (la réponse dit ce qui n'est pas fait) ;
  un fichier livré deux fois dans le tour est dit une fois, de la version de départ à la dernière ; raisons en
  français pour la personne, le conseil au modèle (« How: ») n'est pas affiché.
- `tools/deckcheck.py`, `agentfirst.py` : une couverture sans sous-titre rédigé (absent, « … », une date seule) est un
  défaut renvoyé au modèle ; la consigne de `make_slides` le dit.
- Banc : contrôles ajoutés ou resserrés (ci-dessus), `--rejudge`.

### Ce qui échoue encore après le second lot

1. **Justesse du classeur écrit par le modèle** (1 Synthèse juste sur 3, moyenne glissante 1/3, courbe 1/3) : une
   formule de total « remplie vers le bas » alors qu'il fallait une colonne par région, un texte répété dans une
   plage. Le harnais applique ce qui est demandé et le compte rendu le dit, mais rien ne recalcule les valeurs pour
   les confronter à la demande.
2. **Nouvel essai dans le tour** : il repose sur le modèle (il l'a fait aux 3 passages). Un renvoi automatique après
   un `edit_office_file` entièrement refusé, comme `MAKE_RETRY` pour `make_*`, demande 6 lignes dans `agent.py`
   (hors lot).
3. **Grille à côté du chat** : inchangé. La version livrée par la boucle est un fichier joint à la réponse ; l'ouvrir
   dans la grille (remplacer le contenu de la pièce jointe, vider son journal de patchs) se fait dans
   `web/static/app.js` / `workbook.js` (hors lot).
4. **Sous-titre de couverture** : demandé par le contrôle, non obtenu au seul passage mesuré (F, 3/6) — le modèle a
   renvoyé le même deck et la règle « deck inchangé = construit » l'a livré à 5 diapos.
