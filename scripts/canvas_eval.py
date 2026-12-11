"""Live evaluation of the canvas against a real model endpoint (Bird S 4B), to run when the endpoint is up.

    BIRD_BASE_URL=https://… BIRD_MODEL=… BIRD_API_KEY=… .venv/bin/python -I scripts/canvas_eval.py [--out out/canvas_eval.json]

For each scripted case it runs the real web stack (HarnessBackend, the same code as the app) and records, without
judging style: whether a canvas document came out, by which path (the text format, or a trained tool call captured),
how many blocks, the parser's repairs, blocks of each kind, whether a patch kept the other blocks' ids, the time and
the tokens. The cases cover the canvas turns (create, add, shorten, targeted block, code, diagram) and two ordinary
prompts that must NOT open it. Nothing is invented: the numbers are counted from the events.

Compare the two modes the harness supports by running it twice: the default (the trained file tools withheld on a
canvas turn, the format spec in the user message) and BIRD_CANVAS_OFF=1 (ordinary turns: the trained make_slides
call, whose arguments the canvas adopts).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

BASE_DECK = """---
title: Le télétravail dans une PME
subtitle: Organisation, outils, résultats
---
# Pourquoi le télétravail
- Attentes des salariés
- Recrutement plus large
- Moins de trajets
# Organisation
- Deux jours par semaine
- Une journée d'équipe commune
- Des règles de disponibilité
# Outils
- Messagerie et visioconférence
- Documents partagés
- Accès sécurisé (VPN)
# Résultats attendus
::: chart type=bar unit="%"
Satisfaction: 78
Absentéisme: 4
:::
# Prochaines étapes
- Pilote de trois mois
- Bilan avec les équipes
- Décision en comité
"""
CASES = [
    {"id": "deck", "ask": "Fais une présentation de 5 diapositives sur le télétravail dans une PME"},
    {"id": "deck_add", "after": "deck", "ask": "ajoute une slide sur les risques"},
    {"id": "deck_short", "after": "deck_add", "ask": "plus court"},
    {"id": "deck_target", "after": "deck_short", "ask": "rends ce bloc plus percutant", "target": 2},
    {"id": "deck_theme", "after": "deck_target", "ask": "passe en thème chaleureux"},
    # ✦ « en 3 blocs » on one slide (review of 02/12/2026): that slide in cards, never the deck written again
    {"id": "deck_blocks", "after": "deck", "ask": "Mets cette diapo en 3 blocs", "target": 2, "same_count": True,
     "cards": True},
    {"id": "deck_en", "ask": "Make a 5-slide presentation about remote work in a small company", "lang": "en"},
    {"id": "deck_blocks_en", "after": "deck_en", "ask": "Structure in 3 blocks", "target": 2, "lang": "en",
     "same_count": True, "cards": True},
    {"id": "doc", "ask": "Rédige une note de synthèse sur la sobriété numérique au bureau"},
    {"id": "page", "ask": "Crée une landing page pour une boulangerie de quartier"},
    {"id": "page_fix", "after": "page", "ask": "mets le bouton en vert et ajoute un pied de page"},
    {"id": "diagram", "ask": "Dessine le schéma du processus de validation d'une note de frais"},
    {"id": "ordinary_1", "ask": "Rédige un mail de relance pour la facture 2024-118", "expect_none": True},
    {"id": "ordinary_2", "ask": "Quelle est la différence entre un CDD et un CDI ?", "expect_none": True},
]
# the owner's conversation of 29/11/2026, replayed with its history (Albatros, Mode Agent on Auto): turn 1 opens the
# page, every other turn is a new version of THE same page (v1 → v8), never the team, never a make_* file
_VELO = [w for w, _ in __import__("bench_canvas_followups").REPLAY]
CASES += [{"id": f"velo{i + 1}", "ask": w, "after": f"velo{i}" if i else None, "velo": True}
          for i, w in enumerate(_VELO)]  # fmt: skip


# a long page already open (the landing template with a 9 kB style sheet): an ordinary edit must come out whole —
# never « La réponse a été coupée », never a truncated file (birds.web.canvas_web.finish_cut_patch;
# scripts/bench_code_cut.py is the scripted counterpart)
BIG_PAGE_EDITS = [
    ("bigpage_design", "améliore le design"),
    ("bigpage_faq", "ajoute une section FAQ avant le pied de page"),
    ("bigpage_colors", "passe les couleurs en vert et arrondis les boutons"),
    ("bigpage_images", "ajoute de vraies images et améliore le design"),
    ("bigpage_en", "add a testimonials section and make the header sticky"),
]
CASES += [{"id": i, "ask": w, "after": "bigpage", "big": True} for i, w in BIG_PAGE_EDITS]


# ---- documents (docs/measures/documents-2026-12-10.md): every edit starts from the same report, and the check is
# what a reader sees: the change asked is there, every section it did not concern is byte-identical, none shortened
BASE_DOC = """---
title: Rénovation énergétique de l'école Jules Ferry
subtitle: Note de cadrage pour le conseil municipal
---
# Contexte
L'école Jules Ferry, construite en 1962, accueille 240 élèves dans trois bâtiments. Sa consommation de chauffage
atteint 210 kWh par mètre carré et par an, soit le double de la moyenne des écoles récentes de la commune. Les
enseignants signalent des salles froides en hiver et surchauffées en juin. Le budget initial du projet est de
100 000 euros, financé par la commune et une subvention de la région.
# Objectifs
- Réduire de 40 % la consommation de chauffage d'ici 2028
- Améliorer le confort d'été des salles de classe
- Sensibiliser les élèves aux économies d'énergie
# Calendrier
- Mars 2027 : diagnostic thermique et choix des entreprises
- Juillet 2027 : isolation des combles et remplacement des fenêtres
- Septembre 2027 : bilan de la première tranche
# Budget
| Poste | Montant (euros) |
| --- | --- |
| Isolation des combles | 60 000 |
| Fenêtres | 30 000 |
| Toiture | 10 000 |
# Prochaines étapes
Le conseil municipal vote le budget en janvier. Une réunion avec les parents d'élèves présentera le projet en
février, avant le lancement du diagnostic.
"""
def _upload_png() -> str:
    """An 800 × 600 picture (a gradient), as a person's upload: large enough to be read (server: image_too_small)."""
    import base64
    import io

    from PIL import Image

    im = Image.new("RGB", (800, 600))
    im.putdata([(40 + x // 4, 90 + y // 4, 150) for y in range(600) for x in range(800)])
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


PNG_1PX = _upload_png()
DOC_CASES = [
    # (id, words, check, extra body). check: (doc_before, doc_after) -> (ok, why)
    ("doc_budget", "ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027", "fact:120 000", {}),
    ("doc_fact", "précise que les travaux d'été dureront six semaines", "fact:six semaines", {}),
    ("doc_cell", "dans le tableau du budget, mets la toiture à 15 000", "cell:15 000", {}),
    ("doc_section", "ajoute une section sur les risques après le calendrier", "added_after:Calendrier", {}),
    ("doc_shorten", "raccourcis la section contexte", "shorter:Contexte", {}),
    ("doc_rewrite", "réécris la section prochaines étapes dans un ton plus formel", "changed:Prochaines étapes", {}),
    ("doc_delete", "supprime la section objectifs", "deleted:Objectifs", {}),
    ("doc_move", "déplace la section budget avant le calendrier", "moved:Budget", {}),
    ("doc_image", "ajoute mon image au document", "picture",
     {"images": [{"name": "facade-ecole.png", "url": "data:image/png;base64," + PNG_1PX}]}),
    ("doc_bitcoin", "insère une courbe du bitcoin dans ce document", "chart", {}),
    ("doc_chart_said", "ajoute un graphique de la consommation : 2022 215, 2023 210, 2024 205", "chart", {}),
    ("doc_en", "add that the budget will grow to 120,000 euros in 2027", "fact:120", {"lang": "en"}),
]
CASES += [{"id": i, "ask": w, "after": "rapport", "doc_check": c, **extra} for i, w, c, extra in DOC_CASES]


def _words(b: dict) -> int:
    from birds.canvas import dsl

    return len(dsl.block_dsl(b, ids=False).split())


def doc_check(check: str, before: dict, after: dict | None) -> tuple[bool, str]:
    """What a reader sees after a document edit: the change asked, and every other section byte-identical."""
    import json as _json

    if not after:
        return False, "no new version"
    old = {b["id"]: b for b in before["blocks"]}
    new = {b["id"]: b for b in after.get("blocks") or []}
    same = lambda i: _json.dumps(old[i], sort_keys=True) == _json.dumps(new.get(i), sort_keys=True)  # noqa: E731
    changed = [i for i in old if i in new and not same(i)]
    by_title = {b["title"]: b["id"] for b in before["blocks"]}
    shrunk = [i for i in changed if _words(new[i]) < 0.8 * _words(old[i])]
    kind, _, arg = check.partition(":")
    text = lambda b: _json.dumps(b, ensure_ascii=False)  # noqa: E731
    if kind == "fact":
        hit = [i for i in new if arg in text(new[i]).replace(" ", " ")]
        ok = bool(hit) and len(changed) <= 1 and not shrunk and all(i in new for i in old)
        return ok, f"fact in {hit}, changed {changed}, shrunk {shrunk}"
    if kind == "cell":
        bid = by_title["Budget"]
        rows = next((p["rows"] for p in new.get(bid, {}).get("parts", []) if p.get("t") == "table"), [])
        ok = any(arg in " ".join(r) for r in rows) and changed == [bid] and len(rows) == 4
        return ok, f"rows {rows}, changed {changed}"
    if kind == "added_after":
        ids = [b["id"] for b in after["blocks"]]
        at = ids.index(by_title[arg]) if by_title[arg] in ids else -1
        ok = at >= 0 and at + 1 < len(ids) and ids[at + 1] not in old and not changed and len(new) == len(old) + 1
        return ok, f"order {ids}, changed {changed}"
    if kind == "shorter":
        bid = by_title[arg]
        ok = bid in new and _words(new[bid]) < _words(old[bid]) and changed == [bid]
        return ok, f"{_words(old[bid])} → {_words(new.get(bid, {})) if bid in new else 0} words, changed {changed}"
    if kind == "changed":
        bid = by_title[arg]
        return changed == [bid] and len(new) == len(old), f"changed {changed}"
    if kind == "deleted":
        bid = by_title[arg]
        return bid not in new and not changed and len(new) == len(old) - 1, f"changed {changed}, left {list(new)}"
    if kind == "moved":
        ids = [b["id"] for b in after["blocks"]]
        ok = not changed and len(new) == len(old) and ids.index(by_title[arg]) < ids.index(by_title["Calendrier"])
        return ok, f"order {ids}, changed {changed}"
    if kind in ("picture", "chart"):
        want = "image" if kind == "picture" else "chart"
        parts = [p for i in new for p in new[i]["parts"] if i not in old or not same(i)]
        hit = [p for p in parts if p.get("t") == want and (want != "image" or p.get("file") or p.get("media"))]
        return bool(hit) and not [i for i in changed if _words(new[i]) < _words(old[i])], \
            f"{want} parts {len(hit)}, changed {changed}"
    return False, "unknown check"


def big_page() -> dict:
    from birds.canvas import code

    kit = Path(__file__).resolve().parents[1] / "birds" / "canvas" / "codekit"
    tpl = kit / "templates" / "landing"
    css = (tpl / "style.css").read_text(encoding="utf-8") + "\n" + (kit / "kit.css").read_text(encoding="utf-8")[:9000]
    files = [{"name": "index.html", "lang": "html", "text": (tpl / "index.html").read_text(encoding="utf-8")},
             {"name": "style.css", "lang": "css", "text": css[: css.rindex("}") + 1]},
             {"name": "script.js", "lang": "js", "text": (tpl / "script.js").read_text(encoding="utf-8")}]  # fmt: skip
    return {"v": 1, "kind": "code", "title": "Boulangerie du quartier", "lang": "fr", "code": code.make_code(files)}


def main() -> int:
    from fastapi.testclient import TestClient

    from birds.web.entry import create_app_from_env

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/canvas_eval.json")
    ap.add_argument("--only", default="", help="comma-separated case ids (a case's 'after' must be listed too)")
    ap.add_argument("--base-deck", action="store_true", help="patch cases start from BASE_DECK (fixed)")
    args = ap.parse_args()
    only = {x for x in args.only.split(",") if x}
    from birds.canvas import dsl

    docs: dict = {}
    from birds.web import canvas_web

    seen: list[dict] = []
    real = canvas_web.run_canvas

    def spy(*a, **kw):  # the harness's own record of how the document came out (repairs, path)
        run = real(*a, **kw)
        seen.append(dict(getattr(run, "canvas", None) or {}))
        return run

    canvas_web.run_canvas = spy
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_API_KEY): this script calls the real endpoint")
        return 2
    app = create_app_from_env()  # BIRD_CANVAS_OFF=1 is read by the settings (the deployment's gate)
    if args.base_deck:  # the patch cases on a fixed deck, without generating one first
        docs["deck"] = docs["deck_add"] = docs["deck_short"] = {"aid": "a0000000000e1", "version": 1,
                                                              "doc": dsl.parse(BASE_DECK, "deck", "fr")}  # fmt: skip
    docs["bigpage"] = {"aid": "a0000000000b1", "version": 1, "doc": big_page()}
    docs["rapport"] = {"aid": "a0000000000d1", "version": 1, "doc": dsl.parse(BASE_DOC, "doc", "fr")}
    results, velo_hist = [], []
    with TestClient(app) as client:
        for case in CASES:
            if only and case["id"] not in only:
                continue
            seen.clear()
            body = {"messages": [{"role": "user", "content": case["ask"]}], "lang": case.get("lang", "fr")}
            if case.get("images"):
                body["images"] = case["images"]
            if case.get("velo"):
                velo_hist.append({"role": "user", "content": case["ask"]})
                body.update(messages=list(velo_hist), agent="auto", reflexion="albatros")
            prev = docs.get(case.get("after"))
            if prev:
                canvas = {"aid": prev["aid"], "version": prev["version"], "doc": prev["doc"]}
                if case.get("target") and prev["doc"].get("blocks"):
                    canvas["target"] = prev["doc"]["blocks"][min(case["target"], len(prev["doc"]["blocks"]) - 1)]["id"]
                body["canvas"] = canvas
            t0 = time.monotonic()
            r = client.post("/api/chat", json=body)
            seconds = time.monotonic() - t0
            events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
            finals = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"]
            streams = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "stream"]
            answer = next((e for e in events if e.get("type") == "answer"), {})
            usage = next((e for e in events if e.get("type") == "usage"), {})
            error = next((e for e in events if e.get("type") == "error"), None)
            doc = finals[-1]["doc"] if finals else (answer.get("canvas") or {}).get("doc")
            row = {"id": case["id"], "ask": case["ask"], "http": r.status_code, "seconds": round(seconds, 1),
                   "canvas": bool(doc), "streamed_snapshots": len(streams), "error": error,
                   "tokens": [usage.get("prompt_tokens"), usage.get("completion_tokens")],
                   "steps": [s.get("tool") for s in events if s.get("type") == "step" and s.get("status") != "running"],
                   "chat": str(answer.get("content") or "")[:300]}  # fmt: skip
            got = seen[-1] if seen else {}
            row["repairs"] = got.get("repairs") or []
            row["raw"] = got.get("raw") or ""
            row["path"] = ("none" if not doc else "adopted_tool" if (answer.get("canvas") or {}).get("doc") and not finals
                           else "captured_tool" if any("model called" in x for x in row["repairs"])
                           else "json_text" if any("JSON" in x for x in row["repairs"])
                           else "direct" if case.get("after") and not row["tokens"][1]
                           else "patch_ops" if case.get("after") else "text_format")  # fmt: skip
            if doc:
                kinds = {}
                for b in doc.get("blocks") or []:
                    for p in b.get("parts") or []:
                        kinds[p["t"]] = kinds.get(p["t"], 0) + 1
                row.update(kind=doc.get("kind"), title=doc.get("title"), blocks=len(doc.get("blocks") or []),
                           parts=kinds, code_lang=(doc.get("code") or {}).get("lang"))  # fmt: skip
                if prev and doc.get("blocks") and prev["doc"].get("blocks"):
                    before = {b["id"] for b in prev["doc"]["blocks"]}
                    row["ids_kept"] = len(before & {b["id"] for b in doc["blocks"]})
                aid = finals[-1]["aid"] if finals else answer["canvas"]["aid"]
                version = (answer.get("canvas") or {}).get("version") or 1
                docs[case["id"]] = {"aid": aid, "version": version, "doc": doc}
            row["ok"] = (not row["canvas"]) if case.get("expect_none") else row["canvas"] and not error
            if case.get("same_count") and prev and doc:  # a ✦ ask keeps the number of slides
                row["ok"] = row["ok"] and len(doc.get("blocks") or []) == len(prev["doc"].get("blocks") or [])
            if case.get("cards") and doc and prev:
                tid = prev["doc"]["blocks"][min(case["target"], len(prev["doc"]["blocks"]) - 1)]["id"]
                hit = next((b for b in doc.get("blocks") or [] if b["id"] == tid), {})
                row["ok"] = row["ok"] and any(p.get("t") == "cards" for p in hit.get("parts") or [])
            if case.get("big"):
                full = str(answer.get("content") or "")
                was = {f["name"]: f["text"] for f in prev["doc"]["code"]["files"]}
                now = {f["name"]: f["text"] for f in ((doc or {}).get("code") or {}).get("files") or []}
                row["cut"] = "coupée par la limite" in full or "cut by the length limit" in full
                row["left"] = "« continue »" in full or '"continue"' in full  # a file named as left undone
                row["continued"] = any("cut by the length limit while writing" in x for x in row["repairs"])
                row["truncated"] = [n for n, t in now.items() if n in was and len(t) < len(was[n]) * 0.6
                                    or (n == "index.html" and "</html>" not in t)]  # fmt: skip
                row["ok"] = bool(finals) and not row["cut"] and not row["left"] and not row["truncated"]
                docs.pop(case["id"], None)  # every case starts from the same page
            if case.get("doc_check"):
                row["ok"], row["why"] = doc_check(case["doc_check"], prev["doc"], doc if finals else None)
                docs.pop(case["id"], None)  # every document case starts from the same report
            if case.get("velo"):
                velo_hist.append({"role": "assistant", "content": str(answer.get("content") or "")})
                row["team"] = any(str(e.get("type", "")).startswith("agent") for e in events)
                row["files_made"] = [t for t in row["steps"] if str(t).startswith("make_")]
                row["aid"] = finals[-1]["aid"] if finals else None
                row["cut"] = "coupée par la limite" in row["chat"]
                first = next((r for r in results if r["id"] == "velo1"), row)
                row["ok"] = bool(finals) and not row["team"] and not row["files_made"] and not row["cut"] and \
                    row["aid"] == first.get("aid")
            results.append(row)
            print(json.dumps({k: row[k] for k in ("id", "ok", "canvas", "blocks", "seconds", "why") if k in row},
                             ensure_ascii=False))  # fmt: skip
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(r['ok'] for r in results)}/{len(results)} ok — details in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
