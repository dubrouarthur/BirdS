# « Réflexion · 4 s · 310 jetons » : la trace dit ses jetons (10/12/2026)

Changement 5 de l'étude Kimi (idée de Kimi CLI « Thought for Xs · N tokens », MoonshotAI, Apache-2.0, et du
ThinkingBlock de Kimi Code, MIT : **idées seulement, aucun code repris**).

## Ce qui change

1. **Chaque réflexion dit son temps et ses jetons.** L'événement `thought` porte `tokens` (`agent.think_tokens`) :
   le compte du serveur pour la génération (`completion_tokens`, ou caractères ÷ 4 comme `meter.report` quand il
   n'en donne pas), réparti selon les caractères écrits avant `</think>` ; l'amorce envoyée avec la consigne n'est
   pas comptée ; une réflexion fermée par son budget compte toute sa génération. La ligne de la trace se lit
   « Réflexion · 0,7 s · 20 jetons » (EN « Thought · 0.7 s · 20 tokens », singulier « 1 jeton »).
2. **Un seul chiffre, partout.** `meter.report` → `reasoning_tokens` = somme des `think_tokens` des étapes, envoyé
   dans l'événement `usage`. Le reçu dit « 3 045 lus · 271 écrits, dont 99 de réflexion », le panneau Consommation
   a une ligne « dont réflexion » (avec son « d'où vient ce chiffre »), l'en-tête du vol et un bloc réflexion seul
   disent « Réflexion · 2,1 s · 99 jetons ». Total de la trace = chiffre du panneau (testé côté Python, JS et e2e).
3. **Replié par défaut, repli automatique.** Chaque réflexion de la trace est repliée ; la ligne d'activité ouverte
   pendant la réflexion se replie d'elle-même quand la réponse commence à s'écrire (rouverte, elle reste ouverte) ;
   la frise s'ouvre seule pendant le travail et se replie dès que la réponse arrive.
4. **Aperçu en direct sur 2 lignes** (au lieu de 3) : `block-size: 3em`, les mots les plus récents en bas, rien ne
   saute quand le texte grandit.

Fichiers : `birds/harness/agent.py`, `meter.py`, `birds/web/backends.py`, `static/{trace-data,turns,activity,
activity-data,reflexion,i18n}.js`, `answers.css`, `app.css`. Un serveur plus ancien (sans `tokens`) : seule la
durée s'affiche, rien n'est inventé.

## Mesures

**Exactitude du chiffre, 35B Fast en direct** (`scripts/think_tokens_probe.py`, 6 demandes FR/EN fixes, en série ;
llama.cpp envoie un jeton par fragment, les fragments `reasoning_content` sont le compte exact) :

| | valeur |
|---|---|
| jetons de réflexion réels (6 demandes) | 480 |
| estimés par `think_tokens` | 480 |
| erreur absolue cumulée | 12 (2,5 %) |
| erreur max sur une demande | 4 jetons |

**Bout en bout, 35B Fast derrière `scripts/serve.py`** (5 demandes, Faucon, réflexion activée) : pour chacune,
somme des `thought.tokens` = `usage.reasoning_tokens` (267/316, 136/210, 124/187, 304/393, 206/306 jetons de
réflexion / écrits), `tokens_kind` « counted ». Capture : `live-model-1280-light-fr.png` (« 6,5 s · 160 jetons »,
« 1,4 s · 144 jetons », reçu « 3 443 lus · 379 écrits, dont 304 de réflexion »).

| | avant | après |
|---|---|---|
| jetons de réflexion affichés | aucun | par réflexion + total (reçu, panneau, en-tête) |
| aperçu en direct | 3 lignes (65 px) | 2 lignes (43 px, ligne 22 px) |
| réflexion repliée à l'arrivée de la réponse | non | oui (e2e, 8 cas) |
| poids statique de l'app | 4 891 928 o | 4 897 022 o (+5,1 ko ; plafond 4 925 000 inchangé) |
| banc des déclenchements | 36 397 / 36 397 au mieux | 36 397 / 36 397 (aucun routage touché) |

## Vérifications

- `tests/test_thinking_trace.py` (part des jetons, budget fermé, somme = rapport, flux web), `tests/test_web.py`
  (clé `reasoning_tokens` de l'événement `usage`), `tests/js/trace-tokens.test.mjs` (FR/EN, singulier, total =
  panneau, repli, 2 lignes CSS), tous les tests node.
- `tests/e2e/thinking_trace_tokens.spec.js` sur la démo : 360/1280 × clair/sombre × FR/EN, aperçu 2 lignes, trois
  réflexions repliées avec « N s · N jetons », reçu = total de la trace, pas de défilement horizontal, aucune erreur
  de script/CSP. Captures regardées : `docs/screenshots/thinking-kimi-trace-tokens-2026-12-10/`.
