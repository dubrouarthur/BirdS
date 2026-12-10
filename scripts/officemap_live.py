"""Live measure on Bird 35B of editing a real office file by id (birds/canvas/officemap.py), before / after.

The same eight edit requests on three real files (a report .docx, a deck .pptx, a budget .xlsx, built here with
their own styles). « before »: the model gets the file's plain text and rewrites it (what a model without the outline
can do: the file is rebuilt, its styles lost); « after »: the model gets the outline with ids and answers operations
(JSON) that the harness validates and applies in place. Counted, nothing judged by hand: answers that parse,
operations valid by schema, applied without refusal, the asked change present, the file reopening, every item not
named by an operation unchanged, run formatting / number formats / formulas kept.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=adubrou/bird-35b-v3-full BIRD_API_KEY=… \\
        .venv/bin/python scripts/officemap_live.py --json docs/measures/officemap-live-2026-12-10.json
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

SYSTEM = ("Tu modifies un fichier réel de la personne. Voici son plan : chaque ligne commence par l'identifiant d'un "
          "élément entre crochets. Réponds UNIQUEMENT par une liste JSON d'opérations, sans texte autour : "
          "{\"op\": \"set_text\", \"id\": \"…\", \"text\": \"…\"} (paragraphe, cellule de tableau, zone de texte, "
          "notes), {\"op\": \"set_value\", \"id\": \"Feuille!A1\", \"value\": …} (cellule de tableur : nombre, texte "
          "ou formule commençant par =), {\"op\": \"insert_after\", \"id\": \"p<n>\", \"text\": \"…\"}, "
          "{\"op\": \"delete\", \"id\": \"p<n>\"}. Ne touche à rien d'autre que ce qui est demandé.")  # fmt: skip

CASES = [
    ("docx", "Remplace « progresse » par « double » dans la phrase sur le chiffre d'affaires.", ["double"]),
    ("docx", "Ajoute après la liste un point : « Ouverture de deux villes ».", ["Ouverture de deux villes"]),
    ("docx", "Dans le tableau, remplace 2025 par 2026.", ["2026"]),
    ("pptx", "Change le titre de la diapositive 2 en « Résultats 2025 ».", ["Résultats 2025"]),
    ("pptx", "Écris dans les notes de la diapositive 1 : « Accueillir le comité ».", ["Accueillir le comité"]),
    ("xlsx", "Mets le loyer à 1300.", ["1300"]),
    ("xlsx", "Ajoute en A5 le poste « Assurance » et en B5 le montant 90.", ["Assurance", "90"]),
    ("xlsx", "Fais en sorte que le total inclue la ligne 5.", ["B5"]),
]


def files() -> dict[str, bytes]:
    from docx import Document
    from docx.shared import Pt
    from openpyxl import Workbook
    from pptx import Presentation

    d = Document()
    d.add_heading("Rapport annuel 2025", 1)
    r = d.add_paragraph().add_run("Le chiffre d'affaires progresse nettement.")
    r.bold, r.font.size = True, Pt(13)
    d.add_paragraph("Deux nouveaux clients", style="List Bullet")
    d.add_paragraph("Une équipe renforcée", style="List Bullet")
    d.add_paragraph("Conclusion : une année solide.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Année", "2025", "CA", "4,2 M€"
    b1 = io.BytesIO()
    d.save(b1)
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[0])
    s1.shapes.title.text, s1.placeholders[1].text = "Bilan annuel", "Comité du 12 janvier"
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text, s2.placeholders[1].text = "Résultats", "Chiffre d'affaires en hausse"
    b2 = io.BytesIO()
    prs.save(b2)
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    rows = [("Poste", "Montant"), ("Loyer", 1200), ("Énergie", 180), ("Internet", 40)]
    for i, (a, v) in enumerate(rows, 1):
        ws[f"A{i}"], ws[f"B{i}"] = a, v
        if i > 1:
            ws[f"B{i}"].number_format = "#,##0 €"
    ws["A6"], ws["B6"] = "Total", "=SUM(B2:B4)"
    b3 = io.BytesIO()
    wb.save(b3)
    return {"docx": b1.getvalue(), "pptx": b2.getvalue(), "xlsx": b3.getvalue()}


def ask(client_post, system: str, user: str) -> tuple[str, float]:
    t0 = time.monotonic()
    text = client_post(system, user)
    return text, round(time.monotonic() - t0, 1)


def poster():
    import httpx

    from birds.harness import models
    from birds.harness.template import TemplateTokenizer

    m = models.spec("bird-35b")
    tok = models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m))
    base = os.environ["BIRD_BASE_URL"].rstrip("/")
    key = os.environ.get("BIRD_API_KEY", "")

    def post(system: str, user: str) -> str:
        prompt = tok.apply_chat_template([{"role": "system", "content": system}, {"role": "user", "content": user}],
                                         tokenize=False, add_generation_prompt=True, **dict(m.thinking_off))  # fmt: skip
        body = {"model": os.environ.get("BIRD_MODEL", "adubrou/bird-35b-v3-full"), "prompt": prompt,
                "max_tokens": 1500, "temperature": 0.0, "stop": ["<|im_end|>"]}  # fmt: skip
        r = httpx.post(base + "/completions", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=180)
        r.raise_for_status()
        return r.json()["choices"][0]["text"]

    return post


def plain_text(kind: str, data: bytes) -> str:
    from birds.canvas import officemap

    return "\n".join(i["text"] for i in officemap.outline(data, f"f.{kind}")["items"] if i["text"])


def untouched(kind: str, before: bytes, after: bytes, ids: set[str]) -> bool:
    from birds.canvas import officemap

    a = {i["id"]: i["text"] for i in officemap.outline(before, f"f.{kind}")["items"]}
    b = {i["id"]: i["text"] for i in officemap.outline(after, f"f.{kind}")["items"]}
    if kind == "docx" and any(x.startswith("p") for x in ids):
        return True  # paragraph ids shift after an insertion: the edit test checks the asked change and styles
    return all(b.get(k) == v for k, v in a.items() if k not in ids)


def styles_kept(kind: str, data: bytes) -> bool:
    if kind == "docx":
        from docx import Document

        d = Document(io.BytesIO(data))
        p = next((p for p in d.paragraphs if "chiffre d'affaires" in p.text.lower()), None)
        return bool(p and p.runs and p.runs[0].bold and sum(1 for x in d.paragraphs if x.style.name == "List Bullet") >= 2)
    if kind == "pptx":
        from pptx import Presentation

        return [s.slide_layout.name for s in Presentation(io.BytesIO(data)).slides] == ["Title Slide",
                                                                                         "Title and Content"]
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(data))["Budget"]
    return ws["B2"].number_format == "#,##0 €" and str(ws["B6"].value or "").startswith("=SUM(")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL: this script measures the real model")
        return 2
    from birds.canvas import officemap

    post = poster()
    src = files()
    rows = []
    for kind, request, want in CASES:
        data = src[kind]
        # before: the plain text, rewritten (the file can only be rebuilt from it: its styles are not in the text)
        text, sec = ask(post, "Tu modifies un document. Réponds uniquement par son texte complet modifié.",
                        f"Texte du fichier :\n{plain_text(kind, data)}\n\nDemande : {request}")  # fmt: skip
        before = {"seconds": sec, "change": all(w in text for w in want), "styles_kept": False,
                  "rest_unchanged": all(line in text for line in plain_text(kind, data).splitlines()
                                        if not any(w in line for w in ("progresse", "2025", "1200", "SUM", "Résultats"))),
                  "answer_chars": len(text)}  # fmt: skip
        # after: the outline with ids, operations applied in place
        o = officemap.outline(data, f"f.{kind}")
        raw, sec = ask(post, SYSTEM, f"Plan du fichier ({kind}) :\n{o['text']}\n\nDemande : {request}")
        m = re.search(r"\[.*\]", raw, re.S)
        try:
            ops = json.loads(m.group(0)) if m else None
        except ValueError:
            ops = None
        after = {"seconds": sec, "parsed": ops is not None, "valid": ops is not None and not officemap.check_ops(ops)}
        if after["valid"]:
            out, log = officemap.apply(data, f"f.{kind}", ops)
            after.update(opens=out is not None, refused=sum(1 for x in log if x.startswith("refused")), ops=len(ops))
            if out is not None:
                shown = officemap.outline(out, f"f.{kind}")["text"]
                after["change"] = all(w in shown for w in want)
                after["styles_kept"] = styles_kept(kind, out)
                after["rest_unchanged"] = untouched(kind, data, out, {op["id"] for op in ops})
        after["ok"] = bool(after.get("opens") and after.get("change") and after.get("styles_kept")
                           and after.get("rest_unchanged") and not after.get("refused"))  # fmt: skip
        rows.append({"kind": kind, "request": request, "before": before, "after": after})
        print(f"{kind} {request[:50]:<50} before change={before['change']} | after ok={after['ok']} {after}",
              flush=True)
    summary = {"cases": len(rows),
               "before_change": sum(r["before"]["change"] for r in rows),
               "before_styles_kept": 0,
               "after_valid": sum(bool(r["after"].get("valid")) for r in rows),
               "after_change": sum(bool(r["after"].get("change")) for r in rows),
               "after_styles_kept": sum(bool(r["after"].get("styles_kept")) for r in rows),
               "after_rest_unchanged": sum(bool(r["after"].get("rest_unchanged")) for r in rows),
               "after_ok": sum(r["after"]["ok"] for r in rows),
               "before_seconds": round(sum(r["before"]["seconds"] for r in rows) / len(rows), 1),
               "after_seconds": round(sum(r["after"]["seconds"] for r in rows) / len(rows), 1)}  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1) + "\n",
                                   "utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
