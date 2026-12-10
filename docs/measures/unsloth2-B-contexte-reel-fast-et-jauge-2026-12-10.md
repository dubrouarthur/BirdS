# Lot B « contexte réel de Fast et jauge » : résumé des mesures du 10/12/2026

Détail, jeu fixe, commandes et limites : [`unsloth2-lotB-2026-12-10.md`](unsloth2-lotB-2026-12-10.md) (données :
`unsloth2-lotB-2026-12-10.json`).

| Mesure (faux serveur à 32 768 jetons, tokenizer du modèle) | Avant | Après |
|---|---:|---:|
| 8 conversations telles quelles : refus / `context_full` | 0 / 0 | 0 / 0 |
| 8 conversations allongées (720 tours) : refus suivis d'une nouvelle tentative | 278 | **0** |
| 8 conversations allongées : `context_full` | 269 | **0** |
| 8 conversations allongées : réponses avec leurs 8 192 jetons | 241/720 | **720/720** |
| Sélecteur sans `BIRD_MODEL_35B_FAST_CONTEXT` | « Contexte 1 M » | rien (jamais inventé) |
| Jauge : estimation dans ± 10 % du tokenizer | — | **0 %** (surestime de +27 %, cible non atteinte ; la part du budget affichée reste exacte) |
| Jauge : tests JS aux bornes 0 / 59 / 60 / 100 / 120 % | — | passés |
| Jauge : axe-core (8 vues, fermée et ouverte) | — | 0 violation |
| En direct (Fast, 2 conversations allongées, 4 questions) : requêtes acceptées | 0/4 (4 `context_full`) | **4/4** |
| En direct : rappel des tours 1-2 sans l'étape « faits » (178 tours) | — | 0/4 (3 « information absente », 1 généralité ; 15/16 avec faits : `compaction-2026-12-10.md`) |
