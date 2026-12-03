"""Mock card processor. Swap for a real PSP (Stripe/Adyen) in production.

Never log or persist the full card number or CVC: only `last4` leaves this module.
"""
import secrets
from dataclasses import dataclass

from insurance_common.utils import utcnow

DECLINE_SUFFIX = "0002"


class CardValidationError(ValueError):
    """Malformed card input (maps to HTTP 422). Messages never include card data."""


@dataclass(frozen=True)
class ChargeResult:
    approved: bool
    reference: str
    last4: str
    message: str


def luhn_valid(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _check_expiry(expiry: str) -> None:
    parts = expiry.strip().split("/")
    if len(parts) != 2 or not all(p.isdigit() for p in parts) or len(parts[0]) != 2 or len(parts[1]) not in (2, 4):
        raise CardValidationError("Expiry must be MM/YY")
    month, year = int(parts[0]), int(parts[1])
    if not 1 <= month <= 12:
        raise CardValidationError("Expiry month must be 01-12")
    if year < 100:
        year += 2000
    now = utcnow()
    # A card is valid through the last day of its expiry month
    if (year, month) < (now.year, now.month):
        raise CardValidationError("Card has expired")


def charge(card_number: str, expiry: str, cvc: str, amount: float) -> ChargeResult:
    number = "".join((card_number or "").split()).replace("-", "")
    if not number.isdigit() or not 13 <= len(number) <= 19:
        raise CardValidationError("Card number must be 13-19 digits")
    if not luhn_valid(number):
        raise CardValidationError("Card number is invalid")
    _check_expiry(expiry or "")
    cvc = (cvc or "").strip()
    if not cvc.isdigit() or len(cvc) not in (3, 4):
        raise CardValidationError("CVC must be 3 or 4 digits")
    if amount <= 0:
        raise CardValidationError("Amount must be positive")

    last4 = number[-4:]
    reference = f"ch_{secrets.token_hex(8)}"
    if number.endswith(DECLINE_SUFFIX):
        return ChargeResult(False, reference, last4, "Card declined")
    return ChargeResult(True, reference, last4, "Approved")
