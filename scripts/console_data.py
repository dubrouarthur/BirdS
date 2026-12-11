"""Training examples of the console of Bird's remote computer (``run_command``, birds/console_schemas.py,
docs/RUNNER.md § La console).

``records`` builds, for scripts/build_tools_mix.py, task « tool_call_extra »: the main model's own FIRST command on a
turn whose words call for the console, the message as the app sends it (« [Fichier joint : …] »), the tool block as
the harness offers it on such a turn (the trained tools + ``run_command``). Every example is one the harness would
really offer the tool on (``turnchecks.console_wanted``) and a call it would accept (``guard.validate_args``); the
command only names files the message brings. The templates are worded apart from the bench
(scripts/bench_console.py), whose phrases never reach train; held-out templates go to eval. A question ABOUT a
command needs no example here: the tool is not in its block."""

from __future__ import annotations

import hashlib
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import guard, turnchecks  # noqa: E402
from birds.harness import router as R  # noqa: E402

ZIPS = ["archives.zip", "photos-2026.zip", "export.zip", "dossier-client.zip", "factures.zip"]
CSVS = ["ventes.csv", "clients.csv", "export.csv", "mesures.csv", "journal.csv"]
LOGS = ["serveur.log", "app.log", "erreurs.txt", "sortie.log"]
PDFS = ["rapport.pdf", "contrat.pdf", "devis.pdf", "bail.pdf"]
DBS = ["base.db", "stock.sqlite", "contacts.db"]
HTMLS = ["index.html", "accueil.html", "page.html"]
CSRC = ["main.c", "calcul.c", "tri.c"]
PROJECTS = ["projet.zip", "app.zip", "site-vitrine.zip"]
NOFILE = [""]  # the message brings no file: the work starts in the empty working folder
WORDS = ["ERROR", "timeout", "Paris", "refusé", "TODO", "404"]

# (template id, lang, words with {f} {w}, files: a callable of the rng, the first command with {f} {w})
YES = [
    ("cs_unzip_fr", "fr", "décompresse {f} et montre-moi ce qu'il y a dedans", ZIPS, "unzip -o {f} && ls -l"),
    ("cs_unzip_list", "fr", "dans ta console, regarde le contenu de {f} sans l'extraire", ZIPS, "unzip -l {f}"),
    ("cs_unzip_en", "en", "unzip {f} and tell me which files it holds", ZIPS, "unzip -o {f} && ls -l"),
    ("cs_wc_fr", "fr", "dans ta console, compte les lignes de {f}", CSVS, "wc -l {f}"),
    ("cs_wc_cmd", "fr", "lance `wc -l {f}` et donne-moi le résultat", CSVS, "wc -l {f}"),
    ("cs_wc_en", "en", "in your console, count the lines of {f}", CSVS, "wc -l {f}"),
    ("cs_head_fr", "fr", "avec ta console, affiche les cinq premières lignes de {f}", CSVS, "head -5 {f}"),
    ("cs_head_en", "en", "use the shell to show the first five lines of {f}", CSVS, "head -5 {f}"),
    ("cs_grep_fr", "fr", "dans le terminal, cherche « {w} » dans {f} et compte les lignes", LOGS, "grep -c '{w}' {f}"),
    ("cs_grep_cmd", "fr", "exécute la commande grep -n '{w}' {f}", LOGS, "grep -n '{w}' {f}"),
    ("cs_grep_en", "en", "run `grep -c '{w}' {f}` for me", LOGS, "grep -c '{w}' {f}"),
    ("cs_tail_fr", "fr", "ouvre ta console et montre la fin de {f}", LOGS, "tail -20 {f}"),
    ("cs_ls_fr", "fr", "liste les fichiers du dossier de travail avec leur taille", CSVS, "ls -l"),
    ("cs_ls_en", "en", "in the terminal, list the files of the working folder", CSVS, "ls -l"),
    ("cs_pdfinfo_fr", "fr", "lance pdfinfo sur {f}", PDFS, "pdfinfo {f}"),
    ("cs_pdfinfo_en", "en", "run `pdfinfo {f}` and tell me the page count", PDFS, "pdfinfo {f}"),
    ("cs_file_fr", "fr", "dans ta console, vérifie le vrai type de {f}", PDFS, "file {f}"),
    ("cs_sqlite_fr", "fr", "exécute `sqlite3 {f} .tables` pour voir les tables", DBS, "sqlite3 {f} .tables"),
    ("cs_sqlite_en", "en", "use the shell: which tables does {f} have?", DBS, "sqlite3 {f} .tables"),
    ("cs_sort_fr", "fr", "en ligne de commande, trie {f} et enlève les doublons", CSVS, "sort -u {f} > {f}.trie && wc -l {f}.trie"),
    ("cs_sha_fr", "fr", "dans ta console, calcule l'empreinte sha256 de {f}", ZIPS, "sha256sum {f}"),
    ("cs_du_en", "en", "with bash, show the size of each file here", ZIPS, "du -h *"),
    # v5 (10/12/2026): real work on the computer: a project built and tested, a local server, a package
    ("cs_ts_fr", "fr", "crée un petit projet TypeScript avec une fonction d'addition, puis compile-le", NOFILE,
     "mkdir -p calc/src && cd calc && npm init -y > /dev/null && ls -la"),
    ("cs_ts_en", "en", "set up a small TypeScript project with an add function and build it", NOFILE,
     "mkdir -p calc/src && cd calc && npm init -y > /dev/null && ls -la"),
    ("cs_pytest_fr", "fr", "écris un module Python de calcul de TVA avec ses tests unitaires, puis lance pytest", NOFILE,
     "mkdir -p tva && cat > tva/calcul.py <<'EOF'\ndef ttc(ht, taux=0.2):\n    return round(ht * (1 + taux), 2)\nEOF\nls tva"),
    ("cs_pytest_en", "en", "write a small Python module with unit tests and run pytest on it", NOFILE,
     "mkdir -p mathx && cat > mathx/ops.py <<'EOF'\ndef mean(xs):\n    return sum(xs) / len(xs)\nEOF\nls mathx"),
    ("cs_server_fr", "fr", "démarre un petit serveur web local pour {f} et vérifie que la page répond", HTMLS,
     "(python3 -m http.server 8000 > /dev/null 2>&1 &) && sleep 1 && "
     "curl -sS -o /dev/null -w '%{{http_code}}\\n' http://127.0.0.1:8000/{f}"),
    ("cs_server_en", "en", "serve {f} on a local web server and check that the page loads", HTMLS,
     "(python3 -m http.server 8000 > /dev/null 2>&1 &) && sleep 1 && curl -sS http://127.0.0.1:8000/{f} | head -20"),
    ("cs_gcc_fr", "fr", "lance gcc sur {f} puis exécute le programme obtenu", CSRC, "gcc -O2 -Wall -o prog {f} && ./prog"),
    ("cs_gcc_en", "en", "run gcc on {f}, then run the program it builds", CSRC, "gcc -O2 -Wall -o prog {f} && ./prog"),
    ("cs_npmtest_fr", "fr", "dézippe {f} et lance npm test dans le projet", PROJECTS, "unzip -o {f} && ls -la"),
    ("cs_pip_fr", "fr", "fais un pip install python-slugify et vérifie qu'il s'importe", NOFILE,
     "pip install python-slugify && python3 -c 'import slugify; print(slugify.__version__)'"),
]  # fmt: skip
_TAIL = {"fr": ["", "", " stp", ", merci"], "en": ["", "", " please", ", thanks"]}
_NOTE = {"fr": "Fichier joint", "en": "Attached file"}  # the app's own note (birds/web/backends.py)


