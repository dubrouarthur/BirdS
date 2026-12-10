# Documents en plusieurs tours : revue adverse appliquée, mesure rapide sur Bird 35B Fast — 10/12/2026

Corrections de la revue adverse de la branche documents (`worktree-wf_34605f9e-1bc-8`), puis avant / après sur
**Bird 35B Fast** avec `scripts/docs_session_eval.py`, mêmes 4 sessions des deux côtés (14 tours), en série :
`s1-rapport`, `s2-pitch`, `s7-cours`, `s8-cv-lettre`. Mesure courte, voulue : on livre dès que ce n'est pas pire.

- **Avant** : `claude/hopeful-cray-drzc5i` (ce que sert le site), avec le script d'évaluation de la branche.
- **Après** : cette branche. Une première passe (`…-after.json`) a montré deux défauts, corrigés avant la passe
  retenue (`…-after2.json`) :
  - « Ajoute des notes d'orateur à chaque diapo » effaçait les notes des 11 diapositives : le modèle écrivait
    `@notes b2 Insister sur…` sur une seule ligne, lu comme un texte vide, donc « supprime ». Le texte sur la ligne
    elle-même est désormais lu (`patch.parse_patch`, test `test_notes_written_on_the_line_itself_are_the_notes`).
  - « Exporte-le en .docx » : la page fabrique le fichier (événement `deliver`) ; le banc ne suivait pas cet
    événement et comptait « Voici le document en fichier .docx » comme une annonce sans changement. Le banc fait
    maintenant ce que fait la page (`/api/canvas/export` dans le format demandé).

| Mesure (14 tours) | Avant | Après |
|---|---|---|
| Tours réussis | 6 | **7** |
| Vérifications | 23 / 36 | **28 / 36** |
| Fichier qui s'ouvre | 11 / 14 | **14 / 14** |
| Suites proposées sur les modifications | 11 / 13 | 10 / 13 |
| « C'est fait » sans changement | 0 | 0 |
| Chiffres nouveaux sans source | 1 | **0** |
| Livrable écrit dans le chat | 2 | **0** |
| Titres en double (somme) | 16 | **4** |
| Tours avec emplacements du format | 3 | 3 |
| Chemins chat / canevas / fichier livré | 4 / 10 / 0 | 2 / 11 / 1 |
| Temps : médiane / max / total | 10,3 s / 57,0 s / 201 s | 17,2 s / 35,3 s / 216 s |
| Appels au modèle | 104 | 118 |

Par session : s1 2/4 → 2/4 (l'export .docx réussit, le tableau ajouté au t2 manque cette fois), s2 3/4 → 3/4
(notes 9 / 13 diapositives au t4), s7 1/3 → 1/3, s8 0/3 → 1/3 (le CV s'ouvre dans le canevas au lieu du chat).
La médiane monte parce que des tours restés dans le chat (CV, réponses courtes) font maintenant le document ; le
temps total ne bouge presque pas (+7 %) et le tour le plus long baisse.

**Verdict : pas pire, à livrer.** Aucune nouvelle annonce mensongère, aucun chiffre inventé, plus de livrable
recopié dans le chat. Restent ouverts (déjà connus, hors de cette passe) : les flèches du schéma (s2-t2),
les exercices comptés (s7), la section ajoutée au CV et la lettre (s8-t2, s8-t3, restés dans le chat).

## Revue adverse : ce qui est corrigé

1. Remplacement d'un bloc inconnu : plus de regex sur le verbe. Le bloc du modèle décide : même titre qu'un bloc
   existant → remplacement de ce bloc (copie refusée si ce bloc est déjà réécrit dans le tour), titre nouveau →
   insertion (« intègre », « complète avec », « crée une diapo » ajoutent comme « ajoute »).
2. Notes de l'orateur : `@notes bN` sans texte les supprime ; une réécriture d'une diapositive dans une autre
   langue que ses notes ne les recopie plus ; texte des notes lu aussi sur la ligne `@notes`.
3. `drop_inner` : les opérateurs (`<=>`, `<->`, `<|>`) restent du contenu ; un emplacement au milieu d'une phrase
   après une préposition ou un deux-points, avant une unité, ou un chiffre manquant qui porte la phrase fait
   tomber la phrase entière (« chez, puis », « produit MW par an », « Contact : pour » n'apparaissent plus).
4. Bird S 4B : son invite garde le graphique de la demande, octet pour octet. L'empreinte couvre maintenant ce cas ;
   nouvelle référence enregistrée sur `claude/hopeful-cray-drzc5i` avec le même script (identique sur la branche).
5. Premier jeton : le choix de Réflexion « Auto » part en même temps que l'appel du routeur du canevas
   (`Agent.reflexion_early`), comme avant dans `Agent.run`.
6. Grille du tableur : la ligne d'en-tête n'est retirée que si c'est exactement A, B, C… (« | | FR | DE | » reste).
7. Format monétaire : pas sur un taux (« EUR/USD »), un compte (« Nb de dollars »), un prix unitaire ou un multiple.
9. Sous-partie devenue section : l'insertion est gardée quand le même tour retire ce sous-titre de sa section.

Test qui ne vérifiait rien remplacé (`test_the_page_builds_every_format_the_harness_names`).

## Non-régression

- `scripts/trigger_bench.py` : 36397 / 36397 avant la fusion ; après fusion de `claude/hopeful-cray-drzc5i`,
  38565 / 38565, comme sur cette base.
- `scripts/canvas_4b_fingerprint.py --check` : ok `d596ed5a…` (135 éléments), même empreinte sur la base.
- Tests ciblés (canevas, documents, routeur, Réflexion, tableur, catalogue, `test_web`), après fusion : 3886 réussis ;
  tests node : 1031 / 1031 ; `ruff check` propre.

Données : `docs/measures/docs-sessions-fast-2026-12-10-{before,after,after2}.json`.
