"""Settled ledger scenarios only, no database, checkout or account mutation."""
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from birds.web import subscription_quote as Q

ONE = 1_000_000
KEY = bytes(range(32))
MONTH = date(2026, 12, 1)
NOW = datetime(2026, 12, 15, 15, tzinfo=UTC)
INVOICE = Q.Receipt("original", MONTH, 1000, 0, (Q.Allocation(1000),))
STATE = Q.Snapshot("account", 43, MONTH, "plus", 10 * ONE, 5 * ONE, False, 0, INVOICE)
PRO = Q.Offer("pro", 15, 2, 2000, 20 * ONE)
MAX = Q.Offer("max", 15, 1, 9500, 120 * ONE)


def quote(state=STATE, offer=PRO, now=NOW):
    return Q.issue(state, offer, now=now, signing_key=KEY)


def check(q, state=STATE, offer=PRO, now=NOW, key=KEY):
    return Q.verify(q, state, offer, now=now, signing_key=key)


def test_ten_euros_paid_half_left_no_rollover_or_change_of_account():
    q = quote()
    assert q.invoice_cents == 2000
    assert q.current_credit_cents == q.applied_cents == 500
    assert q.future_credit_cents == q.previous_carry_cents == q.carry_cents == 0
    assert q.due_cents == 1500
    assert q.new_allowance_micros == 20 * ONE
    assert STATE.paid_remaining_micros == 5 * ONE
    assert q == quote() == check(q, now=NOW + timedelta(minutes=9))


@pytest.mark.parametrize(("left", "expected"), [
    (0, 0), (1, 0), (ONE, 333), (2 * ONE, 667), (3 * ONE - 1, 1000), (3 * ONE, 1001),
])
def test_use_historical_gross_price_not_elapsed_time_or_face_value(left, expected):
    receipt = replace(INVOICE, captured_cents=1001, allocations=(Q.Allocation(1001),))
    state = replace(STATE, receipt=receipt, paid_included_micros=3 * ONE, paid_remaining_micros=left)
    for day in (1, 15, 31):
        q = quote(state, now=NOW.replace(day=day))
        assert q.applied_cents == expected
        assert q.due_cents == 2000 - expected


def test_free_to_annual_is_billed_for_twelve_months_granted_for_one():
    state = replace(STATE, plan_id="free", receipt=None, paid_remaining_micros=0, paid_included_micros=0)
    target = Q.Offer("essential", 10, 4, 199, 430_000)
    q = quote(state, target)
    assert q.invoice_cents == q.due_cents == 2388
    assert q.new_allowance_micros == 430_000
    with pytest.raises(ValueError):
        quote(replace(state, paid_remaining_micros=ONE, paid_included_micros=ONE), target)


def test_gifted_credits_on_a_paid_tier_do_not_generate_money():
    grant = replace(INVOICE, captured_cents=0, allocations=(Q.Allocation(0),))
    state = replace(STATE, receipt=grant, paid_remaining_micros=0, paid_included_micros=0)
    assert quote(state).due_cents == 2000
    # A discount changes the historical payment, never the number of promotional credits.
    discount = replace(INVOICE, captured_cents=250, allocations=(Q.Allocation(250),))
    assert quote(replace(STATE, receipt=discount)).applied_cents == 125


@pytest.mark.parametrize(("refunded", "credited", "expected"), [
    (125, 75, 300), (500, 0, 0), (750, 100, 0), (0, 500, 0),
])
def test_refunds_and_already_issued_notes_are_not_returned_again(refunded, credited, expected):
    receipt = replace(INVOICE, allocations=(Q.Allocation(1000, refunded, credited),))
    assert quote(replace(STATE, receipt=receipt)).applied_cents == expected


def test_prepaid_annual_upgrade_and_second_upgrade_conserve_value():
    # October and November used. December half available. One future month partly
    # refunded and two others already credited. The new invoice cannot go below zero.
    months = (Q.Allocation(100),) * 3 + (Q.Allocation(100, 40),) + (
        Q.Allocation(100, credited_cents=100),
    ) * 2 + (Q.Allocation(100),) * 6
    annual = Q.Receipt("year", date(2026, 10, 1), 1200, 0, months)
    old = replace(STATE, plan_id="essential", receipt=annual)
    plus = Q.Offer("plus", 15, 1, 450, 4 * ONE)
    q = quote(old, plus)
    assert q.current_credit_cents == 50 and q.future_credit_cents == 660
    assert q.due_cents == 0 and q.applied_cents == 450 and q.carry_cents == 260
    assert q.new_allowance_micros == 4 * ONE
    # A simulated settlement retires the entire annual receipt, not just this month.
    first = Q.Receipt("second", MONTH, q.due_cents, q.applied_cents, (Q.Allocation(q.invoice_cents),))
    new = replace(old, plan_id="plus", receipt=first, ledger_version=44, carry_cents=q.carry_cents,
                  paid_included_micros=q.new_allowance_micros, paid_remaining_micros=2 * ONE)
    second = quote(new)
    assert second.future_credit_cents == 0
    assert second.previous_carry_cents == 260 and second.current_credit_cents == 225
    assert second.due_cents == 1515 and second.carry_cents == 0
    with pytest.raises(ValueError):
        check(q, new, plus)


def test_multiple_upgrades_do_not_create_or_lose_the_first_credit():
    first = quote()
    receipt = Q.Receipt("second", MONTH, first.due_cents, first.applied_cents, (Q.Allocation(2000),))
    moved = replace(STATE, ledger_version=44, plan_id="pro", paid_included_micros=20 * ONE,
                    paid_remaining_micros=20 * ONE, receipt=receipt)
    second = quote(moved, MAX)
    direct = quote(STATE, MAX)
    assert first.due_cents + second.due_cents == direct.due_cents == 9000
    assert second.new_allowance_micros == 120 * ONE
    # If half the second plan was consumed, the additional revenue equals that used value.
    half = quote(replace(moved, paid_remaining_micros=10 * ONE), MAX)
    assert first.due_cents + half.due_cents == direct.due_cents + 1000


