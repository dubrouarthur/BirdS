# Passe « premier contact » (onboarding) — 2 décembre 2026

Neuf constats de l'audit (réveil du modèle, mur du quota, empreinte, accueil et tuiles à 360 px, Bird local,
panneau Empreinte, modèle en pause avant l'ouverture, en-tête de vol). Mesures avant / après sur les mêmes
scénarios ; captures regardées à 360 et 1440 px, clair et sombre.

## Chiffres

| Mesure | Avant | Après |
| --- | --- | --- |
| Réveil : modale ouverte à l'arrivée (360 et 1440, clair et sombre) | 4/4 | 0/4 |
| Réveil : modale rouverte à l'envoi après fermeture | 4/4 | 0/4 |
| Réveil : « Envoyer » utilisable sur la page d'arrivée | 0/4 (composer inerte) | 4/4 |
| Réveil : formulations contradictoires (« Fermez… » / « vous pouvez déjà écrire ») | 2 | 0 (une seule : « Votre message partira dès que Bird est prêt. ») |
| Quota 360 px : hauteur du dock au mur | ≈ 30 % de l'écran | 134 px / 780 (17 %) ; 130 px / 900 au bureau |
| Quota : dernière réponse couverte par le dock | oui | non (−270 px de marge à 360 px) |
| Quota : « Envoyer » | actif, noir | `aria-disabled`, grisé, libellé « Bird en ligne revient à 23:00. » |
| Empreinte (modèle réel, 2 tours) : puce d'en-tête après les événements tardifs | ≈ 0,063 Wh (faux) | ≈ 0,082 Wh = 0,03 + 0,052 |
| ux_audit, tuiles mal alignées dans une rangée (360 px, FR/EN, clair/sombre) | 1 rangée sur 4 configurations | 0 |
| ux_audit, accueil 360 px : éléments à l'écran | 63 | 56 (bande de 7 boutons coupée retirée, 3 descriptions de valeurs gardées) |
| Modèle en pause avant ouverture : bouton « Passer sur Bird local » | 2 (carte + ligne) | 1 (carte) |
| « 19 h » coupé en fin de ligne | oui | non (espace insécable, FR et EN) |
| En-tête « Bird a pris son vol en Hirondelle » sur un haïku (modèle réel) | 1 | 0 (« Rapide » dans la ligne de reçu, l'oiseau en infobulle) |
| Empreinte vide : « Tous les chiffres de la période » | affiché, ouvre sur « Aucune réponse » | masqué tant que n = 0 |
| Empreinte : styles de dépliants | 3 | 1 (chevron à gauche, graisse 600) |
| Bird local : radio cochée pendant l'installation | « Bird local » (alors que l'hébergé répond) | « Bird hébergé » + bloc « Installation de Bird local en cours » |
| Bird local sur téléphone Android | tuile « Bird local » inopérante | tuile « Bird local · lien pour PC » (partage ou copie du lien) |

Latence (modèle réel, 2 tours « Bonjour, qui es-tu ? » puis « Écris un haïku sur l'hiver. ») : 5,1 s à 1440 px,
4,2 s à 360 px jusqu'à « Envoyer » de retour ; aucun changement côté serveur (pas de Python modifié), banc des
déclenchements 11142/11142 inchangé.

## Ce qui a changé

- `waking.js` : plus de modale à l'arrivée ; une carte au-dessus de la zone de saisie (titre, barre, « Votre message
  partira dès que Bird est prêt », « Jouer en attendant » qui ouvre la feuille du jeu), qui interroge la santé toutes
  les 5 s. Pendant une réponse en attente, la carte se réduit à une ligne (la réponse a déjà sa barre). La fermeture
  par la personne est mémorisée pour l'épisode de démarrage (`waking_since`, `wakeEpisode`), plus pour un tour.
- `quota.js` : la carte « C'est tout pour aujourd'hui en ligne » est dans la conversation après la dernière réponse ;
  le dock garde une ligne (« Votre message reste dans la zone de saisie · Bird en ligne revient à 23:00. ») ;
  « Envoyer » est `aria-disabled` avec l'heure de retour (un appui remontre la carte et redemande au serveur).
- `app.js` : la puce Empreinte de l'en-tête suit l'événement « usage » tardif (`syncConvFootprint`).
- `app.css` : accueil à ≤ 520 px sans la bande de démarrages (les tuiles derrière font ce travail), trois
  descriptions de valeurs gardées ; tuiles toutes en ligne centrée à ≤ 520 px, « Site web » / « Website » en forme
  courte ; `ux_audit.js` mesure l'alignement des titres par rangée et les titres collés au bord.
- `views.js` / `local.js` : la radio dit le modèle en service ; l'installation est un bloc en attente ; sur téléphone
  la tuile envoie le lien vers un ordinateur.
- `footprint.js` : un seul style de dépliant, « Pourquoi les petits modèles » ouvert quand le panneau est vide.
- `launch-data.js` / `app.js` : espace insécable dans l'heure ; la ligne sous la conversation ne répète pas le bouton
  de la carte.
- `reflexion-data.js` (`flightShown`) : l'en-tête de vol seulement si la personne a choisi le niveau, si Bird a
  réfléchi au-delà du niveau rapide, si l'équipe du Mode Agent a travaillé, ou si une vérification a eu lieu.

## Tests

- `node --test tests/js/*.mjs` : 362 tests (nouveaux : `footprint-late.test.mjs`, épisode et formulation dans
  `waking.test.mjs`, `flightShown` dans `reflexion.test.mjs`, heure insécable dans `launch.test.mjs`).
- e2e : `waking.spec.js` réécrit pour la carte (153 vérifications, 1440 et 360 px, clair et sombre, 360 × 640 tactile),
  `quota.spec.js` (carte dans la conversation, dock < 30 % de l'écran, « Envoyer » retenu), `footprint.spec.js`,
  `errors_waits.spec.js`, `health_waking.spec.js` : verts.
- Hors de cette passe, rouges aussi sur la base (`HEAD` avant la passe) : `reflexion.spec.js` (menu des oiseaux),
  `tests/test_quota_api.py::test_never_on_the_endpoint_of_the_user` (400). `bird_local.spec.js` s'arrête dans le
  parcours des dossiers locaux (`#btn-back` invisible), après une connexion réussie ; non vérifié sur la base.

## Relecture indépendante (même jour)

- Bird local en attente : sur téléphone, le bloc promettait « Installation de Bird local en cours… cette page basculera
  dès que Bird tourne sur votre ordinateur » (un téléphone ne peut pas le lancer) ; en mode démo il disait « Bird hébergé
  répond en attendant ». Bloc retiré sur téléphone (`localPending`, local-data.js), libellé honnête « Bird local n'est
  pas encore connecté. » et le mode qui répond vraiment (« La démo », « Bird hébergé », « Votre serveur »).
- Reçu « Rapide · … » : l'infobulle disait toujours « choisi par Bird », y compris pour un Colibri choisi par la
  personne ; elle reprend maintenant le « qui » de l'en-tête (`flightTagKeys`), rien pour la démo.
- `lot3.spec.js` : la tuile Bird local du téléphone partage le lien (plus le panneau d'installation) et la radio ne se
  coche plus avant la connexion (`check` échouait) ; le cas LOC-01 ne s'exécutait pas (changement de hash seul). Avant →
  après : 2 échecs → 1 (« Back: the chat, no address left », qui échoue aussi sur ac0ab85).
