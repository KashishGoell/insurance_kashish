import os
from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from insurance_common import config
from insurance_common.app import create_app
from insurance_common.db import Database
from insurance_common.http import ServiceClient
from insurance_common.security import Principal, ensure_owner_or_staff, require_roles, service_token
from insurance_common.utils import human_id, money, utcnow

from .fraud import is_flagged, score_claim
from .models import Base, Claim, ClaimEvent
from .schemas import ClaimDetail, ClaimIn, ClaimOut, ClaimStats, DecisionIn

db = Database(os.getenv("DATABASE_URL", "sqlite:///./claims.db"))
policy_client = ServiceClient(config.POLICY_URL)
payment_client = ServiceClient(config.PAYMENT_URL)


@asynccontextmanager
async def lifespan(_app):
    db.create_all(Base)
    yield


app = create_app("claims-service", lifespan=lifespan)


def _as_date(value) -> date:
    return date.fromisoformat(str(value)[:10])


def _record(session: Session, claim: Claim, status: str, actor: str, note: str = "") -> None:
    claim.status = status
    claim.updated_at = utcnow()
    session.add(ClaimEvent(claim=claim, status=status, note=note, actor=actor))


def _get_claim(session: Session, claim_id: int) -> Claim:
    claim = session.scalar(select(Claim).options(selectinload(Claim.events)).where(Claim.id == claim_id))
    if not claim:
        raise HTTPException(404, "Not found")
    return claim


@app.post("/api/claims", response_model=ClaimDetail, status_code=201)
def file_claim(body: ClaimIn, user: Principal = Depends(require_roles("client")),
               session: Session = Depends(db.session)):
    # Forward the user's own token: the policy service enforces ownership too
    policy = policy_client.get(f"/api/policies/{body.policy_id}", token=user.token)
    if int(policy["customer_id"]) != user.id:
        raise HTTPException(404, "Policy not found")
    if policy["status"] != "active":
        raise HTTPException(409, f"Policy is {policy['status']}; only active policies can be claimed against")
    today = utcnow().date()
    start, end = _as_date(policy["start_date"]), _as_date(policy["end_date"])
    if body.incident_date > today:
        raise HTTPException(422, "Incident date cannot be in the future")
    if not (start <= body.incident_date <= end):
        raise HTTPException(422, "Incident date is outside the policy term")
    coverage = float(policy["coverage_amount"])
    if body.amount_claimed > coverage:
        raise HTTPException(422, f"Amount claimed exceeds coverage of {coverage:.2f}")

    prior = session.scalar(select(func.count()).select_from(Claim).where(Claim.policy_id == body.policy_id)) or 0
    score, flags = score_claim(body.amount_claimed, coverage, start, body.incident_date, today, prior,
                               body.description)
    claim = Claim(
        claim_number=human_id("CLM"),
        policy_id=body.policy_id,
        policy_number=policy["policy_number"],
        customer_id=user.id,
        customer_email=user.email,
        incident_date=body.incident_date,
        claim_type=body.claim_type.strip(),
        description=body.description.strip(),
        amount_claimed=money(body.amount_claimed),
        coverage_amount=coverage,
        deductible=float(policy.get("deductible") or 0),
        fraud_score=score,
        fraud_flags=flags,
    )
    session.add(claim)
    _record(session, claim, "submitted", user.email, "Claim filed")
    session.commit()
    return _get_claim(session, claim.id)


@app.get("/api/claims", response_model=list[ClaimOut])
def list_claims(status: str | None = None, user: Principal = Depends(require_roles("client", "admin")),
                session: Session = Depends(db.session)):
    q = select(Claim).order_by(Claim.id.desc())
    if not user.is_admin:
        q = q.where(Claim.customer_id == user.id)
    if status:
        q = q.where(Claim.status == status)
    return session.scalars(q).all()


@app.get("/api/claims/stats", response_model=ClaimStats)
def claim_stats(_: Principal = Depends(require_roles("admin")), session: Session = Depends(db.session)):
    claims = session.scalars(select(Claim)).all()
    by_status: dict[str, int] = {}
    for c in claims:
        by_status[c.status] = by_status.get(c.status, 0) + 1
    return ClaimStats(
        total=len(claims),
        by_status=by_status,
        total_claimed=money(sum(c.amount_claimed for c in claims)),
        total_approved=money(sum(c.approved_amount or 0 for c in claims)),
        flagged=sum(1 for c in claims if is_flagged(c.fraud_score)),
    )


@app.get("/api/claims/{claim_id}", response_model=ClaimDetail)
def get_claim(claim_id: int, user: Principal = Depends(require_roles("client", "admin", "service")),
              session: Session = Depends(db.session)):
    claim = _get_claim(session, claim_id)
    ensure_owner_or_staff(user, claim.customer_id)
    return claim


@app.post("/api/claims/{claim_id}/review", response_model=ClaimDetail)
def start_review(claim_id: int, user: Principal = Depends(require_roles("admin")),
                 session: Session = Depends(db.session)):
    claim = _get_claim(session, claim_id)
    if claim.status != "submitted":
        raise HTTPException(409, f"Claim is {claim.status}; only submitted claims can move to review")
    _record(session, claim, "under_review", user.email, "Review started")
    session.commit()
    return _get_claim(session, claim_id)


@app.post("/api/claims/{claim_id}/decision", response_model=ClaimDetail)
def decide(claim_id: int, body: DecisionIn, user: Principal = Depends(require_roles("admin")),
           session: Session = Depends(db.session)):
    claim = _get_claim(session, claim_id)
    if claim.status not in ("submitted", "under_review"):
        raise HTTPException(409, f"Claim is already {claim.status}")

    if body.decision == "reject":
        claim.decision_notes = body.notes
        claim.decided_by = user.email
        _record(session, claim, "rejected", user.email, body.notes or "Claim rejected")
        session.commit()
        return _get_claim(session, claim_id)

    max_payable = money(min(claim.amount_claimed, claim.coverage_amount - claim.deductible))
    if max_payable <= 0:
        raise HTTPException(422, "Nothing payable after deductible")
    amount = money(body.approved_amount if body.approved_amount is not None else max_payable)
    if amount > max_payable:
        raise HTTPException(422, f"Approved amount exceeds maximum payable of {max_payable:.2f}")

    # Pay out before committing so a payment failure leaves the claim undecided
    payout = payment_client.post(
        "/api/billing/payouts",
        token=service_token("claims-service"),
        json={"claim_id": claim.id, "claim_number": claim.claim_number,
              "customer_id": claim.customer_id, "amount": amount},
    ) or {}
    claim.approved_amount = amount
    claim.decision_notes = body.notes
    claim.decided_by = user.email
    _record(session, claim, "approved", user.email, body.notes or f"Approved {amount:.2f}")
    _record(session, claim, "paid", "claims-service", f"Payout {payout.get('payout_number', '')} issued")
    session.commit()
    return _get_claim(session, claim_id)
