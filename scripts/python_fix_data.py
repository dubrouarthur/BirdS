"""Training examples of run → observe → fix on Bird's computer (``run_python``, birds/harness/pyfix.py, docs/RUNNER.md
« Environnement de code »). Generator: this script (templates written for Bird, Apache-2.0, no external model, no
third-party data).

``records`` builds, for scripts/build_tools_mix.py, task « python_fix »: whole tool-loop traces in the record format
(birds/schema.py) where

1. the person asks for a result Python gives (FR or EN), sometimes with a CSV attached, or pastes a program to fix;
2. Bird calls ``run_python`` with a first program that has the mistake small models make (a missing import, a column
   name guessed, a variable of an earlier call, a decimal comma, ``df.append``, a syntax slip…);
3. the tool message is what the harness REALLY returns: the program is run here, for real, in a fresh ``python -I``
   in an empty temporary folder with the attached file (no network is ever needed), and the failure goes through
   the same ``pyfix.preflight`` / ``pyfix.diagnose`` / ``pyfix.result_text`` as in production, wrapped as external
   data like every tool result (guard.wrap_untrusted);
4. Bird calls ``run_python`` again with the WHOLE corrected program (the label the model learns: read the located
   error and the hint, fix the cause, run again);
5. the tool message is the real output of the fix, and the answer states the result from it in one or two
   sentences (every figure in the answer is printed by the fix: checked below).

A pasted program (« corrige-le ») carries the harness's note (turnchecks.VERIFY_NOTE) exactly when
``turnchecks.verify_wanted`` would add it. Templates are worded apart from the fixed sets (scripts/python_fix_eval.py,
scripts/bench_python_verify.py: their programs and sentences never reach train); held-out templates go to eval.
"""

from __future__ import annotations

import hashlib
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import guard, pyfix, turnchecks  # noqa: E402
from birds.harness import router as R  # noqa: E402

TASK = "python_fix"
GENERATOR = "scripts/python_fix_data.py (Bird templates, programs executed locally; Apache-2.0)"

# a CSV the person attached, by kind: (header row, rows) — made up here, no third-party data
SALES = ("Ville;Trimestre;Chiffre", [("Lyon", "T1", "1840"), ("Lille", "T1", "1320"), ("Lyon", "T2", "2010"),
                                     ("Lille", "T2", "1475"), ("Nantes", "T1", "990"), ("Nantes", "T2", "1105")])  # fmt: skip
GRADES = ("Prénom,Matière,Note", [("Inès", "maths", "16"), ("Hugo", "maths", "11"), ("Inès", "histoire", "14"),
                                  ("Hugo", "histoire", "13"), ("Léa", "maths", "18"), ("Léa", "histoire", "12")])  # fmt: skip
TEMPS = ("Date;Température (°C)", [("2026-07-01", "24,5"), ("2026-07-02", "27,0"), ("2026-07-03", "29,5"),
                                   ("2026-07-04", "26,0")])  # fmt: skip  (a French export: « ; » and decimal comma)


def _csv(spec, sep=None) -> str:
    head, rows = spec
    s = sep or (";" if ";" in head else ",")
    return head + "\n" + "\n".join(s.join(r) for r in rows) + "\n"


