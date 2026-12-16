# Agencement, vision et reprise des conversations

Campagne des 15 et 16 décembre 2026 à partir de `f40cd064`. Les contrôles utilisent
des données synthétiques. Les essais locaux et la sonde de VM ne prouvent pas le passage
d’un compte réel par toutes les étapes de la chaîne.

Le contrôle de publication a validé 1 636 tests JavaScript, 2 183 tests Python et
409 scénarios de référence hors ligne. Les 32 tests ignorés sont exclus. Les 49 tests
des pages juridiques ont aussi réussi. Un essai supplémentaire avec un projet et un
fournisseur simulé a donné une seule revue et un seul relevé de consommation.

## Point de comparaison public

Le [guide de présentation d’Anthropic](https://github.com/anthropics/skills/blob/main/skills/pptx/SKILL.md)
préconise d’examiner les pages rendues, de corriger les défauts et de vérifier à nouveau.
Le [guide de test web](https://github.com/anthropics/skills/blob/main/skills/webapp-testing/SKILL.md)
associe Playwright, l’inspection du DOM et les captures. Ces publications ne décrivent
pas les mécanismes privés de Claude. Les seuils de Bird sont propres à cette implémentation.

## Résultats reproduits

- **Présentation.** Sur trois pages rendues avec LibreOffice, le contrôle antérieur
  laissait passer un libellé entièrement masqué. Le nouveau contrôle signale uniquement
  la diapositive 2. Dans la même zone, la diapositive 2 a zéro pixel du libellé visible
  et la 3 en a 202 après inversion des calques. L’intégration utilise le vrai Runner en
  local et un auteur simulé. Elle retient le premier fichier puis livre un seul fichier
  corrigé. Les tableaux et graphiques sont aussi pris en compte. Le contrôle porte sur
  un rectangle RVB opaque, sans rotation, couvrant entièrement un contenu de premier niveau.
- **Page.** Chromium a repéré trois défauts à 360 px et zéro à 1 280 px sur la même page.
  La mesure utilise les fragments de texte visibles au chargement, en pixels CSS.
  Elle ignore notamment les parents et enfants entre eux, les ellipses volontaires et les
  zones défilantes. Elle se limite à 400 nœuds, 256 fragments, 96 rectangles et quatre
  diagnostics par écran. Elle ne certifie ni le hors-écran ni tous les états interactifs.
  Les observations contiennent la balise, le type, la largeur et la position, sans contenu textuel.
- **Contrôle incomplet.** Une seule largeur mesurée peut être complétée par un chargement
  ciblé, sans rejouer les interactions. Les erreurs déjà vues restent présentes. Le plan
  distingue la page écrite (1/2), le brouillon (0/2) et la vérification terminée.
  Une réparation tronquée ne remplace jamais une version complète. Une feuille de style
  manquante peut être conservée si elle seule a été ajoutée, qu’une largeur a été mesurée
  et qu’aucun défaut n’a été observé. La vérification reste alors incomplète.
- **Vision.** Le profil de production de Bird35B ne transmet pas les images aux outils
  généraux. La revue auxiliaire envoie les captures sur un message utilisateur du même
  modèle et limite le retour à des catégories connues. Une réponse tronquée, tardive ou
  invalide ne produit aucune preuve de lecture. Un reçu concerne la révision examinée.
  Le test du transport HTTP utilise un fournisseur simulé.
- **Fin de génération hors ligne.** Deux instances locales, modèle simulé, fermeture du
  navigateur puis purge du flux simulée à +25 h. Une demande, aucune relecture du flux,
  une réponse et un seul canevas retrouvés sur mobile puis ordinateur, zéro erreur JS.
  L’écriture unique exige le même tour en attente, une conversation déjà synchronisée
  et le respect de ses quotas. Voir [conditions de reprise](RESUME.md).
- **VM privée avant publication.** Sur le point de contrôle autorisé, une machine
  éphémère créée avec le code candidat a exécuté le démarrage une seule fois.
  Interaction validée en 5,73 s. Témoin défectueux en 3,63 s avec détection du défaut
  JavaScript et du chevauchement mobile uniquement. Les deux captures sont décodées.
  La machine a été supprimée. Version du site alors en ligne `8f27c12990d6`.
  La sonde ne met pas à jour les machines déjà actives ni le service partagé.

## Vérification croisée du rendu

- **Galerie À propos.** Les trois planches téléchargées sur le site ont la même empreinte
  SHA-256 que les références locales. Les 20 diapositives recréées à partir de la galerie
  (8 couvertures, 6 pages de contenu, 6 graphiques) comportent 230 formes de premier
  niveau. Aucune alerte avant modification. Les 20 masquages volontaires sont détectés
  (17 textes, 2 graphiques natifs, 1 tableau), puis aucune alerte après correction.
  Deux séries ont été reconstituées approximativement. Il ne s’agit pas des fichiers source.
  Un panneau blanc déplacé derrière un graphique translucide pouvait faire tomber le
  contraste de 15,49 à 1,18. La consigne de réparation demande de préserver le fond
  et le contraste, y compris si le défaut géométrique disparaît.
- **Sites.** Sur 11 pages à deux largeurs, aucune fausse alerte de collision entre
  textes. Dans la variante Loire, le contrôle repère le chevauchement introduit sur
  les deux écrans et le rognage de 120 px sur mobile seulement. Une ellipse volontaire
  est ignorée. La grille de contrôle indépendante de Chromium a repéré les 10 défauts
  injectés de contraste, taille ou espacement et accepté les 4 témoins sains. Ces
  mesures n’évaluent pas la capacité du modèle à interpréter une image.
- **Fiche produit.** Le contrôle des textes laissait passer une collision entre des
  images et le prix. Une classe partagée changeait la grille et empêchait de cliquer
  sur une vignette à 7 largeurs sur 15. Après séparation des styles, zéro échec de
  320 à 1 440 px. La publication teste le changement de vue, la quantité, le panier,
  le débordement horizontal et la position des images à 360, 700 et 1 280 px.

## Production

La révision `6179eeee` a été servie sur www.askbird.io et le service partagé.
Le service partagé répond 200 et déclare le navigateur disponible, les sessions
séparées et le réseau isolé. Sur une nouvelle VM privée, l’interaction passe en
5,86 s, le témoin volontairement défectueux en 3,75 s. Les deux captures sont
décodées et la VM de test est supprimée.

Sur la sandbox partagée, la demande d’ajout de coordonnées sur le portfolio pâle
a bien ajouté la ligne en 29,3 s. Deux largeurs mesurées, zéro erreur JavaScript,
mais aucune revue visuelle exploitable. Le contrôle indépendant de contraste reste
en échec en thème clair. Ce cas interdisait de conclure à une page lisible.

### Deuxième série de corrections

- Dans le transport simulé de Bird35B, les données des images encodées comme du
  texte pouvaient réduire la réponse à 64 jetons et modifier le calibrage des
  requêtes suivantes. Le test utilise une image de plus de 100 ko. Les appels
  identifiés comme revues de captures conservent leur budget et le calibrage du
  texte. Une réponse tronquée ne vaut jamais confirmation. Le motif d’échec
  interne ne contient ni image, ni consigne, ni texte du fournisseur. Ces essais
  ne permettent pas d’attribuer l’incident de production à une cause unique.
- Dans Chromium, 14 pages sur deux largeurs en thème clair, 3 défauts de contraste
  attendus détectés aux deux largeurs et 11 pages sans signalement de contraste.
  Le titre et le paragraphe du portfolio avaient un contraste de 1,80 et 1,69.
  Le contrôle s’applique aux aplats opaques en sRGB. Les gradients, images,
  ombres, transparences et cas ambigus sont exclus. L’essai distinct en thème
  sombre ne fait pas partie des mesures automatiques de contraste en production.
- La carte du chat sépare les tests du navigateur et l’analyse visuelle des
  captures. Les défauts mesurés sont transmis pour réparation même quand la
  revue par le modèle échoue. L’interface montre le ratio et l’emplacement.
- Avant publication, la commande de démarrage de la VM stricte avec relais
  est passée de 16 022 à 14 547 octets pour rester sous la limite testée de
  15 000 octets. Vérification sur une VM privée éphémère, reprise et interaction
  réussies en 6,02 s puis témoin défectueux repéré en 3,42 s. Suppression confirmée.
- Nouvelle passe de publication, 1 638 tests JavaScript réussis, 2 222 tests Python
  réussis et 32 ignorés. Une alerte de dépréciation Starlette subsiste. Huit parcours
  Chromium rejoués après les changements de libellés, tous réussis (`session_web`,
  `chat_recovery`, `chat_resume`, `native_structure`, `native_mobile_text`, `pagecheck`,
  `pagecheck_steps`, `chat_plan`). Les largeurs d’écran de ces deux contrôles de page
  vont de 320 à 1 366 px en français ou en anglais.

## Parcours Chromium locaux

Les 100 noms distincts de `scripts/check_chat_ux.py` ont réussi en quatre groupes.
Une première requête à la santé de la démo locale a échoué pour `chat_duplicate_files`.
Six parcours ont ensuite été rejoués avec le dernier affichage des mesures, en français et
en anglais, au clavier et au toucher selon le scénario. Les captures des contrôles et de
l’ouverture du code ont été relues aux formats mobile et ordinateur.

| Parcours | Passage réussi | Rejoué sur l’interface finale |
| --- | --- | --- |
| `account_history_tabs` | 1 | Oui |
| `admin_access` | 1 | — |
| `admin_accounts` | 1 | — |
| `admin_cloud_pricing` | 1 | — |
| `admin_contacts` | 1 | — |
| `admin_factory` | 1 | — |
| `admin_image_name` | 1 | — |
| `admin_model_controls` | 1 | — |
| `admin_model_profiles` | 1 | — |
| `admin_overview` | 1 | — |
| `admin_plan_models` | 1 | — |
| `admin_quality` | 1 | — |
| `admin_subscriptions` | 1 | — |
| `atelier_completion` | 1 | — |
| `atelier_game_touch` | 1 | — |
| `atelier_resume` | 1 | — |
| `attachment_slides` | 1 | — |
| `canvas_three_zip` | 1 | — |
| `chat_compaction` | 1 | — |
| `chat_duplicate_files` | 2 | Oui |
| `chat_entity_cards` | 1 | — |
| `chat_file_batch` | 1 | — |
| `chat_image_edit` | 1 | — |
| `chat_plan` | 1 | Oui |
| `chat_pptx_preview` | 1 | — |
| `chat_quota` | 1 | — |
| `chat_recovery` | 1 | — |
| `chat_reload` | 1 | Oui |
| `chat_resume` | 1 | — |
| `chat_slice_resume` | 1 | — |
| `chat_storage_failure` | 1 | — |
| `cloud_arena` | 1 | — |
| `cloud_center` | 1 | — |
| `cloud_pricing` | 1 | — |
| `code_refresh` | 1 | — |
| `composer_split` | 1 | — |
| `consumption` | 1 | — |
| `factory_notice` | 1 | — |
| `footprint` | 1 | — |
| `github_connector` | 1 | — |
| `home_quick` | 1 | — |
| `home_stability` | 1 | — |
| `image_progress` | 1 | — |
| `kpi` | 1 | — |
| `kpi_compare` | 1 | — |
| `kpi_trend` | 1 | — |
| `model_capabilities` | 1 | — |
| `model_oss` | 1 | — |
| `model_picker` | 1 | — |
| `monthly_badge` | 1 | — |
| `ms365` | 1 | — |
| `ms365_pair` | 1 | — |
| `native_alignment` | 1 | — |
| `native_arrange` | 1 | — |
| `native_chart` | 1 | — |
| `native_coedit` | 1 | — |
| `native_covers` | 1 | — |
| `native_filmstrip` | 1 | — |
| `native_find` | 1 | — |
| `native_guides` | 1 | — |
| `native_image` | 1 | — |
| `native_layers` | 1 | — |
| `native_mobile_text` | 1 | — |
| `native_office_review` | 1 | — |
| `native_reading` | 1 | — |
| `native_recovery` | 1 | — |
| `native_size` | 1 | — |
| `native_structure` | 1 | — |
| `native_table` | 1 | — |
| `native_target` | 1 | — |
| `native_themes` | 1 | — |
| `native_upload` | 1 | — |
| `office_install` | 1 | — |
| `office_keep` | 1 | — |
| `office_tabs` | 1 | — |
| `pagecheck` | 1 | Oui |
| `pagecheck_steps` | 1 | Oui |
| `personal_brief` | 1 | — |
| `project_recovery` | 1 | — |
| `reflexion_slider` | 1 | — |
| `repo_manager` | 1 | — |
| `repo_picker` | 1 | — |
| `session_web` | 1 | — |
| `sso` | 1 | — |
| `studio_cloud` | 1 | — |
| `studio_conflicts` | 1 | — |
| `studio_draft_recovery` | 1 | — |
| `upgrade` | 1 | — |
| `workbook_add_sheet` | 1 | — |
| `workbook_address` | 1 | — |
| `workbook_chart_move` | 1 | — |
| `workbook_delivered_edit` | 1 | — |
| `workbook_draft` | 1 | — |
| `workbook_entry` | 1 | — |
| `workbook_resume` | 1 | — |
| `workbook_retry` | 1 | — |
| `workbook_selection` | 1 | — |
| `workbook_single` | 1 | — |
| `workspace_live` | 1 | — |
| `workspace_studio` | 1 | — |

## Contre-vérification sur le site et les deux environnements

Le 16 décembre, la version `abe449dfebcf` de www.askbird.io et le Runner partagé
ont servi la révision [1d863f26](https://github.com/dubrouarthur/BirdS/commit/1d863f268639dd85a612f67a229a3d3be51f2cb3).
Les 14 fichiers du chat et 3 fichiers d’administration contrôlés correspondent
octet pour octet aux sources. Le domaine court redirige vers le site. Les deux
routes personnelles interrogées sans connexion renvoient 401 sans cache.
Les 409 scénarios de référence hors ligne ont de nouveau réussi.

**Sandbox partagée, modèle réel.** Deux conversations temporaires indépendantes
sur le site avec la même page synthétique `light_grey_text` de
`evals/visual_fix/cases.py` et la même demande d’ajout d’une ligne de contact.
Après chaque essai, réouverture du fichier obtenu dans un Chromium local indépendant
avec `scripts/code_check.cjs`. Les pourcentages sont la part des éléments de texte
mesurables au seuil AA sur leur fond, arrondie au point de pourcentage.

| Mesure | Avant, 6179eeee | Après, 1d863f26 |
| --- | --- | --- |
| Durée de la réponse | 29,3 s | 58,9 s |
| Contrôles de page terminés | 1 | 3 |
| Analyse des images par le modèle | Indisponible | Terminée, 360 clair, 360 sombre, 1 280 clair |
| Ligne de contact ajoutée | Oui | Oui |
| Contraste clair | 25 % | 100 % |
| Contraste sombre | 92 % | 100 % |
| Erreurs JavaScript | 0 | 0 |
| Débordement horizontal à 360, 768 et 1 280 px | 0 px | 0 px |

Les deux versions conservent 408 caractères visibles aux trois largeurs. Au second
essai, une édition a échoué avant une nouvelle édition réussie. Le contrôle final
du modèle ne signale aucun défaut. La concordance avec les mesures indépendantes
sur cette page ne garantit pas l’absence de défaut sur d’autres documents. Les
différences entre ces deux tours ne permettent pas de séparer l’effet des mesures,
de la reconnaissance visuelle et de la variabilité du modèle.

**VM privée de production.** Après publication, démarrage unique, reprise réussie,
interaction en 5,94 s. Le cas volontairement défectueux a signalé l’erreur JavaScript
et le chevauchement à 360 px seulement en 3,76 s. Les deux captures sont décodées.
La VM éphémère a été supprimée. Cette sonde n’invoque pas le modèle.

## Historique du compte, gestion Git et contrôle après interaction

Essais de la série suivante sur la base de `1d863f26`. Les cas qui suivent sont locaux sauf mention
contraire. Aucun fichier fourni par un utilisateur n’est inclus dans le dépôt.

| Essai | Résultat |
| --- | --- |
| Première lecture du profil indisponible, puis rétablissement | 0 conversation sur 2 retrouvée avant correction, 2 sur 2 après |
| Retour au premier onglet pendant l’écriture d’une réponse | 2 requêtes PUT avant correction, 1 après |
| Nouveau profil, rechargement en français sur ordinateur et anglais sur mobile | 3 réglages actifs sur 3, refus explicites conservés |
| Livrable ZIP fabriqué pour le test | 408 653 octets récupérés à l’identique depuis le second onglet sur API simulée |
| Gestionnaire de dépôts, API locale et stockage Git isolé | 2 dépôts supprimés sur 2 après confirmation, liste relue vide |
| Modification du deuxième dépôt entre affichage et confirmation, serveur simulé | 1 suppression sur 3, arrêt sur conflit, nouvelle révision et dépôt créé entre-temps conservés |
| Chromium, erreur de démarrage localisée et trois actions prévues sur la même page WebGL | 4 lancements en 23,13 s avant, 1 en 8,47 s après. Les 3 actions ont réussi après correction et reprise |

Le dernier chronométrage est un échantillon unique sur une page synthétique. Une erreur de chargement
localisée rend les actions suivantes provisoirement inutiles. Elles restent à faire. Une erreur de clic
ou un avertissement audio ne déclenche pas cette règle. Le plan distingue les fichiers effectivement
modifiés des tâches validées. Après expiration du flux, il garde la liste et arrête son animation.

Avec un périphérique ALSA synthétique en panne, le test de clic échouait malgré deux captures initiales.
Chromium conserve désormais son horloge Web Audio sans sortie matérielle. Le clic passe dans ce test et
une exception JavaScript volontaire remonte toujours. Le cas de contrôle du site exige désormais aussi
le démarrage de Web Audio. Une mesure en VM privée éphémère a confirmé les interactions à 360 et 1 280 px,
la persistance de la session, l’installation unique et les deux défauts témoins. Machine supprimée après essai.

La capture supplémentaire est conditionnée au succès du geste comparé à l’état au repos. La comparaison
refuse une animation autonome, une saisie, un champ de formulaire ou une révision différente. La première
analyse visuelle ne reçoit que les vues initiales. Une image après action peut manquer sous charge même
si le geste réussit. Un essai l’a montré, puis les 28 tests ciblés sont repassés au vert. Le décodage
d’une image ne garantit pas à lui seul la jouabilité.

Contrôle de publication de cette série, 1 640 tests JavaScript et 2 301 tests Python
réussis, 32 ignorés, un avertissement de dépréciation, 409 références hors ligne réussies
sur 409. Après le lancement du contrôle général, les variantes avec bail dynamique ont
été vérifiées séparément, avec une révision courante et une révision modifiée. Le test
de reprise attend maintenant que la neuvième tâche reste présente et cesse d’annoncer
une exécution en cours à l’expiration du flux. Reprise et affichage du plan revérifiés en
français et en anglais. Le gestionnaire Git a été testé à 320, 360 et 1 280 px.

### Contre-épreuves sur le site publié à la révision `22cb186c`

Sur le compte Premium de test, Chromium a retrouvé la synchronisation active et
les sept dépôts du compte. Ouverture, sélection puis annulation de la suppression
groupée ont laissé les sept dépôts intacts, sans écriture ni erreur JavaScript.
La suppression effective reste testée sur stockage isolé uniquement.

Le parcours connecté en VM privée a livré un seul PowerPoint en 39,3 s. Les
trois diapositives ont été rendues à nouveau avec LibreOffice. Le graphique
natif contient les valeurs 120, 155 et 195. Le total de 470 et la hausse de
62,5 % concordent. Un autre parcours sur le Runner partagé a livré un fichier
HTML. Son bouton a été testé séparément à 360 et 1 280 px, hors réseau.

Deux échecs plus difficiles à voir ont conduit à renforcer les contrôles.

- Sur une ancienne image de VM, les deux clics réussissaient, mais seules les
  deux captures initiales remontaient. Le relais ignorait la demande de capture
  après action. L’adaptation au démarrage vérifie les empreintes de deux versions
  connues avant et après migration. Sur une nouvelle VM éphémère, le test a
  ensuite obtenu les vues 360, 1 280 et 1 280 après action. La sonde exige
  désormais cette dernière preuve et rejette une capture absente ou inchangée.
- Après fermeture d’un onglet, le projet pouvait être créé tandis que la réponse
  restait interrompue dans le compte. Les tests reproduisent un intermédiaire
  qui lit le flux jusqu’au bout sans navigateur. Si le navigateur semble encore
  présent, il dispose de deux secondes pour enregistrer sa copie après la fin
  du flux. Le serveur vérifie ensuite la révision, l’autorisation et l’identifiant
  du tour avant une unique tentative d’écriture du résultat complet. Aucun appel
  au modèle ou aux outils n’est répété. Cette opération ne restaure pas les
  réponses déjà expirées.

Les contrôles ciblés du relais, de la sonde et de la sauvegarde ont donné
141 réussites. La reprise après fermeture demande une vérification séparée sur
le site après publication du correctif.

### Compte Premium, fermeture pendant un projet et démarrage du catalogue

Sur le site à la révision `2a7e9ec5`, la première vérification de disponibilité
a échoué. Une fenêtre mobile indiquait une pause au démarrage et l’envoi restait
désactivé au bout de 28 secondes. Aucun message n’est parti depuis cette fenêtre.
Une lecture publique séparée et un nouveau chargement ont retrouvé Bird35B actif.
La sonde suivante a vérifié les deux largeurs et la capture après interaction,
la reprise de la VM et son retrait. La durée du contrôle de la page était de
6,23 s. Les défauts témoins JavaScript et de chevauchement mobile ont été détectés.

Sur le compte Premium de test, une seule demande de mini-site a été envoyée.
Chromium s’est fermé environ quatre secondes après la sauvegarde de l’identifiant
du tour. Une relecture authentifiée du même tour après 145 secondes a répondu
HTTP 200. Le flux a livré 257 événements et 23 étapes, puis une demande de suite
signée. Il n’y avait pas de réponse finale à enregistrer à ce stade. La session de
test a expiré et une nouvelle connexion a atteint une limite HTTP 429. La poursuite
du travail depuis une nouvelle fenêtre en production reste à vérifier.

Deux reproductions locales ont conduit aux changements suivants.

- Pendant la première lecture du choix des modèles, un modèle local en pause pouvait
  faire annoncer une indisponibilité générale. Ce résultat a été reproduit avec et
  sans tarification gérée. Le catalogue attend la confirmation si aucune route
  disponible ne permet de répondre. Les routes locales utilisables restent visibles.
  Le navigateur revérifie un état indisponible au démarrage à 2,5 s, 9 s et 24 s
  au maximum, sans envoyer le brouillon. Le scénario a échoué avant correction,
  puis réussi sur mobile en français et sur ordinateur en anglais.
- Après fermeture entre deux parties du travail, le second onglet annonçait une
  connexion interrompue et proposait aussi de recommencer. Avec un flux simulé
  de 23 étapes, il propose maintenant de poursuivre. Sur ordinateur au clavier
  et sur mobile au toucher, la lecture initiale n’envoie rien et le bouton transmet
  exactement une fois la suite signée. La conversation garde une seule question.

Le contrôle de publication a validé 2 321 tests Python, avec 32 tests ignorés
et un avertissement, et 409 scénarios hors ligne sur 409. Après ajustement de la
carte de reprise, les 1 640 tests JavaScript et 125 contrôles Python ciblés, dont
le budget des fichiers servis, ont été rejoués avec succès.
