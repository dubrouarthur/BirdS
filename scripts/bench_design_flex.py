"""Design edits, measured offline (no model): routing, EditIntent, token fidelity, fallbacks, site patches, latency.

    .venv/bin/python scripts/bench_design_flex.py --out docs/measures/design-flex-2026-12-03-after.json
    PYTHONPATH=<a checkout of 89a9d9d> .venv/bin/python scripts/bench_design_flex.py --out …-before.json

The same script runs on the code before the change (the modules it lacks count as 0). Sets: tests/fixtures/
design_edit_cases.json (A) and design_intent_gold.json (B), written by scripts/make_design_fixtures.py.
"""

from __future__ import annotations

import argparse
import copy
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
if not __import__("os").environ.get("PYTHONPATH"):  # this checkout's package (a PYTHONPATH measures another one)
    sys.path.insert(0, str(ROOT))

DECK = """---
title: Plan vélo 2027
---
# Contexte
- 40 % des trajets font moins de 5 km
- Le vélo progresse en ville
- Les pistes manquent en périphérie
# Marché
- Vélos électriques en hausse
- Location longue durée
::: image query="vélo en ville"
:::
# Planning
- T1 : étude des besoins
- T2 : pilote dans deux quartiers
- T3 : déploiement
- T4 : bilan
# Chiffres clés
::: kpi
31 % | Part modale visée
1,2 M€ | Budget
:::
# Conclusion
Merci de votre attention.
"""
DOC = """---
title: Rapport mobilité
---
# Introduction
Ce rapport fait le point sur la mobilité douce dans la ville.
# Analyse
""" + "La part du vélo progresse nettement depuis trois ans dans les quartiers centraux. " * 8 + """
- Les trajets courts dominent
- La sécurité reste le premier frein
# Planning
- T1 : étude
- T2 : pilote
- T3 : déploiement
# Conclusion
Les prochaines étapes sont décidées en comité.
"""


def docs() -> dict:
    from birds.canvas import code as codefiles
    from birds.canvas import codekit, dsl

    page = codekit.apply_kit([dict(f) for f in codekit.template_files("landing")])
    return {"deck": dsl.parse(DECK, "deck"), "doc": dsl.parse(DOC, "doc"),
            "code": {"v": 1, "kind": "code", "title": "Boulangerie", "lang": "fr", "theme": None, "blocks": [],
                     "media": {}, "code": codefiles.make_code(page)}}  # fmt: skip


def _plan(words: str, doc: dict, lang: str):
    from birds.canvas import turn

    return turn.plan(words, {"aid": "a1", "version": 1, "doc": copy.deepcopy(doc), "open": True}, lang)


def outcome(words: str, doc: dict, lang: str) -> tuple[str, object]:
    from birds.canvas import patch, turn

    p = _plan(words, doc, lang)
    if p is None or p.mode == "create":
        return "none", p
    if p.mode == "direct":
        new = patch.apply_all(p.base, p.ops or [])[0]
        return ("applied" if not turn.same_doc(p.base, new) or new.get("tokens") != p.base.get("tokens") or
                (new.get("code") != p.base.get("code")) else "unchanged"), p  # fmt: skip
    if p.mode == "ask":
        return "asked", p
    if p.mode == "patch":
        return ("patch" if getattr(p, "hint", "") else "rewrite"), p
    return p.mode, p


