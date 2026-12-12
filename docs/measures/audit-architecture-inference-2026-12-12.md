# Bird 35B Fast · Audit d’inférence et du parcours utilisateur

**12 décembre 2026** · Les durées de production et les essais locaux sont séparés. Les gains de latence restent à mesurer sur un trafic comparable.

## Décision

Bird 35B Fast annonce désormais **160 000 jetons** sur le site. L’Atelier respecte la plus petite limite connue. Garder cette valeur et tester sur une réplique la concurrence et le coût des tours longs avant de réduire encore la fenêtre. La valeur de configuration du site ne mesure pas la capacité physique de chaque emplacement sur le serveur.

1. **Comprendre les attentes de près d’une minute.** Huit exécutions démarrent leur première génération utile après 47 à 67 s. Même une entrée courte peut attendre. Il faut relever la file du serveur, ses redémarrages et les temps de calcul sur les mêmes appels.
2. **Comparer le débit réel à charge fixe.** Les mesures historiques du 10 décembre donnent 185,8 jetons/s, contre 111,0 sur l’échantillon Atelier récent. Les entrées, la charge et la méthode de comptage diffèrent. On ne peut pas attribuer cet écart à la fenêtre de contexte.
3. **Réduire les allers-retours d’un tour.** Le nombre médian de générations est de quatre. Un gain répété à chaque génération aide surtout le code, les présentations et les révisions de documents.

## Ce qui a été mesuré en production

Période du 11 décembre 2026 à 09 h UTC au 12 décembre à 09 h UTC. Compteurs et durées uniquement. Les populations correspondent à des niveaux différents du système. Ne pas additionner leurs durées, soustraire leurs percentiles ou les assimiler à des nombres d’utilisateurs.

| Périmètre | Nombre | Médiane | P95 |
|---|---:|---:|---:|
| Premier octet de la fonction Vercel `/api/chat` | 175 | 0,878 s | 1,876 s |
| Durée de la fonction Vercel `/api/chat` | 175 | 17,464 s | 187,742 s |
| Premier jeton enregistré par le moteur | 149 | 2,188 s | 47,014 s |
| Durée totale d’une exécution du moteur | 149 | 9,510 s | 85,966 s |
| Préparation de la requête par le relais Atelier | 22 | 811 ms | 1 466 ms |
| Premier jeton du relais, préparation comprise | 22 | 1,113 s | 4,018 s |
| Traitement de l’entrée par le serveur, Atelier | 22 | 171 ms | 2 445 ms |
| Décodage signalé par le serveur, Atelier | 22 | 601 ms | 12 101 ms |
| Durée du relais, une génération | 22 | 2,277 s | 13,857 s |

**Méthode.** Vercel Observability fournit les agrégats de fonction. Pour le moteur, quatre tranches de six heures de journaux de production ont été dédupliquées sur l’horodatage et les métriques numériques. Percentiles au rang supérieur sur les lignes accessibles. Les limites de rétention, les déconnexions et les exécutions sans événement final peuvent biaiser les résultats. Un premier octet peut être un événement de statut. Le premier morceau du moteur peut être de la réflexion ou un appel d’outil. Le temps jusqu’au premier texte lisible doit aussi être suivi côté navigateur.

### Chat et agent

- 149 événements de fin de traitement, dont 132 réponses, 14 ouvertures du canevas et 3 confirmations. Durée P90 de 51,134 s et maximum de 243,558 s.
- 740 générations. Médiane de 4 par exécution, P95 de 14, maximum de 36. Les durées cumulées autour des appels au modèle atteignent 2 752,1 s pour 3 198,3 s de durée cumulée des exécutions, soit 86 %. Ce rapport comprend réseau, attente et éventuelles reprises. Il ne mesure pas l’occupation GPU.
- 72,8 % des jetons d’entrée cumulés sont déclarés en cache. 13,0 % des jetons de sortie relèvent de la réflexion. Le cumul d’un tour additionne plusieurs lectures du même historique. Il ne mesure pas la taille maximale d’une requête.
- Les 33 exécutions sans outil ont une durée médiane de 4,197 s, contre 12,557 s pour les 116 avec outils. Les 17 exécutions avec au moins quatre appels d’outil représentent 37,0 % du temps cumulé. La difficulté de la tâche est un facteur confondant.
- Le premier jeton dépasse 10 s dans 14 cas. Huit valeurs se situent entre 47,014 et 67,138 s. Ces huit exécutions représentent 21,4 % du temps total. Le cas à 67,138 s cumule 424 jetons d’entrée hors cache sur trois générations. Un autre attend 63,237 s pour une génération de 11 jetons avec 6 700 jetons d’entrée hors cache. Une limite plus basse n’explique pas, à elle seule, comment éviter ces attentes.
- Des exécutions se chevauchent parfois. Les horodatages à la seconde et l’absence de visibilité sur les autres clients du serveur interdisent de reconstruire sa file de façon fiable.

