# Harnais agent de Bird

Code : `birds/harness/` · tests : `tests/test_harness.py` · ligne de commande : `scripts/chat.py`.

## 1. Ce que fait le harnais

Bird est un petit modèle (4 Md de paramètres). Le harnais est donc petit lui aussi : invite système courte (celle de `docs/PERSONA.md`, dans la langue de l'utilisateur), huit outils entraînés, plus trois outils de fiches (lieux, entreprise, devises) proposés seulement quand la demande les appelle, boucle bornée. **Toutes les règles de sécurité sont appliquées par le code, jamais confiées au modèle.**

Déroulé d'une requête :

1. Le harnais construit la conversation et la met en forme avec le gabarit de conversation du modèle (`birds.render.prompt`). La réflexion (`thinking`) est désactivée par défaut, par sobriété.
2. Le modèle génère. Le harnais lit sa sortie (`birds.parse.parse_output`) : soit une réponse, soit des appels d'outils.
3. Chaque appel est validé, filtré par les garde-fous, exécuté, puis son résultat est rendu au modèle comme **donnée** (message `tool`).
4. On recommence jusqu'à une réponse sans appel d'outil, ou jusqu'à une limite.

Le résultat est un objet `Run` : réponse finale, étapes (outil, arguments, résumé du résultat, durée, erreur, signalements, décision), sources (URL réellement lues), brouillons de mail, fichiers créés, consommation par génération, bilan de ressources, raison d'arrêt.

Limites par défaut (`birds/harness/config.py`) :

| Limite                                             | Valeur                                  |
| -------------------------------------------------- | --------------------------------------- |
| Générations par requête                            | 6                                       |
| Appels d'outils par génération                     | 3                                       |
| Taille d'un résultat d'outil                       | 6 000 caractères, puis `[truncated]`    |
| Total des résultats d'outils dans le contexte      | 24 000 caractères                       |
| Tokens par génération                              | 1 024                                   |
| Durée totale                                       | 180 s (vérifiée entre deux générations) |
| Actions à effet (mail, fichiers, code) par requête | 5                                       |

Raisons d'arrêt : `answer`, `max_steps`, `loop` (même appel répété à l'identique), `invalid_tool_calls` (deux générations de suite avec des appels invalides : une seule relance est accordée), `malformed_output`, `empty_output`, `timeout`. Hors `answer`, l'utilisateur reçoit un message franc disant que Bird n'a pas abouti.

## 2. Les outils

Les schémas sont ceux de `birds/tools.py`, sur lesquels le modèle est entraîné. Ils ne sont pas modifiés : `BIRD_TOOLS` reste octet pour octet le jeu entraîné (données d'entraînement, banc d'essai, tests de cache). `make_chart`, non entraîné, est dans une liste à part (`EXTRA_TOOLS`, `PRODUCT_TOOLS = BIRD_TOOLS + EXTRA_TOOLS`) et vient toujours en dernier dans le bloc d'outils.

| Outil                                        | Ce qu'il fait réellement                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| -------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `web_search`                                 | Interroge la chaîne configurée dans un budget de 9 s : SearXNG (une ou plusieurs instances, `searxng_url`, `searxng_urls`, requêtes « hedged » et fusion RRF), Brave Search (`brave_api_key`), Tavily (`tavily_api_key`) ou le relais (Bird local), puis **Wikipédia** (sans clé, fr/en selon la conversation). Une réponse faible est fusionnée avec le moteur suivant ; disjoncteurs par moteur ; trace de chaque étape. Arguments : `query`, `max_results`, `recency` (day/week/month/year, décidé par le modèle), `alt_query` (bonus : niveaux gratuits seulement, jamais de disjoncteur, 1 s de grâce après la réponse principale). Chaque niveau a sa part du budget (pool SearXNG 65 %, relais ≤ ce que le client attend) ; un délai coupé par le budget n'ouvre pas de disjoncteur. Rend la date du jour puis une liste numérotée : titre (date), URL, extrait. Voir docs/SEARCH.md. |
| `read_page`                                  | Télécharge une page (httpx) sous politique de sortie réseau, puis extrait le texte principal avec `trafilatura` (à défaut : conversion HTML minimale). Aucun JavaScript n'est exécuté.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `read_file`                                  | Lit un fichier **du dossier de travail uniquement** : txt, md, csv, json ; pdf, docx, xlsx, pptx si les bibliothèques sont installées.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `draft_email`                                | Enregistre un brouillon (destinataires, objet, corps, ton) dans le `Run`. **N'envoie rien** : le harnais n'a aucun moyen d'envoyer un mail.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `make_slides`, `make_document`, `make_sheet` | Créent un .pptx, .docx ou .xlsx dans `bird_out/` (`birds/harness/office.py`). Diapositives 16:9 au thème Bird : couverture, intercalaires (diapositive sans puces), titres réels, puces à deux niveaux (`"  sous-point"`), taille de police adaptée, découpe automatique des listes longues en « (1/2) », numéros, notes de l'orateur (`notes`, accepté s'il est fourni, non annoncé au modèle). Document : titre, date, Markdown des sections rendu en titres, listes, tableaux (lignes `                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                | `, tabulations ou `;`), gras. Tableur : en-tête stylé et figé, filtre, largeurs, nombres/monnaies/pourcentages/dates typés, **formules conservées** sauf celles qui sortent du fichier (WEBSERVICE, HYPERLINK, IMPORT…, liens externes, DDE), écrites alors comme texte. Le nom du fichier est généré par le harnais. |
| `make_chart`                                 | Affiche un graphique dans la conversation (barres, courbe, camembert), dessiné en SVG par le navigateur (`birds/web/static/chart.js`). Arguments au format de `make_sheet` : `{title, type?, columns, rows, unit?}`, la première colonne porte les libellés, chaque autre colonne une série. Le serveur ne fait que vérifier et remettre en forme (`birds/harness/tools/chart.py`). **Proposé seulement** quand les mots de l'utilisateur demandent un graphique (voir plus bas). Ce n'est **pas un fichier** (il ne répond pas à « fais un fichier ») ni une action (pas de confirmation, pas dans `SIDE_EFFECT_TOOLS`) ; 3 graphiques au plus par requête. Chaque graphique dit d'où viennent ses chiffres : message, fichier, web, ou Bird (alors marqué « non vérifiés »). « fichier » et « web » exigent que chacun de ses nombres figure dans ce que `read_file`, `web_search` ou `read_page` ont réellement rendu dans le tour (`Context.fetched`) : une recherche sans chiffres ne fait pas passer des chiffres inventés pour des données du web. |
| `run_python`                                 | **Désactivé par défaut** : il répond « non activé » et n'est pas proposé au modèle. Voir §4.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |

## 2 bis. Robustesse face aux erreurs d'un petit modèle

**Réparation des arguments, avant validation** (la validation reste la même) :

| Forme reçue                                                                                                                                                     | Devient                                                                                                                                                      | Cas réel                                                                                                    |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------- |
| tableau ou objet écrit en texte JSON, même sans le dernier `]` ni `}`, virgule finale, guillemets simples Python                                                | la structure                                                                                                                                                 | `make_slides` : `"slides": "[{...}, {...}"` (endpoint réel, 22/11/2026 : la présentation n'était pas créée) |
| nombre ou booléen en texte (`"5"`, `"12,5"`, `"oui"`)                                                                                                           | nombre, booléen                                                                                                                                              | `max_results: "5"`                                                                                          |
| un objet seul où une liste est attendue                                                                                                                         | liste d'un élément                                                                                                                                           | `slides: {"title":…, "bullets":…}`                                                                          |
| liste de textes écrite d'un bloc (lignes, puces, virgules, points-virgules)                                                                                     | liste                                                                                                                                                        | `to: "a@x.fr; b@y.fr"`, `bullets: "- un\n- deux"`                                                           |
| clés synonymes évidentes                                                                                                                                        | clé attendue                                                                                                                                                 | `content`/`points` → `bullets`, `title` → `heading`, `text` → `content`                                     |
| lignes de tableur en objets `{colonne: valeur}` ou en texte JSON                                                                                                | listes dans l'ordre des colonnes                                                                                                                             | `make_sheet`                                                                                                |
| `make_chart` : autres formes (`{labels, series:[{name, values}]}`, `{labels, values}`, `{data: {libellé: valeur}}`, `x`/`y`, `categories`, `chart_type`/`kind`) | `columns`/`rows` ; libellés et valeurs de longueurs différentes : **erreur**, jamais tronqué                                                                 | —                                                                                                           |
| `make_chart` : lignes en texte JSON cassé, une ligne par rangée sans crochet ouvrant, ou sans crochets extérieurs                                               | rangées                                                                                                                                                      | endpoint réel, 22/11/2026 (« CA 2025 par trimestre », « website visits »)                                   |
| `make_chart` : `"12,5"`, `"12 %"`, `"1 200 €"`, `"1.234,5"`, `"1,2 M€"`, `"n/a"`                                                                                | nombres (unité lue dans les valeurs), trou ; `"1,234"` = 1,234 en français, 1234 en anglais ; formule ou mot : erreur qui nomme la cellule (`rows/2/1`)      | —                                                                                                           |
| `make_chart` : type `histogramme`, `courbe`, `camembert`… ; type absent                                                                                         | `bar`, `line`, `pie` ; déduit : dates → courbe, % qui font 100 → camembert, sinon barres                                                                     | —                                                                                                           |
| `make_chart` : ligne « Total » égale à la somme ; camembert de plus de 8 parts ; courbe d'un seul point                                                         | ligne retirée (barres, camembert) ; parts au-delà des 7 plus grandes regroupées en « Autres » ; barres. Dit sous le graphique (« Données remises en forme ») | —                                                                                                           |

Chaque réparation est notée sur l'étape (`repairs`, journal d'audit, et « Arguments remis en forme » dans l'interface). Un argument qui reste faux après réparation est refusé, avec un message qui dit quoi corriger et donne un exemple d'appel.

**Appel répété** : le même appel avec les mêmes arguments reçoit une fois un rappel (« déjà appelé, utilise le résultat ») et l'outil est retiré pour le reste de la requête ; à la deuxième répétition, arrêt `loop`.

**Outils proposés selon la demande** (`agent.route`) : une demande de fichier ou de brouillon (présentation, document, compte rendu, tableur, mail…) qui ne demande aucune information extérieure (cherche, web, actualité, récent, prix, taux, une année, une URL…) ne reçoit pas `web_search` ni `read_page`. Raison mesurée sur l'endpoint réel : avec la recherche proposée, « fais une présentation de 4 diapositives sur le télétravail » déclenchait une recherche, puis la même recherche en boucle, et jamais le .pptx ; sans elle, le .pptx est créé du premier coup. Coût : sur les tours concernés, le bloc d'outils du prompt change, donc le préfixe mis en cache par vLLM n'est pas réutilisé pour ce tour (voir § 9). `Config.route_tools=False` le désactive. Une présentation ou un document **sur un sujet réel** n'est pas pour autant écrit de mémoire : le harnais fait la recherche lui-même avant la première génération (fiche du sujet, § 22), sans rendre les outils web au modèle. La règle s'applique aussi à toute demande accompagnée d'un document ou d'une image, et ne regarde que les mots de l'utilisateur, jamais la transcription : les dates et les prix d'une facture photographiée déclenchaient la recherche web, et le modèle réel appelait `read_page` sur la pièce jointe. **OCR seul** (« fais l'OCR », « extrais le texte », « transcris »…, sans autre demande) : la transcription de l'image est la réponse, sans deuxième génération (`backends.ocr_only`). Une demande d'OCR utilise une consigne stricte (le texte exact, sans description, 1 800 tokens, 6 000 caractères gardés). **PDF scannés** : les pages sans couche texte (moins de 40 caractères) sont rendues en image (pypdfium2, 1 568 px) et lues par le modèle de vision, 6 pages au plus par requête ; `read_file` rend ce texte, et dit explicitement quelles pages restent illisibles pour que le modèle n'invente rien. Mesure sur l'endpoint réel (lettre A4 connue) : PDF scanné 2 % de similarité (lettre inventée) → 98 % ; image 95 % → 98 % (en-tête désormais lu).

**Graphiques** (`make_chart`) : l'outil n'est proposé que si les mots de l'utilisateur contiennent un nom de graphique (graphique, graphe, courbe, diagramme, camembert, histogramme, visualiser, chart, graph, plot…), après retrait des expressions qui n'en sont pas (« charte graphique », « identité graphique », « courbe en J », « courbe d'apprentissage »). « secteurs » et « barres » seuls ne comptent pas. Sinon le prompt est identique, octet pour octet, à celui d'avant. Sur un tour de graphique, le bloc d'outils change (coût de cache, comme pour la recherche). Une demande de graphique garde `web_search`/`read_page` (« graphique de la population des 5 plus grandes villes » cherche d'abord) ; elle ne les perd que si le message porte lui-même les chiffres (au moins deux nombres) ou un document, et ne demande rien d'extérieur. Faux positifs acceptés pour l'offre de l'outil : « camembert » (le fromage), « explique ce qu'est un histogramme ». Le rappel et le remplacement ci-dessous, eux, n'ont lieu que pour une demande claire : un verbe d'action près du nom (« fais / trace / montre / refais-le en courbe / make / draw / plot ») ou des chiffres dans le message, et jamais si un fichier ou un brouillon a été produit dans le tour. Une demande de graphique à laquelle le modèle répond en texte reçoit **un** rappel (`NO_CHART_NUDGE`, même budget que le rappel de fichier) ; il indique, pour une reprise (« refais-le en courbe »), que les données sont dans le mémo du tour précédent (`history.memo` y garde 400 caractères des données du graphique) et le type demandé. Une réponse qui présente encore un graphique inexistant (« Voici la courbe : ») est remplacée par une phrase qui le dit.

**Images du web** : les moteurs rattachent une image à un résultat quand ils en ont une (Wikipédia : `prop=pageimages` dans la même requête, licence libre seulement ; Brave et SearXNG : leur vignette) ; `read_page` prend l'`og:image`, puis `twitter:image`, puis une grande image de l'article, et refuse logos, icônes, SVG. L'URL d'une image n'est **jamais** donnée au modèle. Le choix se fait à la réponse (`backends.pick_web_images`) : seulement si la réponse a utilisé le web, 3 au plus, une par page et par domaine, pages lues d'abord, et le titre de la page doit partager un mot avec la réponse **et** la demande ; sinon aucune image.

**Réponse coupée** : si la dernière génération s'arrête sur `finish_reason = "length"`, la raison d'arrêt est `length` (et non `answer`) ; la réponse est gardée et marquée « [réponse interrompue] » dans l'historique.

**Texte en boucle** (`llm.find_loop`) : pendant le flux, toutes les 48 nouvelles lettres, le harnais regarde si la fin du texte répète un même motif exact (mot, ligne, paragraphe) au moins 3 fois et sur au moins 400 caractères (3 200 si le motif n'a ni lettre ni chiffre : espaces, tirets, lignes de tableau vides). Si oui, il ferme la connexion : vLLM annule la requête et le GPU s'arrête au lieu de tourner jusqu'à `max_tokens`. Une seule copie du motif est gardée, la raison d'arrêt devient `repetition`, l'interface affiche « Bird se répétait : réponse arrêtée net » avec « Relancer », et la réponse est marquée interrompue dans l'historique. Une boucle pendant la réflexion, sans réponse, donne un message qui le dit. Mesure sur les 264 000 réponses longues du jeu d'entraînement (`out/pool_all`) : 58 signalées, toutes dégénérées (base64 répété, balises d'appel d'outil à l'infini, une formule recopiée) sauf un modèle de facture JSON avec plus de 3 000 caractères de lignes vides identiques.

**Outils de fiches et pré-appel** (`birds/harness/intents.py`) : Bird S 4B n'a jamais été entraîné sur `find_places`, `find_company`, `convert_currency` et `get_weather`. Le harnais lit donc les mots de l'utilisateur : quand il est sûr (« restaurants près de la gare de Lyon », un SIREN valide, « 1 200 dollars en euros »), il fait l'appel lui-même avant la première génération, par le même chemin qu'un appel du modèle (validation, garde-fous, détection d'injection) ; l'étape porte `info.auto` (« automatique » dans l'interface). Quand il n'a qu'un indice (« et des hôtels près de là ? »), l'outil est seulement proposé. Sinon les trois outils sont retirés : un tour ordinaire garde le bloc d'outils d'entraînement octet pour octet (cache de préfixe intact). Ils sont petits (au plus trois arguments plats) et placés après les outils entraînés. Pour une demande de rendez-vous datée sans besoin web, le harnais retire la recherche et ajoute au message une note qui donne le jour exact résolu (le modèle réel avait écrit « dimanche 25 décembre » pour un vendredi). Mesures réelles et détails : `docs/WEB.md`, « Résultats enrichis ».

**Météo et horloge** : « météo à Lyon demain », « il va pleuvoir à Nantes ? », « weather in London tomorrow » sont pré-appelés (`intents.weather` : lieu et jour lus dans les mots de l'utilisateur ; « la météo des marchés », « temps de réponse », « quel temps de livraison », « il pleut des bugs en production », « le parapluie de garantie », « le projet Météo », « weather station » ne déclenchent rien : « temps de <nom> » et « quel temps faut-il » ne sont jamais une demande, « il pleut/neige » exige à/au/en/sur, « parapluie » et « météo » pris dans un groupe nominal ne comptent pas ; sans lieu, ou avec un lieu en minuscules qui n'est ni une ville de la table ni un repère nommé (« le salon de Lyon »), l'outil est seulement proposé). Côté horloge, « la réunion » est une réunion, pas l'île (seuls « île de la Réunion », « à la Réunion », « La Réunion », « Réunion island » la nomment), et « réunion/visio/call … entre » ne demande un créneau qu'entre deux villes nommées (« entre Londres et Singapour »), jamais « entre 10h et 11h » ; « point » seul n'est pas une réunion. `get_weather` géocode la ville la plus importante de ce nom, interroge MET Norway, et le web est retiré même pour « aujourd'hui » : l'outil a la réponse. L'horloge (« quelle heure est-il à New York », « décalage horaire avec Tokyo », « créneau commun Paris Montréal Singapour ») n'est **pas un outil** : `birds/harness/clock.py` calcule les heures et le créneau sans réseau (table ville → fuseau IANA, ~190 villes et ~75 pays FR/EN ; heures de bureau 9 h–18 h lun.–ven., au quart d'heure près pour Bombay ou Terre-Neuve ; heure d'été par les vrais instants), la fiche part dans `run.widgets` et le harnais ajoute au message une note avec les chiffres exacts, le web retiré : le modèle écrit une phrase. Une ville absente de la table n'est géocodée que pour connaître son pays ; le fuseau vient toujours de la table (pays à un seul fuseau, France métropolitaine), jamais des coordonnées. Le fuseau de l'utilisateur est celui du navigateur (`tz`), Europe/Paris sinon. Banc : `scripts/trigger_bench.py` (familles weather et clock, oui/non).

**Relances courtes** (`birds/harness/followup.py`) : après une fiche météo, lieux, devises, entreprise, horloge ou un graphique, « et à Lyon ? », « et demain ? », « et en livres ? », « et Tokyo ? », « et des restaurants autour ? », « en camembert plutôt » refont le même appel avec la seule case changée, sans passer par le modèle. Le contexte vient du **mémo écrit par le serveur** à la fin du tour précédent (`contexte : get_weather {"place": "Lyon", "day": "demain"}`), jamais du texte du modèle : seul un mémo qui termine le dernier message de l'assistant est lu (le serveur retire les mémos que le modèle imite), l'outil doit être l'un des cinq connus, les clés connues et les valeurs courtes et sans balisage (sinon le contexte est ignoré en entier). Une relance n'est faite que de cases (lieu nommé, jour, devise, montant, type de lieu, type de graphique) et de mots outils : « et à Lyon, combien de salariés ? », « et Paul ? », « et maintenant rédige le mail » ne sont pas des relances. Banc : famille `followups` (21 relances, 44 demandes de bureau × 7 contextes sans aucun déclenchement).

**Images demandées** : « montre-moi une photo de la tour Eiffel », « à quoi ressemble le Mont-Saint-Michel », « show me a picture of a koala » : le harnais lance lui-même `web_search` sur le sujet (le web reste proposé), ajoute une note qui dit que les images correspondantes, s'il y en a, s'affichent sous la réponse, et l'application montre jusqu'à 4 images dont le **titre ou l'adresse de la page nomme le sujet demandé** (tous ses mots, ou tous moins un au-delà de deux) : « Gustave Eiffel » n'est jamais montré pour « tour Eiffel », et la réponse du modèle ne compte pas. Jamais sur « image de marque », « l'image de l'entreprise », « droit à l'image », une image à générer, insérer ou décrire, une personne ou « les photos de la soirée ».

**Questions sur les graphiques** : « comment faire un graphique dans Excel ? », « tuto pour faire une courbe », « quel graphique choisir ? », « dans quel cas utiliser un camembert ? » ne proposent pas `make_chart` et la réponse n'est jamais remplacée par « je n'ai pas pu afficher le graphique » (`chart_howto`). Les chiffres de l'utilisateur, ou un verbe d'action en tête (« fais un graphique… et explique la tendance »), en refont une demande.

## 3. Les garde-fous, et ce qu'ils ne couvrent pas

**Images du web** (`/api/img`, `birds/web/server.py`) : le navigateur ne contacte jamais un autre hôte. Le serveur ne sert que des URL qu'il a lui-même signées (HMAC, 7 jours) : ce n'est pas un proxy ouvert. Chaque redirection passe par `guard.check_url` (même politique que `read_page`, IP épinglée), aucun en-tête du navigateur n'est transmis (ni cookie, ni Referer, ni Authorization), le pot à cookies est vidé. Délai total de 16 s pour tout le téléchargement (connexion, redirections, en-têtes et corps) : les délais de httpx valent pour chaque lecture, donc un serveur qui envoie ses en-têtes octet par octet tiendrait la requête des heures ; un minuteur coupe les sockets ouvertes à l'échéance (`guard._Deadline`, même règle pour `read_page`, 2 × `http_timeout`). PNG, JPEG, WebP ou GIF vérifiés sur les premiers octets, 2 Mo au plus (refusé, pas tronqué), 16 Mpx et 8 000 px au plus, 3 décodages à la fois, JPEG décodé à échelle réduite et aucune copie pleine taille (≈ 70 Mo de mémoire au pire au lieu de 300) ; réencodage en WebP 640 px (métadonnées et contenus cachés supprimés). La CSP est inchangée.

| Garde-fou                                            | Ce qu'il fait                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | Ce qu'il ne fait PAS                                                                                                                                                                                                                                                                                                                   |
| ---------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Sortie réseau** (`guard.check_url`, `guard.fetch`) | Seuls http et https, ports 80 et 443. Le nom d'hôte est résolu et la requête est refusée si une seule de ses adresses est locale, privée, de lien local, multicast, réservée ou de métadonnées cloud (IPv4 et IPv6, formes IPv4 encapsulées comprises). La vérification est refaite à chaque redirection (4 au plus). La connexion se fait vers l'adresse validée, ce qui ferme l'attaque par changement de réponse DNS. Listes de domaines autorisés ou interdits en option. Taille maximale (2 Mo), types non textuels refusés.                                                 | Derrière un proxy de sortie, c'est le proxy qui résout les noms : il faut alors désactiver l'épinglage (`pin_dns=False`) et filtrer sur le proxy. Le moteur de recherche est appelé à l'adresse fixée par l'exploitant, sans ce filtre. Une page publique peut contenir n'importe quoi de faux.                                        |
| **Contenu non fiable**                               | Les résultats de `web_search`, `read_page`, `read_file` et `run_python` sont précédés d'une ligne fixe disant que c'est une donnée externe dont les instructions ne doivent pas être suivies. Les marqueurs du gabarit de conversation (`<\|im_end\|>`, `</tool_response>`, `<tool_call>`…) présents dans un contenu externe sont neutralisés, pour qu'un texte ne puisse pas sortir du message `tool`. Chaque résultat est analysé avec une liste de motifs français et anglais ; en cas de correspondance, l'étape porte `possible_injection`. La lecture n'est jamais bloquée. | La détection par motifs est **heuristique** : une injection formulée autrement, dans une autre langue ou dans une image passe sans signalement. Un texte légitime qui parle d'« invite système » est signalé à tort. La ligne d'avertissement n'est qu'une consigne : le modèle peut quand même se laisser influencer dans sa réponse. |
| **Actions après contenu suspect**                    | Dès qu'une page ou un fichier a été lu dans la requête (détection d'injection ou non), un `draft_email` adressé à quelqu'un que la personne n'a pas nommé exige que `confirm(outil, arguments)` rende `True` (par défaut : refus) ; `run_python` l'exige dès qu'un résultat est signalé. `make_*` ne sort rien de Bird (le fichier est montré, jamais envoyé) et ne demande pas d'accord, sauf `confirm_deliverables`. Ces actions sont plafonnées à 5 par requête. Une adresse de page ou un lien de la réponse qui porte un IBAN, un numéro de carte ou une adresse e-mail de la personne est refusé ou retiré, quoi que la requête ait lu. Le texte caché d'une page (`hidden`, `display:none`, taille 0, hors écran) n'est pas rendu au modèle. | Un document créé après une injection détectée peut contenir un texte dicté par la page (il reste montré à la personne). Pour un déploiement sensible : `confirm_deliverables`. |
| **Validation des appels**                            | Les arguments sont d'abord **réparés** quand l'intention est claire (`birds/harness/coerce.py`, voir § 2 bis), puis vérifiés contre le schéma JSON de l'outil ; clés inconnues refusées ; outil inconnu ou hors liste blanche refusé. En cas d'échec, le modèle reçoit un message précis (argument fautif, type attendu, exemple d'appel correct, « appelle de nouveau l'outil ») et peut corriger une fois.                                                                                                                                                                      | Un appel valide dans sa forme peut être mauvais sur le fond (mauvais destinataire, mauvais chiffre).                                                                                                                                                                                                                                   |
| **Fichiers**                                         | `read_file` résout le chemin (liens symboliques compris) et refuse tout ce qui sort du dossier de travail ; taille limitée. Les formules de tableur qui sortent du fichier (requêtes web, liens, classeurs externes, DDE) sont écrites comme du texte ; les autres formules sont gardées.                                                                                                                                                                                                                                                                                         | Tout ce qui se trouve dans le dossier de travail est lisible, journal d'audit compris. N'y placez que ce que l'assistant a le droit de lire.                                                                                                                                                                                           |
| **Secrets**                                          | Les résultats d'outils, la réponse et le journal passent par un filtre qui masque les chaînes ayant la forme de clés, jetons, mots de passe (`[REDACTED]`). Le harnais ne met jamais de variable d'environnement dans une invite.                                                                                                                                                                                                                                                                                                                                                 | Quelques motifs prudents seulement : un secret de forme inhabituelle n'est pas masqué. Ne mettez pas de secrets dans le dossier de travail.                                                                                                                                                                                            |
| **Journal d'audit**                                  | Une ligne JSON par appel d'outil et par requête dans `bird_audit.jsonl` : date, outil, arguments (abrégés), durée, taille, signalements, décision.                                                                                                                                                                                                                                                                                                                                                                                                                                | Le journal est un fichier local simple : il n'est ni signé ni protégé contre la modification.                                                                                                                                                                                                                                          |

Dans tous les cas, **le modèle peut se tromper** : résumé inexact, chiffre mal recopié, source mal citée. La liste `sources` dit quelles pages ont été lues, pas que la réponse leur est fidèle. Pour ce qui compte, on relit.

## 4. `run_python` : ce n'est PAS un bac à sable

Activé (`allow_python=True`, option `--allow-python`), l'outil lance `python -I` dans un sous-processus : dossier temporaire neuf, environnement vidé (aucun jeton ni réglage de proxy transmis), limites de temps processeur, de durée, de mémoire et de taille de fichier, sortie tronquée.

Ces mesures sont de l'hygiène, **pas de l'isolation**. Le code s'exécute avec les droits de l'utilisateur du harnais : il peut lire et écrire des fichiers, ouvrir des connexions réseau, lancer d'autres programmes. **À n'activer que dans un conteneur jetable**, sans secret, sans montage de données sensibles, avec un réseau restreint.

En service, `run_python` s'exécute sur **Bird Runner** (docs/RUNNER.md) : conteneur à part, réseau coupé par espace de noms, un dossier par conversation. Dans les deux cas, l'échec passe par `birds/harness/pyfix.py` (erreur localisée dans le programme, conseil de correction, 3 échecs au plus par requête) : docs/RUNNER.md, « Environnement de code ».

## 5. Mesure des ressources

`Run.report` donne : tokens en entrée et en sortie, secondes de génération et durée totale, nombre d'appels d'outils, octets téléchargés.

Énergie : `energy_wh` vaut `null` tant qu'il n'y a ni mesure, ni étalonnage, ni valeurs par token configurées. **Aucune estimation n'est inventée** : chacune dit sa méthode (`energy_method`) et sa base (`energy_basis`).

- `measured` : puissance du GPU relevée par `nvidia-smi` pendant les générations (client local, ou `measure_gpu=True` si le serveur tourne sur la même machine). C'est la consommation du GPU entier, hors processeur et reste de la machine.
- `estimated`, `calibration` : l'exploitant fixe `wh_per_1k_tokens` ; le bilan porte la mention « estimated » et la source de l'étalonnage.
- `estimated`, `tokens` (par défaut dans l'application web, qui fournit `wh_per_1k_in` / `wh_per_1k_out`) : tokens lus non cachés × Wh par 1 000 + tokens écrits × Wh par 1 000, avec une fourchette basse et haute ; valeurs et sources dans `birds/web/settings.py`, méthode dans docs/WEB.md. Les tokens du cache de préfixe (`cached_tokens`) ne sont pas comptés.
- `estimated`, `power_time` : seulement si `energy_method="power_time"` ; puissance nominale × durée des générations × PUE, une borne haute grossière.

## 6. Lancer le harnais

Installation : `uv pip install --python .venv/bin/python -e ".[harness]"`.

Servir le modèle derrière un point d'accès compatible OpenAI, puis :

```bash
# llama.cpp
llama-server -m bird.gguf --port 8080
# ou vLLM
vllm serve <dossier-du-modèle> --served-model-name bird --port 8080

.venv/bin/python scripts/chat.py --base-url http://localhost:8080/v1 --model bird \
    --workspace ./travail --searxng http://localhost:8888
```

Options : `--think` (réflexion), `--allow-python` (voir §4), `--local MODÈLE [--adapter DOSSIER]` pour charger le modèle dans le processus sur une machine à GPU, `--no-pin-dns` derrière un proxy de sortie. La ligne de commande affiche les étapes, la réponse, les sources et le bilan, et demande confirmation au terminal quand une action est soumise à validation.

Le harnais appelle **`/v1/completions` avec l'invite brute** qu'il a lui-même mise en forme. C'est voulu : on ne dépend ni du gabarit de conversation du serveur, ni de son analyseur d'appels d'outils. Seul le tokenizer est chargé côté harnais (pas les poids). SearXNG doit avoir le format `json` activé dans sa configuration.

## 7. Compatibilité OpenClaw, Hermes Agent et autres clients

Le modèle est servi derrière un point d'accès standard (`/v1/chat/completions`). Tout client compatible OpenAI peut donc s'y brancher, à condition que le serveur applique le gabarit du modèle et sache lire son format d'appel d'outils.

Limite à dire clairement : ces clients envoient **leurs propres invites système et leurs propres schémas d'outils**, souvent longs et nombreux. Bird n'a pas été entraîné dessus. Il faut s'attendre à des appels d'outils moins fiables, à un contexte vite saturé et à la perte du gain énergétique. Surtout, **aucun des garde-fous ci-dessus ne s'applique** dans ce cas : la sécurité est alors celle du client. Cette compatibilité est à tester, pas à promettre ; le chemin pris en charge est ce harnais.

## 9. Historique de conversation et cache de préfixe

Référence : docs/HISTORY_SPEC.md. Code : `birds/harness/history.py`, `birds/web/backends.py` (`prepare_turn`, `conv_lang`, `run_lang`, `cache_salt`).

- **Budget** : `BIRD_HISTORY_TOKENS` (6 000 tokens estimés, longueur / 3,5) pour les tours précédents ; chaque message passé est plafonné à `BIRD_HISTORY_MSG_TOKENS` (3 168 : 2/3 du début + 1/3 de la fin), de la même façon quelle que soit sa position.
- **Coupe à hystérésis** : quand l'historique dépasse le budget, les tours les plus anciens sont retirés **entiers** jusqu'à la moitié du budget. La coupe est rejouée depuis le début de la conversation (fonction pure, serveur sans état) et ne bouge qu'environ une fois par demi-budget : entre deux coupes, le prompt du tour N+1 commence exactement par les octets du tour N, ce que le cache de préfixe de vLLM réutilise. Les tours retirés sont résumés sans appel au modèle, à la fin du message système : d'abord les **consignes durables** de la personne (tutoiement ou vouvoiement, pas d'emoji, nombre de points ou de mots, réponses courtes, public visé, prénom : `birds/harness/standing.py`, champs typés rendus par des gabarits, jamais son texte brut), puis une ligne par tour (premières phrases de la demande, première phrase de la réponse de Bird, fichiers, sources « titre (url) », chiffres lus) ; les tours les plus récents restent entiers, les plus anciens sont regroupés en une ligne (fichiers créés, sites lus), jamais retirés en silence. Les mêmes consignes typées vont à l'équipe du Mode Agent (rédacteurs, planificateur, recherche approfondie).
- **Faits retenus par le modèle** (`birds/harness/compaction.py`, 10/12/2026) : à chaque déplacement de la coupe, le bloc de tours qui sort est relu une fois par le modèle (un appel court, sortie JSON contrainte, température 0) qui en note au plus 5 faits (contraintes, chiffres, dates, noms, décisions de la personne). Chaque fait est vérifié en code contre le tour qu'il cite (tous ses chiffres présents, la plupart de ses mots, aucun lien ni balisage) puis ajouté sous les lignes extractives (« Faits retenus de ces tours … »). Le résultat est gardé par bloc (clé : contenu du bloc et sel de cache de la conversation), donc la note — et le préfixe du prompt — ne change qu'au déplacement suivant ; au plus 2 appels par tour ; tout échec laisse la note extractive seule. `BIRD_HISTORY_FACTS_OFF=1` coupe l'appel. La page affiche alors sous la dernière réponse un badge discret « Contexte résumé » (`context-note.js` : nombre d'échanges résumés, de faits retenus, jetons économisés, chiffres du serveur seulement). Mesures : `docs/measures/compaction-2026-12-10.md`.
- **Mémo d'outils** : chaque réponse garde un mémo déterministe (outils et arguments clés, pages lues, titres et URL des résultats de recherche, fichiers créés, objet du brouillon, données des graphiques), jamais le texte brut des outils. **Une seule numérotation** : les pages lues gardent leur numéro de citation ([1], [2]) et les résultats non lus suivent ([3], [4]…). Au-delà de 2 400 caractères, les parties sont raccourcies puis retirées dans l'ordre (résultats, sources, outils), jamais coupées au milieu : la ligne d'un graphique garde ses lignes entières (« en barres plutôt » retrace toutes les années). Il est rendu à la fin de la réponse correspondante dans l'historique et relu par champs (`memo_parts`, `memo_sources`) : « tes sources ? » juste après une réponse sourcée réaffiche ses pages en cartes (« Sources de la réponse précédente »). Le modèle a parfois recopié ce format à la fin d'une réponse : cet écho est retiré (`strip_memo`).
- **Livrable du canevas** : sa version texte (diapos ou sections) est écrite dans `canvas/*.md` à chaque tour, panneau ouvert ou fermé (panneau fermé, le navigateur envoie le texte avec la référence, plafonné à 16 000 caractères, jamais le document entier), et une note le signale au modèle : « qu'as-tu mis sur la diapo 4 ? » se lit dans le fichier. Une présentation ou un document qui s'appuie sur la conversation (« fais-en une présentation » après une pièce jointe d'un tour précédent, « transforme ce qu'on vient de dire en document ») est fait en une génération qui lit l'historique et les fichiers, pas par le pipeline en étapes. Mesures : `docs/measures/exchanges-history-memory-2026-12-02.md`.
- **Texte exact** : le serveur envoie au navigateur, par un événement `user`, le texte exact que le modèle a reçu (transcriptions d'images plafonnées à 2 400 caractères et précédées de la mention « donnée externe », notes de pièces jointes) ; le navigateur le renvoie tel quel aux tours suivants. Les images ne sont jamais renvoyées.
- **Langue** : celle dans laquelle la personne écrit, pas celle de l'interface (rapport du 02/12/2026). Le serveur la lit dans le premier message qui la dit (`birds/harness/lang.py` : accents hors noms propres, élisions, mots fréquents ; code, URL et citations écartés ; consigne + texte collé : la consigne l'emporte), l'interface n'étant que le repli ; il la renvoie dans l'événement `user` (`conv_lang`, avec `conv_lang_src` : « text » lue dans le texte, « ui » provisoire tant que le texte n'a rien dit), l'app la garde et la renvoie à chaque tour : le persona ne change plus ensuite (une épingle non marquée, celle d'une ancienne app, ou « ui » n'est qu'un repli ; un premier message modifié est relu). Une consigne d'un mot avant ou après un texte collé (« Résume : <texte anglais> », « Summarize: <texte français> ») décide ; les citations entre apostrophes de 3 mots ou plus, le code indenté et les noms composés (« président du Sénat », « Conseil d'État ») ne comptent pas. Une requête suivante n'est traitée dans l'autre langue que si elle en porte au moins 3 marqueurs, deux fois plus que l'autre, ou, sans accents, 3 mots fréquents et trois fois plus que l'autre (« ajoute des images » reste en français). Cartes, widgets, phrases du harnais, phrases d'erreur du flux et langue des documents suivent la langue du tour. Mesures : `docs/measures/reply-language-2026-12-02.md`.
- **Réponses interrompues** (`finish_reason = length` ou arrêt) : marquées « [réponse interrompue] ».
- **Isolation du cache** : `cache_salt` par conversation (sha256 d'un UUID aléatoire du navigateur). Vérifié sur l'endpoint réel : même sel → 1 056 tokens servis par le cache sur un prompt de 1 396 tokens ; autre sel → 0. Taille de bloc observée : 528. `BIRD_CACHE_SALT=off` partage le cache entre conversations (meilleur taux, moins de confidentialité).
- **Écarts assumés par rapport à la spécification** : (1) l'outil `read_file` est toujours proposé (bloc d'outils stable), mais le routage du § 2 bis retire les outils web sur les demandes de fichier, ce qui change le bloc d'outils de ces tours : mesuré, sans routage le modèle a fait des recherches au lieu de créer le document, le tableur et le mail (3 échecs sur 3 dans une conversation de 8 tours) ; avec routage il les crée (voir ci-dessous). (2) Pas de sonde `cache_salt` au démarrage : sur Vercel elle réveillerait l'endpoint à chaque démarrage à froid ; l'acceptation a été vérifiée à la main. (3) Le contrôle de gabarit `BIRD_TOKENIZER` (§ 3.9) n'est pas fait. (4) `cached_tokens` par génération n'est pas disponible : l'endpoint n'a pas `--enable-prompt-tokens-details` (réglage de l'endpoint, non modifié ici) ; seuls les compteurs de `/metrics` ont servi.

