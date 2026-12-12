# Bird dans vos applications

**Premier essai recommandé dans Excel.** Sélectionner un tableau, demander la marge de chaque mois, comparer les formules proposées puis les appliquer dans le classeur ouvert. On peut annuler la modification depuis le même volet. Le fichier ne fait aucun aller-retour entre deux éditeurs.

[Télécharger la maquette interactive](bird-dans-vos-applications.html) avec le bouton de téléchargement de GitHub, puis ouvrir le fichier HTML. Les quatre exemples utilisent des données fictives. Tout fonctionne hors ligne. La maquette ne lit aucun autre fichier et n’installe rien.

![Aperçu de cinq formules de marge dans une feuille avec le volet Bird](excel.png)

## Ce que l’on proposerait

| Où | Cible choisie par la personne | Action à valider | Contrôle du résultat |
|---|---|---|---|
| Excel | Une plage, incluant la colonne de résultat | Insérer cinq formules de marge | Relire les formules et les nombres recalculés. Tester les cellules vides, protégées et filtrées. |
| PowerPoint | Un titre et les valeurs nécessaires d’un graphique | Remplacer le titre en conservant le visuel | Vérifier le texte, sa place et le graphique. Si les données sont indisponibles, les demander. |
| Word | Un paragraphe | Raccourcir en conservant chiffres et dates | Comparer le sens, les chiffres, les commentaires et la mise en forme. |
| Navigateur | Une note dans un onglet et deux champs | Préremplir un brouillon sans enregistrer | Relire les champs. Pour les sites qui enregistrent à la frappe ou sans comportement connu, proposer du texte à copier. |

![Aperçu d’un nouveau titre dans la diapositive active](powerpoint.png)

| Un paragraphe dans Word | Une autorisation dans le navigateur |
|---|---|
| ![Révision de la lettre de mai](word.png) | ![Choix entre autoriser une fois et refuser](onglet.png) |

## Garder la main

- **Avant l’envoi à Bird**, montrer le nom du document, la sélection, la destination et les données à partager. Les exemples Office commencent après cette étape. L’exemple du navigateur permet aussi de refuser l’accès.
- **Avant l’écriture**, comparer à nouveau le document, la sélection, les valeurs et la version aux données de départ. Si un collègue a modifié la plage, proposer une nouvelle comparaison. Refuser toute opération hors de la zone présentée.
- **Après l’écriture**, relire le résultat dans l’application. Une annulation vérifie que les valeurs sont encore celles écrites par Bird. Ne jamais écraser le travail intervenu entre-temps. En cas de retour réseau incertain, vérifier avant de rejouer.
- **À tout instant**, laisser un indicateur visible et une commande d’arrêt. Une autorisation prend fin au changement de cible ou de compte, à la fermeture ou à son expiration. Un arrêt interrompt les étapes suivantes. Il ne garantit pas l’annulation d’une opération déjà reçue par un service.

## Première intégration technique

**Excel.** Un [complément Office](https://learn.microsoft.com/en-us/office/dev/add-ins/overview/office-add-ins) affiche le volet. Utiliser [la plage sélectionnée](https://learn.microsoft.com/en-us/office/dev/add-ins/excel/excel-add-ins-ranges-set-get) et [l’API des formules](https://learn.microsoft.com/en-us/office/dev/add-ins/excel/excel-add-ins-ranges-set-get-values). Prévoir un échange dédié à la sélection. Réutiliser les principes de [délimitation](../../birds/harness/workbook/planner.py) et de [validation](../../birds/harness/workbook/ops.py) du tableur. La route actuelle de [modification](../../birds/web/workbook_api.py) attend le contenu du fichier. Garder les références de cellules et les formules sous contrôle local. Une opération autorisée décrit les cellules et la transformation. Bird ne peut pas exécuter de script arbitraire dans le volet.

**Identité et installation.** Tester d’abord une distribution privée sur Excel Windows, Mac et Web avec une page HTTPS dédiée, un manifeste aux droits minimaux et une [connexion par dialogue Office](https://learn.microsoft.com/en-us/office/dev/add-ins/develop/auth-with-office-dialog-api). Distinguer les droits techniques du complément de la sélection autorisée par la personne. Séparer cette page du chat pour conserver ses protections contre l’intégration externe. Employer une session courte et révocable. Vérifier la déconnexion et les changements de compte.

**PowerPoint et Word.** Vérifier les API disponibles sur chaque hôte. Pour une [forme PowerPoint](https://learn.microsoft.com/en-us/office/dev/add-ins/powerpoint/shapes), conserver les identifiants de diapositive et de forme. Pour [Word](https://learn.microsoft.com/en-us/office/dev/add-ins/word/word-add-ins-programming-overview), identifier le passage par sa plage et son contexte. En cas de doute, rester en mode suggestion. Les identifiants internes du fichier Office exporté ne désignent pas nécessairement les objets de la session en cours.

**Navigateur et poste.** Utiliser les connecteurs existants en priorité. Une extension [activeTab](https://developer.chrome.com/docs/extensions/develop/concepts/activeTab) peut ensuite travailler dans l’onglet choisi. Ajouter une invalidation explicite lors de toute navigation, y compris au sein du même domaine. Aucune page ne peut autoriser elle-même une action. Pour les autres logiciels, étudier un compagnon local signé, limité à une application et à une tâche. L’appairage de Bird local et ses dialogues constituent un point de départ. Exclure les mots de passe, les codes de connexion, le presse-papiers global et les fenêtres non choisies. Garder l’Atelier Railway séparé du poste.

**État de validation.** Quatre exemples parcourus sur Chromium à six largeurs entre 320 et 1 280 px, avec comparaison, application, annulation et arrêt. La maquette du navigateur teste aussi le refus. Aucune requête externe observée. La compatibilité avec les applications installées, les modifications concurrentes et l’annulation réelle restent à démontrer.
