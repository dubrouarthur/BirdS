"""Training examples for the office editing tools (birds/harness/officetools.py): a first, small, procedural set.

    .venv/bin/python scripts/build_office_edit.py --out out/office_edit [--seed 0 --n 60]

Why: CLAUDE.md, « un nouveau module = une entrée de catalogue + des exemples d'entraînement + des cas d'évaluation ».
``edit_office_file`` and ``run_office_script`` are offered to Bird 35B by their schema today (function calling);
these records are what a fine-tune learns the behaviour from, and what the measured live runs of 11/12/2026 showed
a model needs to see (docs/measures/documents-2026-12-11.md):

- read the file's map first (read_file), then ONE edit_office_file call that holds every change asked;
- a cell or a row that exists is filled with set_text on its id (never a new row), a formula is written in A1;
- the theme is changed with set_theme, never by rebuilding the deck with make_slides;
- the final answer says only what the harness's report shows, and says what was refused.

Every record is a trajectory the HARNESS executed: the file is built here (python-docx / python-pptx / openpyxl),
the map is ``officemap.outline`` of it, the operations are applied by ``officetools.edit`` on a real workspace, the
tool result is the report the harness built by opening the result again, and the final answer is the harness's own
statement (``officetools.statement``). Nothing is written by hand but the request and the operations, and a record
whose operations are refused, or whose result fails its own check, is dropped (``build``).

The files and the requests are NOT those of the evaluation cases (evals/office_edit/cases.json: an orchard's plan,
Acme's report, 2026 sales): other subjects, other names, drawn from the banks below. Format: ``birds/schema.py``
(structured ``tool_calls``), like birds/synth/tools_v2.py.

Status: a stub (three families, FR and EN, a few dozen distinct records). The script family (run_office_script),
paged reading of long files, restoring a version and corrected refusals are listed in ``TODO`` and not generated.
"""

from __future__ import annotations

import hashlib
import io
import random
import tempfile
from pathlib import Path

SOURCE = "bird-synth-office-edit"
LICENSE = "proprietary-synthetic"
TODO = ("run_office_script trajectories (a failing script, its error, the fixed script)",
        "a long file read by pages (read_file start=…)",
        "restoring an earlier version (operations: [] on name-v1.ext)",
        "a refused operation corrected in a second call",
        "a follow-up turn on the version the last turn made")  # fmt: skip

SYSTEM = {
    "fr": "Tu es Bird, un assistant conçu en France. Un fichier Word, PowerPoint ou Excel de la conversation se "
          "modifie sur place (edit_office_file après read_file), jamais en le refaisant. Ne dis que ce que le "
          "rapport de l'outil montre.",
    "en": "You are Bird, an assistant designed in France. A Word, PowerPoint or Excel file of the conversation is "
          "changed in place (edit_office_file after read_file), never rebuilt. Say only what the tool's report shows.",
}  # fmt: skip

COMPANIES = ("Hélios", "Tamaris", "Borée", "Calypso", "Novalis", "Armor", "Séquoia", "Mistral")
NEW_NAMES = ("Altaïr", "Persée", "Cassiopée", "Véga", "Sirius", "Antarès")
TOWNS = ("Nantes", "Rennes", "Dijon", "Tours", "Angers", "Reims", "Pau", "Metz")
TOPICS = {
    "fr": (("Bilan logistique", ("Entrepôts", "Transport", "Délais")), ("Plan de formation", ("Besoins", "Sessions", "Budget")),
           ("Projet d'atelier", ("Machines", "Sécurité", "Calendrier")), ("Revue qualité", ("Audits", "Écarts", "Actions"))),
    "en": (("Logistics review", ("Warehouses", "Transport", "Lead times")), ("Training plan", ("Needs", "Sessions", "Budget")),
           ("Workshop project", ("Machines", "Safety", "Schedule")), ("Quality review", ("Audits", "Gaps", "Actions"))),
}  # fmt: skip
MONTHS = {"fr": ("Janvier", "Février", "Mars", "Avril", "Mai", "Juin"), "en": ("January", "February", "March", "April", "May", "June")}


