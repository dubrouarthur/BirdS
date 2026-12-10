# Longues conversations : faits retenus par le modèle — mesures du 10/12/2026

Changement mesuré : `history.window` ajoute à sa note extractive (premières phrases, fichiers, sources, chiffres du
mémo) les **faits retenus par le modèle** pour chaque bloc de tours retiré, vérifiés en code
(`birds/harness/compaction.py`). Avant : note extractive seule. Après : note extractive + faits vérifiés.

## Jeu fixe

`evals/compaction/long_chats.json` : 8 conversations (5 FR, 3 EN) de 24 tours. La personne pose ses faits dans les deux
premiers tours (budget, allergie, étage, prénom, date, distance…), pas toujours en première phrase, puis 22 tours
ordinaires suivent ; 16 questions finales demandent un de ces faits. Deux budgets d'historique : 6 000 jetons (défaut
hébergé) et 2 000 jetons (petit contexte de Bird local).

Mesure en code (`scripts/compaction_eval.py`) : jetons d'historique envoyés (estimation `history.tokens`), présence de
la valeur attendue dans ce que le modèle reçoit, et réponse juste du modèle à la question (valeur attendue dans sa
réponse). Modèle : **Bird 35B** (point de terminaison de production, `/v1/completions`, gabarit du modèle, sans
réflexion, température 0).

```
.venv/bin/python scripts/compaction_eval.py                 # hors ligne : extractive
BIRD_BASE_URL=… BIRD_MODEL=… BIRD_API_KEY=… .venv/bin/python scripts/compaction_eval.py --live --record docs/measures/compaction-2026-12-10-live.json
```

## Résultats (live, Bird 35B)

Historique complet de la conversation (sans fenêtre) : 66 761 jetons pour les 8 conversations.

| Budget | Bras | Jetons envoyés | vs complet | Fait présent dans le contexte | Réponses justes |
|---|---|---:|---:|---:|---:|
| 6 000 | avant : extractive | 40 459 | 61 % | 6/16 | 2/16 (1ᵉʳ passage : 1/16) |
| 6 000 | **après : + faits** | 41 172 | 62 % | **15/16** | **15/16** (1ᵉʳ passage : 14/16) |
| 2 000 | avant : extractive | 15 475 | 23 % | 3/16 | 0/16 (1ᵉʳ passage : 0/16) |
| 2 000 | **après : + faits** | 16 202 | 24 % | **15/16** | **15/16** (1ᵉʳ passage : 15/16) |

- Coût en contexte : +713 jetons (6 000) et +727 jetons (2 000) pour les 8 conversations, soit environ +90 jetons par
  conversation (+1,8 % et +4,7 %).
- Appels « faits » : 49 blocs, 0 échec ; durée p50 0,4 s, max 1,3 s ; ~971 jetons lus et ~35 écrits par appel. Un appel
  par bloc, une seule fois (cache par bloc) : environ une fois tous les 3 000 jetons de conversation au budget hébergé.
- Seul manque : « Quel était mon budget maximum pour le vélo ? » (2 300 €) — le modèle a retenu le trajet, le moteur et
  la taille, pas le budget, aux deux budgets. Réponses du bras extractif : le plus souvent « Je n'ai pas cette
  information dans cette conversation » (honnête, mais inutile).
- Prefix cache : la note ne change qu'au déplacement de la coupe (test `test_the_prompt_prefix_stays_stable_between_two_cuts_with_facts`, 12 graines).

## Contrôles des faits (hors ligne)

`evals/compaction/reference_facts.json` : faits **écrits à la main** (ce qu'un bon résumé contient) plus deux faits
inventés, rejoués avec `--facts` pour tester la chaîne, pas le modèle. Les deux inventés sont rejetés (« budget de
1 500 euros » : chiffre absent du tour ; « orchestre de jazz » : idée absente du tour) ; une reformulation juste
(« Budget maximum de 2 300 € » pour « ne pas dépasser 2 300 € ») est acceptée après l'assouplissement du seuil de mots
pour les faits dont tous les chiffres sont dans le tour (1/3 des mots au lieu de 60 %). Résultat : 16/16 présents aux
deux budgets.

## Limites

- Jeu synthétique : les 22 tours ordinaires sont des réponses de remplissage ; le modèle en a parfois imité la forme.
  Les deux bras en souffrent de la même façon.
- La question « budget du vélo » montre que le modèle choisit lui-même ce qui compte : pas de règle écrite à la main
  pour le forcer (règle du projet). Piste : exemples d'entraînement ciblés (le budget fixé par la personne est un
  fait à garder).
- Le cache des faits est en mémoire du processus : une instance redémarrée refait les appels (au plus 2 par tour).

## Interface

Badge discret « Contexte résumé » sous la dernière réponse, panneau au clic (nombre d'échanges résumés, faits
retenus et vérifiés, jetons économisés par message, rappel que tout reste affiché). Captures regardées :
`docs/screenshots/context-note-{fr,en}-{1440,360}-{light,dark}.png` (`scripts/compaction_demo.py` +
`scripts/compaction_ui_shot.js` : 8 vues, aucune requête tierce, pas de défilement horizontal, panneau dans l'écran,
Échap ferme).
