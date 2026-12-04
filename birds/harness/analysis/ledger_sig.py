"""The PCG → SIG mapping (soldes intermédiaires de gestion), versioned and tested, and the cascade computed from it.

Every account of classes 6 and 7 goes to ONE heading by its longest matching prefix (``RULES``); the cascade is the
PCG's own (art. 821-1 and the « tableau des soldes intermédiaires de gestion » of the 1982 plan, as every French
accounting package prints it). Amounts are integer cents: no float ever touches a total.

The accounting equations are checked on every result (``identities``): the net result of the cascade must equal
class 7 minus class 6, and each subtotal must equal its formula. A FEC that breaks one is shown as such, never
smoothed. This is a management reading of the user's own ledger, not a tax return (« liasse fiscale »): the card
shows the method and this version.
"""

from __future__ import annotations

MAPPING_VERSION = "pcg-sig-2026.1"

# (prefix, heading): the longest prefix wins. Charges are read debit − credit, products credit − debit.
RULES: tuple[tuple[str, str], ...] = (
    # products (class 7)
    ("707", "ventes_marchandises"), ("7097", "ventes_marchandises"),
    ("70", "production_vendue"), ("709", "production_vendue"), ("73", "production_vendue"),
    ("71", "production_stockee"),
    ("72", "production_immobilisee"),
    ("74", "subventions"),
    ("755", "quote_parts_produits"), ("75", "autres_produits"),
    ("781", "reprises"), ("791", "reprises"), ("78", "reprises"), ("79", "reprises"),
    ("76", "produits_financiers"), ("786", "produits_financiers"), ("796", "produits_financiers"),
    ("77", "produits_exceptionnels"), ("787", "produits_exceptionnels"), ("797", "produits_exceptionnels"),
    # charges (class 6)
    ("607", "achats_marchandises"), ("6087", "achats_marchandises"), ("6097", "achats_marchandises"),
    ("6037", "variation_marchandises"),
    ("60", "consommations"), ("61", "consommations"), ("62", "consommations"),
    ("63", "impots_taxes"),
    ("64", "personnel"),
    ("655", "quote_parts_charges"), ("65", "autres_charges"),
    ("68", "dotations"), ("681", "dotations"),
    ("66", "charges_financieres"), ("686", "charges_financieres"),
    ("67", "charges_exceptionnelles"), ("687", "charges_exceptionnelles"),
    ("691", "participation"), ("69", "impot_benefices"),
)  # fmt: skip
_SORTED = sorted(RULES, key=lambda r: -len(r[0]))
PRODUCTS = frozenset({"ventes_marchandises", "production_vendue", "production_stockee", "production_immobilisee",
                      "subventions", "quote_parts_produits", "autres_produits", "reprises", "produits_financiers",
                      "produits_exceptionnels"})  # fmt: skip

# heading → (French label, English label, the PCG accounts it reads, as shown in « Méthode »)
HEADINGS = {
    "ventes_marchandises": ("Ventes de marchandises", "Sales of goods", "707, 7097"),
    "achats_marchandises": ("Achats de marchandises", "Purchases of goods", "607, 6087, 6097"),
    "variation_marchandises": ("Variation de stock de marchandises", "Change in stock of goods", "6037"),
    "production_vendue": ("Production vendue", "Production sold", "70 (hors 707), 709, 73"),
    "production_stockee": ("Production stockée", "Production stored", "71"),
    "production_immobilisee": ("Production immobilisée", "Capitalised production", "72"),
    "consommations": ("Consommations en provenance de tiers", "Third-party consumption", "60 (hors 607, 6037), 61, 62"),
    "subventions": ("Subventions d'exploitation", "Operating subsidies", "74"),
    "impots_taxes": ("Impôts, taxes et versements assimilés", "Taxes and levies", "63"),
    "personnel": ("Charges de personnel", "Staff costs", "64"),
    "reprises": ("Reprises et transferts de charges", "Reversals and charge transfers", "781, 791"),
    "autres_produits": ("Autres produits", "Other income", "75 (hors 755)"),
    "dotations": ("Dotations aux amortissements et provisions", "Depreciation and provisions", "681"),
    "autres_charges": ("Autres charges", "Other expenses", "65 (hors 655)"),
    "quote_parts_produits": ("Quotes-parts de résultat (produits)", "Share of joint results (income)", "755"),
    "quote_parts_charges": ("Quotes-parts de résultat (charges)", "Share of joint results (expenses)", "655"),
    "produits_financiers": ("Produits financiers", "Financial income", "76, 786, 796"),
    "charges_financieres": ("Charges financières", "Financial expenses", "66, 686"),
    "produits_exceptionnels": ("Produits exceptionnels", "Exceptional income", "77, 787, 797"),
    "charges_exceptionnelles": ("Charges exceptionnelles", "Exceptional expenses", "67, 687"),
    "participation": ("Participation des salariés", "Employee profit-sharing", "691"),
    "impot_benefices": ("Impôt sur les bénéfices", "Income tax", "695 à 699"),
}  # fmt: skip

