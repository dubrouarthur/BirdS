# Code et idées tiers

Ce que Bird reprend de projets tiers : code copié (avec son en-tête de licence d'origine) ou idée portée (écrite pour
Bird, sans code copié). Chaque entrée renvoie aux fichiers concernés.

| Projet | Licence | Repris | Où dans Bird |
| --- | --- | --- | --- |
| Kimi Code (Moonshot AI) | MIT | Idée : les images (captures, rendus) rendues au modèle **dans le résultat d'un outil**, nativement, et non seulement sur le message de la personne (`inToolResult: "native"` de leur couche de protocole). Aucun code copié : port en Python, écrit pour Bird, avec un budget d'images et des data URL seulement. | `birds/harness/toolresult.py`, `birds/harness/chatroute.py` (`openai_messages`, `tool_image_budget`), `birds/canvas/pagecheck.py` (`look`, `exchange`) ; mesure `docs/measures/kimi-tool-images-2026-12-10.md` |
| Kimi Code (Moonshot AI) | MIT | Idées de leur consigne « delivering work » : vérifier le livrable sous la forme où il est livré, ne jamais réduire de soi-même ce qui est demandé, explorer un projet existant avant d'y écrire. Texte réécrit pour Bird (français et anglais), aucun texte ni code copié. | `birds/canvas/work.py` (`PROTOCOL`, `NEW_PROJECT`, `GATE_PAGE`) ; mesure `docs/measures/project-create-2026-12-10.md` |

Licence MIT de Kimi Code : « Permission is hereby granted, free of charge, to any person obtaining a copy of this
software… » ; le texte complet accompagne leur dépôt. Une reprise de code (et non d'idée) recopierait ce texte dans
l'en-tête du fichier repris.

## Icônes web facultatives

Bird reprend six dessins de [lucide-static 1.91.0](https://registry.npmjs.org/lucide-static/-/lucide-static-1.91.0.tgz)
sous licence ISC. L’empreinte du paquet vérifiée avant extraction est
`sha512-yAqxh8H5ZiXzJunysLy+DlCrzblmbtZEd/B2dGhgE//LKKpv1DO7FmyOdypiDYoNQjlqao1fY781tFzZsiBIzg==`.
Le [fichier de licence original](../birds/canvas/codekit/LUCIDE-LICENSE) distingue les dessins issus de Feather
sous licence MIT. Aucun des six dessins sélectionnés ne figure dans cette liste.

Source de chaque dessin dans le paquet, sous `package/icons/` — `house.svg`, `route.svg`, `map-pin.svg`,
`image.svg`, `calendar-days.svg` et `book-open.svg`. [Le module local](../birds/canvas/codekit/lucide.py)
conserve leurs tracés, cercles et rectangles. Le conteneur SVG utilise la couleur du texte et masque
la décoration aux technologies d’assistance. Le motif `lucide-links` et la compétence `bird-web-icons`
incluent le commentaire de licence ISC à conserver dans chaque fichier qui reprend les icônes.