### Où passent les secondes avant le premier jeton ?

Huit exécutions distinctes ont ensuite fourni les nouveaux compteurs du moteur. Deux premières générations ont mis 56,1 et 57,4 s avant le premier jeton. Le moteur attribue respectivement 54,0 et 54,8 s au traitement de l’entrée. Pour la seconde, la génération des 127 jetons de sortie prend 1,15 s sur un tour de 61,38 s. Aucune reprise réseau ni tentative de réveil enregistrée par Bird sur ces huit exécutions.

Une entrée comparable hors cache (10 808 jetons) a pris 3,18 s de traitement. Une autre avec 10 754 jetons en cache sur 11 100 a livré son premier jeton en 0,43 s. Cet échantillon ne distingue pas la file interne du serveur, la charge des autres clients ou un démarrage à froid. Il justifie de mesurer la variabilité du traitement de l’entrée et la réutilisation des préfixes à taille égale.

### Atelier et modèle

Qwen Code orchestre les outils. Le relais authentifié de Bird envoie les générations au modèle configuré. Le terminal isolé et l’accès à des domaines Web par l’intermédiaire de Bird ont des règles distinctes. Ouvrir le réseau du terminal ne résout pas la latence du modèle.

Les 22 appels en flux du relais étudiés concernent quatre tours et se terminent en HTTP 200. Le serveur signale 83,3 % de jetons d’entrée en cache. Le débit pondéré, somme des jetons produits divisée par la somme des durées de décodage, atteint 111,0 jetons/s. Même les deux sorties de 1 348 jetons se situent vers 111 jetons/s. Le [relevé du 10 décembre](energy-35b-fast-2026-12-10.json) porte sur six essais, avec 34 à 5 927 jetons d’entrée et des compteurs `predicted_n`. L’Atelier récent présente une médiane de 9 311 jetons d’entrée et utilise `completion_tokens`. Vérifier la révision du moteur, le type de GPU, le nombre de séquences, la quantification, les limites de puissance et le contexte effectif avant de conclure à une régression.

## Essai hors ligne sur la fenêtre de contexte

Rejeu des conversations françaises et anglaises de [context_fit_eval.py](../../scripts/context_fit_eval.py), avec le profil 35B Fast, les outils publics actifs, des réponses simulées et le tokenizer compatible Qwen4-35B-A3B. Son empreinte SHA-256 est `acfb8b5f1aefe5b6705cb33f4bd82e0525efcd6c26658f26a15397696983262e`. Il s’agit d’un test de taille et de conservation de l’historique. Il ne chronomètre pas un GPU et n’évalue pas la fidélité des réponses.

| Capacité par requête | Budget d’historique | Maximum par message | Entrée maximale normale / longue | Tours qui tiennent avec 8 192 jetons de sortie réservés |
|---:|---:|---:|---:|---:|
| 262 144 | 48 000 | 16 000 | 17 286 / 47 728 | 72 sur 72 |
| 160 000 (après mise à jour des consignes) | 48 000 | 16 000 | 17 279 / 47 721 | 72 sur 72 |
| 65 536 | 44 748 | 16 000 | 17 286 / 40 345 | 72 sur 72 |
| 32 768 | 11 980 | 5 990 | 17 286 / 19 941 | 72 sur 72 |

