# Feuille de route

## Suivi du 17 décembre 2026

### Garde de la politique d'utilisation

[Mesures, décisions, captures](measures/policy-guard-2026-12-18.md) · [Console « Incidents »](ADMIN.md)

- Fait : verdict du modèle par sortie JSON validée (tentatives de détournement, et les deux demandes sans exception),
  carte « Demande refusée » (l'équipe prévenue seulement quand c'est vrai), enregistrement des incidents, e-mail
  immédiat pour le niveau grave, onglet « Incidents » de la console, conditions (`#usage`) et confidentialité
  (`#d-incidents`) au 18/12/2026, annonce dans l'app. Jeu fixe de 113 cas : rappel 26/26, 0 faux positif.
- À faire par le propriétaire : appliquer `20261218090000_policy_incidents.sql`, poser `BIRD_INCIDENT_TO` si besoin.
- Reste à faire : le jeu privé des cas graves tenu par l'équipe (`scripts/policy_live.py --cases`), les images
  envoyées (hors d'un garde de texte), la suspension d'un compte après des tentatives répétées (table dédiée),
  un récapitulatif des tentatives de détournement, le titre d'une conversation refusée (encore tiré des mots).

### Publier une app du canevas

[Fonctionnement, réglages, étapes du propriétaire, vérifié / non vérifié](PUBLISH.md)

- Lot 1 : bouton « Publier » sur une app du canevas, connexion Vercel dans un autre onglet, carte signée
  « Ce qui sera publié », étapes réelles, vérification de la page par le serveur avant « En ligne », ligne
  GitHub facultative (connexion existante), bloc Publication dans Réglages › Connecteurs, ligne du panneau Session.
- Lot 2 : « Publier la nouvelle version », carte « En ligne » dans le chat avec ses suites, « Gérer » (versions,
  retour à une version, « Retirer du web », « Déconnecter »), bêta par `BIRD_PUBLISH_BETA_EMAILS`.
  Reste à faire : le module de catalogue `publish_app` (entrée, exemples d'entraînement, cas d'évaluation).
- La fonction reste dormante sans `BIRD_VERCEL_CLIENT_ID` et `BIRD_VERCEL_CLIENT_SECRET` : la production ne change pas.
- Tout est vérifié contre un faux Vercel fidèle à la documentation ; rien n'est vérifié sur le vrai service. Avant
  d'activer : enregistrer l'intégration et lancer `scripts/publish_probe.py` (lot 0).
- Lot 3, « Garder les données » : le compte Supabase de la personne (OAuth + PKCE, jetons scellés et renouvelés),
  un de ses projets ou un nouveau, plan `bird.data.json` validé par schéma, SQL écrit par le serveur (RLS sur chaque
  table, rien de destructif), étape avant la mise en ligne, Réglages. Dormant sans `BIRD_SUPABASE_OAUTH_CLIENT_ID` /
  `_SECRET` ; vérifié contre un faux Supabase seulement (`docs/PUBLISH.md` § Garder les données).
  Reste à faire : faire écrire `bird.data.json` par le modèle de code (prompt + exemples + évaluations mesurés),
  la connexion Supabase Auth de l'app publiée, l'essai sur un vrai compte.

## Suivi du 16 décembre 2026

### Pièces jointes du chat

- Porter à 20 Mo cumulés les documents binaires envoyés au chat, y compris les
  documents précédents encore transmis. Pour les sources volumineuses, envoyer
  des fragments de 1,8 Mo avec progression et reprise. Vérifier le propriétaire,
  la taille et l’empreinte SHA-256 avant de traiter la demande. Les références
  expirent après 30 minutes. Le stockage chiffré suit le cycle de purge du moteur.
- Conserver les limites propres aux images, aux imports de projet, aux archives
  décompressées, aux fichiers produits et à la synchronisation de l’historique.
  Sans stockage partagé, le chat garde le transfert direct de 2 Mo par document.
- En local, rouvrir des PDF synthétiques de 5, 12 et 20 Mo avec le lecteur de
  l’agent et un modèle simulé. Contrôler 5,2 Mo dans Chromium à 360 et 1 280 px
  en trois fragments et un seul envoi du message. Les cinq parcours ciblés
  passent, dont les interruptions du stockage et le quota atteint. En démo,
  signaler la réception du binaire sans afficher ses octets comme du texte lu.

### Contrôles visuels et fermeture du navigateur

[Campagne, limites et résultats par parcours](AUDIT-2026-12-16-vision.md)

- Mesurer les fragments de texte réellement affichés dans Chromium à 360 et 1 280 px.
  Remonter les collisions et les rognages au modèle et dans les détails du contrôle.
  Calculer le contraste du texte sur les aplats de couleur sans attendre la revue
  par le modèle. Vérifier ensuite les fonds illustrés et les variantes sombres.
  Une largeur manquante peut faire l’objet d’une reprise ciblée sans rejouer les clics.
- Faire analyser les captures séparément par Bird35B Factory quand le délai le permet.
  Réserver la mention « images vues » aux réponses exploitables sur la version conservée.
- En présentation, signaler le contenu que recouvre un panneau opaque dessiné au premier plan.
  Poursuivre les essais sur les masquages partiels, les groupes et les objets pivotés.
- Si le navigateur s’est fermé, enregistrer les résultats autonomes dans la conversation
  du compte dès la fin du calcul, sous réserve de la même révision et du consentement.

## Suivi du 15 décembre 2026

### Fermeture du navigateur pendant une réponse

[Résultats détaillés et 100 parcours Chromium par nom](AUDIT-2026-12-15-fermeture.md)

Le compte pouvait conserver le plan et perdre la réponse. Le flux ordinaire restait sur une
seule instance, qui arrêtait le calcul après 45 s sans lecteur. Deux lectures infructueuses
suffisaient à rendre la reprise indisponible sur le téléphone.

- Les conversations synchronisées disposent maintenant d’une [reprise chiffrée](RESUME.md)
  pendant 15 minutes. Elle vérifie le compte, les préférences et la présence du même tour dans
  l’historique. Une coupure et une demande explicite d’arrêt suivent deux chemins distincts.
- Sur deux instances locales et avec un modèle simulé de 55 s, Chromium a été fermé après
  sauvegarde de l’identifiant. Le serveur d’origine a terminé 53,7 s après la déconnexion.
  La réouverture tactile à 390 px a lu le résultat sur la seconde instance. Une nouvelle
  ouverture à 1 340 px a retrouvé le canevas et une seule réponse dans le compte. Au total,
  un envoi, un appel au modèle et une lecture de reprise. Aucune erreur JavaScript.
- Le test navigateur de l’historique couvre deux réponses 404 puis une lecture réussie.
  Les tests serveur vérifient notamment l’arrêt à distance, le changement de compte, la
  suppression et les déconnexions ASGI 2.3 et 2.4. Ils font partie du contrôle de publication.
- Limites à vérifier en conditions réelles sur téléphone, notamment une fermeture avant
  l’enregistrement de l’identifiant et un arrêt forcé du processus d’hébergement. Une
  lecture secondaire s’arrête au passage de relais si une autre tranche doit être lancée.

### Révision d’un bilan trimestriel et reprise du projet actif

Sur www.askbird.io, version `055611f21f2c`, deux tours Premium avec Bird35B et un ZIP de données
fictives ont pris 74,4 s puis 54,5 s. Le premier tour a livré trois diapositives et un classeur de
26 formules. Au second, les ventes T2 sont passées de 135 000 à 145 000 € HT dans le tableur.
Le graphique continuait à afficher 135 000 € malgré les 145 000 € du classeur incorporé.
Les notes indiquaient encore un écart de −15 000 € au lieu de −5 000 €. L’éditeur ouvrait le
graphique en lecture seule. La sonde de VM privée a repris sa session et détecté l’erreur JavaScript
de contrôle aux formats 360 et 1 280 px. La suppression de la VM a été confirmée.

Contrôles de régression sur les fichiers et conversations de test

- L’éditeur et le chat vérifient les deux copies des points d’un graphique natif à catégories.
  Le rejeu local donne 620 000 € de ventes, 226 500 € de marge, soit 36,53 %, et 20 000 € au-dessus
  de l’objectif annuel. Les 26 références et résultats sont contrôlés, ainsi que les deux séries.
  Les sources externes, protégées ou à formules ne permettent pas cette édition directe.
- Trois éditions successives du même point ont donné 145 000, 148 000 et 152 000 dans les notes
  automatiques après réouverture. Seules les lignes dont on peut vérifier l’origine sont reprises.
  Les personnalisations et les notes ambiguës restent intactes.
- `chat_duplicate_files` garde un sélecteur de versions par livrable et replie les scripts
  intermédiaires. L’API conserve les révisions. `account_history_tabs` vérifie la livraison de code
  en arrière-plan, le changement de conversation et l’envoi du projet depuis un autre onglet.
- Sur 100 parcours locaux, 97 ont réussi au premier passage. `home_stability` et `native_image`
  ont réussi à la reprise. `workbook_add_sheet` reproduit le décalage tactile de 64 px suivi de
  l’apparition du bandeau de mise à jour pendant l’export CSV. Deux passages consécutifs avec ces
  conditions ont permis d’ouvrir le tableur après correction.
- Au second passage complet sur la version stabilisée, les 100 noms attendus ont réussi sans reprise.
  Les tests supplémentaires sur le changement de version et l’historique Git ont aussi réussi.
  La connexion à GitHub était simulée. La vérification avant publication a validé 1 630 tests
  JavaScript, 1 983 tests Python avec 32 ignorés, et 409 scénarios hors ligne sur 409.

La première tentative de reprise du mini-site en ligne a rencontré une expiration de session, puis
une limite d’envoi de codes par e-mail. Les parcours locaux utilisent un serveur de démonstration.

### Contrôles en production après publication de `510ccd49`

Le compte Premium de test a été reconnecté sur la version `42c20fac3d73`. Le modèle actif était
Bird35B. Les fichiers d’origine du premier tour et la même demande de correction ont servi au rejeu.

- En 40,4 s, le second tour a livré exactement un XLSX et un PPTX. La commande de calcul a été
  exécutée sur une VM privée. Les 26 formules, les 8 valeurs des deux séries, les références des
  graphiques, les textes et les notes ont été relus. Les deux graphiques et la feuille incorporée
  indiquent 145 000 € au T2. Le recalcul LibreOffice n’a révélé aucun écart. Le rendu des deux
  feuilles et des trois diapositives a passé les contrôles de limites de page et de collision de texte.
- Avec le fichier initial réinjecté dans le chat de test, l’éditeur réel a enregistré, téléchargé et
  rouvert la version corrigée à 360 et 1 280 px. L’API a conservé la synchronisation des notes au
  deuxième changement du point. Modifier une valeur seule ne réécrit pas le commentaire libre.
- Sur un nouveau mini-site de budget, changement de conversation en cours de génération, puis reprise
  dans un autre profil de navigateur. La demande de filtre a emporté le projet et les trois messages.
  La sonde de flux a expiré deux fois. Une lecture séparée de la conversation sur le serveur a retrouvé
  les quatre messages, les deux réponses terminées et deux versions du code.
- Bird a signalé un échec de son script de vérification au second tour. Les deux versions récupérées
  ont été exécutées séparément dans Chromium isolé à 360 et 1 280 px. Sur la dernière, Lyon passe de
  270 à 297 €, Nantes de 120 à 132 € et le total de 390 à 429 €, puis revient à 390 €. Les deux
  essais n’ont émis aucune requête réseau ni erreur JavaScript. Le compte a conservé son forfait
  et la déconnexion a été vérifiée.
- Une reproduction locale avec une commande de test en échec a montré que l’agent pouvait terminer
  sans appeler le navigateur intégré. Le test ajouté à la vérification de publication impose un contrôle
  unique de la révision concernée, distingue rendu et interactions et conserve la trace de l’échec.
  La raison exacte du refus initial de Playwright en production reste à établir.

### Connecteurs du brief

Les connecteurs du [brief personnel](BRIEF-PERSONNEL.md) restent masqués par défaut. L’administration
peut publier Google Agenda, Gmail ou les deux, indépendamment de la saisie des identifiants. Le serveur
ne propose que les sources publiées sur le domaine configuré. Chaque personne les autorise séparément
en lecture seule. La carte ajoute les données à l’ouverture et les garde hors du modèle et du partage.
La configuration du client Google et la validation sur un compte Google de test restent nécessaires.

Contrôles du brief du 15 décembre sur données fictives

- Deux autorisations lancées dans des onglets différents gardent chacune leur fenêtre de retour.
  Les tests couvrent les deux ordres de validation, le refus, l’expiration et le changement de compte.
  Une source retirée pendant la connexion ne peut plus être ajoutée par un retour tardif.
- Le catalogue en français sur mobile et en anglais sur ordinateur vérifie la liste, la recherche,
  les filtres et le nombre de connexions lorsque le service est désactivé ou en erreur.
- Après ajout du sélecteur de publication, les 100 parcours du chat ont réussi dès le premier passage
  en démo locale, y compris `footprint`, `native_mobile_text`, `native_structure` et `chat_compaction`.
  Le parcours `personal_brief` couvre le tactile à 360 px en français et le clavier à 1 280 px en anglais.
  Les quatre choix de publication ont aussi été enregistrés et relus dans l’administration de test.
- Sur un atelier partagé, terminer les parcours Chromium avant de vérifier les présentations. Pendant
  une exécution parallèle, le lanceur local a échoué à démarrer le moteur de rendu. Après fermeture
  des navigateurs de test, les 20 contrôles de sélection et de conservation des photos sont passés.
- Sur PostgreSQL jetable, six courses entre deux appareils ont été rejouées après correction. Pour chacune
  des deux sources, désactiver, supprimer ou reconnecter pendant un premier échange OAuth invalide le retour tardif.
  Deux ajouts concurrents à partir de 19 connecteurs MCP atteignent maintenant la limite de 20 au lieu de 21.
- Les deux retours HTTPS et la vérification PKCE ont été testés dans Chromium avec un fournisseur simulé.
  Les événements et les en-têtes s’affichent ensemble. Le contrôle distinct de la copie et du partage exclut
  ces informations. Les vérifications locales du coffre ne font aucune requête à Google.

Le [contrôle de disponibilité du chat](MODELS.md) distingue une pause décidée dans la console, une panne et
une première lecture encore en cours. Les parcours `chat_recovery` et `chat_reload` vérifient le brouillon,
la pièce jointe et le retour sur mobile lorsque les réponses du serveur arrivent dans le désordre.
Le parcours `chat_pptx_preview` retarde la même réponse pendant la lecture d’une présentation.
Le lecteur garde la diapositive affichée et le focus du clavier quand le chat finit de charger.

Lors de la passe précédente, les 99 parcours du chat ont réussi en démo locale. Deux ont demandé un second passage.
L’aperçu de présentation a ensuite fait l’objet du test de régression ci-dessus. Pour `footprint`,
la capture du reçu a perdu son élément pendant le rafraîchissement et la relance a réussi.
Les 32 tests de base de données ignorés par défaut ont réussi sur trois instances PostgreSQL temporaires.
Les pannes et les arrivées de réponses dans le désordre ont été provoquées uniquement en local.

L’[audit des sandbox et des livrables](AUDIT-2026-12-15-sandbox.md) détaille les essais en production du Runner partagé et de la VM privée, les réglages Web et les 99 parcours visuels locaux. Restent à rejouer en conversation Premium le tableau de bord trimestriel et l’ajout d’un filtre à l’application de budget après correction.

Le [contrôle de la reprise, des consoles et des documents](AUDIT-2026-12-15-reprise.md) distingue les incidents reproduits sur le site, les essais sur VM et les contrôles hors ligne. À suivre en priorité, la reprise entre instances et la concordance des chiffres du classeur avec les diapositives.

L’[audit des livraisons de Bird](AUDIT-2026-12-15-agent.md) présente les deux essais publics de l’après-midi et les corrections qui en découlent. Le [protocole de comparaison](COMPARAISON-AGENTS.md) prévoit huit missions répétées trois fois, à modèle identique puis dans les produits tels qu’ils sont proposés. Priorité à la vérification des chiffres après modification et à la reprise sans doublon.

Le [contrôle de la réouverture des conversations](AUDIT-2026-12-15-rechargement.md)
compare les délais sur téléphone et ordinateur, les essais à deux onglets et les vérifications du site publié.

Le [bilan commencé à 08 h 21 UTC](AUDIT-2026-12-15-0821.md) réunit les 97 parcours Chromium par nom et distingue les scénarios locaux, la production, les conversations connectées et les reprises sur VM privée.

- **Présentations** — Modifications des séries et des photos, aide à la correction des crédits photo, graphiques en miniature et accès direct au premier double-clic. La génération puis la réutilisation de l’image dans trois pages a réussi en deux tours. Les deux scripts Studio Frêne sont passés sur VM après correction. Rejouer la demande libre avec un quota de test disponible. Vérifier les dates des frises, l’absence d’année inventée et la variété de composition des pages intérieures.
- **Éditeur** — Poursuivre la comparaison des échelles entre aperçus et rendus Office sur fichiers historiques. Mesurer l’activation clavier pendant le chargement, les graphiques combinés et les sources liées. Ne pas modifier automatiquement les crédits photographiques ou les valeurs citées dans les paragraphes.
- **PDF** — La révision 0152bf39 est publiée. Deux brochures de huit pages ont été recomposées et relues en local. Celle du test synthétique a utilisé le modèle réel. Rejouer le parcours connecté avec une brochure synthétique balisée et le modèle réel quand le quota le permettra. Mesurer la lisibilité des blocs allongés et les refus avant traduction.
- **Continuité** — La réouverture sur mobile, le retour en Découverte, la déconnexion des deux onglets et la reprise de la VM ont été observés. La reprise en plein flux après coupure réseau reste à démontrer avec le modèle réel.

Le [bilan de 07 h 14 UTC](AUDIT-2026-12-15-0714.md) détaille les 81 parcours, les tests avant et après déploiement et les limites de la vérification.

- **Agent et VM** — La révision `d4ae9daa` conserve les réponses du profil hébergé, le plan et les erreurs de page après reprise. Premium et Max exigent une VM privée pour l’exécution. Rejouer le mini-site en conversation authentifiée avec un compte de test, puis contrôler le navigateur partagé sous charge.
- **Documents** — Les 17 parcours publics avec fichiers synthétiques ont abouti après espacement des requêtes. La diapositive 3 avec graphique natif a été vérifiée à deux largeurs. Poursuivre avec les graphiques combinés et la sélection automatique des couvertures en conversation réelle.

Le [bilan de 06 h 14 UTC](AUDIT-2026-12-15-0614.md) reprend les contrôles [de 05 h 19](AUDIT-2026-12-15-0519.md), [de 04 h 16](AUDIT-2026-12-15-0416.md) et [du début de journée](AUDIT-2026-12-15.md). Révision publique `ac55c490`, version du chat `65e1e59a0423`, vérifiée à 06 h 53 UTC. Onze parcours Office publics et 80 suites locales du chat validés en plusieurs passes, dont 15 rejouées sur la version candidate. Les tarifs et les données clients restent inchangés.

- **KPI et métiers** — Les deux erreurs sur les décimales et les lignes récapitulatives sont corrigées sur le site. Le chat propose les feuilles à comparer. Avec un quota disponible, vérifier dans un même fil les deux livrables après inversion, puis l’ajout d’une image dans la présentation. Le [prototype local de rapprochement](../scripts/prototype_rapprochement.py) passe 35 tests. Étudier les avoirs et la validation des cas ambigus avec les utilisateurs avant intégration.
- **Documents** — Les huit couvertures rendues correspondent à leur référence publique. Le retour du plein écran respecte le contrôle choisi au clavier. Tester en production le choix du thème par Bird35B et une révision illustrée de la page 3 après interruption.
- **Reprise, code et VM** — Le mémo protège les étapes ouvertes. Deux VM réelles ont validé la nouvelle version du PPTX sans `pdftoppm`, les erreurs de script et les actions tactiles. Rejouer les 17 échecs du service de vérification et les 5 essais ignorés sur un atelier propre. Huit des scénarios du service ont réussi sur une VM. Vérifier l’autocorrection complète du code avec le modèle, la reconnexion du compte et le respect du réseau sélectionné.
- **Comptes et crédits** — Les 121 contrôles PostgreSQL isolés incluent le débit commun des jetons et des images. Confirmer la synchronisation entre deux appareils, la déconnexion multi-onglet, le démarrage de la VM et les quotas avec un compte de test habilité.

## Suivi du 12 décembre 2026

Le [tableau des chantiers](measures/feuille-de-route-bird-2026-12-12.md) suit les travaux sur le chat, les documents, les Ateliers, les connecteurs et l’Academy. Les prochaines étapes du [gestionnaire d’environnement](atelier-environnement-projet.md) portent sur les autorisations Web et le coffre de secrets. Les [contrôles d’interface](../scripts/check_chat_ux.py) réunissent les parcours critiques sur ordinateur et mobile.

Priorités fixées par le propriétaire du produit, dans l'ordre : harnais agentique, contenu enrichi, édition de documents.
Objectif : le niveau d'OpenAI dans les usages de bureau, porté par un petit modèle et beaucoup de modules soignés.

## Vague 1 (en cours)

- Canevas : documents, diapos, code et mini-tableur construits en direct dans un design préconçu, modifiés par patchs ciblés.
- Fiabilité du harnais entre les actions : plan de la demande suivi étape par étape, vérification avant réponse, réparation des arguments.
- Recherche approfondie et graphe relationnel, petits modules (matrice de comparaison, avantages / inconvénients, frise,
  chiffres clés, liste de tâches, calculatrice, cartes de sources, glossaire), suggestions de suite, transformations en un clic.
  **Fusionné dans le déploiement le 28/11/2026** (`w1-modules`, docs/HARNESS.md, section 14) : petits modules = module
  `card` du catalogue, choisi par le routeur ; reste : évaluation routeur en réel de la famille `cards` (endpoint en pause).
- Menu des réponses (niveau ChatGPT / Claude) : « Mes demandes » (☆ sous une question, `/commande`, zones {champ} /
  [champ] remplies par un petit formulaire, Réglages, synchro et export, « Transformer en agent »), « Refaire
  autrement » (Réessayer, Plus court, Plus détaillé, Avec recherche web, Avec réflexion, Plus sobre : une version
  ‹ n/m › mesurée, jamais un nouveau tour), « Citer un passage » (bulle sur la sélection, Alt+Maj+C, citation
  délimitée envoyée comme contenu de la personne), « Ramifier ici » (nouvelle conversation, liens dans les deux sens,
  0 Wh). **Fait sur `feat/answer-menu` le 04/12/2026** (docs/UX.md, § Menu des réponses) ; reste : mesurer en réel
  l'effet des consignes Plus court / Plus détaillé (cible de mots tenue ou non) quand l'endpoint répond, ramifier
  depuis une question.

## Vague 2 (dès la vague 1 fusionnée)

1. Mode Agent : plan affiché et modifiable avant lancement, « Ajouter une consigne » en cours de route,
   carte « Vérifications faites », agents qui agissent sur le Canevas, tâches longues en arrière-plan.
   Fait sur la branche `agents-w2` (docs/HARNESS.md, section 11 bis) ; reste : brancher l'adaptateur Canevas une fois
   `w1-canvas` fusionnée, mesurer sur plusieurs passages.
1 bis. Mode Réflexion : réflexion adaptative (le modèle décide s'il réfléchit et combien, budget selon la tâche),
   résumé lisible de la réflexion, auto-vérification avant réponse (chiffres, demandes couvertes), reprise propre
   quand la réflexion tourne en rond ; mesuré avant / après sur un jeu fixe.
   **Fusionné le 28/11/2026** (`reflexion`, docs/HARNESS.md, section 16) ; reste : relancer `reflexion_eval` en réel
   (pourcentages, demandes à plusieurs questions) quand l'endpoint reprend.
   **06/12/2026** : Bird se relit avant de répondre (auto-vérification par le modèle dès Hirondelle, recherche
   relancée au lieu d'un abandon, réponses coupées continuées, trame de raisonnement, relecture des présentations,
   modifications jugées, plus de second document) : docs/HARNESS.md § 26, 29 scénarios fixes 8/29 → 29/29 hors ligne ;
   reste : la mesure en réel (latence de la relecture, faux `revise`) et le fine-tuning de la tâche `selfcheck`.
   Niveaux de réflexion illustrés par des oiseaux (icônes SVG maison, petite animation de vol, clair/sombre) :
   - **Colibri** · Instantané : pas de réflexion, réponse immédiate (questions simples, reformulations) ;
   - **Hirondelle** · Rapide : réflexion courte (mails, résumés, la plupart des tâches) ;
   - **Faucon** · Précis : réflexion standard avec vérification (calculs, comparaisons, code) ;
   - **Chouette** · Approfondi : longue réflexion, auto-vérification et relecture (analyses, problèmes difficiles) ;
   - **Albatros** · Endurance : tâches longues en Mode Agent et recherche approfondie (vole des heures sans se poser).
   « Auto » laisse Bird choisir l'oiseau selon la demande ; le choix s'affiche dans la réponse (« Bird a pris son vol en
   Faucon »).
1 ter. Harnais : décisions par le modèle (routeur à sortie structurée, puis fine-tuning des outils), plan et
   vérification d'achèvement, mémoire des résultats, réparation des appels.
2. Recherche approfondie, affichage dynamique et complet :
   - tableau de bord en direct (sous-questions ouvertes / résolues, requêtes, sources lues qui arrivent au fil de l'eau,
     affirmations recoupées, contradictions) ;
   - graphe relationnel qui grandit pendant la recherche ;
   - rapport final plein écran : sommaire, citations [n] avec bulle, panneau de sources (citées / consultées),
     frise, matrice de comparaison, chiffres clés, niveau de confiance par affirmation, export Word / PDF / diapos.
   Fusionné le 28/11/2026 (`w1-modules`, docs/HARNESS.md, section 14) ; reste : une course complète en réel (recherche web
   indisponible le jour de la mesure).
3. Sources et citations façon ChatGPT / Perplexity : [n] cliquables, bulle, « N sources », panneau latéral.
4. Modules du catalogue (`docs/research/rich-catalogue-2026-11.json`), 3 lots : structure de réponse, données, documents métier.
   Données ouvertes : **fusionné le 28/11/2026** (`open-apis`, `docs/OPENDATA.md`, 12 sources sans clé, 6 fiches
   choisies par le routeur ; catalogue du routeur 985 jetons) ; reste : mesure du routeur en réel ; prochain lot : Hub'Eau, qualité de l'air, catalogue data.gouv.fr.
   Vos droits et démarches (Service-Public.gouv.fr, DILA, `find_demarche`) : fait le 04/12/2026 (`docs/OPENDATA.md`),
   reste le premier import réel (hôte lecomarquage.service-public.fr à autoriser, import hebdomadaire à planifier), le
   jeu CERFA séparé et la mesure du routeur en réel.
   Eau du robinet (Hub'Eau, `water_quality`) : fait le 02/12/2026 (`docs/OPENDATA.md`), reste l'enregistrement réel
   de la démo et la mesure du routeur en réel ; qualité de l'air : aucune source sans clé à licence compatible (voir
   « Écartées ») ; reste : catalogue data.gouv.fr, hauteurs des rivières.
   L'heure verte, lot 1 (RTE éCO2mix, `energy_now`, fiche « Énergie maintenant » et section du brief) : fait le
   04/12/2026 (`docs/OPENDATA.md`) ; reste l'appel réel et l'enregistrement de la démo ; lot 2 (programmer une tâche
   au créneau plus vert) à venir.
   Marchés (`finance-api`, `docs/FINANCE.md`) : fiche de cours et historique (cryptoactifs CoinGecko, devises BCE
   sans clé ; actions et indices via Twelve Data dès que `BIRD_TWELVEDATA_API_KEY` d'une offre avec droit d'affichage
   est fournie) ; reste : la clé, et revérifier en réel « dois-je acheter … ».
5. Canevas avancé, objectif « exceptionnel » (dès la vérification du Canevas terminée) :
   - diapos : ~20 mises en page (couverture plein cadre, chiffre clé géant, comparaison, frise, grille d'images, citation,
     graphique + message clé, clôture), thèmes marqués, mise en page choisie d'après le contenu ; images Openverse +
     Wikimedia (licences vérifiées, crédits), « Remplacer » / « Sans image » par diapositive ;
     Fait sur la branche `canvas-decks` (docs/CANVAS.md § 9) : 21 mises en page + couverture, 4 thèmes avec masques
     .pptx, aperçu = fichier (règle commune testée), Openverse + Commons, menu « Mise en page », glisser-déposer,
     restauration de version, carte avec couverture et suites ; mesure live 3,5 → 6,2 mises en page par deck, 2 → 5
     decks sur 6 au canevas ; reste : images en production (limites de débit des API), ouverture dans PowerPoint ;
   - documents type Word au même niveau : page de garde, sommaire, styles de titres, encadrés, tableaux, figures légendées,
     images, notes, sources ; édition en place, sections déplaçables, export .docx fidèle à l'aperçu ;
     **Fait sur la branche `canvas-docs`** (docs/CANVAS.md, section 9 : six modèles choisis par le modèle, pages A4,
     ✦ à deux variantes, historique avec restauration, une seule carte, .docx vérifié contre l'aperçu) ; reste : la
     mesure en réel « après » sur les 6 demandes fixes (l'avant est noté).
   - code avec Web preview façon ChatGPT : aperçu HTML/CSS/JS en direct (iframe isolée), plusieurs fichiers, console,
     responsive (mobile / tablette / bureau), « Corriger avec Bird », itérations versionnées, export / copie ;
   - ✦ par bloc, retouche d'une sélection avec variantes, versions + restauration, le document modifié fait foi ;
   - contrôle : directeur artistique en taille réelle, aperçu = fichier exporté, mesure live.
   Détails initiaux : retouche d'une sélection avec variantes, versions et restauration, ✦ par diapositive, thèmes,
   mises en page suggérées par le contenu, panneau « Livrables », « Transformer en… », tableau interactif sur CSV/XLSX.
   Analyse de données (fiche du fichier, tableau interactif, analyse choisie par le modèle et calculée par le moteur,
   graphiques versionnés avec suites) : **fusionné le 28/11/2026** (`data-analysis`, docs/HARNESS.md, section 15) ;
   reste : grain du trimestre et « par produit » d'une comparaison au prochain affinage.

6. Marque dans le modèle : réécrire les fiches d'identité d'entraînement pour que Bird se présente par la légèreté,
   la liberté d'installer nos modèles où l'on veut (sources d'énergie variées) et « conçu en France », sans
   auto-dénigrement ni modèle de base ; l'invite seule ne suffit pas (mesure : `docs/measures/brand-2026-11-28.md`,
   banc `scripts/brand_eval.py`).
   Site corporate et accueil du chat au message de marque : **fusionné le 28/11/2026** (`brand-site`, `site/COPY.md`) ;
   reste : la phrase finale d'Entraîner (« Parlez-nous de vos tâches ») tant que l'adresse de contact n'est pas
   décidée, et la réponse par défaut de la démo qui cite un nombre de paramètres.

## Outils à développer (audit du 28/11)

Classés par valeur et faisabilité ; chaque outil suit la règle « gold » (entrée de catalogue `birds/harness/catalog.py`,
exemples `scripts/build_tools_mix.py`, cas `scripts/router_data.py`, fiche soignée, tests, captures, egress côté serveur).
Format : nom — pourquoi — source — effort.

- **Fait (29/11)** : `plot_function`, grapheur scientifique (fonctions, courbes paramétriques et polaires, axes log,
  racines, extremums, intersections et dérivée calculés par le harnais, sans `eval` ni réseau ; fiche « Graphique
  scientifique » avec export PNG et SVG) — docs/HARNESS.md, section 21.

1. **Fait (30/11)** `route_travel` : itinéraire, durée et distance (voiture, à pied ; vélo en estimation dite comme telle), tracé sur la carte, principaux axes, lien OpenStreetMap — Itinéraire IGN Géoplateforme `data.geopf.fr/navigation/itineraire` (bdtopo-osrm, sans clé, Licence Ouverte 2.0 ; démo OSRM écartée, usage interdit en service). France et DROM ; hors réseau : distance à vol d'oiseau seule. Mesures : `docs/measures/tools-2026-11-30.md`. Reste : itinéraire cyclable mesuré (service à trouver sous licence compatible), étranger.
2. **Fait (30/11)** Vacances scolaires (zones A, B, C, Corse, outre-mer, académie ou ville) dans `work_calendar` (argument `school`) : périodes, reprise des cours, jours ouvrés à poser, grille du mois, export `.ics` des vacances comme des jours fériés — data.education.gouv.fr, `fr-en-calendrier-scolaire` (sans clé, Licence Ouverte 2.0) et calendrier.api.gouv.fr. Mesures : `docs/measures/tools-2026-11-30.md`. **Fait (30/11)** aussi : jours ouvrés entre deux dates (argument `until`, bornes comprises, fériés retirés, deux grilles de mois). Créneau de réunion entre fuseaux (module `clock`) : jour demandé pris en compte, export `.ics` du créneau, week-end dit.
3. **Fait (30/11)** `check_identifier` : IBAN (pays, longueur, mod 97, code banque et clé RIB en France, banque nommée seulement si le code est dans la courte liste hors ligne), SIREN / SIRET (clé de Luhn, règle de La Poste, puis Annuaire des entreprises, n° de TVA calculé), TVA intracommunautaire (format par État membre, clé française, puis VIES de la Commission ; VIES indisponible : « format correct, non confirmé »). Aucun identifiant journalisé, réponse VIES jamais mise en cache, un IBAN ne quitte pas le serveur. Mesures : `docs/measures/tools-2026-11-30.md`.
4. **Fait (10/12), autrement que prévu** Environnement de code : exécution isolée **côté serveur** (Bird Runner) plutôt que Pyodide dans le navigateur. Le harnais ne peut vérifier que ce que son propre ordinateur a exécuté, la boucle d'agent tourne côté serveur, l'image du runner a toute la pile scientifique, LibreOffice et Tesseract, et un paquet Pyodide pèserait sur le budget des fichiers statiques. Boucle exécuter → observer → corriger bornée à 3 échecs, erreur localisée avec un conseil de correction, fiche « Exécution » avec historique des corrections, suites cliquables, module `run_code`, données `python_fix`, banc `python_verify`. Détail et mesures : docs/RUNNER.md, « Environnement de code ». Canevas code (10/12) : création libre pour Bird 35B (pages entières, three.js servi par Bird hors ligne, kit jamais imposé à une page qui a son propre design, budgets 16 384 jetons), jeu fixe de 10 demandes vérifiées dans le vrai aperçu : 3/10 → 5/10 en ligne (docs/CANVAS.md § 20). Reste : le taux de réparation mesuré en ligne, le relais de Bird local, la décision de canevas par le modèle pour une création, l'aperçu en direct d'une page écrite dans le chat.
5. Simulateur salaire brut/net, coût employeur, impôt sur le revenu — question RH fréquente où le modèle se trompe — OpenFisca France (API sans clé, moteur AGPL-3.0 à auto-héberger ; avertissement « simulation ») — M.
6. Annonces BODACC dans `find_company` — savoir si un fournisseur est en redressement — bodacc-datadila.opendatasoft.com, `annonces-commerciales` (DILA, Licence Ouverte 2.0 ; RGPD : personnes morales) — S.
7. Agenda .ics : lire un fichier joint, plusieurs événements, créneaux libres — la fiche event ne fait qu'écrire — calcul local RFC 5545 (icalendar BSD, dateutil.rrule) — S.
8. Prix des carburants autour d'un lieu — question française courante — data.economie.gouv.fr, `prix-des-carburants-en-france-flux-instantane-v2` (Licence Ouverte) — S.
9. Traduction de documents avec mise en page conservée (.docx, .pptx, .xlsx, PDF texte) — DeepL, Copilot, Le Chat le font — calcul local (python-docx, python-pptx, openpyxl) + modèle Bird par segment, banc de qualité fixe — M.
10. Vigilance et alertes météo dans `get_weather` — attente de sécurité pour les déplacements — MeteoAlarm Atom CAP France (sans clé, conditions à valider ; Météo-France demande une clé) — S.
11. **Fait (10/12/2026)** `make_diagram` : logigramme, organigramme, séquence, Gantt, carte mentale ; code Mermaid écrit par un appel structuré, relu et mis en page par le harnais (`birds/harness/diagram.py`, nœuds SVG en liste blanche, aucune bibliothèque dans le navigateur), SVG, PNG, code .mmd, versions et 2-3 suites ; collé par la personne, il est dessiné tel quel. Mesures : banc des déclenchements 33 150 / 33 150 → 36 279 / 36 279 (familles diagram 74, diagram_edit 17, diagram_cross 1 485) ; `tests/test_diagram.py` (48) ; captures `docs/screenshots/tools-2026-12-10/` ; docs/HARNESS.md § 33. Demande initiale : (Livré à côté, 02/12/2026 : les dessins simples `draw_scene`, docs/DRAW.md.) `diagram` : module Mermaid (organigramme, séquence, Gantt, carte mentale) — rendu en ligne chez les concurrents — mermaid (MIT) déjà servi par Bird, code validé par le harnais comme résultat d'outil, SVG + PNG — S.
12. Extraction de tableaux PDF et OCR des scans — point faible pour factures et relevés — pdfplumber (MIT), pypdfium2, tesseract fra (Apache-2.0) sur l'hôte du modèle, sortie vers `analyze_table` — M.
13. Annuaire de l'administration (mairies, préfectures, CAF) — « horaires de la mairie de Cergy » — api-lannuaire.service-public.fr (DILA, Licence Ouverte, cache et réessai) — S.
14. Trains SNCF : horaires, départs, retards — besoin quotidien des déplacements — transport.data.gouv.fr GTFS + GTFS-RT (ODbL), gares data.sncf.com ; index local à construire — L.
15. Textes juridiques : codes, lois, JORF, droit de l'UE — demande quotidienne des juristes et RH — Légifrance API PISTE (clé gratuite) ou dumps DILA LEGI ; Cellar SPARQL et EUR-Lex pour l'UE — L.
16. Risques d'une commune (Géorisques) — immobilier, implantation — georisques.gouv.fr/api/v1/gaspar/risques (sans clé, Licence Ouverte) — S.
17. Convertisseur d'inflation — calcul exact et sourcé — Insee IPC via Melodi ou HICP BCE (Licence Ouverte, mention BCE) — S.
18. **Fait (10/12/2026)** `make_qr` : lien, texte, Wi-Fi, carte de contact, virement SEPA (EPC069-12, IBAN vérifié mod 97) calculés sur le serveur avec segno (BSD), valeurs lues dans les mots de la personne seulement, mot de passe et IBAN masqués dans la fiche et jamais journalisés ni mis en cache ; SVG et PNG (dont impression). Mesures : familles qr 49, qr_fields 8, qr_cross 1 501 du banc ; `tests/test_qr.py` (34) ; docs/HARNESS.md § 34. Demande initiale : Génération de QR code (URL, vCard, Wi-Fi, IBAN EPC) — petit outil de bureau local — segno (BSD), SVG ou PNG — S.
19. Calculs de dates (écart, âge, semaine ISO, date + N mois) — à confirmer dans `calc.py`, ajouter si absent — dateutil — S.
20. Actualité : dépêches récentes avec sources — vue « actualités » chez Perplexity, Copilot, Gemini — catégorie news de SearXNG (titre, extrait court, lien ; droits voisins) — M.
21. Dictée vocale et lecture à voix haute — la voix est partout chez les concurrents ; Web Speech interdit (CSP) — faster-whisper et Piper (MIT) côté serveur Bird, rien conservé — M.
22. Nutrition et recettes (Nutri-Score) — usage grand public secondaire — Open Food Facts v2 (ODbL), table Ciqual (Licence Ouverte) — M.
23. Prix de l'immobilier (DVF) — question française fréquente — fichiers geo-dvf d'Etalab indexés en local (agrégés) — M.
24. Rappels de produits (RappelConso) — utile et officiel — data.economie.gouv.fr, `rappelconso-v2-gtin-espaces` (Licence Ouverte) — S.
25. Connecteurs mail et agenda. Le [brief Google](BRIEF-PERSONNEL.md) couvre la consultation personnelle. Restent Microsoft 365 et les usages au-delà du brief, avec les protections de `docs/research/connectors-design-2026-11.md`.
26. Qualité de l'eau potable (Hub'Eau) — fait le 02/12/2026 (`water_quality`, `docs/OPENDATA.md`) ; reste l'appel réel — hubeau.eaufrance.fr (Licence Ouverte) — S.
27. Génération d'images — offerte par les concurrents — FLUX.1-schnell (Apache-2.0) sur l'hôte du modèle ; sécurité des contenus et transparence AI Act — L.
28. Dictionnaire et synonymes (Wiktionnaire) — plus mineur, le modèle couvre l'essentiel — fr.wiktionary.org REST (CC BY-SA, quotas) — S.
29. Scores et calendriers sportifs — peu de valeur pour le bureau — OpenLigaDB ou TheSportsDB (licences restrictives) — M.
30. **Classeur (tableur)** — fait le 03/12/2026 (`birds/harness/workbook`, `docs/SPREADSHEET.md`) : le fichier Excel
    de la personne interrogé, audité, corrigé et amélioré par patchs validés, rendu en .xlsx versionné. 10/12/2026 :
    opérations typées, calcul sur la plage, sélection transmise du chat et du panneau, lecture avant d'agir
    (`workbook/look.py`), collage / recopie / largeur / lignes et colonnes / Ctrl+Y dans la grille. Reste : la
    mesure en ligne du planificateur (`scripts/workbook_eval.py --cases live8`, cas `m_look_*`) et du banc externe
    (`scripts/spreadsheet_rl_eval.py`), l'écriture OOXML chirurgicale pour garder formes et segments, 20 Mo avec
    Bird local, filtres en vue seule dans la grille, recopie en série — M.
31. **Mes comptes en 2 minutes (FEC)** — fait le 04/12/2026 (`birds/harness/analysis/ledger_*.py`, `docs/LEDGER.md`) :
    le FEC de la personne lu en flux (tabulation ou barre verticale, UTF-8 ou Windows-1252, jusqu'à 200 000 lignes),
    SIG par une table PCG → SIG versionnée, trésorerie du 512 mois par mois, DSO / DPO, top 10 clients et
    fournisseurs, débit = crédit par journal ; « Carte comptes », export .xlsx avec formules, commentaire réconcilié
    chiffre par chiffre avec le moteur (par unité : €, %, jours, mois). Revue du 04/12/2026 traitée : un FEC joint plus
    tôt ne prend plus la main sur un autre fichier, lignes illisibles et écritures de clôture signalées, carte tenue à
    360 px, lecture mise en cache. Reste : la mesure en ligne du planificateur (`scripts/ledger_eval.py`),
    les ratios sectoriels (ESANE, Insee) et l'écriture cliquable jusqu'à la ligne du FEC — M.

## Affinage ciblé du modèle (recommandé le 02/12/2026, à lancer quand le propriétaire le demande)

Décision du propriétaire : « on verra plus tard » ; dès qu'il le demande, dérouler ce plan sans le re-discuter.
Un affinage court du modèle actuel, pas un nouvel entraînement complet.

1. **Avant** : mesurer le modèle en ligne sur les bancs fixes (accès : « Endpoint URL » Hugging Face + jeton par le
   formulaire sécurisé, jamais dans la conversation) : `scripts/trigger_bench.py`, `scripts/router_eval.py`,
   `scripts/brand_eval.py`, `scripts/followups_eval.py`, citations (`docs/measures/exchanges-grounding-citations-*`).
2. **Jeu d'affinage**, quatre familles, à partir de l'existant (`scripts/build_tools_mix.py`, `scripts/router_data.py`,
   `chart_edit_records`) et d'exemples à compléter :
   - choix des outils par le modèle (appels natifs), outils arrivés depuis le dernier entraînement (`edit_chart`,
     brief du matin, Studio) ;
   - marque : légèreté, liberté d'installer, « conçu en France », jamais d'auto-dénigrement ni de modèle de base ;
   - format des réponses : citer [n] les pages lues, « en une phrase » respecté, jamais le mail recopié en
     « À : / Objet : », pas d'anglicismes en français ;
   - recherche : chercher quand la question porte sur le présent, dater ce qui est affirmé.
3. **Un affinage léger**, puis **après** sur les mêmes bancs ; déployer seulement sans régression, chiffres notés dans
   `docs/measures/`. Les filets écrits à la main restent comme garde-fous, allégés seulement après mesure.

## Bases de connaissances et « Bird sur mesure » (10/12/2026)

**Fait** (docs/KNOWLEDGE.md) : bases nommées (PDF, Word, Excel, CSV, Markdown, texte) gardées sur l'appareil, `#` dans
la zone de saisie ou base de projet, `search_knowledge` décidé par le modèle, réponses citées au passage avec
visionneuse ; « Bird sur mesure » : exemples proposés et vérifiés, export JSONL + manifeste. Mesures :
`docs/measures/knowledge-2026-12-10.md` (hit@5 0,847 sur 50 documents ; banc 36 329 / 36 329). **Reste** :
synchronisation scellée des bases, quotas des propositions, embeddings, passage du routeur sur le vrai point d'accès,
OCR des PDF scannés. **Entraînement personnalisé** : plan et coût (< 10 € HT par personnalisation) dans
docs/PERSONALIZATION_TRAINING.md, **à lancer seulement avec l'accord du propriétaire sur le coût**.

## Connecteurs MCP dans le chat (10/12/2026)

**Fait** (docs/MCP.md) : « ajoute le connecteur Notion » ou une adresse https → carte Connecteur (liste vérifiée de
Bird + registre officiel MCP), « Connecter » signé, jeton scellé ou OAuth (DCR + PKCE), outils utilisés dans les tours
ordinaires (6 par tour au plus, écritures confirmées, résultats en cartes, injection neutralisée), « retire … »,
« mes connecteurs », Réglages · Connecteurs ; outil `connect_mcp` du catalogue + exemples + cas d'évaluation + famille
du banc. **Reste** : essayer OAuth contre de vrais services, révocation à la suppression, appliquer la migration
`0015` en production, Bird local par le relais.

## Plus tard

- **Bird local « sur mon ordinateur »** (demande du propriétaire, 29/11 ; esprit agent de bureau local) : Bird
  travaille directement sur les fichiers de la personne, sans que rien ne quitte sa machine.
  - Accès : la personne choisit des **dossiers autorisés** (lecture seule par défaut), visibles en puces dans le chat
    et révocables ; rien hors de ces dossiers, jamais les dossiers système ni les secrets (.ssh, mots de passe).
  - Outils, par ordre : chercher des fichiers (nom, type, date, contenu ; index local), lire et résumer PDF/Word/Excel/
    PowerPoint (déjà su par `read_file`), comparer deux versions, trouver doublons et gros fichiers ; puis écrire dans
    un dossier « Bird » (rapports, diapos, tableaux) ; puis ranger/renommer/déplacer.
  - Garde-fous : toute action qui modifie montre son plan (liste avant/après) et attend « Valider » ; corbeille au lieu
    de supprimer ; journal et « Annuler » ; contenu des fichiers traité comme des données (le garde d'injection
    existant) ; pas de commande système sans accord explicite et bac à sable.
  - Interface : carte « Fichiers trouvés » (aperçu, « Ouvrir », « Afficher dans le dossier »), progression visible,
    panneau « Mon ordinateur » dans les Réglages.
  - Règle du projet : chaque outil = une entrée de catalogue + des exemples d'entraînement + des cas d'évaluation
    (le petit modèle doit choisir l'outil lui-même), mesurés avant/après ; d'abord sur une vraie machine de test.
  - Fait (29/11, étape 1) : **dossiers autorisés** — `~/.bird/folders.json` (0600), `--folder`, API locale
    `/api/local/folders` derrière la garde, refus des racines, du dossier personnel, des dossiers système et des
    secrets (WSL : chemins Windows traduits), suggestion Documents sans accord implicite, panneau Réglages « Mon
    ordinateur · bêta » et puce « 2 dossiers » (Bird local seulement ; rien côté hébergé). Aucun outil n'est encore
    annoncé au modèle : banc des déclenchements inchangé, 2794/2794 avant et après. Suite : chercher des fichiers.
  - Décidé (29/11, propriétaire) : ce mode s'appelle **« mode sécurisé »**. C'est le **seul** mode qui accède au PC,
    et ses conversations **ne sortent jamais** du mode sécurisé (aucun transfert vers Bird local ni vers le mode en
    ligne ; on peut y entrer avec une conversation, jamais en ressortir avec). Étude en cours : OpenClaw et autres
    agents locaux, isolation (lecteur de fichiers séparé, sans réseau, sandboxé par OS).
  - Décidé (29/11, propriétaire) après l'audit de sécurité (`secaudit`, 14 failles confirmées) : **« Mon ordinateur »
    en mode tout en local**, une option cliquable depuis le chat qui ouvre la page servie par Bird local (127.0.0.1,
    avec le secret d'appairage) ; la page hébergée n'accède jamais aux dossiers ni aux fichiers. Une conversation qui
    a lu un fichier est **hors ligne par défaut** : aucune recherche, page, image ou e-mail ne sort sans une carte
    « Autoriser une fois / Refuser » montrant l'adresse et le texte exacts. Lecture par descripteur (safefs), jamais
    de secrets, jamais d'écriture dans les dossiers de la personne. Prérequis : lots 0-5 du durcissement, puis
    `find_files` (carte « Fichiers trouvés ») + catalogue, exemples, évaluations, red team.
- **Bird local au plus près du mode en ligne** (propriétaire, 29/11) : ce qui dépend des clés serveur (photos Pexels,
  Twelve Data, Brave, Wikimedia Enterprise) passe par des **relais** de askbird.io, comme la recherche web
  (`/api/search/relay`) : la clé reste sur Vercel, Bird local n'envoie que la requête ; limites par adresse et par
  jour contre l'abus (puis par compte avec les abonnements), réponse filtrée côté serveur, source marquée « via Bird ».
  En « Mon ordinateur », un relais est une sortie comme une autre : carte d'accord une fois un fichier lu.
- **Wikipédia sans dépendance** : Wikimedia Enterprise (compte gratuit, 50 000 requêtes/mois) en **dernier recours**
  après l'Action API et l'API REST, signalé « via Wikimedia Enterprise » dans la source ; plus tard, copie Kiwix
  auto-hébergée (Railway, ZIM français sans images ≈ 12 Go, volume ≥ 15 Go, `BIRD_KIWIX_URL`).

- **Comptes, quotas et abonnements** (demande du propriétaire, 29/11).
  - **Fait (02/12) : comptes gratuits par code e-mail et mur d'inscription doux** (`docs/QUOTAS.md` § 15) :
    10 messages par jour sans compte, puis « Continuez avec un compte gratuit » (100 messages et 10 missions par
    jour) ; paliers `free` / `pro` dans `bird.profiles` ; `current_user` / `require_user` pour les modules à venir
    (Bird AI Studio). Connexion Google / Microsoft sans e-mail (`docs/SSO.md`, 02/12/2026). Reste : SMTP personnalisé (pour le code par e-mail), synchronisation des conversations (non promise), abonnement.
  - **Fait (16/12) : la limite sans compte est une enveloppe de crédits** (`docs/QUOTAS.md` § 16) : 0,02 crédit par
    jour par défaut, compté comme pour un compte (jetons au tarif publié), `BIRD_ANON_DAILY_CREDITS` ; l'ancienne
    variable en messages reste lue (0,01 crédit l'unité) ; plus aucun nombre de messages dans l'interface visiteur.
  - **Fait (30/11) : quota quotidien sans compte** (`docs/QUOTAS.md`). Sur le modèle hébergé, un visiteur sans compte a
    un nombre de messages et de missions du Mode Agent par jour (`BIRD_ANON_DAILY_MESSAGES`, 10 depuis le 02/12 ;
    `BIRD_ANON_DAILY_AGENT`, 2 ; 0 = désactivé ; chiffres proposés, au propriétaire de trancher). Compteur sans base :
    un cookie signé, strictement technique, effacé à minuit. Une régénération compte, un tour refusé ou en panne côté
    serveur ne compte pas. `429 quota_reached` avec `Retry-After` et `RateLimit-*` ; `/api/health` expose la politique
    et le restant. Interface : rien loin de la limite, « Encore 16 % de vos crédits du jour. » à l'approche (crédits depuis le 16/12/2026, `docs/QUOTAS.md` § 16), une carte calme
    à la limite (heure de retour, « Passer sur Bird local · bêta », message conservé dans la zone de saisie). Jamais en
    démo, en Bird local, en mode sécurisé ni sur l'endpoint de l'utilisateur. Le relais de recherche des Bird locaux a
    son plafond quotidien par adresse (`BIRD_RELAY_DAILY`, 300). Mesures : `docs/measures/quota-2026-11-30.md`.
  - **Prêt, à brancher** : le compteur partagé (Upstash Redis par son API REST, variables `UPSTASH_REDIS_REST_*` ou
    `KV_REST_API_*`) qui compte par empreinte quotidienne de l'adresse, pour que vider ses cookies ne suffise pas.
    Codé et testé contre une implémentation simulée ; jamais appelé sur un vrai magasin. À faire : créer la base (région
    UE), poser les variables, vérifier un tour réel, l'inscrire au registre des traitements.
  - **À décider par le propriétaire** : les chiffres ; `BIRD_SIGNING_SECRET` en production (sans lui, chaque
    déploiement remet les compteurs à zéro) ; la lecture RGPD du cookie (§ 11 de `docs/QUOTAS.md`).
  - **Attend les comptes** : les paliers « compte gratuit » et « abonné » (la même mécanique, `Policy.tier`, avec
    l'identifiant du compte à la place de l'identifiant aléatoire et un suivi durable côté serveur) ; « Me prévenir
    quand les comptes arrivent » (absent tant qu'aucune liste d'attente consentie n'existe) ; la pondération des
    tours coûteux par niveau de Réflexion après mesure du coût réel (`quota.COSTS`) ; puis les comptes eux-mêmes
    (connexion simple, données minimales, RGPD) et les abonnements (paiement par un prestataire conforme).
- SearXNG installé avec Bird local sur l'ordinateur (recherche 100 % locale, sans passer par le chat web) : à
  écrire et tester sur une vraie machine ; aujourd'hui Bird local passe par la recherche du chat web (relais).

- Ultra recherche (bêta, comptes autorisés) : des centaines d'itérations par tranches reprises, journal forensique,
  garde-fous RGPD (pas de profilage de personnes privées).
- Connecteurs (`docs/research/connectors-design-2026-11.md`) : correctifs de sécurité d'abord, puis Microsoft 365 en lecture.
- **Versions compressées de Bird S 4B pour les PC (Bird local uniquement ; la production garde le modèle complet).**
  Après les chantiers en cours. Pourquoi : sur une carte de 8 Go, vLLM quantifie aujourd'hui au chargement et lit
  d'abord les 8,5 Go de poids en mémoire vive (102 s de chargement constatés sous WSL avec 1 Go libre).
  - **Fait (28/11)** : `adubrou/Bird-S-4B-FP8` (5,5 Go, FP8 natif de vLLM par blocs 128×128, vision et petites couches
    inchangées ; `scripts/quantize_fp8.py`), dépôt **privé** comme le modèle complet. Qualité face au modèle complet :
    99,3 % du même mot suivant, KL 0,0055 (`docs/measures/fp8-quality-2026-11-28.json`). L'installateur le prend sur
    les cartes de 8 à 11 Go si l'accès est accordé. Reste : test réel sous vLLM sur une carte (fait par le premier
    utilisateur), et décision public / privé.
  - **Fait (29/11)** : `adubrou/Bird-S-4B-GGUF` (privé) — Q4_K_M 2,7 Go et Q5_K_M 3,1 Go avec matrice d'importance,
    Q8_0 4,5 Go, projecteur vision. Face à la pleine précision (texte français fixe) : même mot suivant 88,7 % /
    93,5 % / 97,6 %, KL 0,029 / 0,012 / 0,0013 (`docs/measures/gguf-*`). Vérifié avec llama-server : français,
    JSON au schéma, appel d'outil. Reste : la route « petite carte » de l'installateur (llama.cpp natif sous Windows).
  - W4A16 (GPTQ/AWQ, cartes de 6 Go) : calibration nécessaire, coût et durée à chiffrer avant de lancer.
  - Conversion sur CPU (sans coût) ; qualité mesurée avant/après sur un jeu fixe (perplexité sur un texte français,
    échantillon du banc Bird : JSON, appels d'outils, langue) ; chiffres notés avant toute publication.
  - À décider par le propriétaire : dépôts publics (installation sans compte Hugging Face, recommandé pour les PC)
    ou privés ; publication seulement après son accord.
  - Puis `install.sh` / `install.ps1` choisissent la version selon la carte détectée : ≥ 12 Go → modèle complet ;
    8-11 Go → FP8 ; sans NVIDIA → GGUF ; fiche Hugging Face au ton de Bird (légèreté, liberté d'installer, conçu en
    France ; LICENSE Apache-2.0 d'origine conservé).
- Fiche Hugging Face de `adubrou/Bird-S-4B` (publique) à réécrire au ton de Bird avant toute communication : elle
  donne aujourd'hui le matériel, l'énergie d'entraînement et des formules d'auto-dénigrement (« Bird sait qu'il est
  petit »), contraires aux règles du projet. Avec l'accord du propriétaire.

- Recherche web (02/12/2026, `docs/SEARCH.md`, `docs/measures/search-2026-12-02.md`) : fait — deux instances SearXNG
  « hedged », budget de 9 s, disjoncteurs, fusion RRF des réponses faibles, fraîcheur décidée par le modèle, PDF et
  encodages dans `read_page`. Reste : redéployer SearXNG et sa porte (étapes dans `docs/SEARCH.md`), enregistrer les
  cassettes réelles (`scripts/search_record.py`), régler `BIRD_SEARXNG_HEDGE_S` sur le p75 mesuré, mesurer `recency`
  sur le modèle après le prochain entraînement. Revue du 02/12 corrigée : parts du budget (pool 65 %, relais
  ≤ budget du client, Enterprise), délais coupés par le budget neutres pour les disjoncteurs, `alt_query` bonus
  (niveaux gratuits seulement), garde de `read_page` à l'URL enregistrée exacte, PDF bornés.
- **Recherche sous licence** (risque CGU accepté provisoirement, responsable : l'exploitant de la recherche,
  échéance fin T1 2027) : aujourd'hui SearXNG scrape Bing et Yahoo, contraire à leurs CGU. Faire d'une API sous
  licence le niveau principal — Staan (index européen Qwant/Ecosia, moteur français) ou l'API Brave (attribution
  exigée) selon le banc et le coût par requête — et garder SearXNG en complément ; mesurer avant / après sur
  `scripts/search_eval.py` (scénario `recorded`).

Références : `docs/research/competitors-2026-11.md`.