# (template id, lang, ask (may hold {f}), file name or None, file content, first program, fixed program,
#  answer template ({out} = the fix's last printed line), pasted: the ask carries the first program)
TEMPLATES = [
    ("pf_groupby_sep", "fr", "quel est le chiffre total par ville dans {f} ?", "chiffres.csv", _csv(SALES),
     "import pandas as pd\ndf = pd.read_csv('chiffres.csv')\nprint(df.groupby('ville')['chiffre'].sum())",
     "import pandas as pd\ndf = pd.read_csv('chiffres.csv', sep=';')\nt = df.groupby('Ville')['Chiffre'].sum()\n"
     "for ville, total in t.items():\n    print(ville, ':', total)", "Total par ville : {out_all}.", False),
    ("pf_groupby_sep_en", "en", "what is the total revenue per city in {f}?", "revenue.csv", _csv(SALES),
     "import pandas as pd\ndf = pd.read_csv('revenue.csv')\nprint(df.groupby('city')['revenue'].sum())",
     "import pandas as pd\ndf = pd.read_csv('revenue.csv', sep=';')\nt = df.groupby('Ville')['Chiffre'].sum()\n"
     "for city, total in t.items():\n    print(city, ':', total)", "Total per city: {out_all}.", False),
    ("pf_mean_cols", "fr", "fais la moyenne des notes par matière avec {f}", "notes_classe.csv", _csv(GRADES),
     "import pandas as pd\ndf = pd.read_csv('notes_classe.csv')\nprint(df.groupby('matiere')['note'].mean())",
     "import pandas as pd\ndf = pd.read_csv('notes_classe.csv')\nm = df.groupby('Matière')['Note'].mean().round(2)\n"
     "for matiere, moy in m.items():\n    print(matiere, ':', moy)", "Moyennes par matière : {out_all}.", False),
    ("pf_comma", "fr", "quelle est la température moyenne dans {f} ?", "releves.csv", _csv(TEMPS),
     "import pandas as pd\ndf = pd.read_csv('releves.csv', sep=';')\n"
     "print(round(df['Température (°C)'].astype(float).mean(), 2))",
     "import pandas as pd\ndf = pd.read_csv('releves.csv', sep=';', decimal=',')\n"
     "print(round(df['Température (°C)'].mean(), 2))", "La température moyenne est de {out} °C.", False),
    ("pf_path", "en", "how many rows does {f} have?", "orders.csv", _csv(SALES),
     "import pandas as pd\ndf = pd.read_csv('/mnt/data/orders.csv')\nprint(len(df))",
     "import pandas as pd\ndf = pd.read_csv('orders.csv', sep=';')\nprint(len(df))", "{f} has {out} rows.", False),
    ("pf_alias_np", "fr", "calcule la médiane et l'écart type de 3, 8, 13, 21 et 34", None, "",
     "vals = [3, 8, 13, 21, 34]\nprint(np.median(vals), round(np.std(vals), 2))",
     "import numpy as np\nvals = [3, 8, 13, 21, 34]\nprint(np.median(vals), round(np.std(vals), 2))",
     "Médiane et écart type : {out}.", False),
    ("pf_alias_math", "en", "how many ways to choose 6 numbers out of 49?", None, "",
     "print(math.comb(49, 6))", "import math\nprint(math.comb(49, 6))", "There are {out} combinations.", False),
    ("pf_previous", "fr", "reprends la liste des dépenses 120, 85, 240 et 60 et donne le total avec 20 % de TVA", None,
     "", "print(round(sum(depenses) * 1.2, 2))",
     "depenses = [120, 85, 240, 60]\nprint(round(sum(depenses) * 1.2, 2))", "Le total TTC est de {out} €.", False),
    ("pf_append", "en", "build a table of squares from 1 to 5 and print it", None, "",
     "import pandas as pd\ndf = pd.DataFrame(columns=['n', 'carre'])\nfor n in range(1, 6):\n"
     "    df = df.append({'n': n, 'carre': n * n}, ignore_index=True)\nprint(df.to_string(index=False))",
     "import pandas as pd\nrows = [{'n': n, 'square': n * n} for n in range(1, 6)]\ndf = pd.DataFrame(rows)\n"
     "print(df.to_string(index=False))", "Here is the table:\n{out_block}", False),
    ("pf_syntax", "fr", "simule 1 000 lancers d'une pièce (graine 7) et donne le nombre de piles", None, "",
     "import random\nrandom.seed(7)\npiles = sum(random.random() < 0.5 for _ in range(1000)\nprint(piles)",
     "import random\nrandom.seed(7)\npiles = sum(random.random() < 0.5 for _ in range(1000))\nprint(piles)",
     "Sur 1 000 lancers, la pièce tombe {out} fois sur pile.", False),
    ("pf_indent_en", "en", "list the leap years between 2000 and 2030", None, "",
     "for y in range(2000, 2031):\nif (y % 4 == 0 and y % 100 != 0) or y % 400 == 0:\n    print(y)",
     "years = [y for y in range(2000, 2031) if (y % 4 == 0 and y % 100 != 0) or y % 400 == 0]\nprint(years)",
     "The leap years are {out}.", False),
    ("pf_input", "fr", "convertis 72 °F en Celsius", None, "",
     "f = float(input('Fahrenheit ? '))\nprint(round((f - 32) * 5 / 9, 1))",
     "f = 72\nprint(round((f - 32) * 5 / 9, 1))", "72 °F font {out} °C.", False),
    ("pf_type", "en", "print the total of 3 items at 4.5 each with the text 'Total:'", None, "",
     "total = 3 * 4.5\nprint('Total: ' + total)", "total = 3 * 4.5\nprint('Total: ' + str(total))",
     "{out}", False),
    ("pf_zero", "fr", "moyenne des commandes au-dessus de 500 € parmi 120, 340 et 90", None, "",
     "cmd = [120, 340, 90]\ngrosses = [c for c in cmd if c > 500]\nprint(sum(grosses) / len(grosses))",
     "cmd = [120, 340, 90]\ngrosses = [c for c in cmd if c > 500]\n"
     "print(sum(grosses) / len(grosses) if grosses else 'aucune commande au-dessus de 500 €')",
     "Résultat : {out}.", False),
    ("pf_recursion_en", "en", "compute 2 to the power 10 with a recursive function", None, "",
     "def p(n):\n    return 2 * p(n - 1)\nprint(p(10))", "def p(n):\n    return 1 if n == 0 else 2 * p(n - 1)\nprint(p(10))",
     "2 to the power 10 is {out}.", False),
    ("pf_moved_np", "fr", "donne la moyenne de 4, 9 et 11 avec numpy, en entiers 32 bits", None, "",
     "import numpy as np\nv = np.array([4, 9, 11]).astype(np.int)\nprint(round(float(v.mean()), 2))",
     "import numpy as np\nv = np.array([4, 9, 11]).astype(np.int32)\nprint(round(float(v.mean()), 2))",
     "La moyenne vaut {out}.", False),
    # Keep useful recovery traces on a standard Python installation as well as on data-science runners.
    ("pf_csv_peak", "fr", "quel jour a-t-il fait le plus chaud dans {f} ?", "meteo.csv", _csv(TEMPS),
     "import csv\nrows = csv.DictReader(open('meteo.csv'), delimiter=';')\n"
     "print(max(rows, key=lambda r: float(r['Température (°C)']))['Date'])",
     "import csv\nrows = csv.DictReader(open('meteo.csv'), delimiter=';')\n"
     "print(max(rows, key=lambda r: float(r['Température (°C)'].replace(',', '.')))['Date'])",
     "La température la plus élevée a été relevée le {out}.", False),
    ("pf_csv_header", "en", "which city has the largest single sale in {f}?", "sales.csv", _csv(SALES),
     "import csv\nrows = csv.DictReader(open('sales.csv'))\nprint(max(rows, key=lambda r: int(r['Chiffre']))['Ville'])",
     "import csv\nrows = csv.DictReader(open('sales.csv'), delimiter=';')\n"
     "print(max(rows, key=lambda r: int(r['Chiffre']))['Ville'])",
     "The largest single sale was in {out}.", False),
    ("pf_decimal_tax", "fr", "calcule le prix TTC de 42,80 € avec une TVA de 5,5 %", None, "",
     "from decimal import Decimal\nprint(Decimal('42.80') * 1.055)",
     "from decimal import Decimal\nprint((Decimal('42.80') * Decimal('1.055')).quantize(Decimal('0.01')))",
     "Le prix TTC est de {out} €.", False),
    ("pf_iso_week", "en", "what ISO week contains 24/03/2027?", None, "",
     "from datetime import date\nprint(date.fromisoformat('24/03/2027').isocalendar().week)",
     "from datetime import datetime\nprint(datetime.strptime('24/03/2027', '%d/%m/%Y').isocalendar().week)",
     "That date falls in ISO week {out}.", False),
    ("pf_ship_date", "fr", "un colis part le 27 février 2028 et voyage 4 jours, quelle est la date d’arrivée ?", None, "",
     "from datetime import date\nprint(date(2028, 2, 27) + 4)",
     "from datetime import date, timedelta\nprint((date(2028, 2, 27) + timedelta(days=4)).strftime('%d/%m/%Y'))",
     "L’arrivée est prévue le {out}.", False),
    ("pf_csv_missing", "en", "total the recorded units in {f}, ignoring blank entries", "units.csv",
     "item,units\npen,32\npencil,\nbook,18\n",
     "import csv\nrows = csv.DictReader(open('units.csv'))\nprint(sum(int(r['units']) for r in rows))",
     "import csv\nrows = csv.DictReader(open('units.csv'))\nprint(sum(int(r['units']) for r in rows if r['units']))",
     "The nonblank entries total {out} units.", False),
    ("pf_median_missing", "fr", "médiane des délais 8, 3, absent, 7 et 12 jours en ignorant la mesure absente", None, "",
     "from statistics import median\nprint(median([8, 3, None, 7, 12]))",
     "from statistics import median\ndays = [8, 3, None, 7, 12]\nprint(median(x for x in days if x is not None))",
     "Le délai médian est de {out} jours.", False),
    ("pf_count_orders", "en", "count each size in this order: S, M, M, L, S, M", None, "",
     "counts = {}\nfor size in 'S M M L S M'.split():\n    counts[size] += 1\nprint(counts)",
     "from collections import Counter\nprint(dict(Counter('S M M L S M'.split())))",
     "The counts by size are {out}.", False),
    ("pf_first_month", "fr", "combien de jours compte février 2032 ?", None, "",
     "import calendar\nprint(calendar.monthrange(2032, 'février')[1])",
     "import calendar\nprint(calendar.monthrange(2032, 2)[1])",
     "Février 2032 compte {out} jours.", False),
    ("pf_duration", "en", "how many minutes elapsed from 08:35 to 11:10 on the same day?", None, "",
     "start, end = '08:35', '11:10'\nprint((end - start).total_seconds() // 60)",
     "from datetime import datetime\nstart, end = [datetime.strptime(t, '%H:%M') for t in ('08:35', '11:10')]\n"
     "print(int((end - start).total_seconds() // 60))",
     "The elapsed time is {out} minutes.", False),
    ("pf_pasted_fr", "fr", "ce programme plante, corrige-le :\n```python\n{code}\n```", None, "",
     "mots = ['banane', 'pomme', 'kiwi']\nmots = mots.sort()\nprint(mots[0])",
     "mots = ['banane', 'pomme', 'kiwi']\nmots.sort()\nprint(mots[0])",
     "`sort()` trie la liste sur place et renvoie None : il ne faut pas réaffecter. Corrigé, le programme affiche "
     "« {out} ».", True),
    ("pf_pasted_en", "en", "my code throws an error, please fix it\n```python\n{code}\n```", None, "",
     "prices = {'tea': 2.5, 'coffee': 3}\nprint(prices['Tea'] * 2)",
     "prices = {'tea': 2.5, 'coffee': 3}\nprint(prices['tea'] * 2)",
     "The key is 'tea' in lowercase; with that fix it prints {out}.", True),
    ("pf_pasted_bug_fr", "fr", "pourquoi mon total ne marche pas ? corrige\n```python\n{code}\n```", None, "",
     "total = 0\nfor x in ['5', '15', '25']:\n    total += x\nprint(total)",
     "total = 0\nfor x in ['5', '15', '25']:\n    total += int(x)\nprint(total)",
     "Les valeurs sont du texte : il faut les convertir avec `int(x)` avant de les ajouter. Le total est {out}.", True),
]  # fmt: skip
_TAIL = {"fr": ["", "", " stp", ", merci"], "en": ["", "", " please", ", thanks"]}
_NOTE = {"fr": "Fichier joint", "en": "Attached file"}


