SYNTHÈSE POUR LE PROPRIÉTAIRE : interagir avec des agents IA au niveau de Canva (documents, présentations, réflexion de Bird et tout ce qui l'entoure)
Date : 04/12/2026. Bases : les 5 rapports vérifiés (design-tools, doc-canvases, tableurs, agent-loop, agent-ux) et une relecture du dépôt Bird (docs/CANVAS.md, docs/UX.md, docs/SPREADSHEET.md, docs/HARNESS.md, docs/DESIGN_TOOLS.md, canvas-history.js, canvas.js, turns.js, i18n.js « Ce que Bird a fait », reflexion*).
Étiquettes de source : [V] vérifié sur la source primaire, en page complète ou en extrait officiel ; [E] extrait de recherche seulement ; [NV] non vérifié, à ne pas citer comme un fait.

Constat d'ensemble. Bird a déjà les bonnes fondations, et certaines sont en avance sur le marché : le modèle écrit et le harnais compose ; il y a des repères de blocs [b1], [b2]… ; EditIntent valide les sorties par schéma ; le classeur a sa « vérité moteur » ; figures.py garantit « zéro chiffre inventé » ; il y a un plan de tâche et des versions. Ce qui manque pour atteindre le niveau Canva, Gamma ou Copilot tient en trois points.
(1) Bird a encore deux dialectes d'édition, le PATCH texte (@replace, @after…) et EditIntent en JSON. Il lui faut un seul langage d'opérations typées et atomiques.
(2) L'étape « constater » ne regarde que le texte (chiffres, notation). Il n'y a pas encore d'inspection de la mise en page rendue : débordement, chevauchement, marges, tailles minimales.
(3) On voit la version, mais pas ce qui a changé. Il manque un diff au bon grain, Accepter / Refuser, et la protection des retouches manuelles.

======================================================================
1) LES 15 MEILLEURES PRATIQUES À ADOPTER
======================================================================
Format de chaque fiche : ce que font les meilleurs · source · Bird aujourd'hui · à faire · effort (S/M/L) · valeur.

P1. Un seul langage d'opérations typées, ancré sur des identifiants
- Les meilleurs : PPTAgent génère des actions d'édition exécutables, une ligne par action (exemple : replace_span). Chez tldraw, chaque capacité est une action typée (AgentActionUtil). Gemini dans Sheets expose ses paramètres : on corrige le paramètre, pas la phrase. La réécriture par find/replace casse dès qu'une espace diffère (SWE-Edit, sur du code).
- Sources : PPTAgent, EMNLP 2025 [V] ; README tldraw templates/agent [V] ; Workspace Updates 05/2025 [V] ; SWE-Edit arXiv 2604.26102 [V, code seulement].
- Bird aujourd'hui : patch.parse_patch accepte @replace/@after/@delete/@theme, avec de l'indulgence. EditIntent couvre restyle, relayout, component, add, delete, move et rename, avec des ids réels en énumération. direct_ops agit sans modèle. Une réécriture entière sert pour « plus court » et les traductions.
- À faire : fusionner tout cela dans un langage unique, une liste d'opérations JSON validée par un schéma construit sur le document, comme le planner du classeur. Exemples : replace_text(block, span), set_layout, set_image(source=search|upload|none), set_style(token), insert_after, move, delete, comment, apply_comment. Le PATCH texte ne devient plus qu'un format de repli lu par le réparateur.
- Effort L · valeur très haute : c'est le socle de tout le reste.

P2. Transaction atomique : une demande = une version = une annulation
- Les meilleurs : Gamma applique chaque requête de l'Agent comme une seule édition, annulable d'un Cmd+Z. Les éditions de deck entier par Gemini (30/10/2026) se comportent comme des éditions manuelles, réversibles par l'annulation et l'historique.
- Sources : aide Gamma [V] ; Workspace Updates 2026-10-30 [V].
- Bird aujourd'hui : c'est déjà le cas pour les demandes composées (3 étapes au plus = une version). canvas-history.js ne remplace ni n'évince jamais les versions de Bird, et regroupe les gestes manuels. Limite : l'historique vit dans le localStorage du navigateur, 24 versions au plus.
- À faire : formaliser la règle « une liste d'opérations = une transaction » ; tout échoue ou tout passe, après validation. Chaque version reçoit un auteur (Bird ou la personne) et un résumé d'une ligne écrit par le harnais à partir des opérations appliquées.
- Effort S · valeur haute.

