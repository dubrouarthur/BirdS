# Présentations et documents : qualité des livrables (04/12/2026)

Audit du 04/12/2026 (« Fais une présentation sur la Boulogne (rivière) » en production, puis quatre autres demandes) :
« [1] » partout et des « [ ] » vides, adresses brutes sur la diapositive Sources, les cinq mêmes faits sur huit
diapositives, des chiffres clés sans chiffre (« 1 · Elle alimente le lac [ ] »), les consignes du prompt recopiées
(« citer la source par son numéro entre crochets »), Boulogne-sur-Mer et un tableau du Mont-Saint-Michel pour une
rivière, des crédits « Lac_de_Grand-Lieu.jpg: Pymouss derivative work: F. Lamiot (talk) » coupés au milieu de la
licence, des étapes, comparaisons et cartes perdues dans le document et le .docx.

## Banc fixe

`scripts/deck_quality_bench.py` (hors ligne, sans modèle) : 5 cas figés dans `evals/decks/quality_cases.json`
(boulogne, ventes, bastille en présentation ; télétravail, séminaire en document). Chaque cas passe par le vrai
`/api/chat` (plan → recherche → rédaction → `check` → citations → mises en page → exports .pptx / .docx) avec les
sorties du modèle et les résultats d'outils tels que vus en production (crédits d'images compris). Il compte ce qui se
voit sur les livrables :

| Mesure | Ce qui est compté | Avant | Après |
|---|---|---:|---:|
| `markers` | « [n] » dans le texte d'une diapositive qui ne cite qu'une source | 34 | 0 |
| `empty_cites` | « [ ] » vides | 2 | 0 |
| `raw_urls` | adresses `http…` écrites sur une diapositive | 3 | 0 |
| `repeated` | un même fait sur deux diapositives (mêmes mots ≥ 70 %, mêmes chiffres) | 26 | 0 |
| `kpi_no_figure` | chiffre clé sans vrai chiffre (texte, année, numéro de citation) | 4 | 0 |
| `echo` | consigne du prompt ou intention du plan recopiée | 4 | 0 |
| `dup_titles` | deux diapositives de suite au même titre (découpe) | 1 | 0 |
| `off_topic` | image d'un homonyme ou hors sujet | 2 | 0 |
| `raw_credits` | crédit avec nom de fichier, « (talk) », « derivative work » | 1 | 0 |
| `lost_parts` | partie du document absente du .docx | 1 | 0 |
| `cut_credits` | crédit coupé dans le .pptx | 0 | 0 |
| `links` | liens cliquables dans les .pptx / .docx | 8 | 29 |
| `footnotes` | vraies notes de bas de page Word | 0 | 3 |
| `made` | livrables produits | 5 | 5 |
| `slides` | diapositives et sections (cas cumulés) | 30 | 24 |

Moins de diapositives : les répétitions et les diapositives vides d'échos sont retirées ; la Boulogne passe de
9 diapositives (dont 4 redites) à 5 (4 de contenu + Sources), la Bastille de 7 à 5, ventes et documents inchangés. Fichiers :
`deck-quality-2026-12-04-before.json` (HEAD c54dc96, même banc) et `deck-quality-2026-12-04-after.json`.

Banc des déclenchements (`scripts/trigger_bench.py`) : 14 691 / 14 691 avant, 14 703 / 14 703 après (famille ajoutée
`canvas_pasted_content`, 12 cas : un texte collé après « à partir de ce texte : » est du contenu, jamais une
modification ni une demande de module ; les vraies modifications restent des modifications).

## Ce qui a changé

- **Citations** (`citations.attach`) : renumérotées, « [ ] » et doublons retirés ; une diapositive qui ne cite qu'une
  source perd ses marques, la source va dans son pied (« Source : Wikipédia · CC BY-SA 4.0 », lien) ; sinon des
  pastilles (`.cv-cite`, infobulle, lien) dans l'aperçu, un exposant accentué dans le .pptx, un exposant dans le .docx.
  `doc.sources` (titre, site, licence, adresse http(s) validée) ; Wikidata fusionne avec sa page Wikipédia.
