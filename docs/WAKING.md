# Démarrage du modèle : la fenêtre d'attente et son mini-jeu

Le modèle hébergé s'éteint quand il ne sert pas (mise à zéro de l'endpoint, sobriété). Quand quelqu'un écrit à Bird
pendant qu'une machine démarre, une fenêtre calme s'ouvre au lieu d'une carte d'erreur ou de la carte d'ouverture.

## Ce que voit la personne

- **Titre** : « Bird démarre une machine pour vous ».
- **Une phrase honnête** : « Bird est soucieux de son énergie : ses machines s'éteignent quand elles ne servent pas, et
  une nouvelle machine démarre pour répondre à la demande. » Vraie dans les deux cas (démarrage après inactivité ou
  machine de plus) : le serveur ne connaît pas le trafic, la fenêtre ne l'affirme donc jamais.
- **Une barre de chargement** : temps écoulé rapporté à un démarrage estimé à **10 minutes**
  (`WAKE_TYPICAL_S = 600` s dans `waking-data.js` : estimation du propriétaire du 09/12/2026, pas une mesure par
  démarrage), courbe adoucie qui atteint ~85 % à 10 min puis avance lentement, plafonnée à 97 % : jamais pleine
  avant que le modèle réponde. Elle compte depuis `waking_since` de `/api/health` : un rechargement ne la remet pas
  à 0. Temps écoulé (« 42 s », puis « 3 min 05 s »), « Comptez environ 10 minutes : encore N min environ. », puis
  « C'est un peu plus long que d'habitude » au-delà. `role=progressbar`.
- **« Me rappeler quand Bird est prêt »** : l'action principale de la fenêtre. Au clic seulement, le navigateur
  demande l'autorisation de notifier ; le rappel armé (« Rappel activé », un second clic le retire) envoie une seule
  notification quand le modèle répond et que la page n'est pas au premier plan (« Bird est prêt : votre message est
  parti »). Notifications refusées : la fenêtre le dit, le titre de l'onglet continue d'indiquer l'état. Aucun
  service tiers : c'est la notification du navigateur, la page reste ouverte.
- **« Prêt »** dès que `/api/health` dit `ready` (demandé après 1 s puis toutes les 5 s pendant que la fenêtre est
  ouverte : seul sondeur alors, « Me prévenir » s'appuie sur lui) ou dès que le modèle écrit ; la fenêtre se ferme seule
  1,4 s plus tard (2,6 s avec « Votre score : n » à côté de « Prêt » si une partie était en cours). Si la santé dit
  `down` pendant qu'elle est ouverte, elle se ferme et la carte de pause (ou d'ouverture) prend le relais.
- **Le message est gardé** : s'il est encore en route, le serveur attend la machine ; si son temps s'épuise
  (erreur `waking`), « Me prévenir » est armé tout seul et le message repart dès que le modèle est prêt (vérification
  toutes les 5 s fenêtre ouverte, 30 s fermée). La personne peut fermer la fenêtre (« Fermer », Échap) : elle ne
  revient pas pour la même attente, un nouveau message la rouvre.
- Elle s'ouvre aussi une fois à l'arrivée sur le chat si le modèle démarre ; la fenêtre étant modale, elle dit
  « Fermez cette fenêtre pour écrire votre message : il partira dès que Bird est prêt. »

## Le mini-jeu « Bird décolle »

Dans l'esprit du dinosaure de Chrome : le symbole Bird (les deux ailes) court sur le sol ; Espace, ↑, clic ou
toucher le font battre des ailes (deux fois en l'air au plus) pour passer les cheminées, rester sous les nuages de CO₂
bas et ramasser des feuilles (+5). Aucun obstacle pendant les premières secondes (le premier apparaît à 2,5 s : un
seul battement tient plus de 2 s). Ailes en deux images, petit rebond en course ; à la chute, courte secousse et
fondu (aucun en animations réduites) et « Touché » sur la scène ; un appui dans les 400 ms qui suivent la chute est
ignoré (c'est le même appui). Sur écran tactile : « Touchez pour battre des ailes ». Vitesse qui monte doucement,
score et record (`localStorage`, enregistré dès qu'une partie le bat : fermer en pleine partie ne le perd pas ; sans
erreur en navigation privée), pause quand l'onglet est caché, canvas au `devicePixelRatio` en `requestAnimationFrame`, couleurs
des jetons du design system (clair/sombre). Animations réduites : scène fixe, « Jouer » lance une partie au ralenti.
Chargé seulement à l'ouverture de la fenêtre (`waking-game.js`, `waking.css`), aucune ressource tierce.

## Ce qui n'est jamais « hors service »

`/api/health` ne dit `down` (et la carte d'ouverture n'apparaît) que pour un endpoint en erreur, en pause, refusé, ou
injoignable après deux essais (`ConnectError`, mais aussi un `ConnectTimeout`, `PoolTimeout` ou `WriteTimeout` : la
requête n'est pas partie). Une lecture qui expire (`ReadTimeout` : connecté, le proxy retient l'appel pendant le
démarrage) ou un 502/503/504 se lisent `waking` ; un 429 se lit `ready`. Une première sonde pas encore finie se lit
`probing` : ni fenêtre ni carte d'ouverture sur une supposition, la page redemande toutes les 1,5 s et n'ouvre la
fenêtre que sur un `waking` confirmé. Un tour en direct qui reçoit 502/504 prend le même chemin calme que 503
(attente, puis erreur `waking` et « Me prévenir »). Pendant un démarrage, l'état est redemandé toutes les 8 s (30 s sinon). Un tour qui
échoue une fois sur une connexion n'est plus noté « hors service ».

## Code et tests

`birds/web/static/waking.js`, `waking-data.js`, `waking-game.js`, `waking-i18n.js`, `waking.css` ; `app.js` (ouverture,
envoi automatique), `turns.js` (carte d'ouverture), `birds/harness/llm.py` (`status`), `birds/web/endpoint.py`
(`model_state`). Tests : `tests/js/waking.test.mjs`, `tests/test_health_public.py`, e2e `tests/e2e/waking.spec.js`
(faux serveur `tests/fixtures/fake_vllm.py --wake-seconds`, 1440 et 360 px, clair et sombre, animations réduites).
