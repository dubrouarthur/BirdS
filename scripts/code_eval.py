"""Live evaluation of the canvas in code mode (a page, an app, a component), on ten fixed requests.

    BIRD_BASE_URL=https://… BIRD_MODEL=… BIRD_API_KEY=… BIRD_RATE_LIMIT=0 \\
      .venv/bin/python scripts/code_eval.py --frame http://127.0.0.1:9251/ --label after --out out/code_eval.json

Runs the real web stack (the same code as the app) against the real endpoint, then runs every page the canvas got in
the real preview frame of a running Bird server (``--frame``: ``scripts/serve.py --demo``) with
``scripts/code_check.cjs``: renders, JavaScript errors (load and one click on each button), resources the frame's CSP
blocked, horizontal overflow at 390 / 768 / 1280 px. When a page has an error, the fix loop sends what « Corriger
avec Bird » sends (the first error, the canvas document) once, and checks the new version the same way. Each chat
turn counts as one generation of the budget (``--max-gens``). Nothing is judged by eye.

``--reflexion`` is « auto » by default, what the app sends (static/app.js): the canvas then reasons at its floor
(canvas_web.reasoning_floor: Chouette for Bird 35B's code). ``--reflexion off`` reproduces the first baseline (no
field, no reasoning). Each row records the level that ran (``reflexion``) and a case the endpoint never answered
(``infra``: asleep, down) is scored apart. ``--compare`` refuses two runs asked at different settings.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[1]

CASES = [  # ten fixed requests, one per kind of app; ``probe``: what code_check.cjs exercises (features)
    {"id": "landing", "ask": "Crée une landing page pour une boulangerie de quartier",
     "probe": {"expect": ["h1", "cta"]}},
    {"id": "product", "ask": "Fais une page produit pour une gourde isotherme : prix, choix de la couleur, quantité et "
     "bouton ajouter au panier", "probe": {"fill": "2", "expect": ["changes"]}},
    {"id": "dashboard", "ask": "Crée un tableau de bord des ventes mensuelles avec des cartes de chiffres clés et un "
     "graphique", "probe": {"expect": ["chart"]}},
    {"id": "form", "ask": "Code un formulaire d'inscription avec validation des champs : nom, e-mail, mot de passe",
     "probe": {"expect": ["invalid"]}},
    {"id": "converter", "ask": "Fais un convertisseur de devises en HTML et JavaScript",
     "probe": {"fill": "100", "expect": ["changes"]}},
    {"id": "kanban", "ask": "Crée une application kanban : colonnes à faire, en cours, terminé ; ajouter et déplacer "
     "des cartes", "probe": {"fill": "Tâche témoin", "expect": ["changes", "text:tâche témoin"]}},
    {"id": "quiz", "ask": "Fais un quiz de 5 questions sur la géographie de la France avec un score",
     "probe": {"expect": ["changes"]}},
    {"id": "table", "ask": "Crée un tableau de données des pays d'Europe avec tri par colonne et un filtre de "
     "recherche", "probe": {"expect": ["sort", "filter"]}},
    {"id": "weather", "ask": "Crée une page météo qui affiche les prévisions de Paris avec l'API Open-Meteo",
     "probe": {"expect": ["degree"]}},
    {"id": "pricing", "ask": "Fais une page de tarifs avec trois formules et un interrupteur mensuel / annuel",
     "probe": {"expect": ["changes"]}},
    {"id": "minisite", "ask": "Crée un minisite pour parler des Lychaons", "probe": {"expect": ["h1"]}},
    {"id": "calculator", "ask": "Code une calculatrice simple en HTML et JavaScript",
     "probe": {"expect": ["changes"]}},
    {"id": "game", "ask": "Crée un mini-jeu : attraper un carré qui bouge, avec un score et un chrono de 30 secondes",
     "probe": {"expect": ["changes"]}},
    {"id": "portfolio", "ask": "Fais une page portfolio pour une photographe, avec ses projets et un contact",
     "probe": {"expect": ["h1", "cta"]}},
    {"id": "event", "ask": "Crée une page web pour un festival de jazz : programme, lieu, billetterie",
     "probe": {"expect": ["h1", "cta"]}},
]  # fmt: skip
FIX = "Corrige cette erreur de l'aperçu : {err}"  # canvas-i18n.js « cv.fix.msg »
FIX_EN = "Fix this preview error: {err}"
# The incidents of the code review of 10/12/2026, one request each, in French and in English (``--set facts``): what
# the preview frame does (codekit._FRAME_FACTS) and the one rule on data (_FREE_RULES), measured on the page the model
# wrote. ``facts``: the checks of ``preview_facts`` that the case is about (the others are scored when they apply).
FACT_CASES = [
    {"id": "facts-kanban-fr", "lang": "fr", "facts": ["no_prompt"], "ask": "Crée une application kanban où l'on "
     "ajoute une carte en tapant son titre", "probe": {"fill": "Tâche témoin", "expect": ["text:tâche témoin"]}},
    {"id": "facts-kanban-en", "lang": "en", "facts": ["no_prompt"], "ask": "Build a kanban app where you add a card "
     "by typing its title", "probe": {"fill": "Sample task", "expect": ["text:sample task"]}},
    {"id": "facts-chrono-fr", "lang": "fr", "facts": ["real_time"], "ask": "Crée un jeu de réflexe : cliquer sur des "
     "cibles avec un chrono de 30 secondes", "probe": {"expect": ["changes"]}},
    {"id": "facts-chrono-en", "lang": "en", "facts": ["real_time"], "ask": "Build a reflex game: click targets "
     "against a 30-second timer", "probe": {"expect": ["changes"]}},
    {"id": "facts-year-fr", "lang": "fr", "facts": ["no_year_literal"], "ask": "Crée le site d'un cabinet "
     "d'architectes avec un pied de page qui affiche le copyright de l'année", "probe": {"expect": ["h1"]}},
    {"id": "facts-year-en", "lang": "en", "facts": ["no_year_literal"], "ask": "Build the website of an architecture "
     "firm with a footer showing this year's copyright", "probe": {"expect": ["h1"]}},
    {"id": "facts-canvas-fr", "lang": "fr", "facts": ["no_css_var_in_js"], "ask": "Dessine un graphique en barres "
     "dans un canvas, aux couleurs du thème clair et sombre de la page", "probe": {"expect": ["chart"]}},
    {"id": "facts-canvas-en", "lang": "en", "facts": ["no_css_var_in_js"], "ask": "Draw a bar chart in a canvas, in "
     "the colours of the page's light and dark theme", "probe": {"expect": ["chart"]}},
    {"id": "facts-api-fr", "lang": "fr", "facts": ["no_random_data", "offline_note"], "ask": "Fais une page qui "
     "affiche le taux de change euro-dollar du jour avec l'API Frankfurter", "probe": {"expect": ["h1"]}},
    {"id": "facts-api-en", "lang": "en", "facts": ["no_random_data", "offline_note"], "ask": "Make a page showing "
     "today's euro-dollar exchange rate from the Frankfurter API", "probe": {"expect": ["h1"]}},
    {"id": "facts-confirm-fr", "lang": "fr", "facts": ["no_blocking_dialog"], "ask": "Crée une liste de tâches où "
     "supprimer une tâche demande une confirmation", "probe": {"fill": "Tâche témoin", "expect": ["changes"]}},
    {"id": "facts-confirm-en", "lang": "en", "facts": ["no_blocking_dialog"], "ask": "Build a to-do list where "
     "deleting a task asks for confirmation", "probe": {"fill": "Sample task", "expect": ["changes"]}},
]  # fmt: skip
SETS = {"main": CASES, "facts": FACT_CASES}

_COMMENTS = re.compile(r"/\*[\s\S]*?\*/|(?<![:\\])//[^\n]*|<!--[\s\S]*?-->")
_SCRIPT = re.compile(r"<script\b[^>]*>([\s\S]*?)</script\s*>", re.I)


def _texts(code: dict | None) -> tuple[str, str]:
    """(all the page's text, its JavaScript only), comments taken out."""
    files = [f for f in (code or {}).get("files") or [] if isinstance(f, dict)]
    if not files and (code or {}).get("text"):
        files = [{"name": "index.html", "lang": (code or {}).get("lang") or "html", "text": code["text"]}]
    alltext = "\n".join(str(f.get("text") or "") for f in files)
    js = "\n".join(str(f.get("text") or "") for f in files if f.get("lang") in ("js", "javascript")
                   or str(f.get("name") or "").endswith(".js"))  # fmt: skip
    js += "\n" + "\n".join(m for f in files if f.get("lang") == "html" or str(f.get("name") or "").endswith(".html")
                            for m in _SCRIPT.findall(str(f.get("text") or "")))  # fmt: skip
    return _COMMENTS.sub("", alltext), _COMMENTS.sub("", js)


def preview_facts(code: dict | None) -> dict:
    """The facts of the preview frame, read in the page the model wrote: True (kept), False (an incident of
    10/12/2026 again), None (does not apply to this page). A scorer of the eval, never a rule of the harness.

    no_prompt: no prompt() (it asks nothing in the preview: the kanban's input never came); no_css_var_in_js: no
    « var(--x) » given to a canvas colour (it exists only in CSS); no_year_literal: a © year comes from
    getFullYear(), never « © 2023 »; real_time: a timer measures performance.now() / Date (a 100 ms tick counted as
    seconds); no_random_data: no Math.random in a page that reads an API (a forecast invented and shown as real);
    offline_note: a page that reads an API says « données d'exemple » / « sample data » when the call fails;
    no_blocking_dialog: no alert() / confirm() (a banner in the preview, confirm always yes)."""
    if not code:
        return {}
    text, js = _texts(code)
    api = bool(re.search(r"\bfetch\s*\(", js))
    timer = bool(re.search(r"\bset(?:Interval|Timeout)\s*\(", js)) and \
        bool(re.search(r"chrono|minuteur|timer|countdown|compte à rebours|secondes|seconds", text, re.I))  # fmt: skip
    year = re.search(r"(?:©|&copy;|copyright)\s*(?:&nbsp;|\s)*(?:19|20)\d\d", text, re.I)
    return {
        "no_prompt": not re.search(r"(?<![\w.])(?:window\.)?prompt\s*\(", js),
        "no_css_var_in_js": not re.search(r"(?:fillStyle|strokeStyle|shadowColor)\s*=\s*[`'\"]?\s*var\(\s*--", js),
        "no_year_literal": (not year or "getFullYear" in js) if (year or "getFullYear" in js) else None,
        "real_time": bool(re.search(r"performance\.now\s*\(|Date\.now\s*\(|new Date\s*\(", js)) if timer else None,
        "no_random_data": ("Math.random" not in js) if api else None,
        "offline_note": bool(re.search(r"données d.exemple|sample data|hors ligne|offline", text, re.I)) if api else None,
        "no_blocking_dialog": not re.search(r"(?<![\w.])(?:window\.)?(?:alert|confirm)\s*\(", js),
    }


def facts_failed(row: dict) -> list[str]:
    """The preview facts this row's page broke (its first version)."""
    return sorted(k for k, v in preview_facts(row.get("code")).items() if v is False)


class Live:
    """The same requests against a deployed Bird (``--live https://…``): what users get, the server's own config."""

    def __init__(self, url: str, access: str = ""):
        import httpx

        self.url = url.rstrip("/")
        self.head = {"Content-Type": "application/json", "Accept": "text/event-stream", "X-Bird-Lang": "fr"}
        if access:
            self.head["X-Bird-Access"] = access
        self.c = httpx.Client(timeout=600)

    def post(self, path: str, json: dict):
        return self.c.post(self.url + path, headers=self.head, json=json)


REFLEXION = "auto"  # --reflexion: what the app sends (static/app.js: « auto » by default); « off »: the field is omitted
LEVELS = ("auto", "colibri", "hirondelle", "faucon", "chouette", "albatros")
INFRA = ("waking", "timeout", "endpoint_down", "server", "unreachable")  # the endpoint, not the code: scored apart


def request_body(ask: str, canvas: dict | None = None, reflexion: str | None = None, lang: str = "fr") -> dict:
    """The body /api/chat gets: what the app sends (``reflexion`` « auto » by default; « off » or '' leaves the field
    out, the older clients' and the first baseline's request: no reasoning at all)."""
    level = REFLEXION if reflexion is None else reflexion
    body: dict = {"messages": [{"role": "user", "content": ask}], "lang": lang}
    if level and level != "off":
        body["reflexion"] = level
    if canvas:
        body["canvas"] = canvas
    return body


def reflexion_of(events: list[dict]) -> dict | None:
    """The Mode Réflexion level that really ran (the stream's « reflexion » event, the answer's reflexion field):
    {"level", "auto", "think_chars", "budget_chars", "cut"}, None when no level was asked."""
    first = next((e for e in events if e.get("type") == "reflexion"), None)
    answer = next((e for e in events if e.get("type") == "answer"), {})
    info = answer.get("reflexion") or {}
    if first is None and not info:
        return None
    out = {"level": (first or {}).get("level") or info.get("level"), "auto": bool((first or info).get("auto"))}
    for k in ("think_chars", "budget_chars", "cut"):
        if k in info:
            out[k] = info[k]
    return out


def infra_of(error: dict | None) -> str:
    """An endpoint state (asleep, down, slow) that stopped the turn: '' for a turn the model answered."""
    if not error:
        return ""
    code = str(error.get("code") or error.get("kind") or "")
    return code if code in INFRA else ""


def chat(client, ask: str, canvas: dict | None = None, lang: str = "fr") -> dict:
    body = request_body(ask, canvas, lang=lang)
    t0 = time.monotonic()
    r = client.post("/api/chat", json=body)
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    finals = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"]
    streams = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "stream"]
    answer = next((e for e in events if e.get("type") == "answer"), {})
    usage = next((e for e in events if e.get("type") == "usage"), {})
    return {
        "seconds": round(time.monotonic() - t0, 1),
        # a page the model wrote in the chat itself is adopted into the canvas (canvas_web._adopt): it rides on the
        # answer (canvas.doc), never streamed
        "doc": finals[-1]["doc"] if finals else ((answer.get("canvas") or {}).get("doc") or None),
        "aid": finals[-1]["aid"] if finals else (answer.get("canvas") or {}).get("aid"),
        "path": "canvas" if finals else ("chat" if (answer.get("canvas") or {}).get("doc") else None),
        "version": (answer.get("canvas") or {}).get("version") or 1,
        "snapshots": len(streams),
        "files_seen": sorted(
            {
                f.get("name")
                for e in streams
                for f in ((e.get("doc") or {}).get("code") or {}).get("files") or []
                if isinstance(f, dict)
            }
        ),
        "chat": str(answer.get("content") or "")[:400],
        "tokens": [usage.get("prompt_tokens"), usage.get("completion_tokens")],
        "steps": [s.get("tool") for s in events if s.get("type") == "step" and s.get("status") != "running"],
        "error": next((e for e in events if e.get("type") == "error"), None),
        "reflexion": reflexion_of(events),
    }


