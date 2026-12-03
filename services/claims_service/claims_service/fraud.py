"""Rule-based fraud scoring (pure). Score 0-100; a claim is flagged at >= FLAG_THRESHOLD."""
from datetime import date

FLAG_THRESHOLD = 50


def score_claim(
    amount_claimed: float,
    coverage_amount: float,
    policy_start: date,
    incident_date: date,
    filed_date: date,
    prior_claims: int,
    description: str,
) -> tuple[int, list[str]]:
    score = 0
    flags: list[str] = []
    if coverage_amount > 0 and amount_claimed > 0.8 * coverage_amount:
        score += 30
        flags.append("Claimed amount exceeds 80% of coverage")
    if 0 <= (incident_date - policy_start).days <= 30:
        score += 25
        flags.append("Incident within 30 days of policy start")
    if prior_claims >= 2:
        score += 20
        flags.append(f"{prior_claims} prior claims on this policy")
    if (filed_date - incident_date).days > 180:
        score += 15
        flags.append("Filed more than 180 days after incident")
    if len((description or "").strip()) < 30:
        score += 10
        flags.append("Description is very short")
    return min(score, 100), flags


def is_flagged(score: int) -> bool:
    return score >= FLAG_THRESHOLD
