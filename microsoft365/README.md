# Bird dans Word, Excel et PowerPoint

Le volet Office.js s’ouvre sur **Réécrire**. L’onglet **Agir dans Excel**, **Agir dans Word** ou **Agir dans PowerPoint** permet de préparer plusieurs modifications ensemble. L’agent propose, puis vous vérifiez l’aperçu et décidez d’appliquer ou d’annuler. Le volet s’adapte à la langue d’Office en français ou en anglais.

## Installer le pilote hébergé

1. Télécharger le [manifeste Bird pour Microsoft 365](https://www.askbird.io/microsoft365/manifest.xml) depuis Bird.
2. Ouvrir un document de test. Sur Office pour le web, choisir **Compléments** puis **Charger mon complément** et sélectionner le fichier XML. La disponibilité du chargement manuel dépend des règles de l’organisation. Microsoft documente le chargement sur [le web](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/sideload-office-add-ins-for-testing), [Windows](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/create-a-network-shared-folder-catalog-for-task-pane-and-content-add-ins) et [Mac](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/sideload-an-office-add-in-on-mac).
3. Vérifier l’autorisation `ReadWriteDocument` avant d’accepter. Elle porte sur le document ouvert. Les limites de sélection sont appliquées par le complément.
4. Ouvrir **Bird pour Microsoft 365**. Choisir **Lire la sélection** pour examiner le texte sur l’appareil. Le volet charge Office.js depuis Microsoft. Cette étape ne demande aucune proposition à Bird.

Le pilote peut être chargé individuellement. Les tests du dépôt simulent Office et le modèle. Ils ne valident ni une installation dans un tenant Microsoft 365 ni une diffusion dans le catalogue Microsoft.

## Réviser un texte

Sélectionner un texte simple sur une seule ligne de 2 000 caractères maximum. Contrôler le texte et l’emplacement indiqués dans le volet.

| Application et API | Essai sur une copie | Cas à refuser |
| --- | --- | --- |
| WordApi 1.6 | Quelques mots de même style dans un paragraphe du corps | Liste, lien, suivi des modifications actif |
| ExcelApi 1.16 | Un libellé dans une cellule ordinaire | Formule, nombre, fusion, feuille protégée |
| PowerPointApi 1.8 | Un titre ou une zone de texte entière | Sélection partielle, puces, diapositive avec lien |

**Votre version** permet une saisie manuelle, même sans compte ou si le modèle est indisponible.

**Proposer une version** demande une suggestion à l’agent Bird avec un compte connecté. Choisir une action ou **Autre consigne** pour donner une instruction de 500 caractères maximum. Le volet hébergé envoie à `POST /api/microsoft365/agent` la sélection affichée, la consigne, la langue et le nom de l’application. Le fichier, son nom, son emplacement et le brouillon en cours restent sur l’appareil. Le volet accepte uniquement une réponse complète de l’agent Qwen Code identifiée par `engine: "qwen-code"`. Une erreur, une annulation ou un délai dépassé laisse le brouillon intact. L’annulation interrompt l’attente dans le volet. Le traitement déjà reçu par le serveur peut se poursuivre.

Si Office ne partage pas la session du navigateur, suivre **Obtenir un code dans Bird**. Dans [Bird](https://www.askbird.io/?office=1), se connecter puis choisir **Copier un code de connexion**. Coller ce code temporaire dans le champ masqué du volet et redemander la proposition. Le code est réservé à cet usage pendant 15 minutes. Il est transmis dans l’en-tête `X-Bird-Office-Code` et reste en mémoire dans le volet. **Oublier** le retire du volet. Le volet le retire aussi à la fermeture ou après un refus d’authentification. Ne jamais coller de clé API.

**Remplacer la sélection** contrôle à nouveau le texte et sa destination avant l’écriture, puis relit le résultat dans Office. Tester aussi un déplacement de la sélection avant validation. La modification doit être refusée et la proposition conservée. Si la relecture échoue, vérifier le document dans Office avant une autre modification. Aucun retour en arrière automatique n’est effectué.

## Préparer des actions dans le document ouvert

1. Dans le volet hébergé, ouvrir **Agir** et décrire la modification en une ligne de 500 caractères maximum. **Voir des exemples** propose deux consignes adaptées à l’application. Choisir un exemple le copie dans le champ sans démarrer le traitement.
2. Cliquer sur **Préparer les actions**. Le compte Bird et le code temporaire fonctionnent comme pour une réécriture. La route `POST /api/microsoft365/plan` reçoit uniquement l’application, la langue et la consigne. Aucune sélection, valeur de cellule ni pièce jointe n’est envoyée par le volet. Inclure dans la consigne les informations nécessaires au résultat.
3. Le volet contrôle localement les destinations dans Office. Relire l’aperçu des 1 à 8 actions, notamment les valeurs des tableaux, les adresses de cellules et les styles. Faire défiler les grands tableaux pour examiner toutes les lignes et colonnes.
4. Cliquer sur **Appliquer** pour vérifier à nouveau les destinations, effectuer les écritures et relire le résultat. **Annuler**, un changement d’onglet ou une modification de la consigne retire l’aperçu. Une nouvelle préparation est alors nécessaire.

| Application | Exemple de consigne | Limites du pilote |
| --- | --- | --- |
| Excel | Crée une feuille Budget avec Train à 42 euros, Hôtel à 124 euros et une somme en B4. | Feuille active ou feuille créée par le plan. Écriture dans des cellules vides, somme de valeurs numériques et formats prédéfinis. L’ajustement de largeur concerne les colonnes entières. |
| Word | Ajoute le titre « Compte rendu », puis un tableau avec les colonnes Décision, Responsable et Date. | Ajout de texte et de tableaux en fin de document. Mise en forme de la sélection en gras ou en italique. Sélectionner un paragraphe entier pour changer son style de titre. |
| PowerPoint | Ajoute une diapositive « Prochaines étapes » avec le texte « Planifier un atelier ». | PowerPointApi 1.10. Ajout en fin de présentation avec une disposition vide, insertion d’une zone de texte dans un espace libre ou alignement horizontal d’une forme simple sur la diapositive active. |

Chaque tableau tient dans 50 lignes et 12 colonnes. Après une erreur, le volet retire le plan et conserve la consigne. Une interruption pendant l’écriture peut laisser une partie des changements dans Office. Vérifier le document avant de recommencer.

## Développer en local

Ce parcours utilise un manifeste distinct. Il convient pour les essais de réécriture dans Office en local. L’agent, l’onglet **Agir** et le code de connexion sont disponibles uniquement avec le manifeste hébergé.

1. Depuis la racine du dépôt, préparer Python 3.11 ou plus récent avec les dépendances du projet et le groupe `dev`.
2. Préparer un certificat TLS approuvé pour `localhost`. Sur un poste autorisé, `npx office-addin-dev-certs install` installe une autorité de développement locale. Le serveur cherche `localhost.crt` et `localhost.key` sous `~/.office-addin-dev-certs/`. Pour utiliser une autre paire, définir les chemins `BIRD_OFFICE_CERT` et `BIRD_OFFICE_KEY`. Garder la clé privée hors du dépôt.
3. Démarrer le serveur avec `.venv/bin/python -I microsoft365/serve.py`. Sous Windows, utiliser `.venv\Scripts\python.exe`. Le serveur écoute uniquement sur `127.0.0.1` au port 3000. Ouvrir [le volet local](https://localhost:3000/microsoft365/) sans avertissement TLS. Hors d’Office, le bouton de lecture reste désactivé.
4. Charger [le manifeste local](manifest.xml) dans Office. Ouvrir **Bird · Pilote privé** et laisser le serveur actif.

Le mode manuel fonctionne sans clé. Pour tester les trois actions de suggestion locales sur un texte factice, fournir `BIRD_API_KEY` uniquement au processus serveur. Son relais `/microsoft365/propose` appelle `https://www.askbird.io/api/v1/run` avec les outils désactivés. Le navigateur n’accède jamais à cette clé.

## Vérifications

Prévoir Node.js, Playwright et Chromium pour les tests navigateur. Les tests interceptent les requêtes. Aucun serveur local, clé ou compte Microsoft n’est requis. Pour activer aussi le test du véritable exécutable Qwen Code avec un modèle simulé, définir `BIRD_TEST_QWEN_CLI` avec le chemin absolu de `cli-entry.js` pour `@qwen-code/qwen-code@0.29.9`.

```sh
.venv/bin/python -I -m pytest -q tests/test_ms365*.py
node --test tests/js/ms365-*.test.mjs
node tests/e2e/ms365.spec.js
```

Avant une diffusion collective, valider le [manifeste](https://learn.microsoft.com/en-us/office/dev/add-ins/develop/add-in-manifests) et les versions d’API sur chaque hôte cible. Vérifier les styles après réouverture, les conflits de coédition, la connexion par code, l’annulation et les erreurs réseau sur des copies de test. Faire valider les règles de traitement des données et la diffusion par l’administrateur Microsoft 365.
