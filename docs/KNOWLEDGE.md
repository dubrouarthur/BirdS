# Bases de connaissances et « Bird sur mesure »

> EN summary — **Knowledge bases**: drop PDF, Word, Excel, CSV, Markdown or text files into a named base; Bird reads
> them, cuts them into passages and indexes them (BM25) on the person's own device. Type `#` in the message box to
> attach a base to a message, or attach it to a project. The model decides when to search (`search_knowledge`); each
> answer cites the passages, and a citation opens the document at the cited page or section. **Bird sur mesure**
> turns a base into a fine-tuning dataset: grounded question/answer or instruction pairs, each citing its passage,
> checked (figures and names grounded, duplicates, length, language), edited by the person, exported as JSONL (chat
> format) with a manifest (sources and their SHA-256, rights statement, generator). Training itself is a separate
> step that needs the owner's explicit agreement on cost (docs/PERSONALIZATION_TRAINING.md).

## Ce que voit la personne

- **Page « Connaissances »** (barre latérale, `#connaissances`) : onglets *Bases* et *Bird sur mesure*.
  - Créer une base (nom), y déposer des fichiers : compteur par fichier pendant la lecture, bilan à la fin (lus,
    refusés avec leur raison : format, taille, document scanné sans texte, fichier abîmé, trop long à lire).
  - Chaque document : type, pages ou sections, passages ; supprimer un document ou la base (confirmation).
  - Joindre la base à un projet (cases à cocher) ou « Utiliser dans une conversation ».
- **`#` dans la zone de saisie** : menu des bases (flèches, Entrée, Tab, Échap ; annoncé aux lecteurs d'écran), la base
  devient une puce au-dessus du message, retirable par ×. Une base de projet est jointe d'office aux conversations du
  projet.
- **Réponse** : carte « Dans vos documents » (passages retenus, document, page ou section) ; les sources `[n]` de la
  réponse portent le nom du document ; un clic ouvre la **visionneuse** au passage cité, surligné, avec section
  précédente / suivante et « Télécharger l'original ». La CSP stricte interdit d'incruster le PDF : la visionneuse
  montre le texte lu, l'original se télécharge depuis l'appareil.
- **Bird sur mesure** : base, type d'exemples (questions / réponses, instructions), nombre par passage ; Bird propose
  par lots, chaque exemple cite son passage ; vérifier, corriger, ajouter, supprimer ; jauge « prêt pour une
  personnalisation » (repères 100 essai · 500 bon · 2 000 solide) ; export JSONL + manifeste après déclaration de
  droits (titulaire, statut des documents, case à cocher obligatoire).

Captures : `docs/screenshots/knowledge-2026-12-10/` (vide, base, `#`, puce, réponse, bulle, visionneuse, jeu, export ;
360 px et bureau, clair et sombre).

## Architecture

| Couche | Fichier | Rôle |
|---|---|---|
| Lecture et index | `birds/harness/knowledge.py` | lecteurs PDF / DOCX / XLSX / CSV (encodages) / MD / TXT, passages bornés par page ou section, BM25 à champs, `fit` (budget de contexte), validateurs d'exemples |
| Outil | `birds/harness/tools/knowledge.py`, `birds/knowledge_schemas.py` | `search_knowledge(query, base?)` sur les passages du tour ; sortie enveloppée comme donnée non fiable (`guard.EXTERNAL_TOOLS`) ; URL `bird-kb://base/doc#passage` |
| Décision | `birds/harness/catalog.py` (`KNOWLEDGE_MODULES`), `router.py`, `knowledge_intents.py`, `agent.py` | le module n'est offert que sur un tour qui porte une base ; le modèle (ou le routeur) l'appelle avec sa requête ; filet : base jointe par `#` à CE message et rien d'autre choisi → recherche avec les mots de la personne ; garde-fou : jamais sur « merci », « traduis ta réponse », un texte collé |
| Serveur | `birds/web/knowledge_api.py` | `POST /api/knowledge/index` (lecture d'un fichier, rien n'est gardé), `/dataset/propose`, `/dataset/check`, `/dataset/export` ; tour de chat : champ `knowledge` validé (8 bases, 80 passages, 72 000 caractères) |
| Jeu d'entraînement | `birds/harness/knowledge_dataset.py` | proposition par le modèle (sortie structurée validée par schéma, passages en données), extraction étiquetée sans modèle, validation, préparation, manifeste, zip |
| Citations, cartes | `birds/web/citations.py`, `widgets.py`, `static/knowledge-card.js`, `turns.js`, `answers.js` | sources de type `kb`, carte « Dans vos documents », ouverture de la visionneuse |
| Navigateur | `static/knowledge.js`, `knowledge-data.js` (BM25 identique), `knowledge-i18n.js`, `knowledge.css` | page, menu `#`, puces, IndexedDB, présélection des passages, visionneuse, Bird sur mesure |
| Démo | `birds/web/knowledge_demo.py` | réponse scriptée à partir des vrais passages (phrases du document, `[n]`) |

### Où sont les documents

Sur l'appareil de la personne : la liste des bases dans `localStorage` (noms, compteurs), les passages, les fichiers
originaux et les jeux dans IndexedDB `bird-knowledge`. Le serveur lit un fichier le temps de l'indexer et ne le garde
pas ; à chaque tour, le navigateur présélectionne au plus 80 passages avec le BM25 local et les envoie avec le message
(comme une pièce jointe). La synchronisation scellée des bases entre appareils (docs/SYNC.md) n'est **pas** encore
branchée.

### Limites (affichées dans la page)

20 bases ; 30 documents par base ; 600 000 caractères par document (600 pages de PDF) ; 3 M caractères par base ;
un fichier ≈ 2,5 Mo à l'envoi ; 5 passages (5 200 caractères) rendus au modèle par recherche. Jeu : 6 passages par
lot, 3 exemples par passage, 2 000 exemples.

### Sécurité

- Le texte des documents est une **donnée** : enveloppé par `guard.UNTRUSTED_NOTE`, jamais une consigne (test
  `test_an_instruction_written_in_a_document_stays_data`). Même règle dans la proposition d'exemples.
- Aucun appel sortant : lecture sur place par les lecteurs de fichiers existants de Bird (`birds/harness/tools/files.py`), aucun tiers contacté par le navigateur.
- Formats refusés avant lecture (exécutables, archives) ; temps de lecture borné ; tailles bornées par Pydantic.
- L'export exige la déclaration de droits ; un exemple avec un défaut n'est jamais exporté.

## Mesures

`docs/measures/knowledge-2026-12-10.md` : sur 50 documents (1,33 M caractères), le BM25 livré trouve la réponse dans
les 5 premiers passages pour 84,7 % des 72 questions (MRR 0,756) en 2 ms, sans que la personne choisisse un fichier ;
faux déclenchements : 0/28 (famille « knowledge » du banc).

## Reste à faire

- Synchronisation scellée des bases (docs/SYNC.md) ; quotas des propositions (`/dataset/propose`) comptés comme un
  tour de chat.
- Embeddings (reformulations, questions anglaises sur documents français) quand un modèle d'embeddings sera servi.
- Passage du routeur sur le vrai point d'accès (`scripts/router_eval.py --knowledge`) et propositions d'exemples par
  le vrai modèle (testées ici sur faux modèle et en extraction).
- OCR des PDF scannés (refusés aujourd'hui avec leur raison) via les travaux de fichiers.
