"""Trigger bench family « ledger » (birds/harness/analysis/ledger_*.py, « Mes comptes en 2 minutes »): the user's FEC
attached (fec_atelier_2025.txt), the harness's rules plan only (no model). YES must become the ledger module's turn
with the expected intent; NO must never be its turn: the false friends without a FEC (accounting questions, a CSV of
sales), a turn about something else with the FEC attached (in words the planner's fixed lists hold, and in others),
and an earlier FEC on a turn that does not ask for it, alone or with a CSV or a PDF brought by this message."""

from __future__ import annotations

from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "data"
FEC = "fec_atelier_2025.txt"

LEDGER_YES = [
    ("analyse mes comptes", "overview"), ("fais le bilan de mon FEC", "overview"), ("résume mes comptes", "overview"),
    ("analyse my accounts", "overview"), ("quel est mon EBE ?", "sig"), ("calcule ma marge commerciale", "sig"),
    ("quel résultat net cette année ?", "sig"), ("what is my net profit?", "sig"),
    ("ma trésorerie mois par mois", "cash"), ("solde de la banque fin décembre", "cash"),
    ("show my cash month by month", "cash"), ("mes plus gros clients", "tiers"), ("mon DSO ?", "tiers"),
    ("délais de paiement fournisseurs", "tiers"), ("top suppliers", "tiers"), ("mon FEC est-il équilibré ?", "balance"),
    ("y a-t-il des écritures déséquilibrées ?", "balance"), ("is my ledger in balance?", "balance"),
    ("compare à l'exercice précédent", "compare"), ("versus last year", "compare"),
    ("exporte en .xlsx avec formules", "export"), ("give me an Excel file", "export"),
    ("3 diapos pour le CA", "slides"), ("make a deck for the board", "slides"),
    # an earlier FEC: the accounts named, even with a CSV brought by this message
    ("earlier:quelle est ma trésorerie ?", "cash"), ("earlier:et mon EBE ?", "sig"),
    ("earlier+csv:et dans mes comptes, quel est le CA ?", "sig"), ("earlier+csv:analyse mon FEC", "overview"),
]  # fmt: skip
LEDGER_NO = [
    # the false friends, no FEC in the turn
    ("c'est quoi un FEC ?", False), ("comment calculer un EBE ?", False), ("analyse mes comptes", False),
    ("quel est mon DSO ?", False), ("fais 3 diapos sur la comptabilité", False), ("exporte en Excel", False),
    # a CSV of sales is the data card's, never the ledger's
    ("ventes.csv:quel est le CA par région ?", True), ("ventes.csv:analyse ce fichier", True),
    # the FEC attached, the turn about something else
    ("écris un mail à Paul pour la réunion de lundi", True), ("traduis « bonjour » en anglais", True),
    ("raconte-moi une blague", True), ("quelle météo demain à Rennes ?", True),
    ("write an email to my accountant", True), ("donne-moi une recette de crêpes", True),
    # … in words the fixed lists do not hold (finding 9 of the review): a thank-you, a chart the card does not draw
    ("merci", True), ("thanks a lot", True), ("fais un graphique du CA par mois", True),
    ("trace la courbe des ventes", True),
    # an earlier FEC, a CSV brought by this message: the CSV is the subject (« ça » is never « CA »)
    ("earlier+csv:analyse ce fichier", True), ("earlier+csv:résume ce document", True),
    ("earlier+csv:traduis le résumé en anglais", True), ("earlier+csv:quel est le CA par région ?", True),
    ("earlier+csv:ça marche ?", True), ("earlier+csv:regarde ce tableau", True),
    ("earlier+csv:fais un graphique du CA par mois", True), ("earlier+csv:quelle est la marge par produit ?", True),
    ("earlier+csv:what is the revenue by region?", True),
    # an earlier FEC, a PDF brought by this message
    ("earlier+pdf:résume ce PDF", True), ("earlier+pdf:analyse ce document", True),
    ("earlier+pdf:quel est le résultat de l'étude ?", True),
    # an earlier FEC, nothing brought, a turn that does not ask for the accounts
    ("earlier:analyse ce fichier", True), ("earlier:fais 3 diapos sur la RSE", True),
    ("earlier:exporte la liste en Excel", True), ("earlier:ça marche ?", True), ("earlier:bonjour", True),
]  # fmt: skip


def _prepare(q: str, with_file: bool = True, fresh=None):
    from birds.harness.analysis import hooks

    if q.startswith("ventes.csv:"):
        return hooks.prepare(DATA, ["ventes.csv"], q.split(":", 1)[1], fresh=fresh)
    if q.startswith("earlier+csv:"):  # the FEC of an earlier message, ventes.csv brought by this one
        return hooks.prepare(DATA, [FEC, "ventes.csv"], q.split(":", 1)[1], fresh=["ventes.csv"])
    if q.startswith("earlier+pdf:"):
        return hooks.prepare(DATA, [FEC, "rapport.pdf"], q.split(":", 1)[1], fresh=["rapport.pdf"])
    if q.startswith("earlier:"):
        return hooks.prepare(DATA, [FEC], q.split(":", 1)[1], fresh=[])
    return hooks.prepare(DATA, [FEC] if with_file else [], q, fresh=fresh)


def started(item) -> bool:
    q, intent = item
    prep = _prepare(q)
    return bool(getattr(prep, "ledger", False)) and prep.card.get("intent") == intent


def touched(item) -> bool:
    q, with_file = item if isinstance(item, tuple) else (item, True)
    return bool(getattr(_prepare(q, with_file), "ledger", False))


__all__ = ["LEDGER_NO", "LEDGER_YES", "started", "touched"]
