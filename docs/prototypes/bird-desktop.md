# Bird Desktop · Agir dans une application ouverte

**Étude de faisabilité du 12 décembre 2026.** Je recommande une application Bird Desktop signée pour Windows et macOS. Elle permettrait de choisir une fenêtre sur son ordinateur, de demander une modification et de la vérifier dans le logiciel d’origine. La [maquette existante](README.md) illustre la comparaison et l’annulation sur des données fictives. Le contrôle d’applications installées reste à développer et à tester.

## Un premier usage en dehors d’Office

Une personne prépare une note dans un éditeur de texte. Elle demande « Raccourcis ce passage en gardant la date et le prix. » Le pilote commence par un champ de texte brut entièrement sélectionné, sans publication automatique. Il couvre ainsi une modification réelle avec une cible précise et un retour en arrière vérifiable.

1. Dans le menu **+** du chat, choisir **Sur mon ordinateur**. Le compagnon affiche le sélecteur de fenêtres du poste. La personne choisit l’éditeur. Les noms des autres fenêtres restent sur l’appareil.
2. Dans le volet local, **Partager cette sélection** indique l’application, le passage exact et la destination du traitement. Le refus reste possible. Si seule une partie du texte est sélectionnée et que le logiciel permet seulement de remplacer le champ entier, Bird propose le texte à copier.
3. Le volet affiche les différences. « Le 12 juin, le tarif passe à 49 € par mois. » La date et le prix sont comparés à la source. Une omission bloque l’application de cette proposition. **Appliquer** et **Refuser** restent visibles.
4. Le compagnon vérifie à nouveau la cible, remplace le texte puis le relit. Le chat signale **Modification vérifiée** seulement si la valeur relue correspond. La personne peut choisir **Annuler la modification**.
5. Une demande suivante, « Garde aussi la mention HT », reprend la version effectivement relue. Tout changement de cible ou de valeur impose une nouvelle comparaison.

Pendant la tâche, une barre locale indique par exemple **Bird agit dans Éditeur · Arrêter**. Elle reste accessible au clavier et à la souris même si le navigateur ne répond plus. Le pilote ne permet aucun contrôle à distance depuis un autre appareil.

## Architecture proposée

| Composant | Responsabilité | Limite |
|---|---|---|
| Chat et agent Bird | Proposer un résultat et demander une opération précise. Qwen Code, lorsqu’il est utilisé, reçoit le résultat vérifié pour poursuivre ou terminer le travail. | Le contenu lu dans un document est une donnée. Une instruction qu’il contient ne peut accorder de droit. |
| Service Bird | Relier la demande au bon compte, à l’appareil, à la conversation et à la tâche. Acheminer les propositions par une connexion chiffrée initiée par le compagnon. | Aucun port de contrôle ouvert sur le réseau. Une approbation dans la page web seule ne déclenche aucune écriture. |
| Compagnon local | Identifier la fenêtre et l’objet, afficher la comparaison, valider l’accord et exécuter une opération à la fois. | Seuls les types d’action explicitement pris en charge sont permis. Exclure les commandes libres, les scripts fournis par le modèle, les clics à des coordonnées et les frappes simulées. |
| Atelier Railway | Continuer à isoler le code, les tests et la création de fichiers sur le serveur. | Une machine d’Atelier ne reçoit ni les droits du poste ni les accès du compagnon. Un fichier produit par l’Atelier reste à examiner avant import. |

Réutiliser les principes de [session courte](../../birds/engine/session.py), de [confirmation et de suivi des appels](../../birds/engine/execute.py) et des [dialogues natifs](../../birds/web/local_dialogs.py). Créer une autorisation propre à Desktop. [Bird local](../LOCAL.md) concerne notamment l’exécution du modèle sur l’ordinateur. Son appairage et [l’accès en lecture aux dossiers](../../birds/web/local_folders.py) ne confèrent aucun droit d’écriture dans une application.

