# Boucle de travail du 35B hébergé : raisonnement, fournisseur et marqueurs — mesures du 17/12/2026

## Le symptôme en production

Demande : « cree un jeu 3d de tondeuse a gason ou je dois tondre ma pelouse sur un tondeuse tracteur en buvant des
corona ! ». Deux tours, 1 min 17 et 1 min 40 : « 5 étapes sans résultat », Étapes demandées 0/4. Journal de
production (18:11) : cinq `project_write` de `index.html` de 3 caractères (« ... »), refusés `incomplete_html`, puis
`work_report` « stuck ».

## Trois causes, mesurées une à une

1. **Le raisonnement du fournisseur n'a pas de borne.** Sur la route hébergée, l'interrupteur du gabarit
   (`chat_template_kwargs`) n'arrive pas au modèle : il raisonne à chaque étape et rédige des fichiers entiers dans
   son raisonnement.
2. **Un raisonnement coupé était relu comme une réponse coupée.** La boucle demandait alors de « reprendre exactement
   où elle s'arrête », et le modèle reprenait dans un appel : « doctype html> », « ... », du HTML aux « < » échappés.
3. **Le routeur choisit le fournisseur, et l'un d'eux ne répond que par des marqueurs.** Le plus rapide (« makora »)
   répond à l'étape qui suit le plan par « ```html\n``` » ou « index.html ». En décodage glouton, il répète ensuite
   le même appel refusé jusqu'à « stuck ».

## Mesure 1 — première étape, la demande de production rejouée (routeur, fournisseur au choix du routeur)

| Interrupteur | Jetons de raisonnement | Résultat |
|---|---:|---|
| aucun (défaut) | 7 228 | seulement `todo_write` |
| `reasoning_effort` « low » | 5 695 | `index.html` = marqueur de 19 caractères |
| `reasoning_effort` « medium » | 8 189 | coupé (length), rien |
| `reasoning.max_tokens` 1 500 | 8 190 | coupé (length) |
| `chat_template_kwargs.enable_thinking` false | 8 192 | coupé (length) |
| `reasoning: {enabled: false}` | 0 | `index.html` complet (5 494 caractères, 196 lignes) en 6,9 s |

Sur les quatre fournisseurs retenus (mesure 4), `reasoning_effort` « none » donne aussi 0 jeton de raisonnement :
8 appels sur 8, plus 8 sur 8 pour `reasoning: {enabled: false}`. C'est « none » qui est envoyé : la valeur
standard, déjà utilisée par la reprise d'une génération vide (`factory._provider_body`).

## Mesure 2 — quatre projets neufs, boucle complète (avant le choix du fournisseur)

Demandes : la tondeuse, une course de voitures 3D, un kanban, une application de budget.

| Demande | Avant (raisonnement à chaque étape) | Raisonnement coupé seulement après une coupure | Sans raisonnement à chaque étape |
|---|---|---|---|
| kanban | réponse, 128 s, 4 fichiers | — | réponse, 23 s, 3 fichiers |
| course | « stuck », 112 s, 0 fichier | « stuck », 86 s | réponse, 40 s, 3 fichiers |
| tondeuse | « stuck » après 19 étapes | réponse, 122 s, 3 fichiers | 3 fichiers écrits, fin « stuck » sur des retouches |
| budget | — | « stuck », 128 s, 7 fichiers | réponse, 80 s, 8 fichiers |

Un second passage « sans raisonnement », même code, a échoué 4 fois sur 4 en 5 s (marqueur répété). Les messages,
outils et paramètres envoyés étaient identiques : seul le fournisseur choisi par le routeur changeait.

## Mesure 3 — le même contexte, fournisseur par fournisseur

Contexte : l'étape qui suit le plan de la tondeuse (« ctx 1 »), et la suivante après un refus (« ctx 2 »).
Deux appels par case, 54 en tout.

| Fournisseur (quantification) | ctx 1, temp. 0 | ctx 1, temp. 0,7 | ctx 2, temp. 0,7 | Durée |
|---|---|---|---|---|
| primeintellect (fp8) | 2/2 page | 2/2 page | 2/2 page | 4-6 s |
| deepinfra (fp4) | 2/2 page | 2/2 page | 2/2 page | 4-5 s |
| featherless-ai (bf16) | 2/2 page | 2/2 page | 2/2 page | 6-8 s |
| nextbit (fp4) | 2/2 page | 2/2 page | 2/2 page | 5-7 s |
| io-net (fp8) | 2/2 page | 2/2 page | 2/2 page | 9-12 s |
| modal (fp8) | 2/2 page | 2/2 page | 1/2 page, 1 marqueur | 2-10 s |
| venice (fp8) | 1 page, 1 refus 429 | 2 refus 429 | 1 page, 1 refus 429 | 6 s |
| morph (fp8) | 2/2 page | 2/2 page | 1/1 page | 100-200 s |
| **makora (fp4)** | **0/2 : marqueur, JSON cassé** | **0/2 : marqueurs** | **0/2 : marqueurs** | 3 s |

