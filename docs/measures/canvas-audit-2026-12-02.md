# Audit du canevas (code, documents, présentations) — avant / après (02/12/2026)

Retour du propriétaire : « la création de code et de documents marche plutôt moyennement » ; puis, en production,
« ajoute des images » sur une présentation de 5 diapositives a répondu « I left the deck as it was ».

Point d'accès du modèle indisponible dans cet environnement (proxy : `www.askbird.io` refusé, aucune clé `BIRD_*`) :
tout est mesuré hors ligne, sur les **sorties réelles enregistrées du 4B** (`code-eval-2026-11-28-*.json`,
`progressive-2026-11-28-*.json`) et sur des jeux fixes passés par le vrai point d'entrée du serveur. « Avant » =
`d6140f4` (extrait et rejoué tel quel), « après » = cette branche.

## Faiblesses trouvées, par effet sur la personne

1. **« Ajoute des images » sur une présentation ouverte ne faisait rien** (production) — et la puce de la carte du
   deck envoie justement cette demande. Le format de modification n'a aucune opération « image » : quoi que le
   modèle écrive, rien ne s'appliquait, puis la phrase de repli. Même chose pour « illustre la présentation »,
   « enlève toutes les images », « sans images ».
2. **Les étoiles du Markdown s'affichaient dans les diapositives et les documents** : une puce
   « **Habitants** : jardiniers… » (25 dans les parties non-texte des sorties réelles du 28/11) montrait ses `**` dans
   l'aperçu, tandis que le .docx / .pptx les mettait en gras (aperçu ≠ fichier). L'export coupait en plus les deux
   dernières lettres d'un texte commençant par un `**` non fermé.
3. **La calculatrice réelle du 4B ne marchait pas, sans aucune erreur** : `onclick="append('7')"` appelle
   `button.append` (le chiffre part dans le bouton), `onclick="clear()"` appelle `document.clear`. Console vide,
   donc pas de « Corriger avec Bird ».
4. **4 pages réelles sur 9 n'avaient pas de `<meta name="viewport">`** (minisite, calculatrice, jeu, événement) :
   le fichier téléchargé s'affiche à 980 px sur un téléphone. Une page coupée dans un `<style>` / `<script>` / un
   commentaire avalait la suite.
5. **Une bibliothèque en ligne (Chart.js, Tailwind, Bootstrap, Google Fonts…) cassait l'aperçu en silence** : le
   cadre n'a pas de réseau, la CSP bloquait sans rien dire, la première erreur était `Chart is not defined`.
6. **Titres de repli faux** : « 6 diapositives sur le vélo en ville », « Cadrage », « 10 diapos », « Passe »
   (`convert.subject`, utilisé quand le modèle ne donne pas de titre, et par le tour progressif pour ses recherches).
7. **Une ligne tout en gras (« **Chiffres clés :** ») collée au paragraphe suivant** au lieu d'un sous-titre.
8. **En-tête du panneau sur deux lignes au bureau** (document : versions + 3 thèmes + 4 boutons) : la croix de
   fermeture seule sous le titre ; **⋯ de diapositive en disque noir** sur le coin des diapositives (téléphone,
   sombre).

## Corrections et mesures

| Mesure (jeu fixe)                                                      | Avant      | Après      |
| ---------------------------------------------------------------------- | ---------- | ---------- |
| Demandes sur tout le livrable (`bench_canvas_whole.py`, 28 cas)        | 10 / 28    | **28 / 28** |
| — images sur tout le deck / document (15 cas, dont les puces)          | 0 / 15     | 15 / 15    |
| — retirer toutes les images (3 cas)                                    | 0 / 3      | 3 / 3      |
| Titres de repli justes (`tests/test_canvas_subject.py`, 44 demandes des évaluations) | 17 / 44 | **44 / 44** |
| Marques `**…**` dans les puces, encadrés, tableaux des documents réels enregistrés (progressive-*.json), dessinées comme dans le fichier | 0 / 25 | 25 / 25 (règle commune testée en Python et en Node) |
| Pages réelles sans viewport après le tour                              | 4 / 9      | 0 / 9      |
| Gestionnaires masqués par le navigateur nommés (calculatrice réelle)   | 0 / 2      | 2 / 2 (erreur + « Corriger avec Bird ») |
| Bibliothèques en ligne nommées dans l'aperçu (cas de test)             | 0 / 4      | 4 / 4, jamais demandées au réseau, note visible |
| trigger_bench                                                          | 5914 / 5914 | 5942 / 5942 (famille `canvas_whole` ajoutée) |

Fichiers : `canvas-whole-2026-12-02-{before,after}.json`.

**« Ajoute des images »** : `patch.direct_ops` reconnaît une demande d'images sur tout le livrable (opération
`illustrate`) ; **Bird choisit** les diapositives ou sections où une chose réelle se montre et ce que montre chaque
photo (`pictures.ask`, un appel court en sortie structurée, validé ; les titres en repli) ; le harnais cherche des
images libres (Openverse, Commons : licence vérifiée, auteur et source gardés), garde ce qu'il a trouvé, et la
réponse liste chaque image avec sa place et son crédit ; la carte du deck est réaffichée (version suivante) avec
« Une autre image, diapo N » et « Sans images ». Rien trouvé : aucune nouvelle version, la réponse dit pourquoi.

À mesurer en direct (non exécuté ici) : `scripts/router_eval.py --canvas` sur les 28 cas (le champ `canvas` du
routeur doit dire « edit »), et la qualité du plan d'images du modèle sur les decks de `progressive_eval.py`.
