"""Markers shared by chat language detection and file analysis.

An ordinary turn or a regenerated answer needs only the delimiters. Reading the user's words should
not import spreadsheet engines, accounting or statistics into the request handler.
"""

WORKBOOK_MARKERS = ("\n\n[Bird a modifié « ", "\n\n[Bird modified '", "\n\n[Bird propose ", "\n\n[Bird proposes ",
           "\n\n[Bird a vérifié « ", "\n\n[Bird checked '", "\n\n[Bird a lu la formule", "\n\n[Bird read the formula",
           "\n\n[Bird a calculé sur « ", "\n\n[Bird computed on '", "\n\n[La modification demandée",
           "\n\n[The change asked")  # fmt: skip
LEDGER_MARKERS = ("\n\n[Bird a lu le FEC « ", "\n\n[Bird read the FEC '")
MARKERS = ("\n\n[Bird a analysé « ", "\n\n[Bird analysed '", "\n\n[Bird a lu « ", "\n\n[Bird read '",
           *WORKBOOK_MARKERS,  # the workbook module's notes (birds/harness/workbook/hooks.py)
           *LEDGER_MARKERS)  # « Mes comptes » (birds/harness/analysis/ledger_hooks.py)


def strip_note(text: str) -> str:
    """``text`` without the data note added to it (always last): a regenerated turn never gets it twice, and the
    user's own words never include it."""
    if "\n\n[" not in text:
        return text
    cut = min((i for i in (text.find(m) for m in MARKERS) if i >= 0), default=-1)
    return text if cut < 0 else text[:cut]