Le compagnon fonctionnerait avec le modèle hébergé sans installation de poids sur le poste. Proposer une connexion par le navigateur système selon les [recommandations pour applications natives](https://www.rfc-editor.org/rfc/rfc8252.html), avec code à usage unique et PKCE. Conserver les identifiants de l’appareil dans le coffre du système. Afficher les appareils associés et permettre leur révocation depuis le compte.

## Windows, macOS et Office

| Cible | Approche à tester | Quand rester en suggestion |
|---|---|---|
| Windows 11 | Compagnon .NET signé, distribué en [MSIX](https://learn.microsoft.com/en-us/windows/msix/package/signing-package-overview). Utiliser [UI Automation](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-controlpatternsoverview) et vérifier les capacités de chaque contrôle. [TextPattern](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-implementingtextandtextrange) permet de lire du texte. [ValuePattern](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-implementingvalue) peut remplacer une valeur entière si le contrôle le permet. | Champ protégé, texte riche, sélection partielle non remplaçable, fenêtre administrateur ou [niveau d’intégrité incompatible](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-securityoverview). |
| macOS | Application Swift signée et [notariée](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution). Après accord dans [Accessibilité](https://support.apple.com/fr-fr/guide/mac-help/mh43185/mac), lire la sélection via [AXUIElement](https://developer.apple.com/documentation/applicationservices/axuielement) et vérifier que l’attribut cible accepte une modification. | Accès refusé, objet disparu, sélection instable ou attribut en lecture seule. Pour une application scriptable, étudier ensuite des [Apple Events](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.automation.apple-events) prédéfinis, avec [accord d’automatisation](https://support.apple.com/fr-fr/guide/mac-help/mchl07817563/mac) distinct par application. |
| Excel, Word et PowerPoint | Le [complément Office.js](https://learn.microsoft.com/en-us/office/dev/add-ins/overview/office-add-ins) garde l’accès aux cellules, paragraphes et formes. Tester [les capacités présentes dans l’hôte](https://learn.microsoft.com/en-us/office/dev/add-ins/develop/specify-api-requirements-runtime). Conserver le même volet et le même vocabulaire que Desktop. | Objet non identifiable, classeur protégé, modification concurrente ou fonction manquante. Une seule voie d’écriture par opération. Un refus dans Office exclut une seconde tentative par l’interface système. |

Les autorisations d’accessibilité peuvent techniquement couvrir plusieurs applications. Le compagnon doit donc limiter chaque opération à la cible choisie. Pour les éditeurs qui ne révèlent pas leurs objets de façon fiable, garder la copie manuelle. Aucune capture générale d’écran ou lecture du presse-papiers dans le pilote.

## Accès, incidents et annulation

| État affiché | Ce que Bird peut faire |
|---|---|
| **Déconnecté** ou **Refusé** | Aucune lecture du contenu ni écriture. |
| **Sélection locale** | Montrer sur le poste le passage à partager. Exclure champs de mot de passe, codes de connexion et zones sensibles. Au moindre doute sur la nature du champ, s’arrêter. |
| **Lecture autorisée** | Transmettre une fois le passage et la consigne à la destination affichée. Séparer l’accord de lecture de celui d’écriture. |
| **À valider** | Afficher le changement exact. Un accord est lié à une action, une cible, une version et une courte durée. Toute nouvelle proposition invalide l’ancienne. |
| **Application en cours** | Consommer l’accord une seule fois après comparaison avec l’état actuel. Relire le résultat. Un double clic ou une reconnexion ne répète pas l’écriture. |
| **Vérifié**, **Conflit** ou **Résultat inconnu** | En cas de doute après une coupure, relire la cible avec accord avant tout nouvel essai. Si la vérification est impossible, inviter la personne à contrôler elle-même le document. |

**Arrêter** révoque immédiatement les actions restantes sur le poste. Le verrouillage de session, la perte de connexion, la fermeture de la cible, une autre application au premier plan ou un changement de compte suspendent la tâche. Il faut choisir de reprendre. Une opération déjà transmise peut se terminer malgré l’arrêt.

**Annuler la modification** restaure uniquement la valeur précédente conservée en mémoire locale pendant la tâche, après vérification que Bird est toujours l’auteur de la dernière modification de cette cible. Si l’application ne fournit pas de version exploitable ou si la vérification échoue, proposer une comparaison manuelle. Ne jamais envoyer un raccourci d’annulation global. Exclure du pilote les envois, achats, suppressions et applications où une modification entraîne une action externe immédiate.

Avant le pilote, décider de la durée de conservation des passages côté serveur et l’indiquer avant partage. Le réglage proposé exclut par défaut leur copie dans l’historique synchronisé. Les journaux techniques conservent uniquement type d’opération, identifiant opaque, durée et résultat. Tester l’absence de contenu, titres de fenêtres, chemins et secrets dans les journaux et les rapports d’incident.

## Ordre de réalisation et critères de passage

| Lot | Preuve nécessaire avant d’élargir l’accès |
|---|---|
| 1 · Lecture locale | Sur un vrai PC et un vrai Mac, choisir une fenêtre parmi deux de même nom, lire uniquement le champ autorisé et refuser le partage. Aucune donnée du passage ne quitte l’appareil après refus. |
| 2 · Modification contrôlée | Tester un champ dans une application témoin puis dans un logiciel tiers identifié par version. Vérifier application, relecture, annulation et refus après changement de cible. Publier la liste des fonctions validées par logiciel et par système. |
| 3 · Reprise et incidents | Simuler coupure avant et après écriture, fermeture du chat, double validation, changement de compte, document contenant une fausse instruction et arrêt depuis le menu système. Exiger zéro écriture hors cible et zéro répétition. |
| 4 · Parcours métier | Tester séparément la mise à jour d’une plage Excel, puis un titre PowerPoint calculé à partir de cette sélection. Obtenir un nouvel accord à chaque changement d’application. Vérifier que les autres cellules et diapositives restent identiques. |

Mesurer le temps jusqu’à l’aperçu, le taux de modifications confirmées par relecture, les conflits et les retours manuels. Les tests devront se dérouler sur les systèmes natifs avec des données fictives. Les essais du chat dans Chromium ou du code sur Railway ne suffisent pas à établir cette compatibilité.
