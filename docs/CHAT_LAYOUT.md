# Mise en page du chat

Ces notes regroupent les décisions de conception et les régressions observées lors des audits du 28 novembre au 11 décembre 2026. Elles accompagnent [app.css](../birds/web/static/app.css) et le [système de design](UX.md). Les règles de style et les tests navigateur décrivent le comportement actuel.

## Accueil et navigation

L’audit du 10 décembre couvre les repères C1, C10 à C13, C15, N1, N3 à N12 et N15. La zone de saisie reste au centre de l’accueil, près du titre et des propositions. Le modèle se choisit depuis la zone de saisie. Le point dans la barre supérieure indique sa disponibilité.

- Les deux premières propositions du 28 novembre portaient sur une présentation et un site. La variante suivante proposait trois cartes illustrées, « Présentation », « Site et mini-app » et « Brief du matin », puis quatre actions courtes. Le catalogue vient de `quick-actions.js`. « + Outils » donne accès au reste. Sur téléphone, la grille peut garder une seule tuile d’accès aux outils (HOME-06).
- Les liens de confidentialité et de conditions d’utilisation figurent dans le HTML initial, notamment pour la vérification OAuth de Google. Ils disparaissent de l’accueil une fois la conversation commencée.
- À 360 × 640 px, les trois points de la feuille de bienvenue doivent rester au-dessus de ses boutons. Les règles des petits téléphones complètent celles des feuilles mobiles. Dans une conversation temporaire en démo, réserver un espace entre la mention de démo et les cartes même quand la question d’accueil est masquée.
- La barre latérale conserve « Nouvelle conversation » et la recherche même avec un historique vide. La recherche reste désactivée tant qu’il n’y a rien à chercher. Le profil reste en bas et son menu s’ouvre au-dessus (N3, N8).
- Quand la barre supérieure rétrécit, raccourcir le titre en premier. À 1 440 px avec le canevas et le panneau latéral ouverts, la barre pouvait ne mesurer que 498 px. À cette taille, garder l’icône et le nombre de livrables ou la mesure d’empreinte. Conserver le nom complet dans l’infobulle et dans le nom accessible du bouton (audit du 11 décembre, défaut 8).

## Saisie et fichiers

Sur téléphone, garder le champ au-dessus des commandes « + », « Auto », modèle et envoi. Changer de disposition à la première frappe déplaçait les boutons sous le doigt (C10). Le libellé de « + Outils » peut se réduire au signe + si son nom accessible reste complet. L’arrêt de la réponse prend la place du bouton d’envoi, avec un carré, une infobulle et un nom accessible.

- `trackTyping` dans `app.js` suit la saisie sur l’ensemble de la barre. Se fonder sur le seul focus faisait réapparaître les notes pendant un appui, déplaçait la barre et détournait le clic. Le compteur de quota reste lisible sur écran étroit.
- « Aller à la fin » est centré au-dessus du champ pour dégager les boutons Copier et Ouvrir des cartes. Son diamètre visible est de 36 px et sa cible tactile de 44 px. La fin de la conversation ménage un espace pour cette commande (TURN-10).
- Afficher les notifications au-dessus du champ. Quand le panneau latéral est ouvert sur téléphone, les placer en bas pour préserver l’accès à la recherche et à « Nouvelle conversation ».
- Placer le retrait des images et documents dans la carte, au même endroit dans tous les états. Sur téléphone, la carte peut prendre toute la rangée. Après une ellipse au milieu du nom de fichier, permettre le retour à la ligne pour préserver l’extension et éviter une seconde coupure.

## Modèle et confidentialité

L’état du modèle apparaît près de la saisie. Quand une carte de démarrage ou d’indisponibilité propose Bird local, masquer l’invitation redondante de l’accueil. Sur téléphone, conserver l’action Bird local et rendre l’explication accessible aux lecteurs d’écran. L’ancienne mention occupait 93 px et son bouton pouvait glisser sous le champ.

Avec Bird35 Factory, annoncer le recours à Hugging Face Inference Providers et la transmission des messages et fichiers de contexte avant l’envoi. Le changement de modèle s’explique dans le même bandeau pour éviter qu’une notification ne le recouvre. Le test [factory_notice.spec.js](../tests/e2e/factory_notice.spec.js) simule une réponse 409, vérifie le maintien du brouillon et du fichier, puis exige une nouvelle action de l’utilisateur. Aucun fournisseur externe ne participe à ce test.

À la limite quotidienne des visiteurs, garder la carte d’inscription lisible. `account.js` active `html.acct-walled`. Le bouton de fin de conversation s’efface pour dégager la carte. Sur l’accueil, réduire le titre et retirer les propositions inutilisables. La carte indique déjà ce que Bird conserve.

## Lecture et accessibilité

- Viser une cible de 44 px sur les écrans tactiles et des champs de 16 px pour éviter le zoom automatique d’iOS. Vérifier particulièrement la recherche, « En savoir plus », « Voir la réflexion complète » dans `reflexion.css` et « Demander à Bird » dans `canvas.css`. Le reçu de chaque message conserve ses propres règles.
- Pour `role="switch"`, la piste de 36 × 20 px accueille un curseur de 16 px. Vérifier le mouvement du curseur et le contraste des états en clair, sombre et couleurs forcées. Dans le Studio, la ligne entière peut servir de libellé.
- Quand le menu d’une réponse antérieure s’ouvre, lever temporairement les restrictions de peinture introduites par `content-visibility`. Les réponses suivantes ne doivent pas couper « Refaire autrement » ou le menu des actions.
- Garder les références de source en ligne avec l’espace insécable qui les précède. Chromium peut isoler en début de ligne un numéro rendu en `inline-block`. Équilibrer les lignes de texte de l’interface et préserver la stabilité du texte en cours de génération.
- Les cartes d’erreur utilisent un titre et une icône d’alerte avec le contraste habituel de la page. « Outils disponibles » reprend la typographie de « Général » et « Données ». Quand la liste est repliée, supprimer l’espace que la grille lui réservait.

## Couleurs et mouvement

Le 2 décembre, la palette retenue associait un fond clair `#FAFAFC` au cobalt, puis un fond sombre `#0D0D10` à un bleu plus clair. Le bleu signale les interactions et le vert l’empreinte environnementale. Les cartes de référence utilisaient des filets de 1 px et des rayons de 12 px. Employer les variables de thème pour les textes, les arrière-plans et les états.

Les animations d’accueil, d’apparition des résultats et d’appui utilisent principalement la transformation et l’opacité. Respecter `prefers-reduced-motion`. Les cartes de résultat sont redessinées pendant la réponse. `delight.js` joue leur animation une seule fois grâce à la Web Animations API pour éviter qu’elle ne redémarre à chaque étape.
