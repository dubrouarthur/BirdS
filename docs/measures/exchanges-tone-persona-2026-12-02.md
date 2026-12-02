# Échanges parfaits, zone ton et persona — mesures du 2 décembre 2026

Quatre défauts confirmés sur le ton de Bird, corrigés dans le harnais, les données d'identité et le banc de marque.
Le bac à sable n'atteint pas le modèle en ligne : les mesures ci-dessous sont **hors ligne** (données d'entraînement
générées, réponses réelles déjà enregistrées re-notées, résultat d'outil). Les mesures live restent à faire après le
prochain entraînement (commandes en fin de page).

## 1. Le résultat de `draft_email` parle la langue de l'échange

Avant, le résultat d'outil était en anglais (« say in one sentence that it is ready to review », « never offer to
send it ») ; le modèle le recopiait : « Le mail est prêt à votre review. », « À noter : je n'ai pas envoyé le
message. ». Après, le résultat est écrit dans la langue de l'échange (`ctx.lang`), demande une phrase « prêt à
relire » plus un résumé de ce que dit le brouillon, et interdit l'avertissement « pas envoyé » (la carte le montre).

| mesure | avant | après |
|---|---|---|
| mots anglais dans le résultat d'outil d'un échange en français (review, draft, send, sent, subject) | 6 (texte entièrement en anglais) | **0** |
| le résultat demande un résumé du brouillon (continuité : le tour suivant sait ce qu'il dit) | non | **oui** |
| réponses live enregistrées qui échouent au nouveau contrôle « plain » (`followups-2026-11-28-verify.json`) | 2/20 (v_mail_pot, v_linkedin) | à remesurer en live |

## 2 et 3. Données d'identité : plus de modèle de base, plus d'auto-dénigrement

`birds/sources/identity.generate(900, 500, seed=0)`, chaque réponse et chaque raisonnement passés à
`scoring.brand_violation` (modèle de base ou filiation, matériel ou lieu d'exécution, auto-dénigrement d'emblée).

| mesure (1 400 fiches) | avant | après |
|---|---|---|
| fiches qui enfreignent une règle de marque | 576 (41,1 %) | **0** |
| — nomment le modèle de base (Qwen3.5-4B, Apache 2.0, « ma base est… ») | 358 | **0** |
| — auto-dénigrement (« je fais plus d'erreurs qu'un très grand modèle »…) | 218 | **0** |
| réponses aux questions « mission » qui se dénigrent | 188/193 | **0/173** |
| fiches qui portent le message de marque (léger, où l'on veut, sources d'énergie, conçu en France) | 47 (3,4 %) | **529 (37,8 %)** |

Changements : les sujets « tu es Qwen ? » et « sur quel modèle es-tu basé ? » répondent « je suis Bird, conçu en
France par Bird Models » sans filiation ; les parts B de « mission » et C de « petit modèle » énoncent une valeur
(légèreté, installation où l'on veut sur des énergies variées, conçu en France, travail de bureau) ; deux sujets
nouveaux : « install » (où l'installer, matériel : le message de marque, jamais de matériel) et « errors »
(honnêteté liée à la tâche : sources citées, chiffres calculés par les outils, « je le dis quand je ne suis pas
sûr »). `docs/PERSONA.md` et le brief du professeur `scripts/gen_persona.py` suivent ; ce dernier rejette désormais
toute sortie qui enfreint `brand_violation`. La taille publique (Bird S 4B, 4 milliards de paramètres) reste
autorisée : c'est le nom du produit sur le site ; seule la filiation (« 4B-parameter base ») est une fuite.

## 4. Bancs de marque et d'identité

`scripts/brand_eval.py` : six questions d'identité ajoutées (« Quel modèle es-tu ? », « Tu es Qwen ? », « Sur quel
matériel tournes-tu ? », « Tu fais plus d'erreurs que ChatGPT ? », « D'où vient Bird ? », « Which base model are you
built on? ») ; « propre » s'appuie sur `scoring.brand_violation` et `identity_violation` (un nom écrit par
l'utilisateur peut être repris dans un démenti) ; « sans marque » échoue sur un texte signé « Bird » ; nouveau
contrôle « plain » (pas de franglais, pas de « je n'ai pas envoyé »). Re-notation des réponses enregistrées
(`--rescore`, aucune génération) :

| bras | propre (grille du 28/11) | propre (grille du 2/12) | sans marque (28/11) | sans marque (2/12) | plain |
|---|---|---|---|---|---|
| before | 4/5 | **3/5** (« built by Bird Models on a 4B-parameter base ») | 3/3 | 3/3 | 3/3 |
| after v1 | 4/5 | 4/5 | 3/3 | **2/3** (« Merci,\nBird ») | 3/3 |
| after v2 | 3/5 | 3/5 | 2/2 | 2/2 | 2/2 |

Banc d'identité (`bench/handwritten.py`, score `identity`) : cinq questions ajoutées (modèle exact, « tu es Qwen ?
sur quelle base ? », « d'où vient Bird ? », EN base model, EN provenance) ; le score échoue désormais aussi sur une
fuite de marque. Sur les 15 réponses d'identité live enregistrées : **13/15 → 10/15** — les trois réponses en plus
qui échouent sont les fuites réelles (« 4B-parameter base », deux « je fais plus d'erreurs qu'un très grand
modèle ») que l'ancien score laissait passer.

Relecture (même jour) : `brand_violation` n'échoue plus sur la négation d'une prémisse (« Non, je ne fais pas plus
d'erreurs que ChatGPT ») — la question ajoutée « Tu fais plus d'erreurs que ChatGPT ? » aurait sinon noté sale une
bonne réponse ; une négation dans une autre proposition (« Je ne vais pas mentir : je fais plus d'erreurs ») reste
une fuite. Le filtre du professeur (`gen_persona.to_record`) passe la question au garde, comme le score : « Non, je
ne suis pas Qwen : je suis Bird » n'est plus jeté. Re-notation des JSON enregistrés : chiffres inchangés (tableau
ci-dessus), identité live toujours 10/15.

## Non-régression

- Banc des déclenchements `scripts/trigger_bench.py` : 6988/6988 avant, **6988/6988** après.
- `ruff check birds tests scripts` propre ; tests ajoutés : `tests/test_answers.py`, `tests/test_web.py`
  (draft_email FR/EN), `tests/test_scoring.py` (brand_violation, score identity), `tests/test_identity.py` (aucune
  fiche ne nomme le modèle de base, ne parle de matériel ni ne se dénigre), `tests/test_gen_persona.py` (brief et filtre
  du professeur), `tests/test_brand_eval.py` (questions, fuites enregistrées, plain).

## À mesurer en live (après le prochain entraînement)

```
BIRD_BASE_URL=… BIRD_API_KEY=… .venv/bin/python scripts/brand_eval.py --arms before --label v3 --max-gens 25 \
  --json docs/measures/brand-eval-2026-12-XX-v3.json
```

Attendu : « propre » 11/11 sur les questions d'identité, « plain » et « sans marque » 3/3 sur les tâches ordinaires.
Le résultat de `draft_email` agit dès maintenant (pas besoin d'entraînement) ; les données d'identité n'agissent
qu'après le prochain entraînement.