def _docx(rng: random.Random, lang: str) -> tuple[bytes, str, dict]:
    from docx import Document

    co = rng.choice(COMPANIES)
    towns = rng.sample(TOWNS, 3)
    d = Document()
    d.add_heading(f"Rapport {co} 2027" if lang == "fr" else f"{co} report 2027", 0)
    d.add_paragraph(f"{co} a ouvert deux agences cette année." if lang == "fr" else f"{co} opened two branches this year.")
    t = d.add_table(rows=4, cols=2)
    t.style = "Table Grid"
    t.cell(0, 0).text, t.cell(0, 1).text = ("Ville", "Effectif") if lang == "fr" else ("Town", "Staff")
    for i, town in enumerate(towns, 1):
        t.cell(i, 0).text = town
        if i != 2:
            t.cell(i, 1).text = str(rng.randint(12, 90))
    d.add_paragraph(f"Les équipes de {co} restent mobilisées." if lang == "fr" else f"The teams of {co} stay committed.")
    d.sections[0].header.paragraphs[0].text = f"{co} — document interne" if lang == "fr" else f"{co} — internal document"
    out = io.BytesIO()
    d.save(out)
    slug = co.lower().replace("é", "e").replace("ï", "i")
    return out.getvalue(), f"rapport_{slug}.docx" if lang == "fr" else f"report_{slug}.docx", {"co": co, "town": towns[1]}


def _pptx(rng: random.Random, lang: str) -> tuple[bytes, str, dict]:
    from pptx import Presentation
    from pptx.util import Inches

    title, parts = rng.choice(TOPICS[lang])
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = title
    for p in parts:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = p
        s.placeholders[1].text = ("Constat\nProposition" if lang == "fr" else "Finding\nProposal")
    tb = s.shapes.add_table(2, 2, Inches(1), Inches(4.2), Inches(6), Inches(1)).table
    tb.cell(0, 0).text, tb.cell(0, 1).text = ("Poste", "k€") if lang == "fr" else ("Item", "k€")
    tb.cell(1, 0).text, tb.cell(1, 1).text = parts[0], str(rng.randint(10, 80))
    out = io.BytesIO()
    prs.save(out)
    name = title.lower().replace(" ", "_").replace("'", "_").replace("é", "e") + ".pptx"
    return out.getvalue(), name, {"title": title, "parts": parts}


def _xlsx(rng: random.Random, lang: str) -> tuple[bytes, str, dict]:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Suivi" if lang == "fr" else "Tracking"
    ws.append(["Mois", "Recettes", "Dépenses"] if lang == "fr" else ["Month", "Income", "Expenses"])
    n = rng.randint(4, 6)
    for m in MONTHS[lang][:n]:
        ws.append([m, rng.randint(20, 90) * 100, rng.randint(10, 60) * 100])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), ("suivi_budget.xlsx" if lang == "fr" else "budget_tracking.xlsx"), {"sheet": ws.title, "rows": n}


def _case(rng: random.Random, family: str, lang: str) -> dict:
    """{"data", "name", "ask", "ops", "check"}: a file, a request and the operations that do it, all of them."""
    fr = lang == "fr"
    if family == "docx":
        data, name, f = _docx(rng, lang)
        new, staff = rng.choice(NEW_NAMES), str(rng.randint(15, 80))
        end = (f"Conclusion : {new} poursuit son développement en 2028." if fr else
               f"Conclusion: {new} keeps growing in 2028.")  # fmt: skip
        ask = (f"dans {name}, remplace partout « {f['co']} » par « {new} », complète l'effectif de {f['town']} "
               f"({staff}) et ajoute à la fin : {end}" if fr else
               f"in {name}, replace \"{f['co']}\" with \"{new}\" everywhere, fill in the staff of {f['town']} "
               f"({staff}) and add at the end: {end}")  # fmt: skip
        ops = [{"op": "replace_text", "find": f["co"], "replace": new},
               {"op": "set_text", "id": "t1.r3.c2", "text": staff},  # the row exists: its cell is filled
               {"op": "insert_after", "id": "p3", "text": end}]  # fmt: skip
        return {"data": data, "name": name, "ask": ask, "ops": ops,
                "check": lambda text: new in text and f["co"] not in text and staff in text}  # fmt: skip
    if family == "pptx":
        data, name, f = _pptx(rng, lang)
        risk = ("Risques", ["Retard fournisseur", "Budget dépassé"]) if fr else ("Risks", ["Late supplier", "Budget overrun"])
        colour = rng.choice(("1F6FEB", "0F766E", "B45309", "7C3AED"))
        new_title = f"{f['parts'][1]} 2028"
        ask = (f"dans {name} : renomme la diapo 3 en « {new_title} », ajoute une diapo « {risk[0]} » après elle "
               f"et passe la couleur d'accent en #{colour}" if fr else
               f"in {name}: rename slide 3 to \"{new_title}\", add a \"{risk[0]}\" slide after it and set the "
               f"accent colour to #{colour}")  # fmt: skip
        ops = [{"op": "set_text", "id": "s3.1", "text": new_title},
               {"op": "add_slide", "id": "s3", "title": risk[0], "bullets": risk[1]},
               {"op": "set_theme", "colors": {"accent1": colour}}]  # fmt: skip
        return {"data": data, "name": name, "ask": ask, "ops": ops,
                "check": lambda text: new_title in text and risk[0] in text}  # fmt: skip
    data, name, f = _xlsx(rng, lang)
    sh, last = f["sheet"], f["rows"] + 1
    head = "Solde" if fr else "Balance"
    ask = (f"dans {name}, ajoute une colonne {head} = recettes - dépenses et une ligne de total avec des formules"
           if fr else f"in {name}, add a {head} column = income - expenses and a total row with formulas")  # fmt: skip
    ops = [{"op": "set_value", "id": f"{sh}!D1", "value": head},
           {"op": "set_value", "id": f"{sh}!D2:D{last}", "value": "=B2-C2"},  # A1, written for the first cell
           {"op": "add_rows", "id": f"{sh}!", "rows": [["Total", f"=SUM(B2:B{last})", f"=SUM(C2:C{last})",
                                                         f"=SUM(D2:D{last})"]]}]  # fmt: skip
    return {"data": data, "name": name, "ask": ask, "ops": ops, "check": lambda text: "=B2-C2" in text and "=SUM(D2" in text}


