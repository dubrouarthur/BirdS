"""Demanding interactive pages in the code canvas: eight fixed requests (a 3D game, a fluid simulation, a ray-marched
shader, a flocking scene, a physics toy, an animated data visualisation, a music visualiser on generated data, a
platformer), checked in the real preview frame by ``scripts/creative_check.cjs`` (renders, 0 JavaScript error,
nothing blocked, the drawing context created, frames that advance, controls that respond, 360 px and desktop).

Two ways to run it:

    # recorded pages (a folder of <id>.html or <id>.json canvas documents): offline, no model call
    .venv/bin/python scripts/serve.py --demo --port 9251 &
    .venv/bin/python scripts/creative_eval.py --frame http://127.0.0.1:9251/ --recorded tests/fixtures/creative

    # live: the real web stack against the real model (BIRD_BASE_URL…, or --live https://a-deployed-bird), each page
    # recorded under --record so it can be checked again offline; ``--arm template`` forces the kit's templates on
    # (free creation off) to compare with ``--arm free`` for a model that may write freely (Bird 35B)
    BIRD_BASE_URL=… BIRD_MODEL=… .venv/bin/python scripts/creative_eval.py --frame http://127.0.0.1:9251/ \\
        --arm free --record out/creative/free --out out/creative_free.json

The pages under tests/fixtures/creative/ are reference pages written to check that the preview runs such pages
(vendored three.js, WebGL2, animation, input); they are not model outputs and are never counted as such.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[1]

CASES = [  # id, request (FR), what the probe exercises
    {"id": "snow-game", "ask": "Crée un jeu 3D d'hiver avec three.js : un bonhomme de neige qui ramasse des cadeaux "
     "dans une forêt enneigée, contrôles clavier et tactiles, score et chrono, neige qui tombe",
     "probe": {"keys": ["ArrowUp", "ArrowLeft", "KeyD"], "drag": True}},
    {"id": "fluid", "ask": "Fais une simulation de fluide stable sur GPU en WebGL2, qu'on remue à la souris, avec des "
     "curseurs pour la viscosité, le tourbillon et la palette",
     "probe": {"drag": True, "range": True}},
    {"id": "black-hole", "ask": "Rends un trou noir en ray marching dans un shader : lentille gravitationnelle, disque "
     "d'accrétion, caméra orbitale et curseurs de masse et d'inclinaison",
     "probe": {"drag": True, "range": True}},
    {"id": "fish-tank", "ask": "Crée un aquarium 3D : des poissons en banc (flocking), des algues qui ondulent, des "
     "bulles, et un clic pour nourrir les poissons",
     "probe": {"click": True, "drag": True}},
    {"id": "physics", "ask": "Fais un bac à sable physique : des balles qui rebondissent avec gravité et collisions, "
     "on en lance en cliquant, un curseur pour la gravité",
     "probe": {"click": True, "range": True}},
    {"id": "dataviz", "ask": "Fais une visualisation animée d'une épidémie simulée (modèle SIR) : des points qui se "
     "contaminent et les courbes S, I, R qui se tracent en direct, avec lecture/pause et un curseur de contagiosité",
     "probe": {"click": True, "range": True}},
    {"id": "visualizer", "ask": "Crée un visualiseur musical sans audio : un signal généré (accords et rythme) dessiné "
     "en spectre et en cercle qui pulse, avec tempo réglable",
     "probe": {"click": True, "range": True}},
    {"id": "platformer", "ask": "Code un petit jeu de plateforme : saut, double saut, pièces à ramasser, ennemis, "
     "trois niveaux, clavier et boutons tactiles",
     "probe": {"keys": ["ArrowRight", "Space", "ArrowLeft"], "click": True}},
    # the asks the kit's templates answer (a dashboard, an app): free creation must not lose what the kit gave them
    {"id": "dashboard", "ask": "Crée un tableau de bord de la consommation d'énergie d'une maison sur un an (données "
     "simulées, dites comme telles) : indicateurs clés, courbe mensuelle, répartition par usage, filtre par mois",
     "probe": {"click": True, "static": True}},
    {"id": "kanban-app", "ask": "Crée une application web de gestion de tâches en kanban : trois colonnes, ajout, "
     "suppression, glisser-déposer entre colonnes, compteur par colonne, sauvegarde locale",
     "probe": {"click": True, "drag": True, "static": True}},
]  # fmt: skip


def check(frame: str, rows: list[dict], shots: str = "") -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(rows, f)
        name = f.name
    try:
        out = subprocess.run(["node", str(ROOT / "scripts" / "creative_check.cjs"), frame, name] + ([shots] if shots else []),
                             capture_output=True, text=True, timeout=900, check=True).stdout  # fmt: skip
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        # the check itself failed (the frame's server gone, the browser crashed): the page is kept unchecked, the run
        # goes on (re-check later with --recorded)
        print(json.dumps({"check_failed": str(getattr(e, "stderr", "") or e)[-300:]}), file=sys.stderr)
        return {}
    finally:
        os.unlink(name)
    return {r["id"]: r for r in json.loads(out)}


def recorded(folder: Path, case_id: str) -> dict | None:
    """A recorded page: <id>.json (a canvas document as the chat sent it) or <id>.html (one self-contained file)."""
    j, h = folder / f"{case_id}.json", folder / f"{case_id}.html"
    if j.exists():
        doc = json.loads(j.read_text(encoding="utf-8"))
        return doc.get("doc", doc)
    if h.exists():
        return {"kind": "code", "code": {"files": [{"name": "index.html", "lang": "html",
                                                    "text": h.read_text(encoding="utf-8")}]}}  # fmt: skip
    return None


def lines_of(doc: dict) -> int:
    return sum(len(str(f.get("text") or "").splitlines()) for f in ((doc.get("code") or {}).get("files") or []))


def summary(rows: list[dict]) -> dict:
    n = len(rows)
    keys = ["renders", "no_js_error", "no_csp_block", "context", "frames", "controls", "fits_360"]
    out = {k: f"{sum(1 for r in rows if (r.get('check') or {}).get('pass', {}).get(k))}/{n}" for k in keys}
    out["all"] = f"{sum(1 for r in rows if (r.get('check') or {}).get('ok'))}/{n}"
    out["lines_p50"] = sorted(r.get("lines") or 0 for r in rows)[n // 2] if n else None
    fixed = [r for r in rows if r.get("fix")]
    if fixed:
        out["fixed_after_one_round"] = f"{sum(1 for r in fixed if (r['fix'].get('check') or {}).get('ok'))}/{len(fixed)}"
        good = sum(1 for r in rows if (r.get("check") or {}).get("ok") or
                   ((r.get("fix") or {}).get("check") or {}).get("ok"))  # fmt: skip
        out["all_after_fix"] = f"{good}/{n}"
    if any("path" in r for r in rows):
        out["canvas_made"] = f"{sum(1 for r in rows if r.get('canvas'))}/{n}"
        out["paths"] = {str(k): sum(1 for r in rows if r.get("path") == k) for k in ("canvas", "chat", None)
                        if any(r.get("path") == k for r in rows)}  # fmt: skip
        secs = sorted(r.get("seconds") or 0 for r in rows)
        out["seconds_p50"] = secs[n // 2] if n else None
    return out


def force_arm(arm: str) -> None:
    """``template``: the kit's template path even for a model allowed free creation (pick_kit with free_code off);
    ``free``: the model's own profile. Only for the local app (a deployed Bird runs its own configuration)."""
    if arm == "before":
        # Bird as it was before free creation: the 4B's code budgets (3 200 / 6 000 tokens), the kit's template path
        # always, and no word of the code environment in the model's system prompt
        import dataclasses

        from birds.harness import models

        own, said = models.ModelSpec.config, models.with_identity

        def config(self):
            return {**own(self), "code_tokens": 3200, "code_patch_tokens": 6000, "free_code": False}

        models.ModelSpec.config = config
        models.with_identity = lambda messages, m: said(messages, dataclasses.replace(m, code_env=None))
        return
    if arm != "template":
        return
    import dataclasses

    from birds.web import canvas_web

    pick = canvas_web.pick_kit

    def constrained(agent, words, lang, ctx=None):
        old = agent.cfg
        agent.cfg = dataclasses.replace(old, free_code=False)
        try:
            return pick(agent, words, lang, ctx)
        finally:
            agent.cfg = old

    canvas_web.pick_kit = constrained


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", required=True, help="a running Bird server whose /canvas/frame runs the pages")
    ap.add_argument("--recorded", default="", help="a folder of recorded pages: no model call")
    ap.add_argument("--record", default="", help="live: keep each page the model wrote here (<id>.json)")
    ap.add_argument("--arm", choices=("free", "template", "before"), default="free")
    ap.add_argument("--live", default="", help="a deployed Bird (https://…): its /api/chat instead of a local app")
    ap.add_argument("--access", default=os.environ.get("BIRD_ACCESS", ""))
    ap.add_argument("--only", default="")
    ap.add_argument("--no-fix", action="store_true")
    ap.add_argument("--shots", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    only = {x for x in a.only.split(",") if x}
    cases = [c for c in CASES if not only or c["id"] in only]
    rows = []
    if a.recorded:
        folder = Path(a.recorded)
        docs = [(c, recorded(folder, c["id"])) for c in cases]
        got = check(a.frame, [{"id": c["id"], "doc": d, "probe": c["probe"]} for c, d in docs if d], a.shots)
        for c, d in docs:
            rows.append({"id": c["id"], "canvas": d is not None, "lines": lines_of(d) if d else 0,
                         "check": got.get(c["id"])})  # fmt: skip
    else:
        if not a.live and not os.environ.get("BIRD_BASE_URL"):
            print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_API_KEY), --live https://…, or --recorded DIR")
            return 2
        import contextlib

        import code_eval as CE
        from fastapi.testclient import TestClient

        from birds.web.entry import create_app_from_env

        force_arm(a.arm)
        rec = Path(a.record) if a.record else None
        if rec:
            rec.mkdir(parents=True, exist_ok=True)
        with (contextlib.nullcontext(CE.Live(a.live, a.access)) if a.live else TestClient(create_app_from_env())) as client:
            for c in cases:
                got = CE.chat(client, c["ask"])
                row = {"id": c["id"], "arm": a.arm, "canvas": bool(got["doc"]), "seconds": got["seconds"],
                       "tokens": got["tokens"], "chat": got["chat"], "path": got.get("path")}  # fmt: skip
                if got["doc"]:
                    row["lines"] = lines_of(got["doc"])
                    row["kit"] = (got["doc"].get("code") or {}).get("kit")
                    if rec:
                        (rec / f"{c['id']}.json").write_text(json.dumps({"doc": got["doc"]}, ensure_ascii=False),
                                                             encoding="utf-8")  # fmt: skip
                    row["check"] = check(a.frame, [{"id": c["id"], "doc": got["doc"], "probe": c["probe"]}],
                                         a.shots).get(c["id"])  # fmt: skip
                    errs = (row["check"] or {}).get("desk", {}).get("errors") or []
                    if errs and not a.no_fix:  # what « Corriger avec Bird » sends: the first console error
                        canvas = {"aid": got["aid"], "version": got["version"], "doc": got["doc"], "open": True}
                        fx = CE.chat(client, CE.FIX.format(err=errs[0][:300]), canvas)
                        row["fix"] = {"canvas": bool(fx["doc"]), "seconds": fx["seconds"]}
                        if fx["doc"]:
                            row["fix"]["check"] = check(a.frame, [{"id": c["id"], "doc": fx["doc"],
                                                                   "probe": c["probe"]}]).get(c["id"])  # fmt: skip
                rows.append(row)
                print(json.dumps({"id": c["id"], "ok": (row.get("check") or {}).get("ok"), "path": row["path"],
                                  "lines": row.get("lines"), "kit": row.get("kit"),
                                  "seconds": row["seconds"], "tokens": row["tokens"]}, ensure_ascii=False))  # fmt: skip
    result = {"rows": rows, "summary": summary(rows), "arm": a.arm, "recorded": a.recorded or None}
    for r in rows:
        ck = r.get("check") or {}
        print(json.dumps({"id": r["id"], "ok": ck.get("ok"), "pass": ck.get("pass"), "lines": r.get("lines"),
                          "context": (ck.get("desk") or {}).get("context"),
                          "frames": (ck.get("desk") or {}).get("frames"),
                          "painted": [(ck.get(t) or {}).get("painted") for t in ("desk", "m360")],
                          "errors": ((ck.get("desk") or {}).get("errors") or [])[:2]}, ensure_ascii=False))  # fmt: skip
    print(json.dumps(result["summary"], ensure_ascii=False))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
