# Jeux ouverts supplémentaires — conversion du 03/12/2026

Demande : « ajouter du libre, il y en a plein du très bien ». 26 sources, tirées de 25 jeux ouverts vérifiés un par un,
qui viennent s'ajouter au § 4.1 et au § 4.2 de `docs/CADRAGE.md` (les exclusions du § 4.3 restent valables). Chaque
jeu a été relu : l'étiquette de licence comparée au texte de la fiche, la liste des modèles générateurs, la lecture de
vraies lignes, l'absence de données personnelles réelles et le fait qu'il ne s'agit pas d'un banc d'évaluation.
On ne garde aucun jeu distillé d'une API fermée (GPT-*, Claude, Gemini). On ne garde aucune licence non commerciale ni
de partage à l'identique : les lignes CC BY-SA des jeux mixtes sont écartées ligne par ligne grâce au champ `license`.

Code : `birds/synth/open_more_v2.py` (convertisseurs, filtres, constructeur), `birds/synth/hubio.py` (lecture en flux
du Hub), `scripts/open_more_v2.py` (CLI), `tests/test_open_more_v2.py` (42 tests hors ligne).

```
python scripts/open_more_v2.py build --out OUT \
  --refs data-v2/open/refs.jsonl.zst data-v2/existing/eval.jsonl \
  --against data-v2/existing/train.jsonl
python scripts/open_more_v2.py sample --out OUT --n 40
```

## Chaîne de traitement

1. **Lecture en flux** : rien n'est téléchargé en entier. Les fichiers JSONL (ou `.gz`) sont lus ligne à ligne. Un
   tableau JSON de 9 Go (SynSQL) est décodé élément par élément. Le parquet est lu groupe de lignes par groupe de
   lignes, par requêtes HTTP de plage, en ne projetant que les colonnes utiles (`metadata.questions` sans
   `raw_llm_output`, pas de colonne d'embeddings). Un échantillonnage par hachage stable répartit les lignes gardées
   sur tout le fichier.
2. **Conversion au format Bird** (`birds.schema`) : appels d'outils structurés, raisonnement dans
   `reasoning_content`, jamais de balisage `<think>`/`<tool_call>` dans le texte. Les outils du jeu sont ramenés aux
   nôtres quand c'est le même geste : la cellule Jupyter et le Python de Nemotron-Math deviennent `run_python` ; le
   protocole JSON « terminus » d'OpenThoughts devient un outil `run_shell` avec ses résultats en messages `tool` ;
   l'appel `finish` d'OpenHands devient la réponse finale ; les invites système d'agents tiers sont remplacées par une
   invite neutre.
3. **Qualité** (`quality`) : identité d'un autre assistant ou d'un autre éditeur, auto-dépréciation (« je ne suis
   qu'une IA », « I don't have hands »), refus d'ouverture (sauf dans le jeu de sécurité), caractères de contrôle,
   CJK, langue de la réponse, répétitions, taille. Selon la source, on écarte aussi les noms de modèles (fuites du
   générateur) et les données personnelles (e-mails, téléphones).
4. **Étape propre à la source** : schéma SQL des seules tables utiles, stratification SynSQL, un pas par trajectoire
   en RL, équilibre aide/refus en sécurité, dédoublonnage SWE par `instance_id`, documents publics recousus par
   `doc_id`.
5. **Contrôles** : validation du schéma, décontamination (13-grammes contre BFCL, When2Call test, τ², grounded-qa et
   structured-extraction test, IFEval-fr, PIAF, MCP-Atlas et l'évaluation de Bird), dédoublonnage exact global (sur
   toutes les sources) et contre les données de Bird (`--against`).
6. **Sélection, français d'abord** : les fiches en français passent en premier. Dans les sources surtout anglaises
   (oasst2, HelpSteer3, smoltalk2/aya), elles portent `weight: 2.0` pour que le mélangeur puisse les répéter.

Sorties : `OUT/<source>/part-NNNNN.jsonl` (20 000 fiches maximum par fichier), `OUT/manifest.json` (comptes, raisons
de rejet, langues, tâches, sha256), `OUT/aya_redteaming_fr/heldout.jsonl` (environ 100 invites gardées pour
l'évaluation sécurité). Il y a quatre types de sorties : `sft` (conversations), `pref` (paires préférée/rejetée),
`rl` (l'action attendue à une étape, avec `pass_rate`) et `seed` (matière pour notre propre générateur open-weight :
documents publics, personas, invites nuisibles).

## Comptes

Construction complète pas encore lancée (elle tournera dans un job CPU OVH, le disque local est trop juste) ; les comptes réels seront notés ici. Cibles par source : `python scripts/open_more_v2.py list` (26 sources, 235 813 enregistrements visés).

## Licences et attributions

ATTR_TABLE

Notes de licence :

- **Gemma** : EuroMultiSynth crédite Gemma 4 (Apache-2.0), et sa fiche demande de suivre dans l'esprit la politique
  d'usage interdit de Gemma.
- **Qwen** : SynSQL a été construit en partie avec Qwen2.5. Par précaution, on garde la mention « Built with Qwen »
  dans les notes de données.
- **Code des dépôts** (SWE-Hero, SWE-rebench) : le code reste sous la licence de son dépôt. Pour SWE-Hero, on ne
  garde que les dépôts MIT, Apache-2.0 et BSD.
- **Kaggle** (jupyter-agent) : la colonne `original_notebook` n'est jamais lue, et on ne récupère aucune donnée
  Kaggle.
- **Lignes CC BY-SA** (Nemotron-SFT-Multilingual, Nemotron-Math-v2) : on ne garde que `license == "cc-by-4.0"`, et
  seulement le sous-ensemble AoPS pour Math-v2.

## Limites connues

- Les fiches `*_prefix` (agents, SWE, shell) sont coupées au plus long préfixe qui tient dans le budget de caractères.
  Elles apprennent « l'étape suivante », pas une résolution complète.
- FineWeb2-HQ-QA donne des réponses brèves et parfois faibles (pages de citations, forums). On l'utilise en
  complément, pas comme source centrale.
- Il reste deux traductions automatiques (Nemotron-SFT-Multilingual) : des calques et du chinois glissés dans
  certaines réponses (écartés par le filtre CJK).
- Le générateur des réponses de Nemotron-SFT-Safety-v1 n'est pas nommé sur sa fiche : il faut le vérifier dans le
  rapport Nemotron 3 avant l'entraînement.
- Les sorties `seed` (documents publics, personas, invites aya) attendent notre générateur open-weight. Elles ne sont
  pas encore des données d'entraînement.
