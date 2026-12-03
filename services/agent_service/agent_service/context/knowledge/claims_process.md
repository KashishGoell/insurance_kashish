Filing a claim requires: the policy id, incident date (YYYY-MM-DD), claim type (e.g. collision, theft, water_damage, fire, hospitalisation, death), a description of what happened, and the amount claimed.

Eligibility checks done by the claims service:
- the policy belongs to the customer and is "active";
- the incident date falls within the policy term;
- the amount claimed does not exceed the coverage amount.

Lifecycle: submitted → under_review → approved → paid, or submitted/under_review → rejected.
An approved claim is paid out automatically; the approved amount can be at most min(amount claimed, coverage − deductible).

Fraud screening (score 0–100, flagged at 50 or more) adds points when:
- the amount is over 80% of coverage (+30);
- the incident happened within 30 days of the policy start (+25);
- the policy already has 2 or more claims (+20);
- the claim was filed more than 180 days after the incident (+15);
- the description is shorter than 30 characters (+10).
A flag is a signal for closer review, not proof of fraud; never describe a customer as fraudulent.