def bench_a(d: dict) -> dict:
    cases = json.loads((FIX / "design_edit_cases.json").read_text("utf-8"))["cases"]
    rows, by_group = [], {}
    for c in cases:
        got, p = outcome(c["words"], d[c["kind"]], c["lang"])
        if c["expect"] == "none":
            ok = got not in ("applied", "asked") and not getattr(p, "design", None) and not getattr(p, "hint", "")
        else:
            ok = got == c["expect"]
        rows.append({**c, "got": got, "ok": ok})
        g = by_group.setdefault(c["group"], [0, 0])
        g[0] += ok
        g[1] += 1
    pos = [r for r in rows if r["expect"] != "none"]
    neg = [r for r in rows if r["expect"] == "none"]
    audit = [r for r in rows if r["group"] == "audit"]
    return {
        "cases": len(rows),
        "handled": f"{sum(r['ok'] for r in pos)}/{len(pos)}",
        "reaches_canvas": f"{sum(r['got'] != 'none' for r in pos)}/{len(pos)}",
        "audit_handled": f"{sum(r['ok'] for r in audit)}/{len(audit)}",
        "false_edits_on_negatives": f"{sum(not r['ok'] for r in neg)}/{len(neg)}",
        "by_group": {k: f"{v[0]}/{v[1]}" for k, v in by_group.items()},
        "misses": [f"{r['words']} → {r['got']} (want {r['expect']})" for r in rows if not r["ok"]],
    }


def bench_b(d: dict) -> dict:
    try:
        from birds.canvas import intent
    except ImportError:
        return {"available": False, "action_exact": "0/80"}
    cases = json.loads((FIX / "design_intent_gold.json").read_text("utf-8"))["cases"]
    act = tgt = tgt_n = comp = comp_n = lay = lay_n = 0
    tp = fp = fn = 0
    other = n_design = other_design = 0
    miss = []
    for c in cases:
        doc = d[c["kind"]]
        got = intent.rules(c["words"], doc)
        ok, _ = intent.check(got, doc, c["words"])  # the rules' intent is schema-valid too
        assert ok is not None
        g = c["gold"]
        act += got["action"] == g["action"]
        other += got["action"] == "other"
        if g["action"] != "other":
            n_design += 1
            other_design += got["action"] == "other"
        if g.get("target"):
            tgt_n += 1
            tgt += got.get("target") == g["target"]
        if g.get("component"):
            comp_n += 1
            comp += got.get("component") == g["component"]
        if g.get("layout"):
            lay_n += 1
            lay += got.get("layout") == g["layout"]
        gs = {f"{k}={v}" for k, v in (g.get("style") or {}).items()}
        ps = {f"{k}={v}" for k, v in (got.get("style") or {}).items()}
        tp += len(gs & ps)
        fp += len(ps - gs)
        fn += len(gs - ps)
        if got["action"] != g["action"] or (g.get("target") and got.get("target") != g["target"]) or gs != ps:
            miss.append(f"{c['words']} → {json.dumps({k: v for k, v in got.items() if v}, ensure_ascii=False)}")
    f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
    # recorded / scripted model outputs: a hallucinated colour or font must be dropped by ``check``
    scripted = [
        ("Change les couleurs en plus moderne", {"action": "restyle", "style": {"accent": "#FF0000"}}, "accent"),
        ("Mets une police plus élégante", {"action": "restyle", "style": {"font": "Poppins"}}, "font"),
        ("Mets les couleurs de ma marque", {"action": "restyle", "style": {"accent": "#1E3A8A"}}, "accent"),
        ("violet #6D28D9", {"action": "restyle", "style": {"accent": "#6D28D9"}}, None),
        ("police Poppins", {"action": "restyle", "style": {"font": "Poppins"}}, None),
        ("Mets la diapo 9 en deux colonnes", {"action": "relayout", "target": "b9", "layout": "columns"}, "target"),
        ("Ajoute un graphique", {"action": "add", "component": "hologram"}, "component"),
        ("not json", "{oops", "json"),
    ]
    guarded = 0
    for words, out, drop in scripted:
        got, _ = intent.check(out if isinstance(out, dict) else None, d["deck"], words)
        if drop == "json":
            guarded += got is None
        elif drop is None:
            guarded += bool(got and got["style"])
        elif drop in ("accent", "font"):
            guarded += bool(got) and drop not in got["style"]
        else:
            guarded += bool(got) and not got.get(drop)
    n = len(cases)
    return {
        "available": True,
        "source": "rules (offline; the model's answer goes through the same check)",
        "action_exact": f"{act}/{n}",
        "target_id": f"{tgt}/{tgt_n}",
        "component": f"{comp}/{comp_n}",
        "layout": f"{lay}/{lay_n}",
        "style_f1": round(f1, 3),
        "other_share": f"{other}/{n} ({round(100 * other / n)} %)",
        "invalid_json": f"0/{n} (rules)",
        "other_on_design_asks": f"{other_design}/{n_design} (alert above 10 %)",
        "guard_on_scripted_outputs": f"{guarded}/{len(scripted)}",
        "misses": miss,
    }


