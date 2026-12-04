"""Regenerate the data-analysis fixtures (deterministic). Run: .venv/bin/python -I tests/fixtures/data/make_fixtures.py"""

import datetime as dt
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent


def fr(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",")


def ventes() -> None:
    random.seed(7)
    regions = ["Nord", "Sud", "Est", "Ouest", "Île-de-France"]
    products = [("Alpha", 120.0), ("Beta", 85.5), ("Gamma", 42.0), ("Delta", 310.0), ("Epsilon", 19.9), ("Zeta", 64.0)]
    clients = [
        "Durand SA",
        "Martin & Fils",
        "Petit SARL",
        "Bernard Industries",
        "Robert Conseil",
        "Richard Énergie",
        "Dubois Logistique",
        "Moreau Santé",
        "Laurent Bâtiment",
        "Simon Retail",
        "Michel Agro",
        "Lefebvre Tech",
    ]
    reps = ["Camille", "Hugo", "Léa", "Nathan"]
    lines = [
        "Export ERP — ventes 2024-2025",
        "",
        "Date;Région;Produit;Client;Commercial;Quantité;Prix unitaire (€);CA (€);Remise",
    ]
    d0 = dt.date(2024, 1, 2)
    for i in range(480):
        d = d0 + dt.timedelta(days=int(i * 728 / 480) + random.randint(0, 1))
        r = random.choice(regions)
        p, price = random.choice(products)
        c, rep = random.choice(clients), random.choice(reps)
        q = random.randint(1, 40)
        if d.year == 2025:
            q = int(q * 1.12) + 1
        if r == "Île-de-France":
            q += 5
        ca = round(q * price * (1 - 0.05 * random.randint(0, 2)), 2)
        rem = random.choice(["0 %", "5 %", "10 %", "-"])
        lines.append(f"{d.strftime('%d/%m/%Y')};{r};{p};{c};{rep};{q};{fr(price)};{fr(ca)};{rem}")
        if i == 200:
            lines.append("")
    (HERE / "ventes.csv").write_text("﻿" + "\n".join(lines) + "\n", encoding="utf-8")


def xlsx_merged() -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Synthèse"
    ws["A1"] = "Budget par service (k€)"
    ws.append([])
    ws.append(["Service", "2024", None, "2025", None])
    ws.append([None, "Prévu", "Réel", "Prévu", "Réel"])
    ws.merge_cells("A3:A4")
    ws.merge_cells("B3:C3")
    ws.merge_cells("D3:E3")
    data = [("Marketing", 120, 131.5), ("Ventes", 340, 322), ("R&D", 510, 548.25), ("RH", 95, 91), ("IT", 210, 236)]
    for name, a, b in data:
        ws.append([name, a, b, round(a * 1.08, 2), round(b * 1.05, 2)])
    ws.append(["Total", sum(x[1] for x in data), sum(x[2] for x in data), None, None])
    wb.save(HERE / "budget_fusion.xlsx")


