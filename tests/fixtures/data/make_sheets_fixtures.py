"""Regenerate the fixtures of the spreadsheet evaluation (scripts/sheets_eval.py), deterministic.

Run: .venv/bin/python -I tests/fixtures/data/make_sheets_fixtures.py

Three files written the way people really export them, and ``sheets_truth.json``: the same records, clean (plain
numbers, ISO dates), which the evaluation reads with its own few lines of Python to compute what each answer must
be — never with Bird's reader or engine.

- ``rh_effectifs.csv``: a staff list (dates written « 3 mars 2021 », pay « 2 850,00 € », part time « 80 % », blanks)
- ``budget_suivi.xlsx``: three sheets (« Réalisé », « Budget », « Services ») that only a join can answer across
- ``export_magasins.csv``: a messy till export (title lines, blank lines, a header pasted twice, « n.c. », refunds
  written « (120,00) € », some numbers with a decimal point, store names in several cases, a « Total » row)
"""

import datetime as dt
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre"]  # fmt: skip
MOIS_COURT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def fr(x: float, digits: int = 2) -> str:
    return f"{x:,.{digits}f}".replace(",", " ").replace(".", ",")


def date_fr(d: dt.date) -> str:
    return f"{'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]} {d.year}"


def rh() -> list[dict]:
    rnd = random.Random(11)
    services = {"Commercial": (2600, 5200), "Production": (2100, 3600), "R&D": (3200, 6100), "Finance": (2800, 5400),
                "RH": (2500, 4300), "Support": (2000, 3100)}  # fmt: skip
    postes = {"Commercial": ["Chargé d'affaires", "Responsable grands comptes", "Assistant commercial"],
              "Production": ["Opérateur", "Chef d'équipe", "Technicien qualité"],
              "R&D": ["Ingénieur", "Chef de projet", "Technicien"],
              "Finance": ["Comptable", "Contrôleur de gestion"], "RH": ["Chargé de recrutement", "Gestionnaire paie"],
              "Support": ["Technicien support", "Responsable support"]}  # fmt: skip
    sites = ["Lyon", "Nantes", "Lille", "Toulouse"]
    noms = ["Martin", "Bernard", "Thomas", "Petit", "Robert", "Richard", "Durand", "Dubois", "Moreau", "Laurent",
            "Simon", "Michel", "Lefebvre", "Leroy", "Roux", "David", "Bertrand", "Morel", "Fournier", "Girard",
            "Bonnet", "Dupont", "Lambert", "Fontaine", "Rousseau", "Vincent", "Muller", "Lefèvre", "Faure", "André",
            "Mercier", "Blanc", "Guérin", "Boyer", "Garnier", "Chevalier", "François", "Legrand", "Gauthier", "Garcia",
            "Perrin", "Robin", "Clément", "Morin", "Nicolas", "Henry", "Roussel", "Mathieu", "Gautier", "Masson",
            "Marchand", "Duval", "Denis", "Dumont", "Marie", "Lemaire", "Noël", "Meyer", "Dufour", "Meunier",
            "Brun", "Blanchard", "Giraud", "Joly"]  # fmt: skip
    prenoms = ["Camille", "Hugo", "Léa", "Nathan", "Inès", "Louis", "Chloé", "Jules", "Manon", "Adam", "Sarah", "Paul"]
    rows = []
    for i, nom in enumerate(noms):
        service = rnd.choice(list(services))
        lo, hi = services[service]
        entree = dt.date(2012, 1, 1) + dt.timedelta(days=rnd.randint(0, 13 * 365))
        temps = rnd.choice([100, 100, 100, 100, 80, 80, 50])
        salaire = round(rnd.randint(lo, hi) / 50) * 50.0
        if i == 17:
            salaire = 14500.0  # a director's pay: the outlier of the list
        rows.append({"Matricule": f"M{1001 + i}", "Nom": f"{rnd.choice(prenoms)} {nom}", "Service": service,
                     "Poste": rnd.choice(postes[service]), "Sexe": rnd.choice(["F", "H"]),
                     "Site": None if i in (9, 40) else rnd.choice(sites), "Date d'entrée": entree.isoformat(),
                     "Âge": rnd.randint(22, 61), "Salaire brut": None if i in (5, 33) else salaire,
                     "Temps de travail": temps, "Cadre": rnd.random() < 0.35 or salaire > 4500})  # fmt: skip
    lines = ["Matricule;Nom;Service;Poste;Sexe;Site;Date d'entrée;Âge;Salaire brut;Temps de travail;Cadre"]
    for r in rows:
        lines.append(";".join([
            r["Matricule"], r["Nom"], r["Service"], r["Poste"], r["Sexe"], r["Site"] or "",
            date_fr(dt.date.fromisoformat(r["Date d'entrée"])), str(r["Âge"]),
            "" if r["Salaire brut"] is None else fr(r["Salaire brut"]) + " €", f"{r['Temps de travail']} %",
            "Oui" if r["Cadre"] else "Non"]))  # fmt: skip
    (HERE / "rh_effectifs.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows


def budget() -> dict:
    import openpyxl
    from openpyxl.styles import Font

    rnd = random.Random(23)
    services = [("Commercial", "Ventes", "Claire Morel"), ("Marketing", "Ventes", "Julien Faure"),
                ("Production", "Opérations", "Nadia Benali"), ("Logistique", "Opérations", "Marc Giraud"),
                ("Informatique", "Support", "Sophie Blanc"), ("RH", "Support", "Élodie Roux")]  # fmt: skip
    postes = {"Déplacements": (150, 900), "Logiciels": (200, 1800), "Fournitures": (40, 400),
              "Prestations": (800, 6000), "Formation": (300, 2500)}  # fmt: skip
    fournisseurs = {"Déplacements": ["SNCF", "Air France", "Hôtel Mercure"], "Logiciels": ["Microsoft", "OVHcloud"],
                    "Fournitures": ["Bureau Vallée", "Lyreco"], "Prestations": ["Cabinet Atlas", "Studio Nord"],
                    "Formation": ["Cegos", "OpenClassrooms"]}  # fmt: skip
    realise, plan = [], []
    for s, _, _ in services:
        for p, (lo, hi) in postes.items():
            plan.append({"Service": s, "Poste": p, "Budget annuel": float(round(rnd.randint(lo, hi) * 6 / 100) * 100)})
    d0 = dt.date(2025, 1, 3)
    for i in range(180):
        d = d0 + dt.timedelta(days=int(i * 360 / 180) + rnd.randint(0, 1))
        s = rnd.choice(services)[0]
        p = rnd.choice(list(postes))
        lo, hi = postes[p]
        realise.append({"Date": d.isoformat(), "Service": s, "Poste": p, "Fournisseur": rnd.choice(fournisseurs[p]),
                        "Montant": round(rnd.uniform(lo, hi), 2)})  # fmt: skip
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Réalisé"
    ws.append(["Date", "Service", "Poste", "Fournisseur", "Montant"])
    for r in realise:
        ws.append([dt.date.fromisoformat(r["Date"]), r["Service"], r["Poste"], r["Fournisseur"], r["Montant"]])
    for row in ws.iter_rows(min_row=2):
        row[0].number_format = "DD/MM/YYYY"
        row[4].number_format = '#,##0.00 "€"'
    wb2 = wb.create_sheet("Budget")
    wb2.append(["Service", "Poste", "Budget annuel"])
    for r in plan:
        wb2.append([r["Service"], r["Poste"], r["Budget annuel"]])
    for row in wb2.iter_rows(min_row=2):
        row[2].number_format = '#,##0 "€"'
    wb3 = wb.create_sheet("Services")
    wb3.append(["Service", "Direction", "Responsable"])
    for s in services:
        wb3.append(list(s))
    for sheet in (ws, wb2, wb3):
        for c in sheet[1]:
            c.font = Font(bold=True)
    wb.properties.created = wb.properties.modified = dt.datetime(2026, 1, 5)
    wb.save(HERE / "budget_suivi.xlsx")
    return {"realise": realise, "budget": plan,
            "services": [{"Service": s, "Direction": d, "Responsable": r} for s, d, r in services]}  # fmt: skip


def magasins() -> list[dict]:
    rnd = random.Random(5)
    stores = ["Lyon", "Nantes", "Lille", "Bordeaux"]
    cats = {"Épicerie": (9000, 0.24), "Frais": (14000, 0.31), "Boissons": (6000, 0.38)}
    rows = []
    for m in range(1, 13):
        for s in stores:
            for c, (base, rate) in cats.items():
                season = 1 + 0.25 * (m in (7, 8) and c == "Boissons") + 0.3 * (m == 12)
                ca = round(base * season * rnd.uniform(0.8, 1.25) * (1.15 if s == "Lyon" else 1), 2)
                marge = round(ca * rate * rnd.uniform(0.9, 1.1), 2)
                rows.append({"Mois": f"2025-{m:02d}", "Magasin": s, "Catégorie": c, "CA HT": round(ca / 1.055, 2),
                             "CA TTC": ca, "Marge": marge,
                             "Taux de marge": round(100 * marge / ca, 1), "Nb tickets": rnd.randint(300, 1400)})  # fmt: skip
    rows[20].update({"CA HT": -113.74, "CA TTC": -120.0, "Marge": -30.0, "Taux de marge": 25.0})  # refunds
    rows[77]["Marge"] = rows[77]["Taux de marge"] = None  # « n.c. »
    rows[101]["Nb tickets"] = None
    head = "Mois;Magasin;Catégorie;CA HT;CA TTC;Marge;Taux de marge;Nb tickets;Commentaire"
    lines = ["Export caisse — réseau magasins;;;;;;;;", "Généré le 05/01/2026;;;;;;;;", "", head]
    total = 0.0
    for i, r in enumerate(rows):
        y, m = r["Mois"].split("-")
        store = r["Magasin"]
        if i % 9 == 4:
            store = store.upper()  # « LYON » beside « Lyon »
        elif i % 13 == 6:
            store = store.lower() + " "
        ht = "(113,74) €" if r["CA HT"] < 0 else fr(r["CA HT"]) + " €"
        ca = "(120,00) €" if r["CA TTC"] < 0 else (f"{r['CA TTC']:.2f}" if i % 17 == 3 else fr(r["CA TTC"]) + " €")
        marge = "n.c." if r["Marge"] is None else ("(30,00) €" if r["Marge"] < 0 else fr(r["Marge"]) + " €")
        taux = "n.c." if r["Taux de marge"] is None else fr(r["Taux de marge"], 1) + " %"
        tickets = "-" if r["Nb tickets"] is None else str(r["Nb tickets"])
        note = "remboursements" if r["CA TTC"] < 0 else ""
        lines.append(f"{MOIS_COURT[int(m) - 1]} {y};{store};{r['Catégorie']};{ht};{ca};{marge};{taux};{tickets};{note}")
        total += r["CA TTC"]
        if i == 71:
            lines += ["", head]  # two exports pasted one under the other
    lines.append(f"Total;;;;{fr(total)} €;;;;")
    (HERE / "export_magasins.csv").write_text("﻿" + "\n".join(lines) + "\n", encoding="utf-8")
    return rows


def ventes_truth() -> list[dict]:
    """The clean records of ``ventes.csv`` (written by make_fixtures.py), read here by hand."""
    out = []
    num = lambda s: float(s.replace(" ", "").replace(",", "."))  # noqa: E731
    for ln in (HERE / "ventes.csv").read_text(encoding="utf-8-sig").splitlines()[3:]:
        if not ln.strip():
            continue
        d, region, produit, client, rep, q, pu, ca, rem = ln.split(";")
        out.append({"Date": dt.datetime.strptime(d, "%d/%m/%Y").date().isoformat(), "Région": region,
                    "Produit": produit, "Client": client, "Commercial": rep, "Quantité": int(q), "Prix unitaire": num(pu),
                    "CA": num(ca), "Remise": None if rem == "-" else float(rem.split()[0])})  # fmt: skip
    return out


if __name__ == "__main__":
    truth = {"ventes": ventes_truth(), "rh": rh(), "budget": budget(), "magasins": magasins()}
    (HERE / "sheets_truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=0), encoding="utf-8")
    print({k: (len(v) if isinstance(v, list) else {a: len(b) for a, b in v.items()}) for k, v in truth.items()})
