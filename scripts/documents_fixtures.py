"""The three attached files of the documents journeys (evals/office_edit/fixtures/), as built on 11/12/2026.

    .venv/bin/python -I scripts/documents_fixtures.py evals/office_edit/fixtures

A 6-slide deck on a custom template (table, picture, grouped shape, notes), a 3-page report (styled headings,
table, bullets, header and footer) and a 2-sheet workbook (40 rows, formulas). Kept as built: the cases compare
runs on the very same bytes."""
# ruff: noqa
import io, sys
from pathlib import Path
OUT = Path(sys.argv[1])

def png(w=640, h=360):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), (20, 60, 110))
    d = ImageDraw.Draw(im)
    for i in range(0, w, 40):
        d.line((i, h, i + 120, 0), fill=(240, 180, 40), width=6)
    d.ellipse((w//2-80, h//2-80, w//2+80, h//2+80), fill=(230, 60, 60))
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()

def pptx():
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)   # 16:9, non default
    # a non-default template look: master background dark green, title font Georgia orange, theme renamed
    m = prs.slide_master
    bg = m.background.fill; bg.solid(); bg.fore_color.rgb = RGBColor(0x0B, 0x3D, 0x2E)
    for ph in m.placeholders:
        for p in ph.text_frame.paragraphs:
            for r in p.runs:
                r.font.name = "Georgia"; r.font.color.rgb = RGBColor(0xF2, 0xA9, 0x00) if ph.placeholder_format.type == 1 else RGBColor(0xFF, 0xFF, 0xFF)
    # theme colours changed in the theme part
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    th = m.part.part_related_by(RT.THEME)
    xml = th.blob.decode("utf8").replace('name="Office Theme"', 'name="Verger Corporate"').replace('4F81BD', '0B3D2E').replace('C0504D', 'F2A900').replace('Calibri', 'Georgia')
    th._blob = xml.encode("utf8")
    L = prs.slide_layouts
    def note(s, t): s.notes_slide.notes_text_frame.text = t
    # 1 title slide
    s = prs.slides.add_slide(L[0]); s.shapes.title.text = "Plan stratégique Verger SA"; s.placeholders[1].text = "Comité de direction — 14 janvier 2027"
    note(s, "Accueillir le comité, rappeler l'ordre du jour.")
    # 2 title+content
    s = prs.slides.add_slide(L[1]); s.shapes.title.text = "Contexte du marché"
    tf = s.placeholders[1].text_frame; tf.text = "Croissance du bio : +8 % par an"
    for b in ["Trois concurrents régionaux", "Hausse du coût de l'énergie", "Demande forte en circuits courts"]:
        tf.add_paragraph().text = b
    note(s, "Insister sur les circuits courts.")
    # 3 title only + table
    s = prs.slides.add_slide(L[5]); s.shapes.title.text = "Budget 2026"
    rows = [("Poste", "Montant (k€)", "Part"), ("Production", "420", "52 %"), ("Logistique", "180", "22 %"), ("Marketing", "120", "15 %"), ("Autres", "90", "11 %")]
    gt = s.shapes.add_table(len(rows), 3, Inches(1.2), Inches(1.8), Inches(10.5), Inches(3.2))
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            gt.table.cell(i, j).text = v
    note(s, "Budget total : 810 k€. Ne pas détailler les autres postes.")
    # 4 two content + picture
    s = prs.slides.add_slide(L[3]); s.shapes.title.text = "Nos vergers"
    s.placeholders[1].text_frame.text = "120 hectares en Normandie"
    s.placeholders[1].text_frame.add_paragraph().text = "Pommes, poires, cerises"
    pic = s.shapes.add_picture(io.BytesIO(png()), Inches(7.0), Inches(1.8), width=Inches(5.3))
    pic.name = "Photo verger"
    note(s, "Photo prise en septembre 2026.")
    # 5 title only + grouped shape (process diagram)
    s = prs.slides.add_slide(L[5]); s.shapes.title.text = "Processus de récolte"
    shapes = []
    for i, t in enumerate(["Cueillette", "Tri", "Expédition"]):
        b = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1.2 + i * 3.8), Inches(3), Inches(2.8), Inches(1.3))
        b.text_frame.text = t; b.fill.solid(); b.fill.fore_color.rgb = RGBColor(0xF2, 0xA9, 0x00)
        shapes.append(b)
        if i < 2:
            a = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(4.1 + i * 3.8), Inches(3.4), Inches(0.8), Inches(0.5))
            shapes.append(a)
    g = s.shapes.add_group_shape(shapes); g.name = "Schéma processus"
    note(s, "Trois étapes, 48 h entre cueillette et expédition.")
    # 6 section header: conclusion
    s = prs.slides.add_slide(L[2]); s.shapes.title.text = "Merci"; s.placeholders[1].text = "Questions et prochaines étapes"
    note(s, "Clore la séance.")
    p = OUT / "plan_strategique_verger.pptx"; prs.save(p); return p

