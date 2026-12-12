# Réponses qui reprennent après une coupure

Si le réseau saute pendant une réponse (train, tunnel, passage du Wi-Fi à la 4G) ou si la page est rechargée, la
réponse **reprend là où elle était** au lieu d'être perdue ou refaite. Rien n'est généré deux fois : pas de Wh
dépensés pour un « Réessayer ». Idée n° 10 du relevé des interfaces open source (« flux reprenables »), écrite pour
Bird ; aucun code repris.

## Comment ça marche

1. `POST /api/chat` ne vit plus dans la réponse HTTP qui l'a demandé : le serveur lance le tour dans une tâche à part
   (`birds/web/live_turns.py`) et garde ses événements SSE (déjà signés, quota et carbone compris) en mémoire. La
   réponse HTTP les lit depuis le premier et porte l'identifiant du tour dans l'en-tête `X-Bird-Turn` (128 bits
   aléatoires).
2. La page compte les événements lus (`turn.resume = {id, n}`, gardé avec le tour). Si le flux se termine avant son
   événement final, ou se tait plus de 35 s, elle redemande `GET /api/chat/resume?turn=…&after=n` (essais à 0,4 s,
   1,5 s, 4 s, 8 s ; hors ligne, elle attend le retour du réseau jusqu'à 30 s) et lit la suite : la réponse continue
   à l'écran sans rien perdre ni répéter. Un message discret dit « Connexion perdue : reprise de la réponse… ».
3. Si le réseau ne revient pas à temps, la carte de la réponse dit « La connexion a coupé pendant la réponse » avec
   **« Reprendre »** (et « Réessayer » en second). « Reprendre » relit le tour depuis son premier événement : le
   serveur l'a peut-être fini entre-temps.
4. Après un **rechargement** pendant une réponse, la page voit que le dernier tour s'est coupé et que le serveur le
   garde peut-être : elle le reprend d'elle-même, depuis son premier événement (« Reprise de la réponse en
   cours… »). Pour cela, le tour en cours est enregistré sur l'appareil dès que le serveur l'a ouvert.
5. **« Arrêter »** prévient le serveur (`POST /api/chat/cancel`) : une connexion coupée n'arrête plus le tour, le
   bouton, lui, l'arrête vraiment. En général, le serveur arrête aussi le tour après 45 s sans lecteur.
   Un Atelier privé déjà lancé avec un reçu de reprise garde son budget initial.

## Bornes et confidentialité

- Les événements du flux restent en mémoire seulement. Ils sont effacés 2 minutes
  après sa fin.
- Jamais pour une conversation temporaire : le serveur n'ouvre pas de tampon, la réponse se comporte comme avant.
- 64 tours au plus par instance (les tours finis cèdent la place ; si tous tournent, le nouveau tour s'exécute sans
  reprise), 8 Mo d'événements par tour (au-delà, les événements déjà lus par tous les lecteurs sont lâchés ; une
  reprise qui en aurait besoin reçoit `turn_gone`).
- Mêmes gardes que les autres routes de la page : même origine, limite de débit.

## Retrouver un projet Atelier après une coupure

Pour un Atelier privé, le compte qui a lancé le tour doit aussi être connecté pour le reprendre ou l’arrêter.
Si le stockage chiffré est disponible, un reçu permet pendant 15 minutes de retrouver le résultat Git sur une
autre instance. Le reçu contient les références du projet, de la version et du canevas, la langue et le statut.
Il ne contient ni discussion, ni fichiers, ni sortie du terminal. Il suit la purge des sessions moteur à 24 h.

Si les lectures de la sortie ou de l’archive échouent à cause d’une coupure, Bird vérifie la tâche d’origine
sur le même Atelier isolé. Si la tâche est terminée et que le délai le permet, il récupère les fichiers sans
relancer Qwen, les commandes ou les tests. Il signale que la fin du travail reste à vérifier. Si la tâche tourne
encore ou que le délai est trop court, « Reprendre » reste disponible sur la dernière réponse tant que le reçu
est valide. Chaque clic envoie une seule lecture authentifiée à `/api/chat/resume?turn=…&project=1`, y compris
sur l’instance qui a terminé le flux. Si le travail est encore en cours, le bouton reste disponible. Rouvrir la
conversation ne lance aucune vérification automatique de cette sauvegarde.

La reprise exige le même propriétaire, la même machine et la même branche. Elle ne peut enregistrer de fichiers
que sur la version de départ et ne montre une version sauvegardée que si elle est toujours en tête du projet.
Une seule instance peut collecter le résultat à la fois. Si la machine disparaît avant la sauvegarde, le reçu
seul ne contient pas les fichiers. Un arrêt demandé depuis une autre instance est vérifié toutes les six
secondes pendant l’exécution.

## Sur Vercel

Le déploiement en ligne tourne en fonctions Vercel (Fluid compute, `maxDuration` 300 s dans `vercel.json`). Ce qui
est possible :

- **Coupure brève, même instance** : avec Fluid compute, une instance traite plusieurs requêtes et reste active tant
  qu'une requête est en cours ; le tour continue dans la tâche de l'instance qui l'a lancé, tant que sa durée tient
  dans `maxDuration`. Une reprise qui arrive sur **cette** instance lit la suite.
- **Reprise sur une autre instance** : la mémoire n'est pas partagée. En dehors de l’Atelier, la route répond `404 turn_gone` et la page
  affiche « Réessayer » avec la phrase « La suite n'est plus disponible sur le serveur ». Jamais d'erreur muette.
- **Après la fin de la réponse HTTP** : une fonction peut être suspendue quand plus aucune requête n'est en cours.
  Si la page a disparu, le tour peut donc s'arrêter plus tôt que les 45 s prévues ; c'est sans conséquence (rien
  n'est perdu de ce que la page avait, « Continuer » et « Réessayer » restent là).
- **Pour aller plus loin** (non fait) : écrire les événements dans le magasin partagé déjà utilisé pour les quotas
  (Upstash Redis, `BIRD_QUOTA_STORE`), chiffrés, avec une durée de vie de 2 minutes, pour reprendre depuis n'importe
  quelle instance ; ou rattacher la page à l'instance (affinité de session).

Sur Bird local et un serveur auto-hébergé (un seul processus), la reprise fonctionne pleinement.

## Code et tests

- Serveur : `birds/web/live_turns.py` (registre, lecteurs, bornes), routes dans `birds/web/server.py`
  (`/api/chat` → `X-Bird-Turn`, `/api/chat/resume`, `/api/chat/cancel`).
- Page : `app.js` (`reattach`, `resumeTurn`, `canResume`, le compteur `turn.resume.n`), carte « Reprendre » dans
  `turns.js`, phrases `rs.*` dans `chatux-i18n.js`.
- Tests : `tests/test_live_turns.py` (relecture depuis n'importe quel événement, battement de cœur, abandon, bornes,
  arrêt, conversation temporaire, même origine) ; partie `resume` de `tests/e2e/chat_ux.spec.js` (flux coupé puis
  repris au bon événement, réseau absent → « Reprendre », rechargement pendant une réponse, « Arrêter » prévient le
  serveur).