P3. Portée imposée par le harnais, avec une métrique « changements hors portée = 0 »
- Les meilleurs : la sélection définit la portée (Canvas, Claude, Gemini). Gemini choisit lui-même les diapositives à modifier, puis s'y tient. Avertissement de la recherche : même avec la consigne de ne corriger que la grammaire, les LLM altèrent le sens.
- Sources : arXiv 2603.18161 [V, extrait] ; Workspace Updates 2026-10-30 [V].
- Bird aujourd'hui : « Demander à Bird » sur un bloc ne donne que ce bloc au modèle, ce qui est bien. Mais une modification sans bloc visé (ton, plus court, traduction) réécrit tout.
- À faire : chaque transaction déclare sa portée (ids). Le harnais refuse ou retire toute opération hors portée et compte ces refus. Le banc mesure le taux de changements non demandés, y compris dans les blocs « gardés tels quels » d'une réécriture.
- Effort M · valeur haute : confiance et appropriation.

P4. Un emplacement de gabarit plutôt qu'une mise en page inventée
- Les meilleurs : Copilot dans PowerPoint s'appuie d'abord sur les diapositives exemples du modèle, puis sur ses mises en page, avec 40 mises en page au plus. En mode « strict brand adherence », il n'ajoute ni ne retire d'espaces réservés et n'invente pas de mise en page. PPTAgent choisit une diapositive de référence avant d'éditer. Canva AI traite ses modèles comme des garde-fous.
- Sources : support.microsoft.com, Brand Kit [V] ; PPTAgent [V] ; aide Canva sur les verrous [V].
- Bird aujourd'hui : 21 mises en page, 4 thèmes, layouts.fits / pick, composants en registre ; le modèle ne dessine jamais. C'est déjà la bonne voie.
- À faire : chaque mise en page déclare ses emplacements typés et leurs capacités (titre ≤ N caractères, 3 à 6 puces, une image 16:9…). Le modèle remplit des emplacements, et fits() devient une validation de capacité qui renvoie un défaut typé au lieu d'un booléen.
- Effort M · valeur haute.

P5. Boucle produire → constater → corriger avec un critique externe et déterministe
- Les meilleurs : le skill pptx d'Anthropic rend le deck en images, cherche les textes de remplissage (xxx, lorem, TODO), lance validate.py, puis vérifie dans l'ordre débordement, chevauchements, espacements, marges et titres incohérents. Il refait le rendu après chaque correction. Le skill xlsx relance recalc.py jusqu'à zéro erreur. Excel Agent Mode : « plan, reason, iterate, validate ». Un retour visuel aide la plupart des modèles, mais pas tous (MatPlotAgent : CodeLlama-34B recule).
- Sources : SKILL.md pptx, docx et xlsx [V] ; billet Excel du 29/09/2025 [V, extrait] ; MatPlotAgent README [V].
- Bird aujourd'hui : la vérification de progressive.py porte sur le texte (chiffres absents, notation, doublons). coderepair.tidy_html répare le HTML. Le cadre de code affiche les erreurs de console avec « Corriger avec Bird ». Le classeur a un audit et un portail de formule, ce qui est déjà au niveau.
- À faire : ajouter un inspecteur de mise en page sur le rendu réel (géométrie des boîtes dans le cadre, ou rendu côté serveur des exports). Il produit une liste typée de défauts : overflow, overlap, below_min_font, margin, contrast, placeholder, uncredited_image, unsourced_figure, empty_slot. Le modèle ne voit que cette liste et répond par des opérations P1. Plafond : 2 tours, et on garde la meilleure version. Quand c'est possible, la correction est faite par le code sans le modèle (réduire, couper, changer de mise en page).
- Effort L · valeur très haute : c'est ce qui fait la différence de qualité visible.

