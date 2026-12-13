# Bird · Du message au document modifiable

Le 13 décembre 2026, sur la branche `claude/hopeful-cray-drzc5i`. Les fichiers et les conversations de cette vérification sont fictifs.

## Récupérer le travail déjà fait

| Parcours reproduit | Ce qui se passait | Résultat vérifié |
| --- | --- | --- |
| Demander un Word ou un Excel et une copie PDF | Si la copie dépassait la place disponible, le fichier modifiable pouvait aussi disparaître. | Le fichier natif passe en premier. Bird avertit l’agent si la copie manque. Le fichier d’origine doit toujours respecter les limites et les contrôles de contenu. [Rendu Word conservé](2026-12-13/agent-chat/word-conserve.png) |
| Modifier une demande pendant le retour d’une miniature | Le texte en cours et la sélection étaient remplacés. | L’éditeur garde le texte et la sélection. Si l’image d’origine manque pour la retouche, Bird le dit avant l’envoi. La miniature ne remplace jamais l’original. [Brouillon sur mobile](2026-12-13/agent-chat/brouillon.png) |
| Choisir un projet avant le premier envoi | Une mise à jour du chat pouvait détacher le projet. Un changement pendant le démarrage pouvait rediriger la demande. | La mise à jour automatique attend. Un changement pendant le démarrage préserve le brouillon. Une fois la demande lancée, le projet du message reste celui choisi à l’envoi. [Projet dans le chat](2026-12-13/agent-chat/projet.png) |

Pour le scénario Word, le test retire la copie PDF juste après l’export puis fait répondre au modèle « Le PDF est prêt ». Le test contrôle le message de l’outil, les événements diffusés, la réponse finale et le contenu du DOCX rouvert. L’utilisateur retrouve la marge de 18 % et un avertissement sur le PDF. La vérification rapide du début et de la fin du PDF à la collecte ne garantit pas la fidélité de toutes ses pages.

## Lecture et impression

- **Excel**. Le planning de 36 interventions était réduit à une seule page. La hauteur du texte mesurée dans le PDF passait à 4,69 points en français et à 5,14 en anglais. Le résultat tient maintenant sur trois pages à 11,06 points dans les deux langues. Les titres de colonnes se répètent, les 36 interventions figurent chacune une fois et les 38 formules restent dans le classeur. Les choix explicites de pagination sont conservés. [Comparaison avant et après](2026-12-13/agent-chat/impression.png)
- **PowerPoint**. Un montant de 182 740 000 € dans un groupe de quatre indicateurs faisait passer la présentation de trois à quatre diapositives et échouer le contrôle du nombre demandé. Les quatre indicateurs tiennent désormais sur deux rangées dans la même diapositive. Le texte reste modifiable. Les anciens scripts gardent leur version de mise en page. [Quatre indicateurs](2026-12-13/agent-chat/indicateurs.png) · [Trois indicateurs commentés](2026-12-13/agent-chat/commentaires.png)

## Ce que voit l’utilisateur

- **Une journée avec Bird** remplace *Les petits robots* dans [la fenêtre du chat](2026-12-13/agent-chat/pause.png) et [la page À propos](2026-12-13/agent-chat/journee.png). Le MP4 d’origine de `73d91844` est conservé sans réencodage, en 960 × 540, sans son, avec texte français. Le lecteur ne charge le film de 1 min 44 s qu’à la demande. Les anciennes adresses du film et de sa miniature redirigent vers les nouveaux fichiers.
- **Six nouveaux connecteurs** portent le [catalogue](../MCP.md#ajouts-du-13-décembre-2026) à 80 entrées. Le [chat](2026-12-13/agent-chat/livres.png) et le [Studio](2026-12-13/agent-chat/lectures.png) permettent de les chercher dans les deux langues. Demander la documentation publique de Notion ou de Zapier n’ouvre pas la connexion au compte privé.
- **Console API**. L’échelle du [graphique de consommation](2026-12-13/agent-chat/console.png) reste lisible au-dessus des points d’erreur. Le cadre de navigation au clavier reste dans la zone de tracé à 7 et 30 jours.

## Portée de la vérification

- 2 657 tests Python ciblés réussis, répartis entre documents, agent et images (2 365), connecteurs (110), web et déploiement (158), puis intégration avec la CLI (24). Les 1 443 tests JavaScript ont réussi.
- Les 46 suites de `scripts/check_chat_ux.py` ont réussi en plusieurs passages. Après reproduction du défaut dans `repo_picker`, les cinq scénarios du sélecteur ont été rejoués. Contrôles complémentaires des pages À propos, du partage, de la console API, de l’attente au démarrage et du catalogue.
- Chromium avec Playwright sur une démo locale en français et anglais, clair et sombre, sur des formats mobile et ordinateur. Les comptes, les projets et les données de consommation sont simulés.
- Fichiers natifs créés et rouverts. Rendus locaux dans LibreOffice. Qwen Code 0.29.9 exécuté avec des réponses de modèle simulées, y compris les erreurs de livraison.
- Connexions anonymes aux six serveurs publics, avec `initialize` et `tools/list`. Sur les 24 outils annoncés, 21 sont déclarés en lecture seule. Aucun appel d’outil distant pendant l’audit.
- Restent à vérifier la mise en page dans les applications Microsoft 365 sur poste réel, les retouches avec le modèle hébergé et la lecture via le CDN après déploiement. Aucun déploiement de production ni démarrage de GPU pendant ce cycle.
