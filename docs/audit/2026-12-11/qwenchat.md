# Qwen Chat / Qwen Studio : fonctionnement du produit (relevé du 2026-12-11)

## 0. Limites de ce relevé (à lire d'abord)

- **Mise à jour du 11/12 (second passage)** : `qwen.ai` et `chat.qwen.ai` répondent maintenant, mais l'interface
  n'est toujours pas visible telle qu'un visiteur la voit : tout le JS et le CSS sont servis par `*.alicdn.com`,
  encore refusé. Voir la section « VU le 11/12 » en fin de fichier ; les lignes ci-dessous marquées
  **[corrigé 11/12]** ont été confrontées à ce que le serveur de Qwen envoie réellement.
- Le reste de cette section décrit le premier passage.

- **Aucune capture, rien de SEEN.** Le proxy de la session refuse `qwen.ai` et `chat.qwen.ai`
  (`connect_rejected, HTTP 403, this session's network settings don't allow this host`). Playwright passe par le
  même proxy : pas de chargement possible, donc aucune capture 1440 px / 390 px. Aucun compte créé, aucun identifiant saisi.
- Refusés aussi : `github.com` (pages HTML), `www.alibabacloud.com`, `help.aliyun.com`, `qwenlm.github.io`,
  `apps.apple.com`, `play.google.com`, `en.wikipedia.org`, et via WebFetch `venturebeat.com`, `aiuxplayground.com`,
  `alternativeto.net`, `dev.to`.
- Ce qui a marché : `raw.githubusercontent.com` (README officiels QwenLM, lus en entier ou par extraits) et la
  recherche web (résumés de résultats, pages non ouvertes).
- Marquage de chaque affirmation :
  - **READ-P** = source primaire lue par moi (README QwenLM brut).
  - **READ-S** = lu seulement dans le résumé d'un résultat de recherche d'une source secondaire ; page non ouverte,
    à revérifier. Fiabilité inégale (plusieurs annuaires / pages générées).
  - **NON TROUVÉ** = aucune source ; ne rien supposer.
- Pour un relevé SEEN : faire autoriser `qwen.ai`, `chat.qwen.ai` (et leurs hôtes d'assets), plus
  `aiuxplayground.com` (teardown avec captures) et `www.alibabacloud.com`.

## 1. Identité du produit

- **[corrigé 11/12]** l'interface servie s'appelle toujours « Qwen » (titre, `name` de `/api/config`, placeholder
  « Ask Qwen ») ; « Qwen Studio » n'apparaît nulle part dans le HTML servi.
- Le produit s'appelle maintenant **Qwen Studio** : le README officiel de la série Qwen3.5/3.6/3.8 pointe
  `chat.qwen.ai` sous ce nom et le décrit comme « an AI assistant for everyone… free to use, open to all », avec
  « extra features, such as deep research, web dev, and adaptive tool use ».
  READ-P https://raw.githubusercontent.com/QwenLM/Qwen3.6/main/README.md
- Renommage Qwen Chat -> Qwen Studio daté du 10 avril 2026, avec mise à jour des CGU et de la politique de
  confidentialité. READ-S https://groups.google.com/g/bakul-shah/c/r23J7wdF7sE
- Le backend d'outils du chat est **Qwen-Agent** (« Now Qwen-Agent plays as the backend of Qwen Chat ») :
  function calling, MCP, code interpreter, RAG. READ-P https://raw.githubusercontent.com/QwenLM/Qwen-Agent/main/README.md
- Produits voisins à ne pas confondre : Qwen App (Chine, agent de services : commande, voyage via Fliggy), Qwen Code
  (CLI + Web Shell + desktop), Qoder, QwenWork, QwenCloud (API). READ-P (README Qwen3.6) ; READ-S
  https://home.alibabagroup.com/document-1948497434959151104

## 2. Accueil et composer

- Écran vide : champ « Ask Qwen », réglage d'effort **Auto** à droite du composer, micro, bouton « waveform »
  (appel vocal) ; nom du modèle dans l'en-tête. **[corrigé 11/12]** confirmé sauf le micro : le composer servi
  contient « + » (`Select Mode`), le champ « Ask Qwen », « Auto » et un seul bouton `Voice mode` ; pas de bouton
  micro ni de bouton d'envoi tant que le champ est vide (les icônes `mic` et `sendChat` existent dans la planche). READ-S https://aiuxplayground.com/teardowns/qwen/composer/ (teardown daté août 2026)
- Le bouton **+** ouvre pièces jointes ET modes ; le teardown dit que « le produit vit dans le + » : uploads, image,
  vidéo, recherche, research, sites, slides. READ-S (même source)
- Effort de réflexion dans le composer, pas dans le menu modèle : **Auto / Thinking / Fast** sont des niveaux
  d'effort, pas des modèles. READ-S (même source)
  **[corrigé 11/12]** le sélecteur servi porte `data-mode="Auto" data-modes="7"` : sept modes, pas trois (noms non
  vus). Il n'existe que dans le composer bureau ; le composer mobile servi n'en contient pas.
- La structure (projets, historique) reste dans la barre latérale, hors du composer. READ-S (même source)
- Versions antérieures (2025) : puces sous le champ, avec « More » -> « Video Generation », « Image Generation »
  avec choix du ratio ; recherche web et génération en bascules depuis la v0.2 (janvier 2025).
  READ-S https://www.testingcatalog.com/alibaba-rolled-out-qwen-chat-v0-2-and-qwen2-5-1m-model.md ,
  https://www.analyticsvidhya.com/blog/2025/03/qwen-chat/
- Lien profond vers un mode : `chat.qwen.ai/?inputFeature=t2i` ouvre le composer en génération d'image.
  READ-P https://raw.githubusercontent.com/QwenLM/Qwen-Image/main/README.md
- Liste des modes confirmés par au moins une source : Thinking, Search, Deep Research, Image Generation, Image
  Editing, Video Generation, Web Dev, Artifacts, Slides, appel voix/vidéo. MCP : desktop seulement (voir 12).

## 3. Sélecteur de modèle

- Dans l'en-tête ; clic sur le nom (ex. « Qwen3.7-Plus », défaut d'après le teardown) ouvre le menu.
  READ-S aiuxplayground (composer)
