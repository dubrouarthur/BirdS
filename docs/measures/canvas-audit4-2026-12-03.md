# Canevas — audit 4 (03/12/2026)

Correctifs de l'audit 4 du canevas, mesurés avant / après sur un jeu fixe (mode démo, sans modèle). Avant = `HEAD`
4e7a1f6, après = la branche de ce correctif.

## Jeu fixe des analyses (titres, sujets de composants, puces)

15 cas écrits avant le correctif (titre d'un document à partir de la demande, titre du bloc ajouté d'un composant,
puce proposée ou non après l'édition) :

| Mesure | Avant | Après |
|---|---|---|
| Titre du document (« compte rendu … à partir de ces notes », 3 demandes de compte rendu + 3 témoins) | 3/6 | 6/6 |
| Titre du bloc ajouté (« une jauge du taux de remplissage », FR/EN, placement « à la fin » non pris pour sujet) | 2/5 | 5/5 |
| Puce non reproposée (son propre libellé tapé, diapo déjà présente) + 2 témoins | 2/4 | 4/4 |

Banc des déclenchements (`scripts/trigger_bench.py`) : 14467/14467 avant, 14467/14467 après (aucune régression).

## Parcours navigateur (tests/e2e/canvas_audit4.spec.js)

1280 et 360 px, clair et sombre, tous verts :

| Constat de l'audit | Avant | Après |
|---|---|---|
| `/cr` avec notes | « La réunion à partir de ces notes », décisions et actions inventées | « Compte rendu de la réunion », d'après vos notes : Décisions (budget validé, pilote lancé en mars), Actions (Gérer le planning · Paul) |
| Tableur : « Ajoute une ligne Total » | 2 livrables « Budget pilote », chacun v1 | 1 livrable, v2 dans l'historique, la ligne changée mise en évidence |
| Colonne « Total (€) » à 1280 | grille 606 px dans 562 px, colonne D masquée | 4 colonnes dans le panneau (texte coupé par « … ») |
| Site : « Ajoute une section tarifs » | aperçu en haut de page, « Nouvelle version du code : index.html +7 −0 » | aperçu sur « Tarifs » (sous l'en-tête collant, contour 1,5 s), onglet Code sur la 1re ligne ajoutée, « Section « Tarifs » ajoutée à la page », puce « Lien « Tarifs » au menu » qui l'ajoute au menu |
| Restyle violet | illustration du héros restée bleue | illustration à la couleur d'accent |
| Téléphone : « Ouvrir » de la carte v2 | ouvre en haut du document | ouvre sur la section ajoutée (« 5. Livrables ») |
| PDF diapos | titre de couverture 16 px (< sous-titre) | 54,8 px > 22,5 px |
| PDF document | titres au corps du texte ; sommaire « page 2 » partout | titres 14,3 px > 11,1 px ; sommaire = pages réelles (2,2,3,3,3,3) |
| « Voir les données » d'un graphique de diapo | 25×5 px, texte 3,8 px | sous la diapo, 32 px (44 px au doigt), texte 13,6 px |
| Noms accessibles (EN) | puces « Click to edit », « Slide 2 : Context » | puces nommées par leur texte, « Slide 2 · Context » |

## Autres correctifs (tests unitaires)

- Carte « Affiché » mise à jour quand on choisit une autre version ; barre d'ancienne version sur une ligne
  (« Version 1 sur 2 · 5 sections · Restaurer · Dernière version »).
- Anneau de survol des champs éditables limité aux pointeurs fins (plus d'anneau collant au doigt).
- Registre « vous » partout dans le canevas (« Indiquez vos couleurs / vos tarifs / les chiffres »).
- Le gabarit portfolio garde ses teintes par projet (choix de design) ; le restyle les aligne sur l'accent.

## Revue indépendante (03/12/2026)

Vérifié dans l'app (démo, 1280 et 360 px, clair et sombre) : tous les correctifs ci-dessus tiennent. Défauts trouvés et
corrigés, chacun avec son test :

| Constat de la revue | Avant | Après |
|---|---|---|
| Notes en minuscules (« budget pilote lancé en mars, projet suit son cours ») | lues comme actions : « Piloter lancé en mars · Budget », « Suivre son cours · Projet » | décision « Budget pilote lancé en mars », point « Projet suit son cours » ; responsable = un nom écrit avec sa majuscule par la personne |
| « Décision : on garde le prestataire » | rangée dans « Points abordés » | dans « Décisions » |
| Tableur à 360 px (`is-fit`) | 4 en-têtes coupés (« Quant… », « Coût u… », « Total (… ») | la grille défile de côté, aucun en-tête coupé (0/4), colonne n° à 2,6 rem |
| Ligne changée du tableur | un anneau par cellule (barres verticales bleues) | une bande (filets haut et bas) |
| Barre d'ancienne version à 360 px | « Version 1… » coupé | « Version 1 sur 2 » entier, boutons dessous (81 px) ; bureau inchangé (45 px) |
| 2e « Ajoute une section tarifs » | « Nouvelle version du code », deux `id="tarifs"` | « Section « Tarifs » ajoutée », `id="tarifs-2"` |
| « une jauge du taux de remplissage de 80 % » | bloc « Taux de remplissage de 80 % » | bloc « Taux de remplissage » |
| « compte rendu de la réunion d'équipe : … » | « La réunion d'équipe » | « Compte rendu de la réunion d'équipe » |
