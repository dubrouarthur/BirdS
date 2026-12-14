# BirdAgent en ligne de commande

BirdAgent exécute localement la boucle d’outils de Bird. Vous choisissez un serveur de modèle déjà accessible depuis votre poste. Aucune inscription BirdCloud ni clé Bird n’est requise. L’installation du programme ne télécharge aucun poids de modèle.

## Installer le programme

Utilisez Python 3.11 ou plus récent. Placez-vous dans le répertoire du fichier `birds-0.1.0-py3-none-any.whl`. Pour installer depuis les sources, placez-vous à la racine du dépôt et remplacez le chemin du fichier `.whl` par `.` dans la commande d’installation.

### Linux et macOS

```sh
python3 -m venv .venv-bird
. .venv-bird/bin/activate
python -m pip install ./birds-0.1.0-py3-none-any.whl
bird-agent --help
```

### Windows PowerShell

```powershell
py -3 -m venv .venv-bird
.\.venv-bird\Scripts\python.exe -m pip install .\birds-0.1.0-py3-none-any.whl
.\.venv-bird\Scripts\bird-agent.exe --help
```

Sous Windows, utilisez `.\.venv-bird\Scripts\bird-agent.exe` à la place de `bird-agent` dans les exemples suivants si l’environnement est inactif.

Le paquet nécessite des bibliothèques Python. Pour un réseau fermé, préparez un répertoire de dépendances sur une machine connectée de même système, architecture et version de Python. Exécutez `python -m pip download --only-binary=:all: --dest paquets ./birds-0.1.0-py3-none-any.whl`. Transférez le répertoire validé, puis installez avec `python -m pip install --no-index --find-links=paquets birds==0.1.0`.

## Choisir un moteur et un modèle

| Moteur déjà démarré | Adresse par défaut | Modèles disponibles |
| --- | --- | --- |
| Ollama | `http://127.0.0.1:11434/v1` | `bird-agent models --provider ollama` |
| vLLM | `http://127.0.0.1:8000/v1` | `bird-agent models --provider vllm` |
| Serveur compatible OpenAI | Adresse requise | `bird-agent models --provider openai --base-url https://ia.example.org/v1` |
| Hugging Face Inference Providers | `https://router.huggingface.co/v1` | `bird-agent models --provider hf` |

Le moteur par défaut est vLLM. Les quatre profils utilisent l’API compatible OpenAI et demandent `/v1/chat/completions`. La découverte utilise `GET /v1/models`. Pour vLLM, Ollama et OpenAI, l’option `--base-url` est prioritaire et BirdAgent peut sélectionner le modèle si le catalogue contient un seul identifiant. Avec ces trois profils, `run` et `chat` acceptent aussi `--model` lorsque le catalogue est désactivé. Hugging Face utilise une adresse fixe et exige le choix du modèle et du fournisseur.

Pour limiter les quatre commandes au poste, ajoutez `--local-only`. BirdAgent accepte alors uniquement `127.0.0.1`, `::1` et `localhost`. Il vérifie l’adresse avant la première connexion, même si vous avez fourni une URL HTTPS. Cette restriction s’applique à la liaison entre BirdAgent et le serveur. Elle ne contrôle pas les connexions du serveur lui-même.

