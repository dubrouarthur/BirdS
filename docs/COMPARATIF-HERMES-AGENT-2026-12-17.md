# Bird face à Hermes Agent — état au 17/12/2026

- **74 fonctionnalités d'Hermes Agent comparées au code de production de Bird, toutes vérifiées : 13 En prod, 31 Partiel, 12 Autre approche, 16 Absent, 2 Hors sujet.**
- Bird couvre déjà 25 besoins sur 74, en production ou par sa propre voie, et 31 en partie ; il est devant sur 8 terrains, de l'empreinte de chaque réponse à la donnée officielle sourcée et aux livrables vérifiés.
- Les 16 absents touchent l'identité d'Hermes (messageries, tâches programmées, voix, apprentissage autonome, action sur le web et l'ordinateur) : le plan ci-dessous en couvre 13, en 11 chantiers classés par impact, précédés de la priorité n° 1 décidée le 17/12 : **Bird Desktop**.

> **Décision du 17/12/2026 : Bird Desktop.** Bird aura son application de bureau, comme Hermes Desktop, et fera mieux : elle **planifie des tâches** et **prend la main sur l'ordinateur** (fichiers, programmes, console) en passant par **l'API de Bird avec un compte Bird**, comme Hermes Desktop passe par un compte Nous Portal. Le modèle décide, l'application exécute sur l'ordinateur sous accord, avec arrêt d'urgence et journal ; rien n'est lancé sans compte Bird. Le **mode sécurisé** reste l'option hors ligne, garantie par l'OS, pour les données qui ne doivent jamais sortir. Conception en cours (étude d'Hermes Desktop et de son cron, deux conceptions indépendantes, un plan relu), puis construction par lots.

Statuts : **En prod** (équivalent en production) · **Partiel** (une partie seulement, ou réservé à certains comptes) · **Autre approche** (même besoin servi autrement) · **Absent** · **Hors sujet** (sans objet pour Bird). Aucune ligne n'est « non vérifiée » : les 74 ont été contre-vérifiées dans le code.

## 1. Fonctionnalité par fonctionnalité

### Surfaces, installation et hébergement

*8 fonctionnalités : 6 Partiel, 2 Autre approche.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| CLI et TUI (F01) | **Partiel** — `bird-agent` converse dans le terminal (models, doctor, run, chat) et `bird` pilote Bird local, mais la réponse arrive d'un bloc et les outils n'ont pas de réseau. | Une vraie TUI (flux, multiligne, historique, commandes slash, interruption, sortie JSON), les outils web et Atelier, une diffusion en libre-service au lieu de « sur contact ». |
| Application Desktop et webapp (F02) | **Partiel** — Web app installable (PWA) avec canevas Aperçu et Code, téléchargements Word, PowerPoint, Excel, CSV et PDF, sélecteur de modèle et jauge de contexte ; complément Office en pilote. | Une appli de bureau signée (Windows, macOS), aussi sobre que le web ; terminal interactif, volets multiples. Bird Desktop n'était qu'une étude (12/12) : sa construction est décidée le 17/12 (voir § 3, chantier 0). |
| Outils avancés du Desktop (F03) | **Partiel** — Le web offre la boîte Livrables, le volet Git (diff, branches, restauration, PR GitHub), l'arrêt et le guidage du Mode Agent, les puces de suites et les notes par page. | Saisie rapide par raccourci global, mode Annotate sur une page vivante, galerie des livrables de toutes les conversations, worktrees pour agents parallèles. |
| Application mobile (F04) | **Autre approche** — Le chat tient à 360 px et s'installe en PWA ; le compte synchronise conversations, projets et réglages, et une réponse reprend après fermeture du navigateur. | Applis natives iOS et Android, notifications push, partage système ; seule une notification du navigateur signale aujourd'hui le réveil du modèle, page ouverte. |
| Personnalisation, 17 langues, extras ludiques (F06) | **Partiel** — Français et anglais à parité, thème système, clair ou sombre, touches ludiques (oiseau qui se pose, mini-jeu « Bird décolle », oiseaux des niveaux de réflexion). | Bird a 2 langues contre 17 ; ni skins, ni choix de police, ni mascotte qui réagit à l'agent, ni succès. |
| Installation multiplateforme et mises à jour (F62) | **Partiel** — Rien à installer en ligne ; Bird local s'installe sur invitation (Linux, macOS, WSL et Windows) et se pilote par `bird start`, `stop`, `status`, `logs` et `open`. | `bird update` avec canaux et signature, installeur Windows natif, image Docker ou Nix ; Bird local est fermé au public depuis le 07/12. |
| Hermes Cloud, veille et relais (F63) | **Autre approche** — Bird est lui-même hébergé ; les forfaits payants ont une VM privée par compte, rangée après 30 min et reconstruite depuis git ; Bird local garde recherche et cours grâce aux relais de Bird. | Transférer en un geste un Bird local vers le compte en ligne (mémoire, agents, réglages), gérer ses instances depuis la conversation. |
| Assistant d'installation, diagnostics, docs pour agents (F74) | **Partiel** — Visite guidée, Académie (8 cours, certificats), `bird status` et `logs`, `bird-agent doctor`, `/api/health` et description OpenAPI publiée. | `llms.txt` et serveur MCP de la documentation pour les agents de code, rapport de diagnostic partageable avec avis de confidentialité. |

### Messageries, webhooks et passerelles

*5 fonctionnalités : 2 Autre approche, 3 Absent.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Passerelles de messagerie, plus de 20 plateformes (F08) | **Absent** — On joint Bird par le web, le complément Office et l'API ; aucune passerelle, aucun connecteur Slack. | E-mail d'abord, puis Telegram et WhatsApp, Slack et Teams, en gardant les cartes de Bird (clarifications, accords) et le garde d'egress. |
| Expérience native en messagerie et continuité (F09) | **Absent** — La continuité passe par le web : synchro chiffrée entre appareils, reprise après fermeture, réponses finies en arrière-plan, appairage Office. | /handoff vers une messagerie, boutons natifs d'accord et de choix, notifications de progression, réglages par canal. |
| Mode livrable, pièces jointes (F10) | **Autre approche** — Word, Excel et PowerPoint natifs, PDF, images et sites arrivent en cartes avec aperçu, versions et téléchargement, contrôlés contre l'historique réel des outils. | Le même rendu dans les messageries, une fois la passerelle livrée. |
| Webhooks et `hermes send` (F34) | **Absent** — Seule l'API v1, en bêta payante sur invitation, permet à un script d'appeler Bird. | Webhooks entrants signés (HMAC) qui lancent un agent, notification en fin de tâche, envoi vers une messagerie. |
| Contrôle d'accès à la passerelle (F66) | **Autre approche** — Sans passerelle, l'accès passe par les comptes, des déploiements par drapeau, la console d'administration, l'appairage Office à usage unique et la clé d'appairage de Bird local. | Listes d'autorisés par plateforme, appairage par code, droits sur les commandes : à concevoir avec la passerelle. |

### Conversation et contexte

*5 fonctionnalités : 3 En prod, 1 Partiel, 1 Autre approche.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Contrôles de conversation (F07) | **En prod** — File d'attente modifiable pendant la réponse, « Envoyer maintenant à l'agent » lu entre deux étapes, versions de réponse, modification d'un ancien message (bifurcation), Ramifier, export et import. | /btw (question annexe hors historique), réorganisation de la file, export HTML avec secrets masqués. |
| Historique et recherche plein texte (F14) | **En prod** — Recherche dans questions, réponses et brouillons (archives comprises), épingler, archiver, exporter ; l'outil `recall` retrouve des extraits datés. | `recall` ne voit que 60 conversations récentes plus 10 par titre ; indexer tout l'historique chiffré, sans index en clair. |
| Fichiers de contexte (SOUL.md) et références @ (F16) | **Autre approche** — Consignes de projet (4 000 caractères, 4 fichiers), préréglages de ton, `#` pour une base de connaissances citée, « Citer un passage ». | Références @fichier et @url, lecture de l'AGENTS.md d'un dépôt importé, /init. |
| Compression automatique du contexte (F17) | **En prod** — Les vieux tours sortent par blocs avec au plus 5 faits extraits par le modèle et vérifiés dans le code ; micro-compaction à 85 % dans la boucle de travail ; badge « Contexte résumé ». | Bouton « Résumer le contexte » à la demande, préparation en arrière-plan. |
| Liste de tâches et clarification (F20) | **Partiel** — `todo_write` tient un « Plan de travail » en direct, mais la carte de clarification (2 à 4 options, « Passer ») ne sort pas dans la boucle d'agent : le modèle de production demande en texte. | Clarification dans la boucle d'agent, formulaire de plusieurs questions validé par schéma (Hermes en groupe jusqu'à 5). |

### Mémoire, apprentissage et compétences

*5 fonctionnalités : 1 En prod, 2 Partiel, 1 Autre approche, 1 Absent.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Mémoire persistante (F11) | **En prod** — « Ce que Bird retient » : 20 repères décidés par le modèle à partir des seuls messages de la personne, filtrés (données sensibles, ordres), modifiables, en pause ou effaçables. | Écriture immédiate sur « retiens que… » (aujourd'hui une passe par jour plus une à la demande), mémoire par agent Studio. |
| Boucle d'apprentissage fermée (F12) | **Partiel** — La mémoire montre sa provenance (« Appris le … dans … ») et ses usages, mais aucune revue ne suit chaque tâche. | Revue de fond après une tâche, leçons enregistrées en compétences, notification « appris », /refine, journal de ce qui a été appris. |
| Skills auto-écrites, /learn, curateur (F13) | **Absent** — L'agent n'écrit ni ne corrige de compétence : l'auto-compétence du moteur est coupée volontairement. | Compétence proposée par le modèle après une réussite, validée par schéma et par la personne ; /learn ; curateur qui fusionne et retire. |
| Mémoire externe et modèle de l'utilisateur (F15) | **Autre approche** — Mémoire intégrée et contrôlée, profil « Votre ton », rappel personnel sur les conversations chiffrées, bases de connaissances (`search_knowledge`). | Recherche sémantique (embeddings) ; pas de service de mémoire tiers, par choix de confidentialité. |
| Skills et Skills Hub (F59) | **Partiel** — Le Studio accepte des SKILL.md (20 000 octets, 6 par agent, validés, chargés à la demande) ; 9 compétences maison FR et EN attendent l'ouverture du moteur. | Bibliothèque de compétences vérifiées (analyse de sécurité, licences, format agentskills.io), appel par /nom. |

### Boucle d'agent, code et exécution

*7 fonctionnalités : 3 En prod, 3 Partiel, 1 Autre approche.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Boucle agentique et garde-fous (F18) | **En prod** — Appels d'outils natifs sous budgets, lectures en parallèle, arrêt et consignes en cours de route, appel répété refusé, texte en boucle coupé, brouillon annoncé mais absent repéré. | Parallélisme limité aux lectures des projets de code ; boucle complète réservée au grand modèle. |
| Jeux d'outils et Tool Search (F19) | **En prod** — Au-delà de 24 000 caractères de schémas, les outils sont différés derrière `search_tools` (vu en chat réel) ; 6 outils de connecteurs par tour ; familles d'outils par agent. | Choix des jeux d'outils dans le chat, préréglages par usage. |
| Fichiers et extraction de documents (F21) | **En prod** — PDF (scans transcrits), Word, Excel, PowerPoint, OpenDocument, RTF, EPUB, e-mails, zip, code ; dans les projets : lire, chercher, écrire, éditer, diff, annuler, un commit par changement. | Lecteurs .doc, .ppt et SQLite natifs, contrôle de syntaxe après écriture, plus de stratégies d'édition (4 contre 9). |
| Terminal et processus d'arrière-plan (F24) | **Partiel** — Commandes et tâches de fond (6 par tour, 2 à la fois, 600 s) sur Bird Runner sans réseau ; les forfaits payants ont une VM privée avec passerelle pip et npm activable. | Terminal qui persiste d'un tour à l'autre, stdin, résultats conservés ; aujourd'hui aucune tâche ne survit à son tour. |
| Backends d'exécution (F25) | **Autre approche** — Bird gère l'exécution : Runner isolé sans réseau pour tous, VM privée par compte et projet pour Premium (vérifiée en ligne le 15/12), Runner auto-hébergeable. | Le choix du backend par la personne (SSH, Docker, Modal…) n'est pas prévu. |
| Appel d'outils programmatique, execute_code (F26) | **Partiel** — `run_python` et `run_command` sur le Runner, état Python gardé 30 min comme un notebook. | Un pont pour que le code appelle les outils de Bird (recherche, lecture, fichiers) en un seul tour. |
| LSP, vérification, restauration, worktrees (F27) | **Partiel** — Porte de fin toujours active (pas de « terminé » tant que la dernière exécution échoue, le harnais relance la commande), une version git par changement, restauration. | Diagnostics de serveurs de langage après écriture, vérification à la demande, worktrees pour agents parallèles. |

### Web, navigateur et ordinateur

*5 fonctionnalités : 1 En prod, 1 Partiel, 3 Absent.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Desktop multi-machines, exécution sur l'ordinateur (F05) | **Absent** — Aucun outil n'agit sur l'ordinateur ; le mode sécurisé, seul autorisé à le faire, est en préparation. | Bird Desktop (décision du 17/12) : fichiers, programmes et console de l'ordinateur pilotés par le modèle avec un compte Bird, sous accord ; le mode sécurisé en reste la version hors ligne. |
| Computer use et écran dédié (F22) | **Absent** — Bird Browser lit en lecture seule et `check_page` ne clique que dans les pages de Bird. | Pilotage borné d'un site tiers, écran visible par la personne, reprise de la main pour connexion, 2FA ou paiement. |
| Recherche et extraction web (F28) | **En prod** — Brave, SearXNG, Tavily et Wikipédia (plus Kiwix et relais pour Bird local) sous 9 s, `read_page` avec PDF et repli navigateur, sources et profondeur au choix, recherche approfondie citée. | Recherche X/Twitter, choix du moteur (4 contre 11). |
| Automatisation de navigateur (F29) | **Partiel** — Bird Browser prend le relais de `read_page` ; `check_page` rejoue jusqu'à 8 actions dans les pages de Bird ; `look_at_site` analyse un site. | Actions bornées sur des sites tiers (clic, formulaire, extraction sur plusieurs pages), accord avant toute soumission. |
| Coffre d'identifiants du navigateur (F30) | **Absent** — Bird Browser travaille sans compte ni cookie conservé, par choix de lecture seule. | Navigation connectée et remplissage (identifiants, 2FA) : à décider après l'action bornée. |

### Multi-agents et automatisation

*8 fonctionnalités : 3 Partiel, 3 Autre approche, 2 Absent.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Planificateur cron (F31) | **Absent** — Bird dit lui-même ne pas savoir « programmer un rappel » ; le brief se lance à la demande. | Tâches planifiées en langage naturel, livraison, liste, pause et arrêt d'urgence ; le créneau le plus vert (lot 2) est prévu. |
| Blueprints et suggestions d'automatisation (F32) | **Absent** — « Mes demandes » (gabarits à champs rappelés par « / », transformables en agent) ne partent jamais seules. | Modèles d'automatisation remplis par formulaire, suggestions acceptées d'un geste. |
| /loop et /goal (F33) | **Partiel** — Les projets de code se poursuivent seuls par segments jusqu'à ce que la porte de fin, fondée sur l'exécution, accepte ; niveau « Albatros · Endurance ». | Relance périodique (/loop), objectif suivi sur plusieurs tours hors code, juge de fin. |
| Délégation à des sous-agents (F35) | **Autre approche** — Le Mode Agent lance 0 à 3 spécialistes et 2 brouillons en parallèle, un vérificateur en code puis une correction, quand la personne active « Agent ». | Délégation décidée par le modèle, sous-agents isolés à sortie JSON validée, relecteur indépendant. |
| Kanban multi-agents (F36) | **Autre approche** — L'équipe du Mode Agent vit le temps d'un tour autour d'un livrable : couloirs visibles, plan modifiable, « Vérifications faites ». | Tableau durable avec cartes, dépendances, transferts et revues. |
| Mixture of Agents (F37) | **Autre approche** — Même gain visé autrement (spécialistes, 2 versions, vérificateur en code) ; « Comparer les modèles » montre deux réponses côte à côte. | Agrégation de plusieurs modèles en une seule réponse. |
| Agents nommés et salons de groupe (F38) | **Partiel** — Bird AI Studio : agents nommés (consignes, couleur, réflexion, outils, compétences, serveurs MCP, sources), versions, restauration, 8 modèles prêts. | Modèle, mémoire et voix par agent ; salon où plusieurs agents délibèrent sur un livrable. |
| Profils isolés et distributions d'agents (F39) | **Partiel** — Un agent Studio se duplique, s'exporte en .bird-agent.json (jetons exclus), s'importe et se synchronise. | Clés, mémoire et sessions isolées par agent, partage par lien, agents d'équipe. |

### Voix, vision et médias

*6 fonctionnalités : 1 En prod, 2 Partiel, 3 Absent.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Mode vocal, parole-à-parole, mot d'éveil (F48) | **Absent** — Ni mode vocal ni parole-à-parole ; seule existe la lecture à voix haute par une voix de l'appareil. | Voix en direct une fois la dictée et la lecture serveur en place ; le mot d'éveil n'a de sens qu'en local. |
| Synthèse vocale (F49) | **Partiel** — « Lire à voix haute » sous chaque réponse, avec une voix de l'appareil, sans audio envoyé. | Synthèse serveur de qualité (Piper prévu), lecture en flux pendant la génération, fichier audio. |
| Transcription vocale (F50) | **Absent** — Pas de dictée : la reconnaissance du navigateur envoie l'audio à un tiers, elle est écartée exprès. | Dictée côté serveur Bird sans conservation (point 21 de la feuille de route), puis audios joints et réunions. |
| Vision : images et vidéos (F51) | **Partiel** — Images jointes et pages scannées transcrites par un appel dédié, route OCR dans l'API ; le modèle de chat de production ne reçoit pas les pixels. | Vision directe dans la boucle d'agent, analyse vidéo, audio transmis au modèle. |
| Génération et retouche d'images (F52) | **En prod** — `generate_image` crée et retouche (photo jointe ou dernière image), garde les versions, 3, 15 ou 100 images par jour selon l'offre, réutilisables en diapo. | Choix du moteur par la personne. |
| Génération de vidéos (F53) | **Absent** — Aucun outil vidéo ; l'audit du 11/12 déconseille de copier. | Si on y va : fournisseur sous licence claire, crédit et licence sur la fiche, désactivé par défaut. |

### Modèles, coûts et fournisseurs

*8 fonctionnalités : 1 En prod, 5 Partiel, 2 Hors sujet.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Tout modèle, une quarantaine de fournisseurs (F41) | **Partiel** — Modèles Bird plus un catalogue de modèles tiers publié par l'administrateur ; au 15/12, un seul modèle de chat public. | Publier quelques modèles du catalogue avec leurs capacités, en gardant le modèle français par défaut. |
| Connexion à ses abonnements IA (F42) | **Hors sujet** — Bird est le fournisseur et facture ses formules et ses crédits. | Rien à rattraper : l'API compatible OpenAI sert déjà les autres applis (bêta). |
| Modèles locaux gérés (F43) | **Partiel** — Bird local installe et supervise le serveur de modèle, choisit la variante et le contexte selon la machine, ou se branche sur LM Studio, Ollama ou vLLM existants. | Sortir de l'invitation, estimateur de mémoire affiché, catalogue ouvert des variantes Bird. |
| Abonnement Nous Portal et Tool Gateway (F44) | **Partiel** — Forfaits par compte (chat, agent, Studio, Office, connecteurs, sandbox, images), 1 crédit = 1 € HT, relais d'outils pour Bird local. | Paiement en libre-service et vue claire de ce que chaque forfait inclut. |
| Résilience : repli, pools de clés, routage (F45) | **Partiel** — Repli collant vers le modèle par défaut, autre réplique ou relance après Retry-After, recherche en tourniquet avec disjoncteurs. | Chaîne de repli configurable, pools de clés, routage prix ou vitesse, modèles auxiliaires par tâche. |
| Cache de prompts, contrôles coût, vitesse et raisonnement (F46) | **En prod** — Préfixe stable (coupe à hystérésis, sel par conversation), réflexion de Colibri à Albatros, reçu par réponse (jetons, jetons/s, cache, énergie), crédits du jour, jauge de contexte. | Analyse sur 30 jours (/insights), taux de cache affiché. |
| Runtimes alternatifs : Codex app-server, ACP (F47) | **Partiel** — Le moteur peut confier un tour à un CLI d'agent de code dans la VM privée, avec les outils de Bird par MCP, mais ses interrupteurs sont coupés par défaut (administrateurs). | Ouverture aux comptes connectés une fois le banc passé, autres transports (Messages, Responses). |
| Trajectoires par lots et entraînement (F72) | **Hors sujet** — Pas une fonction pour les personnes ; en interne, Bird a sa chaîne de données (enseignant validé par le harnais, convertisseur des traces Hermes, bancs fixes). | Rien côté produit. |

### Écosystème, protocoles et extensions

*9 fonctionnalités : 4 Partiel, 1 Autre approche, 4 Absent.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Intégrations d'applications (F23) | **Partiel** — 80 fiches de connecteurs, dont 23 disponibles (GitHub, data.gouv.fr, Hugging Face, Wolfram, Exa, documentations) ; brief Gmail et Agenda désactivé par défaut. | 57 connecteurs « bientôt » (Notion, Linear, Jira…), OAuth jamais essayé contre de vrais services, rien pour les réunions. |
| A2A, Agent-to-Agent (F40) | **Absent** — Ni Agent Card ni client A2A. | Serveur et client A2A pour déléguer à des agents externes. |
| Client MCP et connexions depuis le chat (F54) | **Partiel** — `connect_mcp` (catalogue, registre officiel, OAuth DCR et PKCE, 6 outils par tour, confirmation des écritures), mais la migration 0019 manque : un compte connecté ne garde pas ses connecteurs. | Appliquer 0019 ; transports stdio et SSE, resources, prompts, sampling, elicitation. |
| Hermes comme serveur MCP (F55) | **Absent** — Le serveur MCP de Bird est interne au moteur et répond 404 en production. | Serveur MCP public : recherche, données publiques, livrables, conversations, avec clés et quotas. |
| Intégration aux éditeurs par ACP (F56) | **Absent** — Aucune extension d'éditeur ; seule l'API compatible OpenAI (bêta) sert aux outils tiers. | Serveur ACP avec diffs, accords et réflexion en flux. |
| Système de plugins (F57) | **Autre approche** — Bird s'étend par le Studio (agents, SKILL.md, serveurs MCP) et les connecteurs, sans code tiers sur le serveur. | Rien de prévu côté code ; Bird local n'en offre pas davantage. |
| Catalogue de plugins et marketplace (F58) | **Partiel** — 80 connecteurs vérifiés et registre MCP officiel ; le modèle propose la connexion, la personne valide d'un clic. | Place de marché de compétences et d'agents, signée et revue. |
| Serveur API compatible OpenAI (F60) | **Partiel** — API v1 : harnais complet par `/api/v1/run` en SSE, `/chat/completions`, documents, Idempotency-Key ; bêta sur invitation, désactivée par défaut. | /v1/responses, Sessions et Jobs, reprise d'un accord par l'API, `tools` acceptés, bibliothèque Python. |
| Hooks d'événements (F61) | **Absent** — Seule une classe interne `Hooks` existe, sans réglage. | Hooks configurables : journaliser, bloquer ou modifier un appel d'outil, injecter du contexte, script en fin de tâche. |

### Sécurité, confiance et administration

*8 fonctionnalités : 3 En prod, 4 Partiel, 1 Autre approche.*

| Fonctionnalité Hermes | Bird aujourd'hui | Ce qui manque pour faire mieux |
|---|---|---|
| Sauvegarde, import et migration (F64) | **En prod** — Export complet du compte en JSON, import des historiques ChatGPT et Claude (lu sur l'appareil), agents et compétences Studio exportables. | Import des mémoires, consignes et serveurs MCP d'autres agents ; sauvegarde planifiée. |
| Approbation des commandes dangereuses (F65) | **Autre approche** — Bird isole au lieu d'analyser : Runner sans réseau, accord sur demande, après un contenu suspect et pour toute installation de paquet, plafond d'actions par tour. | Analyse des commandes et liste de blocage, indispensables quand le mode sécurisé agira sur l'ordinateur. |
| Bac à sable et isolation des identifiants (F67) | **En prod** — Runner sans privilège, limites CPU, mémoire et processus, réseau isolé, un uid par session ; VM privée par compte et projet ; clés de projet scellées, jamais dans la VM ni le prompt. | Racines d'écriture au choix, profils d'isolation. |
| Défenses injection et exfiltration, confidentialité (F68) | **En prod** — Résultats externes balisés et scannés, Unicode invisible retiré, accord avant action risquée, garde SSRF, CSP stricte, secrets masqués, aucune télémétrie, banc de sécurité. | Audit des dépendances (OSV) en CI et à l'ajout de chaque connecteur ou compétence. |
| Gestionnaires de secrets externes (F69) | **Partiel** — Coffre interne : réglages scellés AES-256-GCM, provenance affichée, rotation des clés ; jetons MCP des personnes scellés. | Lecture de Bitwarden, 1Password ou du trousseau système, alias par agent. |
| Proxy d'egress injecteur d'identifiants (F70) | **Partiel** — Garde d'egress serveur, accès Web par projet (coupé, 8 domaines au plus, ou demander), clés ajoutées côté serveur aux lectures des outils Web. | Proxy TLS qui échange des jetons opaques pour le terminal et les scripts de la VM. |
| Administration de flotte et d'entreprise (F71) | **Partiel** — Console du propriétaire (personnes, forfaits, accès, clés API, modèles, coffre), SSO Google et Microsoft. | Organisations et administrateurs clients, politiques verrouillées (connecteurs, modèles, egress), OIDC d'entreprise. |
| Observabilité et traces (F73) | **Partiel** — Compteurs par service et par outil sur 7 et 30 jours (erreurs, p50 et p95, coût), `/api/health/full`, journal API sur 90 jours ; télémétrie coupée par choix. | Traces par session exportables (OTLP) pour l'exploitant, tableau coûts et latences par outil. |

## 2. Là où Bird est déjà devant

Chaque point a été revérifié sur le commit 8b5bb329 de Bird et, côté Hermes, par recherche dans son dépôt (bdec7102).

1. **L'empreinte de chaque réponse, sourcée.** Pour chaque réponse, le panneau Empreinte affiche l'énergie consommée, les émissions selon le réseau électrique (France, Europe, Monde, ou celui que déclare l'opérateur) et l'eau, avec des équivalents ADEME, les licences des sources et les totaux de la conversation. C'est notre message de marque rendu visible ; Hermes n'a rien de tel. *Bird : `birds/web/static/footprint-i18n.js:6-29`. Hermes : aucune fonction d'empreinte dans son code.*
2. **La donnée officielle, en fiches conçues pour elle.** 15 fiches dans le code de production : calendrier et vacances scolaires, séries officielles en graphique (Eurostat, Insee, Banque mondiale), appels d'offres, publications, communes et adresses, eau du robinet, énergie, air, risques, DPE, médicaments, carburants, écoles, fiche Wikipédia. Chacune en clair et sombre, à 360 px et sur bureau, accessible, avec « Données : source · licence » et 2 ou 3 suites ; rien n'y vient du texte du modèle. *Bird : `docs/OPENDATA.md:1-35`. Hermes : aucune de ces sources dans son code.*
3. **Des livrables composés par le harnais, puis contrôlés.** Le modèle écrit le contenu ; le harnais le compose dans des thèmes conçus, en direct dans le canevas et en .docx, .pptx et .xlsx natifs, avec une version par modification ; un contrôle compare les fichiers annoncés à l'historique réel des outils. Chez Hermes, une compétence écrit les fichiers par code et, en mode livrable, la passerelle repère les chemins cités dans le texte de l'agent. *Bird : `docs/CANVAS.md:10-13`, `birds/harness/deliveries.py:1`, essais en ligne du 15/12 (`docs/AUDIT-2026-12-15-0821.md`). Hermes : `apps/docs/content/en/user-guide/features/deliverable-mode.md`.*
4. **Des pages vérifiées avant d'être montrées.** Chaque nouvelle version d'une page ou d'une app passe dans un vrai navigateur : affichage, débordement à 360 et 1 280 px, erreurs JavaScript, refus de la CSP, erreurs aux clics ; les défauts repartent au modèle pour correction, et une carte « Vérifiée » dit ce que le navigateur a mesuré. Observé en ligne le 15/12. Hermes n'a pas de contrôle automatique équivalent. *Bird : `birds/canvas/pagecheck.py:1-20, 44-49`, `docs/AUDIT-2026-12-15-0821.md`. Hermes : aucun contrôle de largeur ni de débordement dans `tools/`, `agent/` ou `browser/`.*
5. **Une mémoire hors d'atteinte de l'injection.** La mémoire de Bird ne lit que les messages de la personne, jamais une page, un fichier ou un résultat d'outil ; elle écarte les données sensibles et les ordres, et chaque repère montre sa provenance. Chez Hermes, l'agent écrit lui-même MEMORY.md et USER.md depuis n'importe quel contexte, derrière un filtre de contenu. *Bird : `birds/harness/memory.py:1-18`. Hermes : `tools/memory_tool.py:1-5, 44`.*
6. **Un contexte résumé sans invention.** Quand les vieux tours sortent du contexte, chaque fait gardé est vérifié dans le code : ses chiffres et l'essentiel de ses mots doivent figurer dans le tour cité. Le résumé d'Hermes repose sur un modèle auxiliaire guidé par des consignes. *Bird : `birds/harness/compaction.py:1-19`. Hermes : `agent/context_compressor.py:42`.*
7. **L'exécution isolée par défaut.** Le code que lance Bird tourne dans Bird Runner (sans réseau, sans privilège, sous limites) ou dans une VM privée ; rien ne s'exécute sur l'ordinateur de la personne. Le terminal d'Hermes tourne par défaut sur la machine hôte. *Bird : `docs/RUNNER.md:20-33`, `deploy/runner/runner.py:170-236`. Hermes : `cli-config.yaml.example:447`, `tools/terminal_tool.py:4`.*
8. **Conçu en France, pensé en français.** Modèle conçu en France, interface en français par défaut avec parité anglaise vérifiée par les tests, sources publiques françaises intégrées. Hermes traduit son interface (`locales/fr.yaml`) ; Bird est pensé en français. *Bird : `birds/web/static/i18n.js:1-2`, `birds/synth/identity_facts.py:23-25`.*

Pas comptés ici : le mode sécurisé, décidé mais encore « en préparation » ; la publication d'une app vers Vercel et Supabase, prête mais dormante et vérifiée seulement contre de faux services (`docs/ROADMAP.md:5-23`). La publication GitHub fonctionne, mais Hermes filtre lui aussi les secrets des fichiers qu'il envoie : pas d'avance nette.

## 3. Plan pour dépasser Hermes

Règle commune à chaque chantier : une entrée de catalogue, des exemples d'entraînement et des cas d'évaluation (le modèle choisit l'outil, le harnais exécute et vérifie, le banc des déclenchements ne régresse pas, chiffres avant et après notés) ; un module visuel conçu pour lui (clair et sombre, 360 px et bureau, accessible, source et licence) ; des tests et une capture regardée ; tout appel sortant côté serveur, par le garde d'egress, CSP intacte ; français d'abord, parité anglaise. L'ordinateur de la personne ne se touche que par Bird Desktop (compte Bird, accord avant toute action à risque, arrêt d'urgence, journal) ou par le mode sécurisé (hors ligne garanti par l'OS). Classement : impact pour les personnes, puis effort (S, M, L).

### 0. Bird Desktop et tâches programmées — priorité n° 1 (décision du 17/12), effort L

Ferme F02, F03, F05, F31 et F32, une partie de F22, F24 et F33 ; reprend le chantier 2 et donne au chantier 9 sa version connectée.

- **À construire** : une application de bureau signée (Windows, macOS, Linux) qui se connecte avec un **compte Bird** (clé d'appareil émise par le compte, révocable depuis la console) et parle à l'API de Bird ; le modèle choisit les actions, l'application les exécute sur l'ordinateur : fichiers (lire, chercher, écrire avec diff et annulation), programmes, console ; accord avant toute action à risque, analyse des commandes et liste de blocage, arrêt d'urgence, journal consultable. Tâches programmées en langage naturel (outil `schedule_task` choisi par le modèle, sortie structurée validée), exécutées par le serveur ou par l'application, livrées dans la conversation avec 2 ou 3 suites, avec l'option « au créneau le plus vert ». Carte « Tâche programmée » (prochaine exécution, historique, pause, arrêt).
- **Pourquoi** : c'est le cœur d'Hermes Desktop (application, cron, action sur la machine, compte Nous Portal). Bird y ajoute ce qu'Hermes n'a pas : accord et journal à chaque action, fiches et livrables vérifiés, et le créneau le plus vert qui fait de « Rapprocher les besoins de l'énergie disponible » une fonction.

### 1. Connecteurs utilisables par tous — impact très fort, effort S puis M

Ferme F54 et F23, prépare F58.

- **À construire** : appliquer la migration 0019, pour que les comptes connectés gardent les connecteurs ajoutés depuis le chat ; puis brancher l'OAuth réel sur Google Drive, Notion et Microsoft 365 et ajouter Slack au catalogue (entrée, exemples, cas d'évaluation de `connect_mcp`) ; carte de connexion avec portée, source et révocation.
- **Pourquoi** : l'outil est en production, mais un compte connecté ne peut pas garder un connecteur et 57 fiches sur 80 restent « bientôt ». Hermes, lui, vit au milieu des applis de travail.

### 2. Tâches programmées, au créneau le plus vert — impact très fort, effort M

Ferme F31 et F32, une partie de F33. *Repris dans le chantier 0 (Bird Desktop) ; l'ordonnanceur serveur sert aussi le chat en ligne.*

- **À construire** : outil `schedule_task` (créer, lister, mettre en pause, arrêter) choisi par le modèle, avec une sortie structurée validée (quoi, quand, où livrer) ; ordonnanceur côté serveur ; exécution sans surveillance limitée aux outils de lecture, tout effet en brouillon ; résultat réaffiché dans la conversation avec 2 ou 3 suites ; option « au créneau le plus vert » branchée sur `energy_now` ; carte « Tâche programmée » (prochaine exécution, historique, pause, arrêt d'urgence) ; modèles tirés de « Mes demandes ».
- **Pourquoi** : cron et blueprints sont au cœur d'Hermes, et Bird répond encore qu'il ne peut pas « programmer un rappel ». Le créneau vert, lot 2 déjà prévu, fait de « Rapprocher les besoins de l'énergie disponible » une fonction ; Hermes n'a rien de comparable.

### 3. La voix, sans tiers — impact très fort, effort M

Ferme F50 et F49, puis F48.

- **À construire** : dictée et lecture côté serveur Bird (faster-whisper et Piper, point 21 de la feuille de route), rien conservé, CSP inchangée ; micro dans la saisie, lecture en flux pendant la génération ; puis transcription des audios joints et compte rendu de réunion en fiche (horodatages, export Word). Mesures : taux d'erreur sur un jeu fixe en français et en anglais, latence.
- **Pourquoi** : Hermes dicte, lit et parle en direct ; sur mobile, la voix est l'entrée naturelle, et le compte rendu de réunion est un usage phare.

### 4. Bird dans les messageries, e-mail d'abord — impact très fort, effort L

Ferme F08, F09 et F34 ; F66 suit.

- **À construire** : passerelle serveur e-mail (on écrit à Bird, il répond avec ses livrables en pièces jointes), puis Telegram et WhatsApp (un fil, une conversation ; boutons natifs pour clarifications et accords), Slack et Teams pour les équipes ; liaison au compte par appairage à usage unique, expéditeurs autorisés, webhooks signés (HMAC), notification de fin de tâche ; activation par la personne, avec un avertissement clair sur la confidentialité de chaque plateforme ; la conversation reste dans Bird, versions comprises.
- **Pourquoi** : c'est l'identité d'Hermes (plus de 20 plateformes). Ce chantier ferme trois absents d'un coup et donne aux tâches programmées un canal de livraison.

### 5. Clarifier dans la boucle d'agent — impact fort, effort S

Ferme F20.

- **À construire** : outil de clarification dans la boucle agent-first du modèle de production : 1 à 4 questions (choix ou texte libre, « Passer, fais au mieux »), schéma validé, jamais deux fois de suite, avec la carte existante. Cas d'évaluation : demande ambiguë, une question ; demande claire, aucune.
- **Pourquoi** : le modèle de production pose aujourd'hui ses questions en texte, quand Hermes en groupe jusqu'à 5 dans un formulaire. Gain direct de qualité sur les demandes vagues, pour un petit effort.

### 6. Bird apprend, sous contrôle — impact fort, effort M

Ferme F13 et F12, nourrit F59.

- **À construire** : après une tâche réussie, le modèle propose une compétence SKILL.md en sortie structurée ; le harnais la valide (schéma, taille, recherche d'injection, aucun secret) ; carte « Bird a appris » (Garder, Modifier, Refuser) ; commande /learn ; curateur qui propose fusions et retraits ; tout visible dans Personnalisation avec provenance et usages ; mémoire écrite tout de suite sur « retiens que… ».
- **Pourquoi** : « l'agent qui grandit avec vous » est la promesse d'Hermes. Bird la tient mieux : rien n'est appris sans accord, rien ne vient d'un contenu non fiable.

### 7. Bird local ouvert à tous — impact fort, effort M

Ferme F62 et F43.

- **À construire** : installeurs signés (Windows natif, macOS), `bird update` avec canaux stable et bêta et vérification de signature, estimation de la mémoire et choix de la variante dans l'assistant d'installation ; toutes les fonctions en ligne grâce aux relais de Bird.
- **Pourquoi** : Hermes s'installe partout librement. La liberté d'installer nos modèles là où l'énergie est disponible est notre message de marque, et Bird local reste sur invitation depuis le 07/12.

### 8. Un navigateur qui agit, sous accord — impact fort, effort L

Ferme F29, une partie de F22, puis F30.

- **À construire** : faire passer Bird Browser de la lecture à l'action sur des sites tiers : outil d'actions (cliquer, remplir, extraire sur plusieurs pages) choisi par le modèle, chaque étape bornée ; écran en direct dans une carte ; reprise de la main pour une connexion, une 2FA ou un paiement ; accord avant toute soumission ; aucun identifiant conservé ; trafic par le proxy du navigateur et le garde d'egress. Banc de sécurité : injection depuis la page, exfiltration.
- **Pourquoi** : Hermes pilote navigateurs et bureaux ; démarches, réservations et collectes sur plusieurs pages demandent d'agir, pas seulement de lire.

### 9. Le mode sécurisé : l'ordinateur, sans fuite — impact fort, effort L

Donne à F05, F21, F24 et F65 leur version hors ligne, à côté de Bird Desktop (chantier 0).

- **À construire** : livrer `docs/SECURE_MODE.md` : page en localhost, isolée, hors ligne garanti par l'OS ; fichiers de l'ordinateur (lire, chercher, écrire avec diff) et commandes, accord à chaque appel, analyse des commandes et liste de blocage ; conversations qui ne sortent jamais. Tests : preuve d'isolement réseau, banc de sécurité.
- **Pourquoi** : Hermes agit sur l'ordinateur en faisant confiance à l'opérateur ; Bird répond par une confidentialité garantie par le système, qu'Hermes ne peut pas offrir aux métiers réglementés.

### 10. Le code qui appelle les outils — impact moyen, effort M

Ferme F26.

- **À construire** : pont limité du Runner vers les outils de lecture de Bird (recherche, lecture de page, données publiques, fichiers joints) ; budget d'appels par exécution, garde d'egress côté serveur, secrets masqués ; le Runner reste sans réseau ; chaque appel visible dans l'activité.
- **Pourquoi** : `execute_code` d'Hermes enchaîne plusieurs outils en un tour ; chez Bird, chaque étape coûte un tour de modèle. Moins de tours, c'est plus rapide et plus sobre.

### 11. Bird chez les développeurs — impact moyen, effort M

Ferme F55, F56 et F01.

- **À construire** : serveur MCP public (recherche, données publiques, livrables Office, conversations en lecture) avec clés `bird_sk` et quotas ; puis ACP pour VS Code, Zed et JetBrains ; `bird-agent` en libre-service avec réponses en flux, commandes slash et sortie JSON.
- **Pourquoi** : Hermes se branche dans Claude Desktop, Cursor et les éditeurs ; nos fiches et nos livrables y seraient disponibles, là où travaillent les développeurs.

**Ensuite** : espaces d'équipe avec politiques verrouillées (F71), d'autres langues que le français et l'anglais (F06), traces exportables pour l'exploitant (F73), hooks configurables (F61), serveur et client A2A (F40) une fois le serveur MCP public en place. La vidéo reste écartée, comme le recommande l'audit du 11/12.

## 4. Sources

Le détail des 74 fonctionnalités (description d'Hermes, ce que Bird a, ce qui manque) est dans `docs/COMPARATIF-HERMES-AGENT-2026-12-17-DETAIL.md`.

- **Hermes Agent** (Nous Research, licence MIT) : dépôt `NousResearch/hermes-agent`, commit `bdec7102` du 17/12/2026, lu sans exécuter son code ; site https://hermesagent.com/. Fichiers cités : `apps/docs/content/en/user-guide/features/deliverable-mode.md`, `tools/memory_tool.py`, `agent/context_compressor.py`, `tools/terminal_tool.py`, `cli-config.yaml.example`, `locales/fr.yaml`.
- **Bird** : réf. de production `origin/release/academie-film-20261213`, commit `8b5bb329` du 17/12/2026 ; la réf. a avancé depuis à `d3a53c70` (4 commits, sans effet sur ces statuts). Documents lus sur ce commit : `CLAUDE.md`, `docs/ROADMAP.md`, `docs/HARNESS.md` (§ 7 : la compatibilité avec Hermes Agent est « à tester, pas à promettre »), `docs/SECURE_MODE.md`, `docs/OPENDATA.md`, `docs/CANVAS.md`, `docs/MIGRATIONS_PENDING.md`, essais en ligne du 15/12 (`docs/AUDIT-2026-12-15-*.md`).
- **Méthode** : 74 fonctionnalités relevées dans le dépôt et la documentation d'Hermes ; chacune cherchée dans le code de production de Bird, puis contre-vérifiée. Le statut retenu est celui de la vérification : deux statuts ont changé (F13 : Partiel → Absent ; F20 : En prod → Partiel) et quatre constats ont été corrigés (F24, F48, F51, F63).
