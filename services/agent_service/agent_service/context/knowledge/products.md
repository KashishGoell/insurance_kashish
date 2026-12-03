InsureCo sells four product lines. Live prices always come from the quote tool; the figures below explain how pricing works.

| Code | Line | What it covers | Base rate (annual, per 100k coverage) |
|---|---|---|---|
| AUTO-STD | auto | Collision, liability and theft for one private vehicle | 1800 |
| HOME-PLUS | home | Building and contents against fire, storm, theft, water damage | 350 |
| HEALTH-SILVER | health | Hospitalisation, specialist and outpatient care | 2400 |
| LIFE-TERM20 | life | Lump sum paid to beneficiaries on death during the term | 220 |

Premium = base rate × (coverage / 100,000) × risk factor × deductible factor × (term months / 12).

Risk inputs the quote tool needs, by line:
- auto: driver_age, vehicle_year, accidents_last_5y. Drivers under 25 or over 70 pay more; vehicles older than 10 years pay more; each accident adds 25%. Declined with 4+ accidents or driver under 18.
- home: property_age, location_risk (low | medium | high), has_alarm. Properties older than 40 years and medium/high-risk locations pay more; an alarm gives a 10% discount.
- health: age, smoker, pre_existing_conditions (count). Price rises with age band; smokers pay 50% more; each condition adds 15%. Declined over age 80.
- life: age, smoker. Price rises 6% per year over 30; smokers pay double. Declined over 75 or under 18.

Deductible factor: 0 → 1.10, up to 500 → 1.00, up to 1,000 → 0.92, up to 2,500 → 0.85, higher → 0.80. A higher deductible lowers the premium but the customer pays more of each claim.

Quotes are valid for 30 days. Accepting a quote creates a policy in "pending_payment" and a first invoice; the policy becomes "active" once that invoice is paid.
