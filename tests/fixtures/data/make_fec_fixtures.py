"""Write the five synthetic FEC fixtures of the « Mes comptes » module (birds/harness/analysis/ledger_*.py).

    .venv/bin/python tests/fixtures/data/make_fec_fixtures.py

Fictitious companies, small round amounts, so every total can be checked by hand: the expected SIG, bank balances,
DSO / DPO, top tiers and journal balances are written as literals in tests/test_ledger.py (worked out on paper,
never computed by the engine). Each file is a different dialect: tab + UTF-8 + decimal comma (the norm), pipe +
Windows-1252, a journal out of balance, the previous year of the first company, and Montant + Sens with a BOM, dot
decimals and an offset financial year (July → June).
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
HEAD = ("JournalCode", "JournalLib", "EcritureNum", "EcritureDate", "CompteNum", "CompteLib", "CompAuxNum",
        "CompAuxLib", "PieceRef", "PieceDate", "EcritureLib", "Debit", "Credit", "EcritureLet", "DateLet",
        "ValidDate", "Montantdevise", "Idevise")  # fmt: skip
JOURNALS = {"AN": "A nouveaux", "VT": "Ventes", "AC": "Achats", "BQ": "Banque", "OD": "Opérations diverses"}
ACCOUNTS = {
    "101000": "Capital", "512000": "Banque", "411000": "Clients", "401000": "Fournisseurs", "445710": "TVA collectée",
    "445660": "TVA déductible", "707000": "Ventes de marchandises", "706000": "Prestations de services",
    "701000": "Ventes de produits finis", "607000": "Achats de marchandises", "601000": "Achats de matières premières",
    "606400": "Fournitures administratives", "606100": "Électricité", "613200": "Locations immobilières",
    "616000": "Primes d'assurance", "626000": "Frais postaux et télécommunications", "635000": "Impôts et taxes",
    "641000": "Rémunérations du personnel", "645000": "Charges sociales", "661000": "Charges d'intérêts",
    "603700": "Variation des stocks de marchandises", "370000": "Stocks de marchandises",
    "681100": "Dotations aux amortissements", "281000": "Amortissements", "695000": "Impôt sur les bénéfices",
    "444000": "État, impôt sur les bénéfices", "740000": "Subventions d'exploitation", "768000": "Autres produits financiers",
    "671200": "Pénalités et amendes", "658800": "Charges diverses de gestion courante", "713500": "Variation des stocks de produits",
    "355000": "Stocks de produits finis",
}  # fmt: skip

# an entry: (journal, number, date YYYYMMDD, piece, label, [(account, aux, aux label, debit, credit)])
ATELIER_2025 = [
    ("AN", "AN1", "20250101", "AN", "Reprise des soldes", [("512000", "", "", 20000, 0), ("101000", "", "", 0, 20000)]),
    ("VT", "VT1", "20250115", "F2025-001", "Facture Dupont SA", [("411000", "C001", "Dupont SA", 12000, 0), ("707000", "", "", 0, 10000), ("445710", "", "", 0, 2000)]),
    ("VT", "VT2", "20250310", "F2025-002", "Facture Martin SARL", [("411000", "C002", "Martin SARL", 6000, 0), ("707000", "", "", 0, 5000), ("445710", "", "", 0, 1000)]),
    ("VT", "VT3", "20250620", "F2025-003", "Facture Dupont SA", [("411000", "C001", "Dupont SA", 24000, 0), ("707000", "", "", 0, 20000), ("445710", "", "", 0, 4000)]),
    ("VT", "VT4", "20250905", "F2025-004", "Prestation Bernard & Fils", [("411000", "C003", "Bernard & Fils", 3600, 0), ("706000", "", "", 0, 3000), ("445710", "", "", 0, 600)]),
    ("VT", "VT5", "20251128", "F2025-005", "Facture Martin SARL", [("411000", "C002", "Martin SARL", 9600, 0), ("707000", "", "", 0, 8000), ("445710", "", "", 0, 1600)]),
    ("AC", "AC1", "20250120", "A-881", "Grossiste Nord", [("607000", "", "", 15000, 0), ("445660", "", "", 3000, 0), ("401000", "F001", "Grossiste Nord", 0, 18000)]),
    ("AC", "AC2", "20250412", "A-882", "Imprimerie Ouest", [("606400", "", "", 1000, 0), ("445660", "", "", 200, 0), ("401000", "F002", "Imprimerie Ouest", 0, 1200)]),
    ("AC", "AC3", "20250701", "A-883", "Grossiste Nord", [("607000", "", "", 6000, 0), ("445660", "", "", 1200, 0), ("401000", "F001", "Grossiste Nord", 0, 7200)]),
    ("AC", "AC4", "20250201", "A-884", "Loyer annuel SCI Bureaux", [("613200", "", "", 6000, 0), ("445660", "", "", 1200, 0), ("401000", "F003", "SCI Bureaux", 0, 7200)]),
    ("BQ", "BQ1", "20250215", "REL-02", "Règlement Dupont SA", [("512000", "", "", 12000, 0), ("411000", "C001", "Dupont SA", 0, 12000)]),
    ("BQ", "BQ2", "20250225", "REL-02", "Paiement Grossiste Nord", [("401000", "F001", "Grossiste Nord", 18000, 0), ("512000", "", "", 0, 18000)]),
    ("BQ", "BQ3", "20250531", "REL-05", "Salaires et charges", [("641000", "", "", 8000, 0), ("645000", "", "", 3000, 0), ("512000", "", "", 0, 11000)]),
    ("BQ", "BQ4", "20250415", "REL-04", "Règlement Martin SARL", [("512000", "", "", 6000, 0), ("411000", "C002", "Martin SARL", 0, 6000)]),
    ("BQ", "BQ5", "20250715", "REL-07", "Règlement Dupont SA", [("512000", "", "", 24000, 0), ("411000", "C001", "Dupont SA", 0, 24000)]),
    ("BQ", "BQ6", "20250801", "REL-08", "Paiements fournisseurs", [("401000", "F001", "Grossiste Nord", 7200, 0), ("401000", "F003", "SCI Bureaux", 7200, 0), ("512000", "", "", 0, 14400)]),
    ("BQ", "BQ7", "20251015", "REL-10", "CFE", [("635000", "", "", 500, 0), ("512000", "", "", 0, 500)]),
    ("BQ", "BQ8", "20251215", "REL-12", "Agios", [("661000", "", "", 100, 0), ("512000", "", "", 0, 100)]),
    ("BQ", "BQ9", "20251010", "REL-10", "Règlement Bernard & Fils", [("512000", "", "", 3600, 0), ("411000", "C003", "Bernard & Fils", 0, 3600)]),
    ("OD", "OD1", "20251231", "INV", "Variation de stock", [("370000", "", "", 2000, 0), ("603700", "", "", 0, 2000)]),
    ("OD", "OD2", "20251231", "AMO", "Dotation aux amortissements", [("681100", "", "", 1500, 0), ("281000", "", "", 0, 1500)]),
    ("OD", "OD3", "20251231", "IS", "Impôt sur les sociétés", [("695000", "", "", 1000, 0), ("444000", "", "", 0, 1000)]),
]  # fmt: skip

ATELIER_2024 = [
    ("AN", "AN1", "20240101", "AN", "Reprise des soldes", [("512000", "", "", 15000, 0), ("101000", "", "", 0, 15000)]),
    ("VT", "VT1", "20240315", "F2024-001", "Facture Dupont SA", [("411000", "C001", "Dupont SA", 24000, 0), ("707000", "", "", 0, 20000), ("445710", "", "", 0, 4000)]),
    ("VT", "VT2", "20240910", "F2024-002", "Facture Martin SARL", [("411000", "C002", "Martin SARL", 12000, 0), ("707000", "", "", 0, 10000), ("445710", "", "", 0, 2000)]),
    ("AC", "AC1", "20240210", "A-701", "Grossiste Nord", [("607000", "", "", 14000, 0), ("445660", "", "", 2800, 0), ("401000", "F001", "Grossiste Nord", 0, 16800)]),
    ("AC", "AC2", "20240105", "A-702", "Loyer annuel SCI Bureaux", [("613200", "", "", 6000, 0), ("445660", "", "", 1200, 0), ("401000", "F003", "SCI Bureaux", 0, 7200)]),
    ("BQ", "BQ1", "20240415", "REL-04", "Règlement Dupont SA", [("512000", "", "", 24000, 0), ("411000", "C001", "Dupont SA", 0, 24000)]),
    ("BQ", "BQ2", "20240310", "REL-03", "Paiement Grossiste Nord", [("401000", "F001", "Grossiste Nord", 16800, 0), ("512000", "", "", 0, 16800)]),
    ("BQ", "BQ3", "20240630", "REL-06", "Salaires et charges", [("641000", "", "", 7000, 0), ("645000", "", "", 2500, 0), ("512000", "", "", 0, 9500)]),
    ("BQ", "BQ4", "20240205", "REL-02", "Paiement SCI Bureaux", [("401000", "F003", "SCI Bureaux", 7200, 0), ("512000", "", "", 0, 7200)]),
    ("BQ", "BQ5", "20241015", "REL-10", "CFE", [("635000", "", "", 400, 0), ("512000", "", "", 0, 400)]),
    ("OD", "OD1", "20241231", "AMO", "Dotation aux amortissements", [("681100", "", "", 1500, 0), ("281000", "", "", 0, 1500)]),
]  # fmt: skip

ETOILE_2025 = [
    ("AN", "AN1", "20250101", "AN", "Reprise des soldes", [("512000", "", "", 5000, 0), ("101000", "", "", 0, 5000)]),
    ("VT", "VT1", "20250210", "E-01", "Mission Société Générale d'Études", [("411000", "C010", "Société Générale d'Études", 18000, 0), ("706000", "", "", 0, 15000), ("445710", "", "", 0, 3000)]),
    ("VT", "VT2", "20250520", "E-02", "Mission Hôtel Réal", [("411000", "C011", "Hôtel Réal", 6000, 0), ("706000", "", "", 0, 5000), ("445710", "", "", 0, 1000)]),
    ("AC", "AC1", "20250301", "T-11", "Télécom Éco", [("626000", "", "", 1200, 0), ("445660", "", "", 240, 0), ("401000", "F010", "Télécom Éco", 0, 1440)]),
    ("AC", "AC2", "20250401", "S-12", "Assurances des Amis", [("616000", "", "", 800, 0), ("401000", "F011", "Assurances des Amis", 0, 800)]),
    ("BQ", "BQ1", "20250630", "B-06", "Subvention région", [("512000", "", "", 2000, 0), ("740000", "", "", 0, 2000)]),
    ("BQ", "BQ2", "20250315", "B-03", "Règlement Société Générale d'Études", [("512000", "", "", 18000, 0), ("411000", "C010", "Société Générale d'Études", 0, 18000)]),
    ("BQ", "BQ3", "20250731", "B-07", "Salaires et charges", [("641000", "", "", 9000, 0), ("645000", "", "", 4000, 0), ("512000", "", "", 0, 13000)]),
    ("BQ", "BQ4", "20250415", "B-04", "Paiement Télécom Éco", [("401000", "F010", "Télécom Éco", 1440, 0), ("512000", "", "", 0, 1440)]),
    ("BQ", "BQ5", "20250930", "B-09", "Intérêts créditeurs", [("512000", "", "", 50, 0), ("768000", "", "", 0, 50)]),
    ("BQ", "BQ6", "20251130", "B-11", "Pénalité de retard", [("671200", "", "", 300, 0), ("512000", "", "", 0, 300)]),
    ("BQ", "BQ7", "20251201", "B-12", "Cotisation professionnelle", [("658800", "", "", 100, 0), ("512000", "", "", 0, 100)]),
]  # fmt: skip

HALLES_2025 = [  # VT1 is out of balance by 100,00 (the VAT line was typed 100 instead of 200)
    ("AN", "AN1", "20250101", "AN", "Reprise des soldes", [("512000", "", "", 3000, 0), ("101000", "", "", 0, 3000)]),
    ("VT", "VT1", "20250301", "H-01", "Café du Port", [("411000", "C100", "Café du Port", 1200, 0), ("707000", "", "", 0, 1000), ("445710", "", "", 0, 100)]),
    ("VT", "VT2", "20250401", "H-02", "Épicerie Fine", [("411000", "C101", "Épicerie Fine", 2400, 0), ("707000", "", "", 0, 2000), ("445710", "", "", 0, 400)]),
    ("AC", "AC1", "20250201", "M-01", "Moulins de France", [("607000", "", "", 1500, 0), ("445660", "", "", 300, 0), ("401000", "F100", "Moulins de France", 0, 1800)]),
    ("BQ", "BQ1", "20250501", "R-05", "Règlement Épicerie Fine", [("512000", "", "", 2400, 0), ("411000", "C101", "Épicerie Fine", 0, 2400)]),
    ("BQ", "BQ2", "20250601", "R-06", "Paiement Moulins de France", [("401000", "F100", "Moulins de France", 1800, 0), ("512000", "", "", 0, 1800)]),
    ("OD", "OD1", "20251231", "EDF", "Électricité décembre", [("606100", "", "", 100, 0), ("401000", "F101", "Énergie Ville", 0, 100)]),
]  # fmt: skip

OUEST_2025 = [  # an offset year: 1 July 2024 → 30 June 2025
    ("AN", "AN1", "20240701", "AN", "Reprise des soldes", [("512000", "", "", 8000, 0), ("101000", "", "", 0, 8000)]),
    ("VT", "VT1", "20240915", "MO-01", "Mairie de Vannes", [("411000", "C200", "Mairie de Vannes", 30000, 0), ("701000", "", "", 0, 25000), ("445710", "", "", 0, 5000)]),
    ("VT", "VT2", "20250310", "MO-02", "M. Le Goff", [("411000", "C201", "M. Le Goff", 6000, 0), ("701000", "", "", 0, 5000), ("445710", "", "", 0, 1000)]),
    ("AC", "AC1", "20240801", "BM-01", "Bois du Morbihan", [("601000", "", "", 10000, 0), ("445660", "", "", 2000, 0), ("401000", "F200", "Bois du Morbihan", 0, 12000)]),
    ("OD", "OD1", "20250630", "INV", "Production stockée", [("355000", "", "", 1000, 0), ("713500", "", "", 0, 1000)]),
    ("BQ", "BQ1", "20241031", "BQ-10", "Règlement Mairie de Vannes", [("512000", "", "", 30000, 0), ("411000", "C200", "Mairie de Vannes", 0, 30000)]),
    ("BQ", "BQ2", "20240901", "BQ-09", "Paiement Bois du Morbihan", [("401000", "F200", "Bois du Morbihan", 12000, 0), ("512000", "", "", 0, 12000)]),
    ("BQ", "BQ3", "20250131", "BQ-01", "Salaires et charges", [("641000", "", "", 12000, 0), ("645000", "", "", 5000, 0), ("512000", "", "", 0, 17000)]),
    ("OD", "OD2", "20250630", "AMO", "Dotation aux amortissements", [("681100", "", "", 2000, 0), ("281000", "", "", 0, 2000)]),
    ("OD", "OD3", "20250630", "IS", "Impôt sur les sociétés", [("695000", "", "", 500, 0), ("444000", "", "", 0, 500)]),
]  # fmt: skip


def _amount(v: int, dot: bool = False) -> str:
    s = f"{v:.2f}"
    return s if dot else s.replace(".", ",")


def lines(entries, *, sens: bool = False, dot: bool = False) -> list[list[str]]:
    head = list(HEAD)
    if sens:
        i = head.index("Debit")
        head[i : i + 2] = ["Montant", "Sens"]
    out = [head]
    for journal, num, date, piece, label, rows in entries:
        for account, aux, aux_lib, debit, credit in rows:
            amounts = ([_amount(debit or credit, dot), "D" if debit else "C"] if sens else
                       [_amount(debit, dot), _amount(credit, dot)])  # fmt: skip
            out.append([journal, JOURNALS[journal], num, date, account, ACCOUNTS[account], aux, aux_lib, piece, date,
                        label, *amounts, "", "", date, "", ""])  # fmt: skip
    return out


def write(name: str, rows: list[list[str]], *, sep: str = "\t", encoding: str = "utf-8") -> Path:
    p = HERE / name
    p.write_bytes("\r\n".join(sep.join(r) for r in rows).encode(encoding) + b"\r\n")
    return p


FIXTURES = {
    "fec_atelier_2025.txt": lambda: write("fec_atelier_2025.txt", lines(ATELIER_2025)),
    "fec_atelier_2024.txt": lambda: write("fec_atelier_2024.txt", lines(ATELIER_2024)),
    "fec_etoile_2025_pipe.txt": lambda: write("fec_etoile_2025_pipe.txt", lines(ETOILE_2025), sep="|", encoding="cp1252"),
    "fec_halles_2025_desequilibre.txt": lambda: write("fec_halles_2025_desequilibre.txt", lines(HALLES_2025)),
    "fec_ouest_2025_sens.txt": lambda: write("fec_ouest_2025_sens.txt", lines(OUEST_2025, sens=True, dot=True),
                                             encoding="utf-8-sig"),
}  # fmt: skip


if __name__ == "__main__":
    for make in FIXTURES.values():
        print(make())
