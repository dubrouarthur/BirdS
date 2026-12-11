# Documents « tout en code » : écarts restants face à Kimi, Qwen Chat et Claude (11/12/2026, soir)

Lecture seule, sans appel au modèle. Références : `docs/measures/documents-2026-12-11.md` (« la mesure »),
`qwenchat.md`, `chat-plan.md`. Kimi et Qwen Chat : résumés de recherche web seulement (kimi.com « Slides », « Docs &
Sheets », VentureBeat sur Qwen Deep Research) ; `www.kimi.com` n'est pas joignable d'ici, rien n'a été lu à la source.
« Essai hors ligne » = script lancé ce soir sur le code courant (fichiers fabriqués, sans modèle). `officemap.py` et
`officetools.py` changent en ce moment (lot Excel) : cités par nom de fonction. Non repris : ce lot (formule refusée
avant écriture, `set_format`, graphiques au second tour), panneau, image, bloc-notes, « reste à faire » de la mesure.

| # | Écart | Taille | Effet pour la personne |
| --- | --- | --- | --- |
| 1 | .xlsx modifié : éléments perdus sans le dire, compte rendu « tout gardé » | S | fichier abîmé, annoncé intact |
| 2 | .docx : modifications suivies, commentaires, contrôles de contenu invisibles | S (lire), M (écrire) | relecture de contrat fausse |
| 3 | `make_slides` : sous-titre, notes, disposition, image jamais proposés au modèle | S | couverture sans sous-titre, decks uniformes |
| 4 | .xlsx après édition : formules sans valeur, jamais évaluées | S–M | totaux vides à l'aperçu, `#DIV/0!` livré |
| 5 | Opérations typées absentes ; script refusé après une lecture web | M | « mets ce chiffre trouvé en graphique » impossible |
| 6 | Aucun contrôle du rendu (contraste, débordement, série du graphique) | M | texte noir sur bleu vif livré |
| 7 | Pas d'aperçu fidèle du vrai fichier ni de ses versions à côté du chat | M–L | télécharger pour voir |
| 8 | PDF en entrée : tableaux aplatis, formulaires non remplis | M | relevé : débit et crédit confondus |
| 9 | .doc / .xls / .ppt : refus puis détour par un PDF | S | 2 étapes de plus, structure perdue |
| 10 | `make_sheet` : une feuille, ni graphique ni synthèse | M | tableau de bord en 2 tours |
| 11 | Rapport de recherche → fichier : découpe mécanique, hors canevas | M | deck sans image ni version |

## 1. .xlsx : pertes silencieuses (S)
- **Les meilleurs** : Kimi Sheets, « vrais classeurs avec formules, tableaux croisés et graphiques » (recherche). Le
  Classeur de Bird sait déjà dire ses pertes : `workbook/model.py:380` (`LOST_KINDS`), `workbook/export.py:137`.
- **Bird** : `edit_office_file` et `run_office_script` passent par `officemap._apply_xlsx` (`load_workbook` puis
  `save`) ; `officemap.facts` ne compte que feuilles, formules, graphiques, fusions, noms, médias, lignes. Essai hors
  ligne (classeur xlsxwriter, une opération `set_value`) : sparkline 1 → 0, zones de texte 2 → 0 ; le compte rendu
  rend 7 lignes « kept: True », aucune perte. La carte ne montre ni mise en forme conditionnelle, ni validation.
- **Changement** : `officemap.facts` / `report` appellent `workbook.model.inventory` + `predicted_losses` : la perte
  est dite dans le résultat de l'outil et sur la fiche `officeedit` (« lost ») ; la ligne de feuille de la carte
  ajoute « 1 mise en forme conditionnelle, 1 validation, tableau T1 ». Fichiers : `officemap.py`, `officetools.py`
  (`preserved_text`). **Mesure** : le classeur d'essai en fixture, pertes nommées 0 → 2. **Risque** : faible.

## 2. .docx : suivi des modifications et commentaires (S pour lire, M pour écrire)
- **Les meilleurs** : Kimi Docs met en avant relecture et commentaires « pour réviser des documents juridiques »
  (résumé de recherche) ; la compétence docx de Claude lit et écrit `w:ins` / `w:del` et les commentaires.
