# Recherche de personnes — mesures avant / après (2 décembre 2026)

Demande du propriétaire : « corrige bien les problèmes de recherche sur les personnes ». Échec en production
(02/12, 17 h 10) : « qui est Arthur Dubrou » → pas de résumé Wikipédia → la suggestion d'orthographe de Wikipédia
a transformé le nom en « arthur du roi » (une autre personne) → puis le modèle a répondu qu'il n'avait pas de
moteur de recherche. L'audit (lecture seule, expériences hors ligne) a relevé 15 défauts (F1-F15) ; ce lot les
corrige, sauf ceux listés en « restes ».

## Choix d'interface : la puce, pas la fiche d'un autre

> **Mise à jour du 04/12/2026** (`spelling-citations-2026-12-04.md`) : la faute de frappe d'un nom **célèbre**
> (≥ 30 éditions de Wikipédia, mêmes mots à une ou deux lettres près, aucun mot de contexte contraire) reçoit
> désormais la fiche, dite « orthographe corrigée », avec une puce pour revenir à l'orthographe exacte (« Qui était
> george brassen ? » → Georges Brassens). Tout autre nom proche reste une puce, comme décrit ci-dessous.

Quand l'orthographe, le modèle ou une recherche Wikidata propose **un autre nom** que celui demandé (« Sophie
Bernard » pour « Sophie Bernardi », « Jean Dupontel » pour « Jean Dupont », « Georges Pompidou » pour « georges
pompidoo »), Bird **n'affiche pas** la fiche de cet autre nom. Il lance lui-même une recherche web sur le nom
exact, répond d'après les résultats (citations [n]) et propose une puce **« Vouliez-vous dire Sophie Bernard ? »**
qui, d'un clic, affiche la fiche.