- Flagship listé par un annuaire : Qwen3.7-Max, contexte 1M. READ-S https://theairankings.com/alibaba/qwen-chat/
  **[corrigé 11/12]** faux pour le visiteur : `/api/models` liste deux modèles, **Qwen3.7-Plus** (défaut) et
  **Qwen3.8-Max**, tous deux à 1 000 000 de tokens de contexte. Pas de Qwen3.7-Max, pas de Qwen4-Max.
- Contenu exact du menu, descriptions par modèle, badges : **[corrigé 11/12]** chaque modèle a une description
  courte d'une ligne et une longue (section VU) ; `model_display_count: 3`. Aspect du menu : non vu.

## 4. Réflexion (thinking)

- Côté UI : niveau d'effort Auto / Thinking / Fast dans le composer (voir 2). Un curseur de « thinking budget » en
  tokens dans l'UI web : NON TROUVÉ (existait d'après mes connaissances au lancement de Qwen3 en 2025, non recoupé ici).
- Côté modèle : « thinking budget » = la réflexion est coupée au budget puis une consigne d'arrêt anticipé pousse
  le modèle à répondre. READ-S https://qwen.readthedocs.io/en/stable/getting_started/quickstart.html
- Qwen3.8 : profondeur réglée par `reasoning_effort`, et `preserve_thinking` garde la réflexion des tours précédents
  dans l'historique (apparu avec Qwen3.6). READ-P README Qwen3.6
- Qwen3 d'origine : `enable_thinking=False`, ou `/think` et `/no_think` dans le message (la dernière consigne
  gagne). READ-P https://raw.githubusercontent.com/QwenLM/Qwen3/main/README.md
- API Model Studio : modèles hybrides (`enable_thinking`) et modèles « thinking-only » non désactivables ; via SDK
  OpenAI le paramètre passe par `extra_body` ; une page récente montre un objet de style
  `thinking: {type, budget_tokens, display: "summarized"}` (résumé de réflexion). READ-S
  https://www.alibabacloud.com/help/en/model-studio/deep-thinking
- Affichage de la réflexion dans le chat (bloc repliable, durée, résumé) : NON TROUVÉ. **[corrigé 11/12]** les deux
  modèles déclarent `thinking_format: "summary"` (réflexion résumée, pas brute) et `think_skip: {enable: true}`
  (la personne peut passer la réflexion) ; aspect non vu.