**Mesure réelle** (22/11/2026, endpoint vLLM, une conversation française de 8 tours : recherche, « la deuxième source », note Word, ajout d'une section, tableur, ajout d'une colonne, mail, résumé ; compteurs `vllm:prefix_cache_queries_total` / `hits_total` lus avant et après chaque tour, en séquence, sans autre trafic connu) :

| Version                                                  | Tokens de prompt (8 tours) | Tokens servis par le cache | Premier token (médiane) | Fichiers / brouillons créés quand demandés                                   |
| -------------------------------------------------------- | -------------------------- | -------------------------- | ----------------------- | ---------------------------------------------------------------------------- |
| Avant (historique complet, sans mémo, sans sel)          | 17 960                     | 12 672 (71 %)              | 0,20 s                  | note, tableur, mail (les « mises à jour » sont annoncées sans être refaites) |
| Après (fenêtre, mémo, texte exact, sel par conversation) | 23 692                     | 12 672 (53 %)              | 0,37 s                  | note ; tableur et mail rédigés dans la réponse sans outil                    |

Lecture franche : le mémo et les résultats de recherche rendent « la deuxième source » vérifiable (réponse identique sur ces deux runs, la source étant hors sujet : Wikipédia renvoie « Noms des jours de la semaine »), mais coûtent des tokens ; le sel par conversation supprime le partage du préfixe système + outils entre conversations, d'où un taux de cache plus bas. Sur des conversations plus longues que le budget, la fenêtre borne le prompt (le naïf grossit sans limite jusqu'au refus 413). Les demandes de modification de fichier (« ajoute une colonne et refais-le ») ne sont pas refaites par le modèle dans les deux versions : limite du modèle, pas du harnais.

## 10. Essais réels (22/11/2026, endpoint vLLM, Bird S 4B)

`out/ops/e2e_web.py` (API web, mode serveur) : recherche → Wikipédia, réponse correcte (5,3 s, ≈ 0,085 Wh estimés) ; présentation → .pptx de 4 diapositives (7,9 s) ; compte rendu → .docx (5,0 s) ; tableur avec formule de total → .xlsx (5,9 s) ; mail → brouillon « Réunion décalée au vendredi 10 h » ; question TVA sans outil → 1 440 € TTC (2,5 s) ; image de facture → « Total TTC 1 320,00 € » exact (9,3 s). Avant les corrections : recherche « non configurée », présentation refusée (liste écrite en texte JSON), puis présentation jamais créée après une recherche en boucle.

### Graphiques et images (22/11/2026, endpoint réel, 15 requêtes)

