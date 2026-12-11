"""Bird Browser, measured: pages that read_page cannot read without a browser, before and after, through the whole
stack (docs/BROWSER.md « Mesure », docs/measures/browser-2026-12-10.md).

Six real pages whose content is drawn by JavaScript (an Opendatasoft catalogue, its home page, three dataset pages
left in their Angular templates, the official MCP registry that says « Loading servers... »), one question each whose
answer is on the page. Every expected fact is checked against the site's own API at start-up (``--check`` prints
them), so the set stays valid as the pages change.

Two measures per arm:
  1. the tool alone: read_page in this process, the browser off (« before ») or on (« after »): did the text the
     model receives hold the page's facts, and in how many seconds;
  2. the whole stack: a fresh local ``birds.web.server`` per arm, configured for Bird 35B Fast, one POST /api/chat
     per case read as SSE (as the page does), strictly one request at a time (the endpoint is shared): is the answer
     right, did read_page run in the browser, seconds to the answer.

« after » starts a LOCAL Bird Browser (deploy/browser/server.cjs, a random token) with this machine's Chromium and
playwright-core; never a deployed service. The sandbox this was measured in resolves no host name itself and reaches
the web only through its egress proxy: the service runs with BROWSER_UPSTREAM_PROXY (development mode,
docs/BROWSER.md), and in the measuring processes only, Bird's resolver answers a fixed public address for a name
(IP literals stay checked) and the fetch clients use the proxy. Production changes none of this.

  .venv/bin/python scripts/browser_eval.py --check
  .venv/bin/python scripts/browser_eval.py --arm before --json docs/measures/browser-2026-12-10-before.json
  .venv/bin/python scripts/browser_eval.py --arm after --json docs/measures/browser-2026-12-10-after.json
  .venv/bin/python scripts/browser_eval.py --table before.json after.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not os.environ.get("PYTHONPATH"):
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from runner_agent_eval import BASE_URL, KEY, SERVED, _port, _wait, post, warm_up  # noqa: E402

ODRE = "https://odre.opendatasoft.com"
REG = "https://registry.modelcontextprotocol.io"
_NUM = r"(?:\d[\d\s  .]*)"

# id, url, question, expected (filled from the APIs by references()): [regex, ...] that the answer and the page text
# must hold
CASES = [
    ("odre-catalogue", f"{ODRE}/explore/",
     f"Combien de jeux de données compte le catalogue {ODRE}/explore/ ? Réponds avec le nombre affiché."),
    ("odre-accueil", f"{ODRE}/pages/accueil/",
     f"D'après la page d'accueil {ODRE}/pages/accueil/, combien de jeux de données et combien de thèmes propose "
     "ODRÉ ?"),
    ("odre-eco2mix", f"{ODRE}/explore/dataset/eco2mix-national-tr/information/",
     f"Lis {ODRE}/explore/dataset/eco2mix-national-tr/information/ : à quel pas de temps sont données la "
     "consommation et la production, et quel quota d'appels API par utilisateur et par mois a été mis en place ?"),
    ("odre-registre", f"{ODRE}/explore/dataset/registre-national-installation-production-stockage-electricite-agrege/"
     "information/",
     f"Combien d'enregistrements contient le jeu de données {ODRE}/explore/dataset/registre-national-installation-"
     "production-stockage-electricite-agrege/information/ ?"),
    ("odre-conso", f"{ODRE}/explore/dataset/consommation-quotidienne-brute/information/",
     f"Combien d'enregistrements compte le jeu {ODRE}/explore/dataset/consommation-quotidienne-brute/information/ "
     "et sous quelle licence est-il publié ?"),
    ("mcp-registry", f"{REG}/",
     f"Quels serveurs MCP sont listés sur {REG}/ ? Donne les noms complets (au format domaine/nom) de trois "
     "serveurs affichés."),
]  # fmt: skip


def _spaced(n: int) -> str:
    """A number as a page or an answer may write it: 143712, 143 712, 143.712, 143,712."""
    s = str(n)
    if len(s) <= 3:
        return rf"\b{s}\b"
    groups = []
    while s:
        groups.insert(0, s[-3:])
        s = s[:-3]
    return r"\b" + r"[\s  .,]?".join(groups) + r"\b"


def references() -> dict:
    """The facts each page must give, read from the sites' own APIs (never from the page Bird reads)."""
    import httpx

    c = httpx.Client(timeout=30)
    api = f"{ODRE}/api/explore/v2.1/catalog"
    total = c.get(f"{api}/datasets", params={"limit": 1}).json()["total_count"]
    themes = [f for f in c.get(f"{api}/facets", params={"facet": "theme"}).json()["facets"] if f["name"] == "theme"]
    n_themes = len(themes[0]["facets"]) if themes else 0

    def meta(ds):
        return c.get(f"{api}/datasets/{ds}").json()["metas"]["default"]

    eco = meta("eco2mix-national-tr")
    reg = meta("registre-national-installation-production-stockage-electricite-agrege")
    conso = meta("consommation-quotidienne-brute")
    quota = re.search(r"quota de (\d+) appels", eco.get("description") or "")
    servers = c.get(f"{REG}/v0/servers", params={"limit": 1}).json()
    return {
        "odre-catalogue": [_spaced(total)],
        "odre-accueil": [_spaced(total), _spaced(n_themes)],
        "odre-eco2mix": [r"quart d.heure|15 minutes", _spaced(int(quota.group(1))) if quota else r"$^"],
        "odre-registre": [_spaced(int(reg["records_count"]))],
        "odre-conso": [_spaced(int(conso["records_count"])), r"licence ouverte|etalab"],
        "mcp-registry": ["@servers"],  # three names in the answer, each checked against the registry's API
        "_raw": {"total": total, "themes": n_themes, "eco_quota": quota.group(1) if quota else None,
                 "registre": reg["records_count"], "conso": conso["records_count"],
                 "conso_licence": conso.get("license"), "registry_ok": bool(servers.get("servers"))},
    }  # fmt: skip


