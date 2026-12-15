"""Both margin calculations use net revenue, and different rounding units."""

import pytest

from birds.web.credit_pricing import DEFAULT_MARGIN_BPS, suggested_allowance, suggested_debit


def test_two_stages_and_one_vat_conversion():
    assert DEFAULT_MARGIN_BPS == 4_000
    credits = suggested_allowance(1_200)  # 12 TTC, 10 HT
    debit = suggested_debit(360_000)
    assert credits == 600
    assert debit == 600_000
    assert credits * 10_000 // debit == 10
    assert 10 * 360_000 == 3_600_000  # 64% combined margin on €10 before VAT


@pytest.mark.parametrize("target", [0, 100, 3999, 4000, 6000, 9999])
def test_suggested_rates_round_conservatively_per_unit(target):
    for cost in [1, 20000, 30000, 37000, 360000, 10**11]:
        rate = suggested_debit(cost, target)
        assert (rate - 1) * (10000 - target) < cost * 10000 <= rate * (10000 - target)
    for price in [1, 100, 450, 1790, 1999, 9500, 10**7]:
        credits = suggested_allowance(price, target)
        assert credits * 12000 <= price * (10000 - target) < (credits + 1) * 12000


@pytest.mark.parametrize("calculate", [suggested_allowance, suggested_debit])
def test_no_free_plan_or_invalid_value_silently_recalculated(calculate):
    for invalid in [True, 1.0, -1, 0, None]:
        with pytest.raises(ValueError):
            calculate(invalid)
    for invalid in [False, 1.0, -1, 10000, None]:
        with pytest.raises(ValueError):
            calculate(1, invalid)
