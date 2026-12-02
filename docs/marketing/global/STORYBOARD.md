# Bird, film global : storyboard

Film promotionnel LinkedIn, **59 s**, trois formats (4:5, 9:16, 16:9), sous-titres en français (LinkedIn lance les
vidéos sans le son). Ton : confiant, porté par l'idée. Trois temps : l'idée d'abord (motion design dessiné), puis ce
que fait Bird (montage rapide dans la vraie interface), puis la confiance et la signature.

Son généré (`audio.py`) sur une grille fixe de **120 BPM** : un temps = 0,5 s, une mesure = 2 s. Chaque coupe tombe
sur un premier temps de mesure.

| # | Temps | Plan | Ce qu'on voit | Texte à l'écran |
|---|-------|------|---------------|-----------------|
| 1 | 0,0 – 3,8 s | Idée : l'accroche | Fond obsidienne, un anneau aussi grand que le cadre (« gigantesque ») qui respire sur chaque mesure (un écho de l'anneau part toutes les 2 s, le fond dérive). La phrase est **entière dès la première image** (vignette du post). | « L'IA dont nous avons besoin *n'a pas à être gigantesque.* » |
| 2 | 3,8 – 9,8 s | Idée : à l'échelle | L'anneau se resserre en un grand cercle (« Un grand modèle »). Sur le temps de 5 s, un point surgit à côté : rayon dix fois plus petit, donc surface **cent fois plus petite** (« Bird S 4B »). Le cercle et le point respirent ensemble (le rapport 1/10 tient), le point pulse sur chaque temps. | « À l'échelle » · « Petit *par conviction.* » · « Environ 100 fois plus petit qu'un grand modèle. » |
| 3 | 9,8 – 15,0 s | Idée : liberté | Le grand cercle s'efface, le point gagne le centre ; sur cinq temps (11 à 13 s), il se relie à cinq lieux dessinés : Chez vous, Votre serveur, Solaire, Hydraulique, Éolien ; les liens s'écoulent du point, les lieux flottent. | « Liberté » · « Léger, Bird s'installe *où l'on veut.* » · « Sur votre ordinateur ou votre serveur, avec des sources d'énergie variées. » · drapeau « Conçu en France » |
| 4 | 15,0 – 16,0 s | Transition | Le point s'ouvre en un disque qui laisse voir l'accueil de l'application (la fenêtre monte déjà) et grandit jusqu'à remplir le cadre ; pas d'éclair blanc ; la coupe tombe à 16 s (impact sonore). | (aucun) |
| 5 | 16 – 18 s | App : accueil | L'accueil réel : « Des petits modèles pour de vrais usages », les grandes cartes ; la fenêtre monte en place. | Bird S 4B · conçu en France / Un petit modèle. *Tout ce qu'il vous faut.* |
| 6 | 18 – 22 s | App : brief du matin | « Fais-moi mon brief du matin à Lyon » déjà envoyé, la fiche : météo (MET Norway), puis les titres, marqués « Exemples fictifs » par la fiche. | Brief du matin / Votre journée, *en une fiche.* · « titres fictifs » |
| 7 | 22 – 26 s | App : présentation | « Fais une présentation sur la tour Eiffel » : le canevas s'ouvre, « Bird écrit… 2, 3… 6 diapositives », les diapositives arrivent une à une, puis on descend dans le deck. | Présentations / Une présentation, *diapositive après diapositive.* · « contenu d'exemple scripté » |
| 8 | 26 – 30 s | App : graphique | « Fais un graphique : ventes par trimestre, T1 120, T2 150, T3 170, T4 210 » : le graphique en barres de ces chiffres. | Graphiques / Vos chiffres, *en graphique.* |
| 9 | 30 – 34 s | App : recherche sourcée | « C'est quoi l'Unesco ? » : la fiche encyclopédique (extrait de Wikipédia, faits Wikidata), « Lire sur Wikipédia », et à son pied « Extrait de Wikipédia (CC BY-SA 4.0) · Données Wikidata (CC0) ». | Recherche / Sourcé, *licence comprise.* · « fiche Wikipédia enregistrée » |
| 10 | 34 – 38 s | App : carte | « Montre sur une carte les restaurants près de la gare de Lyon » : la carte OpenStreetMap, ses huit repères, la liste. | Cartes / Les bonnes adresses, *sur la carte.* · « données OpenStreetMap enregistrées » |
| 11 | 38 – 42 s | App : document Word | « Rédige une note de synthèse sur la Révolution française » : le document s'écrit dans le canevas (sommaire, synthèse, frise), puis, coupe sur le temps de 40 s, sa carte dans la conversation avec « .docx » et « PDF », tenue 2 s. | Documents / Un document Word, *prêt à partager.* · « contenu d'exemple scripté » |
| 12 | 42 – 46 s | App : Mode Agent | « Fais une recherche approfondie sur la filière hydrogène vert en France » : « Mode Agent activé », le tableau de l'équipe en direct (sous-questions, étapes, sources lues, affirmations vérifiées), coupé avant qu'il se replie. | Mode Agent / Les grandes tâches, *étape par étape.* · « pages et acteurs fictifs » |
| 13 | 46 – 52 s | Confiance | Fond obsidienne, une ligne par temps (46, 47, 48 s) : elle monte, son pictogramme pulse ; puis une lente poussée. | « Confiance » · « Les sources et les licences, *affichées.* » · « Aucun mail envoyé *à votre place.* » · « Vos conversations restent *dans votre navigateur.* » |
| 14 | 52 – 59 s | Carton final | Le logo de Bird (tracés de `site/assets/mark.svg`, un battement d'ailes), « Bird », la phrase, askbird.io, « Conçu en France ». Fondu au noir sur la dernière 0,7 s. | « Rapprocher la puissance *du besoin.* » · askbird.io · Conçu en France |

Sur chaque plan d'application, en bas : « Interface réelle · scénario de démonstration » (et la précision du plan).
Chaque plan d'application pousse lentement (3,5 % sur le plan) : l'image ne se fige jamais, même quand l'application
attend. Les cartons confiance et final poussent de même, leur halo dérive.

## Le son, mesure par mesure

- 0 – 16 s : nappe (Dmaj9, Bm9, Gmaj7(#11), A6sus, un accord par mesure), une note pincée par demi-mesure, une cloche
  sur chaque forme qui apparaît (5 s ; 11, 11,5, 12, 12,5, 13 s), une montée de souffle filtré avant 16 s.
- 16 – 46 s : impact grave + accord de cloches sur la coupe ; grosse caisse feutrée sur chaque temps, shaker en
  croches, arpège pincé en croches ; une cloche à chaque changement de légende (18, 22, 26, 30, 34, 38, 42 s).
- 46 – 52 s : impact ; la grosse caisse ne garde que le premier temps de chaque mesure ; cloches à 47 et 48 s.
- 52 – 59 s : impact ; la nappe se pose sur l'accord de ré (tonique), −2,5 dB, fondu sur les 2,5 dernières secondes.

## Recadrage par format

Les captures sont faites une fois, en bureau (1440 × 900 px CSS, échelle 2). Chaque plan a une caméra (`edit.js`,
clés `cam`) que `film.html` ajuste au cadre de chaque format :

- **16:9** : légende à gauche, fenêtre à droite (1200 × 896).
- **4:5** : légende en haut, fenêtre 984 × 870.
- **9:16** : légende en haut (y ≈ 190), fenêtre 1000 × 1020 (y 520 à 1540), mention à y = 1560 : tout ce qui
  compte reste au-dessus de y = 1610 (la bande que LinkedIn recouvre). Le motion design et les cartons sont
  composés pour chaque format (anneau, cercles et lieux placés d'après la taille du cadre).

La caméra ne grossit jamais un pixel capturé au-delà de 1:1 (largeur minimale = moitié de la fenêtre, captures en
2×) ; `render.js` mesure l'agrandissement maximal à chaque rendu et refuse de continuer au-delà de 1.
