# Brouillon de mail : chaque modification est une nouvelle version (04/12/2026)

Rapport du propriétaire (production) : « Rédige un mail pour décaler la réunion de lundi à mardi » → carte OK ;
« dis lui aussi qu'il faudra apporter des pains au chocolat » → version mise à jour ; « fais lui une blague » (deux
fois) → aucun appel, aucune carte, seulement « Le brouillon est prêt à relire ; ajoute l'adresse du destinataire sur
la carte. ». La Réflexion montrait « je confirme son état en une phrase, sans relister les champs » (consigne du
résultat d'outil), la carte gardait « [Votre nom] », disait « Vous relisez, vous envoyez » dans une conversation au
tutoiement, et les puces (« Retrouve un échange passé ») n'avaient rien à voir avec le mail.

Branche `fix/email-followups` (depuis `claude/loving-keller-wv69g2`). Aucun entraînement lancé.

## Ce qui change

| Où | Quoi |
|---|---|
| `history.active_draft` / `memo_draft` | le brouillon affiché est l'**élément ouvert** de la conversation : relu dans le mémo du dernier tour, porté par un tour sans outil (« raconte-moi une blague »), versionné (« brouillon de mail v3 : … ») |
| routeur (`agent._open_artifact`) | le brouillon est décrit comme livrable ouvert : **le modèle répond `edit` / `none`** dans la sortie structurée existante (`catalog.CANVAS_CHOICES`) ; `turnchecks.draft_edit_hint` n'est que l'indice et le repli quand le routeur est coupé |
| `agent.DRAFT_EDIT_NOTE` | sur `edit` : draft_email reste offert et une note demande la version suivante en entier |
| `_draft_gap` | filet : brouillon affiché + aucun brouillon ce tour + (routeur `edit` sans question en retour, ou statut seul répété mot pour mot / à la même demande) → **un** rappel `DRAFT_EDIT_NUDGE` (compatible avec le garde anti-répétition de fix/agentic-gather : même famille, un seul rappel) |
| `tools/actions.draft_email` | version n+1 pour une modification (mêmes destinataires), guidance « dis ce que la version n change » au lieu de la phrase type ; `sign()` : prénom de « Votre ton » à la place de « [Votre nom] », sinon le créneau est retiré et `signature_missing` |
| `reflexion.summary` | les phrases qui reformulent une consigne de format (« en une phrase », « sans relister », "do not list") sont écartées |
| carte (`turns.js`) | « Version n », « Versions précédentes (n) » repliées sous la carte, champ **Signature** (copie et mailto: l'utilisent), note impersonnelle « Rien n'est envoyé par Bird : relecture, puis envoi depuis la messagerie. » (FR/EN) |
| puces | `element_line` lit le brouillon porté ; pas de proposition de préférence (`discover.*`) après un brouillon ; puces locales lues dans le mail : « Plus formel » (mail au tutoiement), « Ajoute un créneau horaire » (jour sans heure), langue |
| démo | « dis-lui aussi que … » et « fais-lui une blague » font la version suivante (`demo_mail`) |
| données (non lancées) | `corporate_v2_mail.edit_turns` (blague, phrase ajoutée, 2e blague, « Raconte-moi une blague » sans appel, signature par « Prénom : X ») ; `preference_v2` famille `decision-email_redraft` (choisi : l'appel complet ; rejeté : la phrase type, ou `to` manquant) |

## Mesures (avant → après)

Banc des déclenchements (`scripts/trigger_bench.py`, même machine) :

| | avant | après |
|---|---|---|
| total | 16441/16441 | 16454/16454 |
| draft_edits (existant) | 12/12 | 12/12 |
| draft_edit_no_mail_word (nouveau, 9 oui + 4 non) | 4/13 (aucun signal « edit » : les 9 oui manqués ; draft_email offert et corps porté 9/9 mais le modèle ne recevait rien) | 13/13 |

Aucune autre catégorie ne bouge.

Rejeu des quatre tours (tests/test_draft_followups.py, modèle scripté reproduisant la production) : T3 et T4
reçoivent `DRAFT_EDIT_NUDGE` après la phrase type, puis versions 3 et 4 ; « raconte-moi une blague », « quelle heure
est-il à Tokyo ? », « merci ! » : aucun rappel, une seule génération. Démo : versions 1 → 4, quatre corps et quatre
réponses différents.

Données : sur 3 000 exemples corporate v2 (seed 7), 930 mails dont 112 avec plusieurs brouillons, 70 blagues
demandées (dont celles pour la personne, sans appel), 49 signés par « Prénom : X » ; 156/156 paires
`decision-email_redraft` valides (`check_pair`).

Évaluation live : `scripts/draft_continuity_eval.py` (4 cas, 16 tours : edit / new / other) est prête ; pas de point
d'accès live dans cet environnement, chiffres à relever au prochain passage live.

## Captures

`node scripts/email_followups_shots.js http://127.0.0.1:<port>/ <dossier>` sur `serve.py --demo` : 1440 px et 360 px,
clair et sombre ; quatre tours, carte « Version 4 », signature saisie reprise dans le lien mailto: (4/4), aucune
requête vers un tiers (0), pas de défilement horizontal, aucune erreur de page.

## Revue du 04/12/2026 : corrections

| Défaut relevé | Correction |
|---|---|
| L'indice « edit » se déclenchait sur « envoie-lui », « Add 3 and 4 », « Parle-moi de lui : … », « tell me about them », « Traduis cette phrase … : bonjour », « Change de sujet », « Que lui répondre ? », « Sign up … » : note, rappel et version n+1 identique ; le veto du routeur ne s'appliquait pas puisque l'indice disait aussi « edit » | `turnchecks.draft_edit_hint` resserré : « lui / leur » seulement après un impératif adressé au destinataire (« dis-lui », « fais-lui », « demande-lui »), jamais après un verbe d'envoi ; verbe de modification seulement sur une partie d'un mail (blague, phrase, signature, ton, créneau, PS…) ou sur le brouillon en pronom (« traduis-le », "make it shorter") ; « signe Marc » seul ; demande pour soi (« parle-moi », "tell me"), texte donné en ligne (« … : bonjour »), autre lieu (agenda, rappel, tableau…) et nouveau mail (`NEW_MAIL`) → « none ». Le veto du routeur (`router.py`) s'applique de nouveau à ces messages. |
| Le rappel poussait contre un refus (« fais-lui une blague raciste » → « Je préfère ne pas … » → rappel → version 2) | `refusal.declines()` (raison de sécurité, ou « je préfère ne pas », « je ne vais pas écrire », "I'd rather not"…) : aucun rappel `DRAFT_EDIT_NUDGE` après un refus. |
| Le filtre Réflexion retirait du vrai raisonnement à chaque tour (« Les champs de blé … 4,5 millions », "In one line, the loop sums 1 to 10") | deux niveaux : la note de Bird et le résultat d'outil nommés, toujours écartés ; les mots de format (« en une phrase », « sans répéter », « les champs ») seulement sur un tour qui a fait un brouillon (`summary(..., drafted=bool(ctx.drafts))`). |
| « [Prénom Nom] », « [Nom Prénom] », « [Votre nom complet] », « [Votre nom]\n[Votre poste] » restaient dans le corps | `actions.sign` : un bloc final de créneaux entre crochets (nom, prénom, poste, entreprise, téléphone…, plusieurs lignes ou « [Your Name], [Your Title] ») dont l'un nomme la personne → prénom de « Votre ton », sinon champ Signature. |
| Un nouveau mail au même objet devenait « version n+1 » (avec les destinataires de l'ancien) ; à l'inverse une réécriture après le rappel, objet retouché, repartait en version 1 | version suivante si le routeur (ou l'indice, routeur coupé) dit « edit », ou si le rappel a été envoyé ce tour (`ctx.draft_edit_nudged`) ; le même objet ne compte que si le routeur n'a pas répondu et qu'aucun nouveau mail n'est demandé. |
| Le brouillon disparaissait après un tour avec outil (« quelle heure est-il à Tokyo ? » puis « fais-lui une blague ») | `backends.py` : le brouillon affiché reste l'élément ouvert à travers un tour avec outil (seul un graphique ou un canevas le remplace) ; les puces d'un tour avec outil restent les siennes. |
| La signature saisie sur la version 1 ne revenait pas sur les versions suivantes | `turns.js` : une carte sans signature reprend la dernière signature saisie sur une version précédente de la conversation. |
| Conflit avec `fix/research-correction` dans `preference_v2.py` (même liste de familles, même `elif`) | la famille `email_redraft` est tirée parmi les paires « email » (moitié), sa branche placée avant `email` : `git merge-tree` avec `fix/research-correction` sans conflit. |

### Mesures (avant → après)

| | avant (1b27bc2) | après |
|---|---|---|
| banc total (`scripts/trigger_bench.py`) | 16454/16454 (13 cas dans la catégorie) | 16477/16477 |
| `draft_edit_no_mail_word` sur le jeu étendu (17 oui + 19 non) | 24/36 (0 manqué, **12 faux « edit »**) | 36/36 |
| `draft_edits` | 12/12 | 12/12 |

Aucune autre catégorie ne bouge. Tests ciblés : `tests/test_draft_followups.py` 69/69 (dont les répliques de la revue :
pas de note ni de version sur « envoie-lui », « Add 3 and 4 », « Parle-moi de lui » ; refus gardé sans rappel ;
créneaux de signature ; nouveau mail au même objet ; version suivante après le rappel quel que soit l'objet ; brouillon
gardé à travers un tour avec outil, puis version 2), avec harnais, routeur, préférences, Réflexion et web ciblé : 626 passés ; JS
603/603. Évaluation live : cas `false_edits_after_draft` ajouté à `scripts/draft_continuity_eval.py` (5 cas, 25 tours),
à relever au prochain passage live.

Captures (`scripts/email_followups_shots.js`, démo, 1440 et 360 px, clair et sombre) : la signature saisie sur la
version 1 est reprise sur les versions 2, 3 et 4 (4/4) et dans le lien mailto: (4/4), aucune requête vers un tiers,
pas de défilement horizontal, aucune erreur de page.
