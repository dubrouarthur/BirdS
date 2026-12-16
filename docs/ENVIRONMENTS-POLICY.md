# Politiques d'environnement, côté serveur (`birds/workshop`)

*11/12/2026. Décision : `docs/audit/2026-12-11/env-DECISION.md`. Socle déjà livré : `docs/ENVIRONMENTS.md`
(`birds/envs` : les intégrés, le choix d'un projet, la couture de routage, le panneau Session). Ce document décrit le
lot suivant : les politiques **nommées** d'un compte, le **résolveur** d'un tour, le **cycle de vie** des machines
« Atelier ». Tout est écrit et testé ; **rien n'est branché** dans le serveur (liste exacte à la fin) et **rien n'a
été créé sur Railway**.*

Un environnement est une **politique enregistrée**, jamais une machine.

- **« Calcul »** : le Bird Runner partagé d'aujourd'hui (`BIRD_RUNNER_URL` / `BIRD_RUNNER_TOKEN`), sans réseau.
- **« Atelier »** : une machine isolée par compte + projet, **même contrat HTTP** que le Bird Runner
  (`deploy/runner/runner.py` : `/v1/exec`, `/v1/files`, `/v1/file`, `/v1/bg`, `/v1/check-page`, `/healthz`), un
  jeton par machine. C'est le seul niveau où les paquets s'installent, à travers la passerelle de paquets du runner.
- La boucle de travail reste sur le serveur web : ce paquet dit seulement **où** un appel s'exécute et **sous quelle
  politique**.

## 1. La politique (`birds/workshop/policy.py`)

```
Policy { id        "env_<16 hex>"
         name      1 à 40 caractères
         level     calcul | atelier
         network   none | packages | hosts        (packages : npm et PyPI ; hosts : paquets + hôtes listés)
         hosts     ≤ 10 noms DNS exacts, publics, en minuscules
         variables ≤ 20, NOM=valeur, non secrètes, valeur ≤ 500 caractères
         setup     script ≤ 4 000 caractères, niveau atelier seulement
         scope     account | project (+ la clé serveur du projet)
         default   la politique du compte quand un projet n'a pas la sienne }
```

Refusé à la validation (codes stables de `EnvError`, la page les met en mots) :

| Règle | Codes |
|---|---|
| Hôte : joker, adresse IP sous toutes ses écritures, port, schéma, chemin, majuscules, un seul label, réseau privé | `host_wildcard`, `host_ip`, `host_port_or_ip`, `host_not_a_name`, `host_case`, `host_invalid`, `host_private`, `host_too_many`, `host_missing` |
| Variable dont le **nom** annonce une clé, ou qui pilote le runner, Bird, un proxy, la chaîne d'outils | `variable_secret`, `variable_reserved`, `variable_name` |
| Variable dont la **valeur** ressemble à une clé : formats connus (`sk-…`, `ghp_…`, `AKIA…`, `xoxb-…`), jeton signé, mot de passe dans une adresse, `Bearer …`, clé privée, suite aléatoire de 32 caractères et plus | `variable_secret_value` (le message ne répète jamais la valeur) |
| Réseau ou script sur « Calcul » (le verrou : paquets, hôtes et script n'existent que là où une seule personne a sa machine) | `network_needs_atelier`, `setup_needs_atelier` |
| Clé dans le script de préparation | `setup_secret` |
| Tailles, portée, champs inconnus (`image`, `secrets`… : rien n'est gardé « pour plus tard ») | `variable_too_many`, `variable_value`, `setup_invalid`, `name_invalid`, `record_too_large`, `scope_invalid`, `project_required`, `default_invalid`, `policy_unknown`, `policy_invalid`, `id_invalid`, `level_invalid` |

Les règles d'hôte, de nom de variable, de script et de nom sont **celles de `birds/envs/model.py`** (une seule
définition). Une ligne stockée est revalidée à chaque lecture (`read_stored`) : une ligne devenue invalide ou
retouchée à la main est ignorée, jamais élargie. `repr(Policy)` ne porte que des noms.
`pick(politiques, projet, atelier=)` : la politique du projet, sinon celle par défaut du compte, sinon l'intégré.
`to_environment(p)` rend l'objet de `birds/envs` (route, instantané).

## 2. Le stockage (`birds/workshop/store.py`, `deploy/supabase/migrations/0022_environments.sql`)

Mêmes conventions que `0016` à `0020` : schéma privé `bird`, **RLS activée et aucune politique**, `revoke all` pour
`public`, `anon`, `authenticated`, un seul point d'entrée `public.bird_environments(op, owner, args)`
(`security definer`, `search_path` vide), exécutable par `service_role` seul. Idempotente. **Non appliquée.**

| Table | Contenu |
|---|---|
| `bird.environments` | les politiques d'un compte (20 au plus, une seule par défaut, une seule par projet). Les contraintes de la table répètent le verrou : `level = 'atelier' or (network = 'none' and setup = '')`. Cascade à la suppression du compte. |
| `bird.environment_machines` | une ligne par compte + projet : état (`preparing`, `ready`, `stored`, `unavailable`), identifiant et adresse de la machine, nonce, empreinte de la politique, échecs, prochaine tentative, dernière utilisation. **Aucun secret** : le jeton d'une machine est dérivé de la clé du serveur et du nonce. Le projet y est nommé par une empreinte à clé (`ws`), jamais par sa capacité. |

Opérations : `list`, `save`, `delete` ; `machine_get`, `machine_claim` (atomique : plafond par compte, plafond de la
flotte et « quelqu'un la prépare déjà » décidés en une instruction), `machine_update` (comparer-et-écrire sur le
nonce : le perdant d'une course n'écrase jamais le gagnant ; une ligne rangée ou en échec ne redevient vivante que par
`machine_claim`), `machine_touch`, `machine_delete` (avec `nonce` : seulement la ligne observée), `machine_list`,
`machine_idle` (tous les comptes : le ramasseur). `MemoryStore` tient le même contrat en mémoire ; les tests font
tourner **le même scénario** sur la mémoire et, quand un Postgres jetable est offert (`BIRD_TEST_PG`), sur la vraie
fonction SQL.

## 3. Le résolveur (`birds/workshop/resolver.py`)

```python
res = resolver.resolve(cfg, owner=who, project_key=key, policy=pol, needs=resolver.Needs.of_command(cmd),
                       manager=atelier_manager, atelier_open=route.allowed("BIRD_ATELIER", owner=is_owner))
res.level, res.url, res.token_var, res.policy, res.fallback, res.refusal
runner.execute(res.routed(cfg), …)          # le client du runner, inchangé
```

`token_var` est le **nom** de la variable d'où vient le jeton (`BIRD_RUNNER_TOKEN` pour Calcul, `RUNNER_TOKEN` de la
machine pour Atelier) ; la valeur n'apparaît dans aucun `repr`. **Le résolveur ne lève jamais** : dès que l'Atelier
manque, le tour s'exécute en Calcul, sans paquets, et `fallback` dit pourquoi.

| `fallback` | Quand |
|---|---|
| `atelier_off` | flotte non configurée, ou interrupteur fermé pour ce compte |
| `not_account` | visiteur, ou pas de projet |
| `atelier_preparing` | la machine démarre ; le tour n'attend pas plus de 25 s, l'appel suivant la retrouve |
| `atelier_queued` | plafond du compte ou de la flotte atteint |
| `atelier_unavailable` | création refusée, base injoignable, machine en échec, toute erreur |

**Installation demandée sur Calcul** : au lieu d'un échec réseau illisible, une `Refusal` qui nomme le niveau.
`install_request(commande)` lit la **commande que le harnais va exécuter** (pip, uv, poetry, npm, npx, pnpm, yarn,
bun, apt…) ; il ne lit jamais le message de la personne et ne choisit aucun outil : le modèle a décidé, le harnais
refuse clairement ce qui ne peut pas réussir.

| Code | Phrase (FR) |
|---|---|
| `install_needs_atelier` | « L'installation de paquets (pip) n'est pas possible dans l'environnement « Calcul », qui travaille sans réseau. Elle demande un environnement de niveau « Atelier ». Passez ce projet au niveau « Atelier », puis relancez. » |
| `install_needs_project` | Atelier demande un compte et un projet |
| `install_atelier_full_account` | les 2 Atelier du compte (`BIRD_ATELIER_CAP`) sont en service sur d'autres projets : en ranger un depuis le panneau Session, ou attendre le rangement après inactivité |
| `install_atelier_full_fleet` | tous les Atelier de Bird (`BIRD_ATELIER_FLEET_CAP`, réserve chaude comprise) sont occupés : réessayer dans quelques minutes |
| `install_atelier_unavailable` | Atelier demandé mais momentanément indisponible |
| `install_atelier_preparing` | Atelier en préparation : relancer dans un instant |
| `install_needs_consent` | sur Atelier, mais la politique n'a pas ouvert les paquets : la personne autorise |
| `install_system` | paquets système (apt…) : jamais proposés |

Chaque phrase existe en français et en anglais (« Workshop », « Compute ») ; `Refusal.tool_result()` donne au modèle
un résultat d'outil structuré (`error`, `needs_level`, `managers`, `ran: false`). Aucune phrase ne dit où ni sur quoi
le code s'exécute (testé).

## 4. Le cycle de vie des machines (`birds/workshop/lifecycle.py`)

| Verbe | Effet |
|---|---|
| `ensure(owner, projet, politique)` | trouve ou crée la machine, attente bornée ; rend `ready` (adresse + jeton), `preparing`, `queued` ou `unavailable` ; ne lève jamais |
| `sleep(owner, projet)` | range : la machine disparaît, la ligne dit `stored` ; le projet est reconstruit depuis son historique à la commande suivante |
| `destroy(owner, projet)` · `destroy_account(owner)` | machine et ligne supprimées (« Repartir à neuf », suppression du compte) |
| `reap()` | range tout ce qui est inactif depuis le délai (30 min par défaut), et ce qui est resté en préparation trop longtemps |
| `peek(owner, projet)` · `registry()` | ce qui existe, sans rien créer : c'est ce que reçoit le panneau Session (`route.Workspaces`) |

- **Un jeton par machine**, dérivé (HMAC de la clé du serveur, de la clé du projet et du nonce de la réservation),
  remis une fois à la machine comme sa variable `RUNNER_TOKEN`, stocké nulle part. Une nouvelle machine = un nouveau
  jeton ; le jeton d'une machine n'ouvre aucune autre.
- **Plafonds** : par compte (2), flotte (40) ; au-delà : `queued`, le tour s'exécute en Calcul.
- **Échecs** : attente croissante (30 s, 60 s, 120 s… 15 min au plus) sans redemander au fournisseur entre-temps.
- **Politique modifiée** (niveau, réseau, variables, script) : nouvelle machine. Un simple renommage : la même.
- **Machine rangée par le fournisseur** : le `/healthz` ne répond plus, une nouvelle est préparée.
- **Machine qui répond mais n'isole pas** (revue du 11/12/2026) : une machine n'est « prête » que si son `/healthz`
  dit `ready: true`, `network: "isolated"` et `sessions: "separated"` (`lifecycle.serving`). Un runner qui refuse
  toute exécution, ou dont le réseau est ouvert, reste « en préparation » : le tour passe en « Calcul ».
- **Machine créée mais non enregistrée** (base injoignable juste après la création) : elle est détruite aussitôt.
- **Plafond atteint** : avant de répondre « en attente d'une place », les machines inactives du compte (ou de tous
  les comptes pour le plafond global) sont rangées, puis la demande est refaite une fois. Le plafond ne dépend donc
  plus de l'appel planifié de `reap()`.
