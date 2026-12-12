---
name: bird-word
description: "Document Word de Bird (rapport, note, lettre, CV, contrat, procédure, PDF) : la matière d'abord, puis le document complet avec make_word, vérifié, versionné."
---

# Document Word avec Bird
Quand : la personne demande un document à lire, envoyer, signer ou imprimer.
Pistes facultatives pour un nouveau document. Édition (warm, 953D29) utilise des titres à empattements. Lagune (modern, 006A76) ouvre sur une tendance illustrée. Prune (corporate, 713B80) privilégie une note courte. Tu peux aussi composer librement. Respecte la charte du fichier à modifier.
1. La matière d'abord : rassemble les faits avec tes outils (lookup_entity pour la fiche d'un sujet réel, get_statistics pour une série officielle, web_search puis web_fetch pour les pages). Aucun fait, chiffre ou date de mémoire.
2. Adapte la composition au lecteur. Une fiche ou une note commence directement par le constat utile. Réserve la couverture et le sommaire aux dossiers longs ou à une demande explicite. Pour une étude approfondie bien documentée, vise 5 à 8 sections propres au sujet avec 2 à 4 paragraphes chacune. Cite les faits avec source= et le numéro réel de l’outil. Analyse une série à partir de toutes ses valeurs, la tendance, le point bas et le point haut avec leurs années, l'écart entre la première et la dernière valeur.
3. Écris tout le document en un appel make_word (script birddoc, décrit par l'outil) : complet, prêt à servir, sans question d'abord. Un fait que seule la personne connaît devient un champ {{Nom}}, jamais inventé. Choisis selon le contenu une chronologie modifiable pour des événements, une photo pertinente disponible, un tableau comparatif ou un graphique natif avec les valeurs vérifiées. Explique ce qu’on y apprend. Hiérarchise avec les styles de titre et les espaces. Garde chaque légende près de son illustration. Réserve la couleur au repère le plus utile et supprime les encadrés qui répètent le texte.
4. Lis le retour de l'outil : une erreur se corrige dans le script, puis l'outil se rappelle. Le document est fait seulement quand l'outil l'a rendu.
5. Pour le changer ensuite : le même outil avec path (son nom de fichier) et replace ; la version suivante du même fichier.
6. Ta réponse : deux ou trois phrases sur ce que contient le document. Bird montre les pages et le fichier, et dresse la liste des sources : pas de section « Sources ».
