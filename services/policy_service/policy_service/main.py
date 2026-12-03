import calendar
import os
from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from insurance_common.app import create_app
from insurance_common.db import Database
from insurance_common.security import Principal, ensure_owner_or_staff, get_current_user, require_roles
from insurance_common.utils import human_id, money

from .models import Base, Policy, Product
from .schemas import PolicyIn, PolicyOut, PolicyStats, ProductIn, ProductOut, ProductPatch

db = Database(os.getenv("DATABASE_URL", "sqlite:///./policy.db"))

SEED_PRODUCTS = [
    {"code": "AUTO-STD", "name": "Auto Standard", "line": "auto", "base_rate": 1800,
     "description": "Liability, collision and comprehensive cover for private vehicles.",
     "coverage_options": [25000, 50000, 100000], "deductible_options": [0, 500, 1000]},
    {"code": "HOME-PLUS", "name": "Home Plus", "line": "home", "base_rate": 350,
     "description": "Buildings and contents cover including fire, theft and water damage.",
     "coverage_options": [100000, 250000, 500000], "deductible_options": [500, 1000, 2500]},
    {"code": "HEALTH-SILVER", "name": "Health Silver", "line": "health", "base_rate": 2400,
     "description": "Hospitalisation, outpatient and prescription cover.",
     "coverage_options": [50000, 100000, 200000], "deductible_options": [0, 500, 1000, 2500]},
    {"code": "LIFE-TERM20", "name": "Term Life 20", "line": "life", "base_rate": 220,
     "description": "Level term life cover paying a lump sum to beneficiaries.",
     "coverage_options": [100000, 250000, 500000, 1000000], "deductible_options": [0]},
]

def seed_products(session: Session) -> None:
    for p in SEED_PRODUCTS:
        if not session.scalar(select(Product).where(Product.code == p["code"])):
            session.add(Product(**p))
    session.commit()


@asynccontextmanager
async def lifespan(_app):
    db.create_all(Base)
    with db.SessionLocal() as session:
        seed_products(session)
    yield


app = create_app("policy-service", lifespan=lifespan)


def add_months(d: date, months: int) -> date:
    month_index = d.month - 1 + months
    year, month = d.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _get_product(session: Session, code: str) -> Product:
    product = session.scalar(select(Product).where(Product.code == code))
    if not product:
        raise HTTPException(404, "Product not found")
    return product


def _get_policy(session: Session, policy_id: int, user: Principal) -> Policy:
    policy = session.get(Policy, policy_id)
    if not policy:
        raise HTTPException(404, "Not found")
    ensure_owner_or_staff(user, policy.customer_id)
    return policy


# ---------------------------------------------------------------- products

@app.get("/api/products", response_model=list[ProductOut])
def list_products(include_inactive: bool = False, session: Session = Depends(db.session)):
    # Product catalogue is public data; include_inactive only widens it for admin screens
    stmt = select(Product).order_by(Product.id)
    if not include_inactive:
        stmt = stmt.where(Product.active.is_(True))
    return session.scalars(stmt).all()


@app.get("/api/products/{code}", response_model=ProductOut)
def get_product(code: str, session: Session = Depends(db.session)):
    return _get_product(session, code)


@app.post("/api/products", response_model=ProductOut, status_code=201)
def create_product(body: ProductIn, _: Principal = Depends(require_roles("admin")),
                   session: Session = Depends(db.session)):
    if session.scalar(select(Product).where(Product.code == body.code)):
        raise HTTPException(409, "Product code already exists")
    product = Product(**body.model_dump(), active=True)
    session.add(product)
    session.commit()
    return product


@app.patch("/api/products/{code}", response_model=ProductOut)
def update_product(code: str, body: ProductPatch, _: Principal = Depends(require_roles("admin")),
                   session: Session = Depends(db.session)):
    product = _get_product(session, code)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(product, key, value)
    session.commit()
    return product


# ---------------------------------------------------------------- policies

@app.post("/api/policies", response_model=PolicyOut, status_code=201)
def create_policy(body: PolicyIn, _: Principal = Depends(require_roles("service", "admin")),
                  session: Session = Depends(db.session)):
    product = _get_product(session, body.product_code)
    if not product.active:
        raise HTTPException(409, "Product is not active")
    start = date.today()
    policy = Policy(
        policy_number=human_id("POL"),
        customer_id=body.customer_id,
        customer_email=body.customer_email,
        product_code=product.code,
        line=product.line,
        coverage_amount=money(body.coverage_amount),
        deductible=money(body.deductible),
        premium=money(body.premium),
        term_months=body.term_months,
        start_date=start,
        end_date=add_months(start, body.term_months),
        status="pending_payment",
        risk_data=body.risk_data,
    )
    session.add(policy)
    session.commit()
    return policy


@app.get("/api/policies", response_model=list[PolicyOut])
def list_policies(customer_id: int | None = None, status: str | None = None,
                  user: Principal = Depends(get_current_user), session: Session = Depends(db.session)):
    stmt = select(Policy).order_by(Policy.id.desc())
    if not user.is_staff:
        stmt = stmt.where(Policy.customer_id == user.id)
    elif customer_id is not None:
        stmt = stmt.where(Policy.customer_id == customer_id)
    if status:
        stmt = stmt.where(Policy.status == status)
    return session.scalars(stmt).all()


@app.get("/api/policies/stats", response_model=PolicyStats)
def policy_stats(_: Principal = Depends(require_roles("admin")), session: Session = Depends(db.session)):
    policies = session.scalars(select(Policy)).all()
    by_status: dict[str, int] = {}
    by_line: dict[str, int] = {}
    for p in policies:
        by_status[p.status] = by_status.get(p.status, 0) + 1
        by_line[p.line] = by_line.get(p.line, 0) + 1
    active_premium = money(sum(p.premium for p in policies if p.status == "active"))
    return PolicyStats(total=len(policies), by_status=by_status, by_line=by_line, active_premium=active_premium)


@app.get("/api/policies/{policy_id}", response_model=PolicyOut)
def get_policy(policy_id: int, user: Principal = Depends(get_current_user), session: Session = Depends(db.session)):
    return _get_policy(session, policy_id, user)


@app.post("/api/policies/{policy_id}/activate", response_model=PolicyOut)
def activate_policy(policy_id: int, user: Principal = Depends(require_roles("service", "admin")),
                    session: Session = Depends(db.session)):
    policy = _get_policy(session, policy_id, user)
    if policy.status == "active":
        return policy  # idempotent: payment retries must not fail
    if policy.status != "pending_payment":
        raise HTTPException(409, f"Cannot activate a {policy.status} policy")
    policy.status = "active"
    session.commit()
    return policy


@app.post("/api/policies/{policy_id}/cancel", response_model=PolicyOut)
def cancel_policy(policy_id: int, user: Principal = Depends(require_roles("client", "admin")),
                  session: Session = Depends(db.session)):
    policy = _get_policy(session, policy_id, user)
    if policy.status not in ("pending_payment", "active"):
        raise HTTPException(409, f"Cannot cancel a {policy.status} policy")
    policy.status = "cancelled"
    session.commit()
    return policy