- **Maintien** : pendant l'usage, un signal au fournisseur toutes les 10 minutes.
- La machine ne reçoit **aucun secret de Bird** : les réglages du runner et son propre jeton.

Le fournisseur est derrière l'interface `Driver` (`create`, `status`, `start`, `keepalive`, `destroy`).
`FakeDriver` sert les tests. `birds/workshop/railway.py` est le pilote Railway : **écrit d'après la documentation,
jamais exécuté**. Son en-tête sépare ce qui est documenté (mutation `sandboxCreate`, `publicDomains`, `resources`,
interrogation de `sandbox(environmentId, id)`, `POST /api/v1/shell-sessions`, `POST <passerelle>/http/exec`, délai
d'inactivité) de ce qui ne l'est pas — rassemblé dans `railway.FIELDS`, un seul endroit à corriger après l'essai sur
une vraie machine : noms des champs pour le mode réseau, le délai, les variables et le point de reprise, nom de la
mutation de destruction, champs de la réponse de session. Il refuse d'être construit pour le projet de production de
Bird et lit son jeton par nom de variable.

## 5. Ce que reçoit le panneau Session (`birds/workshop/facts.py`)

`session_facts(resolution | policy, lang)` → `name`, `level`, `level_name`, `serving` (ce qui sert vraiment ce
tour), `place`, `network` (appliqué à ce tour + `saved`), `variables` (**noms seulement**), `setup.present`,
`packages`, `state`, `fallback`, `note` (la phrase honnête du repli, FR / EN). Jamais : une valeur, le script, une
adresse, un jeton, un identifiant de machine, un fournisseur.

## 6. Variables

| Variable | Rôle |
|---|---|
| `BIRD_ATELIER` | `0` / `owner` / `1` : qui reçoit l'Atelier (défaut `0`) ; `1` = **tous les comptes connectés**, jamais un visiteur sans compte (`resolver.atelier_open`) |
| `BIRD_ATELIER_RAILWAY_TOKEN` | jeton de projet de l'environnement Railway qui ne contient **que** les machines (secret, jamais dans un fichier) |
| `BIRD_ATELIER_RAILWAY_ENVIRONMENT` | identifiant de cet environnement |
| `BIRD_ATELIER_CHECKPOINT` | nom du point de reprise (machine dorée, `scripts/atelier_golden.py`) dont démarrent les machines |
| `BIRD_ATELIER_REGION` | région d'une machine créée sans point de reprise (défaut `europe-west4-drams3a`) ; avec un point de reprise, celle de sa capture |
| `BIRD_ATELIER_CAP` | machines vivantes par compte (défaut 2) |
| `BIRD_ATELIER_FLEET_CAP` | machines vivantes au total (défaut 40) |
| `BIRD_ATELIER_IDLE_MIN` | minutes d'inactivité avant rangement (défaut 30, de 1 à 120) |
| `BIRD_ATELIER_POOL` | machines démarrées d'avance et attribuées à personne (réserve chaude, défaut 0 : coupée ; à n'activer qu'avec la passe planifiée `scripts/atelier_reap.py`, seule à la remplir) ; elles comptent dans le plafond de la flotte |
| `BIRD_ATELIER_MEMORY_GB` | plafond de mémoire d'une machine (défaut 4, de 1 à 8 : le maximum de l'offre) ; facturé à l'usage réel |
| `BIRD_ATELIER_MAX` | `1` active pour les comptes Max vérifiés les VM à la demande de 8 Go et quatre tâches simultanées. Désactivé par défaut. |

