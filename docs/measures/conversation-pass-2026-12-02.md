# Passe « conversation » n° 2 — 2 décembre 2026

Neuf constats confirmés de la zone conversation, corrigés et vérifiés. Banc des déclenchements : **11052/11052**
avant et après (aucune régression). Navigateur : `tests/e2e/conversation_pass2.spec.js` sur le serveur démo, 360 px
tactile et 1440 px, clair et sombre : **4 configurations, 0 échec**, aucune requête vers un tiers, aucune erreur
CSP, pas de défilement horizontal. Captures regardées : barre de tableau (360 sombre, 1440 sombre), saisie multiligne
(360 clair), édition en ligne (1440 clair), calque de dépôt (1440 clair).

| # | Constat | Avant | Après |
|---|---|---|---|
| 1 | « / », « ? », Ctrl+B, Ctrl+K dans une édition en ligne du canevas | titre coupé « … 2024 », v2 fausse, « 2025 ? » dans la zone de saisie | le texte reste dans l'édition ; Entrée enregistre **une** version entière (« … 2024/2025 ? ») |
| 2 | Modifier la 1re question écrasait le titre | « Mes fleuves » → « Cite quatre fleuves de France. » | « Mes fleuves » gardé ; un titre automatique suit la nouvelle question puis est reproposé |
| 3 | Fichier déposé hors de la zone de saisie | l'onglet ouvrait le fichier (Bird quitté) | dragover/drop empêchés partout ; calque plein écran « Déposez vos fichiers ici », fichier joint |
| 4 | Tableaux sans copie ni export | copie de toute la réponse seulement | barre « Copier » (HTML + TSV), « CSV » (« ; » en français, BOM, cellules-formules neutralisées), « Excel » (.xlsx par make_sheet) ; 44 px au téléphone |
| 5 | Suggestions redondantes / coupées sur une apostrophe | « Ajoute un commentaire explicatif » sous « … avec un commentaire » ; « Change le type de la clé 'date » | écartées (`asked`, `cut`) |
| 6 | Langages de code | Rust, Go, Java, C/C++, C#, PHP, Ruby, Kotlin, Swift, R, Dockerfile : libellé minuscule, sans coloration, .txt | nom propre, extension (.rs, .go, .cs…), coloration famille C (mots-clés, chaînes, commentaires, nombres) ; bloc « ```c# » reconnu |
| 7 | Régénérer / raccourcis | « Régénérer » sous la dernière réponse seulement ; ↑ sans effet | « Régénérer » sous chaque réponse (nouvelle version à partir de là, pagineur) ; ↑ dans la zone vide modifie la dernière question ; Ctrl+Maj+; copie la dernière réponse ; Ctrl+Maj+F cherche dans les conversations ; listés dans « ? » |
| 8 | Entrée sur téléphone | envoyait le message | va à la ligne (`enterkeyhint="enter"`), le bouton Envoyer envoie ; Ctrl/⌘+Entrée envoie ; idem dans l'éditeur de question |
| 9 | Brouillon | suivait d'une conversation à l'autre | un brouillon par conversation (mémoire + `bird.draft.<id>` pour une conversation enregistrée, jamais pour un chat temporaire), effacé à l'envoi et à la suppression |

## Suggestions de suite (5) — mesuré avant / après

Garde-fou (pas du routage) dans `nextsteps.validate` : une suggestion « ajoute / donne / écris / fais … » dont
**tous** les mots de contenu de l'étiquette (verbe, articles, qualificatifs vagues et « section / diapositive … »
retirés) sont déjà dans la demande ou dans un titre de la réponse est écartée (`asked`).

- Seuil de 60 % proposé dans le constat, rejoué sur les 60 tours enregistrés (`followups-2026-11-28*.json`,
  `live-2026-12-02-followups-replay.json`) : **12 bonnes suggestions perdues** (« Ajoute une diapositive sur les
  outils numériques », « Donne l'adresse du musée d'Orsay »…), car l'invite répète le sujet pour être autonome.
  Abandonné.
- Règle retenue (étiquette, tous les mots) sur les mêmes 60 tours : 132 → 128 suggestions ; les 4 écartées sont
  bien des redites (« Ajoute une section sur le budget » sous « compte rendu : budget validé… », « Ajoute le point du
  12 », « Fais un brief du marché » sous « Fais le point sur le marché… », « Ajoute une section sur le recrutement »).
- En direct (modèle Bird-S-4B, 13 cas de `router_data.NEXTSTEPS_CASES`, dont le nouveau `code_asked`), une
  génération par cas, séquentielle : **12/13 → 13/13** cas conformes ; seule différence, « Ajoute un commentaire
  expliquant le tri » écarté sous une demande qui avait déjà le commentaire. Latence de l'appel inchangée
  (0,25-2,8 s, médiane 1,6 s) : le garde-fou est local. Détail : `conversation-pass-2026-12-02-nextsteps.json`.
- `cut_label` refuse aussi un guillemet droit ou courbe ouvert sur un mot et jamais fermé (« clé 'date »), sans
  toucher les apostrophes internes (« l'équipe », « d'exemple »).

## Charge de la page

`test_static_payload_budget` : 2 642 431 octets mesurés, plafond 2 645 931 (mesure + 3 500). `tablekit.js`
(2,6 kB) est chargé avec `modules.js`.

## Tests

- `node --test tests/js/*.mjs` : 356 réussis, 0 échec (nouveaux : `tablekit.test.mjs`, titres dans `conversation.test.mjs`,
  langages dans `rich.test.mjs`).
- `pytest -n 8 --ignore=tests/test_core.py` : tout passe sauf `test_quota_api::test_never_on_the_endpoint_of_the_user`,
  qui échoue aussi sur la branche principale (le bac à sable ne résout pas l'hôte de test) ; trois tests de temps
  instables sous charge passent seuls.
- `ruff check birds tests scripts` : propre.
- Navigateur : `conversation_pass2.spec.js` (ci-dessus). Les specs qui appuyaient sur Entrée dans la zone de saisie en
  configuration tactile envoient maintenant avec Ctrl+Entrée (même effet sur ordinateur) ; `conversation.spec.js` en
  m360-light passe, sauf R4 « le canevas ne s'ouvre pas » : au téléphone le canevas ne s'ouvre jamais seul (lot 2),
  constat antérieur à cette passe.

## Revue indépendante (même jour)

Deux défauts trouvés dans le code de la passe, corrigés, avec un test navigateur chacun (`conversation_pass2.spec.js`,
4 configurations, 0 échec ; les deux nouveaux contrôles échouent sur le code relu) :

- **« Effacer les conversations » laissait les brouillons** (`bird.draft.<id>`) dans le navigateur : le texte tapé et
  jamais envoyé survivait à l'effacement. `clearAll()` retire maintenant les clés, la mémoire et la zone de saisie ;
  une conversation évincée faute de place emporte aussi son brouillon.
- **Fichier déposé sur le canevas perdu** : le calque plein écran disait « Déposez vos fichiers ici » au-dessus du
  canevas, mais le canevas (qui n'a aucun dépôt de fichier à lui) refusait le dépôt en silence. Il est joint au message
  comme ailleurs.

Non corrigé, noté : Ctrl+Maj+; (copier la dernière réponse) n'est pas atteignable tel quel sur un clavier AZERTY (« ; »
sans Maj) ; `e.code === "Semicolon"` y correspond à la touche M. Le garde-fou `asked` des suggestions écarte aussi une
suite demandée mais absente de la réponse (il lit la demande et les titres, pas le corps de la réponse).