def docx():
    from docx import Document
    from docx.shared import Pt, RGBColor
    from docx.enum.text import WD_BREAK
    d = Document()
    sec = d.sections[0]
    sec.header.paragraphs[0].text = "Acme Industries — Confidentiel"
    sec.footer.paragraphs[0].text = "Rapport annuel 2026 — Acme"
    d.styles["Heading 1"].font.color.rgb = RGBColor(0x7A, 0x1F, 0x5C); d.styles["Heading 1"].font.name = "Georgia"
    d.add_heading("Rapport annuel Acme 2026", 0)
    d.add_heading("1. Synthèse", 1)
    p = d.add_paragraph("En 2026, "); r = p.add_run("Acme a augmenté son chiffre d'affaires de 12 %"); r.bold = True
    p.add_run(" grâce à l'ouverture de deux sites. Les équipes d'Acme comptent désormais 340 personnes.")
    for x in ["Le marché européen a porté l'activité d'Acme, en particulier en Allemagne et en Espagne où deux contrats-cadres ont été signés au printemps.", 'La qualité de service reste le premier critère de choix des clients : le taux de réclamation est passé de 3,1 % à 2,4 % en un an.', "Les investissements industriels ont atteint 6,3 M€, consacrés pour moitié à la modernisation de l'usine de Nantes.", "Le recrutement s'est concentré sur les métiers techniques, avec 42 embauches en contrat à durée indéterminée et 11 alternants.", "La trésorerie nette s'établit à 9,1 M€ en fin d'exercice, ce qui laisse une marge de manœuvre pour les projets de 2027.", "Enfin, la gouvernance a évolué avec l'arrivée d'une directrice financière et la création d'un comité des risques."]:
        d.add_paragraph(x)
    d.add_page_break()
    d.add_heading("2. Résultats par site", 1)
    d.add_paragraph("Les sites Acme ont tous progressé, à l'exception de Lille dont les chiffres ne sont pas encore consolidés :")
    t = d.add_table(rows=4, cols=3, style="Light Grid Accent 1")
    data = [("Site", "Chiffre d'affaires (M€)", "Effectif"), ("Lyon", "", ""), ("Nantes", "14,2", "120"), ("Lille", "9,8", "85")]
    for i, r_ in enumerate(data):
        for j, v in enumerate(r_):
            t.cell(i, j).text = v
    d.add_paragraph("Données complémentaires : Lyon a réalisé 18,5 M€ de chiffre d'affaires avec 135 salariés.")
    for x in ['La progression de Nantes tient surtout au contrat signé avec un distributeur national au deuxième trimestre.', "À Lille, la baisse du premier semestre a été compensée par la reprise des commandes publiques à l'automne.", 'La gamme Acme Premium, lancée en février, représente déjà 14 % des ventes et affiche la meilleure marge du catalogue.', 'Les coûts logistiques ont reculé de 4 % grâce au regroupement des expéditions entre les trois sites.', "Le délai moyen de livraison est passé de neuf à six jours, un point souvent cité dans l'enquête de satisfaction."]:
        d.add_paragraph(x)
    d.add_page_break()
    d.add_heading("3. Priorités 2027", 1)
    for b in ["Ouvrir un site Acme à Bordeaux", "Réduire de 10 % la consommation d'énergie", "Former 60 managers"]:
        d.add_paragraph(b, style="List Bullet")
    p = d.add_paragraph(); r = p.add_run("Important : "); r.bold = True; r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    p.add_run("ces priorités seront validées par le conseil d'Acme en mars.")
    for x in ['Le projet de Bordeaux est piloté par la direction des opérations, avec une ouverture visée en septembre.', "Le plan énergie repose sur le remplacement de deux fours et sur un contrat d'électricité renouvelable.", 'La formation des managers se déroulera en quatre sessions, de mars à novembre, avec un organisme externe.', "Un point d'avancement sera présenté à chaque conseil, avec les indicateurs retenus pour chaque priorité."]:
        d.add_paragraph(x)
    p = OUT / "rapport_acme_2026.docx"; d.save(p); return p

def xlsx():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook(); ws = wb.active; ws.title = "Ventes"
    ws.append(["Mois", "Région", "Ventes", "Coûts", "Unités"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F4E79"); c.alignment = Alignment(horizontal="center")
    months = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre"]
    regions = ["Nord", "Sud", "Est", "Ouest"]
    i = 2
    for mi, m in enumerate(months):
        for ri, rg in enumerate(regions):
            v = 10000 + mi * 850 + ri * 1300; k = 6000 + mi * 420 + ri * 700; u = 100 + mi * 7 + ri * 11
            ws.append([m, rg, v, k, u])
            ws[f"C{i}"].number_format = '#,##0 "€"'; ws[f"D{i}"].number_format = '#,##0 "€"'
            i += 1
    ws.column_dimensions["A"].width = 14; ws.freeze_panes = "A2"
    ws2 = wb.create_sheet("Synthèse")
    ws2.append(["Indicateur", "Valeur"])
    for c in ws2[1]:
        c.font = Font(bold=True)
    ws2.append(["Ventes totales", "=SUM(Ventes!C2:C41)"]); ws2.append(["Coûts totaux", "=SUM(Ventes!D2:D41)"])
    ws2.append(["Vente moyenne", "=AVERAGE(Ventes!C2:C41)"]); ws2.append(["Ventes Nord", '=SUMIF(Ventes!B2:B41,"Nord",Ventes!C2:C41)'])
    ws2["B2"].number_format = ws2["B3"].number_format = '#,##0 "€"'
    p = OUT / "ventes_2026.xlsx"; wb.save(p); return p

for f in (pptx, docx, xlsx):
    print(f())
