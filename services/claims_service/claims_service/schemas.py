from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ClaimIn(BaseModel):
    policy_id: int
    incident_date: date
    claim_type: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=1, max_length=4000)
    amount_claimed: float = Field(gt=0)


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    approved_amount: float | None = Field(default=None, gt=0)
    notes: str = Field(default="", max_length=4000)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: str
    note: str
    actor: str
    created_at: datetime


class ClaimOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    claim_number: str
    policy_id: int
    policy_number: str
    customer_id: int
    customer_email: str
    incident_date: date
    claim_type: str
    description: str
    amount_claimed: float
    approved_amount: float | None
    status: str
    fraud_score: int
    fraud_flags: list[str]
    decision_notes: str | None
    decided_by: str | None
    created_at: datetime
    updated_at: datetime


class ClaimDetail(ClaimOut):
    events: list[EventOut] = []


class ClaimStats(BaseModel):
    total: int
    by_status: dict[str, int]
    total_claimed: float
    total_approved: float
    flagged: int
