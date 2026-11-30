# Bird local : sécurité et dossiers — mesure du 30/11/2026

Lot : fusion de `harden-local` (clé d'appairage sur chaque `/api/*` de Bird local) et de `folders-ux` (sélecteur de
dossier du système), red team des deux ensemble, et panneau des dossiers qui ne promet rien (« Mode sécurisé · en
préparation », `docs/SECURE_MODE.md`). « Avant » : `b46114f` (les deux fusions, sans la red team) ; « après » : ce lot,
fusionné avec la branche de production.

## Red team (`tests/test_local_folders.py::test_redteam_*`, `tests/security/`)

| Attaque                                                                                   | Avant                                              | Après                                                     |
| ----------------------------------------------------------------------------------------- | -------------------------------------------------- | --------------------------------------------------------- |
| Ajout de dossier sans réponse sur la machine (`confirmed`, `via`, `ok`… dans l'appel)      | refusé                                             | refusé (8 corps × 2 origines, 0 dossier ajouté)           |
| Origine forgée, clé absente, fausse, tronquée, dans un cookie ou l'URL                     | 401 / 403, aucune fenêtre                          | inchangé, vérifié sur `/folders` et `/folders/pick`       |
| Oracle d'existence par un chemin tapé depuis le chat hébergé                               | 2 parcours (refus immédiat / fenêtre) : oracle     | 1 parcours, 1 réponse neutre                              |
| Oracle par un lien vers un dossier fermé (`~/lien` → `~/.ssh`)                             | refus immédiat « secret » : oracle                 | même parcours, réponse neutre                             |
| Nom de dossier qui réécrit la question (saut de ligne, séquence de terminal, sens inversé) | affiché tel quel                                   | chaque caractère de contrôle ou invisible devient « ? »   |
| Dossier remplacé par un lien pendant que la fenêtre est ouverte                            | le nouveau contenu entrait dans la liste           | rien n'est ajouté (refus « changed »)                     |
| Deux sélecteurs en même temps                                                              | 1 fenêtre, 409 pour les autres                     | inchangé, vérifié (4 appels : 1 × 200, 3 × 409)           |
| C10 : `.env`, `id_rsa`, `*.kdbx`, `.git/config`, `wallet.dat`… dans un dossier préparé     | 8 fichiers sur 8 laissés lisibles (`allows`)       | 0 sur 8                                                   |
| C10 : profil Windows d'un autre compte quand Bird ne sait pas nommer celui de la personne  | accepté                                            | refusé                                                    |

## Chiffres

| Contrôle                                                   | Avant                     | Après                                    |
| ---------------------------------------------------------- | ------------------------- | ---------------------------------------- |
| `tests/security/` (preuves de l'audit)                     | 22 réussies, 21 ouvertes  | 24 réussies, 19 ouvertes (lots 2 à 5, 8) |
| `tests/test_local_folders.py`                              | 44 tests                  | 50 tests                                 |
| `pytest -q`                                                | 3 554 réussis             | 3 966 réussis (avec la production)       |
| `node --test tests/js/*.mjs`                               | 183 réussis               | 211 réussis                              |
| `scripts/trigger_bench.py`                                 | 5 012 / 5 012 (production) | 5 012 / 5 012                            |
| e2e `local_folders` (FR/EN, clair/sombre, 360 et 1280 px)  | 8 configurations          | 8 configurations, 0 erreur de page       |
| e2e `bird_local` (appairage en un clic, dossiers, tour)    | 4 configurations          | 4 configurations                         |
| e2e `local_reflexion`                                      | 4 configurations          | 4 configurations                         |
| Poids statique (hors polices, vendor, démo)                | 1 913 023 octets          | 1 915 124 (+2,1 kB) ; 1 999 631 fusionné |

Le chat hébergé sans Bird local ne change pas : hors fichiers `local*`/`folders*`, seuls les trois messages
`pair_*` de `app.js`/`i18n.js` diffèrent de la production.

## Limites connues

- Le lien d'appairage passe par la ligne de commande du navigateur (`bird open`, installeur) : lisible un instant par
  un autre compte de la même machine.
- `*.key` reste fermé dans un dossier préparé : une présentation Keynote (`.key`) le sera aussi tant que l'outil de
  fichiers ne regarde pas le contenu.
- Sous WSL avec plusieurs comptes Windows et un nom d'utilisateur différent, les dossiers Windows sont refusés tant
  que `USERPROFILE` n'est pas transmis à WSL.
- 19 preuves de l'audit restent ouvertes (C1, C2, C8 : lot 2 ; C4 : lot 3 ; C5 : lot 4 ; C6 : lot 5 ; C12 : lot 8).
