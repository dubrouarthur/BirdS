# Film LinkedIn « Petit par conviction »

Explainer animé de 59,5 s, format 4:5 (1080 × 1350, 30 i/s), en français et en anglais : les gros robots se comparent,
Bird arrive, même recette sous le capot (deviner le mot suivant), la différence c'est la taille, et un modèle léger va
vers l'énergie. Tout est dessiné en SVG et synthétisé ici : aucune capture d'écran, aucun média tiers.

- `bird-petit-par-conviction-fr.mp4`, `bird-petit-par-conviction-en.mp4` : les films (H.264 + AAC), sous-titrés à l'image.
- `src/film.html` : dessin, textes (FR/EN) et chronologie ; `?play=1` pour le lire dans un navigateur, `?t=12.5` pour un instant.
- `src/render.js` : rendu image par image (Playwright) puis encodage ffmpeg. `src/audio.py` : bande-son (numpy).

Chiffres : 4 milliards de paramètres pour Bird S 4B, environ 400 milliards pour un grand modèle dense (disques à
l'échelle, aires dans le rapport de 100 à 1). Les robots sont fictifs : aucun autre assistant n'est nommé ni comparé.

```sh
python3 press/film/src/audio.py /tmp/track.wav
NODE_PATH=/opt/node-tools/node_modules node press/film/src/render.js --lang fr --audio /tmp/track.wav
NODE_PATH=/opt/node-tools/node_modules node press/film/src/render.js --lang en --audio /tmp/track.wav
NODE_PATH=/opt/node-tools/node_modules node press/film/src/render.js --stills 3,14.5,40 --dir /tmp/stills   # images à regarder
```
