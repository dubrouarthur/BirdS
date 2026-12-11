# Qwen Chat / Qwen Studio : fonctionnement du produit (relevé du 2026-12-11)

## 0. Limites de ce relevé (à lire d'abord)

- **Mise à jour du 11/12 (second passage)** : `qwen.ai` et `chat.qwen.ai` répondent maintenant, mais l'interface
  n'est toujours pas visible telle qu'un visiteur la voit : tout le JS et le CSS sont servis par `*.alicdn.com`,
  encore refusé. Voir la section « VU le 11/12 » en fin de fichier ; les lignes ci-dessous marquées
  **[corrigé 11/12]** ont été confrontées à ce que le serveur de Qwen envoie réellement.
- **Mise à jour du 11/12 (troisième passage)** : les hôtes `*.alicdn.com` demandés sont ouverts, l'interface
  s'affiche maintenant **avec ses styles** (accueil, menus, feuilles mobiles, clair et sombre). Voir la section
  « VU avec styles le 11/12 » en fin de fichier. Toujours pas vu : une conversation (l'envoi d'un visiteur bute sur
  le mur de connexion, `auth.qwen.ai` étant refusé). Deux corrections au second passage : les niveaux de réflexion
  sont **3** (Auto, Thinking, Fast), pas 7 ; l'icône en haut à droite sur mobile est « New Chat », pas le chat temporaire.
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
  **[corrigé au troisième passage : le menu ouvert montre 3 choix, Auto / Thinking / Fast ; l'attribut `data-modes="7"` compte donc autre chose que les choix proposés à un visiteur.]** **[corrigé 11/12]** le sélecteur servi porte `data-mode="Auto" data-modes="7"` : sept modes, pas trois (noms non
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

**[corrigé au troisième passage : l'accueil, les menus et l'aspect sont maintenant vus, voir « VU avec styles le 11/12 ».]**
Page d'accueil qwen.ai ; contenu du « + », des 7 modes de réflexion, du menu modèle ; barre latérale réelle ;
streaming, arrêt, régénérer, branches ; affichage de la réflexion ; panneau d'aperçu web dev / artifacts ; sources
de recherche ; deep research ; réglages ; mur de connexion et quotas visiteur ; rendu visuel (espacements,
couleurs, animations). Tout cela demande `assets.alicdn.com` au minimum.

## VU avec styles le 11/12

Troisième passage, même jour. Playwright Chromium, 1440×900 et 390×844 (tactile, UA iPhone), DSF 1, visiteur non
connecté, aucun identifiant saisi. Captures : `<scratch>/real/qwenchat/qwen-shots3/`
(79 fichiers, tous regardés). Journal des requêtes en échec : `qdata/fails3.log`. Scripts : `q3/`.

Marquage : **VU** = vu dans une capture avec styles ; **MESURÉ** = valeur lue par `getComputedStyle` /
`getBoundingClientRect` dans la page réelle ; **CSS-SERVI** = lu dans les feuilles de style et le fichier de
traduction que Qwen sert (`assets.alicdn.com/g/qwenweb/qwen-chat-fe/0.3.63/`, copie dans `qassets/`), donc exact
mais **non observé en fonctionnement** ; **ILLUSTRATION** = image de la page marketing qwen.ai (copie dans
`qimg/`), qui montre une version plus ancienne de l'interface (modèle « Qwen3-32B »).

### Ce qui s'est affiché

- `https://chat.qwen.ai/` : accueil complet, stylé, aux deux largeurs, clair et sombre. VU `01-chat-1440-light`,
  `32-dark-1440-home`, `40-light-390-home`, `40-dark-390-home`.
- `https://qwen.ai/qwenchat` (page produit) et `https://qwen.ai/home` (page d'accueil du site) : complètes, clair et
  sombre, défilées jusqu'au pied. VU `01-qwenchat-*`, `01-home-*`, `50-qwenchat-1440-s1…s9`, `50-home-1440-s1…s6`,
  `51-*-390-top`.
- Thème : qwen.ai suit le réglage sombre du système ; **chat.qwen.ai ne le suit pas pour un visiteur** (rendu clair
  avec `prefers-color-scheme: dark`, captures `01-chat-*-osdark-renders-light`) ; le sombre s'obtient par
  `?theme=dark`. MESURÉ.
- **Chat visiteur : non obtenu.** Appuyer sur Entrée (mode Thinking, puis mode Web Dev) ouvre la fenêtre
  « Welcome to Qwen » ; aucune requête de chat ne part. La session visiteur se demande à `auth.qwen.ai`
  (`/api/v2/auths/`), hôte refusé. On ne peut donc pas dire si le mur est la règle ou l'effet du refus ; le produit
  contient les textes « You've reached the guest chat limit. Log in to continue. » et « {{capability}} is not
  supported in guest mode. », ce qui indique qu'un chat visiteur limité existe. **Zéro prompt n'a quitté le navigateur.**

### Hôtes encore refusés par le proxy (liste exacte, aucun contournement tenté)

| Hôte | Rôle constaté | Effet sur ce relevé |
| --- | --- | --- |
| `auth.qwen.ai` | session (visiteur ou compte), `/api/v2/auths/`, `/auths/refresh` | **bloque tout envoi de message** |
| `at.alicdn.com` | polices d'icônes (`/t/a/font_*.css`, `.js`) | la plupart des icônes des menus manquent (lignes sans pictogramme, 4 tuiles « Upload » vides sur mobile) |
| `aplus.qwen.ai` | mesure d'audience (≈ 3 100 appels refusés) | aucun |
| `ss.qwen.ai` | journal de comparaison | aucun visible |
| `alidt.alicdn.com`, `fourier.taobao.com`, `fourier.alibaba.com`, `sg-wum.alibaba.com`, `<aléatoire>.tdum.alibaba.com` (ex. `bjagvv.tdum.alibaba.com`) | contrôle anti-robot / empreinte | inconnu ; peut être exigé avant un chat |
| `dw-data-channel-sg.ucweb.com`, `www.googletagmanager.com`, `app.adjust.com`, `app.adjust.world` | traceurs | aucun |

Les échecs `img.alicdn.com` / `assets.alicdn.com` du journal sont des `ERR_ABORTED` (page fermée pendant le
chargement), pas des refus.

### Mise en page de l'accueil, bureau 1440×900 (MESURÉ, VU `01-chat-1440-light`)

- Fond de page `#f7f7f9` ; tout le chat est **une carte blanche** à 6 px du bord, rayon 10 px, sans ombre. En
  sombre : page `#111112`, carte `#222`.
- En-tête dans la carte : 48 px de haut, marge intérieure 8 px. À gauche un bouton icône 32×32 (« New Chat »,
  infobulle noire au survol) puis le sélecteur de modèle (150×32, texte 16 px, chevron, rayon 6, fond gris léger au
  survol / ouvert). À droite « Log in » (67×32, fond `#222`, texte blanc, rayon 8, 14/24 px) et « Sign up » (76×32,
  fond blanc, bord `rgba(34,34,34,.06)`). Pas de barre latérale pour un visiteur.
- Titre « How can I help you? » : **24 px / 40 px, graisse 400**, couleur `#222`, centré, haut à y = 299.
- Composer : commence **40 px sous le titre** (y = 379), donc bloc titre + composer centré un peu au-dessus du
  milieu (le haut du composer est à 42 % de la hauteur). Rien d'autre à l'écran, sauf la ligne légale en pied
  (10 px / 14 px, gris, à 16 px du bas de la carte).
- Police : `system-ui, ui-sans-serif, -apple-system, BlinkMacSystemFont, Inter, NotoSansHans, sans-serif`.
- Couleurs du système (jetons servis, clair → sombre) : texte `#222` → `#fafbff` ; secondaire `#666` →
  `rgba(250,251,255,.7)` ; légende `#999` → `rgba(250,251,255,.5)` ; désactivé `#ccc` → `rgba(250,251,255,.24)` ;
  bord `rgba(34,34,34,.06)` → `rgba(250,251,255,.12)` ; survol d'option `rgba(34,34,34,.03)` →
  `rgba(250,251,255,.05)` ; couleur de marque `#0011ff` → `#426eff` ; bouton principal `#222` → `#fff` (inversé) ;
  capsule (composer, menus) `#fff` → `#2c2c2c`. **Le bleu de marque ne sert qu'à la puce de mode et aux liens** ;
  tout le reste est noir, blanc et gris.

### Anatomie du composer, bureau (MESURÉ)

- Boîte : **760 px de large** (maximum), **58 px de haut** sur une ligne, marge intérieure 12 px, bord 1 px
  `rgba(34,34,34,.12)` (sombre `rgba(250,251,255,.2)`), **rayon 28 px**, ombre `0 8px 16px -4px rgba(0,0,0,.05)`.
- Sur une ligne, de gauche à droite : « + » rond 32×32 (icône 15 px, fond gris au survol) ; champ 569 px, texte
  **16 px / 26 px**, marge intérieure 3px 8px, texte d'attente « Ask Qwen » en `#ccc` ; sélecteur de niveau « Auto ⌄ »
  (libellé 14 px / 22 px + chevron 16 px, sans bord) ; bouton d'action **rond 32×32, fond `#222`**, icône blanche.
- Le bouton d'action change de rôle : **onde sonore (« Voice mode ») quand le champ est vide, flèche vers le haut
  (« Send ») dès qu'il y a du texte**. Jamais deux boutons. Pour un visiteur l'onde affiche l'infobulle « Use voice
  and video chat is not supported in guest mode. ». VU `10-light-1440-composer-typed`, `-voice-hover`.
- Dès qu'il y a plusieurs lignes **ou** un mode choisi, la boîte passe en deux étages : le texte en haut sur toute
  la largeur, et une rangée de commandes en bas (« + », puce de mode, … niveau, action). Hauteur 106 px avec un mode
  et une ligne ; 210 px avec 5 lignes. La boîte grandit vers le bas, le titre ne bouge pas. VU `-composer-multiline`.
- **Puce de mode** (après choix dans « + ») : pilule 32 px de haut, rayon 999, marge 4px 8px, fond
  `rgba(0,68,255,.05)` (sombre `rgba(66,110,255,.12)`), icône 14 px + libellé 14/24 px en bleu de marque `#0011ff`
  (sombre `#426eff`). Un seul mode à la fois ; le texte d'attente change avec le mode (« Describe the web page you
  want to generate. », « Describe the image you want to generate. »). VU `11-light-1440-mode-webdev`.
- Sous le composer, **seulement quand un mode est choisi**, à 24 px : des amorces propres au mode. Web Dev : bande
  de 4 vignettes 189×199 (bande arrondie 28 px, 2 px entre vignettes, titre sur 2 lignes + capture, bouton pilule
  « Use Prompt » au survol). Create Image : 4 images, même bande, légende + « Use Prompt » au survol, et deux
  sélecteurs en plus dans le composer (« Qwen-Image 3.0 ⌄ », « 16:9 ⌄ »), le niveau disparaît. Web search : 5 lignes
  de texte précédées d'une loupe (36 px de pas, fond gris au survol). Sans mode : rien. VU `11-*-mode-*`, sheet `d02`.

### Menus, libellés mot pour mot (VU + texte du DOM)

- **Sélecteur de modèle** (`10-light-1440-model-open`) : panneau 380×270 sous le déclencheur, rayon 16, marge 8,
  ombre `0 12px 36px rgba(0,0,0,.1)`. Contenu : légende « Model » (14 px, `#999`) ; « Qwen3.7-Plus » (14/26 px) +
  « The high-performance large language model in the Qwen3.7 series, supporting text and multimodal tasks. »
  (12/16 px, `#999`) ; « Qwen3.8-Max » + « The flagship of Qwen3.8 model delivering state-of-the-art performance. » ;
  filet ; boutons « Log in » / « Sign up ». Pas de coche, pas de version, pas de badge.
- **« + »** (`10-light-1440-plus-open`, `11-…-plus-more`) : menu **de la largeur du composer (760 px)**, ouvert
  3 px dessous, rayon 12, marge 4, bord `rgba(34,34,34,.06)`, ombre `0 12px 24px -2px rgba(0,0,0,.05)`. Lignes de
  36 px (pas de 40), 14/24 px, marge 6px 12px, rayon 8, icône à gauche, fond gris au survol. Dans l'ordre :
  1. « Upload attachment » + précision grise « file, image, video, audio » (devient « file » en mode Web search) — grisé visiteur
  2. « Agent Mode » + « Plans the work and gets it done » — grisé visiteur
  3. « Web Dev »
  4. « Create Image »
  5. « Create Video » — grisé visiteur
  6. « Web search »
  7. « Deep Research » — grisé visiteur
  8. « More » › sous-menu à droite : « Slides » (grisé), « Artifacts », « Learn », « Travel Planner »
  9. « Tools » avec interrupteur 28×16 à droite — grisé visiteur
  Une ligne grisée survolée affiche « Log in » à droite de la ligne (pas d'infobulle, pas de cadenas).
- **Niveau** (`10-light-1440-auto-open`) : petit menu 126 px, 3 lignes : « Auto » (coche à droite sur le choix
  courant), « Thinking », « Fast ». Le chevron se retourne à l'ouverture. Textes d'aide servis, non vus affichés :
  « Devoting extra time to a deeper analysis. », « Fast, reliable responses for quick tasks. ».
- **Mur de connexion** à l'envoi (`22-p1-done`, `32-dark-1440-wall`) : fenêtre centrée 480 px, rayon ≈ 16, voile
  `rgba(0,0,0,.05)` + flou du fond. « Welcome to Qwen » (16/28 px, 500) ; « Log in to unlock features like video
  generation, get more generation credits, and sync your chat history. » (14/24 px) ; deux boutons pleine largeur
  de 48 px : « Log in » (noir) puis « Sign up » (clair). Le texte tapé reste dans le composer derrière.
- **Page de connexion** (`11-light-1440-login-click`, rien saisi) : « Login with verification code », champ
  « Enter Your Email », « Continue », « Log in with a password », « or », « Continue with Google / GitHub / Apple ».
- Non accessibles à un visiteur, donc **non vus** : barre latérale, réglages, chat temporaire, menu du compte.
  Libellés servis : « New Chat », « Search Chats », « Archived Chats », « New Project », « Move to Project »,
  « Temporary Chat », « You are now in a temporary chat. », « Start temporary chat », « Close temporary chat »,
  « Keyboard shortcuts », « Download App », « Upgrade Plan », « Log out ». CSS-SERVI. ILLUSTRATION `qimg/m10.png`
  (ancienne version) : logo, « New Chat », « Search Chats », « My Library », « Community », « Code Agent »,
  « Projects », « Chats / Today ».

### Mobile 390×844 (MESURÉ, VU `40-*-390-*`, `41-*`)

- En-tête 66 px : modèle à gauche (15 px, graisse 600, chevron), à droite icône « New Chat » 21 px puis « Log in ».
  Toucher « New Chat » sur une discussion vide affiche un toast en haut : « Already in a new conversation ».
- Centre : logo bleu 32 px, puis deux lignes de 18,7 px : « How can I help you? » / « Ask Qwen, Know More. ».
- Composer **collé en bas** : 357×47, marges latérales 17 px, rayon 24, bord identique au bureau, sans ombre au
  repos ; « + » 32 px, champ 16,6 px, bouton rond 33 px. Ligne légale 10,4 px dessous. Pas de sélecteur de niveau.
  Avec du texte : 365×156, texte en haut, « + » et flèche d'envoi en bas (`40-dark-390-typed`).
- **« + » = feuille du bas** (rayon haut 20 px, fond gris clair, voile sombre derrière) : légende « Upload », 4
  tuiles blanches 83×83 rayon 16 (pictogrammes absents ici, police d'icônes refusée) ; puis une carte blanche avec
  des lignes de 50 px (titre 15,6 px, graisse 500) : « Thinking » avec « Auto ⌄ » à droite, « Tools » avec
  interrupteur (grisé), puis à plat, sans « More » : « Web Dev », « Create Image », « Create Video » (grisé),
  « Web search », « Deep Research » (grisé), « Slides » (grisé), « Artifacts », « Learn », « Travel Planner ».
  Le niveau de réflexion vit donc **dans la feuille**, pas dans le composer.
- **Modèle = feuille du bas** : titre centré « Models », les deux modèles avec leur ligne de description, filet,
  « Log in » / « Sign up » en deux boutons égaux.

### Conversation : réflexion, flux, panneau d'aperçu (CSS-SERVI et ILLUSTRATION, **pas vus en fonctionnement**)

- Colonne de discussion : 800 px au plus, 32 px de marge latérale ; composer 760 px.
- Message de la personne : bulle à droite, 70 % de large au plus, **rayon 18 px**, marge 9px 16px, fond bleu très
  pâle `#ebf5ff` (sombre `#293652`), texte 16/26 px. Réponse : pas de bulle, texte courant, blocs espacés de 16 px.
- **Réflexion** : une pilule compacte au-dessus de la réponse (marge 6px 12px, rayon 12, fond `#f7f8fc`, icône
  20 px, titre 14/24 px graisse 600, chevron). Pendant la réflexion le titre **miroite** (dégradé gris → noir → gris
  qui traverse le texte, `3s linear infinite`) ; textes : « Thinking... », puis « Thinking completed » (ou
  « Thinking stopped »), suivis de « · {{budget_tokens}} budget » / « , took {{seconds}}s ». Ouverte, elle montre le
  raisonnement en gris (14/24 px, `#8c8d9b`) derrière un filet vertical de 2 px (`#e1e3ea`, retrait 16 px).
  ILLUSTRATION `qimg/m01.png`. Une variante existe en **panneau latéral de 400 px** « thinking and sources »
  (en-tête 48 px, contenu à 20 px, résumés limités à 5 lignes), qui réunit réflexion et sources.
- **Flux du texte** : chaque morceau arrivé apparaît en fondu (`fade-in .6s ease-in`, une fois). États d'outil avec
  « … » animés (1,5 s). Bouton rond pour redescendre en bas, cerclé d'un anneau qui tourne pendant la génération.
- **Arrêt** : le bouton d'action du composer (même rond 32 px noir) devient « stop ». Sous une réponse : barre
  d'icônes espacées de 20 px ; libellés servis : « Good Response », « Bad Response », « Read aloud », « Branch in new
  chat », « Copy last response ». Régénérer et modifier existent (droit `edit` servi) ; leurs libellés exacts n'ont
  pas été retrouvés.
- **Panneau droit** (aperçu, artifacts, sources) : même carte arrondie 10 px que le chat, séparée par 6 px de fond
  gris ; il s'ouvre en **0,3 s** (`transition: all .3s ease`), se redimensionne par une barre de 2 px, le chat garde
  440 px au minimum. En-tête 48–56 px : titre 16/28 px graisse 600 à gauche, un **interrupteur à deux positions en
  pilule** (aperçu / code, 33 px de haut, position active sur fond blanc), groupe de boutons 24 px, croix de
  fermeture. Vue code : arbre de fichiers de 190 px à gauche + éditeur ; vue aperçu : iframe sur fond blanc. Textes :
  « Generate a web page preview », « Preview in browser », « Restart preview », « Preview failed », « Share your
  creativity by deploying. », « Deployment is unavailable in guest mode. ». ILLUSTRATION `qimg/m07.png` (code à
  gauche dans le fil, aperçu à droite), `qimg/m03.png` (panneau « Search Source · 7 » : n°, URL, date, titre, extrait).
- Recherche : pastille de citation ronde de 16 px en bleu pâle dans le texte ; états « Searching the web »,
  « Searched {{count}} sites ». Pied : « AI-generated content may not be accurate. ».

### Pages qwen.ai (VU)

- `qwen.ai/home` : barre du haut (logo, Qwen, Qwen Code, Research, API Platform, Ambassador, EN, « Download »,
  « Try Qwen » bleu) ; titre « Ask Qwen, Know More » ; **un composer d'essai** (grand, fond gris, texte d'attente qui
  change de langue) et 6 puces : « Search », « Web Dev », « Artifacts », « Deep Research », « Image Generation »,
  « Video Generation » ; 3 cartes (Qwen « Use Now », API Platform, Download) ; « Product Features » (6 tuiles en
  dégradé) ; « Latest Research » (4 cartes) ; pied de page.
- `qwen.ai/qwenchat` : très grand titre « Ask Qwen, Know More », texte, « Start now » / « Download the app », puis 7
  blocs image + texte en alternance (réflexion, écriture, recherche, documents, multimodal, images et vidéos,
  code), téléchargements, « Get started with Qwen ».

### Toujours pas vu (ne rien supposer)

Une conversation réelle : vitesse et cadence du flux, pilule de réflexion en mouvement, arrêt, régénérer,
modifier, branches ; le panneau d'aperçu en fonctionnement ; les sources ; deep research ; barre latérale, réglages,
chat temporaire ; quotas visiteur. Il faut au minimum `auth.qwen.ai` (et peut-être les hôtes anti-robot du tableau).
