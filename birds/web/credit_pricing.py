"""Price suggestions in integer units. Admin prices and published allowances stay configurable."""

DEFAULT_MARGIN_BPS = 4_000
_WHOLE = 10_000
_FRANCE_VAT_BPS = 2_000


def _retained(amount: int, margin_bps: int) -> int:
    if type(amount) is not int or amount <= 0 or type(margin_bps) is not int or not 0 <= margin_bps < _WHOLE:
        raise ValueError("expected a positive integer amount and 0–9999 basis points")
    return _WHOLE - margin_bps


def suggested_debit(cost_micros: int, margin_bps: int = DEFAULT_MARGIN_BPS) -> int:
    """Microcredits per unit (M tokens or MP), rounded up. One nominal credit is €1 before VAT."""
    retained = _retained(cost_micros, margin_bps)
    return (cost_micros * _WHOLE + retained - 1) // retained


def suggested_allowance(price_cents: int, margin_bps: int = DEFAULT_MARGIN_BPS) -> int:
    """Hundredths of a credit, rounded down from a paid monthly price including VAT.

    Annual plans already store a monthly price. Zero is not publishable as a
    paid allowance. Never default a free grant from this paid-plan estimate.
    """
    retained = _retained(price_cents, margin_bps)
    return price_cents * retained // (_WHOLE + _FRANCE_VAT_BPS)