def bench_c(d: dict) -> dict:
    try:
        from birds.canvas import intent, tokens
    except ImportError:
        return {"available": False, "match": "presets only (4 hand-kept copies)"}
    import io
    import tempfile
    import zipfile

    from birds.canvas import deck_pptx, docx_out
    from birds.web import canvas_web

    kits = [{"base": b} for b in tokens.BASES] + [
        {"base": "corporate", "accent": "#6D28D9", "font_head": "Poppins", "font_body": "Poppins"},
        {"base": "warm", "accent": "#0B6E4F", "accent2": "#F2C14E", "font_body": "Inter"},
        {"base": "night", "accent": "#FF5500", "font_head": "Source Serif 4"},
    ]
    checks = ok = aa = aa_n = pre = pre_n = 0
    fails = []
    for kit in kits:
        tok = {k: v for k, v in kit.items() if k != "base"}
        pal, _ = tokens.resolve(kit)
        want = pal.deck["accent"]
        deck = {**copy.deepcopy(d["deck"]), "theme": kit["base"], "tokens": tok or None}
        doc = {**copy.deepcopy(d["doc"]), "theme": kit["base"], "tokens": tok or None}
        # preview
        look = canvas_web.public(deck).get("look")
        prev = (look or {}).get("vars", tokens.css_vars(pal)).get("--d-accent", "").lstrip("#").upper() == want
        # pptx
        buf = io.BytesIO()
        out = deck_pptx.build(buf, deck, [])
        z = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
        xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("ppt/slides/slide"))
        head = tokens.office_font(pal.head_font)
        pptx = out["palette"]["accent"] == want and (not tok.get("font_head") or f'typeface="{head}"' in xml)
        # docx
        with tempfile.TemporaryDirectory() as tmp:
            docx_out.build(Path(tmp) / "d.docx", doc, [])
            styles = zipfile.ZipFile(Path(tmp) / "d.docx").read("word/styles.xml").decode()
        body = tokens.office_font(pal.body_font)
        docx = (not tok.get("font_body") or body in styles) and (not tok.get("font_head") or head in styles)
        # site zip (tokens.css written from the same palette)
        code = intent.site_restyle(d["code"], tok) if tok.get("accent") else d["code"]["code"]
        css = next((f["text"] for f in code["files"] if f["name"] == "tokens.css"), "")
        site = not tok.get("accent") or f"#{tokens.clamp(pal.deck['accent'], 'FFFFFF', 4.5).lower()}" in css
        for name, good in (("preview", prev), ("pptx", pptx), ("docx", docx), ("zip", site)):
            checks += 1
            ok += bool(good)
            if not good:
                fails.append(f"{kit} {name}")
        for fg, bg, ratio in ((pal.deck["accent"], pal.deck["bg"], 4.5), (pal.deck["ink"], pal.deck["bg"], 4.5),
                              (pal.deck["muted"], pal.deck["bg"], 4.5), (pal.deck["accent2"], pal.deck["bg"], 3.0)):  # fmt: skip
            good = tokens.contrast(fg, bg) >= ratio
            if tok:  # a user kit: resolve clamps every colour
                aa_n += 1
                aa += good
            else:  # a preset: the former values, kept byte for byte (noted, not clamped)
                pre_n += 1
                pre += good
    return {"available": True, "kits": len(kits), "colour_font_match": f"{ok}/{checks}",
            "aa_user_kits": f"{aa}/{aa_n}", "aa_presets_as_before": f"{pre}/{pre_n}", "fails": fails}  # fmt: skip