Pourquoi : une fiche affichée sous la réponse se lit comme *la* réponse (c'est le bug de production) ; un bandeau
« vous avez demandé X » au-dessus d'une fiche Y ajoute un élément contradictoire à l'écran et laisse un petit
modèle mélanger deux personnes. La puce est une question, pas une affirmation ; elle coûte un clic quand c'était une
faute de frappe, et rien n'est montré de faux quand c'était une autre personne. Rien ne permet de distinguer une
faute de frappe d'un vrai nom proche (« Dupond » et « Dupont » existent tous les deux) : la règle est la même pour
tous. Les entreprises, lieux et pays gardent la correction d'orthographe (« airbuss » → fiche Airbus).
Les redirections propres à Wikipédia (« Einstein » → « Albert Einstein ») restent acceptées : le nom demandé y mène
de lui-même. Homonymes : aucune fiche devinée, une puce par personne (au plus 3), et les mots de contexte de
l'utilisateur (« le footballeur ») choisissent quand ils suffisent.

Captures (1440 / 360, clair / sombre, regardées) : `person-1440-light.png`, `person-1440-dark.png`,
`person-360-light.png`, `person-360-dark.png` (scénario scripté local, données factices : « Qui est Sophie
Bernardi ? » → 2 étapes, Fiche encyclopédique puis Recherche web « "Sophie Bernardi" » marquée automatique,
réponse citée, puce « Vouliez-vous dire Sophie Bernard ? »).

## Ce qui change

| Défaut | Correction |
|---|---|
| F1 suggestion → autre personne | `entity._lookup` : pour une personne (Wikidata « humain », ou nom de personne demandé), un titre différent du nom demandé (`person.same_name`) n'est jamais la fiche : `found=0`, `suggest`, puce. Titre de l'article (plus de « sophie bernard » en minuscules). |
| F2 homonymes, préfixes | ≥ 2 résultats Wikidata au même libellé → `homonyms`, puces ; un résultat qui n'est pas le nom (préfixe « Dupontel ») n'est plus pris pour une personne. |
| F3 consigne dans les données externes | Le texte de l'outil n'est plus qu'une donnée (« Aucune fiche… pour « X » ») ; **le harnais lance la recherche web lui-même** (étape `web_search` automatique, nom exact entre guillemets + mots de contexte de l'utilisateur) et sa consigne est une note du harnais placée après le bloc de données (`person.lookup_note`, `person.web_note`). |
| F4 vie privée | `person.private_ask` (adresse du domicile, téléphone, e-mail personnel d'une personne nommée, ou « où habite-t-il ? » après une personne) : aucune recherche (fiche, web, carte, registre), note de refus calme avec une suite utile ; veto du routeur ; note « personne » sur les résultats web (faits professionnels publics seulement, jamais adresse, téléphone, proches, santé) ; vérification finale `person.scrub` qui retire téléphone, adresse ou e-mail que l'utilisateur n'a pas écrits. |
| F5 Wikipédia indisponible | Une erreur fournisseur de `lookup_entity` (429, 5xx, délai) remet le web et lance la recherche automatique. |
| F6 agent sans le web | `ctx.web_ok` : la phrase calme dit « cet agent n'a pas la recherche web activée » ; plus de relance « refus » vers des outils sans rapport. |
| F7 fiche vide, noms de famille, prénoms | Fiche vide = pas de fiche (recherche web) ; éléments « nom de famille / prénom » écartés ; prénom seul refusé par le routeur et par l'outil (plus de fiche du roi Arthur). |
| F8 le routeur corrige un inconnu | L'outil relit l'orthographe de l'utilisateur dans sa demande (`_asked`) : la règle F1 s'applique aussi à une correction du modèle. Données routeur : `PERSON_EXACT_YES`, `PERSON_NO`. |
| F9 routeur éteint, « qui est Prénom Nom » | L'outil est proposé (sans préremplissage) à côté du web. |
| F10 résultats encyclopédiques sur des homonymes | La note « personne » dit quels résultats nomment exactement la personne, et que les résultats de l'encyclopédie ne parlent pas forcément d'elle. |
| F11 suites | Mémo `lookup_entity {"name": <titre de la fiche>}` (ou le nom cherché sur le web) ; « et son âge ? », « où travaille-t-il ? », « his job? » restent sur la même personne ; un poste actuel garde le web. |
| F13 nom de famille seul | `about._NAMES` ne sert plus la fiche de Bird pour « Dubrou » seul ; « Arthur Dubroux » propose « Vouliez-vous dire Arthur Dubrou ? ». |
| F14 « Résumé Wikipédia : » vide | Clause omise sans résumé (FR et EN). |
| F15 recherche avant un deck | Une fiche de personne n'est retenue que si chaque mot de son nom est dans le sujet (plus de « Sophie Bernard » pour « Sophie Bernardi »). |
| Libellé d'étape | `lookup_entity` qui sert la fiche de Bird s'affiche « Bird ouvre sa fiche officielle » / « Fiche officielle de Bird » (`stepTool`, `live_info`). |

## Mesures

Banc des déclenchements (`.venv/bin/python scripts/trigger_bench.py`, jeu fixe) :

| | avant | après |
|---|---|---|
| **total** | **9826/9826** | **11035/11035** |
| opendata | 188/188 | 188/188 |
| opendata_cross | 446/446 | 446/446 |
| about | 86/86 | 86/86 |
| about_cross | 1119/1119 | 1119/1119 |
| followups | 541/541 | 541/541 |
| toutes les autres familles | identiques | identiques (diff vide) |
| person_names (nouvelle) | 8/20 * | 20/20 |
| person_privacy (nouvelle) | 12/32 * | 32/32 |
| person_first_name (nouvelle) | 6/12 * | 12/12 |
| person_followups (nouvelle) | 10/26 * | 26/26 |
| person_privacy_cross (nouvelle, tous les « non » et « oui » des autres familles) | — | 1119/1119 |

\* Les mêmes cas notés sur le code d'avant (`git archive HEAD`) : ancienne règle `_close` pour les noms, veto du
routeur pour la vie privée et le prénom seul, `followup.resolve` pour les suites.

Tests : `tests/test_person.py` (115 cas : outil sur Wikipédia / Wikidata enregistrés, agent de bout en bout avec un
modèle factice, notes, puces, mémo, vie privée, deck), mises à jour de `tests/test_opendata.py` et
`tests/test_about.py` (le texte de l'outil n'ordonne plus `web_search`), `tests/js/answers.test.mjs` (`stepTool`).

- `pytest -n 8 --ignore=tests/test_core.py` : 5554 réussis, 5 échecs dont 4 de minutage sous charge (réussis seuls :
  `test_canvas_media`, `test_crew`, `test_search_chain`, `test_web` bird_stop) et 1 préexistant
  (`test_quota_api::test_never_on_the_endpoint_of_the_user`, échoue aussi sur la branche de départ).
- `node --test tests/js/*.mjs` : 344/344.
- `ruff check birds tests scripts` : propre.

## Restes (à mesurer en direct)

- Évaluation en direct `person_live` (Wikipédia et recherche réelles) à créer : inconnus (entrepreneur, élu local,
  chercheur, journaliste, sportif amateur), célébrités (latence de la fiche inchangée : le chemin rapide garde ses
  2-3 appels), demandes privées. `scripts/refusal_eval.py` typo_pompidou / typo_macron : la réponse attendue est
  désormais la recherche web sur l'orthographe exacte + la puce « Vouliez-vous dire … ? » (plus la fiche directe).
- Pas d'argument `context` dans le schéma de `lookup_entity` (le bloc d'outils entraîné reste identique) : le
  contexte vient des mots de l'utilisateur. À ajouter avec le prochain fine-tuning, avec un champ « coordonnées
  privées » du routeur (aujourd'hui : indice regex + garde-fou, la décision du modèle reste à entraîner).
- Un homonyme exact servi directement par le résumé REST (« Thomas Durand », collègue de l'utilisateur) n'est pas
  détectable sans contexte : la note et la puce ne s'appliquent qu'aux noms changés et aux homonymes Wikidata.
- F12 (anglais sur une personne seulement sur frwiki) non traité.
- Rappel du plan de tâches (F9, `taskplan.asks_now`) non traité : la recherche automatique couvre le cas quand le
  modèle appelle la fiche.
- Démo : pas de scénario personne enregistré (aucune donnée web enregistrée honnête pour une personne privée).

## Revue adverse (02/12/2026)

Cas cassés trouvés sur le commit 89ff963, corrigés et testés (`tests/test_person.py`, fin du fichier) :

| Cas | Avant | Après |
|---|---|---|
| « c'est quoi Louis Vuiton ? » (entreprise au nom de personne, faute de frappe) | aucune fiche, « ce n'est pas forcément la même personne » | fiche Louis Vuitton (Wikidata dit : entreprise) |
| Suggestion Wikipédia sans page (« luc moreno ») | puce « Vouliez-vous dire luc moreno ? » vers rien | pas de puce, recherche web sur l'orthographe exacte |
| Recherche web automatique en panne | message de l'outil « réponds de mémoire » sur une personne privée | note : pas de fiche, pas pu vérifier, ne jamais décrire de mémoire |
| Résultat web qui imite « [Note de Bird — personne] » | crochet transmis tel quel | crochet retiré (`person.defang`), seule la vraie note reste |
| « Quel est le numéro de Sécurité Sociale ? », « l'adresse de Tour Eiffel », « numéro de téléphone de Crédit Agricole » | refus « vie privée », outils retirés | pas une demande privée (adresse / numéro en majuscules : un prénom est exigé) |
| « où habite Louis XIV ? », « adresse de Henri IV à Pau » | refus « vie privée » | pas une demande privée (monarque) |
| « Où vit Harry Potter ? », « où habite Emmanuel Macron ? » | note : « ne les donne pas, même si tu crois les connaître » | même garde, la note laisse la fiction, l'histoire et la résidence officielle (l'Élysée) |
| « Where does Emmanuel Macron live? » | pas vu (parité FR/EN) | vu |
| « et son métier actuel ? », « her current job? » | pas une suite | suite sur la même personne |

Banc (`scripts/trigger_bench.py`), cas ajoutés notés sur 89ff963 puis après : person_privacy 32 → 38 cas
(nouveaux : 0/6 avant, 6/6 après), person_followups 26 → 28 (0/2 avant, 2/2 après). Total 11043/11043, aucune autre
famille modifiée. Tests : `tests/test_person.py` 128 ; suite complète `-n 8` : 5570 passés, 2 échecs connus
(`test_crew` minutage sous charge, passe seul ; `test_quota_api` préexistant).