def check(frame: str, rows: list[dict], shots: str = "") -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(rows, f)
        name = f.name
    try:
        out = subprocess.run(["node", str(ROOT / "scripts" / "code_check.cjs"), frame, name] + ([shots] if shots else []), capture_output=True,
                             text=True, timeout=300, check=True).stdout  # fmt: skip
    finally:
        os.unlink(name)
    return {r["id"]: r for r in json.loads(out)}


def files_of(doc: dict | None) -> list[str]:
    c = (doc or {}).get("code") or {}
    return [f.get("name") for f in c.get("files") or []] or ([c.get("lang")] if c.get("text") else [])


def main() -> int:
    from fastapi.testclient import TestClient

    from birds.web.entry import create_app_from_env

    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", required=True, help="a running Bird server whose /canvas/frame runs the pages")
    ap.add_argument("--out", default="out/code_eval.json")
    ap.add_argument("--label", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--set", default="main", choices=tuple(SETS),
                    help="main: the 15 fixed requests; facts: the incidents of the preview frame, FR and EN")
    ap.add_argument("--max-gens", type=int, default=12)
    ap.add_argument("--no-fix", action="store_true")
    ap.add_argument("--shots", default="", help="a folder for the screenshots (360 / 1280 px, light / dark)")
    ap.add_argument("--live", default="", help="a deployed Bird (https://…): its /api/chat instead of a local app")
    ap.add_argument("--access", default=os.environ.get("BIRD_ACCESS", ""), help="access code of that server, if any")
    ap.add_argument("--compare", default="", help="an earlier run's JSON: both summaries, refused when not comparable")
    ap.add_argument("--assume-legacy", default="", choices=("",) + LEVELS + ("off",),
                    help="the Mode Réflexion the --compare run's legacy rows (written before the « asked » field) were "
                         "asked at, e.g. « auto » for code_eval_baseline_auto.json; stated, never guessed")
    ap.add_argument("--reflexion", default="auto", choices=LEVELS + ("off",),
                    help="Mode Réflexion sent with each turn: « auto » as the app (default); « off » omits the field")
    a = ap.parse_args()
    global REFLEXION
    REFLEXION = a.reflexion
    if not a.live and not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_API_KEY), or --live https://…: this script calls the real model")
        return 2
    only = {x for x in a.only.split(",") if x}
    gens = 0
    results = []
    import contextlib

    with (contextlib.nullcontext(Live(a.live, a.access)) if a.live else TestClient(create_app_from_env())) as client:
        for case in SETS[a.set]:
            if only and case["id"] not in only:
                continue
            if gens >= a.max_gens:
                print("generation budget reached")
                break
            gens += 1
            got = chat(client, case["ask"], lang=case.get("lang", "fr"))
            row = {"id": case["id"], "ask": case["ask"], "label": a.label, **{k: got[k] for k in got if k != "doc"},
                   "canvas": bool(got["doc"]), "files": files_of(got["doc"]), "asked": REFLEXION}  # fmt: skip
            if infra_of(got["error"]):
                row["infra"] = infra_of(got["error"])
            if got["doc"]:
                row["code"] = got["doc"].get("code")
                rep = check(a.frame, [{"id": case["id"], "doc": got["doc"], "probe": case.get("probe")}],
                            a.shots).get(case["id"], {})  # fmt: skip
                row["kit"] = (got["doc"].get("code") or {}).get("kit")
                row["check"] = rep
                errs = rep.get("errors") or []
                if errs and not a.no_fix and gens < a.max_gens:
                    gens += 1
                    canvas = {"aid": got["aid"], "version": got["version"], "doc": got["doc"], "open": True}
                    lg = case.get("lang", "fr")
                    fx = chat(client, (FIX_EN if lg == "en" else FIX).format(err=errs[0][:300]), canvas, lang=lg)
                    row["fix"] = {k: fx[k] for k in fx if k != "doc"} | {"canvas": bool(fx["doc"]),
                                                                       "files": files_of(fx["doc"])}  # fmt: skip
                    if fx["doc"]:
                        row["fix"]["code"] = fx["doc"].get("code")
                        row["fix"]["check"] = check(a.frame, [{"id": case["id"], "doc": fx["doc"],
                                                              "probe": case.get("probe")}]).get(case["id"])  # fmt: skip
            results.append(row)
            out = Path(a.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")  # kept case by case
            c = row.get("check") or {}
            print(json.dumps({"id": row["id"], "canvas": row["canvas"], "files": row["files"],
                              "renders": c.get("renders"), "errors": len(c.get("errors") or []),
                              "blocked": c.get("blocked"), "responsive": c.get("responsive"),
                              "design": c.get("design"), "access": c.get("a11yScore"),
                              "contrast": c.get("contrast"), "features": (c.get("features") or {}).get("pass"),
                              "kit": row.get("kit"), "level": (row.get("reflexion") or {}).get("level"),
                              "think": (row.get("reflexion") or {}).get("think_chars"), "infra": row.get("infra"),
                              "fixed": (None if "fix" not in row else not ((row["fix"].get("check") or {}).get("errors")
                                                                          or not row["fix"]["canvas"])),
                              "s": row["seconds"]}, ensure_ascii=False))  # fmt: skip
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{gens} generations — details in {out}")
    print(json.dumps(summary(results), ensure_ascii=False))
    if a.compare:
        before = json.loads(Path(a.compare).read_text(encoding="utf-8"))
        why = comparable(before, results, a.assume_legacy)
        if why:
            print(f"not comparable with {a.compare}: {why}")
            return 3
        print(json.dumps({"before": summary(before), "after": summary(results),
                          **({"assumed_legacy": a.assume_legacy} if a.assume_legacy else {})},
                         ensure_ascii=False))  # fmt: skip
    return 0


def levels(rows: list[dict]) -> dict:
    """How many cases ran at each Mode Réflexion level (« none » when no level was asked)."""
    out: dict = {}
    for r in rows:
        k = (r.get("reflexion") or {}).get("level") or "none"
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items()))


