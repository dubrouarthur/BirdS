# Bird, le film — storyboard

Film promotionnel LinkedIn, **54 s**, trois formats (16:9, 4:5, 9:16). Ton : confiant, porté par la mission.
Le cœur du message : **un petit modèle, conçu en France, léger, qu'on installe où l'on veut**, et qui fait déjà
de vrais travaux. Toutes les scènes d'application sont filmées dans la vraie interface de Bird (mode démo,
`scripts/serve.py --demo`) : vraies demandes tapées dans le vrai champ, vraies cartes, vrai canevas.

Musique : « Bright Tomorrow », John Bartmann (CC BY 4.0, `../video2/music/LICENSE.txt`), 122 BPM, une mesure =
1,967 s. Chaque coupe tombe sur un temps fort ; le film démarre 0,98 s avant la reprise de la mesure 65 (après la
pause du morceau), la mesure 93 (le « breakdown ») tombe sur le carton final.

| # | Temps | Plan | Ce qu'on voit | Légende (eyebrow / titre) |
|---|-------|------|---------------|---------------------------|
| 1 | 0,0 – 2,9 s | Carton mission (obsidienne) | Le logo Bird et la phrase **entière dès la première image** (c'est la miniature du post), lente poussée de caméra ; coupe franche sur le premier temps fort. | « On change le monde, *une étape à la fois.* » (9:16 : « On change le monde, / une étape / à la fois. ») |
| 2 | 2,9 – 4,9 s | App : accueil (la seule fois) | L'accueil réel : « Des petits modèles pour de vrais usages », les grandes cartes (Présentation, Site & mini-app, Brief du matin…), le pointeur les survole. | Bird S 4B · conçu en France / Un petit modèle. *De vrais usages.* |
| 3 | 4,9 – 12,8 s | App : présentation | « Prépare une présentation sur le lancement de notre newsletter interne » tapé, envoyé ; le canevas s'ouvre et se remplit ; « Présenter » : diapositives plein écran (titre, sommaire, contexte, chiffres clés « (exemple) »). | Présentations / Une présentation, *construite sous vos yeux.* |
| 4 | 12,8 – 16,7 s | App : recherche | Ouvre sur la demande déjà envoyée (bulle en haut) ; étapes, réponse avec renvois [1] [2], survol d'une citation, liste des sources ouverte. | Recherche / Des réponses sourcées, *liens à l'appui.* · mention « pages sources de démonstration » |
| 5 | 16,7 – 20,7 s | App : graphique | La demande envoyée avec `ventes-2025.csv` joint ; la fiche de données (calculée par Bird), le graphique en barres, **trimestres dans l'ordre T1 → T4**, le pointeur lit la dernière barre. | Données / Votre fichier, *mis en graphique.* |
| 6 | 20,7 – 24,6 s | App : itinéraire | « Itinéraire de Nantes à Saint-Nazaire » : durée, distance, carte avec le tracé (données ouvertes enregistrées). | Cartes / L'itinéraire, *sur données ouvertes.* |
| 7 | 24,6 – 28,5 s | App : mail | « Réponds à Camille : son offre nous convient… » : le brouillon, « Rien n'a été envoyé. Vous relisez, vous envoyez. » | Mails / Le brouillon est prêt. *Vous l'envoyez.* |
| 8 | 28,5 – 34,4 s | App : Mode Réflexion | Ouvre sur le menu des cinq oiseaux parcouru de Colibri à Albatros, choix Faucon, la demande tapée, le calcul d'abonnement, « Bird a pris son vol en Faucon » ouvert : résumé et vérifications. | Mode Réflexion / Du Colibri à l'Albatros : *la réflexion qu'il faut.* |
| 9 | 34,4 – 40,3 s | App : brief du matin | « Fais-moi mon brief du matin à Lyon » : la carte « Bonjour » (résumé du jour), météo (MET Norway), titres (marqués « Exemples fictifs » par la carte et **floutés**), le jour (jour ouvré, prochain jour férié, vacances scolaires), marchés (BCE). | Brief du matin / Météo, titres, jour férié, marchés : *l'essentiel du jour.* · mention « titres d'exemple floutés » |
| 10 | 40,3 – 44,3 s | Carton sobriété | « Bird consomme *moins d'énergie.* » ; « Un petit modèle calcule moins à chaque mot. Et chaque réponse affiche dans Bird une estimation de ce qu'elle a coûté. » **Aucun chiffre.** | Sobriété |
| 11 | 44,3 – 48,2 s | Carton liberté | « Léger par nature, Bird s'installe *là où l'énergie vous convient.* » + Solaire · Hydraulique · Éolien · Chez vous · Le cloud de votre choix. | Liberté |
| 12 | 48,2 – 54,4 s | Carton final | Logo Bird, « Bird », « Rapprocher la puissance *du besoin.* », askbird.io, « Conçu en France » ; crédit musique. Fondu au noir. | — |

L'accueil vide n'apparaît qu'une fois (plan 2) : les plans 4 à 7 et 9 s'ouvrent sur la demande déjà envoyée, le
plan 8 sur le menu du Mode Réflexion ; chaque temps fort s'ouvre sur un contenu nouveau.

## Recadrage par format

Les captures sont faites une seule fois, en bureau (1440 × 900 px CSS, échelle 2). Chaque plan a une caméra
(`edit.js`, clés `cam`) qui décrit la zone à montrer ; `film.html` l'ajuste au cadre de chaque format :

- **16:9** — légende à gauche, fenêtre de l'app à droite (1200 × 896) ; on voit la colonne de conversation entière
  et le canevas quand il s'ouvre.
- **4:5** — légende en haut, fenêtre 984 × 870 ; la caméra resserre sur la colonne ou sur le canevas.
- **9:16** — légende en haut (zone sûre), fenêtre 1000 × 885 ; la caméra suit la colonne (≈ 1,3 ×) ; les
  diapositives en plein écran sont montrées entières sur fond sombre plutôt que coupées.

Dans les plans de conversation, la caméra reste dans la bande libre de la colonne, entre la barre du haut et la
zone de saisie (`capture.js` relève ces deux bords, `film.html` y borne le cadre) : jamais une barre de titre ou un
champ de saisie coupé à moitié. Les fenêtres 4:5 et 9:16 ont la proportion qui fait tenir la colonne entière
(736 px) dans cette bande.

Rien n'est mis en bandes noires d'office : la caméra choisit la zone utile de chaque instant (champ de saisie
pendant la frappe, carte ou canevas une fois la réponse là).

## Règles d'honnêteté appliquées

- Tout ce qui apparaît dans la fenêtre est l'application réelle en mode démo ; aucune réponse n'est redessinée.
- Mention permanente : « Interface réelle · scénario de démonstration » sur chaque plan d'application.
- Retouches (toutes listées dans `capture.js`) : badges propres au mode démo masqués comme sur les captures du site
  (`site/README.md`, « Captures et scènes ») ; temps d'étape et reçu de tokens du démo masqués (le serveur est ralenti
  pour la capture : ces nombres ne diraient rien de Bird) ; titres de presse fictifs du brief floutés ; pointeur
  dessiné aux positions réelles de la souris.
- Les marqueurs de contenu restent visibles : « Exemple de démonstration » sur la couverture, « Chiffres clés
  (exemple) », « (page de démonstration) » et « Ces deux pages sont fictives (mode démo) » dans la recherche.
- Chiffres affichés : aucun chiffre d'énergie (décision du propriétaire du 2 décembre 2026, `site/README.md`,
  « Chiffres interdits ») ; le carton sobriété est qualitatif. Aucun chiffre de vitesse, de matériel, de modèle de
  base ni de lieu d'exécution. Les seuls nombres visibles sont ceux du contenu filmé (météo, itinéraire, ventes du
  fichier joint, calcul d'abonnement, « Chiffres clés (exemple) » du deck d'exemple).
- « Conçu en France » seulement. Le logo est celui de Bird (barre latérale de l'app, en-tête du site).