P6. Plan approuvable seulement pour les travaux longs
- Les meilleurs : Gemini dans Slides montre un plan (vue d'ensemble, sources, plan par diapositive) qu'on modifie (« Add step », « Delete », « Update plan ») avant de construire. Gemini dans Sheets demande de relire le plan et l'ébauche. Anthropic recommande des points de contrôle humains. Piège connu : faire approuver une tâche triviale ajoute de la friction.
- Sources : aide Google 17111393 et billet du 30/06/2026 [V] ; aide 16959434 [V, extrait] ; Anthropic « Building effective agents » [V].
- Bird aujourd'hui : progressive.py produit un plan validé par schéma, puis enchaîne collecte et rédaction. Le plan apparaît en ligne de progression (« Plan : 7 diapositives »), sans étape d'approbation d'après docs/CANVAS.md §11. Le plan de tâche (plan.js) est une liste de contrôle, pas un contrat.
- À faire : une carte de plan modifiable (titres de diapositives, visuel prévu, sources) avec « Lancer » et « Modifier », seulement au-dessus d'un seuil (deck ≥ 6 diapositives, document long, Mode Agent). En dessous, le plan est indicatif, replié, et démarre tout seul. Le plan est un objet typé ; ses modifications sont des opérations.
- Effort M · valeur haute pour les decks.

P7. Diff au bon grain, avec Accepter / Refuser
- Les meilleurs : Copilot dans Word (avril 2026) active le suivi des modifications au mot près, visibles par défaut. Gemini rédige des suggestions à approuver. Les agents Notion suggèrent des éditions qu'on approuve une à une (28/08/2026). Leçon de Cursor : retirer la relecture change par change a fâché les utilisateurs.
- Sources : techcommunity, 08/04/2026 [V] ; Workspace Updates du 28/07/2026 [V] ; notes de version Notion du 28/08/2026 [V] ; cursor.com/docs/inline-edit [V].
- Bird aujourd'hui : pour le code, une ligne cv-changes (diffFiles). Pour les decks et documents, on passe d'une version à l'autre « sans diff » (CANVAS.md §3). Le classeur affiche un diff des cellules avant → après, ce qui est bien.
- À faire : pour les documents, un diff au mot dans les blocs touchés. Pour les decks, une pastille « modifié » sur chaque diapositive touchée et une vue avant / après. Accepter / Refuser par bloc, « Tout accepter ». Pour les documents, un mode suggestion en option (la proposition n'est pas encore appliquée).
- Effort M · valeur haute.

P8. Les retouches de la personne sont protégées (verrous)
- Les meilleurs : Canva AI respecte tous les niveaux de verrou à la génération. « Lock position only » fige le format et laisse le texte libre. Il faut verrouiller élément par élément, jamais tout le design. Attention : quand Canva AI édite un design existant, il traite aujourd'hui tous les verrous de la même façon (amélioration annoncée).
- Source : aide Canva sur les verrous des modèles de marque [V].
- Bird aujourd'hui : rien n'empêche une réécriture globale d'écraser un titre que la personne a tapé à la main.
- À faire : chaque bloc ou champ édité à la main est marqué human_edited. Les opérations du modèle sur un tel bloc demandent une portée explicite (la personne l'a sélectionné). Sinon, il est verrouillé en contenu ; seul le style reste libre. On ajoute aussi un verrou explicite par bloc, sur demande.
- Effort S-M · valeur haute : appropriation.

P9. Commentaires ancrés et « Appliquer »
- Les meilleurs : Word 2026 ajoute, lit et traite les fils de commentaires ancrés. Gemini transforme les commentaires en suggestions. Dans l'étude AnchoredAI, les commentaires ancrés donnent des révisions plus ciblées et plus de contrôle que le chat, au prix d'un effort cognitif un peu plus grand.
- Sources : techcommunity, 04/2026 [V] ; Workspace Updates 07/2026 [V] ; arXiv 2509.16128 [V].
- Bird aujourd'hui : aucun commentaire dans le canevas ; « Critiquer » n'existe pas.
- À faire : l'inspecteur (P5) et un bouton « Critiquer » produisent des commentaires ancrés à un bloc, chacun avec « Appliquer », qui exécute l'opération typée déjà préparée. Un commentaire dont l'ancre change est réancré, ou marqué orphelin.
- Effort M · valeur moyenne à haute.

P10. Raccourcis sémantiques = opérations paramétrées, réutilisées comme suites proposées
- Les meilleurs : réglages de longueur et de niveau de lecture, Final polish, Refine (Rephrase, Shorten, Elaborate, More formal…, Replace ou Insert). Le paramètre textOptions.amount de Gamma (brief, medium, detailed, extensive) est typé.
- Sources : aide Canvas [E] ; aide Gemini Docs [E] ; developers.gamma.app [V].
- Bird aujourd'hui : « Refaire autrement » (Plus court ou Plus détaillé avec une cible de mots mesurée, recherche, niveau de réflexion) existe pour les réponses du chat. Les suites proposées sont écrites par Bird.
- À faire : les mêmes raccourcis sur un bloc ou une sélection du canevas, comme opérations paramétrées (rewrite(block, length=-30%, tone=formel)), avec « Insérer en dessous » (non destructif) en plus de « Remplacer ». Les 2 ou 3 suites après chaque tour viennent de l'état du livrable et des défauts constatés (« 2 images manquantes », « diapo 4 trop dense »).
- Effort S-M · valeur haute : la continuité des échanges exigée par CLAUDE.md.

P11. Montrer des preuves, pas des pensées
- Les meilleurs : Anthropic dit ne pas savoir avec certitude si la réflexion affichée reflète le vrai processus, et signale qu'elle peut aider des acteurs malveillants à préparer un jailbreak. Le Claude 4 fourni par l'API renvoie un résumé de la réflexion. Apple veut une progression précise (« Finding substitutions… ») plutôt que « Processing… ».
- Sources : Anthropic, « Visible extended thinking » [V] ; Apple HIG Generative AI [V] ; doc API [E].
- Bird aujourd'hui : en tête de réponse, la phrase « Bird a pris son vol en Faucon », un résumé de 3-4 phrases tirées de la réflexion, les vérifications (« 2 calculs refaits : tous justes »), et la réflexion complète repliée. Il y a aussi « Ce que Bird a fait » (chronologie des étapes, contenu suspect, accord attendu), plan.js et figures.py (soulignement par statut).
- À faire : mettre en avant ce que le harnais a vérifié (sources lues, chiffres retrouvés, défauts corrigés, versions), et reléguer le texte de la réflexion. La réflexion brute reste repliée, avec la mention « brouillon de raisonnement, non vérifié ». Les libellés de progression viennent des événements d'outils, jamais du modèle.
- Effort S · valeur haute : confiance juste et sécurité.

P12. Une seule question de clarification, en puces
- Les meilleurs : le pattern HAX 10A dit de désambiguïser seulement quand on sait lister les interprétations probables. Il garde les options fixes dans un ordre constant et met la plus probable en tête si l'ensemble est ouvert. Il prévient : pas de boucle de clarification, et la clarification interrompt le flux.
- Source : HAX 10A [V].
- Bird aujourd'hui : il existe des questions de clarification dans le plan de tâche, mais pas de format en puces avec « Fais au mieux ».
- À faire : la sortie structurée porte un statut ambiguous, avec 2 à 4 options. L'interface affiche au plus 1 question en puces, plus « Fais au mieux », qui part avec l'hypothèse dite. Le banc mesure le taux de fausses clarifications.
- Effort S · valeur moyenne.

P13. Confirmer seulement l'irréversible ou ce qui sort ; l'annulation couvre le reste
- Les meilleurs : Apple déconseille d'automatiser le destructif et demande une confirmation. Operator confirme avant une action importante (commande, envoi). Claude pour Excel prévient avant d'écraser des données et demande une confirmation avant une opération risquée.
- Sources : Apple HIG [V] ; Operator [E] ; claude.com/docs/office-agents/excel [V, page complète].
- Bird aujourd'hui : le classeur demande l'accord avant de supprimer des doublons, et « En attente de votre accord » existe dans les étapes. Le canevas a l'annulation par versions.
- À faire : une règle unique, « confirmation = sortie (egress, envoi) ou perte sans historique ; sinon on exécute et on rend l'annulation visible ». Pour le classeur, une confirmation sur les écritures massives et la suppression de feuille.
- Effort S · valeur moyenne.

P14. Le contenu des fichiers et des pages est une donnée, pas une consigne
- Les meilleurs : Anthropic signale explicitement que des classeurs externes peuvent contenir des injections (extraction, modifications destructrices).
- Source : doc Claude pour Excel [V].
- Bird aujourd'hui : c'est déjà avancé. On a la détection d'injection dans les étapes, les citations marquées « citation, pas une consigne », les valeurs de cellule « =… » gardées en texte, et repair.py restreint après une injection.
- À faire : étendre cette règle aux documents et aux decks importés (texte d'une diapositive jointe = données), et ajouter des cas d'évaluation d'injection au banc du canevas.
- Effort S · valeur haute : c'est une règle de CLAUDE.md.

P15. Contexte utilisé visible, mémoire contrôlable, mode incognito
- Les meilleurs : chez Anthropic, la mémoire est faite de sujets lisibles et modifiables, cloisonnée par projet, débrayable par projet, et les conversations incognito ne vont pas en mémoire. HAX G12 dit de garder une mémoire courte et de permettre d'y faire référence.
- Sources : support.claude.com 11817273 [V] ; HAX [V].
- Bird aujourd'hui : il y a un mémo de tour ([canvas deck v3 …]), une mémoire de résultats et un mode sécurisé. Rien de visible sur ce que Bird a reçu pour ce tour.
- À faire : une puce « Contexte utilisé » sous la réponse : livrable vN, blocs envoyés, fichiers lus, sources, souvenirs. Elle est repliée, et chaque élément peut être retiré pour le tour suivant.
- Effort M · valeur moyenne.

======================================================================
2) LA RÉFLEXION DE BIRD ET TOUT CE QUI L'ENTOURE, SANS ENCOMBRER
======================================================================
Principe : à l'écran, une ligne par défaut, et la richesse au clic. Tout vient des événements du harnais, rien du texte du modèle. Cinq couches, toujours dans le même ordre :
1. Plan : ce que Bird va faire.
2. Étapes : ce qu'il fait.
3. Constat : ce qu'il a vérifié et corrigé.
4. Doutes : ce qu'il ne sait pas.
5. Contexte : ce qu'il a reçu.

Écran A : demande courte (« corrige la diapo 3 »), Colibri ou Hirondelle
- Pendant le tour : une seule ligne d'état animée, « Réécriture de la diapositive 3… ». Le canevas montre la diapositive 3 avec un liseré « en cours ».
- Après : dans le chat, une ligne « Diapo 3 modifiée · v5 · Voir les changements · Annuler », puis 2 puces de suite. Aucun plan et aucune carte de réflexion. Le détail « Ce que Bird a fait » reste replié sous la ligne.

Écran B : nouveau deck (« présentation de 8 diapositives sur la mobilité douce »), Faucon
- Avant de construire, une carte « Plan proposé » : public et message en une ligne, puis 8 lignes « titre · visuel prévu (photo, graphique Eurostat, frise) · faits à chercher ». Chaque ligne est modifiable sur place. Boutons « Lancer » (primaire) et « Modifier le plan » ; « Lancer sans moi la prochaine fois » se mémorise. Au clavier, Entrée lance.
- Pendant la construction : la carte se replie en une liste de 4 étapes cochées par le harnais (Plan · Collecte : 6 images, 1 série · Rédaction 4/8 · Vérification). Les diapositives arrivent une à une dans le canevas.
- Après : une carte « Constat » repliée, au résumé d'une ligne, par exemple « 3 points corrigés avant livraison · 1 point à voir ». Dépliée, elle montre :
  - ✓ « Diapo 5 : texte trop long, passé en deux colonnes » (corrigé par Bird) ;
  - ✓ « 2 chiffres retirés : absents des sources » ;
  - ⚠ « Diapo 7 : aucune image libre trouvée · Chercher · Importer » (avec un commentaire ancré sur la diapo 7 dans le canevas).
  Chaque ligne pointe vers son bloc.

Écran C : doutes
- Pas de pourcentage. La phrase est à la première personne, liée à une affirmation précise, et ne s'affiche que si le harnais a un signal réel : chiffre non retrouvé, source unique, page illisible. Exemple : « Je n'ai pas retrouvé ce chiffre dans les sources lues », sous forme de soulignement en tirets ambre, déjà fait par figures.py.
- Au plus une question de clarification en puces (P12), jamais en plein milieu d'un livrable déjà lancé.

Écran D : la réflexion
- Bandeau « Faucon · Précis · choisi par Bird ». En dessous, d'abord les vérifications (« 4 calculs refaits : tous justes »), puis « Voir le brouillon de raisonnement » replié, sous la mention « brouillon, non vérifié ». Le résumé de 3-4 phrases n'est montré que s'il ne contredit aucune vérification ; sinon, seules les vérifications apparaissent.

Écran E : contexte utilisé
- Une puce discrète sous la réponse : « Contexte : présentation v4, diapos 2-3, 2 sources, 1 fichier ». Au clic, un pop-over liste ces éléments ; chacun a une icône pour le retirer du tour suivant. En mode sécurisé, la puce dit « Hors ligne · rien n'est sorti ».

Règles d'encombrement
- Au plus une carte d'accompagnement ouverte par tour.
- Tout est replié une fois le travail terminé, sauf ⚠.
- Aucune carte imbriquée dans une carte (règle du design system).
- Libellés en casse de phrase, 12-14 px, `--muted`. L'accent est réservé à l'action principale.
- aria-live pour chaque étape cochée et pour chaque nouvelle version.
- Testé à 360 px : le plan devient une feuille du bas, le Constat une ligne.

======================================================================
3) CE QU'IL NE FAUT PAS COPIER (PIÈGES)
======================================================================
1. Supprimer la relecture change par change au profit d'un agent qui applique tout (Cursor : retrait de Cmd+K, contesté par les utilisateurs).
2. Réécrire tout le document pour une seule phrase, ou laisser « corrige la grammaire » changer le sens (arXiv 2603.18161).
3. Faire approuver un plan pour une tâche triviale. Le seuil doit dépendre du coût ou de la longueur.
4. Afficher la chaîne de pensée brute comme une explication. Rien ne garantit qu'elle soit fidèle, elle aide les attaques, et son ton est « détaché ».
5. Afficher des pourcentages de confiance, ou multiplier les précautions. Elles peuvent se retourner contre l'objectif (MSR-TR-2025-4) ; il faut les tester. Ne pas supposer non plus que « des sources rassurent toujours » [NV].
6. Mesurer le déclenchement avec un seul chiffre. Le 83 % d'OpenAI Canvas favorisait volontairement les déclenchements et ne dit rien du sur-déclenchement.
7. Croire les bancs des éditeurs (57 % Microsoft, 70 % Google) : ils sont auto-déclarés et ne couvrent ni la mise en forme ni les graphiques. Pour Bird, ce sont des repères, pas des cibles.
8. Copier une architecture testée sur un modèle de pointe : 98 outils (ACE), un pipeline HTML en un tour. Rien ne montre que cela marche avec un 4B. Il vaut mieux peu d'opérations, avec des énumérations construites sur le document.
9. Copier le comportement noImages de Gamma (contesté) ou le verrou unique de Canva en édition. Il faut tester le vrai comportement de set_image(source=none) et distinguer les verrous de contenu, de position et de style.
10. Verrouiller tout le design. On verrouille élément par élément.
11. Faire des fonctions IA dans la cellule ou dans le texte (=COPILOT() retiré le 14/09/2026, et resté en aperçu jusque-là). Le volet et les cartes l'ont remporté.
12. Retirer une fonction de canevas appréciée sans la remplacer (ChatGPT Canvas, retiré des modèles GPT-5.5 et suivants : colère sur le forum).
13. Boucler sur les clarifications ou les corrections. Un plafond de 2 tours, puis on livre la meilleure version et on dit ce qui reste.
14. Mesurer la réussite tour par tour seulement. Dans PPTC, GPT-4 réussit 75 % des tours, mais environ 23 % (ou moins) des sessions entières.
15. Demander une confirmation partout (fatigue). On confirme seulement ce qui sort et ce qui est irréversible.
16. Affirmations non vérifiées à ne pas reprendre dans la communication : « 30 % / 16 % » de Canvas, les chiffres de Beautiful.ai, Magic Switch et Pitch, « logos gardés par défaut » chez Canva, l'étude « 77 % / 40 % » (retirée).

======================================================================
4) À INTÉGRER AU PLAN « LANGAGE D'OPÉRATIONS + BOUCLE PRODUIRE → CONSTATER → CORRIGER + DESIGN SYSTEM »
======================================================================
a) Langage d'opérations
- Une liste JSON d'opérations, validée par un schéma généré pour chaque document : ids réels de blocs et d'emplacements en énumération, mises en page compatibles seulement (fits), jetons de style seulement. Même modèle que workbook/planner.py, qui marche déjà.
- Une étape de réparation avant l'application, à la manière du sanitizeAction de tldraw :
  - id inconnu → id le plus proche, ou abandon ;
  - nombre mal formé → corrigé ;
  - opération hors portée → retirée et comptée.
  Une erreur non réparable renvoie un message précis et actionnable au modèle (ActionFailedError), une seule fois.
