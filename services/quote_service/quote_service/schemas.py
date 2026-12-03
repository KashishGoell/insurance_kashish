from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class QuoteIn(BaseModel):
    product_code: str
    coverage_amount: float = Field(gt=0)
    deductible: float = Field(ge=0)
    term_months: int = Field(default=12, ge=1, le=360)
    risk_inputs: dict = Field(default_factory=dict)


class QuoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    quote_number: str
    customer_id: int
    customer_email: str
    product_code: str
    line: str
    coverage_amount: float
    deductible: float
    term_months: int
    risk_inputs: dict
    eligible: bool
    decline_reasons: list[str]
    premium: float
    breakdown: dict
    status: str
    expires_at: datetime
    policy_id: int | None
    created_at: datetime


class AcceptOut(BaseModel):
    quote: QuoteOut
    policy: dict
    invoice: dict
