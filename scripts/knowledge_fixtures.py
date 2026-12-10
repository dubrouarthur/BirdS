"""Build the fixed corpus of « Bases de connaissances » (tests/fixtures/knowledge/): six fictional documents of a
fictional energy cooperative, in every format a base takes (PDF, Word, Excel, CSV, Markdown, text), French and English.

Run: .venv/bin/python scripts/knowledge_fixtures.py  (deterministic: the same bytes every time, no network). The
sources are in tests/fixtures/knowledge/src/; the questions of the fixed set in tests/evals/knowledge_cases.jsonl.
The PDF is written by ``pdf_bytes`` below (Helvetica, WinAnsi, one text layer per page): no external tool.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import sys
import textwrap
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "fixtures" / "knowledge"
SRC = OUT / "src"


def _pdf_text(s: str) -> str:
    raw = s.encode("cp1252", "replace").decode("latin-1")
    return raw.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf_bytes(pages: list[str], title: str = "") -> bytes:
    """A small, valid PDF: one page per string, Helvetica 10.5 pt, lines wrapped at 92 characters."""
    objs: list[bytes] = []

    def add(body: str | bytes) -> int:
        objs.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objs)

    font = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    bold = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    page_ids, content_ids = [], []
    pages_id_placeholder = len(objs) + 1 + 2 * len(pages)  # Pages object comes after the pages and contents
    for text in pages:
        lines: list[tuple[str, bool]] = []
        for k, para in enumerate(text.split("\n")):
            if not para.strip():
                lines.append(("", False))
                continue
            first = k == 0
            for piece in textwrap.wrap(para, 92) or [""]:
                lines.append((piece, first))
        ops = ["BT", "/F1 10.5 Tf", "14 TL", "56 790 Td"]
        for piece, strong in lines:
            ops.append(f"/F{2 if strong else 1} {13 if strong else 10.5} Tf")
            ops.append(f"({_pdf_text(piece)}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        cid = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_ids.append(cid)
        pid = add(f"<< /Type /Page /Parent {pages_id_placeholder} 0 R /MediaBox [0 0 595 842] "
                  f"/Resources << /Font << /F1 {font} 0 R /F2 {bold} 0 R >> >> /Contents {cid} 0 R >>")  # fmt: skip
        page_ids.append(pid)
    kids = " ".join(f"{p} 0 R" for p in page_ids)
    pages_id = add(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>")
    assert pages_id == pages_id_placeholder
    info = add(f"<< /Title ({_pdf_text(title)}) /Producer (Bird tests) >>")
    catalog = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n"
              .encode())  # fmt: skip
    return out.getvalue()


def _fixed_zip(data: bytes) -> bytes:
    """Office files are zips: their entries' dates are set to one fixed day (the same bytes on every run)."""
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 2, 0, 0, 0))
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = info.external_attr
            body = src.read(info.filename)
            if info.filename == "docProps/core.xml":  # the save time, written by the library: a fixed day
                body = re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*", rb"\g<1>2026-01-02T00:00:00Z", body)
            z.writestr(fixed, body)
    return out.getvalue()


def docx_bytes(title: str, sections: list[list[str]]) -> bytes:
    import docx

    d = docx.Document()
    d.core_properties.author = "Bird tests"
    d.core_properties.created = __import__("datetime").datetime(2026, 1, 2)
    d.add_heading(title, level=0)
    for head, body in sections:
        d.add_heading(head, level=1)
        for para in body.split("\n"):
            d.add_paragraph(para)
    buf = io.BytesIO()
    d.save(buf)
    return _fixed_zip(buf.getvalue())


OFFERS = [("Lumen Essentiel", 0.2196, 0), ("Lumen Local", 0.2312, 12), ("Lumen Soleil Heures creuses", 0.2054, 12),
          ("Lumen Pro", 0.1987, 24)]  # fmt: skip
KVA = [3, 6, 9, 12, 15, 18, 24, 30, 36]


def tariff_rows() -> list[list]:
    rows = [["Offre", "Puissance (kVA)", "Abonnement mensuel (€ TTC)", "Prix du kWh (€ TTC)", "Engagement (mois)"]]
    for name, kwh, months in OFFERS:
        for k in KVA:
            sub = round(9.47 + 2.31 * k + (1.5 if "Pro" in name else 0) + (0.8 if "Local" in name else 0), 2)
            rows.append([name, k, sub, kwh, months])
    return rows


