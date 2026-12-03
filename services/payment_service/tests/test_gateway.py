import pytest

from payment_service.gateway import CardValidationError, charge, luhn_valid

GOOD = "4242 4242 4242 4242"
FUTURE = "12/39"


def test_luhn():
    assert luhn_valid("4242424242424242")
    assert luhn_valid("4000000000000002")
    assert not luhn_valid("4242424242424241")


def test_approves_and_keeps_only_last4():
    r = charge(GOOD, FUTURE, "123", 100.0)
    assert r.approved and r.last4 == "4242" and r.reference.startswith("ch_")
    assert "4242424242424242" not in repr(r)


def test_decline_card():
    r = charge("4000000000000002", FUTURE, "123", 100.0)
    assert not r.approved and r.last4 == "0002" and r.message == "Card declined"


@pytest.mark.parametrize(
    ("number", "expiry", "cvc"),
    [
        ("4242424242424241", FUTURE, "123"),  # bad luhn
        ("42424242", FUTURE, "123"),  # too short
        ("4242x24242424242", FUTURE, "123"),  # non-digit
        (GOOD, "01/20", "123"),  # expired
        (GOOD, "13/39", "123"),  # bad month
        (GOOD, "1239", "123"),  # bad format
        (GOOD, FUTURE, "12"),  # short cvc
        (GOOD, FUTURE, "12a"),  # non-digit cvc
    ],
)
def test_invalid_inputs(number, expiry, cvc):
    with pytest.raises(CardValidationError) as exc:
        charge(number, expiry, cvc, 100.0)
    assert number.replace(" ", "") not in str(exc.value)


def test_four_digit_year_and_amex_cvc():
    assert charge(GOOD, "12/2039", "1234", 10).approved


def test_non_positive_amount():
    with pytest.raises(CardValidationError):
        charge(GOOD, FUTURE, "123", 0)
