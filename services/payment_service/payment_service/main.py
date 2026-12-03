import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from insurance_common import config
from insurance_common.app import create_app
from insurance_common.db import Database
from insurance_common.http import ServiceClient
from insurance_common.security import Principal, ensure_owner_or_staff, require_roles, service_token
from insurance_common.utils import human_id, money, utcnow

from . import gateway
from .models import Base, Invoice, Payment, Payout
from .schemas import BillingStats, InvoiceIn, InvoiceOut, PayIn, PaymentOut, PayoutIn, PayoutOut, PayResult

log = logging.getLogger("payment-service")
db = Database(os.getenv("DATABASE_URL", "sqlite:///./payment.db"))
policy_client = ServiceClient(config.POLICY_URL)


@asynccontextmanager
async def lifespan(_app):
    db.create_all(Base)
    yield


app = create_app("payment-service", lifespan=lifespan)


@app.post("/api/billing/invoices", response_model=InvoiceOut, status_code=201)
def create_invoice(body: InvoiceIn, _: Principal = Depends(require_roles("service", "admin")),
                   session: Session = Depends(db.session)):
    invoice = Invoice(
        invoice_number=human_id("INV"),
        policy_id=body.policy_id,
        policy_number=body.policy_number,
        customer_id=body.customer_id,
        amount=money(body.amount),
        due_date=utcnow().date() + timedelta(days=body.due_days),
    )
    session.add(invoice)
    session.commit()
    return invoice


@app.get("/api/billing/invoices", response_model=list[InvoiceOut])
def list_invoices(status: str | None = None, customer_id: int | None = None,
                  user: Principal = Depends(require_roles("client", "admin")),
                  session: Session = Depends(db.session)):
    q = select(Invoice).order_by(Invoice.id.desc())
    if not user.is_admin:
        q = q.where(Invoice.customer_id == user.id)
    elif customer_id is not None:
        q = q.where(Invoice.customer_id == customer_id)
    if status:
        q = q.where(Invoice.status == status)
    return session.scalars(q).all()


@app.get("/api/billing/stats", response_model=BillingStats)
def billing_stats(_: Principal = Depends(require_roles("admin")), session: Session = Depends(db.session)):
    invoices = session.scalars(select(Invoice)).all()
    by_status: dict[str, int] = {}
    for inv in invoices:
        by_status[inv.status] = by_status.get(inv.status, 0) + 1
    payouts = session.scalars(select(Payout)).all()
    return BillingStats(
        premium_collected=money(sum(i.amount for i in invoices if i.status == "paid")),
        outstanding=money(sum(i.amount for i in invoices if i.status == "open")),
        payouts_total=money(sum(p.amount for p in payouts)),
        invoices_by_status=by_status,
    )


@app.post("/api/billing/invoices/{invoice_id}/pay", response_model=PayResult)
def pay_invoice(invoice_id: int, body: PayIn, user: Principal = Depends(require_roles("client")),
                session: Session = Depends(db.session)):
    invoice = session.get(Invoice, invoice_id)
    if not invoice:
        raise HTTPException(404, "Not found")
    ensure_owner_or_staff(user, invoice.customer_id)
    if invoice.status != "open":
        raise HTTPException(409, f"Invoice is {invoice.status}")

    try:
        result = gateway.charge(body.card_number, body.expiry, body.cvc, invoice.amount)
    except gateway.CardValidationError as exc:
        raise HTTPException(422, str(exc)) from None
    if not result.approved:
        log.info("charge declined invoice=%s last4=%s ref=%s", invoice.invoice_number, result.last4, result.reference)
        raise HTTPException(402, result.message)

    invoice.status = "paid"
    invoice.paid_at = utcnow()
    payment = Payment(payment_number=human_id("PAY"), invoice_id=invoice.id, amount=invoice.amount,
                      last4=result.last4, reference=result.reference)
    session.add(payment)
    session.commit()

    # Money has moved, so the payment stands even if activation fails; it is logged for reconciliation.
    activated = True
    try:
        policy_client.post(f"/api/policies/{invoice.policy_id}/activate", token=service_token("payment-service"))
    except HTTPException as exc:
        activated = False
        log.error("policy activation failed policy=%s invoice=%s: %s", invoice.policy_id, invoice.invoice_number,
                  exc.detail)
    return PayResult(**InvoiceOut.model_validate(invoice).model_dump(), payment=PaymentOut.model_validate(payment),
                     policy_activated=activated)


@app.post("/api/billing/payouts", response_model=PayoutOut, status_code=201)
def create_payout(body: PayoutIn, _: Principal = Depends(require_roles("service", "admin")),
                  session: Session = Depends(db.session)):
    if session.scalar(select(Payout).where(Payout.claim_id == body.claim_id)):
        raise HTTPException(409, "Payout already exists for this claim")
    payout = Payout(payout_number=human_id("PO"), claim_id=body.claim_id, claim_number=body.claim_number,
                    customer_id=body.customer_id, amount=money(body.amount), reference=f"tr_{secrets.token_hex(8)}")
    session.add(payout)
    session.commit()
    return payout


@app.get("/api/billing/payouts", response_model=list[PayoutOut])
def list_payouts(user: Principal = Depends(require_roles("client", "admin")),
                 session: Session = Depends(db.session)):
    q = select(Payout).order_by(Payout.id.desc())
    if not user.is_admin:
        q = q.where(Payout.customer_id == user.id)
    return session.scalars(q).all()
