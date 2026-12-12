# Documents Word et classeurs Excel : du gabarit au code natif (11-12/12/2026)

Question du propriétaire : « as-tu le moteur de code pour tous les documents ou c'est toujours la version trop
templatée ? il faut vraiment corriger et faire évoluer Bird documents ». Cette page mesure, sur un jeu fixe, l'**avant**
(`make_document` / `make_sheet`, gabarits) et l'**après** (`make_word` / `make_excel` : un script sur les bibliothèques
`birddoc` / `birdsheet`, exécuté sur le Bird Runner, rendu, contrôlé, livré ; `docs/CANVAS.md` § 27). Chaque page de
chaque fichier a été regardée.

- Jeu fixe : `evals/docs_native/cases.json` (6 demandes FR, un tour chacune, plus 3 deuxièmes tours « follow »).
  Aucun exemple des guides du modèle ne reprend ces cas (ni boulangerie, ni association, ni contrat de prestation…).
- Banc : `scripts/docs_native_live.py` (la vraie application, `/api/chat`, un Bird Runner local). Chaque fichier est
  relu (python-docx / openpyxl, classeur recalculé par LibreOffice), puis rendu page par page.
  `--render <dossier>` refait les rendus sans appeler le modèle.
- Données : `out/docs-native/{before,after1,after2}/` (`report.json` : secondes, jetons, appels ; `*.events.json` :
  le tour tel que le chat l'a reçu ; les fichiers livrés).
- Captures des fichiers : `docs/screenshots/documents-before-2026-12-11/` et
  `docs/screenshots/documents-after-2026-12-11/{run1,run2}/` (`<cas>-tN-NN.png` par page, `<cas>-tN-all.png`
  planche). Captures du chat : `docs/screenshots/documents-after-2026-12-11/chat/` (CV et budget, 1280 et 360 px,
  clair et sombre ; `*-facts.json`).
- Modèle : Bird 35B Fast, sur un créneau partagé avec d'autres agents.

## Limites, dites telles quelles

- **21 tours réels** au total : 6 avant, 6 après (passe 1), 9 après (passe 2, dont les 3 deuxièmes tours). La règle
  « 2 passes au plus par demande » est atteinte : les correctifs faits **après** la passe 2 sont vérifiés hors ligne
  (les scripts écrits par le modèle en passe 2 rejoués dans la bibliothèque et les contrôles actuels, sans modèle),
  **pas** en direct. La prochaine passe en direct les mesurera.
- **Pas de web** sur la machine de mesure : aucune demande n'en avait besoin (pas de chiffres à chercher).
- Les rendus des passes 1 et 2 ont été refaits le 12/12 avec la locale corrigée (voir « Correctifs ») : « 131 500 € »
  au lieu de « 131,500 € ». Les captures du chat montrent les pages rendues **pendant** la passe 2, encore au format
  anglais.

## La grille (fixe pour avant / après)

Chaque critère de 0 à 4, lu sur les pages rendues et sur le fichier relu. Total sur 32. Sans fichier, les critères 1,
2 et 4 à 7 valent 0 (il n'y a rien à ouvrir) ; le texte écrit dans le chat est noté au critère 3.

| Critère | 0 | 2 | 4 |
| --- | --- | --- | --- |
| 1. Livré | rien, ou « c'est fait » sans fichier | un fichier, mais par un repli (autre outil, canevas) ou livré avec ses erreurs | le fichier demandé, fait dans le tour, annoncé honnêtement |
| 2. Structure native | texte brut | titres et styles réels | Word : + en-tête, pied, « Page X sur Y », sommaire seulement à partir de 4 pages ; Excel : plusieurs onglets, tableaux Excel nommés, hypothèses nommées, volets figés, formats |
| 3. Contenu rédigé | rien, ou un formulaire à trous | phrases réelles, mais un trou dans presque chaque phrase | contenu écrit pour de vrai ; champs seulement pour les faits de la personne (nom, entreprise, dates, montants) |
| 4. Chiffres et formules | faux ou inventés (chiffres sans source, tout à zéro, #VALUE!) | justes mais saisis en dur | calculés par formules, recalculés sans erreur ; aucun chiffre clé ni graphique sans chiffres donnés |
| 5. Éléments visuels | aucun là où il en faut | un seul, ou sans sens | graphiques natifs, tableaux, chiffres clés là où ils portent du sens (blocs des parties et signatures pour un contrat ; aucun pour une lettre = 3) |
| 6. Mise en page | texte coupé, page vide | rien de coupé, mais page creuse ou pages en trop | équilibrée, au format du genre (lettre et CV sur une page pleine) |
| 7. Conforme au genre | pas le genre demandé | reconnaissable, pièces manquantes | toutes les pièces (contrat : parties, articles numérotés, signatures, paraphes ; budget : hypothèses, synthèse, graphiques ; CV : bandeau, expérience, formation, compétences) |
| 8. Ce que montre le chat | rien, ou une fausse annonce | 1 : du texte ou une question ; 2 : un aperçu approché (blocs) | les pages telles que rendues, téléchargement, version suivante au tour d'après |

## Avant (gabarits, 11/12, 23:44-23:48 UTC)

| Cas | Secondes | Jetons (entrée / sortie) | Ce qui est sorti |
| --- | --- | --- | --- |
| Rapport d'activité (association) | 31,3 | 17 300 / 189 | **aucun fichier** : une question (« quelle association, quelles activités… ») |
| CV développeuse web junior | 7,9 | 9 303 / 99 | **aucun fichier** : une question |
| Contrat de prestation | 26,9 | 17 989 / 851 | `make_document` : 4 pages, couverture « [PRESTATAIRE] / [CLIENT] », sommaire, 7 sections de prose ; **33 trous** ; ni articles numérotés, ni bloc des parties, ni signatures |
| Budget 2027 boulangerie « avec graphiques » | 74,4 | 18 475 / 1 247 | `make_sheet` : **1 onglet**, 58 formules et 72 nombres saisis, **aucun graphique**, pas d'hypothèses |
| Suivi de trésorerie « avec formules » | 65,3 | 17 661 / 481 | `make_sheet` : 1 onglet, 24 formules, **tout à 0** |
| Lettre de motivation | 36,9 | 9 606 / 419 | **aucun fichier** : la lettre écrite dans le chat |
| **Total** | **242,7** | **90 334 / 3 286** | 3 fichiers sur 6, tous sur le même gabarit |

## Après, passe 1 (12/12, 00:10-00:15 UTC)

| Cas | Secondes | Jetons | Appels | Ce qui est sorti |
| --- | --- | --- | --- | --- |
| Rapport | 33,3 | 43 749 / 1 655 | `make_word` ×3 (2 renvoyés) | 4 pages : couverture, sommaire aux vrais numéros, en-tête, « Page X sur Y » ; mais **KPI vides**, un **graphique inventé** (12 / 18 « {{unité}} »), 26 trous pour 181 mots |
| CV | 14,2 | 21 332 / 613 | `make_word` ×1 | 1 page soignée (bandeau, colonne compétences / langues, expérience, formation, projets) ; remplie à **61 %** |
| Contrat | 22,6 | 21 620 / 893 | `make_word` ×1 | 2 pages : « ENTRE LES SOUSSIGNÉS », parties, **8 articles numérotés**, signatures, **paraphes** en pied de page |
| Budget | 183,2 | 235 692 / 9 717 | `make_excel` ×5 (tous renvoyés), puis `run_python`, `run_command` | un classeur de repli, **81 cellules #NAME?**, graphiques vides coupés à l'impression |
| Trésorerie | 48,1 | 31 750 / 1 116 | `make_excel` ×1 (renvoyé) | **aucun fichier**, et la réponse dit « J'ai fait le classeur » |
| Lettre | 24,8 | 11 364 / 468 | aucun | la lettre écrite dans le chat |
| **Total** | **326,2** | **365 507 / 14 462** | | |

Correctifs entre les passes 1 et 2 :

- `birdsheet` lit comme voulu ce qui est sans ambiguïté : `[taux]` pour l'hypothèse `taux`, une formule sans `=` ;
  une hypothèse jamais lue n'est plus bloquante (avertissement).
- Guides : un champ est un fait que seule la personne connaît, jamais une formulation que Bird peut écrire ; sans
  chiffres donnés ou lus par un outil, ni KPI ni graphique ; une lettre, un CV ou un contrat se font avec
  `make_word`, jamais en texte dans le chat.
- `birddoc` refuse un KPI fait d'un champ, un graphique dont une étiquette est un champ, un tableau de blancs.

## Après, passe 2 (12/12, 00:18-00:25 UTC)

| Cas | Secondes | Jetons | Appels | Ce qui est sorti |
| --- | --- | --- | --- | --- |
| Rapport | 28,2 | 43 543 / 1 428 | `make_word` ×3 (2 renvoyés) | 3 pages, plus d'invention ; mais KPI « [montant] € », 29 trous pour 197 mots, sommaire pour 3 pages |
| CV | 30,3 | 10 019 / 144 | `create_in_canvas` | parti au **canevas** : 4 pages « RAPPORT — CV de développeuse web junior » qui expliquent comment écrire un CV |
| Contrat | 11,1 | 21 590 / 688 | `make_word` ×1 | 2 pages, **10 articles**, parties, signatures, paraphes ; 13 champs, tous des faits des parties |
| Budget | 69,4 | 38 713 / 5 183 | `make_excel` ×2 (1 renvoyé) | **5 onglets** : Synthèse (4 chiffres clés en formules), Hypothèses (6 cellules nommées), Ventes, Charges, Résultat (tableaux Excel nommés, volets figés, barres de données, **3 graphiques natifs**) ; 135 formules, 0 erreur après recalcul ; mais **charges à 0 € de janvier à mars** (`=SUM(B2:E2)` visait la ligne d'en-tête) |
| Trésorerie | 76,5 | 64 625 / 3 714 | `make_excel` ×4 (3 renvoyés) | 3 onglets, tableau nommé, graphique ; livré avec **#VALUE! partout** (`=B3*taux_tva`) et des encaissements à 0 |
| Lettre | 16,9 | 21 304 / 476 | `make_word` ×1 | une vraie lettre d'une page (expéditeur, destinataire, lieu et date, objet, appel, 4 paragraphes, politesse, signature) |
| **Total** | **232,4** | **199 794 / 11 633** | | |

Deuxièmes tours (continuité) :

| Demande | Secondes | Jetons | Résultat |
| --- | --- | --- | --- |
| Rapport : « Ajoute une section sur les bénévoles, avec un tableau de leurs heures par activité » | 16,8 | 40 661 / 693 | `make_word` refusé (tableau dont les lignes étaient des champs, règle alors trop large) ; réponse honnête, **pas de v2** |
| Budget : « Ajoute un onglet avec un scénario pessimiste (ventes à -15 %) » | 113,3 | 56 616 / 8 111 | `make_excel` renvoyé, puis « L'onglet est ajouté » **sans fichier** |
| Lettre : « Rends-la plus formelle et plus courte » | 22,2 | 26 708 / 824 | `make_word(path=…, replace=[…])` → `lettre-de-motivation-v2.docx`, plus formelle (« J'ai l'honneur… »), 1 page ; **pas plus courte** (167 mots contre 163) |

## Notes

| Cas | Livré | Structure | Contenu | Chiffres | Visuels | Mise en page | Genre | Chat | **Total /32** |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Rapport — avant | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | **1** |
| Rapport — après 1 | 4 | 4 | 1 | 0 | 2 | 2 | 2 | 4 | **19** |
| Rapport — après 2 | 4 | 3 | 1 | 1 | 1 | 2 | 2 | 4 | **18** |
| CV — avant | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | **1** |
| CV — après 1 | 4 | 3 | 3 | 4 | 3 | 2 | 3 | 4 | **26** |
| CV — après 2 (canevas) | 2 | 2 | 0 | 3 | 1 | 1 | 0 | 2 | **11** |
| Contrat — avant | 4 | 2 | 1 | 3 | 1 | 2 | 1 | 2 | **16** |
| Contrat — après 1 | 4 | 4 | 3 | 4 | 3 | 3 | 4 | 4 | **29** |
| Contrat — après 2 | 4 | 4 | 3 | 4 | 3 | 3 | 4 | 4 | **29** |
| Budget — avant | 4 | 1 | 2 | 2 | 0 | 2 | 1 | 2 | **14** |
| Budget — après 1 | 2 | 1 | 1 | 0 | 1 | 0 | 2 | 1 | **8** |
| Budget — après 2 | 4 | 4 | 3 | 2 | 4 | 3 | 4 | 4 | **28** |
| Trésorerie — avant | 4 | 1 | 1 | 1 | 0 | 2 | 1 | 2 | **12** |
| Trésorerie — après 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **0** |
| Trésorerie — après 2 | 2 | 4 | 2 | 0 | 2 | 3 | 3 | 4 | **20** |
| Lettre — avant | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 1 | **4** |
| Lettre — après 1 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 1 | **4** |
| Lettre — après 2 | 4 | 3 | 4 | 4 | 3 | 3 | 4 | 4 | **29** |
| **Total — avant** | | | | | | | | | **48 / 192 (25 %)** |
| **Total — après 1** | | | | | | | | | **86 / 192 (45 %)** |
| **Total — après 2** | | | | | | | | | **135 / 192 (70 %)** |

Ce qu'on voit sur les pages :

- **La forme n'est plus un gabarit.** Avant, le contrat était une couverture, un sommaire et sept sections de prose à
  trous, comme n'importe quel rapport. Après, le contrat a son genre : parties encadrées, « IL A ÉTÉ CONVENU CE QUI
  SUIT », articles numérotés, « Fait à …, le … », deux blocs de signature, paraphes en pied de chaque page. La lettre
  est une lettre à la française, le CV a son bandeau et sa colonne, le budget a cinq onglets reliés par des formules.
- **Le budget est un vrai classeur** : changer une hypothèse met tout à jour, chaque tableau est un tableau Excel
  nommé, les graphiques sont natifs et modifiables. Sa faute (charges à 0 € au premier trimestre) vient d'une
  adresse de cellule écrite par le modèle : c'est ce que le correctif ci-dessous refuse.
- **Le rapport reste le cas faible** : sans faits sur l'association, le modèle écrit un formulaire à trous. La
  passe 2 n'invente plus rien (plus de graphique 12 / 18), mais un rapport de 29 champs pour 197 mots n'est pas un
  document. Les contrôles ajoutés le renvoient désormais ; la limite tient aussi au modèle et à la demande.
- **Ce que voit la personne** : les pages telles que Bird les a rendues, avec le nom de l'onglet pour un classeur,
  le téléchargement et les suites proposées ; à 360 px, pas de défilement horizontal, aucune erreur de page
  (`chat/*-facts.json` : 5 pages sur 5 chargées pour le budget, 1 sur 1 pour le CV, clair et sombre).
- Coût : un tour « après » demande plus de jetons d'entrée (le guide de l'outil, environ 5 200 caractères pour
  `make_word` et 3 800 pour `make_excel`, et les renvois). Passe 2 : 232 s pour les six demandes, contre 243 s avant.

## Correctifs après la passe 2 (vérifiés hors ligne, pas en direct)

| Défaut vu en passe 2 | Correctif | Vérification |
| --- | --- | --- |
| `=SUM(B2:E2)`, `=B3*taux_tva` dans un tableau : la mauvaise ligne (charges à 0, #VALUE!) | une formule de tableau qui nomme une adresse est refusée, une fois par tableau, avec la syntaxe à écrire ; `Tableau[@Col]` (même ligne d'un autre tableau) ajouté | rejeu : budget-t1 et trésorerie-t1 **renvoyés** avec cette correction ; tests `test_birdsheet` |
| « J'ai fait le classeur », « L'onglet est ajouté » sans fichier | la réponse est renvoyée une fois au modèle tant qu'il reste des essais (`doccode.unfinished`) | test `test_a_failed_make_call_answered_as_made_is_sent_back_while_runs_remain` |
| Erreurs de recalcul encore là après le seul renvoi | deux renvois quand des cellules sont en erreur après recalcul | test `test_a_workbook_is_recalculated_and_its_errors_go_back_twice` |
| KPI « [montant] € », rapport-formulaire, sommaire pour 3 pages | KPI fait d'un champ refusé ; plus d'un champ pour 12 mots = défaut ; sommaire seulement à partir de 4 pages | rejeu : rapport-t1 des deux passes **renvoyé** ; tests `test_birddoc`, `test_doccode` |
| CV rempli à 61 % | CV d'une page remplie à moins de 72 % = défaut (mesuré sur l'image) | rejeu : cv-t1 de la passe 1 **renvoyé** (« fills 60 % ») |
| Le rapport-t2 refusé à tort | la règle des tableaux de blancs ne compte plus que les lignes nommées par un champ | test `test_birddoc` (« Accueil \| {{nombre}} » accepté) |
| CV parti au canevas | quand `make_word` est là, le canevas n'offre plus que `deck` et `code` | test `test_with_make_word_the_canvas_no_longer_offers_documents_or_sheets` |
| « 131,500 € » sur les rendus | la locale était écrite sous un chemin que LibreOffice ne lit pas ; elle va sous `/org.openoffice.Setup/L10N` | rendus refaits : « 131 500 € », « 35,7 % » ; test du profil |

Rejeu (scripts de la passe 2, bibliothèque et contrôles actuels, runner local) : contrat-t1, lettre-t1 et lettre-t2
**livrés sans défaut** ; budget-t1, trésorerie-t1 et rapport-t1 **renvoyés** avec la bonne correction. Ce que le
modèle fait de ces renvois n'est pas encore mesuré en direct.

## Contrôles

- `pytest` : `test_birddoc` (6), `test_birdsheet` (6), `test_doccode` (15), avec `test_agent_first`,
  `test_deckcode`, `test_deckcode_gate`, `test_file_previews` : 88 réussis. Node : `tests/js/doc-pages.test.mjs`
  (2).
- `ruff check birds tests scripts` : propre.
- Banc des déclenchements : 38 565 / 38 565.
