# Bras des tours de code 35B (étude Unsloth) — mesure du 10/12/2026

Bras : `birds/harness/codearms.py`, variable `BIRD_CODE_ARMS` (docs/MODELS.md § 6, « Bras des tours de code »).
Modèle : Bird 35B Fast (`bird-35b-fast`), endpoint partagé et sériel, une requête à la fois (le script attend que le
slot soit libre). Pile web réelle (`create_app_from_env`), tours envoyés comme l'app (`reflexion: auto`, `thinking`),
pages jouées dans le vrai cadre d'aperçu (`scripts/serve.py --demo`) par `scripts/code_check.cjs` et, pour les cas
créatifs, `scripts/creative_check.cjs`. Pas de tour de correction : la première page compte.

Petit jeu voulu (rapidité) : les écarts d'un ou deux cas sont dans le bruit. Le verdict demandé est « clairement pas
pire » ; un bras qui ne le montre pas reste éteint.

```sh
.venv/bin/python scripts/serve.py --demo --port 9391 &
BIRD_CODE_ARMS=<bras> .venv/bin/python scripts/code_arms_eval.py --frame http://127.0.0.1:9391/ \
    --label <bras> --out out/arms/single.jsonl --draws 2                      # six demandes
BIRD_CODE_ARMS=<bras> .venv/bin/python scripts/code_arms_eval.py --mode session --frame http://127.0.0.1:9391/ \
    --label <bras> --out out/arms/session.jsonl --draws 1                     # trois conversations de trois tours
.venv/bin/python scripts/code_arms_report.py out/arms/single.jsonl
```

Lignes brutes : `docs/measures/unsloth-arms-2026-12-10-single.jsonl`, `docs/measures/unsloth-arms-2026-12-10-session.jsonl`.

## 1. Une demande, une page (6 demandes × 2 tirages)

Landing, kanban, jeu (`code_eval`) ; jeu de neige, physique, plateforme (`creative_eval`).

| bras | pages | rendues | erreurs JS | tout passe | fonctions | design (0-5) | coupées | jetons sortis (méd.) | temps s (méd.) | 1er mot s (méd.) | tout passe par tirage |
|---|---|---|---|---|---|---|---|---|---|---|---|
| base (aujourd'hui) | 12/12 | 11/12 | 0/12 | **8/12** | 9/12 | **2,17** | 0/12 | 3 190 | 26,5 | 1,4 | 3/6 · 5/6 |
| nocut | 12/12 | 10/12 | 0/12 | 6/12 | 7/12 | 1,83 | 0/12 | 3 293 | 31,0 | 1,5 | 2/6 · 4/6 |
| sampling | 11/12 | 8/12 | 0/12 | 7/12 | 8/12 | 1,83 | 0/12 | 3 775 | 25,1 | 1,2 | 2/6 · 5/6 |
| caps | 11/12 | 9/12 | 0/12 | 7/12 | 8/12 | 1,83 | 0/12 | 3 005 | 29,9 | 1,6 | 4/6 · 3/6 |
| lean | 12/12 | 10/12 | 2/12 | 6/12 | 7/12 | 1,83 | 0/12 | 3 947 | 29,2 | 1,4 | 2/6 · 4/6 |

- Aucune page coupée, quel que soit le bras : sur ces demandes, le budget de réflexion d'aujourd'hui ne coupe pas
  (`nocut` et `caps` n'ont rien à gagner ici, et `nocut` allonge le tour de 4,5 s en médiane).
- `sampling` : une page manquante et 8/12 rendues, contre 11/12.
- `lean` : le prompt passe de 1 648 à 1 011 jetons (`code-prompt-35b-fast-2026-12-10-*.json`), mais deux pages ont des
  erreurs JavaScript (aucune ailleurs) et 6/12 passent tout.

## 2. Conversation de trois tours (3 scénarios × 1 tirage) : `keepthink`

Kanban (+ priorités, + recherche), mini-jeu (+ niveaux, + meilleur score), landing (+ horaires et produits, + mode
sombre). La réflexion des deux dernières réponses qui ont écrit la page est renvoyée comme le fait `app.js` ; sans le
bras, le serveur l'ignore.

| bras | pages (9 tours) | rendues | dernière page : tout passe | design (moy.) | prompt tours 2-3 (méd.) | temps s (méd.) |
|---|---|---|---|---|---|---|
| base | **9/9** | **8/9** | 1/3 | 1,44 | 12 028 jetons | 24,1 |
| keepthink | 7/9 | 7/9 | 1/3 | 1,56 | 22 253 jetons | 22,0 |

- Dernier tour avec `keepthink` : kanban sans page (prompt de 35 268 jetons, au-delà des 32 768 servis) et landing
  « je n'ai pas modifié le code ». Le bras double presque le prompt des tours suivants.
- Base : le kanban du dernier tour a produit une page qui ne rend pas (443 jetons) ; jeu et landing passent.

## Verdict

Aucun bras n'est « clairement pas pire » que le comportement d'aujourd'hui sur ce jeu : tous perdent une à deux pages
qui passent tout (8/12 → 6-7/12) et le design moyen baisse (2,17 → 1,83) ; `keepthink` perd deux pages sur neuf et
déborde la fenêtre. **Aucun bras n'est allumé par défaut** : `BIRD_CODE_ARMS` reste vide, le comportement ne change
pas. Les bras restent disponibles pour une mesure plus large (3 tirages, ou après un changement de modèle) ; `lean`
mérite d'être remesuré quand le bruit le permet, son gain de 637 jetons de prompt étant réel.

Mesure faite avant la fusion du brief libre de `main` (`_FREE_DESIGN`, `_FRAME_FACTS`, modèle proposé). Depuis la
fusion, le brief `lean` garde la barre de design et les faits de l'aperçu (il ne retire plus que la consigne longue
et le bloc [Référence]) : une remesure de `lean` part de ce brief-là, et la base aussi.