Retenus, dans cet ordre : primeintellect, deepinfra, featherless-ai, nextbit (24 pages sur 24), puis le choix du
routeur en dernier recours.

## Mesure 4 — le client de production, quatre projets, deux passages (code final)

Client `FactoryClient` (liste blanche des champs, routes des fournisseurs, interrupteur), 8 tours complets :

| Passage | Demande | Fin | Durée | Fichiers | Marqueurs refusés |
|---|---|---|---:|---|---:|
| 1 | tondeuse | réponse | 51 s | index.html, script.js, style.css | 0 |
| 1 | kanban | réponse | 59 s | 3 | 0 |
| 1 | budget | réponse | 71 s | 2 (script absent : lien 404) | 0 |
| 1 | course | réponse | 29 s | 3 | 0 |
| 2 | tondeuse | réponse | 61 s | 3 | 0 |
| 2 | kanban | réponse | 36 s | 3 | 0 |
| 2 | budget | réponse | 51 s | 6 (js/, css/) | 0 |
| 2 | course | réponse | 28 s | 3 | 0 |

8 tours sur 8 finis par une réponse, 0 marqueur, chaque étape servie par le premier fournisseur, 0 jeton de
raisonnement. Pages ouvertes dans Chromium : 8 sur 8 chargées, 0 erreur JavaScript ; les jeux 3D affichent leur
canvas 900 × 640 (captures regardées : tondeuse, course). Seul défaut : le budget du passage 1 n'a pas écrit son
script.

Restaient 22 appels refusés sur les 8 tours, dont 13 pour un sujet de commit de 73 à 110 caractères. Chaque refus
fait renvoyer le fichier entier au modèle. Le budget du passage 1 s'est arrêté pour cette raison : « le système
rejette le message… trop long ». Le sujet est désormais raccourci au mot près, jamais refusé (`commitmsg.shorten`).

Après ce correctif, kanban et budget repassés deux fois avec le code livré :

| Passage | Demande | Fin | Durée | Fichiers | Refus de sujet |
|---|---|---|---:|---|---:|
| 3 | kanban | réponse | 29 s | 4 | 0 |
| 3 | budget | réponse | 62 s | 6 (js/, css/) | 0 |
| 4 | kanban | réponse | 34 s | 3 | 0 |
| 4 | budget | réponse | 115 s | 4 | 0 |

Résultat : 4 tours sur 4 finis par une réponse, 0 marqueur, 0 refus de sujet. Les deux budgets ont leur script.
Pages : 3 sur 4 sans erreur JavaScript. Le budget du passage 3 lève une erreur dans son propre code : `app.js` crée
`new BudgetLogic()` sans lui passer les données, d'où « Cannot read properties of undefined (reading
'getMonthlyStats') ». C'est une erreur du code généré, pas une boucle. Sur ce banc local, Bird Runner n'est pas
configuré : la page n'est pas ouverte dans un navigateur et la réponse le dit (« Non vérifié dans le navigateur »). En
production, la vérification de la page relève les erreurs JavaScript (au chargement et après les clics) et les renvoie
au modèle avant qu'il conclue.

## Ce qui est en place

- `models.BIRD_35B_FACTORY.work_reasoning = False` : chaque étape de la boucle part sans raisonnement.
  L'interrupteur `REASONING_OFF` est reconnu par identité et devient `reasoning_effort: "none"` sur le fil ; aucun
  champ de requête ne peut le forger. Les réponses du chat gardent le comportement du fournisseur : seule la boucle
  a été mesurée.
- `providers` : les quatre fournisseurs mesurés, puis le routeur. On ne passe au suivant que sur un refus qui prouve
  qu'aucune génération n'a eu lieu : 429, 503, ou 400 « model_not_supported ». Ni 500, ni 502, ni 504 : une
  génération déjà payée peut s'y cacher.
- Un raisonnement coupé n'est plus jamais relu comme une réponse. Un HTML aux « < » seuls échappés est décodé.
- Le sujet de commit trop long est raccourci.

Non changé, à mesurer à part : l'échantillonnage (glouton) de la route hébergée. Sur ctx 2, primeintellect a donné
2 pages et 2 JSON cassés sur 4 à température 0, contre 4 pages sur 4 à 0,7.