- Le PATCH texte actuel et EditIntent deviennent des formats d'entrée normalisés vers ce langage. Aucune régression : les mêmes cas du banc doivent passer.
- Le contexte donné au modèle suit les trois modes de CARE (ACE) : squelette texte du deck, blocs détaillés dans la portée, résumé des jetons de style. Cela compte beaucoup pour un 4B.

b) Boucle
- produire, puis inspecter (linters déterministes sur le rendu et le contenu), puis la liste de défauts typés.
- Ensuite, corriger : d'abord par le code, puis par le modèle avec des opérations P1.
- Inspecter à nouveau. Au plus 2 tours. On garde la meilleure version (score = défauts pondérés).
- Les défauts restants deviennent des commentaires ancrés et des suites proposées.

c) Design system de documents
- Des règles chiffrées et vérifiables, inspirées du skill pptx et à ajuster sur les thèmes de Bird :
  - titre 36-44 pt, corps ≥ 14 pt, légendes ≥ 10 pt ;
  - marges ≥ 0,5 po ;
  - écarts fixes, une valeur par thème : le skill est incohérent entre 0,3 et 0,5, on choisit ;
  - un visuel par diapositive, ou un « emplacement conçu » ;
  - pas de corps de texte centré, pas de soulignement décoratif sous les titres.
