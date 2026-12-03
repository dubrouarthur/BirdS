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
2. **Sujet sans forme** (`draw.unknown_subject`). La demande peut ne nommer aucune forme connue, aucun thème et aucun
   texte de logo, mais nommer un sujet (« un kangourou », « une guitare », « a koala »). L'outil dit alors qu'il n'a
   pas cette forme et propose une recherche d'images libres, avant tout appel au modèle. Il ne met jamais une autre
   forme sous le titre demandé. Quand la demande nomme à la fois des choses connues et une chose inconnue (« un robot
   qui joue de la guitare »), le dessin montre les choses connues et la réponse nomme la chose absente : champ `unmet`,
   ligne « Bird n'a pas encore de forme pour… ». Les demandes génériques (« quelque chose de joli », « une carte pour
   la fête des mères », « illustrer le printemps ») restent dessinées.
3. **Composeur** (`tools/draw.py`, v2 du 03/12/2026). C'est un appel structuré : température 0, réflexion coupée,
   schéma `draw_build.SPEC_SCHEMA` imposé par vLLM. Le modèle **n'écrit aucune coordonnée**. Il remplit des champs,
   chacun dans une liste fermée :
   - `composition` : portrait, scène, paysage, pièce, fond marin, ciel, duo, groupe, carte, logo, ou auto ;
   - `setting` : campagne, pré, forêt, jardin, ferme, parc, plage, mer, montagne, neige, ville, pièce, fond marin,
     espace, désert ;
   - `time` (jour, aube, coucher, nuit), `weather` (clair, nuageux, pluie, neige, orage, brouillard, vent) et `season` ;
   - `palette` : vive, pastel, chaude, froide, noir et blanc ;
   - `style` : aplat, coloriage, crayon, croquis, aquarelle ;
   - le `subject`, avec sa `pose`, son `expression`, ses `accessories` et ce sur quoi (`on`) ou dans quoi (`inside`)
     il est ;
   - les `others`, avec leur relation (`where` : gauche, droite, derrière, devant, près, ciel, tenu, sur le sujet) ;
   - `unmet` : ce que la demande nomme et que Bird ne sait pas dessiner.

   Les gabarits (`draw_build.build`) calculent les places, les tailles, l'horizon, la profondeur et l'habillage :
   - le ciel et le sol ;
   - les murs et le mobilier d'une pièce ;
   - les lointains (collines, sapins, montagnes, silhouette de ville) ;
   - les rayons et les bulles sous l'eau ;
   - la météo en surcouche ;
   - les couleurs de saison.

   Le prompt compte neuf exemples variés, et aucun ne dit « le soleil en haut à droite ». Si le routeur est coupé, si
   le modèle ne répond pas ou si la réponse est inutilisable, la spécification est lue dans les mots de l'utilisateur
   (`draw_build.spec_from_words`). Une réponse au format v1 (`items` avec places) reste lue.
4. **Vérifications** (`draw.normalize`, `draw.anchor`), toutes pures :
   - les alias français et anglais sont résolus (« mouton » → `sheep`) ;
   - une forme inconnue est retirée et nommée dans la réponse ;
   - les nombres sont bornés et les doublons supprimés ;
   - ce qui tient au sol est posé sur le sol, et le soleil reste au-dessus de l'horizon ;
   - chaque forme reste entière sur la toile ;
   - le garde d'ancrage ajoute ce que la demande nomme et que la scène oublie.
5. **Rendu** (`draw.render`). Il produit un arbre de nœuds SVG pris dans la liste blanche `TAGS` / `ATTRS` :
   - aucun `href`, aucune `image`, aucun `script`, aucun attribut `style` ou `on*`, aucun `url()` dans les nœuds ;
   - les styles crayon, croquis et aquarelle ajoutent un `<filter>` de valeurs fixes, sans référence externe
     (`feTurbulence`, `feDisplacementMap`, `feColorMatrix`, `feComposite`, `feGaussianBlur`). Son `id` suit toujours la
     forme `dr-fx-<style>`, et le navigateur le vérifie aussi. Seule la feuille de style y fait référence
     (`url(#dr-fx-crayon)`) : c'est la seule référence admise dans le fichier téléchargé ;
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

Les modifications v2 se lisent de la même façon :

- « Une autre version » ;
- « passe en style crayon », « en coloriage », « à l'aquarelle » ;
- « sous la pluie », « en automne », « à la plage » ;
- « fais-le dormir » ;
- « ajoute un chapeau de fête ».

