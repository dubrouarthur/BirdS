# Bird · Reprise du chat et remise des fichiers

## Ce qui a été reproduit

Avec la version `a2e896f` et des données fictives, un changement de conversation pendant la préparation de la requête pouvait associer le texte du nouveau fil à un envoi de l’ancien. Une photo en attente ou un fichier en cours de lecture pouvait aussi apparaître dans le nouveau fil. Ces essais locaux ne permettent pas d’établir si des conversations réelles ont été touchées.

## Contrôles de reprise

| Action | Résultat attendu et vérifié dans Chromium |
|---|---|
| [Changer de fil, de compte, de mode ou de serveur](../../tests/e2e/chat_isolation.spec.js) pendant l’envoi | Seul le texte du fil d’origine peut partir. En cas de changement de compte, de mode ou de serveur pendant la préparation, aucun envoi ne part vers la nouvelle destination. |
| [Sélectionner un fichier puis changer de fil](../../tests/e2e/chat_pending_files.spec.js) | La photo en attente reste associée à son fil dans la mémoire de l’onglet. Le document dont la lecture est abandonnée n’apparaît pas dans l’autre fil. |
| [Recevoir un refus de quota](../../tests/e2e/chat_quota_draft.spec.js) | Le message, sa citation et ses fichiers sont restitués si le champ est libre. Une nouvelle saisie est conservée et le message refusé reste dans le fil. Après un changement de compte, le refus de l’ancien compte ne bloque pas le nouveau et ne rétablit ni le texte ni les fichiers dans la barre de saisie. |
| [Retrouver un service disponible](../../tests/e2e/chat_recovery.spec.js) | « Vérifier » actualise le statut. Seule une demande explicite d’envoi au retour de Bird autorise la reprise automatique. Une annulation reste effective même si une réponse arrive ensuite. Après rechargement, une photo manquante doit être jointe à nouveau. |

Les quatre scripts couvrent 18 cas. Les réponses réseau sont contrôlées pour reproduire les délais et les erreurs. Les tests de [statut](../../tests/test_model_status.py) vérifient également qu’une ancienne sonde ne remplace pas le résultat d’un appel plus récent. La durée du cache pendant le réveil passe à huit secondes. Ce délai ne mesure pas le démarrage du GPU.

## Word et PowerPoint

Qwen Code décide de conclure le tour. Bird [inspecte les fichiers produits](../../tests/test_office_delivery.py) et [vérifie chaque format demandé](../../tests/test_office_turn.py) avant de confirmer la livraison. Un document vide et son éventuel aperçu PDF sont écartés. Un fichier valable reste accessible si un autre manque. Un fichier trop volumineux pour le chat est signalé.

Le contrôle porte sur le contenu des fichiers natifs, la cohérence du nombre de diapositives et la possibilité de joindre les fichiers. L’exactitude des chiffres, la qualité des textes et la composition visuelle doivent être vérifiées sur le rendu.

## Vérification du lot

La sélection Python couvre le chat, les Ateliers, le relais, les modèles et Office. Sur 1 131 cas, 1 115 ont réussi au premier passage. Après réduction de la taille du JavaScript, le contrôle du budget passe au même seuil. Les deux tests d’arrêt de l’installateur passent dans un conteneur avec processus d’initialisation. Treize tests d’isolation exigent des espaces de noms indisponibles sur le noyau de cette machine. Les 1 267 tests JavaScript passent.

La base PostgreSQL et le programme Qwen Code 0.29.9 sont locaux. Les réponses du modèle et du fournisseur de machines sont simulées dans ce lot. Les essais ne sollicitent pas de GPU et ne mesurent pas la capacité réelle de Railway.