def execute(code: str, files: dict[str, str], timeout: float = 20.0) -> dict:
    """Run ``code`` as the runner does (a file named .bird_run.py run as the main program), in an empty temporary
    folder with ``files``, with an empty environment and no input: {stdout, stderr, exit_code, timed_out}."""
    with tempfile.TemporaryDirectory(prefix="bird_fix_") as tmp:
        for name, text in files.items():
            Path(tmp, name).write_text(text, encoding="utf-8")
        Path(tmp, pyfix.SCRIPT_NAMES[0]).write_text(code, encoding="utf-8")
        launch = ("import sys, traceback\nsys.argv = ['.bird_run.py']\nsrc = open('.bird_run.py', encoding='utf-8').read()\n"
                  "try:\n    exec(compile(src, '.bird_run.py', 'exec'), {'__name__': '__main__'})\n"
                  "except BaseException:\n    t, v, tb = sys.exc_info()\n    traceback.print_exception(t, v, tb.tb_next)\n"
                  "    sys.exit(1)\n")  # fmt: skip
        try:
            p = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", launch], cwd=tmp, capture_output=True,
                               text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                               env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": tmp, "MPLBACKEND": "Agg"})  # fmt: skip
        except subprocess.TimeoutExpired:
            return {"stdout": "", "stderr": "", "exit_code": -9, "timed_out": True}
        return {"stdout": p.stdout, "stderr": p.stderr, "exit_code": p.returncode, "timed_out": False}


