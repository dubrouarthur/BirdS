# Langue de réponse — mesures du 02/12/2026

Rapport du propriétaire (production) : interface en anglais, la personne écrit en français (« Fais une présentation
sur Gérard Larcher… », puis « ajoute des images ») ; les phrases du harnais (« I left the deck as it was… ») et les
libellés des cartes sortent en anglais.

**Cause.** L'app fixait `conv_lang` sur la langue de l'**interface** au premier envoi, sans lire le texte ; le serveur
ne la changeait jamais. Un message court (« ajoute des images », un seul marqueur) n'atteint pas le seuil de
`run_lang` (3 marqueurs) : toute la suite du tour (canevas, harnais, puces, consigne « write your whole answer in
English ») passait en anglais. Les cartes d'étapes, les widgets, la raison de confirmation, le mémo et la phrase
« inchangé » suivaient la langue de l'interface même quand le tour était français.

**Correctif.**

- `birds/harness/lang.py` : la langue écrite (accents hors noms propres, élisions, mots fréquents FR/EN, code, URL
  et citations écartés ; consigne + texte collé : la partie courte, la consigne, l'emporte). Rien de décidé → `None`.
- `birds/web/backends.py` : `decided_lang` / `pin_lang` décident la langue de la conversation **côté serveur**,
  à partir du premier message qui la dit (l'interface seulement en repli) ; le tour qui décide prend cette langue ;
  les suivants gardent `run_lang` (bascule seulement sur preuve forte), qui ne bascule plus quand la consigne de la
  personne est dans la langue de la conversation et que seul le texte collé est dans l'autre (« Résume ce mail :
  <mail anglais> »). La langue décidée part dans l'événement
  `user` (`conv_lang`) ; l'app la garde (`conv.lang`, `langFrom: "text"`) et la renvoie : le persona (préfixe en
  cache) ne change plus dans la conversation. Une ancienne épingle « interface » est abandonnée une fois.
- Cartes d'étapes, widgets en direct et finaux, raison de confirmation, mémo, phrase « inchangé », erreur « images »
  et cartes de l'équipe suivent la langue du tour, plus celle de l'interface. Le jeton de confirmation digère la
  langue décidée (même valeur à la confirmation).

## Jeu fixe

`tests/fixtures/reply_lang_cases.json` : **77 conversations, 121 messages** (FR/EN, courts et longs, sans accents,
noms propres accentués dans du texte anglais, URL, nombres, emoji, code, citations « » et "", consigne + texte collé
dans l'autre langue, bascules nettes en cours de conversation), rejoués sous les **deux** langues d'interface (242
décisions). 53 conversations ont servi à construire le détecteur (`dev`) ; 21 ont été écrites ensuite et passées une
seule fois, sans retouche (`holdout`) ; 3 (`followup_paste`) visent les suites avec texte collé dans l'autre langue,
ajoutées avec le garde de `run_lang`.

`.venv/bin/python scripts/bench_reply_lang.py -v --out docs/measures/reply-language-2026-12-02.json`

« Avant » rejoue le comportement d'origine (épingle = interface, `run_lang` d'origine, copié dans le script) ;
« après », les fonctions serveur actuelles et l'app qui renvoie ce que le serveur a dit.

| Mesure | Avant | Après |
| --- | --- | --- |
| Total (242) | 151 (62,4 %) | **240 (99,2 %)** |
| Interface FR (121) | 71 | 120 |
| Interface EN (121) | 80 | 120 |
| Premiers messages (2 × 77) | 103 | 152 |
| Suites (2 × 44) | 48 | **88 (100 %)** |
| `dev` (164) | 104 | 163 |
| `holdout` (66) | 40 | 65 |
| `followup_paste` (12) | 7 | 12 (8 sans le garde de `run_lang`) |
| Changements de persona après décision | 0 | 0 |
| Cas du propriétaire, interface EN (« Fais une présentation… », « ajoute des images », « merci ») | fr, **en**, **en** | fr, fr, fr |

Les deux échecs restants :

- « slides on generative AI » sous interface FR : aucun marqueur sûr (« on » existe aussi en français) → la langue de
  l'interface, donc FR.
- « convertis 100 dollars en euros » sous interface EN (`holdout`) : « convertis » n'est pas un mot fréquent de la
  liste et « en » est exclu (il existe en anglais) → indécidé → EN. Non corrigé pour garder le `holdout` honnête.

Une conversation qui commence sans rien dire (« ok », « Gérard Larcher ») prend la langue de l'interface, puis celle
du premier message qui la dit : le persona change une fois à ce moment-là (2 conversations du jeu), jamais ensuite.

## Autres contrôles

- `scripts/trigger_bench.py` : 6 872/6 872, inchangé.
- `pytest -q -n 8` : 4 041 réussis ; échecs connus du bac à sable (`tests/test_core.py`,
  `test_quota_api.py::test_never_on_the_endpoint_of_the_user`) et tests de minutage instables sous `-n 8`
  (`test_canvas_media`, `test_crew`, installateur) qui passent en série.
- `node --test tests/js/*.mjs` : 244/244.
- Tests ajoutés : `tests/test_reply_lang.py` (détecteur, épingle, cas du propriétaire de bout en bout par
  `/api/chat` avec interface EN : `conv_lang` « fr » aux deux tours, persona « Tu es Bird », canevas, équipe et
  harnais en « fr », aucune consigne « write in English »), `tests/js/conversation.test.mjs` (l'app garde et renvoie
  la langue du serveur, abandonne une épingle d'interface).
- Non mesuré ici : le modèle réel (endpoint non joignable depuis ce bac à sable). La langue de la réponse du modèle
  suit le persona et la consigne de langue, désormais correctes ; à confirmer en évaluation live.
