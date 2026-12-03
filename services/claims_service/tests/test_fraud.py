from datetime import date

from claims_service.fraud import is_flagged, score_claim

START = date(2026, 1, 1)
GOOD_DESC = "Rear-ended at a traffic light, bumper and tail lights damaged."


def score(**kw):
    args = {"amount_claimed": 1000, "coverage_amount": 20000, "policy_start": START,
            "incident_date": date(2026, 5, 1), "filed_date": date(2026, 5, 3), "prior_claims": 0,
            "description": GOOD_DESC}
    args.update(kw)
    return score_claim(**args)


def test_clean_claim_scores_zero():
    assert score() == (0, [])


def test_high_amount_rule():
    s, flags = score(amount_claimed=16001)
    assert s == 30 and "80%" in flags[0]
    assert score(amount_claimed=16000)[0] == 0


def test_early_incident_rule():
    assert score(incident_date=date(2026, 1, 31))[0] == 25
    assert score(incident_date=date(2026, 2, 1))[0] == 0


def test_prior_claims_rule():
    assert score(prior_claims=1)[0] == 0
    assert score(prior_claims=2)[0] == 20


def test_late_filing_rule():
    assert score(filed_date=date(2026, 10, 29))[0] == 15  # 181 days
    assert score(filed_date=date(2026, 10, 28))[0] == 0  # 180 days


def test_short_description_rule():
    assert score(description="car broke")[0] == 10


def test_all_rules_stack_and_flag():
    s, flags = score(amount_claimed=19000, incident_date=date(2026, 1, 5), filed_date=date(2026, 8, 1),
                     prior_claims=3, description="x")
    assert s == 100 and len(flags) == 5
    assert is_flagged(s) and not is_flagged(49) and is_flagged(50)
