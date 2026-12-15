# Rechargement des conversations du compte

## 15 décembre 2026

Sur la version précédente, le navigateur attendait la santé du service, puis le compte, puis la première page des conversations. Il fallait rouvrir le fil terminé à la main. Lors de deux sélections rapprochées, une réponse réseau arrivée en retard pouvait aussi afficher le premier fil à la place du second. Les deux tailles d’écran ont reproduit cette course.

Le chat commence à charger le compte pendant le téléchargement de l’interface. Le serveur lit une fois la session et traite en parallèle la santé du service et les données de l’espace de travail. La première page contient au plus 200 entrées, sans le corps des conversations. Les outils de comparaison et d’export du Studio sont chargés à la demande. Le graphe JavaScript initial passe de 1 145 532 à 1 138 302 octets avant compression.

## Mesures locales dans Chromium

Cinq rechargements après une première navigation par combinaison, avec un cache HTTP déjà alimenté. Le serveur de mesure simule 40 conversations et ajoute 260 ms par appel API. Le temps est mesuré depuis le début de la navigation. Sur téléphone, le test ouvre le menu pour mesurer la première ligne visible. Le temps de lecture automatique comprend la récupération du corps et l’affichage de la réponse. Les chiffres sont des médianes de laboratoire. La charge du poste et l’animation du menu influent sur ces valeurs.

| Écran | Première ligne visible avant | Après | Réponse du fil visible après | Réouvertures automatiques |
| --- | ---: | ---: | ---: | ---: |
| 1 360 px, français, clair | 1 013 ms | 345 ms | 661 ms | 5 sur 5 |
| 360 px, anglais, sombre | 968 ms | 542 ms | 744 ms | 5 sur 5 |

Le point de départ est la révision `81269985`. Dans les dix rechargements témoins, un clic a été nécessaire pour afficher le fil. Le temps d’apparition de la première ligne dans le DOM sur téléphone passe de 959 à 374 ms. Le nouveau parcours a aussi retrouvé 211 conversations sur deux pages et rouvert le fil sélectionné deux fois. Deux autres essais ont confirmé la compatibilité avec une ancienne réponse de compte et l’option « Historique seul ».

## Contrôles de comportement

- `node tests/e2e/chat_reload.spec.js` utilise des réponses synthétiques dont le test contrôle l’ordre. Le chargement, le regroupement des lectures identiques, la priorité du dernier clic, le rechargement du deuxième fil, la saisie pendant le chargement, deux comptes avec les mêmes identifiants de conversation, la panne du profil et celle de la page suivante sont couverts au clavier et au tactile.
- `node tests/e2e/account_history_tabs.spec.js` associe des pannes simulées à un serveur Bird local avec stockage de test. Une observation supplémentaire sur cette version a confirmé un seul appel au profil et une seule lecture du corps à la réouverture. Les projets, réglages et agents conservent leurs propres lectures.
- La suite Python des comptes comporte 37 tests, dont les refus de synchronisation, les sessions expirées, la lecture restreinte et la reprise après une indisponibilité du stockage.
- Le contrôle avant publication a validé 1 614 tests JavaScript, 977 tests Python et 409 scénarios hors ligne sur 409. La suite Python a ignoré 32 tests. Le test du poids initial passe avec les seuils existants.
- La campagne générale de `scripts/check_chat_ux.py` s’est arrêtée pendant le 34e parcours. Dans `workbook_add_sheet`, le centre du bouton d’ouverture du tableur mobile n’était pas accessible juste après un téléchargement. Le même test a ensuite réussi au clavier et au tactile, suivi des deux variantes de `chat_reload`. L’origine de cet échec intermittent reste à isoler. La campagne générale n’a pas été rejouée intégralement.

## Site publié

La révision `04746185f058c8206e6ce1e5b6f52299f199c9ed` sert la version `cbcc17dc718b` sur www.askbird.io.
Les 71 fichiers JavaScript et CSS contrôlés correspondent aux fichiers testés.
Sur le site public dans Chromium, la première ouverture puis le rechargement ont chacun fait
un seul appel de démarrage au profil. Chaque réponse porte la directive `no-store`.
Trois lectures directes sans session ont pris 160, 193 et 217 ms. Aucune n’a exposé
d’historique. La lecture des changements et celle du tableau de bord administratif
sans authentification ont toutes deux renvoyé HTTP 401.

Sur cette interface publiée, les deux variantes de `chat_reload` sont passées avec des
réponses de compte synthétiques interceptées dans le navigateur. Les captures de la
sélection, du chargement et des erreurs ont été relues. La session du compte de test
précédent était terminée. Aucun compte client n’a servi à l’essai. Il reste à mesurer
les délais de bout en bout avec un compte connecté sur le service publié.