def failed_text(code: str, got: dict, files: dict[str, Path]) -> str | None:
    """What run_python returns for this first run (birds/harness/tools/actions.run_python), or None if it ran."""
    pre = pyfix.preflight(code)
    if pre is not None:
        return "Not run: the program does not compile.\n" + pyfix.failure_text(pre, 1)
    if not got["exit_code"]:
        return None
    d = pyfix.diagnose(code, got["stderr"], exit_code=got["exit_code"], files=files)
    return pyfix.result_text(got["stdout"], got["stderr"], got["exit_code"], d, 1)


def _answer(tpl: str, out: str, f: str | None) -> str:
    lines = [ln.strip() for ln in out.strip().split("\n") if ln.strip()]
    pairs = [" ".join(ln.split()) for ln in lines]
    return tpl.format(out=lines[-1] if lines else "", out_all=" ; ".join(pairs), out_block="\n".join(lines), f=f or "")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", text)}


def trace(tpl: tuple, mod, rid: str, rng) -> dict | None:
    """One whole record of a template, or None when it does not hold (the first program must fail, the fix must
    run, every figure of the answer must come from what the fix printed)."""
    tid, lang, ask, fname, content, first, fixed, answer, pasted = tpl
    files = {fname: content} if fname else {}
    text = ask.format(f=fname or "", code=first) + ("" if pasted else rng.choice(_TAIL[lang]))
    user = text + ("\n\n" + f"[{_NOTE[lang]} : pieces-jointes/{fname}]" if fname else "")
    if pasted != turnchecks.verify_wanted(text):
        return None  # the harness adds its note exactly on a pasted program to check
    if pasted:
        user += turnchecks.VERIFY_NOTE[lang]
    got = execute(first, files)
    with tempfile.TemporaryDirectory() as tmp:
        local = {}
        for name, data in files.items():
            Path(tmp, name).write_text(data, encoding="utf-8")
            local[name] = Path(tmp, name)
        seen = failed_text(first, got, local)
    if seen is None:
        return None
    ok = execute(fixed, files)
    if ok["exit_code"] or ok["timed_out"] or not ok["stdout"].strip():
        return None
    final = _answer(answer, ok["stdout"], fname)
    if not _numbers(final) <= _numbers(ok["stdout"]) | _numbers(text):
        return None  # zero invented figures
    call = lambda code: {"type": "function", "function": {"name": "run_python", "arguments": {"code": code}}}  # noqa: E731
    tool = lambda body: guard.wrap_untrusted(body, lang)  # noqa: E731
    out = ok["stdout"].strip()[-4000:]
    msgs = [{"role": "system", "content": mod.DEFAULT_SYSTEM[lang]}, {"role": "user", "content": user},
            {"role": "assistant", "content": "", "tool_calls": [call(first)]}, {"role": "tool", "content": tool(seen)},
            {"role": "assistant", "content": "", "tool_calls": [call(fixed)]},
            {"role": "tool", "content": tool(out + "\nThe corrected program ran after 1 failed attempt. Answer from this "
                                             "output; say in a few words what was corrected only if it matters to the "
                                             "user.")},
            {"role": "assistant", "content": final}]  # fmt: skip
    return {"id": rid, "source": mod.SOURCE, "license": mod.LICENSE, "lang": lang, "task": TASK, "thinking": False,
            "tools": list(mod.BIRD_TOOLS), "messages": msgs, "template": tid, "generator": GENERATOR}  # fmt: skip


