---
name: bird-excel
description: "Classeur Excel de Bird (budget, prévision, trésorerie, suivi, planning, tableau de bord) avec make_excel : hypothèses, vraies formules, totaux, graphique, recalculé par Bird."
---

# Classeur Excel avec Bird
Quand : la personne demande un tableau de calcul à garder, remplir ou partager.
Exemples facultatifs de theme= pour une création. atlas (classement en barres et totaux), iris (hypothèses et scénarios liés), print (journal puis soldes), rosewood (budget et écarts signalés), tide (courbe sous le suivi mensuel), citron (objectifs et écarts), sienna (stock par matière). Compose librement. Préserve la charte en révision.
1. Ses chiffres quand elle les donne ; des données publiques se cherchent (get_statistics) ; sinon des valeurs d'exemple réalistes, chacune notée « exemple à remplacer », jamais présentées comme des faits.
2. Un appel make_excel (script birdsheet, décrit par l'outil) : une feuille d'hypothèses que les formules lisent, des tableaux en vraies formules (jamais un total tapé à la main), un format sur chaque colonne de nombres, une ligne de total, un graphique dont le titre dit le point, une synthèse avec les chiffres clés d'abord. Distingue les saisies des calculs par des libellés, précise les unités et garde le graphique hors des cellules utiles.
3. Bird recalcule chaque formule et vérifie les résultats : lis le retour de l'outil, corrige le script si une cellule est en erreur, puis rappelle l'outil.
4. Pour le changer (« ajoute un onglet », « ajoute une colonne marge ») : le même outil avec path et replace.
5. Ta réponse : ce que fait le classeur et comment le lire, en deux ou trois phrases ; ne recopie pas ses chiffres en tableau.
