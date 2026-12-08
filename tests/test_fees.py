"""The published fee examples, plus the rounding case the old function got wrong."""

from decimal import Decimal

import pytest

from app.fees import CENTS_MESSAGE, calculate_fee, parse_amount


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("10.00", "2.00"),
        ("50.00", "2.00"),
        ("66.67", "2.00"),
        ("100.00", "3.00"),
        ("1000.00", "30.00"),
    ],
)
def test_published_examples(amount: str, expected: str) -> None:
    # 30% of 50 would be 15. The minimum never applied, and round() dropped the cents.
    assert calculate_fee(Decimal(amount)) == Decimal(expected)


def test_fee_keeps_cents() -> None:
    assert calculate_fee(Decimal("75.00")) == Decimal("2.25")
    assert calculate_fee(100) == Decimal("3.00")


def test_half_up_matches_postgresql_round() -> None:
    # 67.50 * 3% is 2.025. Half-up (and PostgreSQL ROUND) is 2.03.
    # Python's round() uses half-even and would return 2.02.
    assert calculate_fee("67.50") == Decimal("2.03")


def test_result_is_a_decimal_not_an_int() -> None:
    fee = calculate_fee(Decimal("100"))
    assert type(fee) is Decimal
    assert fee == Decimal("3.00")


def test_rejects_float_and_extra_cents() -> None:
    with pytest.raises(TypeError):
        calculate_fee(10.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        calculate_fee(Decimal("10.001"))


def test_rejects_a_negative_amount() -> None:
    with pytest.raises(ValueError):
        calculate_fee(Decimal("-1.00"))


def test_parse_amount_accepts_cents_and_rejects_a_third_decimal_place() -> None:
    assert parse_amount("66.67") == Decimal("66.67")
    assert parse_amount(Decimal("10.5")) == Decimal("10.50")
    assert parse_amount(10) == Decimal("10.00")
    with pytest.raises(ValueError, match=CENTS_MESSAGE):
        parse_amount("10.001")
    with pytest.raises(ValueError, match=CENTS_MESSAGE):
        parse_amount(10.5)
    with pytest.raises(ValueError, match=CENTS_MESSAGE):
        parse_amount(True)
