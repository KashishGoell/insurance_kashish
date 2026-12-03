from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.utils import utcnow


class Base(DeclarativeBase):
    pass


class Quote(Base):
    __tablename__ = "quotes"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_number: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    customer_id: Mapped[int] = mapped_column(Integer, index=True)
    customer_email: Mapped[str] = mapped_column(String(255))
    product_code: Mapped[str] = mapped_column(String(40))
    line: Mapped[str] = mapped_column(String(20))
    coverage_amount: Mapped[float] = mapped_column(Float)
    deductible: Mapped[float] = mapped_column(Float)
    term_months: Mapped[int] = mapped_column(Integer, default=12)
    risk_inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    eligible: Mapped[bool] = mapped_column(Boolean, default=True)
    decline_reasons: Mapped[list] = mapped_column(JSON, default=list)
    premium: Mapped[float] = mapped_column(Float, default=0.0)
    breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    policy_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
