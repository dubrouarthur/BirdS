# Outils de conception plus souples — mesure du 03/12/2026

Changement : jetons de design (une source pour les cinq thèmes, la charte de l'utilisateur et chaque export),
EditIntent (le modèle dit quoi dans un JSON court validé, le code fait la retouche), registre des composants, sections
de document en deux colonnes, composants du kit sur les retouches de site, démo scriptée de ces retouches.
Description : `docs/DESIGN_TOOLS.md`. « Avant » : 89a9d9d ; « après » : cette branche.

Point d'accès du modèle en pause : **mesures hors ligne** (règles d'EditIntent à la place de la réponse du modèle,
celle-ci passant par la même validation `intent.check`). La mesure en direct d'EditIntent (sous-ensemble de 40 cas) et
de la phrase du routeur reste à faire quand le point d'accès répond.

## Banc `scripts/bench_design_flex.py` (hors ligne)

Fichiers : `design-flex-2026-12-03-before.json`, `design-flex-2026-12-03-after.json`.

| Jeu | Mesure | Avant | Après |
| --- | --- | --- | --- |
| A. Routage (99 cas FR/EN, `design_edit_cases.json`) | demandes traitées comme attendu | 7/77 | **79/79** |
| | atteignent le canevas | 44/77 | **79/79** |
| | les 26 demandes ratées de l'audit | 3/26 | **26/26** |
| | fausses retouches sur les 20 négatifs | 0/20 | 0/20 |
| B. EditIntent (80 intentions de référence) | action exacte | — (n'existait pas) | 80/80 |
| | id du bloc visé | — | 30/30 |
| | composant / mise en page | — | 23/23 · 13/13 |
| | style (F1) | — | 1,0 |
| | `other` sur des demandes de design (alerte > 10 %) | — | 0/68 |
| | hex ou police inventés écartés (sorties scriptées) | — | 8/8 |
| C. Jetons (5 préréglages + 3 chartes × aperçu, pptx, docx, zip) | couleur et police identiques partout | 4 copies à la main | **32/32** |
| | contraste AA des chartes utilisateur | — | 12/12 |
| | contraste des préréglages (gardés à l'octet près) | 16/20 | 16/20 (inchangés, notés) |
| D. Replis (20 directives inconnues) | blocs vides | 0 | 0 |
| | bon composant de repli | 6/12 | **12/12** |
| | chiffres non sourcés montrés comme des faits | 0 | 0 |
| E. Sites (9 « ajoute une section X » sur 3 pages de kit) | composant du kit montré au modèle | 0/9 | **9/9** |
| Latence | actions faites par le code, p50 / p95 | — | 0,5 ms / 1,0 ms |

Les 4 paires sous AA des préréglages sont des couleurs d'avant, gardées à l'octet près (aucun export ne change sans
charte) ; une charte de l'utilisateur, elle, est toujours corrigée et la correction est dite.

## Banc des déclenchements `scripts/trigger_bench.py`

Branche principale (fec4228) : **14169/14169** ; cette branche : **14191/14191** (nouveau jeu `canvas_design` : 22/22,
12 oui et 10 non ; aucun autre jeu ne bouge).

## Entraînement

`scripts/build_tools_mix.py`, tâche `edit_intent` : 265 paires (137 FR, 128 EN), 205 en entraînement, 60 en évaluation
(6 gabarits tenus à l'écart). Chaque étiquette passe `intent.check` à l'identique ; aucune formulation des jeux A et B
(test `test_training_records_pass_the_live_check_and_never_the_eval_phrasings`).

## Navigateur (`tests/e2e/canvas_design.spec.js`, serveur de démo)

1280 et 360 px, clair et sombre : **104/104** vérifications, aucune erreur de page, aucune requête vers un tiers.
Parcours : un rapport depuis son modèle → « Mets la section Constats sur deux colonnes » (nouvelle version, deux colonnes
sur la page A4, une sur téléphone, 3 puces dont « Repasser en une colonne ») → « Change les couleurs : violet #6D28D9
et police Poppins » (variables posées, police chargée depuis notre origine) → « Mets les couleurs de ma marque » (aucune
version, la puce « Indique tes couleurs ») ; une présentation → « Mets la diapo 2 en deux colonnes » (refus expliqué,
image à gauche appliquée, puce « Retirer l'image pour passer en deux colonnes ») → « Ajoute une jauge… » (indicateur,
« [à compléter] », aucune diapo vide) → recharte, et le .pptx porte #6D28D9 et Poppins ; une vitrine de kit →
« Ajoute une section tarifs » (composant `pricing` du kit, prix « [à compléter] ») → « Passe le site en violet » (seul
`tokens.css` change ; violet éclairci en mode sombre pour le contraste).

Captures regardées : le document depuis son modèle, après le passage en colonnes (bureau et 360 px), la charte appliquée
au document et à la présentation, le refus de mise en page avec son alternative, le site de kit avec sa section tarifs
(360 px) et rechartée (sombre).

Trouvé en route :
- `turn.same_doc` ignorait les jetons : une recharte répondait « déjà ainsi » sans version (corrigé, test).
- La démo n'avait pas les tours « question » ni les puces de retouche (corrigé).
- Les colonnes en CSS multicolonne étiraient les listes dans la page paginée (Chrome) : grille à deux colonnes.
- « SecurityError: localStorage » de l'audit (point 10) : le script d'initialisation du test lui-même, qui tourne aussi
  dans le cadre isolé de l'aperçu ; pas un défaut de la page.

## Revue adversariale (même jour)

Reproduit puis corrigé, chaque point avec un test (`tests/test_canvas_intent.py`, `tests/js/modules.test.mjs`,
`tests/e2e/canvas_design.spec.js`) :

- **Valeurs inventées par une puce.** « Indique tes tarifs » ENVOYAIT « Mes tarifs : Essentiel 9 €, Pro 29 €, Équipe
  79 € » (et « Indique tes couleurs » envoyait #1E3A8A et #C9A227) : un clic remplissait des prix et une charte que la
  personne n'a jamais donnés. Ces puces sont désormais de type `fill` : elles écrivent « Mes tarifs : » dans la zone de
  saisie, la personne complète (`followups.js` garde le type, la démo aussi).
- **Chiffres d'exemple d'un composant du kit.** `site_hint` montrait au modèle le motif `pricing` avec « 9 € » et
  « 19 € », `kpis` avec « 18 300 € », `timeline` avec « 2019 », `data-table` avec des pays : `blank_figures` les
  remplace par « [à compléter] » avant de les montrer.
- **Plantage d'une demande composée** (« violet #6D28D9 puis retire l'image de la diapo 2 ») : `said` masqué par une
  variable locale (AttributeError) ; corrigé.
- **Étapes perdues.** « Use purple #6D28D9 and swap slides 1 and 2 » ne gardait que l'échange ; « … et échange les
  diapos 1 et 2 » ne gardait que la couleur ; « Supprime la diapo 2 et mets la diapo 3 en deux colonnes » perdait la
  seconde étape (numéro relu après la suppression) et n'avait pas de libellé. Chaque étape est lue sur le livrable tel
  qu'affiché, toutes sont appliquées et nommées.
- **Faux déclenchements hors ligne** (règles : démo, appel EditIntent en échec) : « Ajoute un paragraphe sur nos couleurs
  de marque » demandait des couleurs ; « Rends la conclusion plus compacte » et « … plus épuré en supprimant les
  répétitions » changeaient l'espacement de tout le document ; « Mets le vin rouge et le vin blanc en comparaison »
  passait le document en rouge ; « Change le thème de la conclusion » ouvrait le choix de thème ; « Ajoute les tarifs de
  la concurrence dans la conclusion » ajoutait un bloc Tarifs vide. Garde-fous (indices, jamais le décideur) ; nouvelle
  famille `canvas_design_plan` du banc : **19/19** (7 oui, 12 non).
- **Puce cassée** « Appliquer aussi au site » : avec la présentation ouverte, elle la réécrivait, aucun site créé.
  Remplacée par « Mise en page plus aérée » (appliquée en code ; « airier » reconnu).
- **Renommage** : le titre vient des mots de la personne, jamais de la paraphrase `what` du modèle ; une couleur nommée
  (« violet ») l'emporte sur la teinte que le modèle choisit (#7C3AED → #6D28D9) au lieu de tout ignorer.

Chiffres après la revue : banc design-flex inchangé (A 79/79, 0/20 faux ; B 80/80 ; C 32/32, 12/12 ; D 0 bloc vide ;
E 9/9 ; p50 0,6 ms, p95 1,1 ms) ; trigger_bench **14210/14210** (avant : 14191/14191) ; ruff propre.
