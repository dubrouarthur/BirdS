# Mises à jour et cache des clients

But : après un déploiement, personne ne reste sur une ancienne version de Bird, et une visite répétée ne retélécharge
rien d'inutile. Vérifié en production le 07/12/2026 (en-têtes lus sur `www.askbird.io`).

## Ce qui est servi, et comment

| Ressource | `Cache-Control` | Effet |
|---|---|---|
| `/` (la page du chat) | `no-cache` | toujours revalidée : la page d'un déploiement pointe vers ses propres fichiers |
| `/static/v/<version>/…` (version servie) | `public, max-age=31536000, immutable` | un an ; l'URL change à chaque déploiement |
| `/static/v/<ancienne version>/…` | `no-cache` | le fichier du jour, jamais stocké comme s'il était l'ancien |
| `/static/…` sans version | `public, max-age=0, must-revalidate` | revalidé à chaque usage (ETag) |
| `/api/*` | `no-store` + `X-Bird-Version` | jamais stocké ; dit la version déployée |
| `/a-propos/…` (site) | pages `no-cache`, fichiers `?v=<empreinte>` immutables | une page neuve n'utilise jamais une vieille feuille de style |
| `askbird.io` → `www.askbird.io` | `max-age=0, must-revalidate` | la redirection n'est pas mémorisée |

La version est l'empreinte de tout `birds/web/static/` (`birds/web/assets.py`) : un fichier modifié change toutes les
URL. Aucun service worker : rien ne peut retenir une ancienne page hors du cache HTTP.

## Une page restée ouverte

Le cache HTTP ne suffit pas pour un onglet ouvert depuis des jours. La page compare sa version (celle de ses URL) à
celle du serveur :

- sur **chaque réponse de l'API** (`X-Bird-Version`, toutes les routes `/api/*`), pas seulement le chat ;
- quand l'onglet redevient visible, reprend le focus, revient du cache précédent/suivant du navigateur (`pageshow`
  persisté), quand le réseau revient, et toutes les 30 minutes si la page reste à l'écran.

Si elles diffèrent (`update.js`) : rechargement automatique à un moment sûr (rien à perdre : pas de réponse en cours,
pas de texte ni de fichier non envoyé), une fois par version, jamais en boucle ; sinon une ligne « Nouvelle version de
Bird disponible · Recharger » au-dessus de la zone de saisie. Un message envoyé depuis une page ancienne part après le
rechargement, dans la même conversation.

## Tests

`tests/test_update_version.py` (en-têtes, version sur chaque réponse), `tests/js/update.test.mjs` (comparaison, garde
anti-boucle), `tests/e2e/update.spec.js` (une vieille page face à un déploiement, 1440 et 360 px, clair et sombre).