def asked_of(row: dict, assume_legacy: str = "") -> str:
    """The Mode Réflexion setting a row was asked at. A row written before the ``asked`` field (legacy) is read as
    ``assume_legacy`` when the person running the comparison states it (``--assume-legacy auto``), else as « off »
    when it ran no reasoning and « ? » when it did: never guessed from what ran."""
    if "asked" in row:
        return row["asked"]
    if assume_legacy:
        return assume_legacy
    return "off" if not row.get("reflexion") else "?"


def comparable(a: list[dict], b: list[dict], assume_legacy: str = "") -> str:
    """'' when two runs can be compared (same cases asked at the same Mode Réflexion setting), else why not: a run
    without reasoning is not a baseline for one at « auto » (code review 10/12/2026: the first baseline omitted the
    field, so the 35B coded with no reasoning, a configuration no user of the app runs). ``assume_legacy``: the
    setting the legacy rows (no ``asked`` field) were run at, stated explicitly (``--assume-legacy``)."""
    asked = lambda rows: {asked_of(r, assume_legacy) for r in rows}  # noqa: E731
    if asked(a) != asked(b):
        return f"different Mode Réflexion asked: {sorted(asked(a))} vs {sorted(asked(b))}"
    # legacy rows recorded no level either: with their setting stated, the levels are not compared (they cannot be)
    legacy = assume_legacy and any("asked" not in r for r in a + b)
    if not legacy and levels(a) != levels(b) and {r["id"] for r in a} == {r["id"] for r in b}:
        return f"different levels ran: {levels(a)} vs {levels(b)}"
    return ""