- **Diapositive Sources** (`role: "sources"`) : une ligne numérotée par source (titre, site · licence, lien court),
  puis « Crédits photos » ; jamais d'adresse brute. Dans le .pptx, `draw_sources` avec liens natifs.
- **Un fait une fois** (`progressive.dedupe_across`) : un même point reste sur la diapositive dont le titre en parle
  le plus ; un autre chiffre est un autre fait. Les lignes de la fiche de recherche sont réparties entre les
  diapositives (`grounding.assign_lines`), et le plan est plafonné à ce que la fiche peut nourrir
  (`evidence_cap`) quand la demande ne fixe pas de nombre.
- **Chiffres clés** (`dsl.figure_ok`, `settle_kpi`) : un chiffre clé est un vrai chiffre ; le reste devient un point
  (« Pays : France », « 1789 : année de la prise »), marques conservées.
- **Écho** (`drop_echo`) : une consigne (forme d'instruction, ou triplets de mots du prompt) ou une intention du plan
  n'arrive jamais sur la page ; l'intention ne remplit plus une diapositive vide.
- **Images** (`images.subject_terms`, `on_subject`) : la couverture et toute requête qui nomme le sujet sont ancrées
  sur la fiche ; un homonyme (« Boulogne-sur-Mer », « Hotel Christol, Boulogne Art ») ou une image sans mot
  distinctif pour un sujet qualifié (« (rivière) ») est refusé : pas d'image plutôt qu'une fausse.
- **Crédits** (`images.tidy_credit`) : « Pymouss, F. Lamiot — CC BY-SA 3.0 — Wikimedia Commons » ; une ligne de 8 pt
  liée dans le .pptx, raccourcie par l'auteur, jamais au milieu de la licence ; sur une diapositive étroite (≤ 480 px)
  le crédit passe dans un bouton ⓘ.
- **Documents** : étapes (liste numérotée), comparaison (tableau) et cartes (liste de définitions) dans l'aperçu et le
  .docx ; les sources sont de vraies notes Word (`w:footnoteReference`, `footnotes.xml`, lien) et la liste finale
  s'intitule « Sources » avec ses liens.
- **Découpe** : la seconde moitié d'une diapositive découpée a son titre (« Bassin de la Loire : les étapes »).
- **Chiffres calculés** (`crew_checks.derived_figures`) : somme, moyenne, extrêmes, écart et croissance des tableaux
  de la demande comptent comme chiffres permis (« 1 895 k€ », « +29 % »).
- **Texte collé** (`router.own_words`) : « à partir de ce texte / ces notes / mon brouillon : … », « from these
  notes: … » : ce qui suit est le contenu.
- **Cartes** : plus de pastille d'initiale (aperçu et .pptx), un liseré d'accent ; `draw_figure` garde sa moitié
  quand du texte est à droite.

## Limites

- Le banc rejoue des sorties de modèle figées : il mesure le harnais et le rendu, pas la rédaction du modèle (les
  évaluations live restent à refaire après le prochain entraînement).
- Pas d'audit des faits d'un document écrit depuis des notes collées au-delà des chiffres (somme, moyenne, croissance
  vérifiées ; une affirmation non chiffrée n'est pas confrontée aux notes).
- Une image refusée laisse l'emplacement « Image à ajouter » dans l'aperçu (la personne cherche ou importe) ; le
  .pptx dessine alors la diapositive sans image (plus de panneau vide).
- Les images du banc sont des fichiers de démonstration sous les titres et crédits vus en production : le banc
  vérifie l'ancrage par le titre, pas le contenu de l'image.
- Dans le .pptx, les liens prennent la couleur de lien du thème Office (LibreOffice les souligne en bleu).

## Deuxième passe (revue, 04/12/2026)

Corrections après revue : banc étendu à 7 cas (`distance` : trois sources web, pastilles et diapositive « À retenir » ;
`loire_en` : entité en anglais) et à de nouvelles mesures (`near_repeats` : points proches, racines de 5 lettres
≥ 50 % ; `one_point` : diapositive de contenu à un seul point ; `lost` : diapositive prévue par le plan et
disparue ; `images` ; `chips` : pastilles). `deck-quality-2026-12-04-after.json` est remplacé par cette mesure.

| Cas | Diapositives | Défauts (11 compteurs) | links | footnotes | near_repeats | one_point | lost | images | chips |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| boulogne | 2 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| ventes | 6 | 0 | 1 | 0 | 2 | 0 | 0 | 1 | 0 |
| teletravail | 4 | 0 | 10 | 3 | 0 | 0 | 0 | 0 | 0 |
| bastille | 5 | 0 | 8 | 0 | 2 | 1 | 2 | 1 | 0 |
| seminaire | 4 | 0 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| distance | 5 | 0 | 8 | 0 | 1 | 0 | 0 | 1 | 15 |
| loire_en | 4 | 0 | 7 | 0 | 0 | 0 | 0 | 1 | 0 |
| **Total** | **30** | **0** | **41** | **3** | **5** | **1** | **2** | **4** | **15** |

Ce qui a changé :

- **Sources après une modification** : `citations.refresh` termine chaque tour de modification (`patch.apply_all`) :
  marques inconnues retirées, diapositive Sources reconstruite depuis `doc.sources`, pied « Source : … » gardé quand
  un point réécrit dit la même chose (`_carry_sources`) ; la vue du modèle (`dsl.to_dsl(ids=True)`) remet les
  « [n] » pour qu'il les conserve ; une traduction garde la diapositive Sources.
- **Pied de source** seulement quand chaque point est cité ; Wikidata fusionne avec Wikipédia seulement pour le même
  sujet (licence « CC BY-SA 4.0 · données CC0 »).
- **Longues listes** : 6 sources par diapositive, « Sources (suite) », plages `range` dans l'aperçu (`ol start`) et
  le .pptx ; crédits photos sur la dernière seulement (8 au plus, puis « + n autres dans les notes »).
- **Écho** : le texte de la personne (notes collées) n'est jamais un écho ; une ligne en forme de consigne n'est
  retirée que si elle reprend le prompt ou le plan.
- **Doublons** : deux chiffres différents restent deux faits ; la récapitulation (« À retenir ») et les éléments
  répétés par la personne ne sont pas dédoublonnés ; une diapositive d'un seul point cité rejoint sa voisine
  (`merge_thin`, recherches seulement).
- **Images** : sujet nom commun non ancré ; correspondance déterministe (nom de famille d'une personne, tous les mots
  d'une forme FR ou EN), stable quel que soit `PYTHONHASHSEED`.
- **Fiche** : les faits déjà dits par le résumé ne sont pas répétés ; une fiche maigre lit l'article une fois
  (`STUB_LINES`).
- **Word** : appel de note `customMarkFollows` (numéro identique à la liste Sources).
- **Interface** : pastilles lisibles en sombre, liens et pastilles cliquables sans entrer en édition, lecteur
  d'écran (« source n »), pas de menu de mise en page ni de « Demander à Bird » sur Sources, « Image : … ».
- **Chiffres calculés** limités aux tableaux Markdown (total, moyenne, extrêmes, écart, croissance).

Restes mesurés : la Bastille garde une diapositive d'un seul point (« La forteresse », mise en page image, image
refusée faute de correspondance) et perd 2 diapositives prévues (fiche trop courte, réparties) ; `near_repeats` = 5
(paraphrases sous le seuil de 0,7, comme « 22 % des salariés » sur deux diapositives de « distance »).
Banc des déclenchements : 14 703 / 14 703.