def _call(name: str, args: dict) -> dict:
    return {"type": "function", "function": {"name": name, "arguments": args}}


def record(rng: random.Random, family: str, lang: str) -> dict | None:
    """One executed trajectory, or None when the harness refused an operation or the result fails its check."""
    from birds.canvas import officemap
    from birds.harness import officetools
    from birds.harness.config import Config, Context

    c = _case(rng, family, lang)
    with tempfile.TemporaryDirectory() as d:
        ws = Path(d)
        (ws / c["name"]).write_bytes(c["data"])
        ctx = Context(config=Config(workspace=ws, audit_file=None), http=None, lang=lang)
        ctx.agent_first = True
        got = officetools.resolve(ws, c["name"])
        read = officetools.read_map(ctx, got[0], got[1], got[2])
        run = type("Run", (), {"lang": lang, "flagged": False})()
        try:
            report = officetools.edit(None, {"path": c["name"], "operations": c["ops"]}, run, ctx)
        except Exception:  # noqa: BLE001 - refused by the harness: not an example
            return None
        entry = ctx.office_reports[-1]
        if entry["report"]["refused"] or not entry["delivered"]:
            return None
        after = (ws / entry["path"]).read_bytes()
        if not c["check"](officemap.outline(after, entry["file"])["text"]):
            return None
        answer = officetools.statement(entry, lang)
    note = f"[{'Fichier joint' if lang == 'fr' else 'Attached file'} : {c['name']}]"
    tools = [{"type": "function", "function": {"name": "read_file", "description": "Read a file of the conversation.",
                                               "parameters": {"type": "object", "required": ["path"],
                                                              "properties": {"path": {"type": "string"}}}}},
             *officetools.schemas(False)]  # fmt: skip
    msgs = [{"role": "system", "content": SYSTEM[lang]},
            {"role": "user", "content": c["ask"] + "\n\n" + note},
            {"role": "assistant", "content": "", "tool_calls": [_call("read_file", {"path": c["name"]})]},
            {"role": "tool", "content": read},
            {"role": "assistant", "content": "", "tool_calls": [_call("edit_office_file", {"path": c["name"],
                                                                                          "operations": c["ops"]})]},
            {"role": "tool", "content": report},
            {"role": "assistant", "content": answer}]  # fmt: skip
    rid = hashlib.blake2b(f"{family}|{lang}|{c['ask']}".encode(), digest_size=6).hexdigest()
    return {"id": f"oe-{family}-{rid}", "source": SOURCE, "license": LICENSE, "lang": lang, "task": "tools_office_edit",
            "thinking": False, "tools": tools, "messages": msgs,
            "meta": {"sub": family, "calls": ["read_file", "edit_office_file"], "executed": True,
                     "counts": entry["report"]["counts"]}}  # fmt: skip


def build(n: int = 60, seed: int = 0) -> tuple[list[dict], dict]:
    """(records, stats): ``n`` attempts spread over the families and the two languages (~35 % English), duplicates
    and dropped trajectories counted."""
    from birds.schema import errors

    rng = random.Random(seed)
    out, seen, stats = [], set(), {"asked": n, "dropped": 0, "duplicate": 0, "invalid": 0, "by_family": {}}
    for i in range(n):
        family = ("docx", "pptx", "xlsx")[i % 3]
        lang = "en" if rng.random() < 0.35 else "fr"
        rec = record(rng, family, lang)
        if rec is None:
            stats["dropped"] += 1
        elif rec["id"] in seen:
            stats["duplicate"] += 1
        elif errors(rec):
            stats["invalid"] += 1
        else:
            seen.add(rec["id"])
            out.append(rec)
            stats["by_family"][family] = stats["by_family"].get(family, 0) + 1
    stats["kept"] = len(out)
    return out, stats
