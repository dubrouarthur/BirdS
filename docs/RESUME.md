# Réponses qui reprennent après une coupure

Après une coupure, Bird peut relire un tour tant que le serveur le garde et que la page a reçu son identifiant.
**Reprendre** relit la réponse existante. **Réessayer** envoie une autre demande et peut donc répéter une action.

## Après fermeture de la page

Quand le serveur termine la réponse, il peut compléter directement la conversation
synchronisée. Un intermédiaire HTTP peut continuer à lire après la fermeture du navigateur.
Si un lecteur semble encore présent, le serveur laisse d’abord deux secondes à la page
pour enregistrer ses informations. Il doit ensuite retrouver le même tour en
attente, dans le même compte, avec son identifiant déjà sauvegardé. Une seule écriture
chiffrée est tentée, avec contrôle de révision, de consentement et des quotas du compte.
Le serveur ne recrée jamais une conversation supprimée.

Un résultat enregistré ainsi suit la durée de conservation de l’historique. La copie
technique de reprise demeure limitée à 15 minutes. Elle reste utile en cas de conflit,
de confirmation attendue, de réponse tronquée, de suite à exécuter ou de fichier trop
volumineux. Fermer le navigateur avant la première synchronisation ou interrompre le
processus serveur avant son dernier événement peut empêcher la récupération.

Si un travail long atteint une étape de relais, la page qui l’a lancé poursuit
automatiquement le travail. Une autre fenêtre qui retrouve cette étape commence par
relire le flux. Elle affiche **Poursuivre le travail**, le nombre d’étapes terminées
et **Reprendre**. Une lecture seule ne consomme pas le jeton à usage unique, car la
première fenêtre peut encore travailler. Une action sur **Reprendre** relit le reçu
et demande la suite signée. Le jeton ne fait pas partie du message enregistré.

## Quand le serveur tarde à répondre

Avant le premier en-tête, la page ne sait pas si le serveur a reçu la demande. Après une minute sans nouvelle,
elle signale que l’envoi est en attente. Si l’attente dépasse le budget annoncé par le serveur augmenté de
45 secondes, elle rend la main, conserve le message et invite à vérifier le résultat. Elle ne renvoie pas le
message automatiquement. Le bouton Arrêter reste disponible.

Une fois la réponse ouverte, un commentaire de connexion signale que le canal fonctionne. Il ne prouve aucune
progression de la tâche. Au terme du budget de lecture, un flux sans événement utile depuis plus de 35 secondes
déclenche une tentative de reprise si le tour est récupérable. Ces délais côté page portent sur l’onglet visible.
La limite d’exécution du serveur s’applique même lorsque l’onglet est masqué.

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
   cours… »). Pour un compte avec l’historique activé, la page demande la sauvegarde du tour dès la réception
   de son identifiant serveur. À la réouverture elle cherche la dernière réponse interrompue du compte.
   Une conversation temporaire ne rejoint jamais cet historique.
5. **« Arrêter »** prévient le serveur (`POST /api/chat/cancel`) : une connexion coupée n'arrête plus le tour, le
   bouton l'arrête. Le serveur arrête les réponses ordinaires après 45 s sans lecteur, sauf pour une
   réponse synchronisée avec un reçu chiffré ou un Atelier privé déjà lancé avec son propre reçu.

## Bornes et confidentialité

- Le tampon de l’instance d’origine expire 2 minutes après la fin de la réponse.
- Avec l’historique du compte, le client indique la conversation à chaque envoi. Le serveur vérifie
  les préférences et la correspondance avec le tour enregistré avant d’écrire les lots d’événements.
  Il chiffre ces lots avec la clé de données du service. L’accès expire 15 minutes après le début du
  tour. Les lignes suivent le nettoyage des sessions moteur au-delà de 24 heures. Un tour temporaire,
  local, invité ou sans historique n’utilise jamais cette copie.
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
encore, le navigateur suit automatiquement la sauvegarde en attente dans la conversation affichée.
Il effectue une lecture authentifiée `GET /api/chat/resume?turn=…&project=1&wait=1`. Le serveur attend
au maximum 180 secondes avec un contrôle toutes les trois secondes. Si la tâche n’est toujours pas terminée,
« Reprendre » reste disponible tant que le reçu est valide. Cette vérification ne renvoie ni la question,
ni les accords, ni les commandes. Une autre fenêtre peut reprendre le suivi du même travail.

