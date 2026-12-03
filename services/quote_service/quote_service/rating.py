"""Pure rating engine: premium = base_rate x (coverage/100k) x risk x deductible x (term/12).

No I/O here so it can be unit-tested exhaustively and reused by the agent's explanations.
See docs/02-architecture.md "Rating engine" for the authoritative factor table.
"""
from dataclasses import dataclass, field
from datetime import date

LINES = ("auto", "home", "health", "life")
LOCATION_FACTORS = {"low": 1.0, "medium": 1.2, "high": 1.6}


@dataclass
class RatingResult:
    eligible: bool
    premium: float
    decline_reasons: list[str] = field(default_factory=list)
    breakdown: dict = field(default_factory=dict)


def _int(inputs: dict, key: str, default: int, lo: int, hi: int) -> int:
    value = inputs.get(key, default)
    if isinstance(value, bool):
        raise ValueError(f"{key} must be an integer")  # noqa: TRY004 - callers map ValueError to 422
    try:
        value = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key} must be an integer") from exc
    if not lo <= value <= hi:
        raise ValueError(f"{key} must be between {lo} and {hi}")
    return value


def _bool(inputs: dict, key: str, default: bool = False) -> bool:
    value = inputs.get(key, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ("true", "false", "yes", "no"):
        return value.lower() in ("true", "yes")
    raise ValueError(f"{key} must be a boolean")


def deductible_factor(deductible: float) -> float:
    if deductible <= 0:
        return 1.10
    if deductible <= 500:
        return 1.00
    if deductible <= 1000:
        return 0.92
    if deductible <= 2500:
        return 0.85
    return 0.80


def _auto(inputs: dict, current_year: int) -> tuple[float, dict, list[str]]:
    age = _int(inputs, "driver_age", 35, 0, 120)
    vehicle_year = _int(inputs, "vehicle_year", current_year, 1950, current_year + 1)
    accidents = _int(inputs, "accidents_last_5y", 0, 0, 50)
    declines = []
    if age < 18:
        declines.append("Driver must be at least 18")
    if accidents >= 4:
        declines.append("4 or more accidents in the last 5 years")
    age_f = 1.6 if age < 25 else 1.3 if age > 70 else 1.0
    vehicle_f = 1.15 if current_year - vehicle_year > 10 else 1.0
    accident_f = 1 + 0.25 * accidents
    factors = {"driver_age_factor": age_f, "vehicle_age_factor": vehicle_f, "accident_factor": accident_f}
    return age_f * vehicle_f * accident_f, factors, declines


def _home(inputs: dict) -> tuple[float, dict, list[str]]:
    property_age = _int(inputs, "property_age", 10, 0, 500)
    location = str(inputs.get("location_risk", "low")).lower()
    if location not in LOCATION_FACTORS:
        raise ValueError("location_risk must be one of low, medium, high")
    alarm = _bool(inputs, "has_alarm")
    age_f = 1.25 if property_age > 40 else 1.0
    loc_f = LOCATION_FACTORS[location]
    alarm_f = 0.9 if alarm else 1.0
    factors = {"property_age_factor": age_f, "location_factor": loc_f, "alarm_factor": alarm_f}
    return age_f * loc_f * alarm_f, factors, []


def _health(inputs: dict) -> tuple[float, dict, list[str]]:
    age = _int(inputs, "age", 35, 0, 120)
    smoker = _bool(inputs, "smoker")
    conditions = _int(inputs, "pre_existing_conditions", 0, 0, 20)
    declines = ["Applicant older than 80"] if age > 80 else []
    age_f = 0.8 if age < 30 else 1.0 if age < 45 else 1.4 if age < 60 else 2.0
    smoker_f = 1.5 if smoker else 1.0
    cond_f = 1 + 0.15 * conditions
    factors = {"age_factor": age_f, "smoker_factor": smoker_f, "conditions_factor": cond_f}
    return age_f * smoker_f * cond_f, factors, declines


def _life(inputs: dict) -> tuple[float, dict, list[str]]:
    age = _int(inputs, "age", 35, 0, 120)
    smoker = _bool(inputs, "smoker")
    declines = []
    if age < 18:
        declines.append("Applicant must be at least 18")
    if age > 75:
        declines.append("Applicant older than 75")
    age_f = 1 + max(0, age - 30) * 0.06
    smoker_f = 2.0 if smoker else 1.0
    return age_f * smoker_f, {"age_factor": round(age_f, 4), "smoker_factor": smoker_f}, declines


def rate(line: str, base_rate: float, coverage_amount: float, deductible: float, term_months: int,
         risk_inputs: dict | None, current_year: int | None = None) -> RatingResult:
    """Price a quote. Raises ValueError for malformed inputs (caller maps to 422)."""
    if line not in LINES:
        raise ValueError(f"Unknown line {line}")
    if coverage_amount <= 0 or deductible < 0 or term_months < 1:
        raise ValueError("coverage_amount must be > 0, deductible >= 0, term_months >= 1")
    inputs = risk_inputs or {}
    current_year = current_year or date.today().year

    if line == "auto":
        risk_f, factors, declines = _auto(inputs, current_year)
    elif line == "home":
        risk_f, factors, declines = _home(inputs)
    elif line == "health":
        risk_f, factors, declines = _health(inputs)
    else:
        risk_f, factors, declines = _life(inputs)

    ded_f = deductible_factor(deductible)
    coverage_units = coverage_amount / 100_000
    term_f = term_months / 12
    breakdown = {
        "base_rate": base_rate,
        "coverage_units": round(coverage_units, 4),
        **factors,
        "risk_factor": round(risk_f, 4),
        "deductible_factor": ded_f,
        "term_factor": round(term_f, 4),
    }
    if declines:
        return RatingResult(eligible=False, premium=0.0, decline_reasons=declines, breakdown=breakdown)
    premium = round(base_rate * coverage_units * risk_f * ded_f * term_f, 2)
    return RatingResult(eligible=True, premium=premium, breakdown=breakdown)
