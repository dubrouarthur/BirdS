# Un seul éditeur Office dans Bird

**Décision proposée le 12 décembre 2026.** Tester d’abord ONLYOFFICE Docs Developer auto-hébergé, sur des fichiers fictifs et dans le panneau actuel. Comparer les mêmes fichiers avec Collabora Online avant tout engagement. Conserver l’éditeur Bird en production pendant l’essai. Aucune suite externe n’a été installée ni évaluée ici. Seul Microsoft fournit les applications Microsoft 365. Les deux autres suites éditent leurs formats avec leur propre moteur.

## Ce que Bird sait déjà faire

- [Word et PowerPoint](../../birds/web/native_office.py) modifient le véritable DOCX ou PPTX, avec contrôle d’empreinte et retour d’une nouvelle version. La vue de travail reste simplifiée. Les pages Word dépendent notamment des polices et des sauts automatiques. Une vignette de diapositive ne remplace pas son masque, ses objets et ses animations.
- [Le tableur](../../birds/web/workbook_api.py) rejoue un journal de modifications sur le classeur. Avant d’ouvrir une autre suite, exporter l’état courant une fois. Une sauvegarde de la suite devient la nouvelle base, sans réappliquer le journal antérieur.
- Les essais Chromium avec réponse du chat simulée vérifient la reprise des octets modifiés. Le [cas Word](../../tests/e2e/documents_docx.spec.js) conserve le gras, le lien, le tableau et l’image après relecture. Ces preuves concernent l’éditeur Bird.

## Choix de moteur

| Option | Intégration et conditions |
|---|---|
| **ONLYOFFICE Docs Developer** | [Offre pour intégrateurs](https://www.onlyoffice.com/for-developers) commerciale. L’API accepte les familles `word`, `slide` et `cell`. Utiliser [`desktop` ou `mobile`](https://api.onlyoffice.com/docs/docs-api/usage-api/config) en édition. Le mode `embedded` sert uniquement à consulter. [Community](https://helpcenter.onlyoffice.com/docs/installation/community/faq) relève de l’AGPL v3, avec obligations concernant les œuvres dérivées et la marque, et sans édition Web mobile selon l’éditeur. Valider par écrit les droits SaaS, le mobile, les connexions simultanées et le coût pour 30 sessions. |
| **Collabora Online** | Via [WOPI](https://www.collaboraoffice.com/blog/wopi-is-open-your-office-stack-should-be-too/), Bird hébergerait les fichiers et gérerait métadonnées, lecture, écriture et verrous. Le [dépôt indique MPL 2.0](https://github.com/CollaboraOnline/online/blob/main/COPYING). L’éditeur [déconseille CODE en production](https://www.collaboraoffice.com/code/). Confirmer les [conditions d’intégration et de support](https://www.collaboraoffice.com/subscriptions/) pour les clients de Bird. |
| **Microsoft 365 pour le web** | [Admission CSPP](https://learn.microsoft.com/en-us/microsoft-365/cloud-storage-partner-program/online/overview) réservée aux fournisseurs de stockage cloud éligibles. Exige les trois applications, une licence Microsoft 365 pour éditer et la [validation de l’intégration](https://learn.microsoft.com/en-us/microsoft-365/cloud-storage-partner-program/online/apply-for-cspp-program). L’éligibilité de Bird reste à établir. Pour les utilisateurs déjà dans Office, étudier en parallèle le [complément Office.js](README.md) qui place Bird dans l’application. |

## Du clic à la reprise par l’agent

1. **Ouvrir.** Une seule action « Modifier dans Bird » depuis une pièce jointe ou un livrable. Réutiliser [`canvas.host`](../../birds/web/static/doc-review.js), le panneau redimensionnable et le plein écran mobile. Un seul moteur actif par fichier. Garder la consigne du chat pendant les changements de vue.
2. **Isoler.** Héberger l’éditeur sur une origine dédiée, seule exception ajoutée à [`frame-src`](../../birds/web/server.py). Vérifier l’origine et la fenêtre des messages. Prévoir un service persistant avec WebSocket, séparé des machines éphémères de l’Atelier. [Signer les échanges](https://api.onlyoffice.com/docs/docs-api/get-started/how-it-works/security) côté serveur et n’accepter les fichiers de retour que depuis ce service.
3. **Enregistrer avant de transmettre.** Un seul rédacteur par fichier durant le pilote. Lier compte, conversation, fichier, révision et SHA-256. Au clic sur « Envoyer », suspendre la saisie. Si le document a changé, demander [`forcesave`](https://api.onlyoffice.com/docs/docs-api/get-started/how-it-works/saving-file) et attendre le [retour signé](https://api.onlyoffice.com/docs/docs-api/usage-api/callback-handler) correspondant. Le statut 6 fournit une copie intermédiaire. Clore l’édition avant toute écriture de l’agent, vérifier la sauvegarde finale (2) ou la clôture sans modification (4). Ignorer les doublons. Sur erreur (3 ou 7) ou délai dépassé, conserver le brouillon et bloquer l’envoi.
4. **Réviser.** [Qwen Code et les outils Office](../../birds/harness/officetools.py) relisent la structure du fichier enregistré. Transmettre uniquement la V2 par défaut. Après modification, vérifier la révision de départ, relire la V3 et ses différences, puis rouvrir dans le même panneau avec une [nouvelle clé](https://api.onlyoffice.com/docs/docs-api/get-started/how-it-works/co-editing). Restaurer page, feuille et sélection si toujours identifiables. Un conflit laisse les deux versions consultables.

## Conditions avant toute mise en ligne

Le [stockage actuel](../../birds/web/static/keep.js) et la [notice de confidentialité](../../site/confidentialite.html#d-sync) privilégient l’appareil. Une suite en ligne introduit des copies serveur lisibles pendant l’édition. Avant un pilote client, préciser l’hébergement, les destinataires, l’expiration et la purge des caches et sauvegardes. Exclure les modes local, sécurisé et temporaire de l’essai. Vérifier les droits à chaque lecture et écriture. Borner les transferts, valider le paquet Office, bloquer macros et contenus externes. Pour les gros fichiers, employer des références privées à durée limitée, sans relever globalement les plafonds du chat.

| Parcours à réussir | Preuve recherchée |
|---|---|
| Word | Modifier une phrase, puis la faire réviser. Comparer dans Word pagination, styles, commentaires, suivi des modifications, liens, images et tableaux. |
| PowerPoint | Déplacer une photo et faire modifier un titre par Bird. Comparer dans PowerPoint les masques, polices, graphiques, notes et animations. |
| Excel | Modifier un prix et demander une nouvelle formule. Recalculer dans Excel et comparer résultats, références interfeuilles, formats, filtres et graphiques. |
| Reprise et charge | Tester ordinateur et téléphone, deux onglets, fermeture du chat, perte de réseau, retour en double ou tardif, expiration et changement de compte. Mesurer ouverture et sauvegarde aux 50e et 95e centiles avec 1, 10 puis 30 sessions. |

Refuser la généralisation en cas de perte silencieuse, d’écriture sur une ancienne version ou d’accès entre comptes. Prévoir un retour au moteur précédent pour les nouvelles sessions, en laissant les éditions en cours se terminer et se télécharger.
