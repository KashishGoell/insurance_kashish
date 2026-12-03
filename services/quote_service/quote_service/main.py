import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from insurance_common import config
from insurance_common.app import create_app
from insurance_common.db import Database
from insurance_common.http import ServiceClient
from insurance_common.security import Principal, ensure_owner_or_staff, require_roles, service_token
from insurance_common.utils import human_id, utcnow

from .models import Base, Quote
from .rating import rate
from .schemas import AcceptOut, QuoteIn, QuoteOut

QUOTE_TTL_DAYS = 30

db = Database(os.getenv("DATABASE_URL", "sqlite:///./quote.db"))
# Module-level so tests can monkeypatch them
policy_client = ServiceClient(config.POLICY_URL)
payment_client = ServiceClient(config.PAYMENT_URL)


@asynccontextmanager
async def lifespan(_app):
    db.create_all(Base)
    yield


app = create_app("quote-service", lifespan=lifespan)


def _aware(dt: datetime) -> datetime:
    # SQLite drops tzinfo; everything we store is UTC
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _refresh_expiry(session: Session, quote: Quote) -> Quote:
    if quote.status == "open" and _aware(quote.expires_at) < utcnow():
        quote.status = "expired"
        session.commit()
    return quote


def _get_quote(session: Session, quote_id: int, user: Principal) -> Quote:
    quote = session.get(Quote, quote_id)
    if not quote:
        raise HTTPException(404, "Not found")
    ensure_owner_or_staff(user, quote.customer_id)
    return _refresh_expiry(session, quote)


@app.post("/api/quotes", response_model=QuoteOut, status_code=201)
def create_quote(body: QuoteIn, user: Principal = Depends(require_roles("client")),
                 session: Session = Depends(db.session)):
    product = policy_client.get(f"/api/products/{body.product_code}")
    if not product.get("active", False):
        raise HTTPException(409, "Product is not available")
    if body.coverage_amount not in product["coverage_options"]:
        raise HTTPException(422, f"coverage_amount must be one of {product['coverage_options']}")
    if body.deductible not in product["deductible_options"]:
        raise HTTPException(422, f"deductible must be one of {product['deductible_options']}")
    try:
        result = rate(product["line"], product["base_rate"], body.coverage_amount, body.deductible,
                      body.term_months, body.risk_inputs)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    quote = Quote(
        quote_number=human_id("QTE"),
        customer_id=user.id,
        customer_email=user.email,
        product_code=product["code"],
        line=product["line"],
        coverage_amount=body.coverage_amount,
        deductible=body.deductible,
        term_months=body.term_months,
        risk_inputs=body.risk_inputs,
        eligible=result.eligible,
        decline_reasons=result.decline_reasons,
        premium=result.premium,
        breakdown=result.breakdown,
        status="open" if result.eligible else "declined",
        expires_at=utcnow() + timedelta(days=QUOTE_TTL_DAYS),
    )
    session.add(quote)
    session.commit()
    return quote


@app.get("/api/quotes", response_model=list[QuoteOut])
def list_quotes(user: Principal = Depends(require_roles("client", "admin")), session: Session = Depends(db.session)):
    stmt = select(Quote).order_by(Quote.id.desc())
    if not user.is_staff:
        stmt = stmt.where(Quote.customer_id == user.id)
    return [_refresh_expiry(session, q) for q in session.scalars(stmt).all()]


@app.get("/api/quotes/{quote_id}", response_model=QuoteOut)
def get_quote(quote_id: int, user: Principal = Depends(require_roles("client", "admin")),
              session: Session = Depends(db.session)):
    return _get_quote(session, quote_id, user)


@app.post("/api/quotes/{quote_id}/accept", response_model=AcceptOut)
def accept_quote(quote_id: int, user: Principal = Depends(require_roles("client")),
                 session: Session = Depends(db.session)):
    quote = _get_quote(session, quote_id, user)
    if quote.status != "open":
        raise HTTPException(409, f"Quote is {quote.status} and cannot be accepted")

    token = service_token("quote-service")
    if quote.policy_id is None:
        policy = policy_client.post("/api/policies", token=token, json={
            "customer_id": quote.customer_id,
            "customer_email": quote.customer_email,
            "product_code": quote.product_code,
            "coverage_amount": quote.coverage_amount,
            "deductible": quote.deductible,
            "premium": quote.premium,
            "term_months": quote.term_months,
            "risk_data": quote.risk_inputs,
        })
        # Persist the link before invoicing so a retry after an invoice failure
        # reuses this policy instead of creating a duplicate.
        quote.policy_id = policy["id"]
        session.commit()
    else:
        policy = policy_client.get(f"/api/policies/{quote.policy_id}", token=token)

    invoice = payment_client.post("/api/billing/invoices", token=token, json={
        "policy_id": policy["id"],
        "policy_number": policy["policy_number"],
        "customer_id": quote.customer_id,
        "amount": quote.premium,
    })
    quote.status = "accepted"
    session.commit()
    return AcceptOut(quote=QuoteOut.model_validate(quote), policy=policy, invoice=invoice)