`workshop.build(settings)` rend le gestionnaire, ou `None` (interrupteur à 0, pas de base, pas de clé, pas de
flotte) : `None` n'est pas une erreur, tout s'exécute alors en Calcul.

## 7. Branchements à faire (aucun n'est fait)

1. `birds/web/server.py`, avant `session_web.register(...)` (l. 2687) : `atelier = workshop.build(s)` puis passer
   `workspaces=atelier.registry() if atelier else None` à `session_web.register`.
2. `birds/web/session_web.py`, route de l'instantané (l. 92–98) : après `env = …`, lire
   `workshop.store.list_policies(db, who(request))`, `policy.pick(…)`, et joindre
   `facts.session_facts(resolution)` au bloc `environment`.
3. `birds/web/codegit_tools.py`, `run_command` (l. 984) et `upload` (l. 968) : avant `runner.execute`,
   `res = resolver.resolve(cfg, owner=…, project_key=…, policy=…, needs=Needs.of_command(command), manager=…)` ;
   si `res.refusal` : rendre `res.refusal.tool_result(lang)` sans exécuter ; sinon remplacer `cfg` par
   `res.routed(cfg)` dans `put_file` / `execute`, et dériver la session par `route.session_for`.
4. `birds/harness/tools/actions.py`, `_runner_run` (l. 523) : même refus pour une commande sans projet
   (`install_needs_project`).
