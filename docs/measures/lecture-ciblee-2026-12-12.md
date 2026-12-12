# Réviser le bon fichier dans le chat

## Combien de texte l’agent doit-il relire ?

Les [deux cas reproductibles](../../tests/test_office_focus.py) comparent la lecture du fichier depuis le début à une lecture ciblée via le même outil MCP. Les nombres incluent les indications de version et de pagination. Ils mesurent les caractères de réponse, sans prédire les gains en secondes ni en jetons facturés.

| Information cherchée dans un fichier synthétique | Lecture séquentielle | Lecture ciblée | Réduction |
|---|---:|---:|---:|
| Notes de la diapositive 12 sur 12 | 5 480 caractères, 1 appel | 768 caractères, 1 appel | 86 % |
| Formule et valeur du total en D120 | 7 673 caractères, 2 appels | 606 caractères, 1 appel sur Ventes!B118:D120 | 92 % |

Une demande de plage illisible échoue sans élargir la lecture au classeur entier. La lecture ciblée renvoie une empreinte de révision et accepte jusqu’à 500 cellules. Les droits de modification restent distincts des droits de lecture.

## Coédition et versions

Dans les [scénarios de reprise](../../tests/test_office_handoff.py), l’utilisateur modifie un document, puis Qwen Code 0.29.9 reprend le contenu enregistré. Le CLI et les fichiers sont réels. Le modèle et la machine distante sont simulés. Pour Excel, l’essai fournit explicitement l’export XLSX. Les modifications de la grille encore locales ne sont pas automatiquement transmises.

Dans PowerPoint, Maj + clic ou « Sélection » sur téléphone permettent de sélectionner plusieurs objets. Six commandes les alignent. Une seule annulation rétablit l’ensemble. La vérification inclut l’enregistrement puis la réouverture du PPTX.

[Voir l’éditeur sur ordinateur](documents-2026-12-12/align-eiffel-ordinateur.png) · [Sur téléphone](documents-2026-12-12/align-eiffel-mobile.png) · [Barre de chat avec le panneau Code](documents-2026-12-12/chat-partage.png)

## Présentation sur les sapins

En production, trois erreurs de script ont précédé une demande de correction sur le premier rendu. Le plafond de quatre essais empêchait cette correction. Les journaux ne précisent pas la cause des trois erreurs. Le [correctif](../../tests/test_deckcode.py) réserve dans ce cas une seule tentative de réparation du même fichier, avec un script réellement modifié.

Deux essais distincts ont permis de vérifier le parcours.

- Un scénario programmé provoque trois erreurs puis corrige le rendu. Le Runner local et LibreOffice produisent un seul PPTX de six diapositives et six aperçus.
- Le Full a généré un PPTX de six diapositives et 59 objets en 22,8 s après une correction. Le Runner local et LibreOffice étaient réels. La réponse documentaire provenait d’un exemple fixe. La quatrième page reprenait deux puces de la deuxième et deux en-têtes en anglais. Le nouveau contrôle signale cette répétition sur le fichier conservé et le guide demande la langue du document. La qualité du prochain premier jet reste à mesurer avec le modèle.

## Complément Office

Le [dialogue du chat](https://www.askbird.io/?office=1) permet de copier ou d’inspecter la commande qui télécharge le script depuis le domaine officiel, en vérifie l’empreinte et ouvre son menu. Le ZIP reste accessible. Les essais sous Linux avec Bash, zsh et PowerShell utilisent des hôtes simulés. La signature des scripts et les politiques de vrais postes Mac et Windows restent à valider.

[Capture du dialogue](documents-2026-12-12/office-commande.png) · [Guide du complément](../../microsoft365/README.md)