def classeur_ventes(path: Path | None = None) -> None:
    """The spreadsheet module's test workbook (docs/SPREADSHEET.md): a merged title, the header in row 3, formulas,
    € formats, conditional formatting, a list validation, frozen panes, a native chart, an Excel table, a defined
    name — and 12 seeded faults the audit must find (tests/test_workbook_audit.py):

    1 F9 inconsistent formula (=D9*E8)       5 G7 VLOOKUP without FALSE, unsorted key   9 row 15 duplicates row 14
    2 F10 division by zero (=D10/0)          6 A8 a date typed as text                  10 H: the rate's reference drifts
    3 F12 a number typed in a formula column 7 D6 a number stored as text               11 G13 #N/A (not in Prix)
    4 G5 VLOOKUP column index out of range   8 F16 the total stops before the last row  12 H11 #REF!
    """
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table, TableStyleInfo

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ventes"
    ws["A1"] = "Rapport ventes 2025"
    ws.merge_cells("A1:H1")
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    ws.append(["Date", "Région", "Produit", "Qté", "Prix", "CA", "Tarif", "Remise"])
    for c in range(1, 9):
        ws.cell(3, c).font = Font(bold=True)
    rows = [
        (dt.date(2025, 1, 6), "Nord", "Alpha", 12, 14.5), (dt.date(2025, 1, 20), "Sud", "Beta", 5, 31.0),
        (dt.date(2025, 2, 3), "Est", "Gamma", 8, 44.0), (dt.date(2025, 2, 17), "Nord", "Beta", 15, 29.5),
        ("15/03/2025", "Sud", "Alpha", 9, 13.0), (dt.date(2025, 3, 31), "Est", "Beta", 11, 30.0),
        (dt.date(2025, 4, 14), "Nord", "Gamma", 6, 43.0), (dt.date(2025, 4, 28), "Sud", "Alpha", 20, 12.5),
        (dt.date(2025, 5, 12), "Est", "Gamma", 7, 41.0), (dt.date(2025, 5, 26), "Nord", "Delta", 4, 55.0),
        (dt.date(2025, 6, 9), "Sud", "Beta", 13, 28.0), (dt.date(2025, 6, 9), "Sud", "Beta", 13, 28.0),
    ]  # fmt: skip
    for i, (d, reg, prod, q, price) in enumerate(rows):
        r = 4 + i
        ws.cell(r, 1, d).number_format = "dd/mm/yyyy"
        ws.cell(r, 2, reg)
        ws.cell(r, 3, prod)
        ws.cell(r, 4, q)
        ws.cell(r, 5, price).number_format = '#,##0.00 "€"'
        ws.cell(r, 6, f"=D{r}*E{r}").number_format = '#,##0.00 "€"'
        ws.cell(r, 7, f"=VLOOKUP(C{r},Prix!$A$2:$B$4,2,FALSE)").number_format = '#,##0.00 "€"'
        ws.cell(r, 8, f"=F{r}*Prix!E{r - 2}").number_format = '#,##0.00 "€"'
    ws["D6"] = "8"  # 7: a number stored as text
    ws["F9"] = "=D9*E8"  # 1: inconsistent
    ws["F10"] = "=D10/0"  # 2: division by zero
    ws["F12"] = 245.5  # 3: a number typed in a formula column
    ws["G5"] = "=VLOOKUP(C5,Prix!$A$2:$B$4,3,FALSE)"  # 4: column index out of range
    ws["G7"] = "=VLOOKUP(C7,Prix!$A$2:$B$4,2)"  # 5: approximate match on an unsorted key
    ws["H11"] = "=F11*#REF!"  # 12
    ws["A16"] = "Total"
    ws["A16"].font = Font(bold=True)
    ws["F16"] = "=SUM(F4:F14)"  # 8: stops before row 15
    ws["F16"].number_format = '#,##0.00 "€"'
    ws.conditional_formatting.add(
        "F4:F15", CellIsRule(operator="greaterThan", formula=["300"], fill=PatternFill("solid", fgColor="FFC7CE"))
    )
    dv = DataValidation(type="list", formula1='"Nord,Sud,Est"')
    ws.add_data_validation(dv)
    dv.add("B4:B15")
    ws.freeze_panes = "A4"
    ws.column_dimensions["A"].width = 12
    ws.column_dimensions["C"].width = 12
    chart = BarChart()
    chart.title = "CA par vente"
    chart.add_data(Reference(ws, min_col=6, min_row=3, max_row=15), titles_from_data=True)
    ws.add_chart(chart, "J3")
    p = wb.create_sheet("Prix")
    p.append(["Produit", "Tarif"])
    for name, price in (("Gamma", 42), ("Alpha", 12), ("Beta", 30)):  # unsorted on purpose (fault 5)
        p.append([name, price])
    t = Table(displayName="TPrix", ref="A1:B4")
    t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    p.add_table(t)
    p["D1"] = "Taux de remise"
    p["E2"] = 0.05
    p["E2"].number_format = "0%"
    wb.defined_names["Taux"] = DefinedName("Taux", attr_text="Prix!$E$2")
    wb.save(path or HERE / "classeur_ventes.xlsx")


