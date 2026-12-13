# Bird dans Word, Excel et PowerPoint

Le complément Office.js hébergé par Bird propose deux usages dans le document ouvert. **Discussion** permet de poser une question et de préparer plusieurs modifications. **Réécrire** permet de comparer un texte avec une proposition avant de le remplacer. Le volet suit la langue d’Office en français ou en anglais.

## Installer le pilote hébergé

Essayer d’abord sur une copie. Le complément demande à Office l’autorisation `ReadWriteDocument` de lire et modifier le document ouvert. Les limites de sélection sont appliquées par le complément. Le volet charge Office.js depuis Microsoft et son interface depuis `www.askbird.io`. Une connexion Internet reste nécessaire après installation.

### Windows et Mac

1. Enregistrer ses documents et quitter Word, Excel et PowerPoint. Sur Mac, ouvrir chaque application installée au moins une fois pour initialiser son profil, puis la quitter avec **⌘Q**.
2. Ouvrir [Installer dans Microsoft 365](https://www.askbird.io/?office=install), choisir Windows ou Mac, puis **Copier la commande**. Coller la ligne dans Windows PowerShell ou dans Terminal sur Mac et appuyer sur Entrée. La commande télécharge le script sur www.askbird.io, vérifie son empreinte SHA-256 et ouvre le menu. Si la vérification échoue, rouvrir le guide et copier la commande à jour.

   Pour installer Bird manuellement, télécharger et extraire le ZIP adapté au poste, puis ouvrir le lanceur avec le compte utilisateur habituel.

   | Système | Archive | Lanceur |
   | --- | --- | --- |
   | Windows avec Windows PowerShell 5.1 | [Bird-Windows.zip](https://www.askbird.io/microsoft365/windows.zip) | Double-cliquer sur `Bird-Windows.cmd`. Garder `Bird-Windows.ps1` dans le même dossier. |
   | macOS | [Bird-Mac.zip](https://www.askbird.io/microsoft365/mac.zip) | Dans le Finder, ouvrir `Bird-Mac.command`. Le menu s’affiche dans Terminal. |

3. Taper **1** puis **Entrée** pour installer. Sur Mac, confirmer avec **O** puis **Entrée** en français ou **Y** en anglais. Le script ignore les applications sans profil accessible.
4. Rouvrir l’application, ouvrir la copie du fichier et choisir **Accueil → Ouvrir Bird**. Selon la version d’Office, chercher **Bird pour Microsoft 365** dans **Mes compléments**.

Les scripts sont **non signés**. Une règle de sécurité Windows, PowerShell ou macOS peut bloquer leur lancement. Garder les protections du poste actives. Demander l’aide de l’administrateur ou utiliser Office pour le web si le chargement manuel est autorisé. L’installation concerne uniquement le compte courant. Ne pas lancer le programme en administrateur.

Pour vérifier l’installation locale hors ligne, relancer le même programme et choisir **2**. Ce diagnostic ne teste pas la connexion à Bird. Choisir **3** pour désinstaller le pilote ou **0** pour quitter. Sur Mac, confirmer aussi la désinstallation. Relancer Office après un changement.

### Office pour le web

Télécharger le [manifeste public XML](https://www.askbird.io/microsoft365/manifest.xml). Dans un document de test, choisir **Compléments → Charger mon complément**, sélectionner le XML et vérifier les autorisations. Le chargement manuel dépend des règles de l’organisation. Consulter le [guide Microsoft pour le web](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/sideload-office-add-ins-for-testing).

### Ce que les scripts installent

La commande récupère le même script que celui du ZIP depuis `/office/mac` ou `/office/windows.ps1`. Elle utilise un fichier temporaire unique, refuse les redirections et vérifie le script avant de l’exécuter. Elle supprime ce fichier à la fermeture du menu.

Les scripts téléchargent le manifeste public si nécessaire et vérifient son empreinte SHA-256 avant de l’installer. Un fichier différent au même emplacement est laissé intact. Conserver l’archive d’origine pour désinstaller ce manifeste avant d’en installer une autre version.

- **Windows** conserve `%LOCALAPPDATA%\Bird\Microsoft365\bird-microsoft365.xml` et inscrit son chemin sous `HKCU\SOFTWARE\Microsoft\Office\16.0\Wef\Developer` avec l’identifiant du complément. Cette méthode de test suit [l’outil Microsoft office-addin-dev-settings](https://www.npmjs.com/package/office-addin-dev-settings/v/4.0.1). Elle ne crée aucun partage réseau.
- **Mac** dépose le XML dans `Data/Documents/wef/` du conteneur de chaque application disponible, selon le [guide Microsoft pour Mac](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/sideload-an-office-add-in-on-mac).

Le manifeste public porte l’identifiant `0264b839-7b44-42ac-b713-61cc3600fe69`. Le pilote est individuel. Les tests du dépôt simulent Office et le modèle. Ils ne valident ni une installation dans un tenant Microsoft 365 ni une diffusion dans le catalogue Microsoft.

## Se connecter à Bird

La discussion et les suggestions hébergées nécessitent un compte Bird connecté.

1. Choisir **Se connecter à Bird** dans le volet. Le navigateur ouvre une page Bird. Si nécessaire, se connecter avec le compte habituel.
2. Vérifier le compte, l’application et le numéro affiché dans les deux fenêtres. Choisir **Confirmer la connexion** uniquement si la demande vient de votre complément.
3. Revenir dans Office. L’association se fait automatiquement. Le brouillon reste disponible et son envoi reste manuel.

La demande expire après trois minutes. Le volet conserve en mémoire un accès de 15 minutes limité à cette application. **Oublier** le retire du volet. Aucun document n’est lu pour la connexion.

Si le navigateur ne s’ouvre pas ou que la connexion est indisponible, choisir **Avec un code** puis **Obtenir un code dans Bird**. Dans [Bird](https://www.askbird.io/?office=1), choisir **Copier** et coller le code temporaire dans le champ masqué du volet avant de renvoyer la demande. Ne jamais coller de clé API.

Le déploiement nécessite la migration additive `20261213153000_office_pairing.sql`. La base ne reçoit que l’empreinte de la demande, l’autorisation chiffrée et l’heure de confirmation. Une seule lecture de l’autorisation est possible. Les appels suivants utilisent l’en-tête `X-Bird-Office-Code`.

## Discuter avec Bird

**Discussion** s’ouvre par défaut dans Word, Excel et PowerPoint. Écrire une question ou une consigne, puis choisir **Envoyer** ou appuyer sur **Entrée**. **Maj + Entrée** ajoute une ligne. Pour poser une question générale, laisser la sélection vide dans le volet.

Le volet envoie à `POST /api/microsoft365/chat` le nom de l’application, la langue, le message et au maximum les trois derniers échanges. Chaque message utilisateur peut contenir 500 unités UTF-16 et chaque réponse 2 000, retours à la ligne compris. Certains caractères comme les emoji comptent pour deux unités. Les limites de texte ci-dessous utilisent la même mesure.

Le bouton d’historique permet de relire les messages précédents du volet ouvert. Le volet conserve la discussion en mémoire, sans archive persistante. **Nouvelle discussion** permet de repartir sans les échanges précédents.

### Joindre une sélection

Sélectionner le contenu dans Office, choisir **Joindre la sélection**, vérifier la sélection indiquée et cliquer sur **Envoyer**. La lecture initiale est locale. Le volet contrôle de nouveau la sélection avant l’envoi. Le volet ne transmet jamais le fichier complet à Bird.

| Application | Contenu joint au message |
| --- | --- |
| Excel | L’adresse de la plage, nom de feuille compris, et les valeurs affichées de 100 cellules visibles au maximum dans un seul rectangle. Limite totale de 6 000 unités. Les formules sous-jacentes ne sont pas lues. |
| Word | Un extrait de texte simple dans un paragraphe, sur une ligne de 2 000 unités maximum. |
| PowerPoint | Le texte simple d’une zone entière, sur une ligne de 2 000 unités maximum. |

Tant que la sélection reste jointe, elle peut accompagner les messages suivants. Utiliser **Retirer la sélection** avant l’envoi pour l’exclure. Après application des changements, le volet la retire automatiquement. Pour éviter de reprendre des informations déjà citées dans les réponses, commencer une nouvelle discussion.

## Réviser un texte

Dans **Réécrire**, sélectionner un texte simple sur une seule ligne de 2 000 unités maximum, puis cliquer sur **Lire la sélection**. Cette lecture reste locale. Contrôler le texte et l’emplacement indiqués dans le volet.

| Application et API | Essai sur une copie | Cas à refuser |
| --- | --- | --- |
| WordApi 1.6 | Quelques mots de même style dans un paragraphe du corps | Liste, lien, suivi des modifications actif |
| ExcelApi 1.16 | Un libellé dans une cellule ordinaire | Formule, nombre, fusion, feuille protégée |
| PowerPointApi 1.8 | Un titre ou une zone de texte entière | Sélection partielle, puces, diapositive avec lien |

**Votre version** permet une saisie manuelle, même sans compte ou si le modèle est indisponible.

**Proposer une version** demande une suggestion à l’agent Bird avec un compte connecté. Choisir une action ou **Autre consigne** pour donner une instruction de 500 unités maximum. Le volet hébergé envoie à `POST /api/microsoft365/agent` la sélection affichée, la consigne, la langue et le nom de l’application. Le volet ne transmet à Bird ni le fichier, ni son nom, ni son emplacement, ni le brouillon en cours. Le volet accepte uniquement une réponse complète de l’agent Qwen Code identifiée par `engine: "qwen-code"`. Une erreur, une annulation ou un délai dépassé laisse le brouillon intact. L’annulation interrompt l’attente dans le volet. Le traitement déjà reçu par le serveur peut se poursuivre.

**Remplacer la sélection** contrôle à nouveau le texte et sa destination avant l’écriture, puis relit le résultat dans Office. Tester aussi un déplacement de la sélection avant validation. La modification doit être refusée et la proposition conservée. Si la relecture échoue, vérifier le document dans Office avant une autre modification. Aucun retour en arrière automatique n’est effectué.

## Préparer des actions dans le document ouvert

1. Dans **Discussion**, décrire la modification et l’envoyer. **Exemples** permet de reprendre une consigne adaptée à l’application.
2. Bird peut répondre directement ou proposer de 1 à 8 actions. Le volet contrôle localement leurs destinations dans Office. Relire l’aperçu, notamment les valeurs des tableaux, les adresses de cellules et les styles. Faire défiler les grands tableaux pour examiner toutes les lignes et colonnes.
3. Choisir **Appliquer** pour vérifier à nouveau les destinations, effectuer les écritures et relire le résultat. **Annuler**, un changement d’onglet ou une modification de la consigne retire l’aperçu. Une nouvelle préparation est alors nécessaire.

| Application | Exemple de consigne | Limites du pilote |
| --- | --- | --- |
| Excel | Crée une feuille Budget avec Train à 42 euros, Hôtel à 124 euros et une somme en B4. | Feuille active ou feuille créée par le plan. Écriture dans des cellules vides, somme de valeurs numériques et formats prédéfinis. L’ajustement de largeur concerne les colonnes entières. |
| Word | Ajoute le titre « Compte rendu », puis un tableau avec les colonnes Décision, Responsable et Date. | Ajout de texte et de tableaux en fin de document. Mise en forme de la sélection en gras ou en italique. Sélectionner un paragraphe entier pour changer son style de titre. |
| PowerPoint | Ajoute une diapositive « Prochaines étapes » avec le texte « Planifier un atelier ». | PowerPointApi 1.10. Ajout en fin de présentation avec une disposition vide, insertion d’une zone de texte dans un espace libre ou alignement horizontal d’une forme simple sur la diapositive active. |

Chaque tableau tient dans 50 lignes et 12 colonnes. Après une erreur, le volet retire le plan et conserve la consigne. Une interruption pendant l’écriture peut laisser une partie des changements dans Office. Vérifier le document avant de recommencer.

La route distincte `POST /api/microsoft365/plan` reste disponible pour préparer des actions à partir de la seule consigne, avec l’application et la langue. Elle ne reçoit ni sélection ni historique.

## Développer en local

Ce parcours utilise un manifeste distinct. Il convient pour les essais de réécriture dans Office en local. L’agent, l’onglet **Discussion** et le code de connexion sont disponibles uniquement avec le manifeste hébergé.

1. Depuis la racine du dépôt, préparer Python 3.11 ou plus récent avec les dépendances du projet et le groupe `dev`.
2. Préparer un certificat TLS approuvé pour `localhost`. Sur un poste autorisé, `npx office-addin-dev-certs install` installe une autorité de développement locale. Le serveur cherche `localhost.crt` et `localhost.key` sous `~/.office-addin-dev-certs/`. Pour utiliser une autre paire, définir les chemins `BIRD_OFFICE_CERT` et `BIRD_OFFICE_KEY`. Garder la clé privée hors du dépôt.
3. Démarrer le serveur avec `.venv/bin/python -I microsoft365/serve.py`. Sous Windows, utiliser `.venv\Scripts\python.exe`. Le serveur écoute uniquement sur `127.0.0.1` au port 3000. Ouvrir [le volet local](https://localhost:3000/microsoft365/) sans avertissement TLS. Hors d’Office, le bouton de lecture reste désactivé.
4. Charger [le manifeste local](manifest.xml) dans Office. Ouvrir **Bird · Pilote privé** et laisser le serveur actif.

Le mode manuel fonctionne sans clé. Pour tester les trois actions de suggestion locales sur un texte factice, fournir `BIRD_API_KEY` uniquement au processus serveur. Son relais `/microsoft365/propose` appelle `https://www.askbird.io/api/v1/run` avec les outils désactivés. Le navigateur n’accède jamais à cette clé.

## Vérifications

Prévoir Node.js, Playwright et Chromium pour les tests navigateur. Les tests interceptent les requêtes. Aucun serveur local, clé ou compte Microsoft n’est requis. Pour activer aussi le test du véritable exécutable Qwen Code avec un modèle simulé, définir `BIRD_TEST_QWEN_CLI` avec le chemin absolu de `cli-entry.js` pour `@qwen-code/qwen-code@0.29.9`.

```sh
.venv/bin/python -I -m pytest -q tests/test_ms365*.py tests/test_office_windows_install.py tests/test_office_mac_install.py tests/test_office_command.py
node --test tests/js/ms365-*.test.mjs
node tests/e2e/ms365.spec.js
```

Après toute évolution des scripts, vérifier leur contenu puis actualiser les empreintes SHA-256 dans `birds/web/static/office-command.js` à partir des octets distribués, avec des fins de ligne LF sur Mac et CRLF sur Windows. Le test de commande compare ces octets à ceux des ZIP et vérifie le refus d’une redirection et d’un script modifié.

Certaines vérifications du script Windows nécessitent PowerShell. Tester la commande et chaque archive sur le système cible avec un compte standard. Vérifier l’installation, la présence du bouton dans les trois applications, le diagnostic hors ligne et la désinstallation. Sur des données fictives, contrôler les envois sans sélection puis avec sélection, le refus après déplacement de la sélection, son retrait après application et la disparition de l’historique à la réouverture.

Avant une diffusion collective, valider le [manifeste](https://learn.microsoft.com/en-us/office/dev/add-ins/develop/add-in-manifests) et les versions d’API sur chaque hôte cible. Vérifier les styles après réouverture, les conflits de coédition, la connexion par code, l’annulation et les erreurs réseau sur des copies de test. Faire valider les règles de traitement des données et la diffusion par l’administrateur Microsoft 365.