Pour les 24 tours standards, la taille maximale varie de sept jetons suivant la version des consignes. Réduire la capacité ne raccourcit donc pas automatiquement ces requêtes. Les 48 tours longs tiennent à 32 768 grâce à une réduction importante de l’historique, avec risque de perdre une contrainte, une source ou une version précédente. **Si seul le moteur passe à 32 768**, l’essai de désynchronisation échoue sur 32 des 48 tours longs.

La taille maximale de la fenêtre intervient dans la réservation du cache d’attention et parfois la concurrence possible. Le coût de traitement de l’entrée dépend surtout du nombre de jetons réellement lus, des préfixes réutilisés et du moteur. Le contexte déclaré via l’application ne prouve ni le réglage de la machine ni la taille disponible pour chaque requête.

## Modifications livrées et vérifications reproductibles

| Mesure locale | Avant | Après |
|---|---:|---:|
| Salutation seule « Bonjour ! », jetons de la première requête rendue | 10 237 | 1 048 |
| Corps HTTP de cette salutation | 38 442 octets | 4 617 octets |
| Demande de code / présentation / Excel, jetons | 10 256 / 10 275 / 10 278 | 9 987 / 10 006 / 10 009 |
| Accès au stockage du relais avant le modèle, deux plafonds | 5 | 3 |
| Accès au stockage par génération sans attente, comptage compris | 8 | 5 |
| Démarrage du serveur FastAPI | 2,32 s | 2,05 s |
| Premier texte du Studio en démo | 661 ms | 125 ms |
| Premier texte du chat avec modèle simulé | 625 ms | 304 ms |
| Fenêtre de 160 lignes sur 50 000 dans Excel, début / fin | 1,106 / 1,009 s | 0,294 / 0,427 s |
| Ouverture du même grand classeur dans Chromium, clair / sombre | 10,26 / 10,14 s | 1,41 / 1,52 s |
| Préparation des sources de l’aperçu Git sur 4 Mo synthétiques | 4,43 ms | 0,35 ms |

Les tailles de requêtes sont relevées avant l’envoi. La salutation isolée évite les descriptions d’outils superflues. Les vraies tâches conservent leurs outils. Le démarrage et le premier texte sont mesurés localement avec [bench_chat_startup.py](../../scripts/bench_chat_startup.py). Le tableur valide encore le XML complet. Le test Chromium conserve son seuil de 50 ms pour les tâches longues au défilement. Les scénarios locaux ne prédisent pas à eux seuls les gains en production.

Le relais regroupe les réservations machine et globales. Sur une horloge simulant 100 ms par aller-retour, le départ vers le modèle passe de 500 à 300 ms. L’admission, la révocation, l’expiration, la libération sur annulation et le comptage restent actifs. En cas de retour du stockage partagé, une réservation locale reste liée au stockage local. Il subsiste un intervalle entre la réservation et la confirmation de son expiration. Une coupure brutale pendant cet intervalle justifierait une réservation atomique côté stockage.

Les journaux distinguent maintenant `admit_ms` et `slot_retries` du délai total `waited_ms`. Le chat relève les en-têtes, le premier événement, le premier morceau interprété, les tentatives de réveil et les réessais. Le calcul du débit serveur ne retient que les appels où les durées et les jetons correspondants sont renseignés. Les nouveaux champs n’enregistrent ni texte, ni identifiant de compte, ni URL d’endpoint.

### Révisions de fichiers et reprise après un dépassement

Essais hors ligne avec le tokenizer Fast, les outils publics, le mode Auto et le modèle simulé. Le comptage inclut les messages et le catalogue tels que rendus avant la première génération principale. Les pièces réelles sont les fichiers de test de [test_office_edit_tools.py](../../tests/test_office_edit_tools.py). Les deux premières consignes reprennent le format de l’éditeur.

| Demande | Outils visibles avant / après | Jetons d’entrée avant / après |
|---|---:|---:|
| Word, page 1, remplacer Acme par Orion | 24 / 10 | 12 030 / 5 908 |
| PowerPoint, slide 3, change Plants to Operations | 24 / 10 | 11 847 / 5 779 |
| Résumer le document et faire une présentation illustrée | 24 / 24 | 12 012 / 12 012 |