def _rezip(src: Path, dst: Path, edit) -> None:
    import zipfile

    with zipfile.ZipFile(src) as zin:
        parts = {n: zin.read(n) for n in zin.namelist()}
    edit(parts)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in sorted(parts, key=lambda x: (x != "[Content_Types].xml", x)):
            info = zipfile.ZipInfo(n, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(info, parts[n])


def classeur_macros() -> None:
    """A macro-enabled workbook with a stub VBA project (never run): Bird keeps it as is."""
    import openpyxl

    tmp = HERE / "_tmp_macros.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append(["Poste", "Montant"])
    for name, v in (("Loyer", 1200), ("Énergie", 180.5), ("Télécom", 59.9)):
        ws.append([name, v])
    ws["A5"] = "Total"
    ws["B5"] = "=SUM(B2:B4)"
    wb.save(tmp)

    def edit(parts):
        ct = parts["[Content_Types].xml"].decode()
        ct = ct.replace(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
            "application/vnd.ms-excel.sheet.macroEnabled.main+xml",
        )
        ct = ct.replace(
            "</Types>", '<Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/></Types>'
        )
        parts["[Content_Types].xml"] = ct.encode()
        rels = parts["xl/_rels/workbook.xml.rels"].decode()
        rels = rels.replace(
            "</Relationships>",
            '<Relationship Id="rIdVba" Type="http://schemas.microsoft.com/office/2006/relationships/vbaProject" '
            'Target="vbaProject.bin"/></Relationships>',
        )
        parts["xl/_rels/workbook.xml.rels"] = rels.encode()
        parts["xl/vbaProject.bin"] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"BIRD-STUB-VBA" * 32

    _rezip(tmp, HERE / "classeur_macros.xlsm", edit)
    tmp.unlink()


def classeur_pertes() -> None:
    """A workbook holding parts openpyxl drops on save (a shape, a sparkline group, a slicer): the preservation
    report must name every one of them."""
    import openpyxl
    from openpyxl.chart import LineChart, Reference

    tmp = HERE / "_tmp_pertes.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Suivi"
    ws.append(["Mois", "Visites"])
    for m, v in (("janv.", 120), ("févr.", 135), ("mars", 160), ("avr.", 151)):
        ws.append([m, v])
    ch = LineChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=5), titles_from_data=True)
    ws.add_chart(ch, "D2")
    wb.save(tmp)

    def edit(parts):
        d = parts["xl/drawings/drawing1.xml"].decode()  # openpyxl writes the drawing in the default namespace
        shape = (
            "<twoCellAnchor><from><col>4</col><colOff>0</colOff><row>18</row><rowOff>0</rowOff></from><to><col>7"
            "</col><colOff>0</colOff><row>21</row><rowOff>0</rowOff></to><sp macro=\"\" textlink=\"\"><nvSpPr>"
            "<cNvPr id=\"9\" name=\"Note\"/><cNvSpPr/></nvSpPr><spPr><a:prstGeom xmlns:a=\"http://schemas."
            "openxmlformats.org/drawingml/2006/main\" prst=\"rect\"><a:avLst/></a:prstGeom></spPr></sp><clientData/>"
            "</twoCellAnchor>"
        )
        parts["xl/drawings/drawing1.xml"] = d.replace("</wsDr>", shape + "</wsDr>").encode()
        s = parts["xl/worksheets/sheet1.xml"].decode()
        ext = (
            '<extLst><ext uri="{05C60535-1F16-4fd2-B633-F4F36F0B64E0}" xmlns:x14="http://schemas.microsoft.com/'
            'office/spreadsheetml/2009/9/main"><x14:sparklineGroups xmlns:xm="http://schemas.microsoft.com/office/'
            'excel/2006/main"><x14:sparklineGroup><x14:colorSeries rgb="FF376092"/><x14:sparklines><x14:sparkline>'
            "<xm:f>Suivi!B2:B5</xm:f><xm:sqref>C6</xm:sqref></x14:sparkline></x14:sparklines></x14:sparklineGroup>"
            "</x14:sparklineGroups></ext></extLst>"
        )
        parts["xl/worksheets/sheet1.xml"] = s.replace("</worksheet>", ext + "</worksheet>").encode()
        parts["xl/slicers/slicer1.xml"] = (
            b'<?xml version="1.0" encoding="UTF-8"?><slicers xmlns="http://schemas.microsoft.com/office/'
            b'spreadsheetml/2009/9/main"><slicer name="Mois" cache="Slicer_Mois" caption="Mois" '
            b'rowHeight="241300"/></slicers>'
        )

    _rezip(tmp, HERE / "classeur_pertes.xlsx", edit)
    tmp.unlink()


LOGBOOK_COLUMNS = [
    "Date", "Lieu Départ", "Heure Départ", "Lieu Arrivée", "Heure Arrivée", "Type Appareil", "Immatriculation",
    "Monomoteur", "Multimoteur", "Temps Total", "Nom CDB", "Atterrissages Jour", "Atterrissages Nuit", "Temps Nuit",
    "Temps IFR", "Temps CDB", "Temps Copilote", "Temps Double Commande", "Temps Instructeur", "Simulateur Date",
    "Simulateur Type", "Simulateur Temps", "Remarques",
]  # fmt: skip
LOGBOOK_NAMES = {  # the four encodings a logbook export arrives in (owner's report, 04/12/2026)
    "utf-16le-bom": "carnet_vol_synthetique_utf16le_bom.csv",
    "utf-16le": "carnet_vol_synthetique_utf16le.csv",
    "utf-8-bom": "carnet_vol_synthetique_utf8_bom.csv",
    "cp1252": "carnet_vol_synthetique_cp1252.csv",
}


