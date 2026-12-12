"""Atelier toolbox: the proof that every tool works FROM A SESSION (docs/ATELIER.md « Boîte à outils »).

Standard library only. It speaks the runner's HTTP contract (``/v1/exec``, ``/v1/bg``) like Bird's server does, so
each check runs where a person's command runs: a session's own uid, namespaces, limits, no network but the package
gate. Run inside the machine (by ``scripts/atelier_golden.py --toolbox`` before capturing, and by the live script):

    RUNNER_TOKEN=... python3 -I check.py [--only name,name] [--url http://127.0.0.1:8080]

Prints ONE line ``ATELIER-TOOLBOX {json}``: per check {"ok", "ms", "tail" (only when it failed)}, the lowest
MemAvailable seen meanwhile and the machine's memory peak (MiB, when readable), and "ok" for the whole. Never prints
a token. A check is a real task (a figure saved, a page rendered, a document converted, a query answered), judged
from what the session printed or wrote, never from a version string alone.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

URL = os.environ.get("ATELIER_URL") or f"http://127.0.0.1:{os.environ.get('PORT', '8080')}"
TOKEN = os.environ.get("RUNNER_TOKEN", "")
SESSION = os.environ.get("ATELIER_TOOLBOX_SESSION", "atelier-toolbox")


def call(path: str, body: dict, timeout: float = 200) -> dict:
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode(), method="POST",  # noqa: S310
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - the machine's own runner
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return {"ok": False, "status": e.code, **json.loads(e.read() or b"{}")}
        except ValueError:
            return {"ok": False, "status": e.code}
    except (OSError, ValueError) as e:
        return {"ok": False, "error": type(e).__name__}


def sh(code: str, timeout: float = 180, join: str = "") -> dict:
    body = {"session": SESSION, "kind": "shell", "code": code, "timeout": timeout}
    if join:
        body["join"] = join
    return call("/v1/exec", body, timeout + 30)


def bg(action: str, **kw) -> dict:
    return call("/v1/bg", {"session": SESSION, "action": action, **kw}, 60)


PY_SCIENCE = r"""
import numpy as np, pandas as pd, scipy.stats as st, polars as pl, duckdb
from sklearn.linear_model import LogisticRegression
from sklearn.datasets import make_classification
X, y = make_classification(n_samples=400, n_features=6, random_state=0)
acc = LogisticRegression(max_iter=500).fit(X, y).score(X, y)
df = pd.DataFrame({"g": list("abab") * 50, "v": np.arange(200)})
means = df.groupby("g")["v"].mean().round(1).to_dict()
pv = st.ttest_ind(df[df.g == "a"].v, df[df.g == "b"].v).pvalue
pm = pl.DataFrame({"x": [1, 2, 3]}).select(pl.col("x").sum()).item()
# all of it in ONE process under the session's ceiling (bird-atelier.pth: pyarrow's system allocator)
dm = duckdb.execute("select sum(v) from df").fetchone()[0]
import os, resource
vm = int(next(ln.split()[1] for ln in open("/proc/self/status") if ln.startswith("VmData"))) * 1024
print("science", round(acc, 2) > 0.7, means == {"a": 99.0, "b": 100.0}, 0 < pv <= 1, pm == 6, dm == 19900,
      os.environ.get("ARROW_DEFAULT_MEMORY_POOL") == "system",
      (lim := resource.getrlimit(resource.RLIMIT_DATA)[0]) == resource.RLIM_INFINITY or vm < lim // 2)
"""
PY_FIGURES = r"""
import matplotlib.pyplot as plt, plotly.express as px
fig, ax = plt.subplots(); ax.plot([1, 2, 3], [3, 1, 2]); fig.savefig("fig.png", dpi=80)
px.bar(x=["a", "b"], y=[1, 2]).write_html("fig.html", include_plotlyjs="cdn")
import os; print("figures", os.path.getsize("fig.png") > 2000, os.path.getsize("fig.html") > 1000)
"""
PY_OFFICE = r"""
import openpyxl, docx, pptx, os
from reportlab.pdfgen import canvas
from PIL import Image
wb = openpyxl.Workbook(); wb.active["A1"] = 42; wb.save("t.xlsx")
d = docx.Document(); d.add_heading("Bonjour", 1); d.add_paragraph("Atelier Bird"); d.save("t.docx")
p = pptx.Presentation(); s = p.slides.add_slide(p.slide_layouts[1]); s.shapes.title.text = "Diapo"; p.save("t.pptx")
c = canvas.Canvas("t.pdf"); c.drawString(72, 720, "Bird"); c.save()
Image.new("RGB", (32, 32), "teal").save("t.png")
ok = openpyxl.load_workbook("t.xlsx").active["A1"].value == 42 and docx.Document("t.docx").paragraphs[1].text == "Atelier Bird"
print("office", ok, all(os.path.getsize(f) > 0 for f in ("t.xlsx", "t.docx", "t.pptx", "t.pdf", "t.png")))
"""
NOTEBOOK = r"""
import nbformat
nb = nbformat.v4.new_notebook(); nb.cells = [nbformat.v4.new_code_cell("x = 6 * 7\nprint(x)")]
nbformat.write(nb, "n.ipynb")
"""
PY_PLAYWRIGHT = r"""
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox", "--disable-dev-shm-usage"])
    pg = b.new_page(); pg.set_content("<h1 id=t>Bonjour</h1>"); pg.screenshot(path="pw.png")
    print("playwright", pg.inner_text("#t") == "Bonjour"); b.close()
"""


def q(code: str, then: str = "") -> str:
    """A Python program run from the shell (a heredoc); ``then``: the shell that follows it, on its first line."""
    return "python3 - <<'BIRD_PY'" + (f" {then}" if then else "") + "\n" + code.strip() + "\nBIRD_PY"


def checks() -> list[tuple[str, str, str]]:
    """(name, shell code, what its output must hold). Each runs in its own folder of the session."""
    return [
        ("python_science", q(PY_SCIENCE), "science True True True True True True True"),
        ("figures", q(PY_FIGURES), "figures True True"),
        ("office_python", q(PY_OFFICE), "office True True"),
        ("node_pnpm", "node -e 'console.log(\"node\", process.versions.node.split(\".\")[0] >= 20)'; "
                      "npm -v >/dev/null && pnpm -v >/dev/null && echo managers ok", "node true\nmanagers ok"),
        ("vite_react_offline", "bird-new vite-react app >/dev/null && cd app && npm run build 2>&1 | tail -3 && "
                               "test -s dist/index.html && grep -c 'id=\"root\"' dist/index.html", "\n1"),
        ("git_sqlite", "git init -q r && cd r && git -c user.name=b -c user.email=b@b commit -q --allow-empty -m x && "
                       "git log --oneline | wc -l && sqlite3 :memory: 'select 6*7;'", "1\n42"),
        ("build_essential", "printf '#include <stdio.h>\\nint main(){puts(\"compiled\");return 0;}' > h.c && "
                            "gcc -O2 -o h h.c && ./h", "compiled"),
        ("jq_ripgrep", "echo '{\"a\":{\"b\":7}}' | jq .a.b && printf 'alpha\\nbeta\\n' > f.txt && rg -c bet f.txt",
         "7\n1"),
        ("libreoffice", q(PY_OFFICE, ">/dev/null && bird-convert t.docx t-lo.pdf | tail -1 && head -c 5 t-lo.pdf"),
         "%PDF-"),
        ("pandoc", "printf '# Titre\\n\\nUn *texte*.\\n' > a.md && pandoc a.md -o a.html && pandoc a.md -o a.docx && "
                   "grep -c '<em>texte</em>' a.html && test -s a.docx && echo pandoc ok", "1\npandoc ok"),
        ("ffmpeg", "ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc=duration=1:size=160x120:rate=10 -pix_fmt "
                   "yuv420p v.mp4 && ffprobe -v error -show_entries format=duration -of csv=p=0 v.mp4",
         "1.0"),
        ("imagemagick", "convert -size 40x30 xc:tomato i.png && identify -format '%w %h\\n' i.png", "40 30"),
        ("jupyter", q(NOTEBOOK, "&& jupyter nbconvert --to notebook --execute n.ipynb --output out.ipynb "
                                 ">/dev/null 2>&1 && echo \"cells $(grep -c '\"42' out.ipynb)\""), "cells 1"),
        ("playwright_python", q(PY_PLAYWRIGHT), "playwright True"),
    ]


def run_check(name: str, code: str, want: str) -> dict:
    t = time.monotonic()
    got = sh(f"mkdir -p c-{name} && cd c-{name} && {{ {code}\n}} 2>&1")
    out = str(got.get("stdout") or "")
    ok = bool(got.get("ok")) and got.get("exit_code") == 0 and want in out
    row = {"ok": ok, "ms": int((time.monotonic() - t) * 1000)}
    if not ok:
        row["tail"] = (out or str(got.get("message") or got.get("error") or ""))[-300:]
    return row


def dev_server() -> dict:
    """Vite's dev server started in the background, reached and rendered from a command that shares its machine."""
    t = time.monotonic()
    sh("rm -rf dev && bird-new vite-react dev >/dev/null")
    start = bg("start", code="cd dev && exec npm run dev -- --port 5173 --strictPort", timeout=180)
    tid = start.get("id") or ""
    row: dict = {"ok": False}
    try:
        page = {}
        for _ in range(40):
            page = sh("curl -fsS -m 3 http://127.0.0.1:5173/ || true", 20, join=tid)
            if 'id="root"' in str(page.get("stdout") or ""):
                break
            time.sleep(0.5)
        served = 'id="root"' in str(page.get("stdout") or "")
        shot = sh("bird-shot http://127.0.0.1:5173/ shot.png --width 360 --height 640 --wait 1500", 60, join=tid)
        line = next((ln for ln in str(shot.get("stdout") or "").splitlines() if ln.startswith("BIRD-SHOT ")), "")
        facts = json.loads(line.split(" ", 1)[1]) if line else {}
        rendered = "Projet Bird" in str(facts.get("text") or "")
        row = {"ok": served and bool(facts.get("ok")) and rendered and not facts.get("page_errors"),
               "served": served, "shot": {k: facts.get(k) for k in ("ok", "status", "title", "bytes", "ms", "overflow_px")},
               "rendered": rendered}
        if not row["ok"]:
            row["tail"] = (line or str(shot.get("stdout") or "") + str(page.get("stdout") or ""))[-300:]
    finally:
        if tid:
            bg("stop", id=tid)
    row["ms"] = int((time.monotonic() - t) * 1000)
    return row


def postgres() -> dict:
    """A PostgreSQL server for the session, in the background, reached through its socket from another command."""
    t = time.monotonic()
    start = bg("start", code="exec bird-postgres run", timeout=180)
    tid = start.get("id") or ""
    try:
        got = sh("bird-postgres wait && bird-postgres psql -tAq -c 'create table if not exists t(x int)' "
                 "-c 'insert into t values (42)' -c 'select max(x) from t' && python3 -c \"import os, psycopg; "
                 "c = psycopg.connect(host=os.path.expanduser('~/.pgsock'), user='postgres', dbname='postgres'); "
                 "print('psycopg', c.execute('select 6*7').fetchone()[0])\"", 60)
        out = str(got.get("stdout") or "")
        row = {"ok": got.get("exit_code") == 0 and "42" in out and "psycopg 42" in out}
        if not row["ok"]:
            log = bg("read", id=tid, limit=600) if tid else {}
            row["tail"] = (out + str(got.get("stderr") or ""))[-300:] + " | server: " + str(log.get("text") or "")[-200:]
    finally:
        if tid:
            bg("stop", id=tid)
    row["ms"] = int((time.monotonic() - t) * 1000)
    return row


def memory_watch(stop: threading.Event, seen: list[int]) -> None:
    while not stop.wait(0.2):
        try:
            with open("/proc/meminfo") as f:
                for line in f:
                    if line.startswith("MemAvailable:"):
                        seen.append(int(line.split()[1]) // 1024)
        except OSError:
            return


def main(argv: list[str]) -> int:
    only = set()
    for i, a in enumerate(argv):
        if a == "--only" and i + 1 < len(argv):
            only = set(argv[i + 1].split(","))
        if a == "--url" and i + 1 < len(argv):
            global URL
            URL = argv[i + 1]
    stop, seen = threading.Event(), []
    threading.Thread(target=memory_watch, args=(stop, seen), daemon=True).start()
    t0 = time.monotonic()
    sh("rm -rf c-* dev app; true")
    out: dict = {"checks": {}}
    for name, code, want in checks():
        if not only or name in only:
            out["checks"][name] = run_check(name, code, want)
    if not only or "dev_server" in only:
        out["checks"]["dev_server"] = dev_server()
    if not only or "postgres" in only:
        out["checks"]["postgres"] = postgres()
    stop.set()
    sh("rm -rf c-* dev app .pgdata .pgsock; true")
    out["ok"] = all(c["ok"] for c in out["checks"].values())
    out["passed"] = f"{sum(c['ok'] for c in out['checks'].values())}/{len(out['checks'])}"
    out["total_s"] = round(time.monotonic() - t0, 1)
    out["mem_low_mb"] = min(seen) if seen else None
    try:
        with open("/sys/fs/cgroup/memory.peak") as f:
            out["mem_peak_mb"] = int(f.read().strip()) // 1048576
    except (OSError, ValueError):
        pass
    sys.stdout.write("ATELIER-TOOLBOX " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
