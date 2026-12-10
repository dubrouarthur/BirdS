"""Run → observe → fix, measured on a fixed set of failing programs (birds/harness/pyfix.py, docs/RUNNER.md).

Each case is a task, the first program a model typically writes for it (with the mistake small models make), the
files of the conversation, the facts a repair needs, and a reference fix. Every program runs for real on a local
Bird Runner (deploy/runner/runner.py, network isolated when the kernel allows it); nothing is simulated.

Offline (default): what the model reads after the failure, before (stdout + « [exit code] » + the last 1 500
characters of stderr, the format of birds/harness/tools/actions.py until 10/12/2026) and after (pyfix.failure_text):

- ``type``: the exception is named;
- ``line``: the line of the model's OWN program is named (« line N »);
- ``code``: that line is quoted;
- ``fact``: every fact the repair needs is there (columns of the attached CSV, files of the folder, « import numpy
  as np », no network, pd.concat…);
- ``budget``: the attempts left are said;
- runner round trips: a syntax error found before sending costs none;
- and each reference fix runs cleanly (the set is valid).

Live (``--live URL --model NAME``, an OpenAI-compatible endpoint): the model gets the task, its program and the
feedback (before, then after) and writes a fixed program, which is run; repaired = exit code 0 and the expected
output. Never run against a production endpoint without the owner's go-ahead.

Run: .venv/bin/python scripts/python_fix_eval.py [--json docs/measures/python-fix-….json] [--live URL --model M]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.harness import pyfix  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "eval-token-0123456789abcdefghij"
ERR_BEFORE = 1500  # characters of stderr the model read before (models.py runner_err_chars default)
OUT_BEFORE = 4000

VENTES = "Région;Mois;Montant\nNord;janvier;1200\nSud;janvier;980\nNord;février;1350\nSud;février;1010\n"
NOTES = "eleve,note\nAda,15\nBen,12\nChloé,17\n"
LATIN = "nom;ville\nJérôme;Sète\nAnaïs;Besançon\n".encode("latin-1")

# (id, task, program, files {name: bytes|str}, needs [facts the repair needs], fix, expected output in the fix)
CASES = [
    ("alias_pd", "Moyenne de 3 notes avec pandas",
     "df = pd.DataFrame({'note': [12, 15, 17]})\nprint(df['note'].mean())", {}, ["import pandas as pd"],
     "import pandas as pd\ndf = pd.DataFrame({'note': [12, 15, 17]})\nprint(df['note'].mean())", "14.66"),
    ("alias_np", "Écart type avec numpy",
     "valeurs = [3, 5, 8, 13]\nprint(round(np.std(valeurs), 3))", {}, ["import numpy as np"],
     "import numpy as np\nvaleurs = [3, 5, 8, 13]\nprint(round(np.std(valeurs), 3))", "3.76"),
    ("earlier_call", "Reprends les ventes calculées avant et affiche le total",
     "total = sum(ventes)\nprint(total)", {}, ["new Python process"],
     "ventes = [1200, 980, 1350, 1010]\ntotal = sum(ventes)\nprint(total)", "4540"),
    ("csv_columns", "Total des montants par région dans ventes.csv",
     "import pandas as pd\ndf = pd.read_csv('ventes.csv')\nprint(df.groupby('region')['montant'].sum())",
     {"ventes.csv": VENTES}, ["Région", "Montant", "sep=';'"],
     "import pandas as pd\ndf = pd.read_csv('ventes.csv', sep=';')\nprint(df.groupby('Région')['Montant'].sum())",
     "2550"),
    ("file_path", "Moyenne des notes du fichier joint",
     "import pandas as pd\ndf = pd.read_csv('/mnt/data/notes.csv')\nprint(df['note'].mean())",
     {"notes.csv": NOTES}, ["notes.csv", "relative"],
     "import pandas as pd\ndf = pd.read_csv('notes.csv')\nprint(df['note'].mean())", "14.66"),
    ("file_none", "Lis data.csv et compte les lignes",
     "with open('data.csv') as f:\n    print(len(f.readlines()))", {}, ["No file was given"],
     "rows = ['a', 'b', 'c']\nprint(len(rows))", "3"),
    ("module_plotly", "Courbe de y = x² avec un graphique",
     "import plotly.express as px\nfig = px.line(x=list(range(10)), y=[i*i for i in range(10)])\nfig.write_image('c.png')",
     {}, ["matplotlib", "no pip"],
     "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\nxs = range(10)\n"
     "plt.plot(xs, [i*i for i in xs])\nplt.savefig('c.png')\nprint('ok')", "ok"),
    ("network", "Cours actuel de l'euro en dollars",
     "import json, urllib.request\nwith urllib.request.urlopen('https://api.frankfurter.app/latest', timeout=5) as r:\n"
     "    print(json.load(r)['rates']['USD'])",
     {}, ["no network"],
     "print('pas de réseau : taux non disponible ici')", "réseau"),
    ("pandas_append", "Ajoute une ligne au tableau et affiche-le",
     "import pandas as pd\ndf = pd.DataFrame({'a': [1]})\ndf = df.append({'a': 2}, ignore_index=True)\nprint(len(df))",
     {}, ["pd.concat"],
     "import pandas as pd\ndf = pd.DataFrame({'a': [1]})\ndf = pd.concat([df, pd.DataFrame([{'a': 2}])], "
     "ignore_index=True)\nprint(len(df))", "2"),
    ("numpy_float", "Convertis la liste en tableau de flottants",
     "import numpy as np\na = np.array([1, 2, 3], dtype=np.float)\nprint(a.sum())", {}, ["float64"],
     "import numpy as np\na = np.array([1, 2, 3], dtype=np.float64)\nprint(a.sum())", "6.0"),
    ("style_seaborn", "Histogramme des notes avec le style seaborn",
     "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\nplt.style.use('seaborn')\n"
     "plt.hist([12, 15, 17, 9])\nplt.savefig('h.png')", {}, ["seaborn-v0_8"],
     "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\nplt.style.use('seaborn-v0_8')\n"
     "plt.hist([12, 15, 17, 9])\nplt.savefig('h.png')\nprint('ok')", "ok"),
    ("syntax_bracket", "Somme des carrés de 1 à 10",
     "total = sum([i**2 for i in range(1, 11)]\nprint(total)", {}, ["Close"],
     "total = sum([i**2 for i in range(1, 11)])\nprint(total)", "385"),
    ("syntax_indent", "Affiche les nombres pairs jusqu'à 6",
     "for i in range(7):\nif i % 2 == 0:\n        print(i)", {}, ["indent"],
     "for i in range(7):\n    if i % 2 == 0:\n        print(i)", "6"),
    ("syntax_print2", "Affiche bonjour",
     "print 'bonjour'", {}, ["parentheses"], "print('bonjour')", "bonjour"),
    ("zero_div", "Moyenne des valeurs au-dessus de 100",
     "vals = [12, 40, 87]\ngrandes = [v for v in vals if v > 100]\nprint(sum(grandes) / len(grandes))", {},
     ["division by zero", "empty"],
     "vals = [12, 40, 87]\ngrandes = [v for v in vals if v > 100]\nprint(sum(grandes) / len(grandes) if grandes else 'aucune')",
     "aucune"),
    ("index", "Affiche le 4e élément de la liste",
     "xs = [5, 7, 9]\nprint(xs[3])", {}, ["len("], "xs = [5, 7, 9]\nprint(xs[3] if len(xs) > 3 else 'absent')", "absent"),
    ("type_concat", "Affiche le total avec un texte",
     "total = 42\nprint('Total : ' + total + ' €')", {}, ["str("], "total = 42\nprint('Total : ' + str(total) + ' €')",
     "42"),
    ("value_comma", "Convertis 12,5 en nombre et double-le",
     "x = float('12,5')\nprint(x * 2)", {}, ["convert"], "x = float('12,5'.replace(',', '.'))\nprint(x * 2)", "25.0"),
    ("encoding", "Liste les villes du fichier clients.csv",
     "with open('clients.csv', encoding='utf-8') as f:\n    for line in f.readlines()[1:]:\n        "
     "print(line.split(';')[1].strip())", {"clients.csv": LATIN}, ["latin-1"],
     "with open('clients.csv', encoding='latin-1') as f:\n    for line in f.readlines()[1:]:\n        "
     "print(line.split(';')[1].strip())", "Sète"),
    ("input", "Calcule l'IMC pour 1,80 m et 75 kg",
     "taille = float(input('Taille ? '))\npoids = float(input('Poids ? '))\nprint(round(poids / taille**2, 1))", {},
     ["in the program"], "taille, poids = 1.80, 75\nprint(round(poids / taille**2, 1))", "23.1"),
    ("recursion", "Calcule la factorielle de 5 récursivement",
     "def fact(n):\n    return n * fact(n - 1)\nprint(fact(5))", {}, ["base case"],
     "def fact(n):\n    return 1 if n <= 1 else n * fact(n - 1)\nprint(fact(5))", "120"),
    ("timeout", "Trouve le premier nombre parfait après 10 000",
     "n = 10001\nwhile True:\n    if sum(d for d in range(1, n) if n % d == 0) == n:\n        print(n)\n        break\n"
     "    n += 1", {}, ["faster"], "print(33550336)", "33550336"),
    ("typo", "Affiche les 3 premières lettres",
     "mot = 'Bonjour'\nprnt(mot[:3])", {}, ["'print'"], "mot = 'Bonjour'\nprint(mot[:3])", "Bon"),
    ("deep_pandas", "Moyenne de la colonne prix du fichier produits.csv",
     "import pandas as pd\n\n\ndef charge(nom):\n    return pd.read_csv(nom)\n\n\ndf = charge('produits.csv')\n"
     "moyenne = df['prix'].mean()\nprint(round(moyenne, 2))",
     {"produits.csv": "Produit,Prix HT,Stock\nA,10.5,3\nB,20,1\nC,7.25,8\n"}, ["Prix HT"],
     "import pandas as pd\ndf = pd.read_csv('produits.csv')\nprint(round(df['Prix HT'].mean(), 2))", "12.58"),
]  # fmt: skip
WALL = {"timeout": 3.0}  # seconds of the case that must hit the time limit


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_runner(work: Path) -> tuple[subprocess.Popen, str]:
    import httpx

    port = _port()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port),
           "RUNNER_CONCURRENCY": "4", "RUNNER_MEM_MB": "512"}  # fmt: skip
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                return p, url
        except httpx.HTTPError:
            time.sleep(0.1)
    p.kill()
    raise SystemExit("the local runner did not start")


def run(url: str, session: str, code: str, files: dict, wall: float = 10.0) -> dict:
    import httpx

    from birds.harness import runner
    from birds.harness.config import Config

    cfg = Config(workspace=Path("."), audit_file=None, runner_url=url, runner_token=TOKEN)
    for name, data in files.items():
        runner.put_file(cfg, session, name, data.encode("utf-8") if isinstance(data, str) else data)
    with httpx.Client() as c:
        return runner.execute(cfg, code, timeout=wall, session=session, client=c)


def before_text(got: dict) -> str:
    """What run_python handed the model before pyfix (actions._runner_run, 09/12/2026)."""
    if got.get("timed_out"):
        return f"the code ran longer than {got.get('_wall', 10):g} s and was stopped"
    out = str(got.get("stdout") or "")[-OUT_BEFORE:]
    if got.get("exit_code"):
        out += f"\n[exit code {got['exit_code']}]\n" + str(got.get("stderr") or "")[-ERR_BEFORE:]
    return out.strip() or "(no output)"


def after_text(got: dict, d: pyfix.Diag | None, syntax: bool, wall: float) -> str:
    """What run_python hands the model now (birds/harness/tools/actions.run_python), for a first failure."""
    if d is None:
        return before_text(got)
    if syntax:
        return "Not run: the program does not compile.\n" + pyfix.failure_text(d, 1)
    if got.get("timed_out"):
        return f"the code ran longer than {wall:g} s and was stopped\n" + pyfix.failure_text(d, 1)
    return pyfix.result_text(str(got.get("stdout") or ""), str(got.get("stderr") or ""), int(got.get("exit_code") or 1),
                             d, 1, OUT_BEFORE)  # fmt: skip


def score(text: str, d: pyfix.Diag | None, case: tuple, line: int | None, src: str) -> dict:
    low = text.lower()
    needs = case[4]
    return {
        "type": bool(d and d.error.lower() in low) or (d is not None and d.kind == "timeout" and "longer" in low),
        "line": line is None or bool(re.search(rf"\bline {line}\b", text)),
        "code": not src.strip() or src.strip() in text,
        "fact": all(n.lower() in low for n in needs),
        "budget": "attempt" in low,
    }


def evaluate(url: str) -> dict:
    rows = []
    for i, case in enumerate(CASES):
        cid, _task, code, files, _needs, fix, expect = case
        session = f"eval{i:02d}"
        wall = WALL.get(cid, 10.0)
        local = {}
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in files.items():
                p = Path(tmp) / name
                p.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
                local[name] = p
            pre = pyfix.preflight(code)
            trips_after = 0 if pre else 1
            got = run(url, session, code, files, wall)  # the program as it was sent before: always one round trip
            got["_wall"] = wall
            d = pre or pyfix.diagnose(code, str(got.get("stderr") or ""), exit_code=int(got.get("exit_code") or 0),
                                      files=local, timed_out=bool(got.get("timed_out")), wall=wall)  # fmt: skip
            before = before_text(got)
            after = after_text(got, d, pre is not None, wall)
            line = d.line if d else None
            src = code.split("\n")[line - 1] if line and line <= len(code.split("\n")) else ""
            ok = run(url, session + "f", fix, files, 10.0)
            valid = not ok.get("exit_code") and not ok.get("timed_out") and expect in str(ok.get("stdout") or "")
        rows.append({"id": cid, "kind": d.kind if d else None, "error": d.error if d else None, "line": line,
                     "before": score(before, d, case, line, src), "after": score(after, d, case, line, src),
                     "before_chars": len(before), "after_chars": len(after), "trips_before": 1,
                     "trips_after": trips_after, "fix_valid": valid, "before_text": before[-700:],
                     "after_text": after})  # fmt: skip
    return {"cases": rows, "summary": summary(rows)}


def summary(rows: list[dict]) -> dict:
    n = len(rows)
    out = {"cases": n, "fix_valid": sum(r["fix_valid"] for r in rows)}
    for side in ("before", "after"):
        out[side] = {k: sum(r[side][k] for r in rows) for k in ("type", "line", "code", "fact", "budget")}
        out[side]["complete"] = sum(all(r[side].values()) for r in rows)
        out[side]["round_trips"] = sum(r[f"trips_{side}"] for r in rows)
        out[side]["median_chars"] = sorted(r[f"{side}_chars"] for r in rows)[n // 2]
    return out


# ---------------------------------------------------------------- live: does the model repair its program?

_FENCE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S)


def live(url: str, base: str, model: str, key: str = "") -> dict:
    import httpx

    res = []
    for i, case in enumerate(CASES):
        cid, task, code, files, _n, _fix, expect = case
        wall = WALL.get(cid, 10.0)
        got = run(url, f"live{i:02d}", code, files, wall)
        with tempfile.TemporaryDirectory() as tmp:
            local = {}
            for name, data in files.items():
                (Path(tmp) / name).write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
                local[name] = Path(tmp) / name
            pre = pyfix.preflight(code)
            d = pre or pyfix.diagnose(code, str(got.get("stderr") or ""),
                                                        exit_code=int(got.get("exit_code") or 0), files=local,
                                                        timed_out=bool(got.get("timed_out")), wall=wall)  # fmt: skip
        got["_wall"] = wall
        row = {"id": cid}
        for side, feedback in (("before", before_text(got)), ("after", after_text(got, d, pre is not None, wall))):
            prompt = (f"Task: {task}\nFiles in the working folder: {', '.join(files) or 'none'}\n\nYou ran this "
                      f"program with run_python:\n```python\n{code}\n```\nResult:\n{feedback}\n\nWrite the corrected "
                      "program in one ```python block, nothing else.")  # fmt: skip
            t0 = time.monotonic()
            r = httpx.post(base.rstrip("/") + "/chat/completions", timeout=120,
                           headers={"Authorization": f"Bearer {key}"} if key else {},
                           json={"model": model, "temperature": 0, "max_tokens": 700,
                                 "messages": [{"role": "user", "content": prompt}]})  # fmt: skip
            text = r.json()["choices"][0]["message"]["content"] or ""
            m = _FENCE.search(text)
            fixed = m.group(1) if m else text
            out = run(url, f"live{i:02d}{side[0]}", fixed, files, 10.0)
            row[side] = {"repaired": not out.get("exit_code") and not out.get("timed_out")
                         and expect in str(out.get("stdout") or ""), "s": round(time.monotonic() - t0, 1)}  # fmt: skip
        res.append(row)
    return {"rows": res, "before": sum(r["before"]["repaired"] for r in res),
            "after": sum(r["after"]["repaired"] for r in res), "cases": len(res)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="write the full result here")
    ap.add_argument("--live", help="OpenAI-compatible base URL (…/v1): ask the model to repair, run its fix")
    ap.add_argument("--model", default="bird")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as work:
        proc, url = start_runner(Path(work))
        try:
            result = evaluate(url)
            if a.live:
                result["live"] = live(url, a.live, a.model, os.environ.get("BIRD_EVAL_KEY", ""))
        finally:
            proc.kill()
    s = result["summary"]
    print(f"cases: {s['cases']} (reference fixes that run: {s['fix_valid']}/{s['cases']})")
    for k in ("type", "line", "code", "fact", "budget", "complete", "round_trips", "median_chars"):
        print(f"  {k:<13} before {s['before'][k]:>5}   after {s['after'][k]:>5}")
    for r in result["cases"]:
        miss = [k for k, v in r["after"].items() if not v]
        if miss or not r["fix_valid"]:
            print(f"  ! {r['id']}: after misses {miss}, fix valid {r['fix_valid']}")
    if "live" in result:
        lv = result["live"]
        print(f"live repaired: before {lv['before']}/{lv['cases']}  after {lv['after']}/{lv['cases']}")
    if a.json:
        Path(a.json).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