def _hm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}" if minutes else ""


def logbook_rows() -> tuple[list[list[str]], int]:
    """SYNTHETIC DATA ONLY: a pilot logbook shaped like an Aerogest « Liste des vols » export (23 columns, « ; »,
    times written HH:MM, empty cells for zero). No real pilot, aircraft or flight. Returns (rows, total minutes)."""
    random.seed(1204)
    fields = ["LFPN", "LFPT", "LFOX", "LFFE", "LFAQ", "LFAW", "LFRK", "LFOP"]
    planes = [("DR400", "F-GZZA", 1), ("DR400", "F-GZZB", 1), ("C172", "F-HZZC", 1), ("PA34", "F-GZZD", 2),
              ("TB20", "F-GZZE", 1)]  # synthetic registrations (ZZ)  # fmt: skip
    rows, total = [], 0
    d = dt.date(2023, 3, 4)
    for i in range(121):
        d += dt.timedelta(days=random.randint(2, 9))
        typ, reg, engines = random.choice(planes)
        a, b = random.sample(fields, 2)
        if random.random() < 0.3:
            b = a  # a local flight (tour de piste)
        dur = random.choice([25, 35, 45, 55, 65, 75, 85, 95, 110, 125, 150, 185])
        start = random.randint(7 * 60, 18 * 60)
        end = start + dur
        night = dur if start >= 17 * 60 and random.random() < 0.6 else 0
        ifr = random.choice([0, 0, 0, 20, 35]) if typ in ("TB20", "PA34") else 0
        dc = dur if i < 30 else 0  # dual instruction at the start of the book
        pic = 0 if dc else dur
        mono, multi = (dur, 0) if engines == 1 else (0, dur)
        rem = "" if random.random() < 0.75 else random.choice(["Navigation", "Tours de piste", "Vol local",
                                                               "Lâcher solo", "Voyage"])  # fmt: skip
        sim = ["", "", ""]
        if i % 40 == 7:
            sim = [d.strftime("%d/%m/%Y"), "FNPT II", _hm(60)]
        rows.append([
            d.strftime("%d/%m/%Y"), a, _hm(start), b, _hm(end % (24 * 60)), typ, reg, _hm(mono), _hm(multi), _hm(dur),
            "INSTRUCTEUR X" if dc else "PILOTE SYNTHÉTIQUE", "0" if night else str(random.randint(1, 3)),
            str(random.randint(1, 2)) if night else "0", _hm(night), _hm(ifr), _hm(pic), "", _hm(dc), "", *sim, rem,
        ])  # fmt: skip
        total += dur
    return rows, total


def logbook() -> None:
    """The same synthetic logbook in UTF-16LE with and without BOM, UTF-8 with BOM and Windows-1252."""
    rows, _ = logbook_rows()
    text = "\r\n".join(";".join(r) for r in [LOGBOOK_COLUMNS, *rows]) + "\r\n"
    (HERE / LOGBOOK_NAMES["utf-16le-bom"]).write_bytes(b"\xff\xfe" + text.encode("utf-16-le"))
    (HERE / LOGBOOK_NAMES["utf-16le"]).write_bytes(text.encode("utf-16-le"))
    (HERE / LOGBOOK_NAMES["utf-8-bom"]).write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    (HERE / LOGBOOK_NAMES["cp1252"]).write_bytes(text.encode("cp1252"))


LOGBOOK_XLSX = "carnet_vol_synthetique.xlsx"


def logbook_xlsx() -> None:
    """The same synthetic logbook as an Excel workbook: dates as dates, departure and arrival times « hh:mm » (times
    of day), every duration an Excel day fraction formatted « [h]:mm » (as a logbook or a timesheet keeps them)."""
    import openpyxl

    rows, _ = logbook_rows()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Vols"
    ws.append(LOGBOOK_COLUMNS)
    clock = {LOGBOOK_COLUMNS.index(c) for c in ("Heure Départ", "Heure Arrivée")}
    for r in rows:
        out: list = []
        for j, v in enumerate(r):
            if v and j in (0, 19):
                out.append(dt.datetime.strptime(v, "%d/%m/%Y"))
            elif v and len(v) == 5 and v[2] == ":" and v.replace(":", "").isdigit():
                h, m = int(v[:2]), int(v[3:])
                out.append(dt.time(h, m) if j in clock else (h * 60 + m) / 1440)
            elif v.isdigit():
                out.append(int(v))
            else:
                out.append(v or None)
        ws.append(out)
        k = ws.max_row
        for j, v in enumerate(out):
            if isinstance(v, dt.datetime):
                ws.cell(row=k, column=j + 1).number_format = "dd/mm/yyyy"
            elif isinstance(v, dt.time):
                ws.cell(row=k, column=j + 1).number_format = "hh:mm"
            elif isinstance(v, float):
                ws.cell(row=k, column=j + 1).number_format = "[h]:mm"
    wb.properties.created = wb.properties.modified = dt.datetime(2026, 12, 4)
    wb.save(HERE / LOGBOOK_XLSX)