- Chaque mise en page déclare des emplacements avec leur capacité. Les thèmes sont des jetons (existe déjà dans canvas-tokens / tokens.py).
- L'aperçu doit égaler le fichier, et un test le vérifie (déjà commencé : canvas_inline.json).

d) Mesures (règle CLAUDE.md : avant / après sur un jeu fixe)
- Réussite par session (multi-tours), pas seulement par tour.
- Défauts à la livraison par deck.
- Changements hors portée (cible 0).
- Écrasement de retouches humaines (cible 0).
- Taux d'annulation et de « Refuser ».
- Taux de fausses clarifications.
- Déclenchements corrects et non-déclenchements corrects, comptés séparément.
- Tours de correction et générations par livrable, latence.
- Clics sur les suites proposées.
- Banc de déclenchement inchangé ou meilleur.
- Jeu réservé de type SlidesBench / SpreadsheetBench 2 pour les flux multi-feuilles.

e) Entraînement : chaque opération entre au catalogue avec des exemples d'entraînement et des cas d'évaluation (règle « un nouveau module = une entrée de catalogue + des exemples + des évaluations »).

======================================================================
REQUIREMENTS FOR THE ENGINEERING PLAN (EN)
======================================================================
R1. Single typed operation language for doc, deck, site and sheet edits: JSON op list, schema generated per document. Block and slot ids, layouts and style tokens are enums from the live document. The legacy PATCH DSL and EditIntent are normalized into it, with no bench regression.
R2. Atomic transactions: one op list = one version = one undo. All-or-nothing after validation. The version records author (bird/human), ops, scope and a harness-written one-line summary.
R3. Harness-enforced scope: every transaction declares target ids. Out-of-scope ops are dropped and counted. Metric: out_of_scope_changes = 0 on the eval set.
R4. Pre-apply sanitize/repair step (nearest valid id, numeric coercion, drop invalid). On an unrecoverable error, one specific, actionable error is fed back to the model; max 1 retry.
R5. Layout slots with declared capacity (max chars, item counts, image ratio). layouts.fits returns typed defects, not booleans. The model fills slots and never positions.
R6. Inspector producing typed defects from the rendered output and the content: overflow, overlap, below_min_font, margin, contrast, placeholder_text, empty_slot, uncredited_image, unsourced_figure, broken_link and console_error (code). Deterministic, no model call.
R7. Fix loop: code-side fixes first, then model fixes via R1 ops, re-inspect, cap 2 rounds, keep the best-scoring version. Remaining defects surface as anchored comments plus suggestion chips.
R8. Document design system as numeric, testable rules per theme: font minimums (title 36-44, body ≥ 14, caption ≥ 10 pt), margins ≥ 0.5 in, one fixed gap value, one visual or designed placeholder per slide, no centered body text. Preview = export parity test.
R9. Context serialization modes for the model (CARE-style): deck skeleton, focused blocks in full detail, style-token summary. Measure tokens per turn before/after.
R10. Editable plan card for expensive builds only (threshold: ≥ 6 slides, long doc, Agent mode): Lancer / Modifier, plan edits as ops. Below threshold the plan is advisory, collapsed and auto-run. Option to skip next time.
R11. Visible change set: word-level diff for documents, per-slide changed badge plus before/after for decks, per-block Accept/Reject, Accept all, optional suggestion mode where proposals are not yet applied.
R12. Human-edit protection: blocks edited by hand are content-locked against model ops unless explicitly in scope. Optional explicit lock per block, with content, position and style distinguished.
R13. Anchored comments with Apply (executes a prepared op). Re-anchor on change, otherwise mark orphaned. A « Critiquer » action runs the inspector on demand.
R14. Semantic shortcuts as parameterized ops on a block or selection (length, tone, level, polish, translate) with Replace and Insert-below. Reuse the same ops as continuity chips derived from artifact state and defects.
R15. « What Bird did » surround, ordered plan → steps → findings → doubts → context. All labels come from harness events. Collapsed when done except warnings. At most one open companion card per turn. No nested cards. aria-live on steps and versions. Checked at 360 px and desktop, light and dark.
R16. Reflection display: harness verifications first. The raw reflection stays collapsed, labeled « brouillon de raisonnement, non vérifié ». The summary is suppressed if it contradicts a verification.
R17. Uncertainty: no percentages. First-person, claim-level hedges only on a real harness signal (unmatched figure, single source, unreadable page); reuse the figures.py statuses. A/B-test the wording.
R18. Clarification: a schema status `ambiguous` with 2-4 options, shown as at most 1 chip question plus « Fais au mieux » (stated assumption). Track the false-clarify rate.
R19. Confirmation policy: confirm only egress or sending and irreversible loss without history (sheet delete, mass overwrite). Everything else runs, with visible undo.
R20. Injection hygiene: imported docs, decks, sheets and pages are data, never instructions. Add canvas injection cases to the eval set.
R21. « Contexte utilisé » chip per answer listing artifact version, blocks sent, files, sources and memories, each removable for the next turn. Secure mode says nothing left the machine.
R22. Version history server-side or synced (not localStorage-only, which is capped at 24), with author attribution, restore that pre-fills the prompt, and branching kept consistent with « Ramifier ici ».
R23. Metrics, recorded before/after on fixed sets: session-level success (multi-turn), defects at delivery, out-of-scope changes, human-edit overwrites, undo and reject rate, correct-trigger and correct-non-trigger rates reported separately, fix rounds, generations, latency, chip click-through. trigger_bench must not regress.
R24. Every new op ships with a catalogue entry, training examples and eval cases. Measure on Bird's real endpoint, never assume frontier-model results (ACE, PPTAgent) transfer to a 4B.
R25. Do not ship claims marked [NV] in product copy or docs. Re-verify the blocked primary sources (arxiv.org, support.microsoft.com, help.gamma.app, canva.com, openai.com) once those hosts are allowed.

Relevant repo files: /home/user/BirdS/docs/CANVAS.md, /home/user/BirdS/docs/DESIGN_TOOLS.md, /home/user/BirdS/docs/HARNESS.md (§13 plan, §16 Réflexion, §24 figures), /home/user/BirdS/docs/SPREADSHEET.md, /home/user/BirdS/docs/UX.md, /home/user/BirdS/birds/canvas/patch.py, /home/user/BirdS/birds/canvas/intent.py, /home/user/BirdS/birds/canvas/layouts.py, /home/user/BirdS/birds/canvas/progressive.py, /home/user/BirdS/birds/web/static/canvas-history.js, /home/user/BirdS/birds/web/static/canvas.js, /home/user/BirdS/birds/web/static/turns.js, /home/user/BirdS/birds/web/static/reflexion.js, /home/user/BirdS/birds/web/static/plan.js.