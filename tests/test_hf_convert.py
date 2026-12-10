"""Converters of the 2026-12-10 dataset shortlist (docs/data/candidates-2026-12-10.md): tiny fixtures, no network.

EUR-Lex-Sum, BillSum, Nemotron-SFT-Agentic-v2 (tool calling) and the Sinabis office edit tasks (docx / xlsx /
pptx files built here, edited, re-read).
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import hf_build_sinabis_edits as E  # noqa: E402
import hf_convert_billsum as B  # noqa: E402
import hf_convert_common as C  # noqa: E402
import hf_convert_eurlexsum as X  # noqa: E402
import hf_convert_nemotron_agentic_v2 as N  # noqa: E402

from birds import schema  # noqa: E402

# ------------------------------------------------------------------ common


def _rec(i: int, user: str = "Bonjour, peux-tu m'aider à rédiger une note de synthèse claire ?") -> dict:
    return {"id": f"t-{i}", "lang": "fr", "task": "t", "thinking": False,
            "messages": [{"role": "user", "content": user},
                         {"role": "assistant", "content": "Voici une proposition de note de synthèse, structurée en trois "
                                                          "parties : le contexte, les décisions et la suite."}]}  # fmt: skip


def test_finish_drops_invalid_duplicates_and_bench_prompts():
    prov = C.Provenance(source="t", repo="r", revision="v", license="cc0-1.0", generator="human", attribution="")
    leaked = _rec(3, "Quelle est la capitale de l'Australie ?")
    g = C.Gates(bench_hashes={C.prompt_hash(leaked)}, against=set(), decon=None, contam=None, policy=C.M.DEFAULT)
    bad = {"id": "x", "lang": "fr", "task": "t", "messages": [{"role": "user", "content": "x"}]}
    recs, why = C.finish(iter(["too_long", _rec(1), _rec(2), bad, leaked]), prov, g)
    assert [r["id"] for r in recs] == ["t-1"]
    assert why["too_long"] == 1 and why["duplicate"] == 1 and why["schema"] == 1 and why["leak_bench_prompt_hash"] == 1
    assert recs[0]["source"] == "t" and recs[0]["license"] == "cc0-1.0"
    assert C.audit(recs, g) == {"leaks": 0, "duplicate_ids": 0, "schema_errors": 0}


def test_count_estimate_without_tokenizer():
    st = C.count([_rec(1)], "")
    assert st["records"] == 1 and st["tokens"] > 0 and st["method"].startswith("estimate")


# ------------------------------------------------------------------ EUR-Lex-Sum

ACT = ("RÈGLEMENT (UE) 2019/1010 DU PARLEMENT EUROPÉEN ... Le présent règlement s'applique à partir du 26 juin 2019. "
       "Les pays de l'UE communiquent les données à la Commission.")  # fmt: skip
SUMMARY = """Rapports environnementaux

SYNTHÈSE DU DOCUMENT:
Règlement (UE) 2019/1010 sur l'alignement des obligations en matière de rapports

QUEL EST L'OBJET DE CE RÈGLEMENT?
Il simplifie les obligations de rapport des autorités.Il modifie plusieurs actes.

POINTS CLÉS
Les pays de l'UE doivent :
communiquer leurs données chaque année;
publier un rapport.
Le règlement réduit la charge administrative des autorités nationales et améliore la qualité des données transmises, en alignant les calendriers de communication de plusieurs textes sur la qualité de l'air, l'eau, les déchets et la protection de la nature, afin que les informations soient comparables d'un pays à l'autre.
La Commission publie une vue d'ensemble régulière à partir des données transmises et peut adopter des actes d'exécution précisant le format des rapports, après consultation des pays de l'UE et des parties intéressées.
Coopération territoriale (CTE)Ce programme est connu sous le nom d'Interreg.
—
Le règlement 2023/999 a été modifié en 2023.

DEPUIS QUAND CE RÈGLEMENT S'APPLIQUE-T-IL?
Il s'applique depuis le 26 juin 2019. Les pays de l'UE:doivent appliquer ces règles.

