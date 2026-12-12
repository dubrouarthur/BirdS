# La voix de Bird dans le moteur (image de l'Atelier)

Fichiers **générés** par `birds/engine/voice.py` (`.venv/bin/python -m birds.engine.voice --write-image`) ; un test
(`tests/test_engine_voice.py`) échoue s'ils ne correspondent plus au code. Ne pas les éditer à la main.

| Fichier | Dans l'image | Rôle |
|---|---|---|
| `settings.bird.json` | fusionné dans les réglages **System** du moteur (`/etc/bird-engine/settings.json`, variable du chemin des réglages système) | Seulement les compétences de Bird (dossier de la session `~/.bird/skills`, aucune du projet, du paquet ni d'une extension), pas de mémoire ni de compétence écrite par le moteur lui-même, aucun fichier de contexte de l'espace de travail, pas de suggestions de suite du moteur (Bird a les siennes), pas de télémétrie. |
| `identity.md` | `/etc/bird-engine/identity.md`, chemin donné par le lanceur à la variable d'identité du moteur (`QWEN_SYSTEM_IDENTITY_MD` dans la source amont, `packages/core/src/core/prompts.ts` ; renommée par le rebaptême M5) | **Secours seulement** : remplace la phrase d'identité du prompt par défaut si un démarrage oublie `--system-prompt`. Le lanceur ne pose **jamais** la variable du prompt système complet (`QWEN_SYSTEM_MD` amont) : réglée à `1`, elle lirait `.qwen/system.md` dans l'espace de travail. |

Pour chaque tour, le pilote :

1. compose le prompt : `voice.compose(mode, lang, model=…, tools=<noms offerts>, web=<on|off-person|off-admin>,
   date_line=backends.date_line(lang, now), studio=<StudioRun ou None>)` et le passe par `voice.args(prompt)`
   (`--system-prompt`, un argument et non un fichier de l'espace de travail) ;
2. écrit les compétences du tour : `skills.materialize(<HOME du moteur>/.bird/skills, mode, lang, tools=…)` ;
3. lit l'état « Accès à internet » de la machine (interrupteurs du lot Atelier) : coupé, le moteur n'a ni
   recherche web ni lecture de page, et le prompt dit pourquoi.

La réponse du moteur passe ensuite par la porte de sortie de Bird (`brandguard`, `voice.leaks`, `selfcheck`).
