# Corrections successives dans le chat · 13 décembre 2026

## Du troisième tour au fichier téléchargé

Un projet de démonstration passe d’un bandeau noir à un filet orange, puis au bandeau orange demandé. L’aperçu changeait bien dans ce cas. L’onglet Projet, lui, conservait la liste des fichiers du premier tour. Une erreur de chargement pouvait aussi entraîner des tentatives sans intervention. Le [scénario Chromium](../../tests/e2e/code_refresh.spec.js) a reproduit la lecture manquante, puis sur mobile un identifiant de révision qui restait ancien après un enregistrement pourtant accepté.

Le panneau associe maintenant son état à la révision ouverte. Il conserve l’aperçu en cas de panne et propose « Actualiser le projet ». Une réponse tardive de l’ancienne lecture ne remplace ni la retouche ni sa révision. La confirmation d’enregistrement met à jour le repère du projet sans reconstruire la page en cours d’utilisation.

| Contrôle local | Résultat |
| --- | --- |
| Trois tours, 1 440 px en français clair et 390 px en anglais sombre | Bandeau noir, filet orange, puis bandeau orange vérifié par couleur calculée. Les sept fichiers du ZIP ont été ouverts et comparés au contenu attendu. |
| Panne 503 et reprise | Un nouvel essai explicite au clavier ou au toucher. Aucun nouvel essai en boucle. |
| Édition manuelle du titre puis arrivée d’un résultat ancien | La version 4 conserve « 2027 ». Le projet contient toujours tokens.css. Les versions précédentes et les deux liens internes sont lisibles. |
| Compte et consommation | Huit collisions CSS corrigées entre les deux panneaux. Vérification du quota, de l’historique, du changement des limites et du compte visiteur. |

Le navigateur et le téléchargement sont réels. Le serveur du chat, le service de versions retardé et les comptes de ces scénarios sont simulés. L’essai couvre des réponses reçues dans le désordre sur la même page. Il reste à tester deux navigateurs écrivant en même temps dans le même dépôt.

[Version 3](2026-12-13/controle-chat/fr-1440-light-v3.png) · [Retouche manuelle](2026-12-13/controle-chat/fr-1440-light-manual.png) · [Reprise mobile](2026-12-13/controle-chat/en-390-dark-retry.png) · [Résultat mobile](2026-12-13/controle-chat/en-390-dark-manual.png) · [Compte](2026-12-13/controle-chat/consumption-desk-fr-light-free.png) · [Consommation](2026-12-13/controle-chat/consumption-phone-en-dark-today.png)

## Excel

Le [test de reprise d’un classeur](../../tests/test_excel_history_recovery.py) rejoue deux opérations sur deux feuilles. Les nombres saisis sous forme de chaînes étaient convertis systématiquement. Dans le fichier XLSX rouvert, `06000` devenait `6000`, `1234567890123456789` devenait `1.234567890123457e+18` et une cellule au format texte recevait un nombre.

Après correction, les trois chaînes sont conservées. Les montants ordinaires saisis avec une virgule ou un point restent numériques. Les deux formules sont conservées et valent 25 dans le fichier rouvert avec ses résultats. La vérification a été réalisée localement avec la chaîne XLSX de Bird et openpyxl. Une valeur déjà arrondie sans source conservée ne peut pas être reconstituée.

## Chat et administration

Le [contrôle des appels de suivi](identite-factory-2026-12-13.md) et les [contrôles de l’agent](agent-controles-et-inference-2026-12-13.md) détaillent les autres essais.

[Changement de fournisseur en cours de saisie](2026-12-13/controle-chat/changed-fr-360-dark.png) · [Avant envoi](2026-12-13/controle-chat/ready-en-1280-light.png) · [Gestion des modèles](2026-12-13/controle-chat/factory-fr-1366.png) · [Confirmation mobile](2026-12-13/controle-chat/factory-en-360-confirm.png)