def timesheet() -> None:
    """SYNTHETIC DATA ONLY: a team's timesheet with durations written « 7h30 », « 7,5 » and « 0:45 »."""
    random.seed(77)
    people = ["Alice", "Bruno", "Chloé", "David"]
    projects = ["Refonte site", "Audit énergie", "Support"]
    lines = ["Date;Collaborateur;Projet;Début;Fin;Durée;Heures sup."]
    d = dt.date(2026, 10, 1)
    for i in range(60):
        d += dt.timedelta(days=1 if d.weekday() < 4 else 3)
        start = random.choice([8 * 60, 8 * 60 + 30, 9 * 60])
        dur = random.choice([390, 420, 450, 465, 480, 510])
        written = random.choice([f"{dur // 60}h{dur % 60:02d}" if dur % 60 else f"{dur // 60}h",
                                 f"{dur / 60:.2f}".rstrip("0").rstrip(".").replace(".", ","),
                                 f"{dur // 60}:{dur % 60:02d}"])  # fmt: skip
        extra = random.choice(["", "", "0:45", "1h15"])
        lines.append(f"{d.strftime('%d/%m/%Y')};{people[i % 4]};{random.choice(projects)};{_hm(start)};"
                     f"{_hm(start + dur + 60)};{written};{extra}")  # fmt: skip
    (HERE / "feuille_temps_synthetique.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def ventes_50k(path: Path) -> None:
    """A 50 000-row CSV (generated when needed, not committed): the grid's virtual scroll and the size limits."""
    random.seed(11)
    regions = ["Nord", "Sud", "Est", "Ouest"]
    lines = ["Date;Région;Produit;Quantité;CA (€)"]
    d0 = dt.date(2023, 1, 1)
    for i in range(50_000):
        d = d0 + dt.timedelta(days=i % 1000)
        q = random.randint(1, 40)
        lines.append(
            f"{d.strftime('%d/%m/%Y')};{random.choice(regions)};P{random.randint(1, 30):02d};{q};"
            f"{fr(q * random.uniform(5, 90))}"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def formules_lo() -> None:
    """Formulas computed by another engine: the conformance cases of tests/test_workbook_formula.py written in a
    workbook, recalculated by LibreOffice (headless) so the file holds cached values Bird's engine is compared with.
    Needs ``soffice``; the committed file is used as is by the tests."""
    import shutil
    import subprocess
    import sys
    import tempfile

    import openpyxl
    from openpyxl.workbook.defined_name import DefinedName

    sys.path.insert(0, str(HERE.parents[1]))
    from test_workbook_formula import CASES, DATA, OTHER  # noqa: E402

    from birds.harness.workbook.formula import to_store

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "S"
    for ref, v in DATA.items():
        ws[ref] = v
    other = wb.create_sheet("Mes ventes")
    for ref, v in OTHER.items():
        other[ref] = v
    wb.defined_names["Taux"] = DefinedName("Taux", attr_text="'Mes ventes'!$B$1")
    wb.defined_names["Seuil"] = DefinedName("Seuil", attr_text="15")
    # the formulas below the data of the same sheet (column Z from row 10: never inside a range they read)
    skip = ("TODAY", "TPrix", "Inconnu", "Nope!", "{", "WEEKNUM", "TEXT(")
    row = 10
    for formula, _want in CASES:
        if any(k in formula for k in skip):
            continue
        ws.cell(row, 25, formula[1:])  # column Y: the formula as text, for the reader of the file
        ws.cell(row, 26, to_store(formula))  # « _xlfn. » prefixes, as Excel stores them
        row += 1
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "formules_lo.xlsx"
        wb.save(src)
        subprocess.run(["soffice", "--headless", "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir",
                        str(Path(tmp) / "out"), str(src)], check=True, capture_output=True, timeout=180)
        shutil.copy(Path(tmp) / "out" / "formules_lo.xlsx", HERE / "formules_lo.xlsx")


if __name__ == "__main__":
    ventes()
    xlsx_merged()
    classeur_ventes()
    classeur_macros()
    classeur_pertes()
    logbook()
    logbook_xlsx()
    timesheet()