**« Une autre version »** (`draw_build.reroll`) garde tout ce que la demande a fixé : le lieu, le moment, la météo, le
style, la pose, le support. Elle change ce que Bird a choisi : le lieu (« dessine un chat » : à la maison, puis au
jardin, puis dans un pré), la composition (portrait ou scène), le moment, la pose du sujet, les variantes. Elle garde
de préférence une variante qui change deux choses (lieu et moment, pose et cadrage), sinon la première qui en change
une. Ce que la demande ou une modification a ajouté (un soleil, « ajoute des étoiles », le chien d'un duo) reste : seuls
les éléments marqués `dress` (le décor posé par Bird) sont redessinés. Un soleil demandé garde le jour ; des étoiles ou
une lune demandées passent la nuit dehors. L'hiver qu'apportait un lieu enneigé part avec lui. Sans aucun mot de variété, une même demande donne toujours le même
dessin : la variante dépend du texte, elle est déterministe.

Chaque tour réaffiche la version n + 1, garde les 20 dernières versions (numérotées comme la fiche : au-delà, la
plus ancienne gardée n'est plus la version 1, et « reviens à la version 8 » ramène bien la version 8) et propose 2 à 3 suites (`draw.asks`). Ces suites
sont des demandes complètes que l'analyseur relit.

**Gardes du composeur** (`draw_build.guard_subject`, `_finish`) : si la demande nomme son sujet (« un lion ») et que le
composeur en choisit un autre que les mots ne nomment ni n'apportent (un chat), le sujet nommé le remplace et l'autre
part. Le titre du composeur ne nomme que ce qui est dessiné, sinon le titre vient des mots de la demande, sans le style
final (« …, style crayon », « à l'aquarelle »). Météo ou saison sans lieu demandé : jamais une pièce (la pluie se dessine
dehors).

## Formes (CC0)

`birds/harness/draw_lib.py` et `draw_more.py` contiennent :

- **159 formes nommables** et **44 poses ou variantes** cachées (`kind@pose`) :
  - le chat, le chien et le renard sont assis, debout, en marche, en saut ou endormis ;
  - l'ours, le lapin, le mouton, le lion, le cochon et la souris ont aussi plusieurs poses ;
  - les variantes : arbre rond, en fleurs, nu ou bouleau ; chaumière, chalet ou maison moderne ; immeuble, tour ou
    boutique ; robot ; monstre ; citrouille sculptée ; nuage de pluie.
- **12 accessoires**, posés sur des points d'ancrage (tête, yeux, cou, main) : chapeau de fête, couronne, chapeau de
  sorcière, bonnet de Noël, casque d'astronaute, écharpe, nœud, lunettes, cape, parapluie, ballon, fleur.

Les familles de formes :

- **ciel** : soleil, lune, étoiles, nuages, arc-en-ciel, ballons, avion, hélicoptère, montgolfière, ovni, comète,
  planète, éclair, flocon ;
- **nature** : arbres, sapin, palmier, cerisier, fleurs, tournesol, buisson, cactus, montagne, volcan, colline,
  rivière, lac, rocher, champignon, feuille ;
- **animaux** : animaux de la ferme et de la forêt, animaux de la mer et de la savane, insectes ;
- **imaginaire** : dragon, licorne, dinosaure, robot, monstre, fantôme, sorcière, magicien, fée, Père Noël,
  bonhomme de neige, extraterrestre ;
- **intérieur** : canapé, fauteuil, lit, chaise, table, lampe, fenêtre, tableau, horloge, bibliothèque, cheminée,
  tapis, plante, porte ;
- **ville et objets** : immeubles, lampadaire, véhicules, pique-nique, cuisine et goûter, Halloween, Noël, jardin
  japonais (torii, lanterne, pont).

Toutes ces formes sont l'œuvre de Bird et sont publiées en CC0.

## Styles

- **aplat** (`flat`) : le rendu par défaut.
- **coloriage** (`line`) : tout est blanc, fond compris ; il ne reste que l'encre.
- **crayon** (`crayon`) : un dessin d'enfant. Le papier reste blanc, le ciel n'est qu'une bande de couleur en haut,
  le trait est plus épais et tremblé, avec du grain.
- **croquis** (`pencil`) : du graphite gris, un trait fin, du grain.
- **aquarelle** (`watercolor`) : des formes douces, des contours presque effacés, un flou léger.

Les styles viennent tous de la feuille `static/draw.css`, générée par `scripts/draw_css.py` à partir de
`draw.css_rules` (clair et sombre). Le fichier téléchargé reprend les mêmes règles en clair. Un papier (`dr-paper`)
borde les styles texturés.

## Mesures

Voir `docs/measures/drawing-2026-12-02.md`, `docs/measures/drawing-v2-2026-12-03.md` (variété : 23,8 % de
paires presque identiques avant, 0,9 % après) et HARNESS.md § 23.

Bancs :

- `scripts/bench_draw.py` (hors ligne) ; `--variety DIR` pour le jeu fixe de variété (46 demandes), puis
  `node scripts/draw_pixels.js DIR` pour les écarts de pixels ;
- `scripts/bench_draw_live.py` (routeur, composeur, comparaison A/B des modifications) ;
- les familles `draw*` de `scripts/trigger_bench.py` ;
- `scripts/draw_ui_smoke.js` pour les captures.