La reprise exige le même propriétaire, la même machine et la même branche. Elle ne peut enregistrer de fichiers
que sur la version de départ et ne montre une version sauvegardée que si elle est toujours en tête du projet.
Une seule instance peut collecter le résultat à la fois. Si la machine disparaît avant la sauvegarde, le reçu
seul ne contient pas les fichiers. Un arrêt demandé depuis une autre instance est vérifié toutes les six
secondes pendant l’exécution.

## Quand le modèle devient indisponible

Bird vérifie si le même travail peut continuer sur un moteur Bird actif, compatible avec les
outils en cours et autorisé pour le compte. Il vérifie le prix, les droits et la période de facturation.
Une reprise après un refus temporaire du routeur peut aussi revenir sur la même destination.
L’interface indique ce qui s’est réellement passé. Une requête dont le traitement est incertain,
un arrêt explicite ou une action déjà exécutée ne justifient pas de relancer tout le tour.

Le compactage de la session a son propre indicateur. Une réduction du contexte de calcul conserve
l’historique du compte. Elle ne modifie pas les fichiers du projet.

## Sur Vercel

Le déploiement en ligne tourne en fonctions Vercel (Fluid compute, `maxDuration` 300 s dans `vercel.json`). Ce qui
est possible :

- **Coupure brève, même instance** : avec Fluid compute, une instance traite plusieurs requêtes et reste active tant
  qu'une requête est en cours ; le tour continue dans la tâche de l'instance qui l'a lancé, tant que sa durée tient
  dans `maxDuration`. Une reprise qui arrive sur **cette** instance lit la suite.
- **Reprise sur une autre instance**. Le lecteur authentifié retrouve le reçu associé au compte et au
  tour dans le stockage chiffré du moteur. Il lit les lots publiés à partir de son curseur. Après une
  fermeture complète, ouvrir le chat depuis l’historique reprend la lecture à zéro. Un refus temporaire
  entraîne jusqu’à quatre lectures au total. Le bouton Reprendre reste disponible pendant la fenêtre
  de récupération. Aucun de ces essais ne renvoie le message au modèle.
- **Fermeture de la page**. Pour ces réponses, la requête ASGI attend la fin du calcul et la dernière
  écriture même après déconnexion. Un arrêt explicite sur une autre instance révoque le reçu. Le
  producteur vérifie son état toutes les quatre secondes environ. Si le processus disparaît, le lecteur
  n’attend plus après 55 secondes sans renouvellement. La durée maximale de l’hébergeur reste applicable.
- **Limites**. Une fermeture avant la première sauvegarde de l’identifiant, une défaillance du stockage
  ou un arrêt du processus peuvent laisser un résultat incomplet. Seule la tranche déjà lancée est
  suivie. Un lecteur secondaire ne relance ni les outils ni la tranche suivante. Le navigateur
  enregistre le résultat complet dans l’historique lorsqu’il l’a reçu.

Sur Bird local et un serveur auto-hébergé (un seul processus), la reprise fonctionne pleinement.

## Code et tests

- Serveur : `birds/web/live_turns.py` (registre, lecteurs, bornes), `birds/web/history_replay.py`
  (reprise sur le compte, tests dans `tests/test_history_replay.py`), routes dans `birds/web/server.py`
  (`/api/chat` → `X-Bird-Turn`, `/api/chat/resume`, `/api/chat/cancel`).
- Page : `app.js` (`reattach`, `resumeTurn`, `canResume`, le compteur `turn.resume.n`), carte « Reprendre » dans
  `turns.js`, phrases `rs.*` dans `chatux-i18n.js`.
- `tests/e2e/chat_resume.spec.js` couvre les envois sans en-tête, les flux silencieux, l’arrêt et les commentaires de connexion seuls.
- Tests : `tests/test_live_turns.py` (relecture depuis n'importe quel événement, battement de cœur, abandon, bornes,
  arrêt, conversation temporaire, même origine) ; partie `resume` de `tests/e2e/chat_ux.spec.js` (flux coupé puis
  repris au bon événement, réseau absent → « Reprendre », rechargement pendant une réponse, « Arrêter » prévient le
  serveur).