DOCUMENT PRINCIPAL
Règlement (UE) 2019/1010 ... JO L 170 du 25.6.2019
"""


def test_eurlexsum_markdown_structure_and_faithfulness():
    got = X.summary_markdown(SUMMARY, ACT, "fr")
    assert not isinstance(got, str), got
    md, share = got
    assert md.startswith("# Rapports environnementaux")
    assert "## Quel est l'objet de ce règlement ?" in md and "## Points clés" in md
    assert "- communiquer leurs données chaque année;" in md and "- publier un rapport." in md
    assert "autorités. Il modifie" in md or "autorités.\nIl modifie" in md  # glued sentences split
    assert "(CTE)\nCe programme" in md  # glued sub-heading split
    assert "UE : doivent" in md
    assert "2023/999" not in md and share < 1  # an amendment the act does not carry is removed
    assert "DOCUMENT PRINCIPAL" not in md and "JO L 170" not in md  # the reference list is cut
    assert "—" not in md


def test_eurlexsum_rejects_several_acts_and_tables():
    assert (
        X.summary_markdown(SUMMARY.replace("SYNTHÈSE DU DOCUMENT", "SYNTHÈSE DES DOCUMENTS"), ACT, "fr")
        == "several_acts"
    )
    assert X.flattened_table("Pays\nFrance\nItalie\nEspagne\nTotal")
    assert not X.flattened_table("Une phrase complète.\nUne autre.")


def test_eurlexsum_refuses_evaluation_splits(tmp_path):
    p = tmp_path / "validation.json"
    p.write_text("")
    with pytest.raises(SystemExit):
        X.main(["--input", str(p), "--out", str(tmp_path / "o"), "--no-contam-gate"])


# ------------------------------------------------------------------ BillSum

BILL = """SECTION 1. SHORT TITLE.

    This Act may be cited as the ``Clean Rivers Act of 2015''.

SEC. 2. GRANTS.

    (a) In General.--The Administrator shall award grants to States
