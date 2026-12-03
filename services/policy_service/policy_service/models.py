from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.utils import utcnow


class Base(DeclarativeBase):
    pass


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    line: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text, default="")
    base_rate: Mapped[float] = mapped_column(Float)
    coverage_options: Mapped[list] = mapped_column(JSON, default=list)
    deductible_options: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[int] = mapped_column(primary_key=True)
    policy_number: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    customer_id: Mapped[int] = mapped_column(Integer, index=True)
    customer_email: Mapped[str] = mapped_column(String(255))
    product_code: Mapped[str] = mapped_column(String(40))
    line: Mapped[str] = mapped_column(String(20))
    coverage_amount: Mapped[float] = mapped_column(Float)
    deductible: Mapped[float] = mapped_column(Float)
    premium: Mapped[float] = mapped_column(Float)
    term_months: Mapped[int] = mapped_column(Integer, default=12)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="pending_payment", index=True)
    risk_data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
