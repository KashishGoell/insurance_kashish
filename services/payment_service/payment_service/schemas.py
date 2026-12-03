from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class InvoiceIn(BaseModel):
    policy_id: int
    policy_number: str = Field(min_length=1, max_length=20)
    customer_id: int
    amount: float = Field(gt=0)
    due_days: int = Field(default=14, ge=0, le=365)


class PayIn(BaseModel):
    # Deliberately unconstrained: field validators would echo the raw card data back in a 422 body.
    # All validation happens in gateway.charge with card-free error messages.
    card_number: str
    expiry: str
    cvc: str


class PayoutIn(BaseModel):
    claim_id: int
    claim_number: str = Field(min_length=1, max_length=20)
    customer_id: int
    amount: float = Field(gt=0)


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_number: str
    policy_id: int
    policy_number: str
    customer_id: int
    amount: float
    due_date: date
    status: str
    paid_at: datetime | None
    created_at: datetime


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_number: str
    invoice_id: int
    amount: float
    method: str
    last4: str
    reference: str
    created_at: datetime


class PayResult(InvoiceOut):
    """The paid invoice, plus the payment record and whether the policy was activated."""

    payment: PaymentOut
    policy_activated: bool


class PayoutOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payout_number: str
    claim_id: int
    claim_number: str
    customer_id: int
    amount: float
    status: str
    reference: str
    created_at: datetime


class BillingStats(BaseModel):
    premium_collected: float
    outstanding: float
    payouts_total: float
    invoices_by_status: dict[str, int]