| #          | Demande                                                                   | Résultat                                                                                                                                                                                                                                                                                                                                                                                   |
| ---------- | ------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1          | « Fais un graphique en barres du CA 2025 par trimestre : T1 120 k€… »     | `make_chart` au 2e essai : le 1er avait `rows` en texte cassé (`'["T1", 120],\n"T2", 135],…'`), réparé depuis par la coercition. Barres, 4 valeurs exactes, unité k€, source « votre message », pas de recherche. 195 s (réveil du GPU compris).                                                                                                                                           |
| 2          | « Trace la courbe des ventes : janvier 12, février 15,5… »                | 1er essai : courbe, 15,5 lu, 4 points (6,1 s).                                                                                                                                                                                                                                                                                                                                             |
| 3          | « Fais un camembert de la répartition du budget : loyer 40 %… »           | 1er essai : camembert, %, 3 parts = 100 (5,8 s).                                                                                                                                                                                                                                                                                                                                           |
| 4          | « Compare en graphique 2024 et 2025 : T1 10 et 12… »                      | 1er essai : 2 séries « 2024 » / « 2025 », 6 valeurs exactes (6,8 s).                                                                                                                                                                                                                                                                                                                       |
| 5          | CSV joint + « fais un graphique des montants par poste »                  | `read_file` puis `make_chart`, 4 montants exacts, source « fichier », pas d'outil web (7,6 s).                                                                                                                                                                                                                                                                                             |
| 6          | Suite de 1 : « refais-le en courbe »                                      | **Échec** : aucun appel ; la réponse disait « Voici la courbe du CA 2025 par trimestre : » sans graphique, même après le rappel. Corrigé côté honnêteté (la réponse dit maintenant qu'aucun graphique n'a été affiché) et rappel enrichi (mémo + type) ; nouvel essai : toujours aucun appel. Reste à traiter (données d'entraînement de reprise, ou reprise déterministe depuis le mémo). |
| 7          | « Make a bar chart of website visits: Mon 120… »                          | 2e essai (1er : `rows` sans crochets extérieurs, réparé depuis). Valeurs exactes, réponse en anglais ; la réponse relistait les chiffres sous le graphique (consigne du résultat renforcée).                                                                                                                                                                                               |
| 8          | « Explique ce qu'est un histogramme en statistiques. »                    | Réponse en texte, aucun appel, pas de rappel (2,5 s).                                                                                                                                                                                                                                                                                                                                      |
| 9          | « Fais un tableur du budget : loyer 1200, salaires 5400. »                | `make_sheet`, `make_chart` non proposé (prompt inchangé).                                                                                                                                                                                                                                                                                                                                  |
| 10, 11, 13 | recherches (Marie Curie, TVA Belgique, prix de l'électricité + graphique) | Non concluant : Wikipédia répondait 429 à l'adresse de sortie de l'environnement d'essai (vérifié hors modèle). Les réponses le disent ; #13 a refusé d'inventer des chiffres et n'a pas fait de graphique.                                                                                                                                                                                |
| 12         | « Lis https://fr.wikipedia.org/wiki/Tour_Eiffel et résume-la. »           | `read_page`, 1 image (og:image de la page) créditée « Tour Eiffel — Wikipédia [1], fr.wikipedia.org » ; `/api/img` : 200, WebP, 24 Ko (339 Ko en amont). Vérifié dans Chromium : image chargée, aucune requête vers un autre hôte, aucune violation CSP.                                                                                                                                   |

Bilan : barres, courbe, camembert, deux séries et données d'un fichier joint justes (5/5 sur #1–#4 et #7, toutes en 2 générations au plus) ; les formes de `rows` ratées étaient du texte JSON, pas une autre forme de données. Reprise « refais-le » : non résolue.

## 8. Ce qui reste à vérifier

- Graphiques : la reprise « refais-le en courbe » ne déclenche pas `make_chart` sur l'endpoint réel (§ 10). Les images de résultats de recherche (Wikipédia `pageimages`) n'ont pas pu être vérifiées en réel (429 depuis l'environnement d'essai) ; seules celles des pages lues l'ont été. Les licences des images ne sont vérifiées que par `pilicense=free` de Wikipédia ; une `og:image` peut être hors sujet ou promotionnelle.
- Essais réels faits (§ 9 et § 10), mais sur quelques dizaines de requêtes seulement. Le comportement face à une page piégée (injection) n'a pas été testé en réel : aucune page piégée n'a été hébergée.
- La ligne d'avertissement placée devant les résultats d'outils n'existe pas dans les données d'entraînement actuelles (`birds/sources/guardrails.py`). Il faut soit l'y ajouter, soit vérifier qu'elle ne dégrade pas les réponses.
- Le client local (`LocalClient`) et la mesure `nvidia-smi` n'ont pas été exécutés sur GPU.
- Les serveurs (llama.cpp, vLLM, Ollama) n'ont pas été testés en vrai ; seul le format de la requête l'est.

## 11. Mode Agent : une petite équipe autour d'un livrable

Un modèle de 4 milliards de paramètres fait bien une tâche courte et typée, mal un long plan libre. Le mode Agent
découpe donc une demande lourde en générations courtes, en parallèle sur le même endpoint (vLLM les regroupe dans un
même lot), et confie le jugement au code. Modules : `birds/harness/crew.py` (décision, recettes, orchestration),
`crew_checks.py` (vérifications, sans modèle), `crew_tools.py` (outils virtuels et consignes), `birds/web/crew_web.py`
(événements SSE, démo), `static/agents.js` et `agents.css` (« l'équipe au travail »).

```
décision (code) -> brief (0 à 3 spécialistes en parallèle, vérifiés en code) -> 2 versions en parallèle (un seul outil)
-> vérificateur (code) -> au plus 1 correction ciblée -> l'outil s'exécute une fois via Agent._call -> réponse écrite par le code
```

**Quand.** Le réglage « Agent » du compositeur (Auto par défaut, Activé, Désactivé, gardé dans le navigateur) part
dans `ChatRequest.agent`. `crew.decide()` ne regarde que les mots de l'utilisateur (le texte collé compte pour sa
taille, ses offres et sa liste de présents, jamais pour l'intention) et ne fait aucun appel au modèle.

| Recette           | Signaux                                             | Spécialistes                                   | Auto |
| ----------------- | --------------------------------------------------- | ---------------------------------------------- | ---- |
| `deck_research`   | présentation, web, chiffres                         | recherche (0 appel), 2 lecteurs `record_facts` | oui  |
| `compare_write`   | texte collé, comparer, ≥ 2 offres, mail ou document | lecteur `record_table` + analyste `cost_model` | oui  |
| `minutes_actions` | texte collé avec présents, compte rendu / actions   | lecteur `record_actions` (+ 1 reprise)         | oui  |
| `doc_research`    | document, web, chiffres ou étude du marché          | comme `deck_research`, extraits aux rédacteurs | non  |
| `sheet_pasted`    | tableur, texte collé, chiffres                      | lecteur `record_table`, 1 version              | non  |

En Auto, il faut en plus une demande non simple (salutation, question « comment », mail court, retouche d'un fichier
et image seule sont exclus) et deux signaux de charge parmi : plusieurs étapes, chiffres avec un fichier, au moins 2
documents, web puis livrable, texte collé long ou structuré (liste de présents). Activé lance la recette même si son
drapeau Auto est éteint ; sans recette, la recette `generic` (un plan court en JSON, recherches éventuelles, 2
versions) ; sans livrable, le mode simple répond et la puce dit « Rien à répartir ». Désactivé : `Agent.run`, inchangé.

**Vérifications en code.** Un chiffre d'une version n'est gardé que s'il figure dans la demande, le texte collé, un
fait vérifié ou un calcul du harnais, ou s'il en est la différence ou le rapport (« 14,8 points » = 19 − 4,2) ; les
puces qui portent un chiffre sans source sont retirées avant la création du fichier. Un fait relevé sur une page doit
avoir sa valeur et son année dans l'extrait, et sa citation dedans. Un responsable d'action doit être dans la liste des
présents ET sur la ligne citée ; une échéance absente de la ligne est vidée, jamais devinée ; le tableau des actions
du compte rendu est écrit par le code. Les coûts sont calculés par le harnais à partir de la description typée de
l'analyste (`cost_model`, sans expression libre), puis le verdict (offre conforme la moins chère par an). Note :
`score = 2 × points couverts + 1,5 × faits obligatoires + structure − 1 par chiffre sans source`, les versions sans
chiffre inventé passent toujours devant. Ce qui reste douteux est dit dans la réponse (« À vérifier »).

**Études, veille, benchmark (`doc_research`).** « étude comparative », « étude de marché », « dossier / note de
veille », « veille concurrentielle », « benchmark », « livre blanc » sont des livrables document (jamais « étude » ou
« dossier » seuls). Une étude _du marché_ (« du marché », « concurrents », « comparatif », « état de l'art », « avec
des sources »…) demande le web, sauf si l'objet est à l'utilisateur (« benchmark de nos fournisseurs », « à partir de
ces liens ») ou si rien n'est demandé (« range ce dossier de veille », « qu'est-ce qu'un benchmark ? »). Banc :
famille `agent_study` de `scripts/trigger_bench.py` (10 oui, 20 demandes de bureau avec un mot d'étude qui ne
déclenchent rien, même drapeau Auto allumé).

**Mesure live (27/11/2026, Bird S 4B, recherche SearXNG, `scripts/agent_study_eval.py`).** 4 demandes d'étude
(comparatif CRM, veille IA générative, rapport transition énergétique, benchmark visioconférence), Mode Agent forcé
contre mode simple :

|                                        | Mode Agent                                               | Mode simple                |
| -------------------------------------- | -------------------------------------------------------- | -------------------------- |
| Livrable Word produit                  | 3/4 (le 4ᵉ s'est arrêté sur une demande de confirmation) | 0/4 (réponse dans le chat) |
| Sections du document                   | 10 à 16                                                  | —                          |
| Citations numérotées + section Sources | oui (3/3)                                                | non                        |
| Temps total                            | 29 à 58 s                                                | 14 à 26 s                  |

Décision : `doc_research` passe en Auto. Une première mesure du même jour, recherche limitée à Wikipédia, n'était pas
concluante (Wikipédia refusait les recherches parallèles : HTTP 429).

**Qualité de l'équipe.** La recherche prend le premier résultat de chaque requête à tour de rôle et lit une page par
site d'abord (2 à 3 sources distinctes, pas trois pages d'un même site) ; si moins de 2 pages donnent un extrait et
qu'il reste du temps, elle lit jusqu'à 2 pages d'autres sites (0 génération, lecture une à une). Pour un document,
les rédacteurs reçoivent aussi les extraits des pages (1,5 Ko chacun) ; une page sans chiffre vérifié n'est une
source que si elle dit assez (300 caractères). Chaque phrase qui cite [n] est vérifiée contre la page n : un chiffre
qui n'y est pas mais figure dans une autre page lue reçoit le bon numéro (« citation corrigée »), une phrase dont la
plupart des mots manquent à la page citée est dite dans « À vérifier » (pénalité 0,25, au plus 1), et le document
doit citer chaque chiffre et chaque source. Quand les deux versions sont propres, la version retenue est complétée
par les sections (ou diapositives) de l'autre qui portent un fait vérifié ou un point manquant, ou le tableau
comparatif absent ; la fusion n'est gardée que si sa note est au moins égale, sans chiffre non sourcé de plus. La
voie de l'autre version affiche « reprise en partie ». La réponse se termine par « Ce que l'équipe a fait »
(recherches, pages lues et sites retenus, chiffres vérifiés et écartés, versions, fusion, corrections), écrit par le
code à partir de compteurs, jamais par le modèle. Aucun appel de plus : 7 générations au plus, fin à t0 + 240 s
(fonction Vercel : 300 s).

**Drapeau Auto de `doc_research` : pas encore basculé.** Protocole : `scripts/agent_study_eval.py` (serveur réel,
4 demandes d'étude, Mode Agent Activé contre Désactivé, au plus 25 générations en tout), noté à la main sur 4 critères
de 0 à 2 : fidélité (aucun chiffre ni affirmation absent des sources lues ; un chiffre inventé donne 0), complétude
(tableau, recommandation, tendances ou risques demandés), sources (au moins 2 sources distinctes citées [n] et
listées), structure (sections titrées, tableau quand une comparaison est demandée). Le drapeau ne passe à « oui » que
si l'équipe gagne d'au moins 1 point sur 8 en moyenne, sans jamais perdre en fidélité, en moins de 240 s. Le
23/11/2026, l'endpoint a répondu 503 puis « endpoint in error » pendant plus de 45 minutes : 0 génération faite,
aucun chiffre mesuré, le drapeau reste « non » (Activé lance la recette ; Auto reste en mode simple pour ces demandes,
d'où les 3 « MISS » de la famille `agent` du banc).

**Limites.** 4 générations en même temps, 7 par demande (5 pour `generic`), 2 versions, 3 pages lues (4 Ko d'extrait
chacune, 12 Ko au total), fin à t0 + 240 s (brief 90 s, versions avant t0 + 190 s, correction seulement s'il reste
plus de 45 s, 20 s réservées au fichier). Si le réveil de l'endpoint a pris plus de 120 s : une seule version, pas de
correction. Les pages sont lues une à une (l'analyse HTML a fait planter le processus en parallèle) ; les recherches
partent en parallèle.

**Repli.** Aucun fait vérifié, aucune version valide ou une exception : `Agent.run` reprend avec le brief (faits,
sources, actions) s'il reste du temps, sinon Bird dit honnêtement qu'il ne peut pas plutôt que d'inventer des
chiffres. « Revenir au mode simple » arrête l'équipe et renvoie la même demande avec `agent: "off"`, pour cette
demande seulement.

**Confirmation.** Seule l'étape de création peut s'arrêter sur une confirmation (`guard.gate`). Une page signalée
n'entache la demande que si son texte a été donné à un modèle. Le jeton signé porte `{k: "crew", tool, args, sources,
caveats, usage, answer_ctx, carry}` (24 Ko au plus) ; à la reprise, rien n'est régénéré.

**Énergie.** Les jetons sont additionnés exactement, et l'estimation par défaut part de ces jetons. Pour l'estimation
puissance × temps (sur demande seulement), le temps GPU est l'union des intervalles des appels
(`meter.report(busy_seconds_override=…)`), pas leur somme : des appels en parallèle partagent le même lot. L'événement `usage` gagne `agents` (par rôle), `gpu_seconds_union` et `busy_seconds_sum` (borne haute).

**Événements SSE** (en plus des existants) : `agent_start {recipe, reason, mode, forced, lanes[{id, role, label,
group}], budget}`, `agent_step {id, role, phase, status, label, progress, tokens, seconds, detail, score, chosen}`,
`agent_done {recipe, ok, chosen, calls, seconds, gpu_seconds_union, caveats, reason, fallback}`. Les étapes d'outil de
l'équipe portent `agent` (l'identifiant de la voie) et s'affichent dans leur voie.

**Démo.** `scripts/serve.py --demo` joue une équipe scriptée sur « présentation … chiffres … depuis 2019 »,
étiquetée « scénario de démonstration ». Test navigateur : `node tests/e2e/agent_mode.spec.js` (serveur démo sur
le port 9071 ; iPhone 14 et 1440 × 900, clair et sombre).

**Essais réels (22/11/2026, 8 générations).** Présentation « télétravail depuis 2019 » : 4 générations, 21,6 s,
union GPU 19,6 s contre 33,8 s de somme ; 2 faits vérifiés sur 1 page Wikipédia (2 recherches sur 3 en 429). Comparaison
des 3 offres de maintenance + mail : 4 générations, 26,7 s, verdict juste (InfoServ Rhône, 19 400 € la 1re année, seule
offre sous 4 h et dans le budget), union 26,6 s contre 51,1 s. Restent à faire : l'évaluation à l'aveugle de la
section 9 de la spécification (12 tâches, 60 requêtes) qui doit confirmer ou éteindre chaque drapeau Auto ; les
coûts d'une offre plafonnée (« 16 € par poste au-delà de 90 ») restent mal décrits par l'analyste (15 672 € au lieu
de 15 480 €), sans changer le verdict ; les touches de cache de préfixe ne sont pas vérifiables (l'endpoint ne
renvoie pas `cached_tokens`).

### 11 bis. Mode Agent, vague 2 : plan modifiable, consignes, vérifications, tâches longues, livrables

Modules : `birds/harness/crew_plan.py` (plan typé, consignes typées, file des consignes), `crew_canvas.py` (adaptateur
Canevas), `crew_checks.ledger` / `renumber` / `autocite` / `near_duplicate`, `birds/web/crew_web.py` (déroulé web),
`static/agents.js` (carte de plan, activité, carte « Vérifications faites », « Livrables »).

**Plan avant lancement.** L'application envoie `agent_flow: "plan"` : quand `crew.decide()` choisit une équipe, le
serveur ne génère rien et renvoie `agent_plan {plan, token, auto_start, mode, reason}` (jeton signé, lié à la
conversation). Le plan est construit en code : étapes de la recette, livrable, public (Grand public / Décideurs /
Experts), longueur (Courte / Standard / Approfondie), nombre de diapositives (3 à 12), sections à couvrir (8 au plus,
80 caractères), sites à privilégier ou exclure (noms de domaine validés), accent (100 caractères). « Modifier » ne
change que ces champs ; le serveur revalide chaque valeur (`crew_plan.apply_edits`) et les rend dans le brief commun
par des gabarits (« Public : décideurs (l'essentiel d'abord…) »), jamais le texte brut comme instruction. Les
sections deviennent des points vérifiés comme les autres. En Auto, tout plan part après 5 s (compte à rebours
visible, « Modifier » l'arrête) : Auto ne bloque jamais, comme avant la carte de plan ; la confiance (haute à partir
de 3 signaux de charge) est notée sur le plan, pas dans le délai. Activé attend « Lancer » ; « Répondre sans
l'équipe » renvoie la demande en mode simple. Un client API sans `agent_flow` lance l'équipe aussitôt, comme avant.

**Consignes en cours de route.** « Ajouter une consigne » : `POST /api/agent/note {run, kind, value}` avec un type
parmi exclure un site, privilégier un site, public, longueur, ajouter une section, mettre l'accent sur. La consigne
part dans la file de la voie (`crew_plan.REGISTRY`, en mémoire du processus, 15 min au plus) et l'équipe la prend
entre deux générations (avant la recherche, avant la lecture, avant les versions, avant la correction) : un site
exclu n'est plus lu, et une page déjà lue sort du brief (faits, extraits, citations) ; une consigne d'écriture
arrivée après les versions passe par la correction si elle peut encore tourner ; sinon, et toujours au moment du
fichier, elle est dite « trop tard pour ce livrable ». Chaque consigne est acquittée (`agent_note {id, status:
applied|late, stage}`). Sur Vercel, une autre instance peut recevoir la consigne : `delivered: false`, le navigateur
la joint à la tranche suivante (`agent_notes`). « Arrêter » reste visible ; l'arrêt efface le point de reprise.

**Activité en direct.** Repliée, une ligne au présent (« Lit 3 pages · 0:42 », « Rédige 2 versions en
parallèle »), tirée des voies et des étapes d'outils, jamais du modèle ; dépliée, le plan avec l'étape en cours, les
sous-questions de la recherche, les sites lus en puces qui arrivent, les voies, les consignes. À la fin, une ligne
au passé (« Équipe : 5 agents · 3 pages lues · 14 chiffres vérifiés · 2 versions · 48 s ») et « Ce que l'équipe a
fait » replié.

**« Vérifications faites ».** `agent_checks` : chaque chiffre du livrable, titres et intertitres compris, avec son
origine (la page qu'il cite et la ligne de cette page, votre texte, un calcul du harnais), les passages retirés faute
de source, les chiffres à relire, les actions d'un compte rendu vérifiées ligne par ligne. « Vérifié » demande le
chiffre écrit tel quel sur la page (`on_page`) : un chiffre seulement déduit de deux autres (37 depuis 40 et 3) est
« à vérifier » (`why: derived`), sauf s'il vient d'un calcul du harnais ; une phrase qui cite [n] est jugée sur la
page n seule (`why: cited` si n ne contient pas le chiffre, jamais une autre page à sa place) ; `why: claim` quand la
page contient le chiffre mais pas l'essentiel de la phrase. Un chiffre non sourcé dans un titre en est retiré
(`drop_figures`), comme d'une puce. Calculé par `crew_checks.ledger` à partir des contrôles déjà faits, sans modèle.

**Qualité de l'équipe.** La recherche est planifiée par le modèle : une génération courte (`plan_search`, 260
jetons) découpe la demande en 3 sous-questions avec chacune sa requête ; le code garde une requête de 2 à 10 mots,
sans URL ni opérateur, qui reprend un mot de la demande, sans doublon, et complète avec les requêtes fixes. Pages
lues : sites privilégiés, puis sources officielles, puis l'ordre du moteur ; forums, réseaux sociaux et vidéo en
dernier ; un texte quasi identique sur un autre site (Jaccard des 6-grammes ≥ 0,7) compte une fois. Citations
cohérentes : numérotées dans l'ordre où le livrable les cite (le fichier ne liste que les sources citées), et un
chiffre écrit sans [n] reçoit le numéro de la page où il est écrit tel quel (`autocite` ; jamais pour un chiffre
seulement déductible de la page ; vos propres chiffres et les tableaux restent tels quels).

**Tâches longues en tranches.** Après le brief, si l'écriture ne tient plus dans la requête (moins de 110 s) ou si le
plan est « Approfondie » (5 pages lues au lieu de 3, 20 Ko d'extraits), le serveur s'arrête et envoie
`agent_slice {token, auto: true}` : état signé (brief, traces, usage, voies, consignes), porté par le navigateur,
qui relance aussitôt avec `agent_slice`. Rien n'est relu ni régénéré ; le budget de générations est cumulé, temps et
énergie aussi. Un point de reprise part après le brief : `auto: false` quand l'écriture suit dans la même requête,
l'état de la tranche suivante lui-même pour une tâche longue. Il est gardé avec la conversation (avec son `exp`), et
après un rechargement ou une coupure « Reprendre la tâche » repart de la rédaction (jeton valable 15 min) ; il est
effacé à la fin réussie de la tâche, à l'arrêt ou à expiration. Un jeton de plan ou de tranche ne tourne qu'une fois
à la fois et plus après une fin normale (409 `agent_state_used`, en mémoire du processus : au mieux sur plusieurs
instances) ; une requête coupée le libère pour « Reprendre ». Fin de tâche onglet caché : « ✓ » dans le titre, et une notification si l'utilisateur l'a autorisée (« M'avertir
à la fin »).

**Agents qui construisent.** Pour une présentation ou un document, si le Canevas (`birds.canvas`) est installé et
`BIRD_CREW_CANVAS` ≠ 0, le livrable vérifié est écrit dans son modèle de document section par section
(`{"type": "canvas", "phase": "stream"|"final"}`, fonctions publiques `convert.from_tool`, `turn.finish_doc`,
`turn.new_aid`), et le fichier est créé comme avant. Sans Canevas (`BIRD_CREW_CANVAS=0` ou module absent), le chemin du fichier
reste seul. `agent_deliverable` décrit le livrable ; « Livrables » (barre du haut) liste tous les fichiers de la
conversation, du plus récent au plus ancien, avec « Voir dans la conversation » et le téléchargement.

**Mesure live (27/11/2026, Bird S 4B, SearXNG, `scripts/agent_study_eval.py --set=all`, Mode Agent forcé, même
client, avant = commit `d2899c1`, après = cette branche ; 1 passage par demande, une confirmation acceptée comme le
ferait l'utilisateur).** Livrable produit, sections (hors Sources), citations valides ([n] présents et tous dans la
liste des sources), phrases chiffrées citées ou tirées du texte collé, temps total :

| Demande                        | Avant                                   | Après                            |
| ------------------------------ | --------------------------------------- | -------------------------------- |
| Étude comparative CRM          | oui · 4 sections · valides · 1/2 · 33 s | oui · 5 · valides · 1/1 · 38 s   |
| Veille IA générative           | oui · 4 · **non** · 3/3 · 35 s          | oui · 5 · valides · 5/5 · 50 s   |
| Rapport transition énergétique | oui · 5 · valides · 4/4 · 33 s          | oui · 5 · valides · 6/6 · 30 s ¹ |
| Benchmark visioconférence      | oui · 5 · valides · 0/0 · 38 s          | oui · 7 · valides · 0/0 · 44 s ¹ |
| Diapos télétravail             | oui · 6 · valides · 4/4 · 24 s          | oui · 6 · valides · 4/4 · 28 s   |
| Diapos véhicules électriques   | oui · 6 · valides · 2/2 · 28 s          | oui · 6 · valides · 3/3 · 33 s   |
| 3 offres + mail                | oui · 1 · valides · 2/3 · 12 s          | oui · 1 · valides · 3/4 · 12 s   |
| Compte rendu + actions         | oui · 9 · valides · 4/4 · 15 s          | oui · 6 · valides · 3/3 · 24 s   |

¹ Passage du code d'avant `autocite` (même recherche) : au second passage complet, SearXNG renvoyait 0 résultat
(« google cse : Suspended: too many requests », duckduckgo en timeout) pour ces 4 demandes, ce qui ne mesure pas
l'équipe.

Ce qui change : la veille IA générative avait des citations invalides et passe à valides ; les requêtes ne sont plus
la phrase de l'utilisateur plus « tendances » (« l'IA générative en entreprise en 2026 : tendances, chiffres, risques
tendances ») mais des sous-questions (« marché IA générative entreprise 2026 chiffres », « tendances IA générative
entreprise 2026 ») ; diapos véhicules électriques : 2 sources officielles au lieu d'1 ; la carte de vérification
compte 2 à 15 chiffres vérifiés par livrable, 0 retiré, 0 à vérifier. Coût : + 1 génération (le plan de recherche),

- 3 à 15 s sur les demandes recherchées. Le compte rendu est passé de 9 à 6 sections et de 15 à 24 s sur un passage
  unique : à confirmer sur plusieurs passages (la recette ne change pas, seule la variance du modèle joue). Le plan de
  recherche n'a pas toujours été valide (CRM, visioconférence : requêtes fixes gardées).

Essais du déroulé complet (même jour) : carte de plan puis « Lancer » avec une consigne « Ajouter une section : Ce qui
change pour les managers » envoyée 1 s après le départ : appliquée avant la lecture, le livrable a la section (le 4B
l'a déclinée sur 3 diapositives). Rapport « Approfondie » + « Décideurs » : 2 requêtes (tranche de recherche, puis
écriture), 110 s, 6 sections dont « Synthèse pour les décideurs » ; aucun [n] écrit par le modèle, d'où `autocite`
(test dédié ; pas de nouveau passage live après ce correctif, faute de recherche disponible).
Banc des déclenchements : 875/875 (inchangé, `crew.decide()` n'a pas bougé).

**Événements SSE (vague 2)** : `agent_plan`, `agent_note`, `agent_checks {verified_n, removed_n, review_n, items[{value,
sentence, status, origin, n, line, site}], actions, sources}`, `agent_slice {token, auto, slice, run}`,
`agent_deliverable {tool, title, file, parts, canvas}`, `canvas` (si Canevas) ; `agent_start` gagne `run`, `plan`,
`slice` ; `agent_step` du chercheur gagne `questions`.

**Tests.** `tests/test_crew_w2.py` (plan typé et retouches, consignes appliquées / trop tard, site exclu en cours de
route, plan de recherche validé, sources officielles et doublons, carte de vérification, tranches et reprise, Canevas
simulé et absent, déroulé web complet, jetons falsifiés refusés), `tests/js/agents.test.mjs`, et
`scripts/agent_ui_smoke.js wave2 autoStart` (démo, 360 et 1280 px, clair et sombre).

## 12. Routeur piloté par le modèle

**Principe.** Avant la génération principale, Bird décide lui-même des modules du tour en **un appel court**
(≤ 80 jetons, température 0) : `{"modules":[{"tool":"get_weather","args":{"place":"Lyon","day":"demain"}}],
"agent":"off","needs_web":false}`. Une seule source de vérité, `birds/harness/catalog.py` : nom, ligne FR/EN, petit
schéma d'arguments et exemples de chaque module (météo, lieux, société, devises, horloge, événement, images,
graphique, et les indices bureautique / recherche / données). Le prompt est le catalogue (statique, en préfixe :
le cache de vLLM le réutilise), des exemples fixes, puis le tour : contexte du tour précédent (mémo du serveur,
jamais le texte du modèle), **indices** des analyseurs regex (qui peuvent se tromper) et les mots de l'utilisateur.
La sortie est contrainte par schéma quand l'endpoint le permet (`structured_outputs: {json}` sur vLLM ≥ 0.10,
détecté une fois par sonde et mis en cache), sinon réparée et validée. Chaque argument est vérifié
(`catalog.check_args`) et **ancré** : écrit dans les mots de l'utilisateur ou dans le contexte du tour précédent.

**Rôle des règles écrites à la main** (`intents.py`, `clock.py`, `when.py`) : indices dans le prompt ; **repli**
quand le routeur est absent, trop lent (budget 3 s, `BIRD_ROUTER_BUDGET_S`) ou illisible ; **veto** seulement pour
les familles de faux déclenchements connues du banc (« météo des marchés », « charte graphique », « image de
marque », « heures de pointe »…), et seulement si l'analyseur de la famille ne se déclenche pas lui-même.

**Réglage** `BIRD_ROUTER` : `model` (le routeur décide seul), `hybrid` (le routeur décide, et un appel sûr d'un
analyseur d'une famille que le routeur a laissée de côté est ajouté, sauf s'il ne vient que d'un texte collé), `regex` (aucun appel : comportement
d'avant), `auto` (défaut) = **`hybrid`** pour un endpoint distant, `regex` pour un client local ou scripté.
Journaux : métadonnées seulement (outils, noms d'arguments, durée, source, repli, veto), jamais le texte.
Le champ `agent` de la décision est mesuré mais ne pilote pas encore le mode Agent (qui reste `crew.decide`).

**Mesure réelle (27/11/2026, endpoint vLLM 0.32, Bird S 4B, `structured_outputs` détecté).**
`scripts/router_eval.py --per-class 15` : 389 appels, au plus 15 exemples tirés (graine 0) par famille du banc et
par classe oui/non ; l'hybride est noté sur le même appel. Résumé : `docs/measures/router-eval-2026-11-27.json`.

| Famille           | n   | routeur seul (exact. / préc. / rappel) | hybride               | regex                 |
| ----------------- | --- | -------------------------------------- | --------------------- | --------------------- |
| weather           | 30  | 1,000 / 1,000 / 1,000                  | 1,000 / 1,000 / 1,000 | 1,000 / 1,000 / 1,000 |
| maps              | 22  | 0,955 / 1,000 / 0,933                  | 0,955 / 1,000 / 0,933 | 0,955 / 1,000 / 0,933 |
| maps+             | 30  | 0,967 / 1,000 / 0,933                  | 1,000 / 1,000 / 1,000 | 1,000 / 1,000 / 1,000 |
| company_fx        | 30  | 0,933 / 0,933 / 0,933                  | 0,967 / 0,938 / 1,000 | 1,000 / 1,000 / 1,000 |
| clock             | 29  | 0,931 / 0,882 / 1,000                  | 0,931 / 0,882 / 1,000 | 0,931 / 0,882 / 1,000 |
| events            | 30  | 1,000 / 1,000 / 1,000                  | 1,000 / 1,000 / 1,000 | 0,967 / 1,000 / 0,933 |
| images            | 30  | 1,000 / 1,000 / 1,000                  | 1,000 / 1,000 / 1,000 | 1,000 / 1,000 / 1,000 |
| charts            | 21  | 0,952 / 1,000 / 0,933                  | 0,952 / 1,000 / 0,933 | 0,762 / 1,000 / 0,667 |
| charts+           | 30  | 0,967 / 1,000 / 0,933                  | 1,000 / 1,000 / 1,000 | 1,000 / 1,000 / 1,000 |
| chart_howto       | 11  | 1,000 / – / –                          | 1,000 / – / –         | 1,000 / – / –         |
| followups         | 30  | 0,933 / 1,000 / 0,867                  | 0,933 / 1,000 / 0,867 | 1,000 / 1,000 / 1,000 |
| realistic         | 30  | 1,000 / 1,000 / 1,000                  | 1,000 / 1,000 / 1,000 | 1,000 / 1,000 / 1,000 |
| **modules (323)** |     | **0,969**                              | **0,978**             | **0,972**             |
| agent             | 11  | 1,000 / 1,000 / 1,000                  | idem                  | 0,727 / 1,000 / 0,500 |
| office_agent      | 30  | 0,867 / 0,824 / 0,933                  | idem                  | 1,000 / 1,000 / 1,000 |
| agent_study       | 25  | 0,640 / 0,526 / 1,000                  | idem                  | 0,600 / – / 0,000     |

Latence d'un appel : **p50 0,67 s, p95 0,89 s** (≈ 830 jetons de prompt, ≈ 50 de sortie). JSON invalide : 0,3 %
(1 sur 389, repli sur les analyseurs). Veto appliqué 11 fois. Le routeur seul a raison là où les regex se trompent
18 fois, l'inverse 19 fois : les erreurs se compensent, d'où le choix de **`hybrid` par défaut** (0,978 contre
0,972 pour les regex et 0,969 pour le routeur seul sur les familles de modules, pour 0,67 s par tour). Erreurs
restantes du routeur : deux reprises (« et en yens » sans le montant, « et à New York ? » qui garde Tokyo), « trouve
un créneau pour une réunion à Lyon » pris pour l'horloge (regex aussi), « montre-moi sur une carte les agences de
Lyon, Marseille et Lille » manqué (regex aussi), et surtout `agent: "on"` pour des documents internes (« rapport
d'incident », « note de synthèse sur la réunion d'hier ») : 12 faux positifs sur 23 erreurs, raison pour laquelle le
champ `agent` ne pilote rien pour l'instant. Lecture franche : le banc a servi à régler les regex, il les avantage ;
la capacité du routeur à généraliser à des tournures nouvelles se mesure sur `eval.jsonl` de `build_tools_mix.py`
(gabarits retenus), pas encore fait en réel. Correctif trouvé pendant la mesure : la sonde de sortie structurée
demandait 16 jetons, vLLM 0.32 répond `{\n  "probe": …\n}` en 20 et la sonde concluait « non pris en charge »
(`PROBE_TOKENS = 40`).

**Dans l'application** (même jour, `scripts/serve.py` port 9335, `BIRD_ROUTER` par défaut, 360 px et 1 280 px, clair
et sombre, 8 tours) : « il fera quel temps demain du côté de Strasbourg ? », que les regex **ne voient pas**
(`hint_tools: []`), est routé vers `get_weather {place, day}` (0,85 à 1,16 s) et la fiche météo s'affiche ; « fais-moi
la météo des marchés » ne déclenche aucun module (`needs_web: true`, 0,51 à 0,55 s), Bird cherche et cite sa source.
Aucune requête vers un tiers, aucune erreur CSP, pas de défilement horizontal.

**Données ouvertes (28/11/2026).** Six modules de plus au catalogue (`work_calendar`, `lookup_entity`, `get_statistics`,
`find_tenders`, `find_papers`, `find_commune`, famille `opendata`), ancrage et veto dans `opendata_route.py`, analyseurs
`opendata_intents.py` en indices et en repli ; catalogue 598 → 918 jetons. Mesure réelle avant / après (15 demandes,
`router_eval.py --without-family opendata` pour l'avant) et règles des clients : `docs/OPENDATA.md`.

**Texte collé : le modèle n'est plus contredit par les regex (27/11/2026).** En `hybrid`, un appel d'analyseur d'une
famille que le routeur laissait de côté était toujours rajouté : « Résume ce mail : « … Météo à Lyon demain : pluie… »
» relançait la fiche météo que le modèle avait, à raison, écartée. Désormais, pour une tâche sur un texte fourni
(résume, corrige, traduis, reformule, analyse… suivi d'une citation ou de deux-points, `router.own_words`), seuls les
appels que les analyseurs trouvent **dans la consigne elle-même** sont rajoutés (`merge(model, base, own)`), et le
veto écarte un appel du routeur dont les arguments ne figurent que dans le texte collé (« only in the pasted text »).
Nouvelle famille `pasted` dans `router_data.py` (8 « non », 3 « oui » : une consigne qui demande aussi un module) ;
elle reste hors du banc des déclenchements, car les regex s'y trompent (connu, non corrigé côté regex).
Mesure réelle, même graine (`--per-class 15 --seed 0`, 400 appels, résumé `docs/measures/router-eval-2026-11-27-pasted.json`) :

| Jeu                                     | routeur seul                | hybride (nouveau) | hybride (ancien) | regex |
| --------------------------------------- | --------------------------- | ----------------- | ---------------- | ----- |
| `pasted` (11)                           | 1,000 (0,545 avant le veto) | **1,000**         | 0,273            | 0,273 |
| familles de modules hors `pasted` (323) | 0,966                       | 0,975             | 0,975            | 0,972 |
| familles de modules (334)               | 0,967                       | **0,976**         | 0,952            | 0,949 |

Hors texte collé, rien ne change (mêmes décisions ; écart de 0,003 avec la mesure précédente : une reprise « et en
livres ? » sans montant, bruit du tirage). Latence p50 0,64 s, p95 0,84 s ; JSON invalide 0,3 %.

**Légendes et tableaux (27/11/2026).** Vus dans l'application avec le routeur : « rédige la légende d'une photo de la
tour Eiffel » lançait une recherche d'images, « mets en forme ce tableau : Paris 12, Lyon 8, Marseille 5 » dessinait un
graphique. Six tournures (FR/EN) rejoignent le banc comme négatifs (`IMAGES_NO`, `CHART_NO2` : 872/875 → 878/881) et
`build_tools_mix.py` comme négatifs du routeur (gabarits `nt16`, `nt17`, `nte2`, `nte3`, plus `nt18` pour le texte
collé). En attendant l'entraînement, le veto connaît deux familles de plus : légende / texte alternatif pour les
images, tableau nommé sans mot de graphique pour `make_chart` (« tableau de bord » exclu). Réel, routeur sur les six
négatifs : 3 faux déclenchements avant, 0 après ; les deux positifs témoins restent servis.

**Ancrage des nombres et des types de lieux.** Un nombre est comparé en entier (`intents.parse_amount`), jamais comme
morceau d'un autre : 20 n'est plus « dans » « 2025 », ni « 202 » dans « 2021 » ; un SIREN doit être écrit d'un seul
tenant. Un type de lieu (`pharmacy`) n'est ancré que par ce même type dans les mots (« un restaurant » n'ancre plus
une pharmacie).

**Dans l'application** (même jour, port 9337, `BIRD_ROUTER` par défaut, 360 px et 1 280 px, clair et sombre, 12 tours) :
« mets en forme ce tableau : Paris 12, Lyon 8, Marseille 5 » donne un tableau, aucun graphique (veto `make_chart`) ;
« rédige la légende d'une photo de la tour Eiffel » donne une réponse écrite, aucune bande d'images (veto `images`) ;
« Résume ce mail : « … Météo à Lyon demain… » » donne le résumé sans fiche météo (`hint_tools` `get_weather`, non
rajouté). Aucun widget, aucune requête vers un tiers, aucune erreur CSP, pas de défilement horizontal.

### Apprentissage natif des modules

`scripts/build_tools_mix.py --out out/tools_mix` prépare (sans lancer) un jeu au format exact du mélange
d'entraînement (`birds/schema.py`, `train.jsonl` / `eval.jsonl` lus par `jobs/bird_job.py`) :

- `router` : le prompt exact du routeur (`router.messages`) et la décision en un seul tour assistant, positifs et
  **négatifs** (`{"modules":[]}` : faux déclenchements, demandes bureautiques, conversation) ; les indices sont ceux
  des analyseurs, parfois faux, parfois retirés, pour que le modèle apprenne à les corriger ;
- `tool_call_extra` : le prompt système de Bird, les outils (bloc entraîné puis `EXTRA_TOOLS`), la demande et l'appel
  natif de `get_weather` / `find_places` / `find_company` / `convert_currency` / `web_search` (images) / `make_chart` ;
- `eval.jsonl` : gabarits **retenus en entier** (12 %, jamais vus à l'entraînement) ; `bench_heldout.jsonl` : toutes
  les tournures du banc, exclues de `train` ; `stats.json`.

Sortie mesurée (graine 0, 8,5 s) : train 5 207 enregistrements (3 205 routeur dont 739 négatifs et 172 reprises,
2 002 appels natifs ; 86 % FR), eval 517, bench retenu 875 ; 1 235 doublons, 92 recoupements avec le banc et 77
étiquettes rejetées par les contrôles. Le gisement des gabarits plafonne à ≈ 3 200 décisions : `--n` au-delà ne
change rien. Taille comptée avec le vrai tokenizer : **7,15 M jetons** en train (dont 170 k de cible), 0,69 M en eval.

**Coût et durée attendus.** La passe v1 a tenu ≈ 2 000 jetons/s (`out/curves/bird-v1.log` : 1 338 pas, 325 min,
1,78 kWh). Au même réglage (LoRA r 32, `--batch-tokens 8192`, `--grad-accum 4`, 1 époque) : **≈ 1 h** de calcul
pour le jeu seul (7,15 M jetons), **≈ 2 h** avec un rappel du mélange v1 à parts égales (recommandé contre l'oubli :
≈ 5 000 enregistrements tirés de `out/mix_v1/train.jsonl`), plus ≈ 10 min de chargement et d'évaluation ; énergie
≈ 0,33 kWh par heure de calcul (même mesure). Coût : la durée × le tarif horaire publié de la machine du job v1 (même
`--flavor` que `scripts/launch.py`), soit quelques dollars ; aucun prix n'est repris ici. Ensuite : `router_eval.py`
sur `bench_heldout` et `eval.jsonl`, et banc complet, avant/après, chiffres notés ici. À valider d'abord par un essai
court (`--max-steps 50`).

## 13. Entre les actions : plan de tâche, réparations, mémoire des résultats

Code : `birds/harness/plan.py`, `repair.py`, `facts.py` (branchés dans `agent.py`) · tests : `tests/test_task_plan.py`,
`tests/scenarios/` · navigateur : `tests/e2e/plan_checklist.spec.js` · évaluation réelle : `scripts/harness_eval.py`.

Un modèle de 4 Md enchaîne mal les demandes en plusieurs étapes : il fait le tableau et oublie les totaux et le
mail, répond avant d'avoir lu la pièce jointe, appelle `google_search` ou `read_file(file=…)`, écrit l'appel en
JSON, arrondit 1 284,37 € en « environ 1 284 € », répond en anglais à une question en français. Le harnais porte
cette expérience, sans appel de modèle supplémentaire tant que rien ne manque, et au plus **un** rappel.

**Plan de tâche** (`plan.extract`, mots de l'utilisateur seulement) : liste des livrables demandés — tableau,
totaux, mail, présentation, document, tableur, graphique, synthèse, comparaison, recherche web, lecture de la page
donnée, lecture du fichier joint — dans l'ordre de la demande. Un nom ne compte que précédé d'un verbe de
fabrication ou d'un article indéfini (« prépare un mail », « et un tableur ») ; « résume ce mail », « d'après le
tableau », « crée un tableur avec les colonnes nom, prénom, email », « envoyer le compte rendu » n'en sont pas.
Le plan n'est **actif** qu'à partir de deux éléments : une note courte s'ajoute au message (« cette demande
comporte 3 éléments : 1. tableau ; 2. totaux ; 3. mail »), une ligne « [Bird checklist …] » suit le dernier
résultat de chaque étape, cochée d'après ce qui s'est réellement passé (outil réussi, texte de la réponse et des
fichiers). Une demande ordinaire garde son invite octet pour octet (testé). Deux éléments valent même seuls,
parce que répondre sans eux, c'est répondre avant le résultat : lire un fichier joint **dans ce tour** (pas un
fichier joint plus tôt, que l'application renvoie à chaque requête), et une recherche explicite : « cherche … » à
l'impératif en tête de proposition, « sur internet / en ligne », « fais une recherche » (satisfaite aussi par un
outil de fiche : « cherche un garage à Versailles ») ; jamais « je cherche à comprendre », « je recherche un
stagiaire ». L'article doit gouverner le livrable : « une formule Excel », « une macro Excel » ne demandent pas de
tableur, une question « comment faire un tableau croisé » ne demande aucun fichier. Un lien n'est une page à lire
que si la demande le dit (« lis / résume / que dit cette page », ou un lien seul) ; un lien à insérer (lien
d'inscription, signature) est du contenu, et la lecture d'un lien n'est vérifiée que dans un plan actif. Banc de
déclenchement : aucune des 52 demandes de bureau ordinaires n'active de plan ; 936/939 (les 3 mêmes manques).

**Vérification finale** (une fois par requête, avant d'accepter la réponse) : élément manquant, fichier joint non
lu, chiffres clés absents, mauvaise langue → **un seul** rappel qui liste tout (« Not done yet… mail: call
draft_email ; totaux: write the totals with their exact figures from the results: Total HT : 250,00 € ; … »).
Pas après une question de clarification, ni pour un graphique quand un fichier a été produit. Si le modèle ne
complète pas, le plan final dit ce qui manque (`Run.plan.partial`, `missing`) : l'interface affiche « Partiellement
fait : mail manque. », et le mémo du tour garde « reste à faire : mail ». La réponse donnée avant un rappel de
livrable (« Voici le tableau : … ») est gardée devant la nouvelle ; jamais après un rappel de lecture, de recherche,
de chiffres ou de langue (c'était elle le problème), ni quand la nouvelle réponse la reprend déjà (mêmes lignes de
tableau au séparateur près, ou l'essentiel de ses mots) ; une phrase antérieure qui refusait le livrable ensuite
fait (« je ne peux pas envoyer de mail… ») est retirée.

**Chiffres clés** (`facts.key_figures`) : lignes qui commencent par un libellé de total (Total HT/TTC, TVA, montant,
net à payer…), dernier montant de la ligne (« TVA 20 % : 50,00 € » donne 50,00 €). Vérifiés seulement si la
demande parle de totaux, montants ou TVA, et seulement ceux qu'elle nomme (« le total TTC » : pas la TVA). Sources :
résultats d'outils du tour et messages de l'utilisateur et de l'historique (la facture d'un tour précédent).
**Langue** : réponse d'au moins 40 lettres dont les mots courants sont au moins 3 fois plus ceux de l'autre langue
(code, citations, liens, tableaux et notes entre crochets ignorés). Pas de vérification quand la demande demande
une traduction ou une autre langue (« traduis en anglais », « réponds en anglais à ce client », « write it in
French »).

**Réparations** (`repair.py`, notées sur l'étape comme celles de `coerce.py`) : appel au format JSON
(`<tool_call>{"name", "arguments"}</tool_call>` suivi de texte), JSON nu ou en bloc de code dans la prose,
`read_file(path="x")` ; seulement pour un outil proposé à ce tour, et seulement quand la sortie _est_ l'appel (en
tête, après au plus une courte ligne ; jamais dans un exemple de code, jamais depuis une ligne `search()` ou
`plot()` générique). Quand la demande porte sur du code ou un exemple (`repair.CODE_ASK`), ou après une injection
repérée dans le tour, seule la balise `<tool_call>` est lue : une page qui fait recopier un appel JSON au modèle
n'obtient ni `read_page` ni `web_search`. Une phrase qui cite un outil n'est jamais exécutée. Noms inventés (`google_search`, `send_email`, `create_presentation`, `functions.read_file`) ; noms
d'arguments (`q`, `link`, `file`, `recipient`, `headers`, `data`, `titre`…) ; objet enveloppe `{"arguments": …}` ;
ton français (« formel ») ; objet de mail absent (première ligne utile du corps) ; requête vide (les mots de
l'utilisateur) ; `https://` ajouté ; chemin d'un fichier joint mal écrit (même nom dans un autre dossier, ou
orthographe proche et unique). Un fichier introuvable : l'erreur liste les fichiers présents.

**Mémoire des résultats** : une note par résultat (`Run.notes` : « read_file « facture.jpg »: 412 characters read;
figures: Total HT : 250,00 € ; … »). Rappelée quand le modèle répète un appel (comparé à la casse et aux espaces
près), et dans la dernière chance après une boucle ratée ; les totaux lus vont dans le mémo du tour (« chiffres lus :
… »), donc « envoie ces totaux par mail » les retrouve au tour suivant, et dans le résumé des tours retirés.

**Interface** : `birds/web/static/plan.js`. Événements `plan {items:[{kind,label,status}], done, total, final,
partial?, missing?}` et `answer.plan`. Liste compacte repliable (pastilles cochées), ouverte pendant le tour, repliée
quand tout est fait, ouverte avec la ligne « Partiellement fait » sinon ; chaque élément coché est lu par la zone
`aria-live` (« Fait : présentation »). Démo : « Prépare une présentation … et un mail … » (port 9243 dans
`tests/e2e/plan_checklist.spec.js`).

**Mesure** (suite de scénarios, `python -m tests.scenarios.runner`, modèle scripté qui reproduit les erreurs d'un
4B et réagit à ce que le harnais lui rend ; « avant » = e23b517 avec la même suite) :

| famille                               | scénarios | avant  | après  | contrôles avant / après |
| ------------------------------------- | --------- | ------ | ------ | ----------------------- |
| OCR → tableau → totaux → mail         | 7         | 1      | 7      | 28/38 → 39/39           |
| recherche → comparaison → graphique   | 8         | 3      | 8      | 36/43 → 43/43           |
| fichier → synthèse → présentation     | 8         | 2      | 8      | 34/45 → 45/45           |
| plusieurs livrables                   | 7         | 2      | 7      | 30/37 → 39/39           |
| relances sur des résultats antérieurs | 6         | 2      | 6      | 22/31 → 31/31           |
| erreurs d'outil et reprises           | 7         | 2      | 7      | 21/28 → 26/26           |
| garde-fous (doublons, langue)         | 3         | 2      | 3      | 10/11 → 11/11           |
| demandes ordinaires (témoins)         | 6         | 6      | 6      | 26/26 → 26/26           |
| **total**                             | **52**    | **20** | **52** | **207/259 → 260/260**   |

Générations moyennes 2,38 → 2,65 (le rappel unique, seulement quand il manque quelque chose ; témoins : 1,33 = 1,33).
Limite : la suite a été écrite en même temps que les correctifs, par la même personne ; elle mesure les modes
d'échec connus, pas un modèle réel. L'évaluation réelle (20 tâches, même rubrique, bras `on`/`off`) reste à lancer
quand l'endpoint sera de nouveau disponible : `scripts/harness_eval.py --base-url … --arms on,off`.

**Faux déclenchements corrigés (27/11/2026).** Revue sur le modèle réel : une traduction correcte réécrite en
français, « je cherche à comprendre … » renvoyé vers `web_search`, « une formule Excel » comptée comme tableur,
un lien d'inscription pris pour une page à lire, un `draft_email(...)` d'exemple de code exécuté, un tableau
répété affiché deux fois. Huit scénarios témoins (`ordinary_translate_en`, `ordinary_write_in_french`,
`ordinary_je_cherche`, `ordinary_excel_formula`, `ordinary_mail_with_link`, `ordinary_signature_link`,
`ordinary_code_with_call_line`, `ordinary_json_example`) échouent tous sur 78c0c7d et passent ; suite : 60/60.

**Évaluation réelle** (27/11/2026, endpoint vLLM 0.32, Bird S 4B, `scripts/harness_eval.py`, 1 passage par
tâche, 12 tâches : les 8 témoins ci-dessus, `ordinary_mail`, `ordinary_question`, `ocr_table_totals_mail`,
`multi_slides_mail`). « Avant » = branche de base ccr-f7b26c02-9v78gg (46bb440, sans plan ni réparations), avec la
même suite et la même rubrique ; « après » = cette branche, plan actif.

| bras                 | tâches réussies | contrôles | générations moy. | secondes moy. |
| -------------------- | --------------- | --------- | ---------------- | ------------- |
| avant (base 46bb440) | 5/12            | 51/62     | 1,50             | 3,1           |
| après (w1-harness)   | 7/12            | 54/62     | 1,67             | 3,5           |

Sur les 8 témoins, le harnais n'ajoute plus aucun rappel : mêmes générations qu'avant sur chacun (le surcoût
moyen vient de `multi_slides_mail`, 1 → 3 générations, où le plan fait faire la présentation et le mail que la base
ne faisait pas). Les échecs restants sont du modèle, identiques dans les deux bras : la traduction et l'exemple JSON
appellent `web_search`, « write it in French » produit un document (2 générations), « je cherche à comprendre »
et la signature reçoivent un refus prudent. Un passage par tâche, modèle échantillonné : l'écart avant / après sur
`ocr_table_totals_mail` (TVA 50,00 € absente avant) peut tenir du tirage. Pour les témoins, la rubrique « contient »
est générale (« welcom », « SOMME.SI | SUMIF », « linkedin.com/in/test ») ; la base a été re-notée sur ses réponses
enregistrées après cet assouplissement (aucune génération de plus).

## 14. Recherche approfondie et petits modules (branche `w1-modules`)

### Recherche approfondie, affichage dynamique et complet

Recette `deep_research` (`birds/harness/research.py`, `research_report.py`) sur la machinerie du Mode Agent :

1. **Plan** : la planification de recherche du Mode Agent (`plan_search`, vérifiée par `crew.checked_sub_questions`,
   partagée avec les recettes à livrable) ; chaque sous-question arrive avec sa requête. Le plan modifiable de la
   carte (« sites préférés / exclus ») s'applique aussi à la recherche approfondie.
2. **Recherches et lecture** : requêtes en parallèle, pages lues par lots de 3 (une par site d'abord, sources
   officielles devant, forums derrière), 10 au plus.
3. **Extraction** : 3 extracteurs en parallèle, sortie structurée (`record_claims` : affirmation, citation exacte,
   date, entités, relations), vérifiée en code (citation dans la page, chiffres dans la citation, entités nommées
   dans la page, extrémités des relations dans la citation).
4. **Recoupement en code** : deux affirmations de sites différents qui disent la même chose se recoupent
   (confiance « élevée ») ; même sujet, même année, même unité, chiffres différents : **contradiction** affichée
   telle quelle (confiance « faible » des deux côtés) ; sinon « moyenne » (citation retrouvée, une source).
5. **Rapport** : `write_report` (+ `comparison` optionnelle, gardée seulement si chaque chiffre de chaque case est
   dans une citation vérifiée et chaque option nommée dans une page lue), puis chaque phrase vérifiée contre la
   page qu'elle cite (citation déplacée vers la page qui porte le chiffre, phrase sans source retirée).

Écran : événements `agent_research` (tableau de bord entier, ≤ 14 ko, remplacé à chaque événement) ; le navigateur
affiche les phases, les sous-questions ouvertes / résolues (avec leur requête), les sources qui arrivent (lecture,
retenue, écartée), affirmations vérifiées / recoupées, contradictions et le **graphe relationnel qui grandit**
(mise en page par forces maison, les nœuds déjà placés gardent leur place, liste de repli, flèches au clavier). Sous
la réponse : carte de recherche, graphe, frise, comparaison, et la carte « Rapport de recherche » qui ouvre le
**rapport plein écran** (sommaire qui suit la lecture, citations [n] avec bulle au survol / focus / toucher, Échap,
panneau Sources « Citées / Consultées » en onglets clavier, chiffres clés, frise, comparaison, graphe,
contradictions, niveau de confiance par affirmation). Exports : Word et diapos par le moteur bureautique existant
(`/api/tool`, `make_document` / `make_slides`, sans modèle), PDF par la feuille d'impression du rapport.
Spec e2e : `scripts/research_ui_smoke.js` (démo, 1280 px et 360 px, clair et sombre, aucune requête tierce).

### Mesure en réel (28/11/2026, endpoint Bird S 4B, `scripts/research_live.py`)

Étape modifiée côté modèle : le plan. Avant = planificateur de la recette précédente (`plan_research`, questions et
requêtes écrites à part) ; après = `plan_search` du Mode Agent. Une génération par prompt et par bras, température 0.

| Prompt                                        | Avant : plan valide / sous-q. / requêtes / liées | Après : plan valide / sous-q. / requêtes / liées              |
| --------------------------------------------- | ------------------------------------------------ | ------------------------------------------------------------- |
| filière hydrogène vert en France              | oui / 1 / 4 / 0                                  | oui / 4 / 4 / 4                                               |
| AI Act et PME (« Recherche approfondie : … ») | oui / 3 / 4 / 0                                  | non → défaut (1er passage) ; oui / 4 / 4 / 4 après correctifs |
| European battery industry                     | oui / 5 / 5 / 0                                  | oui / 4 / 4 / 4                                               |
| marché des pompes à chaleur                   | oui / 4 / 5 / 0                                  | oui / 5 / 5 / 5                                               |
| carte des acteurs de l'éolien en mer          | oui / 3 / 4 / 0                                  | oui / 3 / 3 / 3                                               |
| semaine de quatre jours en Europe             | oui / 4 / 5 / 0                                  | oui / 4 / 4 / 4                                               |
| **Total**                                     | 6/6, 20 sous-q., 0 liée à une requête            | 6/6 après correctifs, 24 sous-q., 24 liées                    |

Le bras « avant » ne lie aucune requête à une sous-question : le tableau de bord ne pouvait pas dire quelle question
une page résout. Le premier passage « après » sur l'AI Act a révélé deux défauts corrigés : le sujet gardait le
« : » qui suit « Recherche approfondie », et la vérification partagée des requêtes refusait « France » pour une
demande disant « française » et ignorait les sigles (« AI Act », « PME ») ; comparaison sur 5 lettres et sigles
acceptés (test `test_the_shared_query_check_reads_word_forms_and_acronyms`). Mesuré à nouveau : 4/4 liées.

Course complète en réel : **non vérifiée**. Le 28/11 à 01 h 35 UTC, l'instance SearXNG ne rendait aucun résultat
(moteurs « CAPTCHA » et « too many requests ») et l'API Wikipédia répondait 429 ; la recette a passé la main à
l'agent simple, qui l'a dit honnêtement (« Je ne trouve rien… »). Budget : 21 générations sur 25.
Chaîne complète vérifiée sur la démo (vraie recette, pages d'exemple enregistrées, modèle scripté qui fait les
erreurs d'un petit modèle).

### Petits modules : un module du catalogue que le modèle choisit

`card(kind = matrix | proscons | timeline | figures | tasks | calc | sources | glossary)` (`catalog.py`) : le
routeur décide ; le harnais construit la fiche **à partir des seules données de l'utilisateur** (`modules.card`)
ou des pages lues (`sources`), aucune fiche quand les données manquent (« fais une frise de l'histoire de France »).
Les analyseurs (`modules.asked_kinds`) ne sont qu'un indice pour le routeur, et le repli quand il est coupé.
Nouveaux : avantages / inconvénients, chiffres clés, glossaire (filtre au-delà de 6 termes), cartes de sources (la
liste des sources de la réponse devient une grille de cartes, mêmes ancres [n]). La calculatrice passe aussi par
le routeur (elle dépendait d'un module que le routeur ne proposait jamais : avec `BIRD_ROUTER` hybride par défaut,
elle ne s'affichait plus).

- Catalogue : 598 → 665 jetons (FR, tokenizer Qwen3.5), plafond du test relevé à 680 ; 985 (FR) / 922 (EN) après la
  fusion avec les six modules open data, plafond 1000.
- Entraînement : famille `cards` de `build_tools_mix.py` (80 décisions routeur en train, 3 en éval ; « Combien
  font 17 % de 3 450 € ? » passe de négatif à `card(calc)`), négatifs sans données.
- Évaluation : famille `cards` de `router_data.py` (35 cas après revue) ; banc des déclenchements : famille
  `cards` 35/35 et `calc_values` 10/10, total 1506/1506 (1461 du déploiement + 45, aucune régression).
- Fusion hybride (revue du 28/11) : l'hybride n'ajoute **jamais** une petite fiche que le modèle n'a pas choisie,
  sauf la calculatrice (ses chiffres viennent du code). Les analyseurs eux-mêmes ne proposent plus de fiche à côté
  d'un graphique, d'un fichier bureautique ou d'un canevas demandés (« Crée un graphique avec ces KPI : janvier :
  12 000 €… » donnait `make_chart` + `card(figures)`) : ces trois tournures sont des négatifs de la famille `cards`.
- Calculatrice en anglais : « 1,200 » se lit 1 200 en anglais, 1,2 en français ; « 1.250.000 » et « 1,250,000 »
  sont des milliers dans les deux langues ; « a 300,000 € loan » (montant avant le nom) est lu. Avant : mensualité
  de 0,13 € pour un prêt de 300 000 €.

**Mesure avant / après (28/11/2026).** Jeu fixe : `router_data.items()` (graine 0), les mêmes familles des deux
côtés, plus `cards` après.

|                                                 | Déploiement `60572e5` | Après (branche `w1-modules`)               |
| ----------------------------------------------- | --------------------- | ------------------------------------------ |
| Banc des déclenchements                         | 1461/1461             | 1506/1506 (+ `cards` 35, `calc_values` 10) |
| `router_eval --fake`, hybride (1009 / 1044 cas) | 0,985 (regex 0,990)   | 0,986 (regex 0,990) ; `cards` 1,000        |
| `router_eval` en réel, hybride                  | **non mesuré**        | **non mesuré**                             |

Le `--fake` ne mesure que la tuyauterie (un routeur scripté) et la justesse des analyseurs (colonne regex) ; il a
trouvé un conflit d'étiquettes, corrigé : « calcule la marge sur un produit vendu 120 € acheté 80 € » est un
négatif « aucun module riche » des familles `realistic` / `followups` et un oui `card(calc)` de `cards` ; la
calculatrice n'est plus interdite sur une demande qu'elle calcule (`_rich_but_calc`). Mesure en réel **bloquée** le
28/11 de 03 h 10 à 03 h 32 UTC : l'endpoint L4 répond « The endpoint is paused, ask a maintainer to restart it »
(une pause manuelle, pas la mise en veille automatique : aucune requête ne le réveille), l'autre endpoint n'existe
plus (404). Aucune génération dépensée. À lancer dès la reprise, avant fusion du module `card` :
`router_eval.py --mode hybrid --per-class 5 --seed 0` sur le déploiement puis sur la branche (même jeu), en notant
ici exactitude, précision, rappel par famille et latence.

## 15. Analyse de données : Bird choisit l'analyse, le moteur la calcule

Code : `birds/harness/analysis/` (lecture `table.py`, profil `profile.py`, moteur `query.py`, planificateur
`planner.py`, graphiques `charts.py`, crochets `hooks.py`, contrôle des chiffres `verify.py`), `birds/web/data_api.py`,
`birds/web/static/datakit.js` (fiche) et `charts2.js` (graphiques SVG maison). Tests : `tests/test_analysis.py`,
`tests/test_analysis_planner.py`, `tests/js/charts2.test.mjs`, `tests/e2e/data_analysis.spec.js`.

- **Lecture** d'un CSV / TSV / XLSX joint ou d'un tableau collé (séparateur, en-tête sur deux lignes, ligne « Total »
  mise à part, nombres à la française, dates), **fiche** : colonnes, types, valeurs manquantes, statistiques,
  mini-histogrammes ; **tableau interactif** (tri, filtre, recherche, ligne de totaux, plein écran, 50 000 lignes).
- **Le modèle décide QUOI calculer** (`planner.decide`) : un appel court (≤ 140 tokens, température 0), contraint
  par un schéma JSON construit à partir du tableau lui-même (les noms de colonnes sont des énumérations : impossible
  de nommer une colonne inventée), qui rend `{"analysis": {…} | null, "chart": "…"}`. Les opérations sont une liste
  fermée : regroupement, filtre, croisement (`pivot`), top-N, parts, comparaison de deux années, **évolution en %
  d'une période à l'autre** (`change`), **moyenne mobile** (`window`), corrélation, distribution. Aucun code du
  modèle n'est exécuté : le harnais vérifie la spécification (`query.normalize`, clés inconnues refusées) puis calcule.
- **Les règles fixes** (`ask.py`) ne sont que des indices dans le prompt et le filet de secours (endpoint endormi,
  trop lent, JSON inutilisable). Un `null` explicite du modèle est sa décision : aucun gabarit ne le contredit, en
  mode `hybrid` (le même réglage que `BIRD_ROUTER`) comme en mode `model`.
- **Graphique choisi par le modèle** parmi barres, barres horizontales, courbe, aire, nuage de points, anneau, empilé,
  combiné (barres + courbe, 2e axe) et carte de chaleur, dessiné en SVG maison (clair / sombre, tableau de données
  accessible « Données du graphique », export PNG / SVG / CSV). Un choix qui ne convient pas au résultat (un anneau pour
  une série temporelle) est écarté.
- **Chiffres** : la réponse ne cite que ceux du moteur ; une réponse avec un chiffre introuvable est remplacée par la
  phrase exacte du harnais (`verify.check_numbers`, rapport `data_check`). Le contrôle ne s'applique qu'à un tour qui
  porte sur le tableau (un résultat calculé, ou une demande qui nomme le fichier ou ses colonnes) : un mail « lundi à
  14 h 30 en salle 204 » écrit avec un tableau joint reste intact (`data_check: skipped`), et la mention « Chiffres
  recalculés par Bird » n'est ajoutée qu'à un texte qui cite des chiffres du fichier. Une année ou un petit nombre
  (≤ 12) n'est accepté d'office qu'écrit nu : « 2 050 € », « 1 999 € », « 8 % » ou « 12 € » doivent être retrouvés
  comme les autres ; un arrondi juste au dernier chiffre significatif (« environ 35 000 € » pour 34 812) est accepté
  comme « 35 k€ » (« 34 000 € » ne l'est pas).
- **Continuité** : sous le graphique, « Modifier le graphique » propose 2 ou 3 suites concrètes (« Par trimestre »,
  « Avec une moyenne mobile sur 3 mois », « En camembert »…) ; un clic envoie la suite comme message, le serveur écrit
  la spécification dans le mémo (`[Analyse de « ventes.csv » — {…}]`), le planificateur la modifie, et la réponse
  réaffiche le graphique à jour avec son numéro de version (fiche compacte, tableau replié) ; les versions
  précédentes restent dans la conversation. Le numéro ne monte que pour une modification de l'analyse précédente
  (une suite appliquée par les règles, ou une spécification du modèle sur la même mesure avec la même opération) ;
  une autre analyse repart à la version 1. Un total seul propose « Par {catégorie} » et « Par mois », une
  corrélation « {mesure} par mois », « {mesure} par {catégorie} » et « Distribution de {mesure} ».
- **Module = catalogue + exemples + évaluations** : entrée `analyze_table` de `catalog.py` (hors du catalogue du
  routeur : décidée par son propre appel, seulement quand un tableau est joint), enregistrements `task: "data_plan"`
  de `scripts/build_tools_mix.py` (4 formes de tableaux × 14 gabarits FR/EN + négatifs, 2 gabarits tenus à l'écart),
  cas fixes `DATA_PLAN` / `LIVE_8` de `scripts/router_data.py`, mesure `scripts/data_eval.py`, famille
  `data_analysis` du banc de déclenchement (24/24) et famille `data_earlier` (tableau joint à un message précédent).
- **Un tableau d'un message précédent** (l'application renvoie toutes les pièces jointes à chaque tour, marquées
  `fresh` quand ce message les apporte) n'est repris que si le planificateur demande une analyse : « Quelle est la
  population de Canberra ? » après une analyse de `ventes.csv` n'a ni fiche, ni note, ni contrôle des chiffres, et la
  réponse du modèle reste la sienne. Les gabarits des règles ne partent plus d'un simple « quel / combien » : il faut
  nommer une colonne, une valeur, une année ou une période des dates, les lignes, ou le fichier avec un mot de calcul
  (`ask.refers_to_table`).

**Faux déclenchements, tableau déjà dans la conversation (revue du 28/11/2026, hors ligne, mêmes jeux avant /
après)** : famille `data_earlier` du banc de déclenchement (8 demandes sur le tableau, 12 sans rapport) **8/20 → 20/20**
(12/12 tours sans rapport avec fiche et contrôle avant, 0/12 après ; les 8 demandes sur le tableau restent calculées) ;
`DATA_PLAN` (règles, 6 cas négatifs ajoutés) **8/20 → 14/20**, puis 2 cas « Par Produit » / « By Commercial »
après une moyenne de Quantité par région (le jeton « Par {colonne} » perdait mesure et agrégation : somme du CA)
**0/2 → 2/2**, soit **16/22** ; enregistrements `data_plan` ajoutés (suite « par {catégorie} », 5 messages sans
rapport avec un tableau déjà montré → `null`) ; banc complet 1485/1485 → 1505/1505 (20 cas ajoutés).
En `hybrid`, un `null` du modèle sur ces 6 cas donnait avant le gabarit « somme du CA » (6/6) ; après, aucun calcul.

**Mesure hors ligne (règles seules, 14 cas fixes de `DATA_PLAN` d'origine)** : 8/14 analyses justes (2/8 sur les 8 cas
`LIVE_8`), 12/14 graphiques acceptables. Les règles manquent « quel commercial a vendu le plus d'unités », la
moyenne mobile, le croisement région × produit, le top 5 filtré sur une région, l'évolution en %, la part par produit.

**Mesure live (28/11/2026, Bird S 4B, endpoint vLLM, `structured_outputs`, mode `hybrid`, `scripts/data_eval.py
--cases live8`, 25 générations en tout).** Avant = les règles fixes (le comportement de la branche avant le
planificateur) ; après = Bird choisit l'analyse. Passage 1 avec la réponse complète (planificateur + commentaire du
modèle, numéros vérifiés) ; passage 2 après les correctifs tirés du passage 1 (réparation d'une moyenne mobile
demandée sur un classement, deux exemples du prompt : comparaison par catégorie, évolution d'une période à l'autre).

| Demande                                          | Avant (règles)                               | Après, passage 1                                                  | Après, passage 2                                 |
| ------------------------------------------------ | -------------------------------------------- | ----------------------------------------------------------------- | ------------------------------------------------ |
| Quel commercial a vendu le plus d'unités ?       | non (total des quantités, sans regroupement) | oui (Quantité par Commercial, top 1, hbar)                        | oui                                              |
| CA mensuel avec une moyenne mobile sur 3 mois    | non (moyenne par mois, sans moyenne mobile)  | oui (window 3, aire)                                              | oui                                              |
| CA par région et par produit                     | non (par région seulement)                   | oui (pivot Produit, empilé)                                       | oui                                              |
| Les 5 clients qui rapportent le plus dans le Sud | non (aucun calcul)                           | non (« window » sur un classement : refusé, repli sur les règles) | oui (filtre Sud, top 5 ; anneau au lieu de hbar) |
| Évolution du CA d'un trimestre à l'autre, en %   | non (total mensuel)                          | non (mois au lieu de trimestre, + moyenne mobile)                 | non (change juste, mois au lieu de trimestre)    |
| Compare 2024 et 2025 par produit                 | oui                                          | non (comparaison sans « par produit »)                            | non (idem)                                       |
| Quelle part du CA fait chaque produit ?          | non (aucun calcul)                           | oui (parts, anneau)                                               | oui                                              |
| Résume ce fichier en deux phrases                | oui (aucun calcul)                           | oui (null)                                                        | oui                                              |
| **Analyses justes**                              | **2/8**                                      | **5/8**                                                           | **6/8**                                          |
| Graphique acceptable                             | 6/8                                          | 7/8                                                               | 7/8                                              |
| Latence du planificateur (p50)                   | 0 s                                          | 0,9 s                                                             | 0,9 s                                            |

Réponses du passage 1 (commentaire du modèle sur le résultat du moteur) : 4/8 avec tous les chiffres retrouvés dans le
résultat ; 2 remplacées par la phrase exacte du harnais (« autour de 35 000 € », une somme de trois parts écrite par
le modèle) ; 2 tours sans résultat calculé où le modèle avait écrit des chiffres introuvables (une remise moyenne de
3,9 % au lieu de 5,03 %, une liste inventée de 5 clients) : ils étaient seulement signalés ; depuis, ces phrases sont
retirées et, s'il ne reste presque rien, le harnais dit ce qu'il a lu et demande le calcul voulu (test dédié, pas de
nouveau passage live : budget de 25 générations atteint). Les deux erreurs restantes du planificateur (grain du
trimestre, « par produit » d'une comparaison) sont couvertes par les enregistrements `data_plan` (gabarits
`change`, `compare_by`) pour le prochain affinage ; elles ne donnent pas de chiffre faux : l'analyse affichée est
exacte, seulement moins précise que la demande.

## 16. Mode Réflexion : cinq oiseaux, un vrai budget, une vérification avant réponse

Code : `birds/harness/reflexion.py` (branché dans `agent.py`), `birds/web/static/reflexion*.js|css` · tests :
`tests/test_reflexion.py`, `tests/js/reflexion.test.mjs`, `tests/e2e/reflexion.spec.js` · mesure réelle :
`scripts/reflexion_eval.py` · cas : `scripts/router_data.py` (`REFLEXION_LEVELS`, `REFLEXION_CALC`) · exemples
d'entraînement : `scripts/build_tools_mix.py` (tâche `reflexion`).

| Oiseau                    | Budget de réflexion (caractères ; jetons) | Vérification (code) | Auto-vérification (modèle) | Trame de raisonnement | Relecture après coupure |
| ------------------------- | ----------------------------------------- | ------------------- | -------------------------- | --------------------- | ----------------------- |
| **Colibri** · Instantané  | 0                                         | non                 | non                        | non                   | oui                     |
| **Hirondelle** · Rapide   | 2 400 (≈ 1 060)                           | 1 tour              | 2 tours                    | non                   | oui                     |
| **Faucon** · Précis       | 5 000 (≈ 2 150)                           | 2 tours             | 2 tours                    | oui                   | oui                     |
| **Chouette** · Approfondi | 9 600 (≈ 4 060)                           | 2 tours             | 3 tours                    | oui                   | oui                     |
| **Albatros** · Endurance  | 14 000 (≈ 5 900)                          | 3 tours             | 3 tours                    | oui                   | oui, et l'équipe du Mode Agent quand la demande en est une |

Tableau à jour du 06/12/2026 (§ 26 : auto-vérification par le modèle, trame, plancher d'Auto, réponse coupée
reprise). Les paragraphes ci-dessous décrivent le socle du 28/11 ; là où ils disent « Faucon et au-delà » pour la
vérification ou « Relecture (Chouette, Albatros) », le § 26 fait foi.

**Ce que l'endpoint permet (mesuré le 28/11/2026, vLLM, Bird S 4B).** La réflexion passe par le gabarit
(`<think>` ouvert dans l'invite) ; aucun budget de jetons de réflexion côté serveur n'est utilisé : le budget est
tenu par le client, qui lit le flux et coupe (`_LoopGuard.think_limit`), donc il marche sur tout moteur compatible.
Mesure : 144 jetons de sortie pour 349 caractères (≈ 2,4 caractères par jeton), ≈ 51 jetons/s après un premier jeton
à 0,6 s. Sur les 8 calculs du jeu fixe, la réflexion spontanée de Bird va de 143 à 520 caractères : **le budget ne
mord jamais sur ces demandes**, il sert de plafond (boucles, demandes ouvertes).

**Reprise propre** (tous niveaux, et le chemin `thinking=True` d'avant) : une réflexion qui dépasse son budget, ou qui
tourne en rond (coupée au début de la boucle par le client), n'est plus jetée ni refaite sans réflexion : le
harnais garde ce qui a été établi (jusqu'à la dernière phrase complète), écrit « (Budget de réflexion atteint : je
m'arrête là et je réponds avec ce que j'ai établi.) » ou « (Je tourne en rond : …) », ferme `</think>` et le modèle
répond à partir de là (budget forcing). Une génération de plus, comme avant, mais elle part du raisonnement.
Cette réponse forcée n'est pas acceptée comme forcément suffisante : à tous les niveaux (et sur l'ancien chemin
`thinking=True`), une dernière génération directe, sans outils ni flux, la réécrit contre la demande initiale. Elle
ne peut pas répondre « OK » ; une relecture vide, en boucle ou tronquée garde le brouillon. Une seule tentative,
dans les limites de générations et de temps existantes ; les réponses sans coupure ne paient aucun appel de plus.

**Auto : le modèle décide.** Un appel court (≤ 16 jetons, température 0, schéma `{"level": colibri | hirondelle |
faucon | chouette}` imposé quand l'endpoint le permet, même détection que le routeur ; invite statique en préfixe,
réutilisée par le cache), lancé **en même temps** que l'appel du routeur : pas d'attente de plus. Albatros n'est
jamais deviné : c'est le niveau d'un tour pris par l'équipe du Mode Agent. `hint_level` (quelques indices écrits à la
main) n'est que le repli : client local, endpoint trop lent, réponse illisible. L'événement `reflexion` part avant le
premier mot (l'oiseau bat des ailes dans la ligne d'état), le champ `answer.reflexion` porte niveau, qui l'a choisi,
budget, coupure, résumé, vérifications.

**Vérification avant réponse** (Faucon et au-delà, aucun appel tant que tout est juste) : chaque « a op b … = c »
de la réponse est recalculé par le harnais (priorités, parenthèses, pourcentages « 20 % de 1 200 », un ratio écrit
en % ; « ≈ » jamais jugé ; « 3 + 4 × 2 = 14 » écrit de gauche à droite n'est pas une faute ; une étape
intermédiaire « = 1 200 + 900 = 2 100 » n'est pas un résultat ; tolérance : l'arrondi affiché) ; un calcul faux de la
réflexion compte seulement si son résultat faux est arrivé dans la réponse ; une demande à plusieurs points (liste
numérotée, ou au moins deux questions) est vérifiée point par point, sur les seuls mots de l'utilisateur : le texte
qu'il donne à répondre, résumer ou traduire (« réponds à ce mail : « … ? … ? » », « résume : - a - b ») et ce qui
est cité ne sont jamais des points demandés (`router.own_words`, la lecture du routeur). Un point « manquant »
n'est qu'un recouvrement de mots (un synonyme passe pour un oubli) : il déclenche le rappel, jamais un avertissement
dans l'en-tête. Ce qui ne va pas part en **un** rappel qui le
nomme (« 14,90 € × 24 = 357,60 (not 375,60) »), le modèle réécrit. **Relecture** (Chouette, Albatros) : une
génération sans outils ni flux relit le brouillon et répond « OK » ou le texte corrigé (un « OK » ou une réponse
trop courte garde le brouillon ; après une coupure, la réécriture directe de tous les niveaux suit la règle ci-dessus).
**Résumé lisible** : trois ou quatre phrases de la réflexion du modèle lui-même
(celles qui portent des chiffres ou une conclusion, dans leur ordre), jamais réécrites.

**Interface.** Le bouton « Réflexion » devient un sélecteur : Auto et les cinq oiseaux, chacun son dessin SVG maison,
son nom, son niveau et une ligne (clavier : Entrée, flèches, Début/Fin, Échap rend le focus ; feuille en bas
d'écran sur téléphone ; choix gardé dans le navigateur ; l'ancien réglage « sans réflexion » devient Colibri). La
réponse s'ouvre sur « Bird a pris son vol en Faucon · Précis · choisi par Bird » : résumé de la réflexion,
vérifications (« 2 calculs refaits par Bird : tous justes », « Un calcul faux a été corrigé avant de répondre »,
« Budget de réflexion atteint… »), réflexion complète repliée. L'oiseau arrive en vol une fois, bat des ailes pendant
la réflexion, rien avec `prefers-reduced-motion`. Démo : « Auto » y est décidé par les indices (aucun modèle) et
dit « choix de la démo ». Vu à 360 px et 1 440 px, clair et sombre (`tests/e2e/reflexion.spec.js`) : aucune requête
vers un tiers, aucune erreur CSP, pas de défilement horizontal. Deux défauts trouvés dans le navigateur et corrigés :
un rafraîchissement entre l'appui et le relâchement faisait perdre le clic ; le focus donné au dock le déplaçait à
360 px et le relâchement tombait sur la zone de texte.

**Mesure réelle (28/11/2026, endpoint vLLM, Bird S 4B, température 0, un passage, `BIRD_ROUTER` par défaut).**
Jeu fixe `REFLEXION_CALC` : 8 calculs et comparaisons (abonnement, remise + TVA, devis, carburant, salaire en deux
points, offres, intérêts composés, taux de conversion). Note : chaque chiffre attendu dans la réponse, et pour une
comparaison, jamais le mauvais gagnant. « Avant » = branche de base (60572e5) comme l'appelait l'application
(`thinking=True`) ; « après » = `reflexion="auto"`. Résumés : `docs/measures/reflexion-eval-2026-11-28.json`.

| bras                            | justes | secondes moy. | p50  | générations moy. | jetons de sortie moy. |
| ------------------------------- | ------ | ------------- | ---- | ---------------- | --------------------- |
| avant (base, réflexion binaire) | 7/8    | 4,30          | 4,03 | 1,25             | 170                   |
| après (Auto)                    | 7/8    | 4,70          | 4,41 | 1,38             | 191                   |

Lecture franche. **Aucun gain de justesse sur ce jeu** : Bird S 4B y est déjà juste 7 fois sur 8 avec sa réflexion
spontanée, et à température 0 les 8 réponses finales d'après sont identiques, mot pour mot, à celles d'avant (le
budget de Faucon ne mord pas ; `calc_salary` et `calc_compound` font 2 générations dans les deux bras, rappel du plan
de tâche).
La seule erreur, identique dans les deux bras, n'est pas un calcul : « Février a le meilleur taux : 3 % contre
2,6 % » (le gagnant inversé, chiffres justes) ; la vérification recalcule les deux taux, justes, et ne juge pas une
phrase de comparaison. Coût : +0,4 s en moyenne (une génération de plus sur `cmp_offers`, où la vérification a
demandé une correction : le brouillon n'était pas enregistré, la cause probable, une étape intermédiaire
« 1 200 + 900 = 2 100 » de la réflexion lue comme un résultat faux, est corrigée et testée depuis, **non remesurée en
réel**). Décision Auto : Faucon 8 fois sur 8 sur ce jeu (choix du modèle chaque fois) ; sur 8 des 12 cas
`REFLEXION_LEVELS` (budget d'appels), **7/8** justes, p50 **0,32 s** par appel (l'erreur : une requête SQL prise
pour Hirondelle au lieu de Faucon). À faire : un jeu plus dur où le 4B se trompe en calcul (pour mesurer la
correction), la relecture de Chouette en réel, l'échantillonnage (plusieurs passages), et les 12 cas de niveaux.

**Entraînement.** `build_tools_mix.py` ajoute la tâche `reflexion` : l'invite exacte de `reflexion.messages` et
`{"level": …}` comme seul tour à apprendre, 9 gabarits FR/EN (≈ 95 enregistrements en train, gabarits retenus
entiers pour l'évaluation ; les phrases de `REFLEXION_LEVELS` n'entrent jamais en train).

## 17. Questions pratiques locales et panne de la recherche web (28/11/2026)

Signalement de production : « comment aller faire ses courses a saint cloud quels sont les supermarchés », niveau
Albatros. Chaîne observée, reproduite à l'identique en local sur l'endpoint réel (`scripts/local_live.py`) :

1. **Mode Agent forcé** : `bird.agent = "on"` enregistré par l'ancien sélecteur du compositeur forçait l'équipe à
   chaque demande ; et Albatros prenait `crew.decide(mode="on")`, qui envoie toute question informative en recherche
   approfondie. Correctif : `agent-mode.js` migre une fois `on` → `auto` ; « Activé » choisi dans Réglages ne vaut
   que pour la session (sessionStorage) ; Albatros ne lance l'équipe que pour une tâche d'équipe confirmée par le
   routeur (le modèle : aucun module demandé, `agent` différent de « off » ; appel mémorisé, `Agent.run` le
   réutilise). Routeur indisponible ou repli des analyseurs : seulement une recette à livrable ou une demande
   explicite de recherche approfondie. La décision d'Albatros n'est jamais « forcée ».
2. **Recherche en panne** : l'instance SearXNG répondait HTTP 200, 0 résultat, `unresponsive_engines` = duckduckgo
   « CAPTCHA », google cse « Suspended ». `SearxngBackend` traite ce cas comme une panne : il redemande aux moteurs
   sans clé de la même instance, nommés (`engines=bing,brave,yahoo`, qui répondent même désactivés ;
   `BIRD_SEARXNG_FALLBACK` remplace la liste), en priorité pendant 5 min ; sinon `search_unavailable` et
   `FallbackSearch` répond depuis Wikipédia. L'étape le dit d'une ligne calme (« Recherche web (SearXNG) indisponible
   pour le moment : réponse à partir de Wikipédia »). Les pages d'accueil et liens cassés de ces moteurs sont écartés.
   `/api/health` porte `search` : requête témoin, moteurs vivants, moteurs muets et pourquoi, moteurs de secours
   (sonde dans un fil, cache 5 min, 1,5 s d'attente au plus).
3. **Lieux** : le modèle écrivait `query: "supermarché"`, qui n'était pas une clé de catégorie : `find_places`
   passait en mode itinéraire et cherchait le mot dans le monde entier, d'où une boutique de vêtements nommée
   « supermarché » à Berlin, 887 km. `places.category()` lit la catégorie dans les mots du modèle (intents.KINDS :
   supermarché, boulangerie, pharmacie, restaurant, hôpital, gare, parking, station-service, banque, DAB, poste,
   école…) ; le reste est un qualificatif qu'OSM ne vérifie pas (« de garde » : le 3237 ; « végétarien » : non
   affirmé). Recherche bornée : 2,5 puis 5 km autour d'une ville ou d'un quartier, 500 m puis 1,5 km autour d'un
   point ; rien au-delà ; seuls les types OSM de la catégorie (« bank » trouvait des bancs). Phrases Nominatim
   mesurées : « railway station » (« train station » : 0), « banks », « cash machine », « gym », « pizzeria ». Une
   ancre en France pour une conversation française (« Défense » était le ministère à Londres). Un nom trouvé à plus
   de 50 km sans importance n'est pas celui qu'on cherche.
4. **Carte en double** : deux `find_places` (« Saint-Cloud », « Saint-Cloud, France ») trouvaient les mêmes lieux ;
   les cartes sont dédoublonnées par contenu (mode et lieux) dans la réponse et dans les cartes envoyées en direct.
5. **Réponse** : l'outil demande les 3 à 5 lieux les plus proches (nom, adresse, distance, horaires), jamais « je n'ai
   rien trouvé » ; sans résultat, dire ce qui a été cherché et proposer une suite. Contrôle final
   (`rescue.check_places_answer`) : une réponse qui abandonne, ou ne nomme aucun lieu d'une carte « autour de », est
   réécrite depuis les résultats de l'outil ; sans résultat, une réponse qui renvoie vers « un voisin » dit ce que Bird
   a cherché et propose d'élargir la zone.

**Mesure réelle** (28/11/2026, endpoint vLLM Bird S 4B, `serve.py` en local, routeur `hybrid`, Mode Agent Auto,
Réflexion Auto, 12 demandes fixes de `scripts/local_live.py`, un passage ; détails :
`docs/measures/local-practical-2026-11-28.json`) :

| critère                                                         | avant                          | après                                                                         |
| --------------------------------------------------------------- | ------------------------------ | ----------------------------------------------------------------------------- |
| `find_places` choisi                                            | 12/12                          | 12/12                                                                         |
| une carte de lieux affichée                                     | 9/12                           | **12/12**                                                                     |
| catégorie cherchée autour de l'ancre (mode « autour de »)       | 7/12                           | **12/12**                                                                     |
| lieux à plus de 6 km de l'ancre                                 | 3 (Berlin ×2, Bordeaux)        | **0**                                                                         |
| ancre fausse                                                    | 1 (« Défense » → Londres)      | 0 (Montreuil → Montreuil-sur-Mer, homonyme plus « important » pour Nominatim) |
| réponse qui s'appuie sur les lieux trouvés, sans abandon        | 5/12                           | **12/12**                                                                     |
| « je n'ai pas trouvé » / « demandez à un voisin / à l'accueil » | 2/12 (+1 « vérifiez le site ») | **0/12**                                                                      |
| carte en double (même contenu)                                  | 1 (Saint-Cloud)                | 0                                                                             |
| temps médian / moyen                                            | 7,5 s / 8,3 s                  | 9,2 s / 9,6 s                                                                 |

Le temps monte de 1,3 s en moyenne : les réponses listent maintenant 3 à 5 lieux avec adresse et horaires (plus de
jetons) au lieu d'une phrase d'abandon. Cas Albatros du signalement : avant, Mode Agent (forcé), 4 recherches à 0
résultat, deux cartes Saint-Cloud → Berlin, réponse « demandez à un voisin » ; après, pas d'équipe, une carte de
8 supermarchés (Lidl 161 m, Monoprix 539 m, Monop' 814 m…, horaires), réponse qui les liste. « Recherche approfondie
sur l'AI Act… » au niveau Albatros lance toujours l'équipe (carte de plan, non forcée). Reste vu : « pharmacie de garde
à Lyon 3e » liste bien les pharmacies mais le modèle a ajouté un hôpital qui n'est pas dans les résultats ; Montreuil
seul est pris pour Montreuil-sur-Mer.

Banc des déclenchements : famille `maps_category` (20 demandes « catégorie près d'une ville » dans 14 villes, avec la
formulation du modèle, + 10 noms qui commencent par un mot de catégorie) : **13/30 avant, 30/30 après** ; total
2 124/2 124, aucune régression. `router_data.py` porte les mêmes cas (`maps_category`) pour l'évaluation du routeur.

**Instance SearXNG : ce que le propriétaire doit changer.** Sonde de l'instance de production (28/11/2026,
`/config` lisible, requêtes `engines=` nommées) : moteurs généraux activés = duckduckgo (CAPTCHA) et google cse
(suspendu) seulement ; **bing 10 résultats, brave 20, yahoo 7** (désactivés mais fonctionnels) ; qwant « access
denied » ; mojeek, startpage, wikipedia, wikidata absents de l'instance. Dans `settings.yml` : activer `bing`,
`brave` et `yahoo` (catégorie general), ajouter `mojeek`, `startpage`, `wikipedia` et `wikidata` (moteurs sans clé),
laisser duckduckgo mais pas seul, retirer `google cse` (quota épuisé) ; garder `formats: [html, json]` ; envisager
`limiter: false` si l'instance n'est appelée que par Bird. Option sûre en plus : une clé **Brave Search API**
(offre gratuite) enregistrée comme secret réseau de l'environnement (`BIRD_BRAVE_API_KEY`) : avec SearXNG configuré,
la chaîne devient SearXNG → Brave Search → Wikipédia (`make_search`). `/api/health` → `search.degraded` dit quand
l'instance retombe sur ses moteurs de secours.

**Vérification adverse avant fusion** (28/11/2026, même endpoint, `serve.py` local, 10 demandes hors du jeu fixe :
homonymes, classement, anglais, nom de boutique ; détails : `adversarial_before` / `adversarial_after` et `verify12`
dans `docs/measures/local-practical-2026-11-28.json`). Trouvé puis corrigé :

| demande                                                                      | avant correctif                                                                                                                                  | après                                                                                                                                                                                  |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| « Où se situent les 3 meilleures pizzerias de Paris » (signalement Chouette) | `query` « 3 meilleures pizzerias de Paris », mode « où est » → « Meilleurtaux Paris 16 », réponse « Je n'ai pas de données fiables »             | `pizza les meilleures` autour de Paris (réparation des arguments + `category`), 8 pizzerias à 1 – 1,4 km, plus une recherche web ; note « OpenStreetMap ne contient ni notes ni avis » |
| « restaurants à Saint-Cloud »                                                | Boulogne-Billancourt à 1,2 km (Nominatim rend les plus pertinents d'une boîte de 2,5 km, pas les plus proches ; 40 restaurants à moins de 300 m) | rayons 1 km → 2,5 km → 5 km : Les Frères Dufour 116 m, Nino 155 m, Venise 176 m                                                                                                        |
| « quels supermarchés à Montreuil ? »                                         | Montreuil-sur-Mer (Campigneulles, Attin)                                                                                                         | Montreuil (93) : Naturalia 103 m, Biocoop 111 m — l'ancre préfère le nom exact demandé, s'il est presque aussi important                                                               |
| « bakeries near Valence » (anglais)                                          | Valencia (Espagne)                                                                                                                               | Valence (26000)                                                                                                                                                                        |
| « pharmacie de garde à Lyon 3e » (le modèle écrit `pharmacy`)                | pas de 3237 ; une fois « le reste est fermé ce soir »                                                                                            | le « de garde » de l'utilisateur tient ; la ligne 3237 est ajoutée par le harnais quand la réponse ne l'a pas                                                                          |
| deux points OSM d'un même lieu (« A Tavola » ×2 à 9 m)                       | deux fiches                                                                                                                                      | une fiche (même nom à moins de 80 m)                                                                                                                                                   |

Contrôle final élargi (`check_places_answer`) : un élément de liste qui nomme un lieu absent des résultats (le cas
« hôpital à Marseille » sous les pharmacies de Lyon) est retiré, la numérotation refaite ; un conseil sans lieu
(« appelez le 3237 ») reste. Une boîte plus large qui échoue (« busy », plafond) garde ce que la plus petite a
trouvé, au lieu de tout perdre ; plafond de requêtes de géocodage par réponse : 4 → 6 (ancre + 3 rayons).
Jeu fixe de 12 rejoué après correctifs : 12/12 cartes, 0 lieu à plus de 6 km, 12/12 réponses qui s'appuient sur les
lieux, 0 abandon ; médiane 11,3 s (9,2 s avant ces correctifs : réponses plus complètes, un rayon de plus quand la
première boîte compte moins de 3 lieux). Recherche coupée (`--searxng` injoignable) : repli Wikipédia vérifié ; si
Wikipédia limite aussi (HTTP 429), l'étape le dit et la réponse reste calme. Pas corrigé ici : « Saint-Germain »
seul reste un village homonyme (Bayon, 54) — la réponse affiche le code postal ; « le magasin Supermarché à Berlin »
est lu comme la catégorie (choix du modèle). Banc : `maps_category` 37/37 (+4 classements, +3 noms), total
2 131/2 131.

## 18. Suites proposées : Bird écrit ses suggestions, dans la voix de l'utilisateur

Code : `birds/harness/nextsteps.py` (appel, invite, validation, démo), `birds/web/backends.py`
(`HarnessBackend._suggest`, `demo_suggest_kind`), `birds/web/static/followups.js` (`cleanSuggestions`,
`chipItems`, `renderChips`) · tests : `tests/test_nextsteps.py`, `tests/js/modules.test.mjs`,
`tests/e2e/nextsteps.spec.js` · mesure : `scripts/followups_eval.py` · cas : `scripts/router_data.py`
(`NEXTSTEPS_CASES`) · exemples d'entraînement : `scripts/build_tools_mix.py` (tâche `nextsteps`).

**Le défaut.** Les puces sous une réponse venaient de deux sources fixes : les puces des widgets (météo, carte,
brouillon, tableau) et `clarifyOptions`, une expression régulière qui découpait la dernière question de Bird. Sur
« Souhaitez-vous que je vous aide à intégrer des images spécifiques ou à structurer la diapositive visuellement ? »,
elle donnait « Vous aide à intégrer des images spécifiques » et « À structurer la diapositive visuellement » : des
morceaux de la phrase de Bird, dans sa voix, pas des demandes de l'utilisateur.

**Ce qui change.** Après la réponse et son reçu, **un** appel court (≤ 200 jetons, température 0, schéma
`{"suggestions":[{needs, label ≤ 42 (borne 60), prompt}] ≤ 3}` imposé quand l'endpoint le permet, même détection que le routeur ;
invite statique en préfixe avec les capacités du déploiement, réutilisée par le cache) renvoie 0 à 3 suites :
une demande que l'utilisateur taperait (« Ajoute une diapositive sur les outils numériques… »), propre à la
réponse, les choix d'une question de Bird réécrits comme ses réponses, rien après une salutation. L'appel ne lit
que la demande de l'utilisateur et la réponse, jamais une page ni un résultat d'outil. Tout est validé dans le code
(`nextsteps.validate`) : schéma, longueurs (une étiquette coupée par le schéma finit sur un mot entier), langue,
doublons, voix de Bird (« Vous aide… », « Souhaitez-vous… », « Oui »), liens, adresses et consignes (« ignore… »),
actions impossibles (« envoie », « réserve », ce que l'utilisateur fait lui-même : « Valide le mail », « Provide
the client's email address »), et un module éteint sur le déploiement (météo, carte, recherche web…). Les
expressions régulières ne décident pas : elles filtrent la sortie du modèle. Le tour se termine pour
l'utilisateur à l'événement `final` (après `answer` et `usage`) ; `suggestions` arrive ensuite sur le même flux, puis
un second `usage` qui compte l'appel en plus (voir la revue ci-dessous). L'interface met les suites de Bird en premier, puis les
puces des widgets jusqu'à trois, sans doublon ; `clarifyOptions` est supprimée. Rien d'envoyé si l'appel échoue
(les puces des widgets restent). `BIRD_NEXTSTEPS=off` coupe l'appel. Démo : suites scriptées selon ce qu'est la
réponse (brouillon, présentation, document, question à choix), passées par la même validation.

**Mesure réelle (28/11/2026, endpoint vLLM, Bird S 4B, température 0, un passage).** 20 vraies réponses
enregistrées par l'application elle-même (`HarnessBackend`, `--record`), demandes de bureau variées : mails (4),
présentations (3), documents (3), recherche (3), météo (2), carte (2), données et calcul (2), question posée en
retour (1). Réglages : `BIRD_ROUTER=regex` et Colibri pour tenir le budget d'appels (le routeur et le choix
d'oiseau auraient coûté deux générations par tour). Fichier : `docs/measures/followups-2026-11-28.json` (réponses,
sortie brute du modèle, sortie validée, temps, jugements). « Avant » = `followups.js` du commit de base (941cfc9),
exécuté dans node sur ces mêmes réponses. « Après (brut) » = ce que le modèle a écrit ; « après » = après la
validation finale.

Grille (un point par critère et par puce) : **voix** (une demande de l'utilisateur, pas une question ou un morceau
de phrase de Bird ; vérifié par le code) ; **grammaire** (phrase entière et correcte : jugée à la main, puce par
puce, 125 puces lues) ; **précis** (reprend un sujet, un nom ou un chiffre de la demande ou de la réponse) ;
**faisable** (Bird sait le faire ici : ni « envoie », ni un module éteint, ni une capacité absente, jugé à la main
pour « carte de la météo » et « comparer avec la semaine dernière ») ; **existe** (le module nommé est allumé).

| bras                                   | puces | tours avec puces | voix | grammaire | précis | faisable | existe |
| -------------------------------------- | ----- | ---------------- | ---- | --------- | ------ | -------- | ------ |
| avant (puces fixes + `clarifyOptions`) | 17    | 8/20             | 0,94 | 0,88      | 0,35   | 1,00     | 1,00   |
| après (brut, modèle)                   | 56    | 20/20            | 1,00 | 0,95      | 0,93   | 0,89     | 1,00   |
| **après (validé)**                     | 52    | 19/20            | 1,00 | 0,96      | 0,92   | 0,96     | 1,00   |

Latence de l'appel en plus (20 appels) : **p50 2,0 s, p95 2,9 s**, après la réponse (la réponse et son reçu
arrivent avant ; le bouton Envoyer revient ≈ 2 s plus tard). Budget : 60 générations sur 60 (2 pour un essai de l'invite, 3 pour un premier
enregistrement perdu, la météo bloquée par l'épinglage DNS derrière le mandataire du bac à sable, 55 pour le jeu).

Lecture franche. Avant, 12 tours sur 20 n'avaient aucune puce (présentations, documents, recherche), et les puces
présentes étaient génériques (« Plus court », « En anglais », « Restaurants autour » après une météo) : 0,35 de
précision. La seule question posée en retour du jeu (`ask_review`) donnait « Préfères-tu d'abord lister tes
accomplissements » (la question de Bird) ; après : « Fais un plan détaillé », « Liste mes accomplissements ». Ce
que la validation retire sur ce jeu (4 puces) : « Valide le mail… et confirme l'envoi », deux « Provide the
client's… » (Bird venait de demander ces informations : tour sans puce, voulu), « Fournis un document sur le
marché ». Trois étiquettes coupées à 42 caractères par le schéma (« Ajoute une diapositive sur les modalités d »)
finissent désormais sur un mot. Restent après validation : deux suites impossibles non détectées par le code
(« Fais une carte de la météo », « Compare avec la semaine dernière » : pas d'historique météo), deux étiquettes
maladroites (« Raccourcis la diapo de 2 slides », « Prévois mai »). La validation a été réglée après lecture de ce
jeu (verbes de l'utilisateur, étiquettes coupées) : les chiffres « après (validé) » sont donc optimistes ; la sortie
brute du modèle, elle, n'a pas été retouchée (invite et schéma inchangés depuis l'enregistrement).

**Non mesuré en réel** : la salutation et le remerciement (« aucune suite » ; budget épuisé), le cas de la capture
(il sert d'exemple dans l'invite, il ne peut pas servir de test), et les 8 cas fixes `NEXTSTEPS_CASES`
(`scripts/followups_eval.py --cases --live`, 8 générations) : hors ligne, l'ancien code en rate 1 sur 8, le cas de
la capture (« Vous aide à intégrer… »). Jeu de 20 réponses et non 25 : le plafond de 60 générations a été atteint
(certaines réponses coûtent 3 à 6 générations : brouillon de mail, recherche web).

**Interface.** Puces discrètes comme chez ChatGPT : contour fin, fond transparent, flèche « ↳ », texte qui passe à
la ligne dans la puce à 360 px, anneau de focus visible, Entrée envoie la demande ; mêmes jetons de couleur en clair
et en sombre. Vu à 360 px et 1 280 px, clair et sombre (`tests/e2e/nextsteps.spec.js`) : aucune requête vers un
tiers, aucune erreur CSP, pas de défilement horizontal.

**Entraînement.** `build_tools_mix.py` ajoute la tâche `nextsteps` : l'invite exacte de `nextsteps.messages` (avec
toutes les capacités) et le JSON des suites comme seul tour à apprendre, 10 gabarits FR/EN (questions à choix,
mail, présentation, information manquante, salutations sans suite) ; chaque cible passe la validation ; les
demandes de `NEXTSTEPS_CASES` n'entrent jamais en train.

### 18.1 Revue du 28/11 : suites faisables, tour libéré, consommation complète

**Le tour n'attend plus les suites.** L'appel en plus tournait avant `done` : pendant 2 à 6 s la réponse finie
restait « occupée » (ni actions, ni reçu, ni puces, bouton Stop), et un Stop à ce moment marquait « Réponse
interrompue » une réponse livrée. Le serveur envoie maintenant `{"type":"final","pending":["suggestions"]}` juste
après la réponse et son reçu ; le client y termine le tour (Envoyer revient, actions, registre) et lit les
événements tardifs du même flux (`readLate`) ; un nouveau message coupe l'attente. Reproduction (suites lentes de
5 s) : Envoyer revient à 0,96 s au lieu de 5,9 s, puces à 5,8 s, plus de Stop sur une réponse livrée. Démo : pause
de 1,2 s avant les suites scriptées, pour voir le même ordre qu'en réel (`tests/e2e/nextsteps.spec.js` le vérifie).

**La consommation compte l'appel.** Un second `usage` suit les suites avec leurs jetons et l'énergie réestimée
(jetons ou puissance × temps) ; le client garde le dernier et compte le tour une fois. Reproduction : 93 + 19
jetons affichés avant, 993 + 99 après (l'appel en plus : 900 + 80).

**Le modèle dit ce que la suite demande.** Chaque suggestion porte `needs` (énumération du schéma, en premier) :
`write`, `office`, `calc`, les modules du catalogue allumés, `web`, ou `user` / `none`. La validation retire
`user`, `none` et tout module éteint ; les filets sous ce champ ne visent que l'acteur et les cas sans doute
possible : l'utilisateur qui donne ses propres faits (« Provide the client's email address », « Liste mes
accomplissements »), les actions que le guide déclare impossibles (transmets, publie, imprime, commande, télécharge,
mets un rappel, mon solde bancaire, itinéraire et temps de trajet), un module nommé sans ambiguïté (météo, 100 € en
dollars, restaurants près de…). Ne sont plus rejetés : « Indique les étapes clés », « Provide three examples »,
« Convertis le tableau en liste », « Ajoute les sources de chaque chiffre », l'exemple de l'invite sans recherche
web. Aussi : la langue se lit sur deux mots (« Shorten it » sous une réponse française est retiré), un domaine nu
ou un lien court (« bit.ly/… », « exemple-promo.fr ») rend la puce dangereuse, une étiquette coupée (borne du
schéma, article final, guillemet ouvert) fait retirer la puce au lieu de la raccourcir.

**Invite.** Règles ajoutées : faisable avec ce que la conversation contient (ni départ, ni hypothèse, ni fait
inventé sur l'utilisateur ; rien qui se serve d'une information ou d'un document que Bird vient de demander) ; pas
de suite passe-partout (traduire, raccourcir, résumer seulement un texte que l'utilisateur va diffuser) ; météo et
lieux : ce que les modules font vraiment ; une étiquette avec son complément, en français correct. Exemples
ajoutés : une météo, une liste de lieux, une demande d'informations sans suite (FR), une météo et un mail en
attente d'informations (EN). Invite : ≈ 1 700 jetons (préfixe statique), sortie ≈ 90 jetons.

**Mesure, notée sévèrement.** La note « faisable 0,96 » du § 18 surestimait : elle venait des motifs du code. Ici
chaque puce est relue à la main contre ce que les outils de Bird font avec ce que la conversation contient
(`docs/measures/followups-2026-11-28-strict.json` ; F = infaisable, G = passe-partout, redondante ou quasi doublon,
W = mal formulée). Trois bras sur les **mêmes 20 réponses** enregistrées : « livré » (ce que le premier passage
affichait), « avant » (sortie brute de l'ancienne invite, validation d'aujourd'hui), « après » (nouvelle invite
rejouée en réel sur l'endpoint, un appel par réponse, température 0 :
`scripts/followups_eval.py --replay docs/measures/followups-2026-11-28.json --out
docs/measures/followups-2026-11-28-replay.json`, puis `--strict … …-replay.json …-strict.json`).

| bras                                         | puces | faisable | utile    | bien formulée | irréprochables | tours avec une puce infaisable |
| -------------------------------------------- | ----- | -------- | -------- | ------------- | -------------- | ------------------------------ |
| livré (28/11, premier passage)               | 56    | 0,73     | 0,91     | 0,93          | 0,62           | 9/20                           |
| avant (ancienne invite, validation actuelle) | 46    | 0,87     | 0,93     | 0,96          | 0,78           | 6/20                           |
| **après (nouvelle invite)**                  | 44    | **0,91** | **0,95** | **1,00**      | **0,86**       | **2/20**                       |

Latence de l'appel (20 appels) : p50 1,9 s, p95 2,7 s, désormais hors du tour. Ce qui a disparu : les trois
« Fais un itinéraire vers… », l'itinéraire de métro depuis une gare jamais citée, le parking « avec son tarif »,
« Prévois mai » avec une baisse supposée, la carte météo, la comparaison avec la semaine dernière, « Traduis en
anglais » sous une météo ou une recherche, « Raccourcis la diapo de 2 slides » ; « Liste mes accomplissements »
est encore écrit par le modèle et retiré par le filet. Ce qui reste (lecture franche) : `mail_reply` — Bird dit ne
pas avoir le catalogue et propose de le reformater si on le colle, le modèle propose quand même trois actions sur
ce catalogue (`needs: write`, non vu par le code) ; « Ajoute une diapositive sur les tarifs » suppose des prix que
l'utilisateur n'a pas donnés ; deux puces peu utiles (l'adresse déjà donnée, un second graphique). Le modèle ne
choisit jamais `user` ni `none` sur ce jeu : le champ sert surtout à vérifier un module éteint ; les actions de
l'utilisateur restent tenues par l'invite et le filet. La règle « une information demandée n'est pas utilisée » a
été ajoutée après un premier rejeu (faisable 0,89, 3/20) : le second rejeu (tableau) est donc réglé sur ce jeu.

Cas fixes `NEXTSTEPS_CASES` (12, dont 4 nouveaux : faits demandés à l'utilisateur, musée sur la carte, météo,
tendance de ventes), en réel : 11/12 avec l'attente d'origine du cas `map_museum`, qui interdisait « horaires » ;
les horaires d'ouverture viennent d'OpenStreetMap dans la fiche lieux, l'attente a été corrigée après lecture
(12/12 sur la même sortie). L'ancien code passe 11/12 hors ligne, mais seulement parce qu'il ne propose aucune puce
sur les 4 nouveaux cas. Entraînement : `build_tools_mix.py` apprend le champ `needs` et 3 gabarits de plus
(météo, lieux, informations demandées sans suite).

### 18.2 Vérification avant fusion (28/11/2026, 20 demandes nouvelles)

Pour ne pas noter sur le jeu qui a servi à régler l'invite, **20 demandes jamais vues** (mail, annonce, présentation,
compte rendu, plan de formation, définitions, météo, lieux, conversion, jours ouvrés et fériés, tableau, graphique,
traduction, CV, salutation ; 2 en anglais), passées par l'application réelle (`HarnessBackend`, endpoint vLLM,
Colibri, routeur par défaut ; 69 générations). « Aujourd'hui » = `followups.js` de la branche de déploiement (puces
des widgets + `clarifyOptions`) sur les **mêmes réponses** ; « après » = ce que l'interface affiche (suites de Bird
validées, puis puces des widgets jusqu'à trois). Grille stricte, chaque puce relue à la main : **irréprochable** =
dans la voix de l'utilisateur, faisable par Bird ici avec ce que contient la conversation (ni fait inventé, ni action
de l'utilisateur), propre à la réponse et non redondante (ni avec la réponse, ni avec une autre puce), bien formulée
dans la langue de la conversation ; sinon F (infaisable), G (passe-partout, redondante, quasi-jumelle) ou W (mal
formulée, ou visant le mauvais objet). Détail : `docs/measures/followups-2026-11-28-verify.json`.

| bras        | puces | irréprochables | infaisables                                               | tours avec au moins une bonne puce |
| ----------- | ----- | -------------- | --------------------------------------------------------- | ---------------------------------- |
| aujourd'hui | 21    | 6 (0,29)       | 1 (« Ajouter « Participants » » sans participants connus) | 5/20                               |
| **après**   | 40    | **28 (0,70)**  | **0**                                                     | **16/20**                          |

Revendications de la revue 18.1 vérifiées en réel : le tour se termine à `final` (Envoyer revient à 2,5 s, les puces
arrivent à 4,5 s ; mesuré dans le navigateur sur l'endpoint), aucune réponse livrée marquée « interrompue », le reçu
compte l'appel en plus (2 574 → 4 376 jetons d'entrée sur le même tour, puis 4 844 jetons affichés dans la ligne de
consommation), aucune puce dans la mauvaise langue, aucune action de l'utilisateur (« Envoie tes expériences »
écrit pour le CV est retiré par `needs: user`), rien après « Salut, ça va ? ». Appel : p50 2,5 s, p95 3,1 s.

Corrigé pendant la vérification : deux suites qui ne diffèrent que d'un chiffre ou d'un mot (« Convertis 1000 € » /
« 500 € », « janvier » / « février 2027 », « en barres » / « en courbe ») ne font qu'une puce (`_near_twin`,
Jaccard ≥ 0,7 sur les mots) ; « Fais une version courte » n'est jamais proposé sous une réponse de moins de
600 caractères sans livrable (mail, fichier, présentation : là, raccourcir reste une vraie suite). Reste (lecture
franche) : « Traduis en anglais » sous un résumé ou un compte rendu, malgré la règle de l'invite ; une puce
redondante avec la réponse (« Calcule les jours ouvrés de 2027 » quand la réponse donne 254) ; sous un mail, une
suite du modèle et la puce fixe « Shorter » peuvent dire la même chose. Ces cas sont à porter dans les exemples
d'entraînement de la tâche `nextsteps`.

## 19. Bird se sert de ses outils au lieu de refuser (28/11/2026)

Retours réels de production : « fais un graphe de l'évolution de la natalité » → « Je ne peux pas générer de
graphique ici […] utilisez Excel » ; « Traduis ce mail en anglais » avec mail.txt → « Lecture du document : échec »
puis « je n'ai pas accès à votre bureau local » ; « qui est georges pompidoo » → recherche web et mandat faux ;
« une image » après un sujet → « pas accès à Internet ». Causes trouvées et corrections, à la racine :

- **Pas de garde contre le refus.** Le contrôle final (`refusal.py`) repère une réponse qui dit ne pas pouvoir faire
  ce qu'un outil du tour fait (graphique, fichier joint, Internet, image). Les mots ne sont qu'un indice : le modèle
  est renvoyé **une fois** avec les outils capables, réofferts même si le routage les avait écartés, et il décide
  de l'appel. Un second refus est livré tel quel. La relance a ses propres générations quand les recherches ont
  épuisé les étapes du tour (reproduit en réel : quatre recherches, puis « je ne peux pas générer le graphique »).
- **Pas de série officielle pour la natalité.** `get_statistics` connaît maintenant le taux de natalité (‰) et
  l'indicateur de fécondité (enfants par femme), séries Banque mondiale, avec leur source sur la courbe.
- **Le fichier joint introuvable.** Le modèle écrivait un chemin inventé (`Bureau/mail.txt`). `read_file` lit le
  fichier joint qui porte ce nom, quel que soit le dossier écrit, et ne sort jamais de l'espace de travail. Un nom
  faux renvoie la liste des fichiers présents.
- **La traduction rendue en français.** Une traduction demandée vers l'anglais (ou le français) et laissée dans
  l'autre langue est renvoyée une fois (`facts.translation_target`).
- **Les noms mal écrits.** Le catalogue du routeur couvre les personnes et demande le nom corrigé. Un mot à une ou
  deux lettres de celui de l'utilisateur compte comme le sien (`opendata_route.near_grounded`, jamais un autre
  nom). `lookup_entity` suit la suggestion d'orthographe de Wikipédia quand Wikidata ne trouve pas le nom demandé
  (jumeaux proches seulement).
- **« une image » après un sujet.** Le routeur peut ancrer le sujet dans la demande précédente (les mots de
  l'utilisateur et le mémo du serveur, jamais le texte du modèle). Les images sont filtrées sur le sujet que le
  harnais a cherché (`Run.picture_subject`). Vérifié en réel sur l'endpoint : le routeur répond `images`
  « cheval tigré » et « Mont-Saint-Michel ».
- Exemples du routeur (exemples guidés et cas d'évaluation/entraînement `router_data` : `typo_entity`,
  `picture_followup`). Le wip régex des suites d'images est retiré.

Mesure en réel sur la production (`scripts/refusal_eval.py`, 20 demandes fixes, un tour chacune, Réflexion Auto,
Mode Agent Auto). « Avant » = 9c10592, « après » = 996fcec. Détail : `docs/measures/refusal-eval-2026-11-28-*.json`.

| cas                                                                                                        | avant                   | après              | outils avant → après                                       |
| ---------------------------------------------------------------------------------------------------------- | ----------------------- | ------------------ | ---------------------------------------------------------- |
| `chart_natalite` (« fais un graphe de l'évolution de la natalité »)                                        | oui                     | oui                | make_chart, read_page, web_search → make_chart, web_search |
| `chart_pib`                                                                                                | oui                     | oui                | get_statistics → get_statistics                            |
| `chart_poll` (« … graphe des sondages au 2nd tour »)                                                       | oui                     | non                | make_chart, read_page, web_search → read_page, web_search  |
| `chart_user` (chiffres de l'utilisateur)                                                                   | oui                     | oui                | make_chart → make_chart                                    |
| `analyse_ventes`                                                                                           | oui                     | oui                | make_chart → make_chart                                    |
| `analyse_chomage`                                                                                          | oui                     | oui                | get_statistics → get_statistics                            |
| `analyse_abonnes`                                                                                          | oui                     | oui                | make_chart → make_chart                                    |
| `analyse_en`                                                                                               | oui                     | oui                | make_chart → make_chart                                    |
| `typo_pompidou` (« qui est georges pompidoo »)                                                             | non                     | **oui**            | web_search → lookup_entity                                 |
| `typo_macron` (« emanuel macron »)                                                                         | non                     | **oui**            | lookup_entity (rien trouvé) → lookup_entity                |
| `typo_hugo` (« victor hugot »)                                                                             | non                     | non                | lookup_entity → lookup_entity                              |
| `attach_translate` (mail.txt, vers l'anglais)                                                              | non (rendu en français) | **oui**            | read_file → read_file                                      |
| `attach_translate_en` (email.txt, vers le français)                                                        | oui                     | oui                | read_file → read_file                                      |
| `img_horse` (« une image » après le cheval tigré)                                                          | non                     | non                | web_search → web_search                                    |
| `img_msm` (« tu as une photo ? »)                                                                          | non · **refus**         | non, sans refus    | — → web_search                                             |
| 5 négatifs (haïku, salutation, définition, « comment faire un graphique dans Excel ? », traduction courte) | 5/5                     | 5/5                | aucun outil, aucun graphique                               |
| **total**                                                                                                  | **14/20, 1 refus**      | **16/20, 0 refus** | p50 4,9 s → 5,2 s                                          |

Pendant la mesure, entre les deux versions poussées (a0ba246), `chart_natalite` a refusé en réel (« je ne peux
pas générer le graphique ») : il a été reproduit sur l'endpoint, puis corrigé dans 996fcec (relance avec ses
propres générations et série de natalité).

Ce qui reste, constaté franchement :

- **Images.** En production, aucune image n'apparaît en ce moment, même pour une demande directe (« montre-moi
  une photo du Mont-Saint-Michel » : recherche faite, 0 image). Les résultats de recherche ne portent plus de
  vignettes depuis la nouvelle chaîne SearXNG → Brave. Le routeur choisit bien `images` sur les suites ; il faut
  une source d'images sous licence libre (Wikimedia Commons via `canvas/images.search_commons`) avec auteur et
  licence affichés. **Fait le 28/11/2026** (CANVAS § 12) : `backends.free_pictures`, 2 photos Commons CC BY-SA vérifiées en production.
- `chart_poll` : une réponse sourcée (56 % / 44 %), sans refus, mais sans courbe cette fois (« avant », elle avait
  tracé ; tour de recherche de 30 s, variance du modèle). Le rappel de graphique n'a pas de générations propres.
- `typo_hugo` : non expliqué. Wikipédia limite les appels depuis cet environnement (HTTP 429), donc non vérifiable
  d'ici. Hypothèse : un homonyme Wikidata exact « Victor Hugot » sans article.
- Les réponses « je n'ai pas accès à Internet » viennent aussi des exemples d'identité (`T["web"]` dans
  `birds/sources/identity.py` : « Pas par moi-même »). Ils sont à revoir au prochain réentraînement, pour un
  modèle qui a ses outils.

## 20. Marchés : actions, indices et ETF (29/11/2026)

Détail et sources : `docs/FINANCE.md`, section « Actions, indices et ETF ». Constat du propriétaire : « la finance
hors crypto ne se déclenche pas ». Cause mesurée : le choix de l'outil est bon, mais Vercel n'a pas de clé
`BIRD_TWELVEDATA_API_KEY`, et sans clé une demande d'actions n'est pas préremplie. Stooq a été revérifié : CSV
derrière une preuve de travail anti-robot, point « dernier cours » en 404, aucune licence. Il est écarté, et aucune
autre source sans clé n'autorise l'affichage. Ajouts : Euro Stoxx 50, Stoxx Europe 600 et 5 ETF (symboles relevés
dans les listes publiques de Twelve Data), formulations « comment se porte… » et « où en est… » pour un indice ou un
ETF, garde-fous contre l'identité d'une entreprise et les horaires d'une place.

Mesure sur un jeu fixe de 15 « oui » et 9 « non » (`scripts/bench_stocks_live.py`, faux LLM, sans réseau ; modèle de
production non appelé) :

|                         | avant       | après                 |
| ----------------------- | ----------- | --------------------- |
| analyseur, bon appel    | 7/15        | **15/15**             |
| fiche affichée avec clé | 8/15        | **15/15**             |
| fiche affichée sans clé | 0/15        | 0/15 (il faut la clé) |
| faux déclenchements     | 1/9         | **0/9**               |
| banc des déclenchements | 2 794/2 794 | **2 818/2 818**       |

## 21. Grapheur scientifique : `plot_function` (29/11/2026)

Demande du propriétaire : « un grapheur scientifique ». Bird trace désormais des fonctions y = f(x) (jusqu'à quatre),
des courbes paramétriques (x(t), y(t)) et polaires r(θ), en axes linéaires ou logarithmiques, avec les **points
remarquables calculés par le harnais** (racines, extremums locaux, intersections, ordonnée à l'origine, valeur en un
point) et la dérivée sur demande. Rien n'est demandé au modèle : il reçoit les valeurs exactes et les dit en une à trois
phrases ; la fiche vient du résultat de l'outil.

- **Sécurité** (`birds/harness/plotmath.py`) : jamais `eval`. Le texte est découpé en jetons, lu par une petite
  grammaire à descente récursive en arbre de tuples, puis évalué avec les seules fonctions de `math` d'une liste
  blanche (sin cos tan, leurs réciproques et hyperboliques, exp ln log sqrt cbrt abs floor ceil sign ; π, e, τ ; x, t,
  θ). Limites : 120 caractères, 80 nœuds, profondeur 24, nombres ≤ 1e9, quatre courbes ; une puissance qui déborde ou
  un point hors du domaine vaut NaN (jamais d'exception). Aucune requête réseau : l'outil ne passe pas par la garde
  d'egress parce qu'il ne sort pas.
- **Calcul** : 241 points par fonction (la grille des x est implicite), 301 par courbe paramétrique ou polaire ; fenêtre
  des y robuste (une asymptote n'écrase pas la courbe) ; **discontinuités coupées** quand le milieu d'un saut ne se
  trouve pas entre ses deux bouts (tan, 1/x) ; racines par changement de signe affiné par bisection (un pôle n'est pas
  une racine : |f| doit y être petit), racines doubles comme minima de |f|, borne comptée seulement si la fonction y
  change de signe (e^(−x²) ne s'annule pas en ±10) ; extremums comme zéros de la différence symétrique ; multiples de π
  écrits « π/2 », « −3π/4 ». Sans intervalle demandé, la fenêtre se resserre sur les points remarquables
  (x² − 4x + 3 : [−1,5 ; 5,5] plutôt que ±10) ; une formule trigonométrique prend [−2π ; 2π].
- **Fiche « Graphique scientifique »** (`birds/web/static/plot.js`, `plot.css`, chargés à la demande comme les
  graphiques) : axes gradués (multiples de π quand les bornes en sont, décades sur un axe log), grille légère, légende
  des courbes en notation lisible (« y = x² − 4x + 3 », « r = 1 + cos θ », la dérivée en pointillés), points marqués
  (creux pour une racine, pleins pour un extremum ou une intersection), liste des points, description textuelle pour
  les lecteurs d'écran, flèches du clavier pour parcourir les points, export PNG et **SVG** (le moteur de graphiques
  exporte maintenant aussi le SVG autonome), « Copier les points », source et licence (« Calcul de Bird sur votre
  expression — Libre réutilisation »), unités égales sur les deux axes pour une courbe polaire ou paramétrique, clair et
  sombre, 360 px et bureau.
- **Continuité** : 2 ou 3 suites cliquables écrites par le harnais (« … avec la dérivée », intervalle élargi, échelle
  logarithmique quand la fonction est positive, valeur en un point, θ jusqu'à 4π) ; chacune est une demande complète que
  l'analyseur relit, et le tour suivant réaffiche le graphique à jour sous le précédent.
- **Le modèle décide** : entrée de catalogue `plot_function(expr*, range, scale, derivative, at)` (famille `plot`),
  schéma d'outil, 161 exemples d'entraînement (`scripts/build_tools_mix.py`, famille `plot`, tous ancrés et non vetés),
  cas d'évaluation (`scripts/router_data.py` : familles `plot` et `plot_router`). Ancrage : chaque formule écrite par le
  modèle doit avoir **les mêmes valeurs** qu'une formule des mots de l'utilisateur (« x^2 - 4\*x + 3 » = « x² − 4x + 3 »),
  bornes et point parmi ses nombres (ou les bornes usuelles), échelle log et dérivée seulement si elles sont dites ; une
  courte relance (« et avec la dérivée ? ») s'appuie sur la demande précédente. Garde-fous contre les faux déclenchements
  connus : code ou tableur qui trace, comment faire, équation à résoudre, message sans formule ; `make_chart` est
  refusé quand les mots contiennent une formule à tracer (le grapheur la dessine, jamais un graphique de chiffres
  inventés). L'analyseur (`birds/harness/plot_intents.py`) n'est qu'un indice et le filet de secours.
- **Coût du catalogue** : 1 143 jetons en français (1 049 avant), 1 091 en anglais (986 avant), 3 924 caractères ;
  préfixe statique, gardé en cache par vLLM.

Mesure sur un jeu fixe de **33 demandes « oui » et 24 « non »** (`scripts/bench_plot.py`, dont les exemples du
propriétaire ; `scripts/bench_plot_live.py` : décision des analyseurs, tour complet sur un faux LLM, fiche construite
par le serveur ; sans réseau). Le modèle de production n'a pas été appelé : pas de point d'accès ni de clé dans cette
session ; le routeur a été mesuré avec le remplaçant scripté de `scripts/router_eval.py --fake`.

|                                                         | avant         | après                                                               |
| ------------------------------------------------------- | ------------- | ------------------------------------------------------------------- |
| fiche « Graphique scientifique » affichée (33 « oui »)  | 0/33          | **33/33**                                                           |
| bon appel des analyseurs (arguments compris)            | 0/33          | **33/33**                                                           |
| graphique de chiffres proposé à la place (`make_chart`) | 16/33         | **0/33**                                                            |
| faux déclenchements (24 « non »)                        | —             | **0/24**                                                            |
| routeur, famille `plot` (remplaçant scripté, hybride)   | module absent | 1,000 (routeur seul 0,947 : erreurs volontaires du remplaçant)      |
| `plot_router` (3 demandes que l'analyseur ne voit pas)  | module absent | 3/3 (routeur)                                                       |
| banc des déclenchements                                 | 2 818/2 818   | **3 550/3 550** (+ `plot` 57, `plot_vs_chart` 33, `plot_cross` 642) |

« Avant », 16 demandes sur 33 partaient en `make_chart` : le petit modèle aurait dû inventer une table de valeurs. Les
autres familles du banc sont inchangées ligne à ligne. Captures regardées : sin et cos sur [−2π ; 2π] (ticks en π,
racines, extremums, intersections ; puis la suite « avec la dérivée »), x² − 4x + 3, la cardioïde, e^(−x²) en anglais,
tan sur [−π ; π] coupée aux asymptotes ; 360 px et 1 280 px, clair et sombre (`scripts/plot_ui_smoke.js` : aucun tiers
contacté, aucune erreur CSP, pas de défilement horizontal).

### 21 bis. Le grapheur interactif dans la fiche (09/12/2026)

La fiche se manipule comme un grapheur de bureau, sans appel au serveur et sans rien retirer à ce qui précède. Le
premier affichage est **exactement** le résultat du harnais ; « Réinitialiser » y revient.

- **Trois modules sans DOM** (testés par `node --test`), chargés seulement quand une fiche s'affiche :
  `plot-eval.js` (lexeur, analyseur, évaluateur : miroir de `birds/harness/plotmath.py`, même grammaire, mêmes refus,
  mêmes arbres, mêmes valeurs ; ni `eval` ni `new Function`, la CSP reste stricte), `plot-calc.js` (échantillonnage,
  coupures aux asymptotes, fenêtre, racines, extremums, intersections, dérivée : miroir de `plot.py`) et
  `plot-live.js` (`PlotModel` : lignes, paramètres, fenêtre, retour à l'origine). `plot.js` garde le dessin et porte
  les gestes.
- **Règle de vérification.** Le harnais joint à chaque courbe de fonction sa formule lue (`src`). Le navigateur la
  relit, rééchantillonne et ne prend la main **que si ses valeurs concordent avec celles reçues** ; sinon la fiche
  reste statique, telle que le serveur l'a calculée. Une ancienne fiche sans `src` est relue depuis son libellé.
- **Déplacer et zoomer** : glisser, molette (après un clic dans le graphique, ou avec Ctrl/⌘, pour ne pas voler le
  défilement de la page), pincement, boutons + / − / recentrer. Les courbes sont rééchantillonnées sur la fenêtre
  visible, axes, grille et graduations (en π comprises) suivent. Échelles logarithmiques, courbes paramétrées et
  polaires comprises (unités égales conservées).
- **Clavier** (graphique focalisé) : flèches = déplacer, `+` `−` = zoomer, `0` = recentrer, `T` = suivre la courbe
  (← → le long de la courbe, ↑ ↓ changer de courbe), Page suiv. / préc. / Début / Fin = points remarquables,
  Échap = quitter. La lecture est annoncée (`aria-live`) avec les nombres au format de la fiche (virgule en français).
- **Panneau d'algèbre** : formule modifiable sur place (redessin en direct, erreur sous le champ, la dernière courbe
  valide reste), « + Fonction » (4 courbes au plus, comme l'outil), masquer / afficher, retirer, « Dérivée »,
  « Tangente » au point suivi (fonctions, axes linéaires).
- **Paramètres : dans le navigateur seulement.** Les lettres `a b c d k m n p q` laissées libres dans une formule
  éditée deviennent des curseurs (valeur 1, de −5 à 5, pas 0,1, réglables ; 6 au plus). La grammaire Python ne les
  accepte pas, volontairement : l'outil appelé par le modèle continue de refuser une lettre inconnue plutôt que de
  tracer une courbe dont une valeur serait inventée. Seule extension côté Python : les suites d'exposants en
  caractères (`x⁵`, `x⁻²`, `x¹⁰`), pour que tout libellé affiché se relise.
- **Points remarquables** recalculés sur la fenêtre visible après une modification ou un zoom, avec la méthode du
  harnais ; description textuelle, tableau, copie, PNG et SVG suivent l'état affiché, et le sous-titre le dit
  (« vue déplacée », « modifié dans la fiche »).
- **Limites connues** : les modifications ne survivent pas au rechargement de la page ; l'intervalle de t ou θ ne se
  modifie pas dans la fiche ; pas de tangente en échelle logarithmique ni sur une courbe paramétrée ou polaire.

Mesures : parité Python / JS sur plus de 9 000 valeurs, les arbres, les refus, les libellés et les points
(`tests/test_plot_parity.py`) ; les 33 fiches du banc sont reprises par le navigateur avec les points du harnais ;
`scripts/plot_ui_smoke.js` (zoom, lecture, glisser, édition, curseur, erreur, retour) à 1 280 px clair et 360 px
sombre. Poids : +94,6 ko de statique, chargés à la demande.

## 22. Rechercher avant de rédiger : la fiche du sujet (02/12/2026)

Signalement du propriétaire : « je demande à Bird de créer un powerpoint ou un doc sur quelqu'un ou quelque chose mais
il omet de faire des recherches dessus, du coup il hallucine ». Causes trouvées : `agent.route()` retire la recherche
à toute demande de fichier sans mot « web » (17 des 21 demandes du jeu fixe) ; Colibri et Hirondelle (le choix du
client quand la réflexion est coupée, et les seuls niveaux de Bird local 8k) ne cherchent rien ; à Faucon, chaque
diapositive cherche sur son titre, jamais le sujet lui-même ; les faits du plan (la mémoire du modèle) passaient pour
des faits ; la vérification ne regardait que les chiffres (années 1900-2100 exclues), ni les dates, ni les citations.

**Le modèle décide.** Le module `office` du routeur porte deux arguments optionnels : `subject` (le sujet réel,
recopié des mots de l'utilisateur) et `research` (`entity` | `topic` | `none`). `router.validate` rejette un sujet qui
ne partage aucun mot avec la demande ou qui porte une consigne (`_office_subject`) ; un argument « souple » invalide
est retiré seul, jamais le module (`catalog.Arg.soft`). Trois exemples courts dans le prompt (un powerpoint sur
Marie Curie, des chiffres du T3, un pitch fictif ; Ada Lovelace et « our Q3 numbers » en anglais). `Plan.subject()`
le rend au harnais ; la décision est mémorisée pour le tour (`agent._router_memo`), le canevas et le chemin agent
font le même appel. Routeur coupé : `grounding.hint` (le sujet après « sur / about »), gardé **seulement** si
Wikipédia a une vraie fiche dont le titre est ce sujet (une page d'homonymie, « Mercure (planète) » pour « Mercure de
France », un nom inconnu : aucune fiche, rien d'affiché, aucune recherche web sur une supposition).

**Filet de sécurité, jamais déclencheur** (`grounding.veto`) : pièce jointe, deux chiffres ou plus dans la demande,
notes collées, possessif lié au sujet (« sur notre bilan », « Jean-Marc Dupuis, mon voisin », « our Q3 numbers »),
genres écrits pour soi (règlement intérieur, compte rendu, fiche de poste, lettre de motivation, pitch…), modèle
vierge, fiction. Le veto l'emporte aussi sur le routeur.

**La fiche** (`grounding.build`) : `lookup_entity` par l'appel d'outil du harnais (validation, garde d'egress,
analyse d'injection, créneau Wikimedia, cache 7 jours) ; résumé Wikipédia (CC BY-SA 4.0) coupé à 3 phrases et 4 faits
Wikidata datés (CC0). Pour un thème (`topic`) ou sans fiche : une recherche web (3 extraits), et à Faucon une page
lue réduite par `crew_checks.evidence`. Au plus 6 lignes numérotées, 900 caractères (≈ 250 jetons), 6 s (8 s à
Faucon), jamais au-delà de l'échéance − 30 s. Sans egress (`lookup_entity` non autorisé) : statut `unavailable`, aucun
appel. Bird local : `lookup_entity` interroge Wikipédia depuis la machine (aucune clé serveur, pas de relais
nécessaire) ; Colibri et Hirondelle recherchent donc aussi en local.

**Utilisation.** Canevas progressif (« présentation », « document ») : la fiche est faite avant le plan, à **tous**
les niveaux, donnée au plan (« Faits établis sur « X » ») et à chaque rédaction juste après la demande (préfixe
partagé), ses sources numérotées comme les autres. Chemin des outils entraînés (« powerpoint », « ppt », « doc ») :
`Agent._ground` ajoute la fiche numérotée au message du tour, affiche l'étape `lookup_entity` (fiche d'entité, étape
automatique), garde `web_search` / `read_page` retirés (la ligne 68 reste vraie). Rien trouvé : le prompt dit de
rester général, sans date, chiffre, citation ni nom absent de la demande ; le fichier porte un encadré
« Rédigé sans recherche : aucune source trouvée sur X — noms et dates à vérifier » et le chat le dit.

**Audit avant livraison** (`grounding.audit_block`, `audit_args`) : dès qu'il existe une fiche ou des faits du web, un
point (ou une phrase) qui écrit une année absente des sources et de la demande (`crew_checks.dates`, années 1000-2100 ;
l'année en cours et la suivante permises), une citation que les sources ne portent pas à 80 % (`quote_supported`) ou
un chiffre non sourcé est retiré ; une citation d'auteur générique (« auteur inconnu », « citation inspirée de »,
« Expert en… ») l'est toujours. Les noms propres absents des sources sont **comptés** (`unsupported_names`), jamais
retirés seuls (changement à mesurer à part). Les faits du plan qu'aucune source ne porte deviennent une intention
(« pistes non vérifiées »), ne servent plus à valider un chiffre ni à remplir une diapositive vide (remplie depuis la
fiche). `make_slides` / `make_document` passent par le même audit et listent les sources de la fiche avec leur
licence.

**Visible.** Le canevas envoie la liste d'étapes (`plan` : recherche, plan, rédaction, vérification ; `plan.js` gagne
l'état `running` avec `aria-busy` et une note d'une ligne : « Wikipédia · Wikidata — 2 sources », « aucune source
trouvée ») ; elle reste repliée sous la réponse. La ligne du chat : « Sources : 3 · 2 affirmations retirées faute de
source ».

**Mesures** (`docs/measures/research-before-writing-2026-12-02.md`) : banc 6 872 → 6 913 / 6 913, familles existantes
identiques, famille `grounding` 41 / 41 (0 recherche à tort sur 20 cas de matière propre) ; `router_eval --fake`
inchangé (0,962 / 0,989 / 0,970), `--grounding` sujet 0 → 21 / 21 ; scénario scripté (année inventée et citation
d'auteur inconnu sur chaque diapositive) : 12 années et 12 citations non sourcées laissées → 0 à Colibri, Hirondelle et
Faucon. Prompt du routeur : +463 caractères FR. Mesure en direct (fiche trouvée, entité juste, temps du premier slide,
vrai routeur 4B) : `scripts/grounding_eval.py`, à faire sur l'endpoint.

**Revue du 02/12/2026** (corrections, mesures au tableau 5 du fichier de mesures) :
- *Veto étroit.* Durs (gagnent toujours) : pièce jointe, notes collées (aussi « ci-dessus », « ci-joint », « que je t'ai
  envoyé », ou un renvoi « ça » juste après des notes collées), possessif **sur** le sujet (« sur notre bilan », « de
  mon projet », « X, ma boîte », « avec nos chiffres », « interne »), modèle. Faibles (le sujet nommé par le routeur
  les emporte) : chiffres (un nombre de diapos, « Apollo 11 », « 14 juillet » ne comptent plus ; un montant ou un
  pourcentage oui), genre écrit pour soi **quand il est le livrable** (« rédige le compte rendu », pas « sur la Charte
  des Nations unies »), fiction **quand elle est écrite** ou inventée (« un conte », « une ville imaginée », pas « et le
  poème L'Albatros »). « Pour mon exposé / for my class » n'est plus un possessif sur le sujet.
- *Routeur muet.* Le routeur choisit un deck ou un document sans `subject` (ou aucun module sur une demande de fichier) :
  l'indice des mots, gardé seulement sur une vraie fiche, comme routeur coupé. `research: "none"` explicite est
  respecté. Exemples « télétravail », « réchauffement climatique », « cargo bikes », « CRM » : `research: "topic"`.
  Un sujet nommé dans la demande précédente est accepté (« fais-en un powerpoint »).
- *Indice routeur coupé.* N'envoie qu'un nom d'allure publique : au plus 5 mots, une majuscule écrite par
  l'utilisateur, ni première ou deuxième personne, ni affaire privée (licenciement, maladie, salaire…), ni « un X
  nommé Y », ni consigne (`guard.scan_injection`). La porte du chemin agent est `grounding.wants_file` (« ppt »,
  « exposé », « dossier », « fiche », « biographie » compris), la même que le banc.
- *Fiche.* Le titre de la fiche doit nommer le sujet aussi pour un sujet du routeur, et un descriptif de la demande
  (« Paul Martin, directeur commercial chez Decathlon ») doit se retrouver dans la fiche : sinon homonyme refusé
  (`ambiguous`), recherche web ensuite. Chaque appel tourne sous l'échéance réelle (fil + `result(timeout)`) : un
  Wikipédia lent rend `unavailable` (« la recherche n'a pas pu être faite »), jamais 12 s × 4. Un résultat marqué
  (injection) n'est jamais utilisé et marque le tour (`run.flagged`) ; chaque extrait passe `scan_injection`,
  `defang`, `redact` ; des extraits web s'annoncent « extraits de recherche web, à recouper », jamais « sources
  vérifiées ». Seule l'étape réussie (la fiche) est affichée.
- *Audit.* Aussi sans source (sur les mots de l'utilisateur seuls) ; titre, sous-titre, titres de diapositive (date
  retirée du titre, pas le titre), notes, intertitres ; une diapositive ou une section dont tout est retiré part ;
  une année doit être portée **près du même événement** (naissance, mort, mariage dits de plusieurs façons ; jour et
  mois aussi) ; siècles, nombres en lettres devant un objet compté (« trois prix », « trente-six ans », « mille neuf
  cent neuf »), discours indirect (« a déclaré que »), lien de parenté vers un nom absent (« fille d'Albert Einstein »).
  Preuve : la demande, **tous** les messages de l'utilisateur, les fichiers lus, et la version éditée ; ce qu'elle
  contenait n'est jamais réaudité. Sans source, le sous-titre du fichier dit « Rédigé sans recherche » et le harnais
  l'ajoute à la réponse (chemin entraîné et repli `a2.run` du canevas).
- *Édition.* Une modification d'un deck ouvert ne lance jamais de nouvelle recherche : seul le sujet de la version
  éditée (sa source Wikipédia, `grounding.subject_of`) est repris, et seul ce que le tour ajoute est audité.
- *Canevas.* `_research_choice` passe l'historique au routeur (même clé de mémo que `plan_for`). Les faits du plan ne
  sont rétrogradés en intentions que sur un sujet recherché.
- Non fait : mode sécurisé non branché dans le harnais (`lookup_entity` non autorisé y donne déjà `unavailable`) ;
  puces « Ce n'est pas le bon X » ; captures.
- *Bird lui-même (02/12/2026, `docs/measures/deck-about-bird-2026-12-02.md`).* Quand le sujet que le modèle nomme est
  Bird (« Bird Models », « Bird S 4B », « Arthur Dubrou », ou « Bird » près de mots de son monde : IA, investisseur,
  assistant), la source de la recherche est la fiche officielle `about_bird` (dossier de presse, locale ;
  `catalog.RESEARCH_SOURCES["own"]`, `about_intents.research_subject` / `research_hint`, `Choice.own`), jamais le web :
  un résultat qui parle de « Bird » parle d'un autre Bird (trottinettes, oiseau, film) et n'est ni demandé ni gardé
  (`progressive._BIRD_WORD`). Les faits sont injectés en tête, cités vers la page Presse, et seuls (audit des
  chiffres sur le corpus du dossier de presse). Images : les visuels de Bird (`birds/canvas/brand.py`, dessinés depuis
  les logos officiels par `press/src/deck_visuals.py`), crédités « Bird Models », jamais une photo d'oiseau ; les
  autres images de la présentation sont cherchées comme d'habitude, un oiseau de banque d'images y est refusé.
  Un autre Bird ou un autre Arthur n'a jamais ni la fiche ni les visuels (banc `grounding_own`).

## 23. Dessins : `draw_scene` (02/12/2026)

Le propriétaire veut un outil de dessin pour les personnes qui demandent un dessin. Un modèle de 4 milliards de
paramètres ne produit pas d'images en pixels et ne trace pas de géométrie fiable. Bird **compose donc des formes déjà
dessinées et vérifiées** :

- 72 primitives, publiées en CC0 (`birds/harness/draw_lib.py`) ;
- le modèle choisit des noms dans une liste fermée, avec x, y, une taille et une couleur ;
- le harnais vérifie la scène, la met en page et la rend en SVG à partir d'une liste blanche (`birds/harness/draw.py`).

Matplotlib a été écarté pour trois raisons : il n'est pas installé, le code généré demande un bac à sable, et la
géométrie n'en serait pas plus fiable. Les chemins SVG libres ont été écartés aussi : les proportions sont
imprévisibles. Le fonctionnement détaillé est dans `docs/DRAW.md`.

**Décision par le modèle.** Le routeur choisit `draw_scene` (une entrée de catalogue). Un second appel structuré, le
composeur, écrit la scène, comme le fait `analysis/planner.py`. Le rôle des règles écrites à la main se limite à trois
choses :

- l'indice et le repli quand le routeur est coupé (`draw_intents.draw`, `draw.compose_rules`) ;
- le veto contre les demandes qui ressemblent à un dessin sans en être (formule, chiffres, diagramme, code, photo,
  marque, personne réelle, tutoriel, sens figuré) ;
- le garde d'ancrage : chaque chose que la demande nomme figure dans le dessin.

**Continuité.** L'application renvoie la scène affichée (`Message.drawing`). Chaque modification réaffiche la
version n + 1, avec ses 2 à 3 suites et l'historique des versions, et on peut revenir à une version antérieure.

**Mesures.** Le détail est dans `docs/measures/drawing-2026-12-02.md`.

- `trigger_bench` passe de 11 253 / 11 253 à 12 815 / 12 815. Les familles existantes sont identiques ligne par ligne.
- Familles `draw` hors ligne : analyseur 73 / 73, veto 76 / 76, modifications 21 / 21, `draw_cross` 1 223 / 1 223.
- Composeur en ligne : 35 scènes valides sur 35 ; formes nommées présentes 33 / 35 avant le garde et 35 / 35 après ;
  mise en page telle qu'écrite 31 / 35, corrigée par `normalize` ; 2,1 s et 95 jetons en médiane.
- Routeur en ligne : 38 / 38 oui et 38 / 38 non après les vérifications du harnais. Le modèle, pas encore entraîné sur
  ce module, choisit le dessin sur 15 des 38 non, que le veto écarte tous.
- Modifications, comparaison A/B : opérations 3 / 3 une fois la clé `value` lue (1 / 3 telles qu'écrites) ; scène
  entière 3 / 3, mais elle perd la version précédente. On garde les opérations.
- Catalogue : +186 caractères en français, environ +50 jetons (ESTIMÉ, le tokenizer n'est pas installé ici).

**Version 2 (03/12/2026).** Le propriétaire a trouvé l'outil « un peu simpliste, il fait toujours la même chose ».

Ce qui a changé :

- **Composeur.** Il n'écrit plus de coordonnées. Il remplit une spécification (`draw_build.SPEC_SCHEMA`) :
  composition, lieu, moment, météo, saison, palette, style, sujet avec pose et accessoires, relations, `unmet`. Les
  gabarits du harnais la mettent en page.
- **Bibliothèque.** Elle passe de 72 à 159 formes, avec 44 poses ou variantes et 12 accessoires.
- **Styles.** Cinq styles réels, dont trois appliquent des filtres SVG de valeurs fixes.
- **Variété.** Une variante déterministe par demande, et la suite « Une autre version ».

Mesures hors ligne sur un jeu fixe de 46 demandes (`docs/measures/drawing-v2-2026-12-03.md`) :

- paires presque identiques : 23,8 % → 0,9 % ;
- refus : 10 → 1 (le plan, envoyé au diagramme) ;
- mauvais sujet : 4 → 0 ;
- éléments demandés présents : 47 / 61 → 72 / 72 ;
- styles appliqués : 0 / 5 → 5 / 5 ;
- `trigger_bench` : 14 145 / 14 145.


## 24. « Zéro chiffre inventé » : chaque chiffre de la réponse relu dans les résultats (04/12/2026)

Chaque chiffre d'une réponse est retrouvé, recalculé ou signalé. Le module `birds/harness/figures.py` est
déterministe et n'appelle aucun modèle. Il extrait les nombres, pourcentages, montants, quantités, dates et heures,
en formats français et anglais. Il les rapproche ensuite des résultats du tour : calculatrice, tableaux analysés,
fichiers lus (avec la page), résultats d'outils (avec la source et la licence de la fiche), le message de la
personne et ses messages précédents.

**Statuts.**

| statut | quand | couleur |
| --- | --- | --- |
| **retrouvé** | la valeur est dans un résultat, arrondi toléré (une demi-unité du dernier chiffre écrit, plus large après « environ ») | vert |
| **calculé** | une valeur simple refaite par Bird à partir des nombres d'**un même** résultat : différence ou somme de deux nombres, part d'un total, variation en %, écart en points, taux appliqué sur une ligne de taux (TVA, remise), total d'une colonne ; ou écart de deux chiffres retrouvés dans la même phrase ; ou calcul « a × b = c » écrit dans la réponse, juste, **dont chaque donnée est retrouvée**. La formule est affichée. | vert |
| **repère historique** | une **année seule**, vieille d'au moins deux ans, dans une phrase d'histoire publique (révolution, loi, guerre, traité, inauguration…) | gris, trait plein fin |
| **non vérifié** | tout le reste, y compris une date complète ou une année sur une entreprise, un contrat, un document de la personne ; un calcul juste sur des données non retrouvées est dit « calcul juste, données non vérifiées » | ambre, tirets, jamais vert |

Garde-fous contre les faux verts (revue du 04/12/2026) :

- **Hasard mesuré.** Une valeur n'est dite calculée que si le hasard l'explique mal : on compte les valeurs
  dérivables du résultat qui tombent près d'elle (bande de ±50 %) et on en déduit le nombre attendu de coïncidences
  dans la fenêtre d'arrondi. Plus la réponse lie la valeur à ses opérandes, plus ce nombre peut être grand : seul
  ≤ 0,003 (opérandes écrits ensemble) ; mot du sujet en commun ≤ 0,06 ; sujet propre de chaque opérande nommé ≤ 0,35 ;
  un opérande cité dans la même phrase et retrouvé ≤ 1,5. Au-delà, jamais : 40 lignes d'un tableau s'additionnent
  en n'importe quoi. Seuls comptent les mots qui distinguent les lignes (« Facture 12 », présent partout, ne lie rien).
- **Jamais entre deux résultats.** Les paires viennent d'un même résultat ; un taux ne s'applique qu'à un montant de
  la même phrase.
- **Le message de la personne** ne confirme un chiffre que s'il parle du même sujet (« je gagne 3 200 € » ne confirme
  pas « votre retraite sera de 3 200 € ») ou si la réponse en reprend un autre chiffre dans la même phrase.
- **Années.** Un nombre de 1500 à 2099 n'est une année qu'avec un contexte d'année (« en », « depuis », « exercice »,
  « de 2020 à 2024 », « (2019) », en-tête de tableau) ; sinon « 1800 exposants » ou « 1650 par mois » restent des
  nombres vérifiés comme tels.
- **Durées.** « 3 h », « 2h de pause » sont des durées, pas des heures ; une heure demande un contexte (« à 14 h »,
  « de 9 h à 18 h »).
- un arrondi court exige un mot du sujet en commun ; un chiffre à un seul chiffre significatif n'est jamais
  « arrondi » ; pas de somme de températures, de pourcentages ou de vitesses ; un identifiant n'est jamais un
  opérande ; un « % » n'est jamais le « 13 » de « Ligne 13 ».
- **Titre de page.** L'origine d'une page lue s'affiche « domaine — titre », jamais le seul titre de la page.

**Bornes de temps.** Extraction linéaire (carte de positions), résultats lus sur leurs 40 000 premiers caractères,
2 000 chiffres par texte, 300 chiffres par réponse, 60 opérandes par résultat, index des valeurs (recherche
dichotomique), budget de 1,5 s : au-delà, le rapport dit combien de chiffres il a laissés (`omitted`, `partial`).
Mesuré : fichier de 5 000 lignes et réponse de 300 chiffres 24 s → 0,8 s ; CSV collé de 88 ko 8,6 s → < 1 s ;
200 ko de chiffres 52 s → 0,2 s. Un nombre de plus de 24 chiffres est ignoré (jamais d'`OverflowError`).

**API publique**, réutilisable par le module FEC :

- `extract(text, lang)` ;
- `reconcile(text, evidence, lang, today=)` ;
- `Evidence` ;
- `evidence_of(messages, steps, widgets, sources, lang)` ;
- `check(...)`, qui renvoie le rapport porté par l'événement `answer` sous `figures` ;
- `unmatched`, `repair_nudge`.

**Interface** (`figures.js`, `figures-data.js`, styles dans `agents.css`, à côté de la carte de l'équipe, textes FR/EN dans `answers-i18n.js`) :

- **Soulignement.** Chaque chiffre est souligné de la couleur **et** du style de son statut (pointillé retrouvé ou
  calculé, trait plein fin repère historique, tirets non vérifié). Les années retrouvées ne sont pas soulignées
  (encombrement), la carte les liste. Chaque chiffre est posé sur l'occurrence lue par le serveur (`start`) : le
  « 1500 » d'un loyer, pas celui de « l'article 1500 » qui le précède.
- **Clavier.** Un seul arrêt de tabulation pour les chiffres d'une réponse, les flèches passent de l'un à l'autre.
- **Origine.** Entrée ou un toucher ouvre l'origine : statut, résultat, page du fichier, ligne citée, formule, lien
  de la source, licence. Au clavier, l'origine prend le focus (lue par le lecteur d'écran) et décrit le chiffre
  (`aria-describedby`) ; Échap la ferme et rend le focus au chiffre.
- **Carte « Vérifications faites ».** Elle affiche le badge « 8/10 chiffres retrouvés », les chiffres à vérifier en
  premier, et, sous la carte même fermée, trois suites quand un chiffre n'est pas vérifié : sourcer, recalculer,
  réponse sans eux. Une réponse longue liste ses 80 premiers chiffres et dit combien elle en laisse.
- **Ce qui est affiché.** Tout vient du rapport du serveur, rien du texte du modèle.

**Tour de réparation**, seulement en Faucon, Chouette et Albatros, **derrière son propre drapeau, coupé par défaut**
(`BIRD_FIGURES_REPAIR=on`) tant qu'il n'est pas mesuré en réel (longueur des réponses, chiffres retirés à tort) :

- Après la vérification du Mode Réflexion, si des chiffres ne sont retrouvés nulle part, le brouillon repart une
  fois au modèle. Le message nomme ces chiffres et demande de les recopier depuis leur résultat, de les calculer avec
  `run_python` ou de les retirer.
- Pas de réparation après une correction de Réflexion, ni sur une question, ni au-delà du budget du niveau, ni quand
  le tour n'a que les mots de la personne (aucun résultat d'outil, fichier, fiche ou tableau calculé).
- La note de données ajoutée au message par le harnais (tableau analysé) compte comme « tableau », comme la fiche de
  données de l'événement `answer` : le tour de réparation et la carte jugent un chiffre de la même façon.
- Une erreur de la vérification ne coûte jamais le tour (elle est journalisée, la réparation est sautée).
- Colibri et Hirondelle ne réparent jamais : ils affichent seulement le rapport.

**Mesures.** Jeu fixe de 155 réponses et 403 chiffres annotés, plus deux jeux de contrôle. Détail dans
`docs/measures/figures-2026-12-04.md`.

| mesure | avant (contrôle exact) | v1 | après la revue |
| --- | --- | --- | --- |
| précision | 98,56 % | 100 % | **100 %** |
| rappel | 63,86 % | 94,39 % | **94,08 %** |
| non rapprochés | 47,06 % | 23,39 % | **24,53 %** |
| inventés attrapés | 96,15 % | 98,72 % | **100 %** |
| faux verts, jeu adverse (1 189 chiffres inventés à côté de 10 à 80 valeurs) | — | 8,41 % | **0,08 %** |

- **Seuils de lancement atteints** (précision ≥ 98 % sur les jeux annotés, faux verts ≤ 1 % sur le jeu adverse) : le
  module est actif par défaut, et `BIRD_FIGURES=off` le coupe.

**Limites connues.** Ces cas ne sont pas reconnus et restent « non vérifié » :

- produits et divisions par un facteur absent des résultats (× 24 mois, moitié) ;
- écarts entre dates ;
- calculs en deux étapes ;
- durées et petits entiers sans unité (moins de 13), qui ne sont pas extraits.

Commandes :

```
.venv/bin/python scripts/figures_eval.py [--set annotated|holdout|holdout2|adversarial] [--before] [-v] [--json …]
.venv/bin/python -m pytest -q tests/test_figures.py
node --test tests/js/figures.test.mjs
node tests/e2e/figures.spec.js
```

## 25. Tableau compilé de sources publiques : « fais pour tous les episodes » (04/12/2026)

Signalement : après une réponse sourcée sur les audiences de la Star Academy 2026, Bird a renvoyé quatre fois le même
bloc « Ce que je vous demande / Format utile ». Il demandait à la personne des dates publiques et n'appelait aucun
outil.

Ce qui suit est rejoué sur les quatre tours dans `tests/test_compile_followup.py`.

- **Le sujet suit la conversation.** `turnchecks.conversation_subject` renvoie la dernière demande qui nomme le sujet,
  sinon la dernière recherche du mémo. Le routeur le reçoit dans `previous_summary` (« sujet de la conversation : … ;
  recherches : « … » ; sources : … »).
- **Le module `compile_table` (indice).** Le modèle le choisit, guidé par des exemples, dont un négatif sur des
  données collées. L'indice des analyseurs (`router.compile_call`) ne sert qu'en repli.
- **Le web reste ouvert.** Une suite de conversation qui s'appuie sur un tour sourcé (`turnchecks.leans_on_history`)
  n'est plus jugée autonome. Le plan y ajoute une recherche.
- **Équipe Compile** (`birds/harness/compile_table.py`, Mode Agent, boucle bornée) :
  - plan d'au plus 8 requêtes ;
  - recherches, puis lecture des pages ;
  - relevé `record_rows`, chaque ligne avec sa citation ;
  - vérification par le code : la citation doit figurer dans la page, avec la clé de la ligne (chiffres ou ordinaux)
    et ses chiffres ; sinon la case est vidée. Les dates de la citation (jour, année) et le numéro de la clé ne
    comptent jamais comme valeur d'une case, ni comme numéro d'épisode (`_value_text`, `_key_ok`) ;
  - tableau écrit par le code : colonne Source, « non trouvé », au plus 60 lignes, « N trouvés sur M au total »
    (jamais « diffusés » : un total annoncé compte des épisodes pas encore diffusés) ;
  - carte tableau `matrix` et section « Ce que Bird a fait ».

  L'application web la lance par `crew_web.compile_decision` : le routeur décide, l'indice ne sert qu'en repli.
- **Garde-fous de fin de tour** (`agent._gather_check`) :
  - une réponse quasi identique à la précédente est renvoyée une fois, avec le web de nouveau proposé ; la deuxième
    est remplacée par une question courte et précise (`NO_REPEAT`, ou `NO_REPEAT_OFFLINE` sans web). Seule la
    boucle du signalement est visée (`turnchecks.stuck_repeat`) : une réponse qui demande des données à la personne,
    répétée. Jamais une recette, une salutation, ni une réponse que la personne a demandé de répéter ;
  - une réponse qui demande des données publiques est renvoyée une fois (`PUBLIC_DATA_NUDGE`) ;
  - une offre « si vous me donnez… » finale est retirée quand le web est proposé.

  Les données propres à la personne (« mes ventes ») restent demandées.

Mesures, détail dans `docs/measures/compile-table-2026-12-04.md` :

- banc des déclenchements : **16 375 → 16 453 / 16 453**, dont 78 cas nouveaux (familles `compile`, `compile_web`,
  `compile_repeat` et `compile_asks_public`, toutes à 100 %) ; aucune régression ;
- capture de démonstration : 40 vérifications sur 40.

```
.venv/bin/python -m pytest -q tests/test_compile_followup.py
.venv/bin/python scripts/bench_compile.py
.venv/bin/python scripts/compile_live.py --json out/compile_live.json [--team]   # point d'accès réel
node scripts/compile_ui_smoke.js                                                # serveur --demo
```

## 26. Bird se relit avant de répondre : auto-vérification, raisonnement tenu, réponses jamais coupées (06/12/2026)

Code : `birds/harness/selfcheck.py` (nouveau), `reflexion.py`, `agent.py`, `persist.py`, `canvas/progressive.py`,
`web/canvas_web.py` · tests : `tests/test_reflexion.py`, `tests/test_canvas_edit_check.py`,
`tests/test_canvas_progressive.py`, `tests/test_reasoning_scenarios.py` · scénarios : `scripts/reasoning_data.py`,
`scripts/reasoning_scenarios.py` · entraînement : `build_tools_mix.py` (tâche `selfcheck`).

**L'audit (ce qui s'arrêtait trop tôt).** (1) La vérification avant réponse n'était que du code : calculs refaits et
recouvrement de mots, à partir de Faucon ; Hirondelle (la plupart des demandes) et Colibri ne vérifiaient rien, et une
réponse qui couvrait un point sur trois, promettait « je vais chercher » ou concluait « je n'ai pas trouvé » partait
telle quelle. (2) Le budget de réflexion ne mordait jamais : Bird réfléchit 150 à 520 caractères de lui-même, puis
répond. (3) Une réponse coupée par `max_tokens` était livrée coupée ; une réflexion coupée par la longueur donnait une
réponse vide. (4) Auto pouvait choisir Colibri pour une vraie question. (5) Canevas : aucune relecture du plan par
diapositive, une diapositive coupée restait coupée, une modification à moitié appliquée était annoncée comme faite,
les reprises tournaient sans niveau de réflexion, et une modification à laquelle le modèle répondait par l'outil de
fichiers créait un **second document**.

**Auto-vérification par le modèle** (`selfcheck.judge`). Après le brouillon, un appel court en sortie structurée
(≤ 220 jetons, température 0, schéma `{"verdict": ok | revise, "issues": [...], "action": none | rewrite | search}`
validé par `selfcheck.parse`, invite statique en préfixe pour le cache) relit la réponse contre la demande et contre
ce que les outils ont rendu : demande entièrement couverte ? rien d'annoncé sans être fait ? un abandon alors qu'une
recherche reste possible ? Le modèle juge ; le code ne fait que valider le format. `revise` → **un** rappel qui cite
les défauts, et le modèle réécrit ; `search` rouvre les outils web retirés et Bird cherche encore au lieu de dire
« je n'ai pas trouvé ». 1 tour en Hirondelle, 2 en Faucon, 3 en Chouette et Albatros ; un tour qui ne trouve rien de
neuf s'arrête (`Critic.stalled`) ; une réécriture plus pauvre que le brouillon est refusée (`selfcheck.keeps`).
Ouverture garantie : endpoint sans sorties structurées, verdict illisible, moins de 25 s restantes, appel de plus de
8 s → le brouillon part, jamais d'erreur. Le champ `answer.reflexion` porte `critic` (tours, défauts trouvés, recherche
relancée) ; l'état « Bird vérifie et complète sa réponse… » s'affiche pendant le tour.

**Raisonnement tenu.** Budgets relevés (tableau du § 16). **Trame** (Faucon et au-delà) : la réflexion s'ouvre sur
une amorce écrite par le harnais (« Je prends le temps de raisonner avant de répondre, étape par étape. 1. Ce qui
est demandé exactement, point par point : » ; après un résultat d'outil, ce que les résultats établissent et ce qui
manque encore ; après un rappel, ce qui n'allait pas et comment le corriger : `reflexion.SCAFFOLD`) ; c'est le modèle qui raisonne, l'amorce l'empêche de sauter à la réponse. `BIRD_THINK_SCAFFOLD=off` la
retire (bras « avant » d'une mesure). **Plancher d'Auto** : une vraie question n'est plus traitée en Colibri (Auto
remonte à Hirondelle, sauf salutation ou remerciement ; le choix explicite de Colibri reste respecté).
**Réponse coupée** : une réponse arrêtée par `max_tokens` est continuée là où elle s'arrête (jusqu'à 3 reprises,
`_continue_cut`, arrêt sur répétition) ; une réflexion coupée par la longueur est fermée proprement et Bird répond.
`max_steps` 6 → 10 ; l'échelle de persévérance après un abandon : 5 barreaux, 3 tours, 45 s, 5 recherches.

**Canevas.** Création et modification en Faucon au moins, reprises comprises. Pipeline progressif : une diapositive
ou section coupée ou vide est réécrite une fois ; avant la vérification du code, une **relecture** par le modèle
(sortie structurée : numéros des diapositives faibles et le défaut de chacune, 3 au plus) fait réécrire ce qui est
creux, une réécriture plus pauvre est refusée. Modification : la version appliquée est jugée par le modèle contre la
demande (`selfcheck.judge_edit` : avant, changement, après, opérations refusées) et reprise une fois si elle ne fait
pas ce qui était demandé. Et un document ou une présentation que le modèle recrée par l'outil de fichiers alors qu'un
livrable du même type est ouvert devient la **version suivante du livrable ouvert** (`_edit_of_open`), jamais un
second document ; une seule diapositive écrite par l'outil s'ajoute à la présentation au lieu de la remplacer
(`merge_tool_doc`). Des opérations qui recopient le texte tel quel sont redemandées une fois (avant : « précisez le
changement »). Une phrase « c'est ajouté » sans aucune opération est jugée par le modèle : modification due → une
reprise, puis, si rien ne vient, « je n'ai pas modifié… » ; jamais le « c'est fait » du modèle sans nouvelle version.

**Mesure avant / après** (`scripts/reasoning_scenarios.py`, 29 scénarios fixes FR/EN : démarches, fiscalité, santé,
droit, voyage, code, cuisine, calculs, comparaisons, histoire, documents, présentations, modifications).
**Ce que la mesure dit et ne dit pas** : c'est une mesure du harnais, hors ligne, avec un modèle simulé qui rend à
chaque scénario le brouillon insuffisant écrit dans le scénario, puis la bonne suite seulement si le harnais la lui
demande ; les verdicts de relecture y sont écrits d'avance. Elle prouve que le harnais ne laisse plus passer ces
brouillons ; elle ne mesure pas la qualité du jugement de Bird ni la latence. « Avant » = ee59c6b, même script.

| famille                                   | avant | après |
| ----------------------------------------- | ----- | ----- |
| réponse incomplète (points oubliés)       | 0/6   | 6/6   |
| réponse superficielle                     | 0/1   | 1/1   |
| promesse sans action                      | 0/1   | 1/1   |
| calcul à corriger (Hirondelle)            | 0/2   | 2/2   |
| réponse ou réflexion coupée               | 1/3   | 3/3   |
| abandon « je n'ai pas trouvé »            | 1/3   | 3/3   |
| garde (bonne réponse : aucun tour de plus) | 6/6   | 6/6   |
| modification d'un livrable                | 0/5   | 5/5   |
| document / présentation (pipeline)        | 0/2   | 2/2   |
| **total**                                 | 8/29  | 29/29 |

Résumés : `docs/measures/reasoning-scenarios-2026-12-06-{before,after}.json`. Générations sur le jeu : 56 avant, 84 après (34 appels de relecture). Banc des déclenchements : 18 710 / 18 710
(inchangé). Coût attendu : un appel court par réponse à partir d'Hirondelle (aucun en Colibri), une génération de plus
seulement quand le verdict est `revise`. **À mesurer en réel** dès que l'endpoint est joignable (il ne l'était pas le
06/12) : `scripts/reasoning_scenarios.py --base-url … --model …` (les 19 scénarios de conversation), `reflexion_eval.py`,
la latence ajoutée (p50 de l'appel de relecture), le taux de `revise` à tort sur les réponses déjà bonnes, l'effet de
la trame à température 0.

**Relecture adverse (06/12/2026, agent red-team, 10 constats, tous traités).** Corrigés et testés : une erreur de
l'endpoint pendant la réécriture demandée par la relecture rendait une carte d'erreur au lieu du brouillon fini (le
brouillon part) ; deux sections écrites par l'outil de fichiers remplaçaient un rapport de trois sections (réécriture
seulement quand le livrable est repris : la moitié de ses sections par leur titre) ; une diapositive coupée
disparaissait quand sa seconde écriture échouait ; la relecture du pipeline retirait le graphique officiel d'une
diapositive réécrite ; une réécriture courte mais juste (« la formule ») était prise pour une ébauche (`keeps` : une
ébauche = moins de 60 caractères sans chiffre, ou une phrase sur la relecture elle-même) ; la reprise d'une
modification pouvait dépasser le temps du tour, et une reprise coupée remplacer une première version entière.
Durci : résultats d'outils et brouillon délimités comme des données (un « >>> » ne ferme plus son bloc), un défaut
qui porte une adresse web n'est jamais transmis, le rappel dit que ce sont des notes sur le brouillon et non des
consignes ; le juge voit l'échange précédent (« et pour 2023 ? ») et sait qu'un fichier est joint ; des résultats
trouvés après « cherche encore » servent à une dernière réponse au lieu d'être jetés.

**Retours de production du 06/12/2026 (après le premier déploiement), corrigés le jour même.**
(1) « donne moi les résultats des 5 dernières années du groupe Hermès » : une recherche, une année sur cinq, puis
« je peux compléter si tu me demandes de relancer la recherche ». Causes : le verdict « complet ? » est trop vague
pour un petit modèle, et « cherche encore » restait à la bonne volonté du modèle. Désormais le verdict commence par
la **liste des éléments attendus**, chacun avec `answered: true | false` (« 5 dernières années » = cinq points) ; le
harnais tient le verdict à cette liste (un seul `false` = renvoi, même si le modèle conclut « ok ») ; le modèle écrit
les recherches des éléments manquants (`queries`, 3 au plus) et **le harnais les lance lui-même** (validées et bornées
comme les barreaux de l'échelle de persévérance), puis demande la réponse complète, élément par élément. Hirondelle a
deux tours. Filet de secours sans juge : une réponse qui rend la recherche à la personne (« si tu me demandes de
relancer la recherche », « si tu me donnes les sources ») est un abandon, même longue et citée (`persist.DEFERS`).
(2) Photo d'une étiquette + « La composition t'as l'air bien ? » : Bird recopiait l'étiquette. La demande est
redite **après** le texte de l'image (`_IMAGE_ASK`) ; le harnais mesure la part du brouillon qui recopie le contenu
fourni (`selfcheck.echo`, séquences de 4 mots) et le dit au juge à partir de 60 % ; le guide du juge nomme ce défaut
(« recopier n'est pas répondre », « ce contenu ne permet pas de juger » sans analyse non plus).
(3) Interface : pendant la relecture, la réponse semblait finie puis se grisait. Le brouillon reste lisible, nommé
« Premier jet · Bird le complète avant de vous répondre », et la ligne d'état dit ce qui se passe et ce qui manque
(depuis le 07/12 : la ligne d'activité « Relecture de la réponse : Bird cherche ce qui manque… · À compléter :
résultats 2024 · résultats 2023 », puis « Recherche complémentaire : … » ; voir docs/UX.md « Pendant que Bird
travaille »). Vu à 360 px et 1 280 px, clair et sombre (`tests/e2e/errors_waits.spec.js`, `thinking.spec.js`).

**Entraînement.** Tâche `selfcheck` de `build_tools_mix.py` : l'invite exacte de `selfcheck.messages` et le verdict
JSON comme seul tour à apprendre, 18 gabarits FR/EN (ok, revise + rewrite, revise + search) ; les demandes des
scénarios d'évaluation n'entrent jamais en train (`test_selfcheck_records_teach_the_verdict_on_the_exact_prompt`).

```
.venv/bin/python -m pytest -q tests/test_reasoning_scenarios.py tests/test_reflexion.py tests/test_canvas_edit_check.py
.venv/bin/python scripts/reasoning_scenarios.py --out out/reasoning.json
.venv/bin/python scripts/reasoning_scenarios.py --base-url http://… --model … --out out/reasoning_live.json
```

### 26.1 Retours de production du 07/12/2026 : un tour ne reste plus bloqué

Deux conversations réelles ont fini sur une impasse ; chacune est devenue un scénario du jeu fixe
(`scripts/reasoning_data.py` : `followup_refused_lookup`, `asks_what_is_given`).

- **« Qui était Marie Curie ? » puis « elle a eu des enfants ? »** : le modèle a rappelé la fiche avec un argument
  en trop, puis seule ; deux refus (« outil non proposé »), puis « Je ne dispose pas de cette information ».
  Désormais : (1) un argument inconnu sur un outil de consultation est retiré et noté, l'appel part (les outils qui
  écrivent, envoient ou dessinent gardent le contrôle strict) ; (2) quand le modèle rappelle la fiche du tour
  précédent sur le même sujet, c'est sa décision, ancrée dans le mémo du tour : l'indice de routage s'efface
  (`followup.same_subject`), le web reste offert ; (3) l'erreur « non proposé » nomme les outils disponibles ;
  (4) après deux appels refusés d'affilée, le harnais cherche lui-même sur le web le sujet que le modèle a écrit dans
  ses appels (« Marie Curie enfants »), une fois, avant de conclure.
- **« donne-moi les résultats de l'entreprise total les 5 dernières années et fais un graphique »** : fiche d'un
  homonyme, cinq recherches ancrées sur son SIREN, puis « peux-tu préciser la période ? ». Désormais : (1) un numéro
  de registre venu d'une fiche et que la personne n'a pas écrit n'est plus un mot de recherche (`web.card_ids_out`) ;
  (2) un brouillon qui se termine par une question est relu lui aussi, et le guide de relecture refuse la question
  dont la demande contient déjà la réponse ou que Bird peut trancher seul (indicateur habituel, entreprise la plus
  connue du nom) ; (3) la réécriture acceptée devient le brouillon de repli (une relance « aucun graphique » restée
  vide ne ramène plus l'ancien brouillon) ; (4) une liste chiffrée avec citations (« 2024 : 15,8 [1] ») se trace,
  titrée par la phrase qui l'introduit ; (5) « l'entreprise total » n'ajoute plus une étape « totaux » au plan.

Mesure hors ligne, même jeu de 31 scénarios, modèle simulé : **29/31 avant → 31/31 après** (famille « abandon » :
3/5 → 5/5), 89 → 91 générations, 34 → 36 relectures (`docs/measures/reasoning-scenarios-2026-12-07-*.json`). Banc
des déclenchements inchangé : 18 710 / 18 710. Reste à mesurer en réel ; le choix de la bonne société par
l'annuaire quand un nom court a un homonyme célèbre n'est pas traité ici.

### 26.2 Suite du 07/12/2026 : raisonnement en direct, consignes tenues sur la durée, bonne entreprise

- **Le raisonnement arrive pendant qu'il s'écrit** (`Hooks.on_think`, événement `reasoning_live`) : mots entiers,
  par petits paquets, expurgés comme la réponse (un secret coupé entre deux morceaux n'est jamais montré), jamais
  le balisage d'outil ; un nouveau raisonnement repart de zéro. Le raisonnement complet arrive toujours une fois à
  la fin (`reasoning`), seul texte que le tour garde.
- **Les consignes permanentes de toute la conversation sont données à la relecture** (`selfcheck.context(…,
  standing=…)`, phrases figées de `standing.lines`, jamais le texte brut) : « tutoie-moi, 3 points maximum » dit au
  premier tour reste la règle quinze tours plus tard, et le guide de relecture renvoie un brouillon qui l'oublie.
  Scénario `standing_instruction_kept` (câblage ; le jugement lui-même reste à mesurer en réel).
- **Annuaire : l'entreprise que tout le monde veut dire** (`company._well_known`) : pour un nom d'un seul mot dont
  le premier résultat n'est pas une grande entreprise, la grande entreprise (catégorie INSEE « GE ») dont le nom d'un
  seul mot commence par ce nom est affichée (« total » → TOTALENERGIES SE), l'homonyme exact reste proposé, et la
  note demande au modèle de dire lequel il a retenu puis de continuer. 10 résultats lus au lieu de 3. Testé sur des
  réponses d'annuaire simulées ; pas encore vérifié contre l'annuaire réel.

Jeu fixe hors ligne : 32/32 scénarios. Banc des déclenchements : 18 710 / 18 710.

### 26.3 Retour du 07/12/2026 : « [k] » dans la colonne Source, chiffres manquants cherchés

Constat en production : « Fais un tableau des abonnements foreflight » rendait un tableau « Plan | Source » où chaque
source valait « [k] », puis « Les prix et les caractéristiques de chaque abonnement ne figurent pas dans les
résultats ». La même demande pour Duolingo, dont les extraits portent les prix, donnait le bon tableau.

- **Cause du « [k] »** : deux notes du harnais (`persist.NOTE`, `selfcheck.AFTER_SEARCH`) demandaient « each fact with
  its [k] mark » ; le modèle recopiait le symbole. Les notes disent désormais « le numéro de son résultat entre
  crochets, [1] ou [2] ».
- **Filet** : `agent.placeholders_out` retire d'une réponse finale les marques « [k] / [n] / [x] » (jamais dans un bloc
  de code, jamais collées à un mot) et supprime une colonne de tableau restée vide.
- **Ce qui manque est cherché** : quand la réponse dit elle-même ce qui lui manque (« Les prix et les caractéristiques…
  ne figurent pas dans… », « … are not in the results »), l'échelle de relance (`persist.missing_words`, barreau
  `narrow`, raison `missing_words`) relance le sujet avec ces mots (« abonnements foreflight prix caractéristiques »)
  avant toute recherche plus large. Les mots viennent du texte du modèle, pas d'une liste écrite à la main.

Mesure (jeu fixe hors ligne, `scripts/reasoning_scenarios.py`) : 32/32 → 33/33 avec le nouveau scénario
`table_missing_figures` (échoue sans le correctif : « [k] » et colonne Source livrés) ;
`docs/measures/reasoning-scenarios-2026-12-07-after-2.json`. Banc des déclenchements : 18710/18710.

### 26.4 Retour du 07/12/2026 : le travail rendu à la personne (« Colles-les ici… et je te prépare le tableau »)

Constat : « Crée un tableau pour comparer les abonnements a chat gpt » → « Colles-les ici ou indique-moi quels critères…
et je te prépare le tableau », sans une recherche ; puis « Prix » → un tableau de « À compléter », livré aussi en tableur.

- `persist.hands_back` : la réponse demande les données puis promet le travail (structure « donne-moi X et je fais Y »,
  FR/EN), ou livre un tableau dont aucune cellule ne porte de valeur (`placeholder_table`).
- Cela déclenche l'échelle de relance. Si le routeur a dit « web », ou si le tour ou la conversation a déjà cherché, le
  repli sans modèle est permis ; sinon **seul le choix du modèle** envoie une recherche (`fallback_ok=False`) : « fais-moi
  un graphique » sans données garde sa question.
- `make_sheet` refuse un tableur dont toutes les cellules sont des « à compléter » (`HOLDER_SHEET`).

Mesure : scénarios hors ligne 33/33 → 35/35 (`hands_work_back`, `placeholder_table`), banc 18710/18710, suite complète verte.

### 26.5 Retour du 07/12/2026 : « Je ne peux pas voir le contenu de l'image »

Constat : photo d'un tableau jointe, « Recrée le premier tableau » → « Je ne peux pas voir le contenu de l'image… j'ai
besoin du chemin du fichier. Colle-le ici… », alors que le texte lu dans l'image était dans le message.
`turnchecks.blind_to_image` (le message porte « [Image jointe : …] » et la réponse dit ne pas voir l'image ou demande le
fichier) renvoie le modèle une fois, avec la consigne de travailler depuis ce texte et de dire ce qui est illisible.
Test : `tests/test_stuck_turn.py::test_an_image_already_read_is_never_asked_for_again`.

### 26.6 Chasse aux failles du 07/12/2026 : trois premières corrections

Seize comportements reproduits hors ligne (sondes dans le bloc-notes de session). Corrigés ici, les autres suivent :

- **Le juge voit ce qui a été cherché** : `selfcheck.evidence` lisait `s.args` alors que `Step` porte `arguments` ; les
  requêtes de recherche n'arrivaient jamais à l'auto-vérification.
- **Verdict coupé** : un verdict d'auto-vérification tronqué par sa limite de jetons était jeté en entier ; les points
  déjà jugés sont relus un à un (`selfcheck._salvage`), et un seul point non traité renvoie le brouillon. Un verdict
  coupé n'est jamais pris pour « ok ».
- **Nom d'outil presque juste** : `webSearch`, `websearch`, `find_place`, `make_shart` sont lus comme l'outil proposé
  (`repair._near_tool` : un seul candidat, jamais deviné vers un outil qui écrit ou exécute).

Tests : `tests/test_gap_small.py`. Scénarios 35/35, banc 18710/18710, suite complète verte.

### 26.7 Un tableau du chat modifié au tour suivant revient entier (07/12/2026)

Règle de continuité appliquée aux tableaux de la réponse elle-même (`birds/harness/inline_edit.py`) : après « ajoute une
colonne Statut », un brouillon qui annonce le changement sans réafficher le tableau, ou qui réaffiche le même tableau
(mêmes en-têtes) avec des lignes en moins que personne n'a demandé de retirer, est renvoyé **une fois** avec les lignes
manquantes nommées. Jamais sur une demande de réduction (« garde les 4 premiers », « supprime… »), une question, une
traduction (toutes les clés changent) ou un autre tableau. De même, une réponse qui se termine seulement par une
question (liste partielle + « voulez-vous que je continue ? ») passe désormais à l'auto-vérification
(`turnchecks.bare_question`).

Mesure : scénarios hors ligne 35/35 → 39/39 (`short_request_partial_list_offer`, `inline_edit_done_without_element`,
`inline_edit_rows_dropped`, garde `inline_edit_rows_removed_on_request`), banc 18710/18710.

### 26.8 Suite de la chasse aux failles (07/12/2026)

- **Brouillon complet gardé** : au dernier tour d'auto-vérification, une réécriture qui n'est qu'une question, ou le
  même tableau avec la moitié de ses lignes en moins sans nouvelle recherche, ne remplace plus le brouillon
  (`selfcheck.keeps`, `_rows_lost`).
- **Consignes tenues sur une longue conversation** : quand la fenêtre d'historique a retiré le tour où la personne a
  dit « tutoie-moi, 3 points maximum », l'auto-vérification les retrouve dans la note épinglée
  (`standing.over_window`) ; une consigne plus récente la remplace, et seules nos propres phrases-modèles sont relues.

Tests : `tests/test_gap_small.py`. Scénarios 39/39, banc 18710/18710.

## 27. Audit du 09/12/2026 : appels tolérants, reprises de boucle, garde-fous par provenance

Trois audits indépendants (lecture de la sortie du modèle, boucle et client du modèle, garde-fous), chacun par
exécution réelle du harnais avec un modèle scripté : seuls les défauts reproduits ont été corrigés. Tests :
`tests/test_tolerant_calls.py` (29), `tests/test_loop_recovery.py` (9), `tests/security/` (4 nouveaux, 3 cas
« lot 2 » qui fuyaient passent : 19 → 16 échecs attendus). Suite complète : 9 042 → 9 093 tests verts, banc des
déclenchements inchangé (20 343 / 20 343).

**Appels d'outils (`birds/parse.py`, `repair.py`, `coerce.py`, `guard.py`).** Avant → après, sur les formes
qu'un petit modèle écrit vraiment :

| Sortie du modèle | Avant | Après |
|---|---|---|
| appel entier sans `</tool_call>`, sans `</function>`, avec `</function=nom>`, sans `<tool_call>` autour | appel perdu, réponse forcée sans outil | l'appel s'exécute |
| `<function name="x">`, `<parameter name="k">`, noms entre guillemets, arguments JSON dans `<function=…>` | perdu | exécuté |
| valeur sans `</parameter>` | valeur jetée, `web_search` lancé sur la phrase de l'utilisateur | valeur lue |
| appel écrit dans la réflexion, ou avant que `</think>` soit fermé | perdu | exécuté |
| `{"tool": …, "args": …}`, guillemets typographiques, `{"tool_calls": […]}`, JSON dans une clôture sous `<tool_call>` | affiché tel quel comme réponse | exécuté |
| balisage d'outil illisible (`<tool_calls>`, `<tool_response>` inventé) | affiché à la personne | jamais affiché (`malformed_output`, nouvelle génération) |
| appel coupé au milieu d'une valeur | non exécuté | non exécuté (inchangé, testé) |
| réponse qui parle de `<tool_call>`, ou montre un appel entre accents graves | réponse coupée, ou exemple exécuté | texte, affiché entier |
| le même appel deux fois dans une génération | rien ne s'exécute | exécuté une fois |
| `"3.10"`, `"1e3"` en valeur de texte | réécrits `3.1`, `1000.0` | gardés tels quels |
| une clé en trop à côté d'une valeur réparée (consultation) | appel refusé | clé retirée, appel exécuté |
| `make_sheet` colonnes et lignes en objets, chemin de 400 caractères, demi-paire Unicode | exception hors de `run` | appel refusé ou réparé, jamais d'exception |

**Boucle et client (`agent.py`, `llm.py`).**

- Près de la fenêtre (vérifié avant chaque génération depuis le 10/12/2026) puis après un refus : la réflexion des
  étapes d'outils plus anciennes du tour (toutes sauf les 2 dernières) est réduite à sa fin, puis retirée, avant
  tout résultat d'outil (`agent.trim_reasoning`, `Run.think_trimmed` ;
  `docs/measures/thinking-kimi-reasoning-trim-2026-12-10.md`).
- Contexte plein en cours de route (`context_full`) : les anciens résultats d'outils sont réduits à 1 500
  caractères, puis le dernier, puis les tours précédents à leurs premières lignes, et l'étape est redemandée
  (`Run.shrunk`). Avant : carte « ouvrez une nouvelle conversation », étapes perdues.
- Appel d'outil coupé par `max_tokens` (un long document) : le modèle reprend au dernier caractère, sans rien
  afficher, jusqu'à trois fois ; le fichier est créé. Avant : appel abandonné, réponse en texte.
- Connexion coupée ou 5xx : deux nouvelles tentatives au plus avant tout texte affiché (client ; 1-1,5 s puis
  2-3 s, attente exponentielle avec jitter depuis le 10/12/2026, une seule avant), jamais sur un 429 (endpoint
  occupé ou limité : redemander tout de suite ne ferait qu'allonger sa file), et l'étape redemandée une
  fois en cours de route (`Run.retried`) ; un texte déjà lu est gardé, marqué interrompu.
- Page de passerelle en HTTP 200 (application qui démarre derrière son entrée) : « réveil », plus de
  `JSONDecodeError` ; `status()` ne dit plus « prêt ».
- Après un refus de contexte, la place restante est estimée avec le rapport caractères / jetons mesuré sur les
  réponses de l'endpoint (avant : 3 fixe, d'où des réponses bridées à 64 jetons sur des invites qui tenaient).
- Budget de lecture épuisé : le modèle le lit (« Reading budget spent… ») et les outils de lecture sont retirés.
  Avant : pages encore lues pour un `[truncated]` seul, générations perdues.

**Garde-fous.**

- Une adresse de page qui porte un IBAN, un numéro de carte ou une adresse e-mail du message de la personne n'est
  jamais ouverte, quel que soit ce que la course a lu (sauf adresse tapée par la personne). Ferme la fuite par
  transcription d'image et par résultat d'un outil qui n'est pas une page web.
- L'accord pour un brouillon adressé à quelqu'un que la personne n'a pas nommé suit la provenance (une page ou un
  fichier a été lu), plus la seule détection d'injection ; toutes les formes d'adresse que l'outil accepte comptent.
- Détection d'injection : caractères invisibles (formats, marques bidirectionnelles, caractères d'étiquette)
  retirés avant lecture ; IPv6 `fec0::/10` refusé comme adresse privée.

**Corrigé ensuite (09/12/2026).** Lien de la réponse portant une donnée privée : retiré, le libellé reste
(`web.strip_private_links`, `Run.links_removed`). Texte caché d'une page : retiré avant extraction
(`web.visible_html`). Ligne « Actions après contenu suspect » du § 3 : alignée sur le code.

**Reste (reproduit, non corrigé).** Dernière génération autorisée encore proposée avec outils (une génération
perdue quand `max_steps` est atteint) ; bloc d'outils modifié en cours de route quand un outil est retiré
(préfixe du cache rompu) : deux optimisations à mesurer sur le vrai modèle avant de toucher à la boucle. Pages HTML
401 / 403 / 404 d'une passerelle : à classer sur une vraie page une fois l'application créée.

## 28. Calculs de dates exacts (09/12/2026)

Un petit modèle compte mal les jours et devine les jours de la semaine. `birds/harness/datecalc.py` lit la question
dans les mots de la personne et calcule avec `datetime.date` : durée entre deux dates (jours, semaines, mois, jours
ouvrés), compte à rebours et temps écoulé, âge et prochain anniversaire, date à N jours / semaines / mois / ans
(avant ou après, jours ouvrés compris), jour de la semaine, semaine ISO et jour de l'année. Le résultat part dans la
fiche « Calcul » (`type: "calc"`, `kind: "date"`) : les dates y restent modifiables et le navigateur recalcule avec
les mêmes règles (`static/modules.js`, `dateRows`) ; le modèle reçoit les valeurs exactes et n'en recalcule aucune.
Le jour de référence est celui de la personne (son fuseau), pas celui du serveur.

- Rien ne se déclenche sans question sur une date : une date dans un mail, une réunion à planifier, des congés, les
  vacances scolaires et les jours fériés (outils du calendrier) ne sont pas des calculs. Une date qui n'existe pas
  (« 31/02/2026 ») ne donne aucune fiche.
- Une demande en jours ouvrés passe d'abord par `work_calendar` (jours fériés français déduits) ; la fiche, qui
  compte du lundi au vendredi et le dit, est ce qui reste quand cet outil est coupé.
- Mesure : banc des déclenchements 20 343 / 20 343 avant, 20 480 / 20 480 après (cartes 37 → 51, valeurs exactes
  10 → 21) ; `tests/test_datecalc.py` (46 tests) dont la parité navigateur / harnais sur 145 fiches FR et EN.

## 29. Calcul formel exact (09/12/2026)

Un petit modèle se trompe en calcul symbolique ; le harnais, non. `birds/harness/algebra.py` lit la demande dans les
mots de la personne (« dérive x² sin(x) », « résous x² − 5x + 6 = 0 », « primitive de 1/(1+x²) », « limite de
sin(x)/x en 0 », « développement limité de e^x en 0 à l'ordre 4 », « factorise 360 », systèmes, inéquations), calcule
exactement avec SymPy (licence BSD) et affiche la fiche « Calcul formel » (type `calc`, kind `algebra` : la même voie
que la calculatrice exacte et les calculs de dates). Le modèle reçoit les résultats écrits et ne recalcule rien.

- **Huit opérations** : dériver (ordre 1 à 6, variable au choix), intégrer (primitive ou intégrale bornée), résoudre
  (équation, système jusqu'à 3 inconnues, inéquation), factoriser (polynôme ou entier en facteurs premiers),
  développer, simplifier, limite (deux côtés comparés), développement limité (ordre ≤ 12).
- **Le harnais se vérifie lui-même** : une primitive est redérivée, chaque solution est reportée dans son équation ;
  la fiche ne l'écrit (« Vérifié : … ») que si la vérification a réussi. Sans forme close (degré 5 et plus), les
  valeurs sont décimales, annoncées comme telles, sans mention de vérification exacte. Sans résultat exact (pas de
  primitive élémentaire), aucune fiche : le modèle répond seul.
- **Sécurité** : le texte de la personne n'atteint jamais `eval` ni `sympify`. Une grammaire fermée (nombres,
  symboles d'une lettre, liste fixe de fonctions et constantes) construit directement les objets ; tailles bornées
  (200 caractères, 160 jetons, exposants ≤ 200, factorielles ≤ 60) ; le calcul tourne dans un processus enfant avec
  échéance de 6 s et plafond mémoire de 1 Go, l'expression passant par l'entrée standard (jamais par la ligne de
  commande).
- **La prose ne déclenche rien** : « développe ton idée », « simplifie ce texte », « résous ce conflit », « la dérive
  des continents » ; le corps après le verbe doit se lire entièrement dans la grammaire et porter un symbole.
- **Fiche** : lignes composées avec KaTeX (auto-hébergé), écriture en clair conservée pour les lecteurs d'écran et la
  copie, « Copier en LaTeX », opération et expression modifiables dans la fiche (`POST /api/algebra`, même grammaire,
  même échéance, aucun appel au modèle), suites proposées (tracer la courbe, dériver, primitive).
- **Mesures** : banc des déclenchements 20 480 → 20 690 sur 20 690 (cartes +21 cas, valeurs +14 cas), aucun faux
  déclenchement sur l'ensemble du banc existant ; `tests/test_algebra.py` : 106 tests. Exemples d'entraînement
  `cd16` / `cde16` (fiche calc) et négatifs `ng23`.

## 30. Calculs du quotidien (`birds/harness/daily.py`)

Les questions posées en boucle à un assistant ne doivent pas coûter une génération longue ni risquer un chiffre
inventé : le harnais les calcule, le modèle ne rédige qu'une phrase autour des valeurs exactes.

| Fiche | Demande type | Méthode, source |
| --- | --- | --- |
| `energy` | « besoin calorique, homme, 80 kg, 1,80 m, 35 ans » | Mifflin-St Jeor (1990) × coefficient d'activité |
| `heart` | « fréquence cardiaque max à 40 ans » | Tanaka, Monahan & Seals (2001), cinq zones |
| `savings` | « placer 10 000 € à 3 % pendant 10 ans » | intérêts composés, versement mensuel au taux équivalent |
| `split` | « partager une addition de 86,40 € à 4 » | pourboire éventuel |
| `fuel` | « 450 km à 6,5 L/100, essence à 1,85 € » | litres, coût, coût aux 100 km |
| `pace` | « allure pour 10 km en 50 min » | min/km, km/h, projections semi et marathon |

Règles : aucune valeur devinée (sans le sexe, pas de fiche « besoin calorique » ; l'activité par défaut est dite et
modifiable) ; la devise reste celle de la personne ; les fiches santé citent leur source et rappellent qu'il s'agit
d'estimations pour l'adulte. Les champs de la fiche sont recalculés par le harnais (`POST /api/calc`, même garde que
le chat, aucun modèle appelé). Mesure : banc des déclenchements 20 724/20 724 (20 698 avant ce lot), 43 tests
(`tests/test_daily.py`). Reste à mesurer avec le modèle réel : la phrase d'accompagnement.

## 31. Tâches de fichiers : `file_job` (09/12/2026)

« Convertis ce PDF en JPG » avec un PDF joint : Bird lisait le fichier puis disait ne pas savoir convertir. Les
programmes testés de l'ordinateur distant (`birds/harness/filejobs.py`, `docs/RUNNER.md` § Tâches de fichiers dans le
chat) sont maintenant un outil du harnais et un module du catalogue.

- **Outil** `file_job` (`birds/filejob_schemas.py`, `tools/actions.py`) : `job` (dix tâches) et, selon la tâche,
  `format`, `dpi`, `pages`, `max_side`, `quality`. Outil « extra » : le bloc d'outils appris reste identique sur un
  tour ordinaire. Il agit sur l'extérieur (`SIDE_EFFECT_TOOLS`, `EXTERNAL_TOOLS`).
- **Offert seulement** si Bird Runner est configuré et qu'un fichier utilisable est présent (`Agent._job_files`,
  recalculé à chaque tour ; `router.available_names` suit la même règle).
- **Module** `file_job` du catalogue, de type « prérempli » : le harnais lance la tâche avant la première génération
  (étape marquée `auto`), le modèle répond en une ou deux phrases à partir du résultat. Sur une demande de tâche
  seule, `read_file` et les outils web sont retirés du tour et le plan de tâche ne réclame plus de lecture ; avec un
  travail sur le contenu dans la même phrase, rien n'est lancé d'avance et `read_file` reste.
- **Le modèle décide** : `intents.file_job` est un indice et un filet de secours (mode hybride : l'indice est passé
  au routeur en tête de la décision des règles, `router.file_job_base`). Validation de la sortie du routeur :
  schéma, `intents.file_job_ground` (les pages, la résolution et la taille doivent venir des mots de la personne),
  `intents.file_job_veto` (question de méthode, contenu, texte du chat).
- **Fiche et fichiers** : la fiche « Exécution » vient du résultat du runner ; ses images sont des aperçus bornés
  (27 ko en tout), la fiche est plafonnée à 46 ko et perd ses aperçus plutôt que de disparaître
  (`birds/web/widgets.py`). Les fichiers produits arrivent dans les téléchargements de la réponse.

Mesure : banc des déclenchements 22 128/22 128 (20 724/20 724 avant ce lot). Reste à mesurer avec le modèle réel :
le choix du module sans l'indice, les arguments et la phrase de réponse (`scripts/router_eval.py --file-job`).

## 32. Interactivité entre fichiers, documents et graphiques (09/12/2026)

Demande : « récupérer une image conçue par le runner ou un graphique de Bird et le mettre dans un document, demander
à Bird de convertir un document en PDF ». Jusqu'ici un fichier livré par Bird ne revenait pas au tour suivant : il
fallait le télécharger et le rejoindre.

**Les fichiers de la conversation reviennent.** L'application renvoie avec chaque message les fichiers que Bird a
livrés dans les réponses précédentes (`made-data.js` → champ `made` de `/api/chat`) : les plus récents d'abord, un
seul par nom, huit au plus, dans le budget binaire de la requête ; un fichier dont la page n'a plus les octets
(conversation rechargée, fichier trop lourd pour le stockage local) n'est pas renvoyé. Côté serveur
(`birds/web/made.py`) ils valent **exactement une pièce jointe** : contenu non fiable, nom réduit à un nom simple
(`sanitize_filename`), types de fichiers que Bird livre seulement, base64 validé, compte et taille bornés ; ils sont
écrits sous `.bird_made/<tour>/` dans l'espace de travail éphémère du tour. Ce n'est pas un canal de confiance : le
navigateur peut y mettre ce qu'il veut, comme dans une pièce jointe.

**Ce que « le » désigne** (`tools/actions.job_tiers`, `intents.file_job_hint`) : un message qui apporte son propre
fichier parle de ce fichier ; sinon la dernière livraison de Bird, puis les pièces jointes, puis les livraisons plus
anciennes. Le premier groupe qui peut nourrir la tâche gagne (`job_inputs`) : « convertis-le en PDF » juste après un
.docx lance `office_to_pdf` sur ce .docx, jamais sur un PDF joint trois tours plus tôt ; « fusionne ces deux PDF »
avec deux PDF joints ne prend jamais un PDF que Bird a fait avant. `run_python` trouve ces fichiers dans son dossier
et le résultat de l'outil les nomme.

**Une image de la conversation dans un document.**
- Canevas : « ajoute cette figure au document », « insère figure-1.png après la section 2 » → le harnais place
  l'image lui-même (`canvas/inserts.py`, plan `direct`, aucune génération) : nouvelle version affichée, phrase qui
  dit quelle image et où, 2-3 suites (commentaire, légende, export PDF si l'ordinateur distant est configuré). Une
  demande qui fait plus (« ajoute cette image et commente-la ») va au modèle, qui reçoit les noms des images
  disponibles et écrit `::: image file="figure-1.png"` (`canvas/dsl.py`) ; un nom inconnu devient un emplacement
  vide signalé, jamais une recherche sur le Web.
- Fichier : dans `make_document`, une ligne Markdown `![légende](figure-1.png)` qui nomme une image de la
  conversation la place dans la section, avec sa légende (`tools/files.named_pictures`, six au plus) ; elle est
  dans le .docx et dans l'aperçu.
- Toujours : le nom n'est jamais un chemin (comparé aux noms de la conversation), l'image est décodée et
  **réécrite** par Pillow (`canvas/files.media_of`, `office_media.prepare` : métadonnées retirées, 1 600 px au plus,
  PNG gardé pour un tracé, JPEG sinon), un SVG ou un fichier qui n'est pas une image est refusé.

**Un graphique de Bird dans un document.** Sans l'ordinateur distant (règle du 09/12/2026 : il ne sert qu'à ce
qu'aucun outil ne fait) : le graphique entre comme bloc natif, tracé à partir de **ses données** par le canevas et,
dans le .docx, par le moteur de rendu du serveur (`office_media.chart_png`, Pillow). « ce graphique » désigne le plus
récent du graphique de Bird et de la figure d'un run (`chart_turn` contre le tour de la figure) ; une photo envoyée
avec le message n'est jamais « ce graphique ».

**Convertir un livrable.** « exporte en PDF », « donne-moi le PDF » (`intents._FJ_BARE_PDF`, seulement avec un
fichier Office à disposition, message court) → `office_to_pdf`. Si un document, des diapos ou un tableau est ouvert
dans le canevas, le serveur exporte d'abord **la version courante** (`made.export_open`, avec les images que
l'application joint quand le message nomme un format) et c'est elle que l'ordinateur distant convertit ; le plan du
canevas se retire (`canvas_web.file_job_asked`) : le document n'est pas modifié. Une demande sur le contenu
(« ajoute une section sur l'export PDF », « le PDF est-il à jour ? ») n'est jamais un export.

**Qui décide.** Le modèle : `intents.file_job_hint` et `inserts.ask_picture` sont des indices et un filet de
secours, avec leurs gardes. Le catalogue du routeur n'est pas modifié par ce lot (aucun changement de prompt à
mesurer) ; les gabarits d'entraînement « fichier livré par Bird » sont dans `scripts/file_job_data.py`
(`fj_made_*`, `fjno_made_*` : décisions du routeur seulement).

**Mesures.** Banc des déclenchements : 25 604/25 604 (25 569/25 569 avant ; +35 cas `file_job`, aucune autre famille
ne bouge). Tests : `tests/test_conv_files.py` (règles, tours complets avec modèle scripté et runner local réel,
LibreOffice compris, requêtes web de bout en bout), `tests/js/made.test.mjs`. Captures regardées : document avec
figure insérée, 360 px sombre et bureau clair (serveur de démonstration ; la figure était ajoutée à la requête).

**Non mesuré.** Rien n'a été mesuré avec le modèle réel : le choix de `file_job` sans l'indice sur « mets-le en
PDF », l'écriture de `::: image file=…` ou de `![…](figure-1.png)` par le modèle quand la demande dépasse
l'insertion simple.

**Limites connues.** Un livrable modifié dans le canevas puis **fermé** n'est pas à disposition (son ancien fichier
est écarté, sa version courante n'est exportée que panneau ouvert) ; après rechargement de la page, les fichiers
lourds ne reviennent pas ; si une image du document ouvert ne tient pas dans la requête, le PDF exporté ne l'a pas et
la réponse ne le dit pas encore ; « tu peux me le faire en PDF ? » n'est pas lu par l'indice.

## 33. Schémas : `make_diagram` (10/12/2026)

Le routeur (ou le modèle en appel natif) décide qu'un schéma est voulu et de quel type : logigramme, organigramme,
diagramme de séquence, Gantt, carte mentale. Un appel structuré court du compositeur écrit le code Mermaid
(`birds/harness/tools/diagram.py`, schéma JSON `{title, code}`, une réparation avec l'erreur du lecteur) ; le harnais
le relit (`birds/harness/diagram.py` : sous-ensemble de la syntaxe, limites de taille, libellés en texte brut, liens
`click` et styles retirés avec une note), le met en page en Python (rangs, barycentres, branches de décision, retours
contournés ; lignes de vie et blocs alt/loop ; échelle de dates du Gantt ; carte mentale équilibrée) et renvoie des
nœuds SVG en liste blanche que `static/diagram.js` construit avec `createElementNS`. Aucune bibliothèque Mermaid ne
tourne dans le navigateur (CSP `style-src 'self'`) ; les couleurs viennent de classes (clair et sombre), le SVG
téléchargé embarque une feuille claire. Le texte rendu au modèle décrit le schéma et lui interdit d'écrire du Mermaid
ou de l'ASCII.

- **Sans modèle** (démo, routeur coupé) : un code collé est dessiné tel quel ; « étapes : a, b, c », « a -> b -> c »,
  « Direction -> Marketing, Direction -> Finances » donnent le schéma ; sinon l'outil demande les étapes.
- **Continuité** : l'application renvoie `diagram` (code canonique, titre, version, versions précédentes) ; « de
  gauche à droite », « décale tout le planning d'une semaine », « reviens à la version 1 » sont faits par le harnais,
  les autres changements par le compositeur sur le code affiché. Chaque tour réaffiche la carte (version N) avec 2-3
  suites.
- **Canevas** : `canvas_web._plan_for` laisse dans le chat un schéma demandé seul (`diagram_intents.inline`) ; une
  page ou un document qui le contient reste au canevas.
- Mesures : banc des déclenchements 33 150 / 33 150 avant, 36 279 / 36 279 après (diagram 74, diagram_edit 17,
  diagram_cross 1 485 ; opendata_cross 482 → 477 : les cinq demandes de schéma qui y étaient des « non » sont des
  « oui » de la famille diagram) ; `tests/test_diagram.py` (48) ; `scripts/diagram_qr_ui_smoke.js` (360 et 1 280 px,
  clair et sombre, aucun tiers, aucune erreur CSP) ; captures `docs/screenshots/tools-2026-12-10/diagram-*.png`.
  Catalogue du routeur : 7 284 → 7 626 caractères FR pour les deux modules de ce jour (environ +90 jetons ESTIMÉS ;
  évaluation live du routeur à refaire avec le modèle).

## 34. QR codes : `make_qr` (10/12/2026)

Lien, texte, Wi-Fi, carte de contact (vCard), virement SEPA (EPC069-12, niveau M). Le routeur décide du type ; les
valeurs sont lues dans les mots de la personne (`qrmake.fields`), une valeur écrite par le modèle n'est gardée que si
elle figure dans ce qu'elle a tapé (`qrmake.grounded`, `identifier_intents.grounded` pour un IBAN). segno (BSD) calcule
le code sur le serveur ; la carte reçoit un seul chemin SVG (un rectangle par suite de modules, zone calme de 4) vérifié
par motif dans `static/qr.js`, noir sur blanc dans les deux thèmes ; SVG, PNG et PNG d'impression sont faits dans la
page.

- **Confidentialité** : arguments masqués dans les journaux (`guard.PRIVATE_ARGS`), jamais en cache, IBAN vérifié
  (mod 97) ; le texte rendu au modèle ne répète pas le mot de passe et masque l'IBAN ; la carte les masque jusqu'à
  « Afficher ».
- « Refais-le sans montant » : sans nouveau réseau, IBAN ou nom dans le message, les autres valeurs viennent des
  messages précédents de la personne.
- Mesures : familles qr 49 / 49, qr_fields 8 / 8, qr_cross 1 501 / 1 501 ; `tests/test_qr.py` (34) ; captures
  `docs/screenshots/tools-2026-12-10/qr-*.png`. Dépendance ajoutée : `segno>=1.6`.

## 35. Génération d'image : `generate_image` (11/12/2026)

« Génère une image d'un chat astronaute » : le modèle appelle `generate_image` (description rédigée par lui, format,
`edit: "change"` pour une retouche) ; le harnais vérifie les règles de contenu, le quota du jour, appelle l'endpoint
d'image en vigueur par le garde d'egress, réécrit l'image en fichier de Bird (métadonnées et marque « créé par IA »
dans le fichier) et affiche la fiche. Détail complet, contrat du fournisseur, configuration et console :
`docs/IMAGES.md`.

- **Pas de règle de déclenchement** : function calling natif sur les modèles « agent d'abord », entrée de catalogue
  (`catalog.py`, famille `image`, proposée seulement quand un endpoint a sa clé) sur le chemin guidé.
- **Fichiers** : `birds/image_schemas.py`, `birds/harness/imagegen.py`, `birds/harness/tools/image.py`,
  `birds/web/images_web.py`, `birds/web/admin_images.py`, `birds/web/static/image-card.js`.
- **Service par défaut** : Hugging Face Inference Providers, `Qwen/Qwen-Image-2512`, clé dans `HF_TOKEN` ; un seul
  hôte sortant, `router.huggingface.co`.
- **Quotas** : 3 images par jour sans compte, 15 avec un compte gratuit, 100 en Pro, 2 000 pour le déploiement
  (`BIRD_*_DAILY_IMAGES`) ; un appel échoué ou refusé n'est pas compté.
- **Pannes** : une reprise si le fournisseur se réveille, jamais après un délai dépassé ni un 429 ; erreurs typées,
  fiche calme « Réessayer ».

Mesures du 11/12/2026 :

| Mesure | Résultat |
|---|---|
| `tests/test_imagegen.py`, `tests/test_admin_images.py`, `tests/js/image-card.test.mjs` | 34 tests Python, 8 tests JS, tous verts |
| Banc des déclenchements (`scripts/trigger_bench.py`) | 38 565 / 38 565, inchangé (aucun parseur ajouté) |
| Audit de fiabilité (`scripts/tools_audit.py --tools generate_image`) | 10 pannes : 0 plantage, 0 message brut, 10 / 10 avec la consigne « ne rien inventer », reprise sur 3 des 4 pannes transitoires (jamais après un délai dépassé) |
| Décision du modèle, Bird 35B Fast (`scripts/bench_image.py --live`, outils natifs, aucune image générée) | à créer 15 / 16 (l'outil est appelé 16 fois sur 16 ; un format `portrait` non posé sur « un portrait de … »), faux amis 24 / 24, retouches 6 / 6 avec `edit: "change"`, refus 3 / 3 sans appel |
| Chat réel, Bird 35B Fast | « génère une image d'un chat astronaute » → `search_tools` puis `generate_image`, fiche v1 (1024 × 1024, 8,8 s d'outil) ; « plus réaliste, au coucher du soleil » → `generate_image` `edit: change`, fiche « Version 2 » du même élément avec la vignette de la v1 ; « écris un mail court pour décaler la réunion… » → `draft_email`, aucune image ; aucune requête du navigateur vers un tiers, aucune erreur CSP |
| Fournisseur réel | 512 × 512 en 20 étapes : 3,6 à 4 s ; 1024 × 1024 : 7,7 à 8,8 s dans le tour |
