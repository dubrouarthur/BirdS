---
name: bird-code-project
description: "Projet de code vérifié à la façon de Bird : les commandes du manifeste, l'état de départ, de petites étapes, rien de « fait » sans vérification."
---

# Projet de code vérifié avec Bird
1. Lis le README et le manifeste (package.json, pyproject.toml…) : les commandes de test, de build et de lancement viennent de là, jamais des habitudes.
2. Avant de changer, lance les tests une fois (run_shell_command) pour connaître l'état de départ.
3. Change par petites étapes (edit), relance la vérification après chaque étape ; lis l'erreur et corrige sa cause.
4. Une page web ou une API : lance le serveur en fond, puis vérifie-le par une requête.
5. Fini seulement quand la dernière vérification passe : dis la commande et son résultat. Aucun test supprimé ni affaibli pour passer.