5. `birds/web/accounts.py`, `delete` : `atelier.destroy_account(f"user:{member.id}")` **avant**
   `bird_forget` (après, plus personne ne connaît les machines). **Fait le 16 décembre 2026** (`_destroy_machines`,
   borné à 25 s, n'empêche jamais la suppression du compte).
6. Un appel planifié de `atelier.reap()` (toutes les 5 minutes). **Non branché** : `scripts/atelier_reap.py` fait une
   passe et sort (une ligne JSON), à lancer par un planificateur externe ; le site ne garde aucun fil d'arrière-plan.
   Tant qu'il n'est pas planifié, une machine inactive n'est rangée qu'au passage suivant du compte, et la réserve
   chaude reste coupée (défaut 0).
7. `birds/web/settings.py` : déclarer les variables du § 6. `docs/MIGRATIONS_PENDING.md` : ajouter `0022`.
8. Routes d'écriture des politiques (`POST /api/env/prepare` puis `/save`, carte signée comme
   `birds/envs/model.prepare`) appelant `store.save_policy` : **le modèle n'a aucun outil qui écrit une politique**.

## 8. Ce qui n'est PAS fait

- Aucun branchement (§ 7) ; aucune route ; aucune feuille de réglages ; pas de capture (rien de visible n'est livré).
- Le pilote Railway n'a jamais parlé à Railway : les noms de `railway.FIELDS` sont à confirmer par un essai dans un
  projet séparé et vide. Aucun service, aucune machine, aucun jeton n'a été créé.
- Le runner dans la machine : l'image ou le point de reprise « outils », le pare-feu de la machine, les variables et
  le réseau par appel (`hosts`) relèvent du runner v11 ; les hôtes autorisés sont validés et stockés, **pas encore
  appliqués**.
- Le script de préparation est stocké et validé, pas encore exécuté à la création d'une machine.
- La migration `0022` n'est appliquée nulle part en production.

## 9. Tests

`tests/test_workshop.py` : validation (hôtes, noms et valeurs de variables, verrou, tailles, portée), contrat du
stockage sur mémoire et sur Postgres réel, attentes RLS (rôles clients refusés, aucune politique, contraintes de la
table), cycle de vie sur le faux pilote (course à deux, démarrage lent, échecs, plafonds, machine disparue, politique
modifiée, rangement, inactivité, jeton jamais journalisé), tous les replis du résolveur, les refus d'installation,
les faits du panneau, le pilote Railway sur transport simulé.