## 5. Streaming, stop, régénérer, modifier, branches

- NON TROUVÉ dans les sources accessibles. Seul élément : sélection de texte dans une réponse -> menu d'affinage
  (dont traduction) ; le teardown reproche un menu générique sans actions propres à la recherche.
  READ-S https://aiuxplayground.com/teardowns/qwen/output/

## 6. Pièces jointes

- Entrées acceptées par le produit : texte, images, audio, vidéo (fiche App Store). READ-S
  https://apps.apple.com/hn/app/qwen-chat/id6743778442
- Comportement notable : une photo envoyée avec une demande d'image est d'abord développée en prompt d'image
  détaillé dans le fil, puis l'image générée peut être enchaînée en vidéo sans quitter le chat. READ-S aiuxplayground (output)
- Limites de taille / nombre dans Qwen Chat : **[corrigé 11/12]** connues par `/api/config` (section VU) : 5 images
  de 20 Mo, 5 documents de 20 Mo, 1 vidéo (2 000 Mo, 1 h), 1 audio (2 000 Mo, 3 h). Ancien texte : NON TROUVÉ. Repères d'autres produits Alibaba, à ne pas attribuer au
  chat : Model Studio accepte doc, docx, ppt, pptx, xls, xlsx, md, txt, pdf + images, audio, vidéo ; une page
  Bailian donne 10 fichiers par session, 10 Mo chacun, valables pour la session.
  READ-S https://help.aliyun.com/en/model-studio/file-q-a , https://docs.agent.bailian.aliyun.com/en/flow-agent/applications/file-qa
- Documents très longs : Qwen-Agent fournit un RAG rapide et un agent parallèle pour 1M tokens. READ-P README Qwen-Agent

## 7. Artifacts et Web Dev

- **Web Dev** : mode dédié ; un prompt en langage courant donne HTML/CSS/JS (ou React) avec aperçu à côté du code ;
  lancé mai 2025. READ-S https://the-decoder.com/web-dev-in-qwen-generates-full-front-end-code-from-just-a-prompt/
- Les README officiels donnent des prompts « Prompt with Qwen Chat Web Dev » (jeux, systèmes de particules).
  READ-P https://raw.githubusercontent.com/QwenLM/Qwen3-Coder/main/README.md
- **Artifacts** : rendu HTML/CSS/JS dans le chat avec aperçu immédiat, document persistant et modifiable au fil de
  la conversation. READ-S (résumé de recherche, sources d'annuaire)
- Page **déployée et hébergée par Qwen** à partir d'un rapport Deep Research (Qwen3-Coder pour la structure,
  Qwen-Image pour les visuels). READ-S https://venturebeat.com/ai/qwens-new-deep-research-update-lets-you-turn-its-reports-into-webpages
- Démo publique WebDev (Space HF) : bouton « View Code », bouton de téléchargement, tiroir de code à droite ; c'est
  la démo, pas forcément le produit. READ-S https://huggingface.co/spaces/Qwen/Qwen3-Coder-WebDev/blob/main/app.py
- Historique de versions, partage, déploiement d'un Web Dev ordinaire : NON TROUVÉ.

## 8. Code interpreter et outils automatiques

- « Adaptive tool use » (Qwen3-Max-Thinking, janvier 2026, disponible dans Qwen Chat) : le modèle choisit seul
  entre **Search, Memory, Code Interpreter**, utilisables ensemble en mode Thinking, sans sélection manuelle.
  READ-S https://www.alibabacloud.com/blog/alibabas-latest-thinking-model-excels-at-adaptive-tool-use_602832
- Implémentation ouverte : code interpreter en conteneur Docker, seul le dossier de travail est monté.
  READ-P README Qwen-Agent
- Affichage dans le chat (code, sortie, graphiques, fichiers à télécharger) : NON TROUVÉ.

## 9. Deep Research

1. Questions de clarification d'abord, puis recherche complète après la réponse (flux en deux étapes).
   READ-S https://www.alibabacloud.com/help/en/model-studio/qwen-deep-research