for river restoration projects
    (b) Report.--Not later than 2017, the Administrator shall report."""


def test_billsum_clean_bill_and_lead():
    bill = B.clean_bill(BILL)
    assert "“Clean Rivers Act of 2015”" in bill
    assert "award grants to States for river restoration projects" in bill  # hard wraps joined
    assert "\n(b) Report." in bill  # an enumeration stays on its own line
    ans, _ = B.summary_answer("Clean Rivers Act of 2015 - Directs the Administrator to award grants to States for "
                              "river restoration projects.Requires a report by 2017 on the restoration grants awarded "
                              "to the States.", bill)  # fmt: skip
    assert ans.startswith("**Clean Rivers Act of 2015**\n\nDirects")
    assert "projects. Requires" in ans


def test_billsum_grounding_and_years():
    bill = B.clean_bill(BILL)
    assert B.summary_answer("Establishes a federal lottery commission overseeing casinos, horseracing wagering "
                            "operations and sweepstakes promotions nationwide.", bill) == "summary_not_grounded_in_bill"  # fmt: skip
    assert B.summary_answer("Directs grants to States for river restoration in 1999. Requires a report in 1998 on "
                            "the river restoration grants to States.", bill) == "unfaithful_years"  # fmt: skip


# ------------------------------------------------------------------ Nemotron-SFT-Agentic-v2

TOOLS = [{"type": "function", "function": {"name": "get_weather", "description": "Current weather of a city.",
          "parameters": {"type": "object", "properties": {"city": {"type": "string"}, "days": {"type": "integer"}},
                         "required": ["city"]}}}]  # fmt: skip


def _nemo(source="tool_eyes", gen="DeepSeek-v3.2", args='{"city": "Lyon", "days": 2}'):
    return {"tools": TOOLS, "metadata": {"uuid": "u-1", "sdg_model": gen, "source": source}, "filter_reason": None,
            "messages": [{"role": "system", "content": ""},
                         {"role": "user", "content": "What will the weather be like in Lyon over the next two days?"},
                         {"role": "assistant", "content": "", "reasoning_content": "I should call the weather tool.",
                          "tool_calls": [{"id": "c1", "type": "function",
                                          "function": {"name": "get_weather", "arguments": args}}]},
                         {"role": "tool", "tool_call_id": "c1", "content": '{"forecast": ["sunny, 24 C", "rain, 18 C"]}'},
                         {"role": "assistant", "content": "In Lyon it will be sunny at 24 °C tomorrow, then rainy "
                                                          "with 18 °C the day after."}]}  # fmt: skip


def test_nemotron_provenance_filters():
    assert N.convert(_nemo(gen="Llama-3.3-70B"), False) == "generator_not_allowed"
    assert N.convert(_nemo(source="glaive"), False) == "seed_glaive"
    assert N.convert(_nemo(source="ultra_tools"), False) == "seed_ultra_tools"
    assert N.convert(_nemo(source="Agent-Ark/Toucan-1.5M"), False).startswith("seed_")
    assert N.seed_ok("custom_movie", False) and N.seed_ok("Agent-Ark/Toucan-1.5M", True)


def test_nemotron_converts_and_checks_argument_types():
    got = N.convert(_nemo(), False)
    assert isinstance(got, list) and got, got
    rec = {"source": "nemotron_agentic_v2", "license": "cc-by-4.0", **got[0]}
    assert schema.errors(rec) == [], schema.errors(rec)
    call = next(m for m in rec["messages"] if m.get("tool_calls"))["tool_calls"][0]["function"]
    assert call["arguments"] == {"city": "Lyon", "days": 2}
    assert rec["id"] == "nemoagv2-u-1" and rec["thinking"] is True
    assert N.convert(_nemo(args='{"city": "Lyon", "days": "2"}'), False) == "args_contradict_schema"


# ------------------------------------------------------------------ Sinabis office edits: docx


def _docx(path: Path, company: str = "Sinabis Roofing Lyon SAS") -> Path:
    import docx

    d = docx.Document()
    d.add_heading("1. Objet", level=1)
    d.add_paragraph(f"Le présent contrat lie {company} et son client.")
    d.add_heading("1.1 Détails", level=2)
    d.add_paragraph("Une précision sans importance.")
    d.add_paragraph("Une autre précision.")
    d.add_heading("2. Tarifs", level=1)
    t = d.add_table(rows=5, cols=3)
    for r, row in enumerate([("Service", "Coût", "Statut"), ("Maintenance", "75 000 €", "Validé"),
                             ("Audit", "30 000 €", "En attente"), ("Cloud", "15 000 €", "Validé"),
                             ("Formation", "5 000 €", "Planifié")]):  # fmt: skip
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    d.add_paragraph("Tableau 1: Structure des tarifs")
    d.add_paragraph(f"Signé par {company}.")
    d.save(str(path))
    return path


def test_docx_blocks_and_view(tmp_path):
    import docx

    blocks = E.docx_blocks(docx.Document(str(_docx(tmp_path / "a.docx"))))
    kinds = [b["type"] for b in blocks]
    assert kinds[:2] == ["heading", "paragraph"] and "table" in kinds and "caption" in kinds
    view = E.doc_view(blocks)
    assert "[b0] # 1. Objet" in view and "r1: Maintenance | 75 000 € | Validé" in view
    i = next(k for k, b in enumerate(blocks) if b["type"] == "table")
    assert E._table_name(blocks, i) == "« Structure des tarifs »"


@pytest.mark.parametrize("gen", [E.t_table_cell, E.t_sort_table, E.t_delete_section, E.t_replace_all])
def test_docx_tasks_apply_to_the_real_file(tmp_path, gen):
    import docx

    src = _docx(tmp_path / "a.docx")
    d = docx.Document(str(src))
    blocks = E.docx_blocks(d)
    ctx = {**E.docx_context(d), "rows_by_header": {}}
    got = None
    for seed in range(20):
        got = gen(blocks, random.Random(seed), ctx)
        if got:
            break
    assert got, gen.__name__
    kind, ins, ops = got
    assert ins and ops
    dst = tmp_path / "after.docx"
    E.apply_docx(src, dst, ops)
    assert E.check_docx(dst, E.apply_ir(blocks, ops))
    if kind == "replace_all":
        assert ops == [{"op": "replace_all", "find": "Sinabis Roofing Lyon SAS", "replace": ops[0]["replace"]}]
        assert "Lyon" not in "".join(p.text for p in docx.Document(str(dst)).paragraphs)


def test_docx_insert_row_from_same_blueprint(tmp_path):
    import docx

    blocks = E.docx_blocks(docx.Document(str(_docx(tmp_path / "a.docx"))))
    ctx = {"rows_by_header": {("Service", "Coût", "Statut"): [["Support", "9 000 €", "Validé"]]}, "other_parts": [],
           "body_text": ""}  # fmt: skip
    kind, ins, ops = E.t_insert_row(blocks, random.Random(0), ctx)
    assert kind == "insert_row" and "Support" in ins and ops[0]["cells"] == ["Support", "9 000 €", "Validé"]
    src, dst = tmp_path / "a.docx", tmp_path / "b.docx"
    E.apply_docx(src, dst, ops)
    assert E.check_docx(dst, E.apply_ir(blocks, ops))


def test_sort_keeps_total_row_last():
    rows = [["A", "N"], ["x", "3"], ["y", "1"], ["Total", "4"]]
    assert E._sort_order(rows, 1, False) == [0, 2, 1, 3]


def test_changed_number_keeps_format():
    rng = random.Random(1)
    for old in ("75 000 €", "12,5 %", "18 mois", "1 450"):
        new = E.changed_number(old, rng)
        assert new and new != old and E.parse_num(new)[3] == E.parse_num(old)[3]
    assert (
        E.changed_number("95%", random.Random(0)) and E.parse_num(E.changed_number("95%", random.Random(5)))[0] <= 100
    )


# ------------------------------------------------------------------ Sinabis: pptx


def _pptx(path: Path) -> Path:
    from pptx import Presentation
    from pptx.util import Cm

    prs = Presentation()
    for i in range(2):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        tb = s.shapes.add_textbox(Cm(1), Cm(1), Cm(10), Cm(3))
        tb.text_frame.text = "LumenSync Pro v4.2 : bilan"
        fig = s.shapes.add_textbox(Cm(1), Cm(5), Cm(5), Cm(3))
        fig.text_frame.text = "85"
        fig.text_frame.add_paragraph().text = "Étages impactés"
        s.notes_slide.notes_text_frame.text = f"Diapo {i + 1} : la version LumenSync Pro v4.2 est en cause."
    prs.save(str(path))
    return path


def test_pptx_tasks_apply_to_the_real_file(tmp_path):
    from pptx import Presentation

    src = _pptx(tmp_path / "d.pptx")
    tasks = list(E.pptx_tasks([src], tmp_path, tmp_path, 2, E.collections.Counter()))
    kinds = {t["task"] for t in tasks}
    assert kinds == {"update_figure", "replace_all"}, kinds
    rep = next(t for t in tasks if t["task"] == "replace_all")
    assert rep["ops"] == [{"op": "replace_all", "find": "LumenSync Pro v4.2", "replace": "LumenSync Pro v4.3"}]
    after = E.deck_elements(Presentation(str(tmp_path / rep["after_file"]["path"])))
    assert all("v4.2" not in e["text"] for e in after) and any(e["id"].endswith("/notes") for e in after)
    rec = E.to_sft(rep)
    assert schema.errors({"source": "s", "license": "cc-by-4.0", **rec}) == []
    assert rec["messages"][-1]["tool_calls"][0]["function"]["name"] == "edit_deck"


# ------------------------------------------------------------------ Sinabis: xlsx (Bird's workbook engine)


def _xlsx(path: Path) -> Path:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ventes"
    ws.append(["Client", "Ville", "Montant (€)", "Quantité"])
    for i, (c, v, m, q) in enumerate([("Alpha", "Lyon", 1200, 3), ("Beta", "Nantes", 800, 2), ("Gamma", "Lille", 1500, 5),
                                      ("Delta", "Nice", 950, 1), ("Epsilon", "Dijon", 400, 4), ("Zeta", "Reims", 610, 2),
                                      ("Eta", "Tours", 720, 6), ("Theta", "Rouen", 300, 3), ("Iota", "Angers", 990, 2)]):  # fmt: skip
        ws.append([c, v, m, q])
        _ = i
    wb.save(str(path))
    return path


def test_xlsx_tasks_validated_by_bird_engine(tmp_path):
    src = _xlsx(tmp_path / "w.xlsx")
    stats = E.collections.Counter()
    tasks = list(E.xlsx_tasks([src], tmp_path, 6, stats))
    assert tasks, dict(stats)
    for t in tasks:
        assert t["expect"]["cells"], t
        rec = E.to_sft(t)
        assert rec["template"] == "workbook_planner" and schema.errors({"source": "s", "license": "x", **rec}) == []
        plan = json.loads(rec["messages"][-1]["content"])
        assert plan["intent"] == "edit" and plan["patch"]["ops"]
        assert all(op["op"] != "set_cell" for op in plan["patch"]["ops"])  # mapped to set_values


def test_split_is_by_file_and_stable():
    assert E.split_of("a/b.docx") == E.split_of("a/b.docx")
    share = sum(E.split_of(f"f{i}.docx") == "eval" for i in range(2000)) / 2000
    assert 0.1 < share < 0.2


def test_layout_and_key_value_grids_are_not_data_tables():
    tab = {"type": "table", "rows": [["Réf.", "AUD-SIN-2017-0790", "Version", "2.0"], ["Date", "8 juin", "Statut", "Validé"],
                                     ["Auteur", "A. André", "Classe", "Interne"]]}  # fmt: skip
    assert not E._good_table(tab)
    kv = {"type": "table", "rows": [["Niveau de service", "Gold Tier"], ["Périmètre", "50 unités"], ["Devise", "EUR"]]}
    assert not E._good_table(kv)
    kv["rows"][0] = ["Paramètre", "Détails du projet"]
    assert E._good_table(kv)


def test_numeric_change_skipped_when_a_derived_column_would_go_stale():
    rows = [["Phase", "Initial (j)", "Nouveau (j)", "Variation (j)"], ["Achat", "10", "25", "+15"],
            ["Pose", "5", "12", "+7"], ["Tests", "3", "5", "+2"]]  # fmt: skip
    for seed in range(10):
        assert E.t_table_cell([{"id": "b0", "type": "table", "rows": rows}], random.Random(seed), {}) is None
    rows = [["N°", "Article", "Qté", "Unité"], ["1", "Spray", "3,9", "L"], ["2", "Rapport", "1", "visite"],
            ["3", "Main-d'œuvre", "5,5", "h"]]  # fmt: skip
    for seed in range(10):
        got = E.t_table_cell([{"id": "b0", "type": "table", "rows": rows}], random.Random(seed), {})
        if got:
            assert not re.search(r"« [123] »", got[1]), got[1]
