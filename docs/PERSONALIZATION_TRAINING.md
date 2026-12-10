# Bird sur mesure — de l'export du jeu à un Bird personnalisé

> EN summary — The « Bird sur mesure » page exports a dataset (JSONL chat format + manifest). This page plans the
> next step: an OVHcloud AI Training job through `scripts/ovh_pipeline.py` (budget-guarded, timeout = hard cost cap),
> its cost from the pipeline's price table, and the comparison of standard Bird and the personalised Bird in the
> Model Arena. **Nothing here has been run**: training starts only with the owner's explicit agreement on the cost.

**Statut (10/12/2026)** : le jeu s'exporte (docs/KNOWLEDGE.md) ; **aucun entraînement n'a été lancé, aucun appel à
OVHcloud ni à Hugging Face n'a été fait** dans ce chantier. Ce qui suit est le plan, à valider par le propriétaire
(coût) avant toute commande.

## 1. Ce que contient l'export

Un zip, téléchargé depuis l'appareil de la personne :

- `dataset.jsonl` : une ligne par exemple validé, au format conversation
  `{"messages": [{"role": "system"} (facultatif), {"role": "user"}, {"role": "assistant"}]}` ;
- `manifest.json` (`format: bird-dataset/1`, `layout: chat-jsonl`) : date, langue, nombre d'exemples, consigne
  système, générateur (le modèle de Bird ou l'extraction sans modèle), sources (base, document, passages avec leur
  emplacement et l'empreinte SHA-256 de leur texte, nombre d'exemples par document), déclaration de droits (texte,
  titulaire, statut : propres documents, employeur, CC-BY, CC-BY-SA, CC0, autre ; confirmée), contrôles (proposés,
  exportés, écartés, règles appliquées).

Un exemple qui porte un défaut (chiffre ou nom absent du passage, doublon, longueur, langue) n'est jamais exporté.

## 2. Seuils de préparation (affichés dans la jauge)

| Repère | Exemples validés | Usage |
|---|---|---|
| Essai | 100 | vérifier que la personnalisation prend (ton, vocabulaire, faits du domaine) |
| Bon | 500 | un domaine couvert ; comparaison significative dans l'Arène |
| Solide | 2 000 | plafond d'un jeu ; au-delà, scinder par domaine |

## 3. Le job (à lancer seulement après accord)

Chaîne existante, sans code nouveau côté OVHcloud :

1. **Mélange** : les exemples de la personne + une part du mélange de rappel existant (anti-oubli : le modèle garde ses
   outils, son ton et le français général). Construit hors ligne avec les scripts de mélange actuels ; le banc de
   contamination (`bench_gate_check`) s'applique comme pour tout mélange.
2. **Envoi** : `scripts/ovh_pipeline.py upload-data --mix <dossier> --data-dir perso-<nom> --prefix <préfixe>`
   (refuse d'écraser un jeu déjà envoyé).
3. **Mesure de débit** (facultative si un smoke récent existe) : `ovh_pipeline.py smoke --minutes 45`.
4. **Entraînement** : `ovh_pipeline.py train --data-dir perso-<nom> --hours 2 --dataset-tokens <tokens> --dry-run`
   d'abord (affiche le plan et le coût au pire), puis sans `--dry-run` une fois l'accord donné. Le timeout du job est
   le plafond de coût ; la garde de budget (`BIRD_OVH_BUDGET_EUR`, 100 € par défaut) additionne tout ce qui est
   engagé et refuse au-delà.
5. **Bancs et fusion** dans la même réserve de temps (`--reserve-min`, 75 min par défaut) : banc de l'ancien et du
   nouveau modèle, adaptateur gardé seulement s'il ne régresse pas.

## 4. Coût estimé

Formule de la chaîne (`birds/ovh.py: job_cost`) : prix horaire ÷ 60 × (minutes du timeout + 15 min de file et de
synchronisation), par minute entamée. Prix du catalogue public relevé le 03/12/2026 (`PRICES_SNAPSHOT`, € HT/h) ;
`ovh_pipeline.py prices` relit le catalogue en direct avant tout lancement (non appelé ici).

Volume type d'un jeu « solide » : 2 000 exemples × ≈ 350 tokens ≈ 0,7 M tokens ; 2 époques plus ≈ 3 M tokens de
rappel ≈ 4,4 M tokens, soit ≈ 25 min au débit de référence de la chaîne (3 000 tokens/s, `--tokens-per-s`), plus la
réserve bancs + fusion.

| Étape | Gabarit (interne) | Timeout | Coût au pire (HT) |
|---|---|---|---|
| Smoke (débit) | `h100-1-gpu` à 3,10 €/h | 45 min | 3,10 € |
| Entraînement + bancs + fusion | `h100-1-gpu` à 3,10 €/h | 2 h | 6,98 € |
| Variante moins chère | `l40s-1-gpu` à 1,55 €/h | 2 h | 3,49 € (débit plus bas : refaire le smoke sur ce gabarit) |
| Proposition des exemples | servie par Bird lui-même | — | aucun coût d'entraînement ; compte comme des tours de chat |

Ordre de grandeur : **moins de 10 € HT par personnalisation**, smoke compris, sous la garde de budget. Le stockage
objet des jeux et adaptateurs est négligeable à ce volume. Le service du modèle personnalisé (adaptateur chargé à côté
du modèle standard, ou modèle fusionné sur le point d'accès de la personne) est un coût à part, à chiffrer avec
docs/OVH.md avant de le proposer.

Ces gabarits et prix sont internes : l'interface n'en montre jamais rien (ni matériel, ni modèle de base) ; elle dit
« Bird standard » et « Bird personnalisé ».

## 5. Comparer : Bird standard contre Bird personnalisé

Dans l'**Arène des modèles** (chantier parallèle) : la même question posée aux deux, réponses côte à côte, sans dire
laquelle est laquelle, vote de la personne ; plus un passage automatique :

- **questions tenues à l'écart** : 10 % des exemples validés, jamais entraînés (séparés au moment de construire le
  mélange, graine fixe ; l'export d'aujourd'hui ne les sépare pas encore) ;
- **mesures** : exactitude des chiffres et des noms contre le passage source (les validateurs du jeu,
  `birds/harness/knowledge.py`), taux de réponse « je ne trouve pas » quand la base ne contient pas la réponse
  (questions hors sujet ajoutées), et le banc général de Bird (aucune régression tolérée sur les outils) ;
- **avec et sans base** : un Bird personnalisé doit aussi bien répondre avec sa base jointe (citations) que sans ;
  la base reste la source qui cite, l'entraînement apporte le ton et le vocabulaire.

Chiffres notés avant / après dans `docs/measures/` comme tout changement de modèle (CLAUDE.md).

## 6. Garde-fous

- Pas d'entraînement sans : accord explicite du propriétaire sur le coût, déclaration de droits dans le manifeste,
  jeu au moins au repère « essai ».
- Les documents de la personne ne quittent son appareil qu'au moment de l'export qu'elle déclenche ; l'envoi vers le
  stockage d'entraînement est une seconde décision, la sienne.
- Un adaptateur personnalisé n'est servi qu'à son propriétaire (ou à son organisation), jamais mélangé au modèle
  public.