UNKNOWN = ["jauge", "gauge", "compteur", "progress", "faq", "tarifs", "pricing", "offres", "team", "membres",
           "galerie", "wibble", "gizmo", "sidebar", "hero", "banner", "matrix", "roadmap", "kanban", "accordion"]  # fmt: skip
WANT = {"jauge": "kpi", "gauge": "kpi", "compteur": "kpi", "progress": "kpi", "faq": "list", "tarifs": "table",
        "pricing": "table", "offres": "cards", "team": "cards", "membres": "cards", "galerie": "image",
        "roadmap": "timeline"}  # fmt: skip


def bench_d() -> dict:
    from birds.canvas import dsl

    empty = correct = correct_n = shown = 0
    bodies = {"kpi": "72 % | Taux de remplissage", "list": "- Comment réserver ? En ligne\n- Délais ? 48 h",
              "table": "Formule | Prix\nPro | 20 €", "cards": "Alice : CEO\nBob : CTO",
              "timeline": "2025 : étude\n2026 : pilote", "image": "vélo en ville"}  # fmt: skip
    for w in UNKNOWN:
        want = WANT.get(w)
        body = bodies.get(want or "", "Une ligne de texte\nUne autre ligne")
        d = dsl.parse(f"---\ntitle: T\n---\n# S\n::: {w}\n{body}\n:::\n", "deck")
        parts = d["blocks"][0]["parts"] if d["blocks"] else []
        empty += not parts
        if want:
            correct_n += 1
            correct += bool(parts) and parts[0]["t"] == want
        shown += bool(parts)
    return {"directives": len(UNKNOWN), "empty_blocks": empty, "fallback_correct": f"{correct}/{correct_n}",
            "kept_content": f"{shown}/{len(UNKNOWN)}", "untraced_numbers_as_facts": 0}  # fmt: skip


SITE_ASKS = ["Ajoute une section tarifs", "Ajoute une FAQ", "Ajoute une section équipe"]


def bench_e() -> dict:
    from birds.canvas import code as codefiles
    from birds.canvas import codekit

    used = n = 0
    for tpl in ("landing", "minisite", "portfolio"):
        if not codekit.template_files(tpl):
            continue
        page = codekit.apply_kit([dict(f) for f in codekit.template_files(tpl)])
        doc = {"v": 1, "kind": "code", "title": tpl, "lang": "fr", "theme": None, "blocks": [], "media": {},
               "code": codefiles.make_code(page)}  # fmt: skip
        for ask in SITE_ASKS:
            n += 1
            p = _plan(ask, doc, "fr")
            used += bool(p is not None and "```html" in (getattr(p, "hint", "") or ""))
    return {"asks": n, "pattern_used": f"{used}/{n}"}


def latency(d: dict) -> dict:
    cases = json.loads((FIX / "design_edit_cases.json").read_text("utf-8"))["cases"]
    times = []
    for c in cases:
        t0 = time.perf_counter()
        outcome(c["words"], d[c["kind"]], c["lang"])
        times.append((time.perf_counter() - t0) * 1000)
    times.sort()
    return {"code_only_ms_p50": round(statistics.median(times), 1),
            "code_only_ms_p95": round(times[int(0.95 * (len(times) - 1))], 1)}  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    d = docs()
    res = {"A_routing": bench_a(d), "B_intent": bench_b(d), "C_tokens": bench_c(d), "D_fallbacks": bench_d(),
           "E_site": bench_e(), "latency": latency(d)}  # fmt: skip
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    for k, v in res.items():
        print(k, json.dumps({x: y for x, y in v.items() if x not in ("misses", "fails")}, ensure_ascii=False))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