- **Bird** : `officemap._docx_body` ne parcourt que `w:p` et `w:tbl` de premier niveau, `_docx_items` prend
  `Paragraph.text` ; `files._docx` de même (`tools/files.py:177-190`). Essai hors ligne : un .docx avec une
  insertion suivie « Pénalité de 5000 euros », une suppression suivie, un commentaire et un paragraphe dans un
  contrôle de contenu → la carte rend 3 paragraphes, aucun des quatre. `set_text` sur un tel paragraphe réécrit ses
  runs sans savoir qu'une révision y vit.
- **Changement** : (S) carte : texte inséré `{+…+ auteur}`, supprimé `{-…-}`, commentaire `[c3 sur p12, Paul] …`,
  `w:sdt` de niveau bloc et notes de bas de page parcourus ; en-tête « 2 modifications suivies, 1 commentaire ».
  (M) opérations `add_comment {id, text}` (python-docx 1.2 : `add_comment` fonctionne ici), `suggest {id, find,
  replace}` (écrit `w:del` + `w:ins`, auteur « Bird »), `accept_changes` / `reject_changes` ; exemples
  (`scripts/build_office_edit.py`). **Mesure** : 2 cas, « que change la version de Paul ? », « propose tes corrections
  en suivi » (0/2 attendu avant). **Risque** : les `p<n>` bougent si les `sdt` sont comptés : `sdt1.p1` à part.

## 3. `make_slides` : champs acceptés mais jamais montrés (S)
- **Les meilleurs** : Kimi Slides part d'un plan, de modèles et d'images fournis, exporte un .pptx modifiable avec
  graphiques natifs (résumé de recherche).
- **Bird** : le moteur sait une douzaine de dispositions, les notes, l'image par diapo (`office_plan.py:277` : clés
  `notes`, `image`, `layout`, `side`, `chart`) ; le schéma montré n'a que `title` + `bullets`
  (`birds/tools.py:80-98`). `subtitle` et `notes` sont acceptés sans être annoncés (`guard.py:27-29`) ;
  `agentfirst.DECK_OPTIONS` (`:833`) n'ajoute que `theme`, `accent`, `total`. Mesuré : deck F r2b, « pas de
  sous-titre rédigé », 7 diapos « en colonnes numérotées », aucune image (mesure, « Captures regardées »).
- **Changement** : profil agent seulement (le schéma entraîné du 4B ne bouge pas) : `subtitle`, `slides[].notes`,
  `slides[].layout` (auto, table, timeline, compare, quote, chart, image), `slides[].image` (identifiant d'une image
  de la conversation, listée dans la ligne de contexte). `deckcheck.defects` : sous-titre réel, 3 dispositions au
  moins sur 7 diapos. **Mesure** : F, 5 passages : sous-titre rédigé, dispositions distinctes. **Risque** : schéma +600 c.

## 4. .xlsx après édition : formules sans valeur et non évaluées (S–M)
- **Bird** : `_apply_xlsx` écrit la formule (le lot Excel en vérifie la syntaxe : `formula_problem`), sans la porte
  du Classeur (`workbook/ops.py:212`, `gate` : évalue chaque cellule cible) ni `export.write_cached`
  (`export.py:55`). Essai hors ligne sur `ventes-2025.xlsx`, code de ce soir : `=B1/Ventes!Z99/0` accepté ; openpyxl
  n'écrit aucune valeur en cache (la fixture non plus n'en a pas) : `files._xlsx` (lecture `data_only`) rend la
  colonne Total vide pour les 12 mois, comme un aperçu de messagerie ou de téléphone.