_SERVER_NAME = re.compile(r"\b[a-z0-9][a-z0-9.-]*\.[a-z]{2,}/[a-z0-9][a-z0-9._-]*\b", re.I)


def registry_names(text: str, limit: int = 3) -> list[str]:
    """Names of the form « domain/name » in ``text`` that the MCP registry's API knows."""
    import httpx

    found = []
    for name in dict.fromkeys(m.group(0).rstrip(".") for m in _SERVER_NAME.finditer(text or "")):
        try:
            got = httpx.get(f"{REG}/v0/servers", params={"search": name, "limit": 5}, timeout=20).json()
        except (httpx.HTTPError, ValueError):
            continue
        if any((s.get("server") or s).get("name") == name for s in got.get("servers") or []):
            found.append(name)
        if len(found) >= limit:
            break
    return found


def holds(text: str, expected: list[str]) -> tuple[bool, list[str]]:
    if expected == ["@servers"]:
        names = registry_names(text)
        return len(names) >= 3, [] if len(names) >= 3 else [f"{len(names)}/3 server names"]
    missing = [p for p in expected if not re.search(p, text or "", re.I)]
    return not missing, missing


# ------------------------------------------------------------------ measure 1: the tool alone

_SHIM = """
import ipaddress, httpx
from birds.harness import guard
def _resolve(host):  # the sandbox resolves no name itself: IP literals stay checked, names get a public address
    try:
        return [str(ipaddress.ip_address(host.strip("[]")))]
    except ValueError:
        return ["93.184.215.14"]
guard.resolve = _resolve
_init = httpx.Client.__init__
def _client(self, *a, **k):  # the fetch clients use the sandbox's egress proxy (loopback stays direct: no_proxy)
    k["trust_env"] = True
    _init(self, *a, **k)
httpx.Client.__init__ = _client
"""


def tool_rows(arm: str, browser_url: str, token: str, refs: dict) -> list[dict]:
    import httpx

    exec(_SHIM, {})  # noqa: S102 - this process only (the measure), see the module's docstring
    from birds.harness.config import Config, Context
    from birds.harness.tools import web

    rows = []
    for cid, url, question in CASES:
        extra = {"browser_url": browser_url, "browser_token": token} if arm == "after" else {}
        cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, pin_dns=False, **extra)
        ctx = Context(config=cfg, http=httpx.Client(follow_redirects=False), request=question, message=question)
        t0 = time.monotonic()
        try:
            out, err = str(web.read_page({"url": url}, ctx)), ""
        except Exception as e:  # noqa: BLE001 - the measure records it
            out, err = "", f"{type(e).__name__}: {str(e)[:120]}"
        ok, missing = holds(out, refs[cid])
        rows.append({"id": cid, "text_ok": ok, "missing": missing, "chars": len(out), "error": err,
                     "browser": bool((ctx.step_info or {}).get("browser")), "s": round(time.monotonic() - t0, 1)})  # fmt: skip
        web.BLOCKED.clear()
        web.RENDER_FAILED.clear()
        print(json.dumps({"tool": rows[-1]}, ensure_ascii=False), flush=True)
    return rows


