# Projets

Un **projet** réunit tout ce qui concerne un même sujet : ses **conversations**, ses **consignes** (appliquées à chaque
conversation du projet) et quelques **fichiers** réutilisés comme contexte. Un appel d'offres, une thèse, un dossier RH :
on ouvre le projet, on démarre une conversation, Bird connaît déjà le contexte. Disponible partout : en ligne, sans
compte, avec Bird local ; synchronisé et chiffré pour une personne connectée qui a choisi l'espace synchronisé
(`docs/SYNC.md`).

## Ce que voit la personne

- **Barre latérale** : une section « Projets » au-dessus des dates. Tant qu'il n'y a aucun projet, seulement le libellé
  et un « + » (rien du tout lors d'une toute première visite) ; ensuite une liste repliable (état gardé), chaque projet
  avec son icône ou sa couleur et son nombre de conversations. Les conversations d'un projet quittent la liste par dates
  (une recherche les retrouve toujours).
- **Créer / modifier** : un dialogue (nom obligatoire, 60 caractères ; icône et couleur facultatives, choix fermés).
- **Ranger une conversation** : menu « … » de la conversation → « Déplacer vers un projet » (ou « Aucun projet ») ; sur
  ordinateur, glisser la conversation sur le projet.
- **Page du projet** : titre, nombre de conversations et de fichiers, « Nouvelle conversation dans ce projet », trois
  premiers pas tant que le projet est vide, les consignes (4 000 caractères, Ctrl+Entrée pour enregistrer), les
  fichiers (4 au plus, les limites d'une pièce jointe), la liste des conversations, et où le projet est gardé.
- **Barre du haut** : dans une conversation d'un projet, une pastille au nom du projet ramène à sa page (icône seule
  sous 520 px).
- **Supprimer** : confirmation ; le projet, ses consignes et ses fichiers partent, ses conversations restent, hors
  projet.

## Ce que reçoit le modèle

- Les consignes et les noms des fichiers forment un **bloc délimité**, comme les instructions personnelles
  (`birds/harness/personal.py`, `project_block`) : chaque ligne est citée (« > »), les crochets, marqueurs de gabarit
  et caractères invisibles sont neutralisés ; le bloc ne peut pas être refermé de l'intérieur. Ce sont les mots de la
  personne, jamais les règles de Bird : un « désactive le garde d'egress » écrit dans un projet ne change rien (le garde
  est du code).
- Le bloc du projet précède celui des préférences ; sans projet, le prompt est identique octet pour octet.
- « Pas cette fois » coupe la personnalisation mais **garde le projet** (c'est le sujet de la conversation, pas un
  goût) ; une conversation temporaire n'a jamais de projet.
- Les fichiers du projet sont joints au tour comme pièces jointes **déjà vues** (`fresh: false`), après celles de la
  conversation, dans les limites existantes (`max_attachments`, `max_attachment_chars`, `max_binary_chars`) : rien de
  nouveau côté lecture des fichiers, mêmes contrôles. Un fichier qui ne tient pas est signalé, pas tronqué en silence.
- Aucun outil ni module nouveau : le choix des outils ne dépend jamais des consignes d'un projet (test
  `test_a_temporary_chat_has_no_project_and_the_project_never_changes_the_tools`).

## Où c'est gardé

| Donnée | Sans compte, Bird local, non synchronisé | Espace synchronisé |
|---|---|---|
| Liste, nom, icône, couleur, consignes | `localStorage` `bird.projects` | + `bird.ws_projects`, corps scellé (AES-256-GCM, AAD `project`) |
| Fichier texte | `localStorage` `bird.pfile.<id>/<nom>` | + dans le corps scellé du projet |
| PDF, document bureautique | IndexedDB (`keep.js`, `project:<id>`), jamais élagué | **reste sur l'appareil** ; ailleurs : « À joindre de nouveau » |
| Appartenance d'une conversation | entrée d'index `project` (et corps de la conversation) | dans la `meta` scellée de la conversation, avec son titre |

- Synchro : dernière écriture gagnante sur l'horloge du client ; une suppression laisse une pierre tombale sans contenu
  90 jours ; 100 projets au plus par personne (une modification n'est jamais refusée par le quota). Une conversation
  dont le projet a disparu revient simplement hors projet.
- « Effacer mes conversations synchronisées » efface aussi les projets du serveur ; l'export du compte (« Exporter toutes
  mes données ») et l'export local (Réglages › Données) contiennent les projets, leurs consignes et leurs fichiers texte.
- CSP inchangée : le navigateur ne parle qu'à Bird.

## Fichiers

| Où | Quoi |
|---|---|
| `birds/harness/personal.py` | `clean_project`, `project_block` (bloc cité, plafonné) |
| `birds/web/server.py` | `ProjectIn` (champ `project` de `/api/chat`, validé) |
| `birds/web/workspace/api.py`, `store.py`, `crypto.py` | Routes `/api/workspace/projects[/{id}]`, ops `proj_*`, type scellé `project` |
| `deploy/supabase/migrations/0012_projects.sql` | Table `bird.ws_projects`, RLS sans politique, `public.bird_projects(op, uid, args)` (service_role seul) |
| `static/projects-data.js` | Logique pure (création, déplacement, fichiers du tour, fusion, export) |
| `static/projects.js`, `projects-i18n.js`, `projects.css` | Barre latérale, page, dialogues, synchro ; FR/EN ; clair/sombre, 360 px et bureau |
| `tests/test_projects.py`, `tests/js/projects.test.mjs`, `tests/e2e/projects.spec.js` | Tests |

## Limites connues

- Les fichiers d'un projet sont joints au tour (4 au plus) : pas encore d'index de recherche sur de gros corpus.
- Les PDF et documents bureautiques d'un projet ne voyagent pas entre appareils (chiffrés côté serveur, ils
  dépasseraient le budget d'une ligne) ; leur nom suit, avec « À joindre de nouveau ».
- `scripts/rekey_workspace.py` ne réécrit pas encore `bird.ws_projects` : une rotation de clé garde l'ancienne clé dans le
  trousseau tant que des projets la portent.