Une substitution littérale unique sur une page ou une diapositive économise aussi l’appel de choix du niveau Auto. Les consignes multiples et les réglages manuels gardent leur fonctionnement. Le catalogue complet revient en cas d’erreur, de recherche d’outil ou de nouvelle instruction. [Tests de régression](../../tests/test_agent_review_focus.py).

Sur quatre lectures simulées, une limite volontaire de 14 000 jetons et une entrée de 16 021, le moteur conserve désormais les trois lectures les plus récentes en entier. La reprise atteint 13 085 jetons d’entrée en un refus contre 8 773 en deux refus. Les demandes de la personne et le dernier lot de résultats restent intacts quand le serveur fournit le décompte. [Tests de reprise](../../tests/test_context_gap.py).

## Expérience suivante sur Hugging Face

1. **Établir le témoin.** Lire la capacité réellement servie par séquence, la version de llama.cpp, la charge, la mémoire GPU, le taux de cache, les redémarrages et le nombre de requêtes en file. Le relevé du 10 décembre indiquait `--parallel 1`. Sa valeur actuelle reste à vérifier.
2. **Varier un réglage à la fois sur une réplique.** À concurrence serveur constante, comparer la référence à 131 072 puis à 65 536 par séquence. À contexte par séquence identique, comparer ensuite un et deux emplacements avec traitement par lots si la mémoire le permet. Selon la version, le contexte total peut être partagé entre les emplacements. Vérifier `n_ctx_per_seq` et aligner `BIRD_MODEL_35B_FAST_CONTEXT`. Vérifier aussi ce que Qwen Code réserve à sa sortie.
3. **Comparer des entrées similaires.** Mesurer une et deux requêtes simultanées, préfixes distincts puis rejoués, mêmes entrées et mêmes longueurs de sortie. Répéter avec des entrées proches des 9 000 jetons de l’Atelier. Suivre P50 et P95 du premier jeton, temps jusqu’au premier texte lisible, jetons/s par flux et au total, taux d’erreur et coût par tâche achevée. Un préfixe neuf ne simule pas un redémarrage du serveur.
4. **Cibler le mécanisme observé.** Si le délai augmente avec la concurrence et le décodage reste stable, essayer des files séparées pour les requêtes courtes et longues, ou une deuxième réplique si le coût le permet. Si les réveils dominent, chiffrer une réplique chaude. Si l’entrée domine, stabiliser les préfixes des outils et réduire les résultats redondants en préservant le cloisonnement des conversations. Si le décodage reste à 111 jetons/s sur la même entrée témoin, contrôler la révision, le placement des couches sur GPU et les réglages de cache avant de changer de format de poids.
5. **Valider le résultat.** Comparer aussi un site HTML/CSS/JS repris après fermeture, une révision ciblée de présentation et un classeur à formules. Conserver la variante plus rapide seulement si les livrables restent exacts et si les erreurs et la durée des tâches longues n’augmentent pas. En cas de régression, restaurer ensemble la capacité précédente du serveur et celle de Bird.

Le [banc d’essai](../../scripts/bench_inference.py) affiche son plan sans connexion réseau par défaut. L’option `--live` envoie des requêtes synthétiques sur l’endpoint configuré. `--expect-context` contrôle la fenêtre annoncée et ne la modifie pas. Les éventuels temps hors calcul comprennent aussi le réseau. Sans métrique explicite, la durée de file reste inconnue.

```sh
.venv/bin/python scripts/bench_inference.py --words 128 2048 --rounds 2
.venv/bin/python scripts/bench_inference.py --live --expect-context 160000 --rounds 2 --out temoin.json
# Après réglage séparé de la réplique et vérification de sa stabilité
.venv/bin/python scripts/bench_inference.py --live --expect-context 131072 --rounds 2 --out essai.json
```

Le connecteur Hugging Face disponible ne permettait pas de consulter les métriques privées du GPU ni d’administrer la réplique. Aucun changement de capacité, d’instance ou de facturation n’a été effectué. Les mesures de production proviennent des journaux Bird et de Vercel. Les comparaisons matérielles restent à exécuter.
