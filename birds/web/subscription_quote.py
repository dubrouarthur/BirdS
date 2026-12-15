"""Internal, side-effect-free upgrade estimates. No charge, refund or entitlement change.

Inputs come from the trusted, settled ledger, never from a browser. All monetary values
are gross cents including VAT. Credit units are millionths of a credit, NOT money.
Do not infer the paid bucket from a combined balance that includes promotional credits.

A future settlement must lock the account, verify against a fresh snapshot, retire the
source grant and its remaining invoice lines, replace the carry balance, grant the new
allowance and advance the ledger version atomically. Use the signature for idempotency.
A signature cannot prevent replay in the absence of that transaction.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta

# BirdCloud billing order and number of calendar months in an invoice.
_PERIODS = {"free": 1, "essential": 12, "plus": 1, "pro": 1, "max": 1}
_TTL = timedelta(minutes=10)


@dataclass(frozen=True)
class Allocation:
    """One calendar month's original settled funding and value already returned.

    Include only the price actually paid after discounts. Refunds and earlier credit
    notes are disjoint amounts against that original line, not a new lower unit price.
    """
    funded_cents: int
    refunded_cents: int = 0
    credited_cents: int = 0


@dataclass(frozen=True)
class Receipt:
    """Immutable original invoice. Each line starts on the next UTC month.

    captured_cents excludes the applied credit note. An applied note transfers
    previously paid value from a CLOSED grant, never a coupon, bonus or free trial.
    """
    invoice_id: str
    first_month: date
    captured_cents: int
    applied_cents: int
    allocations: tuple[Allocation, ...]


@dataclass(frozen=True)
class Snapshot:
    account_id: str
    ledger_version: int  # advances on every reservation, debit, refund or change of grant
    month: date
    plan_id: str
    paid_included_micros: int
    paid_remaining_micros: int
    incomplete: bool
    in_flight: int
    receipt: Receipt | None
    carry_cents: int = 0  # separately held, unused, previously paid credit notes only


@dataclass(frozen=True)
class Offer:
    """Current published upgrade destination. The price is monthly, including VAT."""
    plan_id: str
    catalogue_version: int
    plan_version: int
    monthly_price_cents: int
    monthly_credits_micros: int


@dataclass(frozen=True)
class Quote:
    account_id: str
    ledger_version: int
    month: date
    from_plan: str
    target: Offer
    issued_at: datetime
    expires_at: datetime
    current_credit_cents: int
    future_credit_cents: int
    previous_carry_cents: int
    invoice_cents: int
    applied_cents: int
    due_cents: int
    carry_cents: int
    signature: str

    @property
    def new_allowance_micros(self) -> int:
        """Replacement allowance for this month, even on an annual invoice."""
        return self.target.monthly_credits_micros


def _amount(*values: int, minimum: int = 0) -> None:
    if any(type(n) is not int or n < minimum for n in values):
        raise ValueError("invalid integer amount or version")


def _identifier(value: str) -> None:
    if type(value) is not str or not value.strip() or not value.isprintable():
        raise ValueError("missing ledger reference")


def _utc(now: datetime) -> datetime:
    if type(now) is not datetime or now.utcoffset() is None:
        raise ValueError("timezone required")
    return now.astimezone(UTC)


def _unused(state: Snapshot) -> tuple[int, int]:
    """Unused paid value in this month and in future prepaid months, separately."""
    total, left = state.paid_included_micros, state.paid_remaining_micros
    _amount(total, left, state.carry_cents, state.in_flight)
    if state.incomplete is not False or state.in_flight:
        raise ValueError("usage not final")
    if left > total:
        raise ValueError("invalid paid balance")
    receipt = state.receipt
    if state.plan_id == "free":
        if total or receipt is not None:
            raise ValueError("free credits cannot fund an upgrade")
        return 0, 0
    if type(receipt) is not Receipt:
        raise ValueError("settled invoice required")
    _identifier(receipt.invoice_id)
    _amount(receipt.captured_cents, receipt.applied_cents)
    first, lines = receipt.first_month, receipt.allocations
    if (type(first) is not date or first.day != 1 or type(lines) is not tuple
            or len(lines) != _PERIODS[state.plan_id]):
        raise ValueError("invoice requires explicit calendar month allocations")
    index = (state.month.year - first.year) * 12 + state.month.month - first.month
    if not 0 <= index < len(lines):
        raise ValueError("invoice does not cover this month")
    funded = current = future = 0
    for i, line in enumerate(lines):
        if type(line) is not Allocation:
            raise ValueError("invalid invoice allocation")
        _amount(line.funded_cents, line.refunded_cents, line.credited_cents)
        funded += line.funded_cents
        returned = line.refunded_cents + line.credited_cents
        if returned > line.funded_cents:
            raise ValueError("overcredited invoice allocation")
        if i == index:
            if line.funded_cents and not total:
                raise ValueError("missing paid allowance")
            if total:
                # Deduct prior returns AFTER flooring, avoiding a second credit on
                # an already refunded, unused portion of this month's grant.
                current = max(0, line.funded_cents * left // total - returned)
        elif i > index:
            future += line.funded_cents - returned
    if funded != receipt.captured_cents + receipt.applied_cents:
        raise ValueError("unreconciled invoice")
    return current, future


def _signature(quote: Quote, state: Snapshot, key: bytes) -> str:
    if type(key) is not bytes or len(key) < 32:
        raise ValueError("a private signing key of at least 32 bytes is required")
    data = ["bird.subscription.upgrade.v1", asdict(state), asdict(replace(quote, signature=""))]
    body = json.dumps(data, sort_keys=True, separators=(",", ":"), default=lambda dt: dt.isoformat())
    return hmac.new(key, body.encode(), hashlib.sha256).hexdigest()


def issue(state: Snapshot, target: Offer, *, now: datetime, signing_key: bytes) -> Quote:
    """Quote a strict tier increase. A quote never lasts beyond the current UTC month."""
    issued = _utc(now)
    month = issued.date().replace(day=1)
    if type(state) is not Snapshot or type(target) is not Offer or state.month != month:
        raise ValueError("current ledger snapshot required")
    _identifier(state.account_id)
    _identifier(state.plan_id)
    _identifier(target.plan_id)
    tiers = tuple(_PERIODS)
    if state.plan_id not in tiers or target.plan_id not in tiers or tiers.index(target.plan_id) <= tiers.index(state.plan_id):
        raise ValueError("only upgrades can be quoted")
    _amount(state.ledger_version, target.catalogue_version, target.plan_version,
            target.monthly_price_cents, target.monthly_credits_micros, minimum=1)
    current, future = _unused(state)
    invoice = target.monthly_price_cents * _PERIODS[target.plan_id]
    available = current + future + state.carry_cents
    applied = min(available, invoice)
    boundary = (issued.replace(day=1, hour=0, minute=0, second=0, microsecond=0) + timedelta(days=32)).replace(day=1)
    draft = Quote(state.account_id, state.ledger_version, month, state.plan_id, target, issued,
                  min(issued + _TTL, boundary), current, future, state.carry_cents,
                  invoice, applied, invoice - applied, available - applied, "")
    return replace(draft, signature=_signature(draft, state, signing_key))


def verify(quote: Quote, state: Snapshot, target: Offer, *, now: datetime, signing_key: bytes) -> Quote:
    """Validate the signed payload AND reprice with the current locked ledger and live offer."""
    clock = _utc(now)
    if type(quote) is not Quote or not _utc(quote.issued_at) <= clock < _utc(quote.expires_at):
        raise ValueError("expired or premature quote")
    fresh = issue(state, target, now=quote.issued_at, signing_key=signing_key)
    if (type(quote.signature) is not str or not quote.signature.isascii()
            or not hmac.compare_digest(quote.signature, fresh.signature)
            or not hmac.compare_digest(quote.signature, _signature(quote, state, signing_key))):
        raise ValueError("stale or invalid quote")
    return fresh