def records(mod, seed: int = 0, per_template: int = 3, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}; ``mod`` is scripts/build_tools_mix (its constants)."""
    import bench_python_verify as BV
    import python_fix_eval as PFE

    rng = random.Random(f"{seed}-python-fix")
    # whole templates held out for eval (a family never seen in training): the lowest hashes, at least two
    ranked = sorted(TEMPLATES, key=lambda t: hashlib.sha1(f"{seed}{t[0]}".encode()).hexdigest())
    held = {t[0] for t in ranked[: max(2, round(heldout_share * len(TEMPLATES)))]}
    banned_text = {R.fold(q) for q in (*BV.VERIFY_YES, *BV.VERIFY_NO)} | {R.fold(c[1]) for c in PFE.CASES}
    banned_code = {c[2] for c in PFE.CASES}
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    for tpl in TEMPLATES:
        split = "eval" if tpl[0] in held else "train"
        if tpl[5] in banned_code:
            continue
        for _ in range(per_template):
            rec = trace(tpl, mod, f"{mod.SOURCE}-{split}-pf{len(out[split]):06d}", rng)
            if rec is None:
                continue
            key = R.fold(rec["messages"][1]["content"])
            if key in seen or key in banned_text:
                continue
            seen.add(key)
            out[split].append(rec)
    return out


if __name__ == "__main__":
    import json

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_tools_mix as M

    from birds.schema import errors

    got = records(M, 0)
    bad = [(r["id"], errors(r)) for s in ("train", "eval") for r in got[s] if errors(r)]
    print(json.dumps({"train": len(got["train"]), "eval": len(got["eval"]), "held": got["held"],
                      "templates": len(TEMPLATES), "invalid": bad[:3]}, ensure_ascii=False))  # fmt: skip