2. Recherche : recherches web, analyse, rapport structuré. READ-S (API reference, même hôte)
3. Rapport : icône « œil » sous le résultat -> volet latéral de type PDF. READ-S VentureBeat (URL en 7)
4. Bouton **Create** en haut à droite du volet : **page web** (hébergée, images Qwen-Image) ou **podcast** à
   plusieurs voix (Qwen3-TTS), qui est une discussion à deux animateurs plutôt qu'une lecture. READ-S VentureBeat ;
   https://decrypt.co/345517/alibabas-qwen-deep-research-live-webpages-podcasts-seconds
5. Critique : un test a relevé des liens de sources vides. READ-S https://vc.ru/ai/1984769-alibaba-deep-research-qwen-chat
- Affichage du plan et de la progression, durée, quotas : NON TROUVÉ.

## 10. Recherche avec sources

- Réponse au format chat, avec **puces de domaines** et un **tiroir d'audit** optionnel à côté de la réponse.
  READ-S aiuxplayground (output)
- Critique du teardown : l'habillage de citations peut paraître plus fiable que la réponse (« trust theater »).
  READ-S (même source)

## 11. Image, vidéo, voix

- Image Generation dans le chat depuis le 2025-08-05 ; « Image Editing » comme fonction séparée (Qwen-Image-Edit,
  multi-images depuis 2509) ; Qwen-Image 2.0 unifie génération et édition. READ-P README Qwen-Image
- Choix du ratio avant génération (16:9, 1:1, 3:4…) ; vidéo d'environ 5 s ; limites gratuites contradictoires
  (4 vidéos/jour pour un utilisateur, pas de plafond net pour un autre). READ-S
  https://dev.to/fm/just-got-free-access-to-qwen-ai-video-generation-awesome-36of , https://crepal.ai/blog/?p=6121
- **Appel voix / vidéo temps réel** : « select the voice/video call option in the chat box » (Qwen3-Omni : 19
  langues en entrée voix, 10 en sortie, tours de parole naturels). READ-P
  https://raw.githubusercontent.com/QwenLM/Qwen3-Omni/main/README.md
- Partage d'écran : NON TROUVÉ. Fiabilité : un annuaire signale une voix parfois en panne. READ-S

## 12. MCP, mémoire, projets, historique

- **MCP** : dans l'app desktop (macOS juillet 2025, Windows août 2025), serveurs MCP lancés localement ; la voix,
  réservée au mobile, y manquait. READ-S
  https://alternativeto.net/news/2025/7/qwen-chat-launches-desktop-app-with-mcp-support-and-multitasking-features/ ,
  https://alternativeto.net/news/2025/8/qwen-chat-desktop-arrives-on-windows-with-mcp-support/
- Format de configuration côté Qwen-Agent : `{"mcpServers": {nom: {command, args}}}`. READ-P README Qwen-Agent
- MCP dans le chat web : **[corrigé 11/12]** présent : chaque modèle déclare `mcp: [image-generation,
  code-interpreter, amap, fire-crawl]` et `/api/config` a une fonction `mcp` combinable avec la réflexion. Ce sont
  des outils intégrés ; l'ajout d'un serveur MCP par la personne dans le web reste NON TROUVÉ.
- **Chat Memory** (16 oct. 2025) : mémoires explicites, pilotées par la personne, gérables et effaçables selon une
  source ; une autre dit que la consultation/suppression n'est pas précisée. READ-S
  https://pandaily.com/qwen-launches-chat-memory-adding-long-term-personalization-to-its-ai-assistant
- **Projets** : présents dans la barre latérale (mention du teardown uniquement) ; contenu, base de connaissances,
  instructions : NON TROUVÉ.
