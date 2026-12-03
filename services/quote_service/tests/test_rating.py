import pytest

from quote_service.rating import deductible_factor, rate

YEAR = 2026


@pytest.mark.parametrize(("deductible", "factor"), [
    (0, 1.10), (250, 1.00), (500, 1.00), (750, 0.92), (1000, 0.92), (2500, 0.85), (5000, 0.80),
])
def test_deductible_tiers(deductible, factor):
    assert deductible_factor(deductible) == factor


def test_auto_baseline():
    r = rate("auto", 1800, 50000, 500, 12, {"driver_age": 35, "vehicle_year": 2022, "accidents_last_5y": 0},
             current_year=YEAR)
    assert r.eligible and r.premium == 900.0
    assert r.breakdown["risk_factor"] == 1.0


def test_auto_surcharges():
    r = rate("auto", 1800, 100000, 0, 12, {"driver_age": 22, "vehicle_year": 2010, "accidents_last_5y": 2},
             current_year=YEAR)
    # 1800 * 1 * (1.6*1.15*1.5) * 1.10
    assert r.premium == round(1800 * 1.6 * 1.15 * 1.5 * 1.10, 2)
    r = rate("auto", 1800, 100000, 500, 12, {"driver_age": 75}, current_year=YEAR)
    assert r.breakdown["driver_age_factor"] == 1.3


@pytest.mark.parametrize("inputs", [{"driver_age": 17}, {"accidents_last_5y": 4}])
def test_auto_declines(inputs):
    r = rate("auto", 1800, 50000, 500, 12, inputs, current_year=YEAR)
    assert not r.eligible and r.premium == 0 and r.decline_reasons


def test_home():
    r = rate("home", 350, 250000, 1000, 12, {"property_age": 50, "location_risk": "high", "has_alarm": True})
    assert r.premium == round(350 * 2.5 * 1.25 * 1.6 * 0.9 * 0.92, 2)
    r = rate("home", 350, 100000, 500, 12, {"location_risk": "medium"})
    assert r.premium == round(350 * 1.2, 2)


@pytest.mark.parametrize(("age", "age_f"), [(25, 0.8), (40, 1.0), (50, 1.4), (70, 2.0)])
def test_health_age_bands(age, age_f):
    r = rate("health", 2400, 100000, 500, 12, {"age": age})
    assert r.breakdown["age_factor"] == age_f
    assert r.premium == round(2400 * age_f, 2)


def test_health_smoker_conditions_and_decline():
    r = rate("health", 2400, 100000, 500, 12, {"age": 40, "smoker": True, "pre_existing_conditions": 2})
    assert r.premium == round(2400 * 1.5 * 1.3, 2)
    assert not rate("health", 2400, 100000, 500, 12, {"age": 81}).eligible


def test_life():
    r = rate("life", 220, 500000, 0, 12, {"age": 40, "smoker": True})
    assert r.premium == round(220 * 5 * 1.6 * 2.0 * 1.10, 2)
    assert rate("life", 220, 100000, 0, 12, {"age": 25}).breakdown["age_factor"] == 1.0
    assert not rate("life", 220, 100000, 0, 12, {"age": 76}).eligible
    assert not rate("life", 220, 100000, 0, 12, {"age": 17}).eligible


def test_term_scaling():
    annual = rate("home", 350, 100000, 500, 12, {}).premium
    assert rate("home", 350, 100000, 500, 6, {}).premium == round(annual / 2, 2)
    assert rate("home", 350, 100000, 500, 24, {}).premium == round(annual * 2, 2)


def test_defaults_when_inputs_missing():
    assert rate("auto", 1800, 50000, 500, 12, None, current_year=YEAR).eligible
    assert rate("life", 220, 100000, 0, 12, {}).premium == round(220 * (1 + 5 * 0.06) * 1.10, 2)


@pytest.mark.parametrize(("line", "inputs"), [
    ("auto", {"driver_age": "old"}),
    ("auto", {"driver_age": True}),
    ("home", {"location_risk": "extreme"}),
    ("health", {"smoker": "maybe"}),
    ("life", {"age": 500}),
])
def test_invalid_inputs(line, inputs):
    with pytest.raises(ValueError):
        rate(line, 100, 100000, 0, 12, inputs)


def test_invalid_line_and_amounts():
    with pytest.raises(ValueError):
        rate("pet", 100, 100000, 0, 12, {})
    with pytest.raises(ValueError):
        rate("home", 100, 0, 0, 12, {})