def _native(text, lang, files, command, mod, rid) -> dict:
    from birds.console_schemas import CONSOLE_SCHEMAS

    tools = mod.BIRD_TOOLS + list(CONSOLE_SCHEMAS)
    user = text + ("\n\n" + "\n".join(f"[{_NOTE[lang]} : pieces-jointes/{f}]" for f in files) if files else "")
    call = {"name": "run_command", "arguments": {"command": command}}
    msgs = [{"role": "system", "content": mod.DEFAULT_SYSTEM[lang]}, {"role": "user", "content": user},
            {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": call}]}]
    return {"id": rid, "source": mod.SOURCE, "license": mod.LICENSE, "lang": lang, "task": "tool_call_extra",
            "thinking": False, "tools": tools, "messages": msgs}  # fmt: skip


def records(mod, seed: int = 0, per_template: int = 5, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}; ``mod`` is scripts/build_tools_mix (its constants)."""
    import bench_console as BC

    from birds.tools import PRODUCT_TOOL_NAMES

    rng = random.Random(f"{seed}-console")
    held = {t[0] for t in YES
            if int(hashlib.sha1(f"{seed}{t[0]}".encode()).hexdigest(), 16) % 1000 < heldout_share * 1000 * 2}
    bench = {R.fold(q) for q in (*BC.CONSOLE_YES, *BC.CONSOLE_NO)}
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    for tid, lang, tpl, pool, cmd in YES:
        split = "eval" if tid in held else "train"
        for _ in range(per_template):
            f, w = rng.choice(pool), rng.choice(WORDS)
            text = tpl.format(f=f, w=w) + rng.choice(_TAIL[lang])
            command = cmd.format(f=f, w=w)
            key = R.fold(text)
            if key in seen or key in bench or not turnchecks.console_wanted(text):
                continue  # never a turn the harness would not offer the console on
            if guard.validate_args("run_command", {"command": command}, PRODUCT_TOOL_NAMES)[1] is not None:
                continue
            seen.add(key)
            n = len(out[split])
            out[split].append({**_native(text, lang, [f] if f else [], command, mod, f"{mod.SOURCE}-{split}-cs{n:06d}"),
                               "template": tid})  # fmt: skip
    return out
