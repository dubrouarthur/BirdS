# Tours longs dans la sandbox : la fenêtre pleine, puis « interrompue sans réponse » — mesures du 17/12/2026

## Le symptôme en production

Demande d'un visiteur (une page déchirée en bandes, un zip de 2,2 Mo et un scan) : 2 min 12, 26 étapes,
« scan-bandes.jpg — sans résultat », puis « La génération s'est interrompue sans réponse exploitable. ».

Journal de production sur 24 h (86 tours distincts) : 70 réponses, 11 passages au canevas, et 5 tours finis sans
réponse, tous après 17 à 36 appels d'outils :

| Heure (UTC) | Fin | Générations | Appels d'outils | Jetons de prompt cumulés |
|---|---|---:|---:|---:|
| 06:39 | `empty_output` | 24 | 21 | 541 783 |
| 18:10 | `empty_output` | 36 | 36 | 872 843 |
| 19:27 | `empty_output` | 30 | 26 | 625 504 |
| 19:29 | `malformed_output` | 26 | 22 | 525 755 |
| 19:47 | `malformed_output` | 22 | 17 | 478 724 |

## La cause, mesurée en local avec le vrai modèle hébergé et le vrai serveur de sandbox

Chaque étape ajoute au prompt sa commande et sa sortie. L'ajustement à la fenêtre (`Agent._fit_window`) ne raccourcissait
que le raisonnement et les programmes des outils de code, jamais la commande de `run_command`, jamais un résultat. La
fenêtre servie est de 32 768 jetons : le client abaisse `max_tokens` à la place restante (`llm.py`) et la sortie
s'arrête au bord. Le fournisseur rend alors un appel coupé étiqueté « tool_calls » (`malformed_output`) ou des
sorties vides (`empty_output`). La dernière réponse sans outil était demandée dans la même fenêtre pleine, et sautée de
toute façon après deux sorties vides. Enfin, une fois le budget de résultats du tour dépensé (`max_context_chars`,
60 000), chaque sortie de commande devenait « [truncated] » seul : le modèle travaillait à l'aveugle.

Même demande, données synthétiques (une page de recette coupée en 24 bandes mélangées, zip de 150 Ko), niveau Rapide :

| | Avant | Après |
|---|---|---|
| Durée | 82,5 s | 129 s |
| Générations / commandes | 33 / ≈ 30 | 41 / 39 |
| Prompt d'une étape | 11,6 k → 32 970 jetons | ≤ 22,5 k jetons (20,7–22,5 k dès la 18e) |
| Appels coupés | 2 (générations 30 et 32) | 0 |
| Fin | « Cette étape était incomplète. Aucune de ses actions n'a été exécutée. » | une réponse : méthode, ordre trouvé, page reconstituée (`page_reconstituee.png`), réserve, programme complet |

L'ordre trouvé après correction n'est pas le bon (5 voisins justes sur 23) : la réponse le dit (« plusieurs ordres
restent plausibles », vérification visuelle conseillée). C'est la méthode choisie par le modèle (profil de luminance
par ligne), pas le harnais.

## Les corrections

1. `_fit_window` : la commande de `run_command` compte parmi les programmes raccourcis ; quand la place laissée à la
   sortie passe sous la moitié du budget de l'étape, les résultats puis les programmes des étapes plus anciennes
   descendent par paliers (`SHRUNK_TURN` 400, puis `SHRUNK_TIGHT` 240 caractères), toujours les deux bouts, jusqu'à ce
   que le budget entier tienne. Le dernier lot, les mots de la personne et la demande ne sont jamais touchés.
2. La dernière réponse sans outil est ajustée à la fenêtre comme une étape.
3. La sortie de la dernière commande garde au moins 3 000 caractères (les deux bouts), même budget de résultats dépensé.
4. Après des étapes exécutées, deux sorties vides mènent à la dernière réponse, puis à la phrase d'abandon qui nomme ce
   qui a été fait (« J'ai déjà avancé : 26 commandes exécutées. … ») avec ses suites, jamais « La génération s'est
   interrompue » seule.
5. Boucle de travail : un appel coupé par la limite de sortie est reconnu même étiqueté « tool_calls » (JSON non fermé,
   ou jetons de sortie = `max_tokens`) et repris comme une coupure ; une fin vide après des fichiers écrits nomme ces
   fichiers et propose « Continuer ».

## Mesure 2 — boucle de travail, appel coupé forcé (sortie limitée à 3 500 jetons), la demande de la tondeuse rejouée

| | Avant 1 | Avant 2 | Après 1 | Après 2 |
|---|---|---|---|---|
| Fin du tour | `empty_output` | `empty_output` | réponse | réponse |
| Appels illisibles | 4 | 3 | 0 | 0 |
| Appels coupés repris | 0 | 0 | 2 | 1 |
| Étapes | 6 | 4 | 19 | 7 |
| Fichiers | `index.html` | `index.html` | `index.html`, `script.js` (22 211), `style.css` | `README.md`, `index.html`, `script.js` (13 452), `style.css` |

## Mesure 3 — Bird S 4B (fenêtre de 8 192 jetons), étapes de 1 300 jetons avec réflexion, résultats de 1 862 caractères

Le banc complet a montré que la première version raccourcissait les résultats dès que le budget entier de l'étape
(2 867 jetons) ne tenait plus, même quand la place restante suffisait largement. Le déclenchement attend désormais que
la place passe sous la moitié du budget (`tests/test_reasoning_trim.py`, faux serveur vLLM qui coupe à `max_tokens`).

| Étapes du tour | Code d'avant (d3a53c70) | Première version (02d264c8) | Version livrée |
|---|---|---|---|
| 3 | 0 raccourcissement, 0 étape coupée | 4 raccourcissements dès la 3e étape (il restait 2 793 jetons) | 0 raccourcissement, 0 étape coupée |
| 5 | 1 étape coupée (889 jetons de place), 10 appels | 8 raccourcissements, 0 étape coupée, 8 appels | 2 raccourcissements, 0 étape coupée, 8 appels |
| 6 | 1 étape coupée, 11 appels | 10 raccourcissements, 0 étape coupée, 9 appels | 2 raccourcissements, 0 étape coupée, 9 appels |

## Tests

- `tests/test_agent_window_overflow.py` (4) : un fournisseur qui sert exactement la fenêtre de 32 768 jetons, 30
  commandes de 2 000 caractères. Code d'avant : deux appels coupés dès la 15e commande (prompt de 31 578 jetons) ;
  après : 30 commandes, aucune coupure, une réponse. Les 4 échouent sur le code d'avant.
- `tests/test_work_native_cut.py` : 19 tests, 15 échouent sur le code d'avant.
- `test_empty_outputs_after_steps_still_answer_from_their_results` (2) et
  `test_empty_steps_after_a_write_name_the_files_written` : échouent sur le code d'avant (3 appels au lieu de 4,
  « La génération s'est interrompue »).
- `test_a_faucon_turn_of_several_tool_steps_fits_the_4b_window` (3) : résultats entiers à 3 étapes, aucune étape coupée
  à 5 et 6 ; échoue à 5 et 6 sur le code d'avant (une étape coupée).
