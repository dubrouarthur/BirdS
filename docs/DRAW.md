# Dessins de Bird : `draw_scene`

Bird fait des dessins simples quand on lui en demande : une illustration, une scène, un dessin d'enfant, une carte de
vœux, une esquisse de logo. Le modèle ne dessine pas de géométrie. Il **nomme** des formes déjà dessinées et vérifiées,
avec leur place, leur taille et leur couleur. Le harnais vérifie la scène, la met en page et la dessine en SVG à partir
d'une liste blanche. Chaque dessin a donc le même niveau de finition.

## Le parcours d'une demande

1. **Routeur** (`catalog.py`, famille `draw`, PREFILL). Il décide *qu'un* dessin est demandé et recopie le sujet dans
   les mots de l'utilisateur. Le veto (`draw_intents.veto`, appelé depuis `opendata_route.veto_draw`) écarte les
   demandes qui ressemblent à un dessin sans en être :
   - une formule va à `plot_function` ;
   - des chiffres vont à `make_chart` ;
   - un processus, un organigramme ou un diagramme va au diagramme du canvas ;
   - du code (svg, matplotlib, tikz) va au canvas de code ;
   - un itinéraire va à `route_travel` ;
   - une photo ou « réaliste » va aux `images` ;
   - un tutoriel (« comment dessiner… ») n'appelle aucun module ;
   - le sens figuré n'appelle aucun module : « dessiner une stratégie », « draw conclusions », « dessin animé » ;
   - la ressemblance d'une personne réelle, le logo d'une marque et les contenus sexuels ou violents ne sont jamais
     dessinés.
2. **Sujet sans forme** (`draw.unknown_subject`). Si la demande ne nomme aucune forme connue, aucun thème et aucun texte
   de logo, mais nomme un sujet (« un dragon », « une pizza », « a unicorn »), l'outil dit qu'il n'a pas cette forme
   et propose une recherche d'images libres, avant tout appel au modèle. Les formes du composeur sont une liste fermée :
   sans ce garde, il répondait avec d'autres formes sous le nom demandé (« un dragon » → un nuage, un soleil et un oiseau).
   Les demandes génériques (« quelque chose de joli », « une carte pour la fête des mères ») restent dessinées.
3. **Composeur** (`tools/draw.py`). C'est un appel structuré : température 0, réflexion coupée, schéma `draw.SCHEMA`
   imposé par vLLM (`structured_outputs`). La sortie est une scène JSON : un titre, un fond, un sol et au plus 24 formes.
   Si le routeur est coupé, si le modèle ne répond pas ou si la réponse est inutilisable, la scène est construite à
   partir des mots de l'utilisateur (`draw.compose_rules`).
4. **Vérifications** (`draw.normalize`, `draw.anchor`), toutes pures :
   - les alias français et anglais sont résolus (« mouton » → `sheep`) ;
   - une forme inconnue est retirée et nommée dans la réponse ;
   - les nombres sont bornés et les doublons supprimés ;
   - ce qui tient au sol est posé sur le sol, et le soleil reste au-dessus de l'horizon ;
   - chaque forme reste entière sur la toile ;
   - le garde d'ancrage ajoute ce que la demande nomme et que la scène oublie.
5. **Rendu** (`draw.render`). Il produit un arbre de nœuds SVG pris dans la liste blanche `TAGS` / `ATTRS` :
   - aucun `href`, aucune `image`, aucun `script`, aucun attribut `style` ou `on*`, aucun `url()` ;
   - les couleurs sont des classes (`dr-c-blue`, `dr-f-…`) mises en thème dans `static/draw.css` (clair et sombre),
     généré par `scripts/draw_css.py` ;
   - le navigateur vérifie à nouveau chaque nœud et le construit avec `createElementNS` (`static/draw.js`).
6. **Fiche « Dessin »**. Elle affiche :
   - le titre et la version ;
   - le dessin en 4:3, avec `role="img"`, un `<title>` et un texte alternatif calculé à partir de la scène, jamais à
     partir du texte du modèle ;
   - une liste des formes, masquée à l'écran mais lue par les lecteurs d'écran ;
   - les boutons « Télécharger SVG », « PNG » (1600 × 1200) et « Copier la description » ;
   - les versions précédentes, avec « Revenir à la version n » ;
   - la ligne « Dessin de Bird à partir de votre demande — Libre réutilisation (CC0 / vos créations) ».

## Continuité

L'application renvoie la scène du dernier dessin avec son message (`Message.drawing`), puis
`draw.previous_drawing` la vérifie à nouveau. Une modification (« ajoute un soleil », « mets-le en bleu », « plus
grand », « la nuit », « retourne le mouton », « reviens à la version 2 ») passe par deux étapes :

1. `draw.parse_edit` la lit quand il comprend chacun de ses mots ;
2. sinon, le composeur l'écrit sous forme d'opérations (`draw.OP_SCHEMA`).

Chaque tour réaffiche la version n + 1, garde les 20 dernières versions (numérotées comme la fiche : au-delà, la
plus ancienne gardée n'est plus la version 1, et « reviens à la version 8 » ramène bien la version 8) et propose 2 à 3 suites (`draw.asks`). Ces suites
sont des demandes complètes que l'analyseur relit.

## Formes (CC0)

Il y a 72 primitives dans `birds/harness/draw_lib.py`, réparties en six familles :

- **ciel** : soleil, lune, étoile, nuage, arc-en-ciel, ballon, avion, oiseau, cerf-volant ;
- **nature** : arbre, sapin, palmier, fleur, tulipe, buisson, herbe, montagne, colline, rivière, lac, rocher,
  champignon, feuille ;
- **animaux** : mouton, chat, chien, vache, cheval, lapin, poisson, oiseau posé, canard, papillon, abeille,
  coccinelle, hibou, renard, ours ;
- **personnages** : debout, coucou ou assis ; enfant ;
- **objets** : maison, château, école, voiture, bus, vélo, bateau, train, fusée, tente, barrière, table, gâteau,
  cadeau, cœur, repère, panneau, livre, tasse, et l'oiseau de Bird ;
- **formes de base** : cercle, ellipse, rectangle, triangle, trait, flèche, boîte, texte.

Ces formes sont l'œuvre de Bird et sont publiées en CC0.

## Mesures

Voir `docs/measures/drawing-2026-12-02.md` et HARNESS.md § 23.

Bancs :

- `scripts/bench_draw.py` (hors ligne) ;
- `scripts/bench_draw_live.py` (routeur, composeur, comparaison A/B des modifications) ;
- les familles `draw*` de `scripts/trigger_bench.py` ;
- `scripts/draw_ui_smoke.js` pour les captures.