- Historique : synchronisé entre appareils (READ-S theairankings). Recherche, dossiers, épinglage, partage par
  lien, export : NON TROUVÉ. **[corrigé 11/12]** chat temporaire : existe (`permissions.chat.temporary: true`, icône
  `temporaryDialogue` dans l'en-tête mobile) ; partage : routes `/s/…` et `/s/video/…` (exclues par `robots.txt`).

## 13. Apps, réglages, raccourcis, erreurs

- Web, iOS, Android, macOS, Windows. READ-S theairankings ; Android en 2.8.x fin 2026, édition d'image ajoutée en
  1.7.1. READ-S https://www.apkmirror.com/?p=12442475
- Réglages, raccourcis clavier, états d'erreur et de quota : NON TROUVÉ. **[corrigé 11/12]** usage sans connexion :
  prévu (`enable_anonymous: true`, les deux modèles `is_visitor_active: true`) ; non essayé, l'application ne démarre
  pas sans `assets.alicdn.com`.
- Repère API : « context length exceeded » -> conseil officiel de démarrer une nouvelle conversation ; limites par
  minute qui se réinitialisent en une minute. READ-S https://help.aliyun.com/en/model-studio/error-code

## 14. Réglages côté API qui comptent

- Contexte : Qwen3.8-27B servi à 262 144 tokens (`--context-length 262144`), parseur de raisonnement `qwen3`,
  parseur d'outils `qwen3_coder`, API compatible OpenAI et Anthropic sur QwenCloud. READ-P README Qwen3.6
- Qwen3 / Qwen3-Coder : 256K natif, extensible à 1M. READ-P README Qwen3, README Qwen3-Coder
- Échantillonnage recommandé Qwen3 en mode thinking (exemple llama.cpp officiel) : temp 0,6, top-p 0,95, top-k 20,
  min-p 0, sortie max 32 768. READ-P README Qwen3
- Mise en garde officielle : un contexte par défaut trop petit (Ollama `num_ctx` 2048) casse la réflexion.
  READ-P README Qwen3

## 15. Ce que Bird peut en tirer (déductions, pas des faits Qwen)

- Un seul point d'entrée « + » pour pièces jointes et modes, effort (Auto / Réflexion / Rapide) dans le composer,
  modèle dans l'en-tête, structure dans la barre latérale.
- Outils choisis par le modèle (recherche, mémoire, code) sans bascule manuelle.
- Deep Research : clarifier -> rapport en volet -> « Créer » une page web ou un podcast à partir du rapport.
- Chaînage dans le fil : photo -> prompt -> image -> vidéo.
- Recherche : puces de domaines + tiroir d'audit, en veillant à ce que la citation prouve réellement la phrase.


## VU le 11/12

### Ce qui a chargé, ce qui n'a pas chargé

- Playwright Chromium, 1440×900 et 390×844 (mobile, tactile), DSF 1, clair et sombre, sans connexion ni compte.
  Aucun prompt envoyé.
- `https://qwen.ai/qwenchat` et `https://qwen.ai/home` : HTTP 200, **page blanche** aux deux largeurs. Le HTML ne
  contient que `<div id="ice-container">` ; tout le contenu vient de 30 scripts `g.alicdn.com/qwenweb/qwen-ai-fe/0.0.96/…`,
  refusés. Captures (une seule couleur, vérifié) : `01-qwenchat-1440-light`, `01-qwenchat-390-light`,
  `01-home-1440-light`, `01-home-390-light` (+ variantes `-full`, identiques). **La page d'accueil et sa façon de
  présenter les fonctions ne sont donc pas vues.**
- `https://chat.qwen.ai/` : HTTP 200, HTML pré-rendu par le serveur (254 Ko) **sans feuille de style ni script** :
  le squelette de l'écran d'accueil s'affiche en HTML nu. Captures : `01-chat-1440-light`, `01-chat-390-light`,
  `02-chat-1440-dark`, `02-chat-390-dark`, `03-chat-1440-dark-after-clicks`, `03-chat-390-dark-after-clicks`
  (clics sur le modèle, « + », « Auto », « Voice mode » : rien ne s'ouvre, l'image est identique octet pour octet).
- **Hôtes refusés par le proxy (à autoriser)** : `assets.alicdn.com` (application du chat : JS, CSS, traductions,
  logo), `g.alicdn.com` (site qwen.ai, traceur), `img.alicdn.com` (images), `d.alicdn.com` (mesure d'audience),
  `o.alicdn.com` (jQuery du captcha). Cités dans les scripts mais pas encore demandés, donc peut-être nécessaires
  ensuite : `aplus.qwen.ai`, `alidt.alicdn.com`, et l'hôte du captcha Aliyun (nom inconnu).
- Journal des échecs : `<scratch>/real/qwenchat/qdata/fails.log` ; HTML, textes et
  réponses JSON dans le même dossier `qdata/`.

Marquage de cette section : **VU-NU** = vu dans une capture, sans style (structure et libellés fiables, aspect
non) ; **SERVI** = lu dans ce que `chat.qwen.ai` / `qwen.ai` envoient à un visiteur (HTML pré-rendu,
`window.__prerendered_data`, `/api/config`, `/api/v2/configs/`, `/api/models`, `/manifest.json`, `/robots.txt`,
`qwen.ai/research/rss`) ; **DÉDUIT** = conclu de noms de classes ou d'icônes, pas observé. Le bundle client
(`main.js`, `translation-en-US.js`) est sur l'hôte refusé : aucun libellé de menu n'a pu y être lu.

### Écran d'accueil (bureau, 1440)

- En-tête, de gauche à droite : bouton « New Chat » (icône seule), sélecteur de modèle « Qwen3.7-Plus ⌄ »
  (`aria-label="Select Model"`, texte 16 px graisse 500), puis à droite « Log in » (bouton noir) et « Sign up »
  (bouton clair). VU-NU `01-chat-1440-light`.
- Centre : une seule phrase, « How can I help you? » (bloc de 40 px de haut), puis le composer, puis un conteneur
  de suggestions (`chat-prompt-recommend`) vide dans le HTML servi et masqué sous 800 px. Aucune puce de fonction,
  aucun logo sur bureau. Pied : « By using Qwen, you agree to our Terms of Service and Privacy Policy. » VU-NU.
- Composer, dans l'ordre : **« + »** (`aria-label="Select Mode"`, sert aussi aux fichiers : `<input type=file
  multiple>` juste à côté), champ « Ask Qwen » (une ligne), **« Auto »** (sélecteur de réflexion, liste déroulante),
  bouton **« Voice mode »** (icône d'onde). Pas de trombone, pas de micro, pas de bouton d'envoi à vide. VU-NU.
  Tout l'écran est une zone de dépôt (`id="dropzone-container"`). SERVI.
- Le chat est le « panneau gauche » d'un séparateur (`splitter-container-left-panel`) : un panneau droit
  redimensionnable existe pour l'aperçu (artifact / web dev). DÉDUIT. L'éditeur Monaco est préchargé dès l'accueil
  (`monaco-loader-vendor`), donc le code s'édite dans un vrai éditeur. DÉDUIT.
- Écran de chargement (squelette servi, connecté) : barre latérale de **240 px** (logo 75×20, bouton replier,
  3 barres, en bas avatar 28 px + nom + badge d'offre + bouton « upgrade » de 72 px), fond gris `#f7f7f9`, et le
  chat dans une **carte blanche arrondie** (rayon 6 px, marge 6 px) ; colonne de contenu `min(802px, 100% - 48px)`.
  Sous 768 px la barre latérale disparaît. Sombre : fond `#111112`, carte `#222`, page `#171717`. SERVI (CSS en ligne).
- Icônes livrées pour l'accueil (planche SVG) : `newDialogue`, `temporaryDialogue`, `search2`, `library`,
  `folderReleased`, `code`, `more2`, `sidebarLeft`, `sidebarRight`, `AIThink`, `mic`, `sendChat`,
  `soundPlaying`. `/api/config` annonce les entrées `community`, `coder`, `mylibrary`. La barre latérale contient
  donc très probablement : nouvelle discussion, recherche, bibliothèque, projets, code, communauté. DÉDUIT.

### Écran d'accueil (mobile, 390)

- Le serveur envoie un **autre arbre** (`h5-layout`), pas le bureau rétréci. En-tête : sélecteur de modèle à
  gauche (ouvre une feuille, `aria-haspopup="dialog"`), à droite l'icône de **chat temporaire** puis « Log in »
  seul (pas de « Sign up »). Centre : logo, « How can I help you? », « Ask Qwen, Know More. ». VU-NU `01-chat-390-light`.
- Composer mobile : « + », champ, « Voice mode ». **Pas de sélecteur de réflexion** dans le composer mobile.
  Le champ fichier n'est pas `multiple`. Taille de police calée sur la largeur (base 375 px). SERVI.
- Navigateur trop ancien : page de repli « Download App », QR code iOS / Android. SERVI.

### Modèles (SERVI, `/api/models` et `__prerendered_data`)

| Modèle | Description courte affichée | Contexte | Sortie max |
| --- | --- | --- | --- |
| Qwen3.7-Plus (défaut) | « The high-performance large language model in the Qwen3.7 series, supporting text and multimodal tasks. » | 1 000 000 | 65 536 |
| Qwen3.8-Max | « The flagship of Qwen3.8 model delivering state-of-the-art performance. » | 1 000 000 | 131 072 |

- Les deux : `auto_thinking: true`, `auto_search: true` (le modèle décide de réfléchir et de chercher),
  `thinking_format: "summary"`, `think_skip.enable: true`, entrées image / document / vidéo / audio, lecture d'URL.
- Types de discussion déclarés par modèle : `t2t`, `t2v` (vidéo), `t2i` (image), `image_edit`, `search`,
  `artifacts`, `web_dev`, `deep_research`, `travel`, `learn`, `slides`, `vqa`, `translate`. Nouveaux par rapport au
  premier relevé : **travel**, **learn**, **translate**, et un **`agent_mode`** dans `/api/config`.
- Outils intégrés : `image-generation`, `code-interpreter`, `amap` (cartes), `fire-crawl` (lecture de pages).
- Le flux RSS de qwen.ai annonce Qwen4-Max (16/11/2026) ; il n'est pas dans la liste servie au visiteur.

### Règles du produit (SERVI, `/api/config`, version serveur 0.4.4, front 0.3.63)

- **Combinaisons de modes** (`feature_feature`) : la réflexion se combine avec search, mcp, web_dev, artifacts,
  learn, slides ; deep_research a son propre « research_mode » ; image, vidéo, édition d'image et travel ne se
  combinent avec rien. Un seul mode à la fois, plus la réflexion.
- **Pièces jointes par mode** (`feature_file`) : fichier + image + vidéo + audio pour réflexion, web_dev,
  artifacts, slides ; fichier + image pour deep_research, learn, image, vidéo, agent_mode ; fichier seul pour
  search et mcp ; rien pour travel.
- **Limites** : image 20 Mo × 5 ; document 20 Mo × 5 ; vidéo 2 000 Mo × 1, 3 600 s ; audio 2 000 Mo × 1,
  10 800 s ; édition d'image 3 images ; mode agent 10 fichiers, 25 Mo chacun, PDF 10 Mo, 50 Mo au total ;
  **projets : 10 au plus, 5 fichiers par projet**.
- **Droits du chat** (`permissions.chat`) : `temporary`, `edit`, `delete`, `file_upload` à vrai ; `t2t`,
  `thinking`, `search`, `tts`, `t2i`, `image_edit`, `web_dev`, `artifacts`, `travel` à 1 ; `deep_research`,
  `slides`, `t2v`, `mcp`, `agent_mode` à 5. Le sens de 1 et 5 n'est pas donné ; hypothèse non vérifiée : 5 = palier
  plus restreint (connexion ou crédits). Lecture à voix haute (`tts`) et modification d'un message existent.
- Visiteur : `enable_anonymous: true`. Connexion : Google, GitHub, Apple. Paiement actif avec crédits membre et
  crédits agent ; abonnement désactivé. Mémoire `memory_version: v1`, recherche `search_version: v2`,
  `personalization_control: false`. Projets activés, notifications activées.
- 19 langues d'interface, dont `fr-FR` ; thème `system` / `light` / `dark` (aussi `?theme=dark`, `?lang=`).
- Vérification de provenance des médias générés : `qwen.ai/content-provenance/media/detection/verify` (l'une des
  deux seules pages du sitemap).
- Origine : le manifeste servi dit encore « Open WebUI is an open, extensible, user-friendly interface… » ; front
  React + Ant Design + Vite, Markdown par `marked` + `DOMPurify`. Le navigateur appelle 5 hôtes tiers dès l'accueil
  (CDN, deux traceurs, captcha) : à ne pas copier, contraire à la CSP de Bird.

### Toujours pas vu (ne rien supposer)

Page d'accueil qwen.ai ; contenu du « + », des 7 modes de réflexion, du menu modèle ; barre latérale réelle ;
streaming, arrêt, régénérer, branches ; affichage de la réflexion ; panneau d'aperçu web dev / artifacts ; sources
de recherche ; deep research ; réglages ; mur de connexion et quotas visiteur ; rendu visuel (espacements,
couleurs, animations). Tout cela demande `assets.alicdn.com` au minimum.