- **Changement** : après `apply` et après un script, charger le classeur dans le moteur de calcul, refuser par
  cellule une formule en erreur (« Synthèse!B2 : #DIV/0! ») sans rejeter le reste, écrire les valeurs en cache ; la
  carte rend chaque formule suivie de sa valeur. À terme un seul moteur pour un .xlsx (défaut 3 de la mesure). **Mesure** :
  excel-charts : cellules en erreur livrées, formules sans valeur (100 % aujourd'hui). **Risque** : fonction non
  évaluable par le moteur : laisser sans cache, ne pas refuser. À coordonner avec le lot Excel.

## 5. Opérations manquantes, et le script fermé après une lecture web (M)
- **Bird** : `officemap._FOR` : pas d'image (ajout, remplacement), pas de données d'un graphique pptx, pas de
  déplacement ni de copie de diapo, pas de colonne de tableau, pas de graphique dans un .docx. Le reste passe par
  `run_office_script`, refusé dès qu'un contenu extérieur a été lu dans le tour (`officetools.script`, « scripts are
  not run after it »). « Cherche le chiffre 2025 et ajoute un graphique à ma présentation » n'a aucun chemin.
- **Changement** : `add_picture` / `set_picture {id, image}` (image de la conversation, ré-encodée par
  `office_media.prepare`), `move_slide`, `duplicate_slide`, `add_chart` natif pour pptx et docx (données en
  arguments), `set_chart_data`. **Mesure** : 4 cas, dont un après `web_search`. **Risque** : description déjà longue.

## 6. Contrôle du rendu avant de livrer (M)
- **Les meilleurs** : la compétence pptx de Claude convertit en images et regarde chaque diapo avant de rendre.
- **Bird** : `officecode.validate` (`:136`) = « s'ouvre, se lit » ; `deckcheck` ne lit que le texte. Mesuré : deck A
  r2A, « fond bleu vif sous un texte noir se lit mal » ; excel r2X, série du graphique décalée d'une ligne.
- **Changement** : contrôles déterministes du fichier produit, rendus comme défauts : contraste texte / fond (4,5:1,
  `tokens.contrast`), texte hors cadre (`office_deck._fit_size`), nom de série numérique. **Mesure** : A rejouée.

## 7. Aperçu fidèle et versions à côté du chat (M–L)
- **Les meilleurs** : Qwen ouvre le rapport « façon PDF » dans le volet droit (VentureBeat) ; Kimi Sheets s'aperçoit
  en ligne avant téléchargement.
- **Bird** : pièce jointe binaire = une phrase (`conversation.js:149-160`) ; fichier modifié = liste de changements
  (`officeedit.js`), sans image de page ; l'aperçu dessiné (`previews.js`) ne vaut que pour les fichiers bâtis par Bird.
- **Changement** : travaux `office_to_pdf` + `pdf_to_images` existants (`filejobs.py:50-67` ; LibreOffice est sur le
  Runner, `deploy/runner/Dockerfile:18`) lancés après la réponse sur chaque version, 12 pages au plus ; volet
  « fichier » : pages, sélecteur v1…vN, avant / après, téléchargements (.pptx, .docx, .xlsx, PDF).
  **Mesure** : secondes jusqu'à la première page ; parcours A, téléchargements nécessaires pour voir (1 → 0).
  **Risque** : charge du Runner (5 à 15 s par rendu) ; polices absentes, rendu différent de Word, à dire.

## 8 à 11
- **8. PDF (M)** : `pdf_pages` = `pypdf.extract_text` (`tools/files.py:61-75`). Essai hors ligne, relevé à 5
  colonnes : « Loyer novembre 850,00 1 240,50 » et « Salaire 2 300,00 3 540,50 », débit et crédit indiscernables
  (au plan : `ROADMAP.md:124`). Colonnes reconstruites par positions (pypdfium2 est installé), « a | b |  | d » sous
  « [page 3, tableau 1] », travaux `pdf_tables_to_xlsx`, `pdf_fill_form`. Mesure : 3 PDF, cellules justes.
- **9. Anciens formats (S)** : `read_file` refuse et renvoie vers `office_to_pdf` (`tools/files.py:422-426`,
  `runner.py:63`). Convertir sur le Runner en .docx / .xlsx / .pptx (version 1), puis la carte. Mesure : étapes.
- **10. `make_sheet` (M)** : une feuille, colonnes et lignes (`tools.py:120-132`, `office.py:2111`). Mesuré : excel t1
  r0X, « copie des valeurs, ni total par région, ni graphique » (2/4). Profil agent : `sheets[]`, `charts[]`,
  `summary {by, values, agg}` bâtis par les opérations du Classeur (`to_table`, `cond_format`, `write_query`,
  `add_chart` : `ops.py:45-71`). Mesure : « budget avec synthèse et graphique » en un tour.
- **11. Recherche → livrable (M)** : `research.js:803-826` prend 5 phrases par diapo coupées à 220 caractères, 8
  sections, et télécharge par `/api/tool` (`:831-850`) : pas de canevas, pas de version, `figures` jamais en
  graphique, pas de `deckcheck`. Bouton « Créer » au plan (`chat-plan.md:281-287`) : y passer `figures` en séries
  sourcées, ouvrir dans le canevas.

Jeu d'évaluation : `evals/office_edit/cases.json` (9 sessions) n'a ni PDF, ni suivi des modifications, ni sparkline,
ni ancien format, ni image à placer : chaque écart apporte sa fixture et son cas.
