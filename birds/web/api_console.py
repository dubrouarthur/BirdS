"""The « Bird API » console of the app (docs/API.md « Console »): its « Appels types » and its « Tester » playground.

The playground runs ONE fixed, tiny sample through Bird's own API pipeline (hold, run, settle, call log) with the
signed-in person's session: the browser never holds a raw key, and it can only pick a sample by name, never send a
body of its own. Each sample is short (a few lines of a made-up invoice, a short reply, the cheapest level), and the
page asks for a confirmation with the estimate before it runs: credits are really used.

The estimates of the quick-start examples come from api_pricing (the hold: the most a call of that shape can cost).
"""

from __future__ import annotations

from . import api_pricing

SAMPLE_NAME = "facture-exemple.txt"
SAMPLE_DOC = {
    "fr": ("FACTURE N° F-2026-0142\nDate : 2 décembre 2026\nVendeur : Atelier Colibri, 12 rue des Tilleuls, 69003 Lyon\n"
           "Client : Société Hirondelle\n\n2 x Reliure toile — 45,00 €\n1 x Dorure du titre — 30,00 €\n\n"
           "Total HT : 120,00 €\nTVA 20 % : 24,00 €\nTotal TTC : 144,00 €\nÉchéance : 2 janvier 2027\n"),
    "en": ("INVOICE No. F-2026-0142\nDate: 2 December 2026\nSeller: Atelier Colibri, 12 rue des Tilleuls, 69003 Lyon\n"
           "Customer: Hirondelle Ltd\n\n2 x Cloth binding — €45.00\n1 x Title gilding — €30.00\n\n"
           "Total excl. VAT: €120.00\nVAT 20%: €24.00\nTotal incl. VAT: €144.00\nDue: 2 January 2027\n"),
}  # fmt: skip
SCHEMA = {"type": "object", "properties": {"numero": {"type": "string"}, "date": {"type": "string"},
                                           "total_ttc": {"type": "number"}},
          "required": ["numero", "total_ttc"]}  # fmt: skip
QUESTION = {"fr": "Quelle est la date d'échéance ?", "en": "When is the payment due?"}
HELLO = {"fr": "Présente Bird en une phrase.", "en": "Introduce Bird in one sentence."}
LEVEL = "colibri"  # the cheapest level: a sample is a check, not a task

# the samples of « Tester »
SAMPLES = ("chat", "extract", "ask")


def body(sample: str, lang: str) -> dict:
    """The fixed body of one sample (never anything the browser sent)."""
    doc = [{"name": SAMPLE_NAME, "text": SAMPLE_DOC[lang]}]
    if sample == "chat":
        return {"model": "bird-s-4b", "messages": [{"role": "user", "content": HELLO[lang]}], "max_tokens": 80,
                "bird": {"reasoning": LEVEL, "tools": {"web": False, "code": False, "office": False,
                                                       "charts": False}}}  # fmt: skip
    if sample == "extract":
        return {"files": doc, "schema": SCHEMA, "reasoning": LEVEL}
    if sample == "ask":
        return {"files": doc, "question": QUESTION[lang], "reasoning": LEVEL}
    raise ValueError("unknown sample")


def examples() -> dict:
    """The worst-case credits (the hold) of the quick-start examples, as the page shows them: « au plus N crédits »."""
    return {
        "chat": api_pricing.estimate(200, 512, level="hirondelle"),
        "extract": api_pricing.estimate(600, 2048, pages=2, level="hirondelle", repair=True),
        "ask": api_pricing.estimate(400, 1024, pages=2, level="hirondelle", repair=True),
        "ocr": api_pricing.estimate(300, 2048, pages=1, scanned_pages=1, level="hirondelle"),
    }