def test_calendar_rollover_uses_utc_and_never_credits_past_annual_months():
    instant = datetime(2027, 1, 1, 0, 58, tzinfo=timezone(timedelta(hours=1)))
    receipt = Q.Receipt("year", date(2026, 1, 1), 1200, 0, (Q.Allocation(100),) * 12)
    state = replace(STATE, receipt=receipt, plan_id="essential")
    q = quote(state, now=instant)
    assert q.month == MONTH and q.expires_at == datetime(2027, 1, 1, tzinfo=UTC)
    assert q.current_credit_cents == 50 and q.future_credit_cents == 0
    assert check(q, state, now=instant + timedelta(minutes=1)) == q
    with pytest.raises(ValueError):
        check(q, state, now=q.expires_at)
    with pytest.raises(ValueError):
        quote(state, now=q.expires_at)


@pytest.mark.parametrize("changes", [
    {"incomplete": True}, {"incomplete": 0}, {"in_flight": 1}, {"in_flight": False},
    {"ledger_version": 0}, {"month": date(2026, 11, 1)}, {"receipt": None},
    {"account_id": ""}, {"plan_id": "essential"}, {"plan_id": "anon"}, {"plan_id": "max"},
    {"plan_id": "pro"}, {"paid_remaining_micros": -1}, {"paid_remaining_micros": 11 * ONE},
    {"paid_remaining_micros": 0.1}, {"paid_remaining_micros": 0, "paid_included_micros": 0},
    {"carry_cents": -1}, {"receipt": replace(INVOICE, captured_cents=999)},
    {"receipt": replace(INVOICE, allocations=(Q.Allocation(1000, 800, 201),))},
    {"receipt": replace(INVOICE, first_month=date(2026, 11, 1))},
    {"receipt": replace(INVOICE, first_month=date(2026, 12, 2))},
    {"receipt": replace(INVOICE, invoice_id="")},
])
def test_no_quote_from_missing_or_inconsistent_evidence(changes):
    with pytest.raises(ValueError):
        quote(replace(STATE, **changes))


@pytest.mark.parametrize("changes", [
    {"account_id": "other"}, {"ledger_version": 44}, {"paid_remaining_micros": 5 * ONE + 1},
    {"receipt": replace(INVOICE, invoice_id="different")}, {"incomplete": True}, {"in_flight": 1},
])
def test_state_changes_invalidate_even_the_same_cent_result(changes):
    with pytest.raises(ValueError):
        check(quote(), replace(STATE, **changes))


@pytest.mark.parametrize("changes", [
    {"plan_version": 3}, {"catalogue_version": 16}, {"plan_id": "max"},
    {"monthly_price_cents": 2001}, {"monthly_credits_micros": 20 * ONE + 1},
])
def test_current_catalogue_is_rechecked(changes):
    with pytest.raises(ValueError):
        check(quote(), offer=replace(PRO, **changes))


def test_tampering_expiry_and_missing_signing_material():
    q = quote()
    for change in ({"due_cents": 0}, {"carry_cents": 1}, {"target": MAX}, {"signature": "0" * 64},
                   {"expires_at": q.expires_at + timedelta(minutes=1)}):
        with pytest.raises(ValueError):
            check(replace(q, **change))
    for now in (q.expires_at, NOW - timedelta(seconds=1), NOW.replace(tzinfo=None)):
        with pytest.raises(ValueError):
            check(q, now=now)
    for key in (b"", b"s" * 32):
        with pytest.raises(ValueError):
            check(q, key=key)


def test_real_catalogue_structure_preserves_the_distinction_between_credits_and_cash():
    from birds.web.cloud_pricing import StoredPrice
    from tests.test_cloud_prices import INITIAL

    book = StoredPrice.model_validate({**INITIAL, "published": True})
    assert list(Q._PERIODS.items()) == [(p.id, p.months) for p in book.plans]
    source, target = book.plans[2:4]
    paid = replace(INVOICE, captured_cents=source.price_cents, allocations=(Q.Allocation(source.price_cents),))
    state = replace(STATE, receipt=paid, paid_included_micros=source.credit_cents * 10_000,
                    paid_remaining_micros=source.credit_cents * 5_000)
    offer = Q.Offer(target.id, book.version, 1, target.price_cents, target.credit_cents * 10_000)
    q = quote(state, offer)
    assert q.due_cents == 1749  # 19.99 less half of 5.00, not the numerical balance of 1.08 credits
    assert q.new_allowance_micros == 10_800_000


@pytest.mark.parametrize("changes", [
    {"plan_id": "custom"}, {"catalogue_version": 0}, {"plan_version": False},
    {"monthly_price_cents": 0}, {"monthly_price_cents": 12.34}, {"monthly_credits_micros": -1},
])
def test_unversioned_or_invalid_destination_is_never_quoted(changes):
    with pytest.raises(ValueError):
        quote(offer=replace(PRO, **changes))


def test_unsettled_future_months_of_an_annual_contract_have_zero_value():
    receipt = Q.Receipt("partial-year", MONTH, 100, 0, (Q.Allocation(100),) + (Q.Allocation(0),) * 11)
    q = quote(replace(STATE, plan_id="essential", receipt=receipt))
    assert q.current_credit_cents == 50 and q.future_credit_cents == 0
    mismatched = replace(receipt, allocations=(Q.Allocation(100),) * 12)
    with pytest.raises(ValueError):
        quote(replace(STATE, plan_id="essential", receipt=mismatched))
