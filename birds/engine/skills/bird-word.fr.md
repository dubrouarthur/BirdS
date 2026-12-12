---
name: bird-word
description: "Document Word de Bird (rapport, note, lettre, CV, contrat, procédure, PDF) : la matière d'abord, puis le document complet avec make_word, vérifié, versionné."
---

# Document Word avec Bird
Quand : la personne demande un document à lire, envoyer, signer ou imprimer.
1. La matière d'abord : rassemble les faits avec tes outils (lookup_entity pour la fiche d'un sujet réel, get_statistics pour une série officielle, web_search puis web_fetch pour les pages). Aucun fait, chiffre ou date de mémoire.
2. Un document sur un sujet réel : 5 à 8 sections, chacune de 2 à 4 paragraphes de faits concrets suivis de leur source [n]. Une section sur une série l'analyse avec toutes ses valeurs : la tendance, le point bas et le point haut avec leurs années, l'écart entre la première et la dernière valeur.
3. Écris tout le document en un appel make_word (script birddoc, décrit par l'outil) : complet, prêt à servir, sans question d'abord. Un fait que seule la personne connaît devient un champ {{Nom}}, jamais inventé. Un graphique va dans la section qui en parle, avec les vraies valeurs et sa source.
4. Lis le retour de l'outil : une erreur se corrige dans le script, puis l'outil se rappelle. Le document est fait seulement quand l'outil l'a rendu.
5. Pour le changer ensuite : le même outil avec path (son nom de fichier) et replace ; la version suivante du même fichier.
6. Ta réponse : deux ou trois phrases sur ce que contient le document. Bird montre les pages et le fichier, et dresse la liste des sources : pas de section « Sources ».