# ------------------------------------------------------------------ measure 2: the whole stack

_SERVER = (
    _SHIM
    + r"""
import sys, uvicorn
from birds.web.server import create_app
from birds.web.settings import Settings
uvicorn.run(create_app(Settings.from_env()), host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
"""
)


def start_browser(token: str, work: Path):
    node_path = os.environ.get("BIRD_EVAL_NODE_PATH") or "/opt/node-tools/node_modules"
    chromium = os.environ.get("BROWSER_CHROMIUM") or "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
    if not shutil.which("node") or not os.path.exists(chromium):
        raise SystemExit("node or Chromium is missing (BROWSER_CHROMIUM, BIRD_EVAL_NODE_PATH)")
    port = _port()
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "/tmp"), "BROWSER_TOKEN": token,
           "PORT": str(port), "HOST": "127.0.0.1", "NODE_PATH": node_path, "BROWSER_CHROMIUM": chromium,
           "BROWSER_UPSTREAM_PROXY": os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "",
           "BROWSER_HOME": os.environ.get("HOME", "/tmp")}  # fmt: skip
    log = open(work / "browser.log", "w")  # noqa: SIM115 - closed with the process
    p = subprocess.Popen(["node", str(ROOT / "deploy/browser/server.cjs")], env=env, stdout=log, stderr=log)
    url = f"http://127.0.0.1:{port}"
    _wait(url + "/healthz", p, 30, "local browser")
    return p, url


def start_server(arm: str, browser_url: str, token: str, work: Path):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("BIRD_", "BROWSER_"))}  # nothing of production
    env.update({"BIRD_BASE_URL": BASE_URL, "BIRD_MODEL": SERVED, "BIRD_SERVED_MODEL": SERVED, "BIRD_API_KEY": KEY,
                "BIRD_RATE_LIMIT": "0", "BIRD_PIN_DNS": "0", "BIRD_MAX_SECONDS": "300", "BIRD_ANSWER_CACHE": "off",
                "PYTHONPATH": os.environ.get("PYTHONPATH") or str(ROOT)})  # fmt: skip
    if arm == "after":
        env.update({"BIRD_BROWSER_URL": browser_url, "BIRD_BROWSER_TOKEN": token})
    port = _port()
    log = open(work / f"server-{arm}.log", "w")  # noqa: SIM115 - closed with the process
    p = subprocess.Popen([sys.executable, "-c", _SERVER, str(port)], env=env, cwd=str(work), stdout=log, stderr=log)
    url = f"http://127.0.0.1:{port}"
    _wait(url + "/", p, 90, "server")
    return p, url


def turn_row(base: str, case: tuple, refs: dict) -> dict:
    cid, url, question = case
    body = {"messages": [{"role": "user", "content": question}], "lang": "fr", "reflexion": "auto",
            "conversation_id": str(uuid.uuid4()), "agent": "auto"}  # fmt: skip
    t0 = time.monotonic()
    try:
        events = post(base, body)
    except Exception as e:  # noqa: BLE001 - recorded, the next case runs
        events = [{"type": "error", "message": f"{type(e).__name__}: {e}"[:200]}]
    steps = [e for e in events if e.get("type") == "step" and e.get("status") != "running"]
    reads = [s for s in steps if s.get("tool") == "read_page"]
    answer = next((e for e in reversed(events) if e.get("type") == "answer"), {})
    done = next((e["_t"] for e in events if e.get("type") in ("final", "answer") and "_t" in e), time.monotonic())
    text = str(answer.get("content") or "")
    ok, missing = holds(text, refs[cid])
    return {
        "id": cid, "correct": ok, "missing": missing, "s": round(done - t0, 1),
        "reads": len(reads), "reads_ok": sum(s.get("status") == "done" for s in reads),
        "browser": any((s.get("info") or {}).get("browser") for s in reads),
        "render_asked": any((s.get("arguments") or {}).get("render") is True for s in reads),
        "tools": [s.get("tool") for s in steps], "answer": text[:500],
        "errors": [str(e.get("message") or e.get("code") or "")[:160] for e in events if e.get("type") == "error"],
    }  # fmt: skip


