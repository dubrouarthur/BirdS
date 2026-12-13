# Bird · Vérifier une interaction, reprendre un fichier et se connecter à Office

13 décembre 2026 · Audit sur des projets et des comptes fictifs

Sur la branche de travail, les 1 472 tests JavaScript et les 241 tests ciblés de l’Atelier ont réussi. Sur la copie de publication, 36 tests Python ont réussi ainsi que les deux scénarios de connexion en navigateur. Le retour simulé depuis Google utilise une nouvelle navigation pour que Playwright intercepte aussi la page de retour. [Priorités et critères de réussite](../ROADMAP.md).

## Vérification de la publication

La révision [16c5bbe3](https://github.com/dubrouarthur/BirdS/commit/16c5bbe3cd7e11cb0f3ccc087530ae9e2434091b) est servie par [askbird.io](https://www.askbird.io/). Le volet Office et dix ressources de l’interface correspondent octet pour octet à la copie testée. Les deux langues de l’Académie chargent la version `e35ea3e665db`.

Sans compte connecté, le service de connexion propose Google. Une demande aléatoire jamais approuvée renvoie `pending` via la fonction de base de données. Le contrôle n’a associé aucun compte et n’a ouvert aucun document. La page de confirmation interdit l’intégration en cadre et le cache. Les trois endpoints d’inférence ont été vérifiés en pause.

## L’Atelier teste un comportement

Le test de l’herbier démarre sans réponse. Playwright clique sur **Identifier**, puis vérifie que « Chêne » apparaît. Bird exige deux observations indépendantes. Un texte déjà visible au chargement, une interaction sans effet ou un contrôle interrompu ne suffisent pas. L’agent peut fournir des étapes de clic, de saisie fictive et de clavier à `check_page`. Le dernier parcours du tour est rejoué sur la version enregistrée. Les valeurs saisies ne sont pas transmises au tour suivant.

Les commandes de compilation, la collecte seule, les suites sans test et les lancements en arrière-plan ne justifient plus les annonces habituelles de réussite des tests unitaires. Une modification ultérieure invalide le résultat précédent. Ces contrôles se limitent aux commandes et formulations reconnues. Le choix du parcours et la pertinence des assertions restent à évaluer sur chaque projet.

- [Herbier, Chromium en mode sombre](../screenshots/agent-office-2026-12-13/360-dark.jpg) · [Chat, contrôle incomplet](../screenshots/agent-office-2026-12-13/partial-fr-360.png)
- Le test d’intégration exécute la CLI Qwen Code 0.29.9 et Chromium avec des réponses de modèle simulées. Les vues de contrôle sont à 360 px en clair et sombre et 1 280 px en clair. Les captures du chat proviennent d’une démo.

## Les documents restent modifiables au tour suivant

| Fichier | Défaut reproduit et contrôle de régression |
| --- | --- |
| Word | Les cellules qui prolongent une fusion verticale pouvaient devenir des cibles invisibles. Le tableau est reconstruit avec les coordonnées de la grille. Deux réouvertures conservent la fusion, le texte modifié et la cellule voisine. |
| Excel | Une insertion dans un tableau pouvait ramener un total à zéro. Après insertion puis suppression de colonnes et réouverture, `SUM(TVentes[Total])` vaut toujours 80 dans le classeur de test. Les filtres et tris suivent les colonnes survivantes. |
| PowerPoint | La réécriture d’un paragraphe pouvait doubler un numéro ou figer une date. Les champs restent automatiques dans les textes, groupes, tableaux et notes. Si leur position est ambiguë, la modification est refusée et le texte reste intact. |

[Rendu Word sur téléphone](../screenshots/agent-office-2026-12-13/reading-360-table.png) · [Champs PowerPoint avant et après](../screenshots/agent-office-2026-12-13/champs-pptx.png)

Les tests ouvrent de vrais fichiers Office. Les rendus Word et PowerPoint ont été inspectés avec LibreOffice. Les essais du chat couvrent la modification manuelle, la fermeture, la reprise après interruption et la réouverture sur mobile et ordinateur.

## L’Académie ouvre chaque leçon par un exercice

Les 55 leçons des huit cours ont été parcourues dans Chromium en français à 320 px et en anglais à 1 280 px. Les 35 questions à choix expliquent chaque réponse. Les 12 simulations ont une cible atteignable et la validation disparaît si la valeur redevient incorrecte. Les huit autres ateliers suivent un scénario du cours. Dans l’exercice sur les invitations, on peut désormais ajouter ou retirer le lieu. Ces essais libres laissent les notes et les certificats intacts.

[Tri de courrier](../screenshots/agent-office-2026-12-13/start-fr.png) · [Indice après une erreur](../screenshots/agent-office-2026-12-13/langage-1-fr320.png) · [Remplissage d’une salle](../screenshots/agent-office-2026-12-13/travail-0-fr320.png) · [Vérifier une annonce en anglais](../screenshots/agent-office-2026-12-13/ethique-1-en1280.png)

## Le complément Office ouvre Bird dans le navigateur

1. Dans le complément, choisir [Se connecter à Bird](../screenshots/agent-office-2026-12-13/microsoft-Excel-fr-start.png). La page utilise la session Bird du navigateur ou propose de se connecter.
2. [Vérifier le compte et le numéro](../screenshots/agent-office-2026-12-13/microsoft-Excel-fr-consent.png) dans les deux fenêtres. Confirmer uniquement une demande que l’on vient de lancer.
3. [Revenir dans Office](../screenshots/agent-office-2026-12-13/microsoft-Excel-fr-connected.png). La connexion se termine automatiquement. Le brouillon reste disponible et son envoi reste manuel. **Avec un code** reste accessible en secours.

La demande expire après trois minutes. Le volet garde en mémoire un accès de quinze minutes limité à l’application sélectionnée. L’association ne transmet aucun document. La migration additive Supabase a été appliquée et les droits contrôlés. L’accès direct à la table est fermé aux rôles de l’application. Seul le rôle serveur peut appeler la fonction parmi ces rôles. Six tests PostgreSQL locaux couvrent notamment la concurrence, la réutilisation et l’expiration.

Les parcours Chromium utilisent des fenêtres séparées, un hôte Office simulé et des réponses de connexion fictives. Le test avec un compte Microsoft 365 réel et le retour depuis un fournisseur d’identité externe restent à faire. Les contrôles d’interface ont été relancés par parcours après des délais de navigation dépassés lors de la passe générale.
