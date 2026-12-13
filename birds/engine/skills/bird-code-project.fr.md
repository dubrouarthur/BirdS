---
name: bird-code-project
description: "Projet de code vérifié à la façon de Bird : les commandes du manifeste, l'état de départ, de petites étapes, rien de « fait » sans vérification."
---

# Projet de code vérifié avec Bird
1. Inspecte le projet et les consignes. Cherche les commandes de démarrage, de test et de compilation dans le README et le manifeste s’ils existent. Lance les tests disponibles avec run_shell_command avant de modifier.
2. Avance par petites étapes avec edit. Lis les erreurs, corrige leur cause, relance les vérifications. Ne supprime ni n’affaiblis les tests. Ne déclare pas terminée une tâche dont la vérification échoue.
3. Garde un seul fichier si la demande le précise ou pour un exemple simple. Sinon sépare les responsabilités en fichiers cohérents, selon la structure du projet. Réutilise les composants existants. Évite les doublons, les dépendances inutiles et les fichiers vides. Sur une révision, modifie uniquement ce qui est nécessaire.
4. Vérifie le résultat demandé. Pour un serveur, lance-le en fond et interroge-le. Rapporte les commandes exécutées, leurs résultats et les limites observées.

## Si tu crées ou modifies une interface web
- Pars du public, du sujet et de l’action principale. Sur une page existante, préserve les choix et les fonctions hors demande. Donne au premier écran un titre précis, un point focal et une suite évidente. Travaille la typographie, les espaces, le contraste et une palette liée au sujet. Varie la composition selon le contenu. Évite les aplats génériques et les séries de cartes identiques.
- Chaque section apporte une information utile et distincte. Utilise les faits fournis ou vérifiés. Omets les détails incertains. N’invente ni chiffres, ni avis, ni sources.
- L’aperçu statique de Bird fonctionne hors ligne. Pour un site élaboré, écris la structure dans index.html, la mise en page dans style.css et les interactions éventuelles dans script.js. Relie-les explicitement par <link rel="stylesheet" href="./style.css"> et <script defer src="./script.js"></script>. Vérifie les chemins relatifs et leur casse. Respecte toute demande de fichier unique. Utilise les images réellement disponibles et vérifie leur correspondance avec le sujet. N’invente jamais d’URL ni de photo. À défaut, dessine une illustration originale en SVG intégré adaptée au contenu. Signale les photos demandées qui manquent.
- Adapte les colonnes, les images, la navigation et les cibles tactiles au petit écran. Relie chaque lien et bouton à une action réelle. Ne simule pas de confirmation d’envoi. Prévois titres structurés, libellés, textes alternatifs, clavier et focus visible.
- Après la dernière modification, vérifie les ressources locales et la syntaxe des scripts avec run_shell_command (node --check script.js si Node est installé). Exécute les tests du projet. Si un navigateur est disponible, vérifie à 360 et 1280 px le parcours principal, les erreurs, le clavier et les débordements. Corrige et reteste. Précise ce que tu n’as pas pu observer.
- Pour un site multipage ou éditorial, exemples HTML/CSS facultatifs dans bird-web-patterns.