def table(paths: list[str]) -> str:
    data = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
    names = [d["meta"]["arm"] for d in data]
    out = ["| page | " + " | ".join(f"{n} : texte · réponse · s (outil / tour)" for n in names) + " |",
           "|---|" + "---|" * len(names)]  # fmt: skip
    for cid, *_ in CASES:
        cells = []
        for d in data:
            t = next((r for r in d["tool"] if r["id"] == cid), None)
            a = next((r for r in d["turns"] if r["id"] == cid), None)
            cells.append(" · ".join([
                ("oui" if t and t["text_ok"] else "non") + (" (nav.)" if t and t["browser"] else ""),
                "juste" if a and a["correct"] else "faux",
                f"{t['s'] if t else '—'} / {a['s'] if a else '—'}",
            ]))  # fmt: skip
        out.append(f"| {cid} | " + " | ".join(cells) + " |")
    for d in data:
        g = d["aggregate"]
        out.append(f"\n**{d['meta']['arm']}** : texte obtenu {g['text_ok']}/{g['n']}, réponses justes "
                   f"{g['correct']}/{g['n']}, lectures dans le navigateur {g['browser_turns']}/{g['n']}, "
                   f"médiane {g['turn_s_median']} s par tour, {g['tool_s_median']} s par lecture.")  # fmt: skip
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--arm", choices=("before", "after"), default="after")
    ap.add_argument("--only", help="regex on case ids")
    ap.add_argument("--json")
    ap.add_argument("--no-turns", action="store_true", help="the tool alone (no model)")
    ap.add_argument("--check", action="store_true", help="the references only")
    ap.add_argument("--table", nargs="+")
    ap.add_argument("--serve", action="store_true", help="start the local browser and the server, print the "
                    "server's address and wait (for scripts/browser_ui_shot.js)")  # fmt: skip
    a = ap.parse_args(argv)
    if a.table:
        print(table(a.table))
        return 0
    import signal

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # stopped: the server and the browser are stopped too
    if a.serve:
        with tempfile.TemporaryDirectory(prefix="bird-browser-serve-") as tmp:
            token = secrets.token_urlsafe(32)
            bp, burl = start_browser(token, Path(tmp))
            sp, surl = start_server("after", burl, token, Path(tmp))
            print(f"BIRD_URL={surl}/", flush=True)
            try:
                sp.wait()
            finally:
                for p in (sp, bp):
                    p.terminate()
                    p.wait(10)
        return 0
    refs = references()
    if a.check:
        print(json.dumps(refs, ensure_ascii=False, indent=1))
        return 0
    global CASES
    CASES = [c for c in CASES if not a.only or re.search(a.only, c[0])]
    import statistics

    with tempfile.TemporaryDirectory(prefix="bird-browser-eval-") as tmp:
        work = Path(tmp)
        token = secrets.token_urlsafe(32)
        bp, burl = start_browser(token, work) if a.arm == "after" else (None, "")
        try:
            tool = tool_rows(a.arm, burl, token, refs)
            turns: list[dict] = []
            if not a.no_turns:
                print(f"endpoint awake after {warm_up()} s", flush=True)
                sp, surl = start_server(a.arm, burl, token, work)
                try:
                    for case in CASES:
                        turns.append(turn_row(surl, case, refs))
                        print(json.dumps({"turn": {k: turns[-1][k] for k in ("id", "correct", "missing", "s", "reads",
                                                                              "browser", "render_asked")}},
                                         ensure_ascii=False), flush=True)  # fmt: skip
                finally:
                    sp.terminate()
                    sp.wait(10)
        finally:
            if bp is not None:
                bp.terminate()
                bp.wait(10)
    n = len(CASES)
    agg = {"n": n, "text_ok": sum(r["text_ok"] for r in tool), "correct": sum(r["correct"] for r in turns),
           "browser_turns": sum(r["browser"] for r in turns), "render_asked": sum(r["render_asked"] for r in turns),
           "tool_s_median": round(statistics.median([r["s"] for r in tool]), 1) if tool else None,
           "turn_s_median": round(statistics.median([r["s"] for r in turns]), 1) if turns else None}  # fmt: skip
    meta = {"arm": a.arm, "model": SERVED, "date": dt.date.today().isoformat(), "references": refs["_raw"],
            "browser": "local deploy/browser/server.cjs (upstream proxy mode)" if a.arm == "after" else "off"}  # fmt: skip
    print(json.dumps(agg, ensure_ascii=False), flush=True)
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps({"meta": meta, "aggregate": agg, "tool": tool, "turns": turns},
                                           ensure_ascii=False, indent=1), encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
