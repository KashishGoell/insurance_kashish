import secrets
from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def human_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(3).upper()}"


def money(x: float) -> float:
    return round(float(x), 2)
