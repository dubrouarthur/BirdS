# Bird — règles du projet

- **Gold quality.** Tout ce qu'on intègre dans Bird (API, outil, donnée) arrive avec un module visuel ou technique soigné :
  une fiche ou un widget conçu pour lui (light/dark, 360 px et bureau, accessible, source et licence affichées), des
  tests, et une capture regardée avant de livrer. Pas d'intégration « brute » qui renverrait seulement du texte au modèle.
- **Le modèle décide, pas des regex.** Choix des outils et modules par le modèle (function calling natif après
  fine-tuning, sorties structurées validées par schéma en attendant) ; les règles écrites à la main ne sont que des
  indices, un filet de secours et un garde-fou contre les faux déclenchements connus. Pas de hard-coding au cas par cas :
  un nouveau module = une entrée de catalogue + des exemples d'entraînement + des cas d'évaluation.
- Best practices : chaque changement de prompt, de routage ou de modèle est mesuré avant / après sur un jeu fixe
  (banc, évaluations live) et les chiffres sont notés ; sorties du modèle toujours validées ; sécurité (injection,
  egress) et confidentialité par défaut.
- Le harnais exécute et vérifie ; les widgets viennent des résultats
  d'outils ou des données de l'utilisateur, jamais du texte du modèle. Rien n'est inventé.
- Ton promotionnel et confiant ; jamais d'auto-dépréciation en avant. Jamais de nombre de GPU ni de matériel, jamais
  l'énergie d'entraînement, jamais le modèle de base, jamais où le modèle tourne.
  Exception voulue : dans le panneau Consommation / Empreinte du chat, on explique que Bird tourne sur une carte
  graphique (GPU) et on détaille énergie et émissions, sourcées ; sans en faire un argument de nombre de cartes.
- Message de marque : **« Rapprocher les besoins de l'énergie disponible »** (EN « Bringing needs closer to available
  energy »), « c'est ça Bird » : le titre qui ouvre le site corporate comme la fenêtre d'accueil du chat. Il est porté par
  la **légèreté** et la **liberté d'installer nos modèles** où l'on veut, là où l'énergie est disponible, sur des sources
  d'énergie variées ; toujours mettre en avant le **modèle français** (« conçu en France »).
- **Quatre façons d'utiliser Bird.** En ligne ; Bird local (le modèle sur le PC de la personne) garde **toutes** les
  fonctions du mode en ligne, relais de Bird compris pour ce qui demande une clé serveur ; **Bird Desktop** (décision
  du 17/12/2026) : l'application de bureau qui prend la main sur l'ordinateur (fichiers, programmes, console) et
  planifie des tâches, avec le modèle en ligne par l'API de Bird et un **compte Bird** (comme Hermes Desktop avec un
  compte Nous Portal), sous accord de la personne (politique d'accord, arrêt toujours visible, journal local) ; le
  **mode sécurisé** (page en localhost, isolé) : un mode à part, hors ligne garanti par l'OS, dont les conversations ne
  sortent jamais (`docs/SECURE_MODE.md`). Seuls Bird Desktop et le mode sécurisé accèdent à l'ordinateur.
- Interface claire et simple, au niveau de Claude ou ChatGPT : peu d'éléments à l'écran, beaucoup d'espace, la
  richesse apparaît quand elle sert (modules), jamais d'encombrement.
- **Continuité des échanges.** Quand un échange fait évoluer un élément (document, diapos, site web, graphique, carte,
  tableau…), chaque tour réaffiche l'élément à jour (nouvelle version visible, jamais seulement « c'est fait ») et propose
  2-3 suites pertinentes et concrètes (puces cliquables) ; l'historique des versions reste accessible.
- CSP stricte : le navigateur ne contacte aucun tiers ; tout passe côté serveur par le garde d'egress.
- Français d'abord, parité anglaise.
- Feuille de route et priorités : `docs/ROADMAP.md`.
- Python : `.venv/bin/python -I` pour les scripts ; tests `pytest -q`, lint `ruff check birds tests scripts`,
  banc des déclenchements `.venv/bin/python -I scripts/trigger_bench.py` (ne doit jamais régresser).
- Dans un worktree au `.venv` en lien symbolique, lancer pytest et les scripts **sans** `-I` (`.venv/bin/python -m pytest -q`,
  `.venv/bin/python scripts/trigger_bench.py`) : avec `-I`, Python importe le paquet `birds` du dépôt principal.
- Avant tout commit, lire le vrai résultat des tests : `set -o pipefail` dès qu'on pipe une commande (`… | tail -1 && git commit` committe même si les tests échouent).