def xlsx_bytes() -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Offres 2026"
    for r in tariff_rows():
        ws.append(r)
    notes = wb.create_sheet("Conditions")
    for r in (["Condition", "Détail"],
              ["Résiliation", "Sans frais après la période d'engagement ; 50 € par mois restant avant son terme."],
              ["Paiement", "Prélèvement mensuel le 10 du mois ; facture par courriel."],
              ["Origine", "Électricité 100 % renouvelable produite par les centrales de la coopérative et de partenaires "
                          "locaux, garanties d'origine incluses."],
              ["Remise sociétaire", "Les sociétaires bénéficient de 3 % de remise sur l'abonnement mensuel."]):
        notes.append(r)
    wb.properties.creator = "Bird tests"
    wb.properties.created = wb.properties.modified = __import__("datetime").datetime(2026, 1, 2)
    buf = io.BytesIO()
    wb.save(buf)
    return _fixed_zip(buf.getvalue())


SITES = ["Lyon", "Grenoble", "Valence", "Saint-Marcel", "Romans-sur-Isère", "Échirolles"]
KINDS = [("Onduleur", "redémarrage après défaut E01 (tension réseau hors plage)"),
         ("Communication", "perte de liaison avec la passerelle, E12"),
         ("Nettoyage", "salissures sur les panneaux, nettoyage programmé"),
         ("Câblage", "connecteur MC4 desserré, resserré par le technicien"),
         ("Onduleur", "surchauffe E07, ailettes nettoyées")]  # fmt: skip
SPECIAL = {
    17: ["2025-07-09", "Saint-Marcel", "Onduleur", "31", "Panne de l'onduleur central n°2, carte de puissance remplacée"],
    23: ["2025-07-28", "Grenoble", "Onduleur", "19", "Panne de l'onduleur de l'ombrière, ventilateur E21 remplacé"],
    29: ["2025-08-14", "Valence", "Météo", "72", "Épisode de grêle : 112 panneaux endommagés, remplacés sous garantie"],
    41: ["2025-10-03", "Lyon", "Sécurité", "2", "Intrusion sur le toit du gymnase Jean-Macé, aucun dégât, plainte déposée"],
    52: ["2025-11-21", "Échirolles", "Réseau", "6", "Coupure du réseau Enedis pour travaux, aucune injection possible"],
}


def incident_rows() -> list[list[str]]:
    rows = [["Date", "Site", "Type", "Durée d'arrêt (h)", "Description"]]
    for i in range(60):
        if i in SPECIAL:
            rows.append(SPECIAL[i])
            continue
        month, day = 1 + i // 5, 1 + (i * 7) % 27
        kind, what = KINDS[i % len(KINDS)]
        rows.append([f"2025-{month:02d}-{day:02d}", SITES[i % len(SITES)], kind, str(1 + (i * 3) % 7), what[0].upper() + what[1:]])
    return rows


def csv_text() -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\n")
    w.writerows(incident_rows())
    return buf.getvalue()


def build() -> dict[str, bytes]:
    report = json.loads((SRC / "rapport-annuel-2025.json").read_text(encoding="utf-8"))
    guide = json.loads((SRC / "guide-onduleur.json").read_text(encoding="utf-8"))
    return {
        "reglement-interieur.md": (SRC / "reglement-interieur.md").read_bytes(),
        "staff-handbook.txt": (SRC / "staff-handbook.txt").read_bytes(),
        "rapport-annuel-2025.pdf": pdf_bytes(report["pages"], report["title"]),
        "guide-onduleur-ON6.docx": docx_bytes(guide["title"], guide["sections"]),
        "tarifs-2026.xlsx": xlsx_bytes(),
        "incidents-2025.csv": csv_text().encode("utf-8"),
    }


def main() -> int:
    for name, data in build().items():
        (OUT / name).write_bytes(data)
        print(f"{name}: {len(data)} bytes")
    if "--copy" in sys.argv:  # the e2e spec uploads them from a temporary folder
        dest = Path(sys.argv[sys.argv.index("--copy") + 1])
        dest.mkdir(parents=True, exist_ok=True)
        for name in build():
            shutil.copy(OUT / name, dest / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