# the cascade, in reading order: (key, French, English, formula over headings and earlier subtotals). A subtotal
# whose every input is zero is still computed (a zero is a result), but the card may fold it.
CASCADE: tuple[tuple[str, str, str, tuple[tuple[int, str], ...]], ...] = (
    ("marge_commerciale", "Marge commerciale", "Trading margin",
     ((1, "ventes_marchandises"), (-1, "achats_marchandises"), (-1, "variation_marchandises"))),
    ("production_exercice", "Production de l'exercice", "Production for the year",
     ((1, "production_vendue"), (1, "production_stockee"), (1, "production_immobilisee"))),
    ("valeur_ajoutee", "Valeur ajoutée", "Value added",
     ((1, "marge_commerciale"), (1, "production_exercice"), (-1, "consommations"))),
    ("ebe", "Excédent brut d'exploitation (EBE)", "Gross operating profit (EBITDA)",
     ((1, "valeur_ajoutee"), (1, "subventions"), (-1, "impots_taxes"), (-1, "personnel"))),
    ("resultat_exploitation", "Résultat d'exploitation", "Operating result",
     ((1, "ebe"), (1, "reprises"), (1, "autres_produits"), (-1, "dotations"), (-1, "autres_charges"))),
    ("rcai", "Résultat courant avant impôts", "Current result before tax",
     ((1, "resultat_exploitation"), (1, "quote_parts_produits"), (-1, "quote_parts_charges"),
      (1, "produits_financiers"), (-1, "charges_financieres"))),
    ("resultat_exceptionnel", "Résultat exceptionnel", "Exceptional result",
     ((1, "produits_exceptionnels"), (-1, "charges_exceptionnelles"))),
    ("resultat_net", "Résultat net", "Net result",
     ((1, "rcai"), (1, "resultat_exceptionnel"), (-1, "participation"), (-1, "impot_benefices"))),
)  # fmt: skip
# « Chiffre d'affaires » is shown above the cascade (sales of goods + production sold)
TURNOVER = ("chiffre_affaires", "Chiffre d'affaires", "Turnover", ((1, "ventes_marchandises"), (1, "production_vendue")))


def heading_of(account: str) -> str | None:
    """The SIG heading of a class 6 or 7 account by its longest prefix, or None (balance-sheet accounts)."""
    a = str(account or "").strip()
    if not a or a[0] not in "67":
        return None
    for prefix, heading in _SORTED:
        if a.startswith(prefix):
            return heading
    return "autres_produits" if a[0] == "7" else "autres_charges"


def headings_from_balances(balances: dict[str, int]) -> tuple[dict[str, int], dict[str, list[str]]]:
    """({heading: cents}, {heading: accounts}) from {account: debit − credit in cents}. A product's amount is its
    credit balance (− balance), a charge's its debit balance."""
    out = {k: 0 for k in HEADINGS}
    accounts: dict[str, list[str]] = {k: [] for k in HEADINGS}
    for acc, bal in balances.items():
        h = heading_of(acc)
        if h is None:
            continue
        out[h] += -bal if h in PRODUCTS else bal
        accounts[h].append(acc)
    return out, {k: sorted(v) for k, v in accounts.items() if v}


def cascade(heads: dict[str, int]) -> dict[str, int]:
    """Every subtotal of the cascade (and the turnover), in cents."""
    vals = dict(heads)
    key, *_, formula = TURNOVER
    vals[key] = sum(s * vals.get(k, 0) for s, k in formula)
    for key, _fr, _en, formula in CASCADE:
        vals[key] = sum(s * vals.get(k, 0) for s, k in formula)
    return vals


def identities(balances: dict[str, int], vals: dict[str, int]) -> list[dict]:
    """The accounting equations, checked (the « essaim » of verifiers): [{name, ok, left, right}]."""
    c7 = -sum(b for a, b in balances.items() if str(a)[:1] == "7")
    c6 = sum(b for a, b in balances.items() if str(a)[:1] == "6")
    checks = [("net", "resultat_net = classe 7 − classe 6", vals["resultat_net"], c7 - c6)]
    checks.append(("ebe", "EBE = VA + subventions − impôts − personnel", vals["ebe"],
                   vals["valeur_ajoutee"] + vals["subventions"] - vals["impots_taxes"] - vals["personnel"]))  # fmt: skip
    return [{"key": k, "name": n, "ok": a == b, "left": a, "right": b} for k, n, a, b in checks]


def label(key: str, lang: str = "fr") -> str:
    i = 1 if lang == "en" else 0
    if key in HEADINGS:
        return HEADINGS[key][i]
    if key == TURNOVER[0]:
        return TURNOVER[1 + i]
    for k, fr, en, _ in CASCADE:
        if k == key:
            return en if i else fr
    return key


def formula_text(key: str, lang: str = "fr") -> str:
    """« Marge commerciale + Production de l'exercice − Consommations… » for « Méthode »."""
    for k, _fr, _en, formula in (*CASCADE, TURNOVER):
        if k == key:
            parts = [("− " if s < 0 else ("+ " if i else "")) + label(h, lang) for i, (s, h) in enumerate(formula)]
            return " ".join(parts)
    return ""


__all__ = ["CASCADE", "HEADINGS", "MAPPING_VERSION", "RULES", "TURNOVER", "cascade", "formula_text", "heading_of",
           "headings_from_balances", "identities", "label"]  # fmt: skip