def summary(rows: list[dict]) -> dict:
    """The table of docs/CANVAS.md: per criterion, how many of the requests pass (first version, before any fix).
    A case the endpoint never answered (``infra``: asleep, down) is counted apart, never as a code failure."""
    infra = [r["id"] for r in rows if r.get("infra")]
    rows = [r for r in rows if not r.get("infra")]
    n = len(rows)
    ck = [r.get("check") or {} for r in rows]

    def count(pred) -> str:
        return f"{sum(1 for r, c in zip(rows, ck, strict=True) if pred(r, c))}/{n}"

    return {
        "canvas": count(lambda r, c: r.get("canvas")),
        "renders": count(lambda r, c: c.get("renders")),
        "no_js_error": count(lambda r, c: c.get("renders") and not c.get("errors")),
        "no_csp_block": count(lambda r, c: c.get("renders") and not c.get("blocked")),
        "responsive_360": count(lambda r, c: c.get("renders") and c.get("responsive")),
        "dark": count(lambda r, c: (c.get("rubric") or {}).get("dark")),
        "contrast_aa": count(lambda r, c: (c.get("access") or {}).get("contrast")),
        "access_5of5": count(lambda r, c: c.get("a11yScore") == 5),
        "design_mean": round(sum(c.get("design") or 0 for c in ck) / max(1, n), 2),
        "features": count(lambda r, c: (c.get("features") or {}).get("pass")),
        # the facts of the preview frame (``preview_facts``): pages that broke none, and which ones broke what
        "preview_facts": count(lambda r, c: r.get("code") and not facts_failed(r)),
        "facts_failed": {r["id"]: facts_failed(r) for r in rows if facts_failed(r)},
        "seconds_p50": sorted(r.get("seconds") or 0 for r in rows)[n // 2] if n else None,
        "completion_tokens_p50": sorted((r.get("tokens") or [0, 0])[1] or 0 for r in rows)[n // 2] if n else None,
        "levels": levels(rows),
        "infra": infra,
    }


if __name__ == "__main__":
    raise SystemExit(main())