Un serveur Ollama sur votre poste peut aussi desservir des [modèles distants](https://docs.ollama.com/cloud/models). Sur la boucle locale, BirdAgent refuse les identifiants marqués `:cloud` ou `-cloud`, y compris quand il n’y a qu’un modèle. Pour couvrir aussi les alias personnalisés, [désactivez les fonctions cloud côté Ollama](https://docs.ollama.com/faq#how-do-i-disable-ollama-cloud-features) avec `OLLAMA_NO_CLOUD=1` dans l’environnement du serveur, puis redémarrez-le.

Remplacez `mon-modele` par un identifiant affiché par la commande `models`. Commencez par un diagnostic de lecture seule. La commande indique l’origine du serveur, son caractère local ou distant et la présence éventuelle d’une clé, sans afficher la clé ni le chemin d’API.

```sh
bird-agent doctor --provider ollama --local-only --model mon-modele
bird-agent doctor --provider vllm --local-only --model mon-modele
```

Sur un serveur de la machine, ajoutez `--check-tools` pour faire **une génération de test**. BirdAgent demande au modèle de renvoyer un appel structuré sur une valeur fictive, puis vérifie son nom et ses arguments. L’outil de diagnostic n’est jamais exécuté.

```sh
bird-agent doctor --provider ollama --model mon-modele --check-tools
```

Si le test échoue, vérifiez que le moteur et le modèle gèrent les appels de fonctions. Pour vLLM, le modèle et la version du serveur déterminent le parseur à sélectionner. En attendant, utilisez le mode texte. Une sonde réussie ne garantit pas la fiabilité des missions complexes.

```sh
bird-agent run --provider vllm --model mon-modele --text-only "Résume en une phrase la différence entre un devis et une facture."
```

## Relire du code avec Hugging Face

Sélectionnez une route exacte dans le [catalogue public](https://router.huggingface.co/v1/models). Ces deux commandes effectuent uniquement une lecture publique, sans jeton ni génération. Le diagnostic indique le contexte et la prise en charge annoncée des outils. Il ne valide ni le crédit du compte ni la qualité du modèle.

```sh
bird-agent models --provider hf
bird-agent doctor --provider hf --model Qwen/Qwen3-Coder-480B-A35B-Instruct:deepinfra
```

Depuis la racine du dépôt, vérifiez les données qui pourront être partagées. Cette simulation fonctionne hors ligne, même sans `HF_TOKEN`.

```sh
bird-agent run --dry-run --provider hf --model Qwen/Qwen3-Coder-480B-A35B-Instruct:deepinfra --tools read --file birds/agent_cli.py
```

Pour exécuter la demande, faites renseigner la variable `HF_TOKEN` par votre gestionnaire de secrets avec la permission [Make calls to Inference Providers](https://huggingface.co/docs/inference-providers/en/index). **Une génération peut être facturée** selon le [tarif du fournisseur](https://huggingface.co/docs/inference-providers/pricing). Le routeur et le fournisseur reçoivent la demande et les extraits lus. Une relecture peut nécessiter plusieurs générations. Pour éviter d’envoyer du code confidentiel, utilisez le mode local et des poids installés sur votre machine.

```sh
bird-agent chat --provider hf --model Qwen/Qwen3-Coder-480B-A35B-Instruct:deepinfra --tools read --file birds/agent_cli.py
```

Dans le chat, demandez par exemple « Lis agent_cli.py et propose un diff unifié qui améliore les erreurs réseau. » Puis « Ajoute un test de non-régression au diff et explique ses limites. » Le terminal affiche les propositions. La commande ne modifie pas le dépôt et ne lance aucun test.

- Le profil `hf` démarre en texte seul. `--tools read` permet au modèle de consulter les copies des fichiers joints. `--tools office` autorise aussi les brouillons et les créations ou révisions Office, avec le même contrôle des fichiers que les autres profils.
- Le choix `organisation/dépôt:fournisseur` est obligatoire pour `run` et `chat`. BirdAgent vérifie la disponibilité déclarée au début de la session et refuse les politiques automatiques telles que `:fastest`. Si le catalogue ne confirme pas les outils demandés, la commande s’arrête avant l’inférence. Le nom renvoyé doit correspondre au dépôt sélectionné, avec ou sans le suffixe du fournisseur. Une réponse sans identifiant ou avec un autre modèle est rejetée. Les alias propres à certains fournisseurs peuvent donc être incompatibles.
- Seule la lecture du catalogue public accepte le proxy système. Les requêtes d’inférence nécessitent une connexion HTTPS directe. `--base-url` et les clés alternatives sont refusées avec `hf`. Le profil ignore `HF_ENDPOINT` et `BIRD_AGENT_KEY`. Une panne du catalogue bloque le lancement. `--local-only` interdit ce profil.

## Migrer un serveur protégé par une clé

Les serveurs locaux sans authentification restent utilisables tels quels. Si votre script définissait seulement `BIRD_AGENT_KEY`, BirdAgent avertit désormais que cette clé est ignorée. Choisissez une des deux méthodes suivantes et demandez à votre gestionnaire de secrets de renseigner la valeur de la clé dans l’environnement du processus.

**Pour une seule commande**, ajoutez `--key-env BIRD_AGENT_KEY`. Vous pouvez aussi choisir une variable différente par fournisseur. Passez uniquement son nom à la commande. Vérifiez l’adresse, car ce choix autorise l’envoi de la clé au serveur désigné, y compris pour la découverte des modèles.

```sh
bird-agent doctor --provider openai --base-url https://ia.example.org/v1 --key-env BIRD_AGENT_KEY
```

**Pour plusieurs commandes**, associez `BIRD_AGENT_KEY` à l’URL complète de son API dans `BIRD_AGENT_KEY_URL`. La liaison comprend le protocole, l’hôte, le port et le chemin, avec ou sans le suffixe `/v1`. Une autre adresse ne reçoit pas cette clé. La variable d’URL limite l’usage de la clé sans modifier le serveur choisi.

```sh
export BIRD_AGENT_KEY_URL="https://ia.example.org/v1"
bird-agent models --provider openai --base-url "$BIRD_AGENT_KEY_URL"
```

Dans PowerShell, utilisez `$env:BIRD_AGENT_KEY_URL = "https://ia.example.org/v1"` puis `--base-url $env:BIRD_AGENT_KEY_URL`. Une variable choisie explicitement accepte aussi sa propre liaison, par exemple `EQUIPE_KEY_URL` pour `--key-env EQUIPE_KEY`. Si cette liaison désigne un autre serveur, la commande s’arrête avant tout échange.

## Vérifier les fichiers avant l’envoi

Ajoutez `--dry-run` à `run` ou `chat`. Vous pouvez omettre la question. Vérifiez le serveur, le modèle, le nom de chaque pièce jointe, son chemin réel, sa taille en octets et le dossier de sortie. Si un lien symbolique pointe vers un autre fichier, son nom et sa cible sont tous les deux visibles dans le terminal.

```sh
bird-agent run --dry-run --provider ollama --local-only --model mon-modele --file ventes.csv --file objectifs.xlsx
```

Cette commande consulte les métadonnées des fichiers. Elle ne lit ni le contenu, ni l’entrée standard, ni la clé d’API. Elle ne contacte aucun serveur de modèle et ne crée aucun fichier. L’adresse affichée se limite au protocole, à l’hôte et au port. Sans `--model`, la découverte du modèle attend l’exécution réelle.

Pour lancer la demande, retirez `--dry-run` et ajoutez votre question. Le serveur pourra recevoir les noms des pièces jointes et leur contenu extrait. BirdAgent ne recherche ni ne masque les informations sensibles dans vos documents. Évitez de partager le relevé du terminal si les chemins sont confidentiels.

Chaque exécution vérifie les fichiers à nouveau. L’aperçu ne fige aucune version. Pendant une exécution réelle, BirdAgent interrompt la préparation s’il détecte un changement d’identité, de taille ou de date de modification entre le contrôle initial et la copie. Si cela arrive, vérifiez la version du fichier avant de relancer.

## Travailler avec un petit modèle

```sh
bird-agent run --provider ollama --model mon-modele --file ventes.csv "Lis les ventes et crée un classeur Excel avec le total par mois."
bird-agent chat --provider vllm --model mon-modele --context 8192 --max-tokens 1024
```

- `run` traite une demande. Utilisez `-` comme message pour lire l’entrée standard et garder le contenu sensible hors de l’historique du terminal.
- `chat` conserve les tours en mémoire. L’historique transmis au modèle est réduit pour laisser de la place à la réponse. Une ligne vide termine la session.
- `--context` indique la fenêtre réellement servie. Sans ce paramètre, la découverte utilise `max_model_len` si le serveur le renseigne. `--max-tokens` limite la réponse de chaque génération. Une demande peut nécessiter plusieurs appels.
- `--file` peut être répété. Chaque fichier porte un nom distinct et mesure au maximum 10 Mo. Les outils peuvent lire les copies jointes et les fichiers produits dans le dossier temporaire de la session. Le mode `--text-only` désactive ces outils.
- Les documents Word, Excel et PowerPoint produits sont copiés vers `bird_out`, ou le répertoire choisi avec `--output-dir`. Un nom existant reçoit un suffixe pour préserver le fichier précédent. Les brouillons de courriel s’affichent dans le terminal, sans envoi.
- Le code de sortie de `run` vaut 0 à la fin du tour sans échec signalé, 1 si le service échoue, si le tour est interrompu ou si une opération Office reste en échec, 2 si les arguments sont invalides et 130 si vous interrompez la commande au clavier. À la fermeture de `chat`, le code reflète le dernier tour.

## Modifier un document en plusieurs étapes

Joignez le fichier d’origine et utilisez la même session pour les corrections successives.

```sh
bird-agent chat --provider ollama --model mon-modele --file rapport.docx --context 16384
```

Par exemple, dans un document dont le titre est « Budget de mai », demandez d’abord « Remplace Budget par Frais dans rapport.docx ». Après avoir vérifié `bird_out/rapport-v2.docx`, demandez « Dans le même document, remplace mai par juin ». La nouvelle version `rapport-v3.docx` doit avoir pour titre « Frais de juin ». Le fichier d’origine reste intact. Si vous avez fermé la session, joignez la version souhaitée avec `--file bird_out/rapport-v3.docx` pour poursuivre.

Si `rapport-v2.docx` existe déjà dans le dossier de sortie, BirdAgent conserve ce fichier et peut enregistrer votre édition sous `rapport-v2-1.docx`. Fiez-vous au chemin imprimé par la commande. Pendant la session, si vous citez ce nouveau nom, BirdAgent indique au modèle sa correspondance avec le fichier de travail, sans ajouter le chemin du dossier de sortie. Les modifications que vous effectuez vous-même sur la copie exportée ne sont pas reprises automatiquement. Pour les intégrer, joignez cette copie dans une nouvelle session.

Le moteur d’édition Office de Bird applique les opérations prises en charge au fichier DOCX, XLSX ou PPTX existant, puis le rouvre pour comparer les versions. Vous pouvez par exemple insérer une formule dans une cellule précise ou corriger un titre PowerPoint en conservant les notes. Vérifiez le résultat dans votre suite bureautique avant diffusion. Le contrôle de structure ne permet pas de confirmer la mise en page à l’écran ou le recalcul des formules.

Si la connexion au modèle se coupe ou si vous appuyez sur Ctrl+C pendant la rédaction de la réponse, BirdAgent tente d’exporter les fichiers déjà confirmés par les outils. Les chemins affichés indiquent les copies enregistrées. Une version peut ne contenir qu’une partie des modifications demandées. Vérifiez-la avant de la joindre à une nouvelle session. Un arrêt brutal du processus ou un disque plein peut empêcher la récupération.

## Confidentialité et limites

Seul le serveur sélectionné reçoit les requêtes d’inférence, notamment les extraits lus dans les pièces jointes. Choisissez un serveur de confiance et vérifiez sa politique de conservation et de routage. Pour conserver le traitement sur une seule machine, sélectionnez des poids locaux et assurez-vous que le moteur lui-même fonctionne hors ligne. Pour un serveur interne distant, HTTPS est requis. N’insérez aucune clé dans l’URL ni dans les arguments de la commande.

Le client refuse les redirections, les changements automatiques de modèle et les réponses qui déclarent un identifiant différent. Il n’active ni recherche Web, ni exécution de code, ni connecteurs, ni basculement vers BirdCloud. Le profil compact utilise les outils de lecture, de rédaction de brouillons, de création et de modification Office du moteur Bird. Il ne contient pas l’interface Web complète.

La validation de cette version couvre l’installation du paquet en environnement isolé sur Linux avec Python 3.12. Les essais simulent les réponses des modèles et du routeur HF. La création, la modification et la relecture des fichiers DOCX, XLSX et PPTX sont réelles. Un diagnostic en lecture seule a également vérifié le catalogue public HF. Restent à qualifier l’inférence réelle chez chaque fournisseur, Windows, macOS, les moteurs vLLM et Ollama en charge et les modèles effectivement retenus par l’entreprise.

## Références de conception

La comparaison avec le [client Qwen Code 0.29.9](https://www.npmjs.com/package/@qwen-code/qwen-code/v/0.29.9) porte sur deux contrôles. La [découverte des modèles](https://github.com/QwenLM/qwen-code/blob/v0.29.9/packages/cli/src/ui/hooks/useProviderUpdates.ts#L201-L208) lit la variable désignée par le fournisseur. Son [routage isolé](https://github.com/QwenLM/qwen-code/blob/v0.29.9/packages/core/src/models/content-generator-config.ts#L401-L460) compare les destinations avant de réutiliser les identifiants du modèle principal. BirdAgent applique cette idée au choix d’un serveur par commande, sans installer Qwen Code.
