from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Line = Literal["auto", "home", "health", "life"]


class ProductIn(BaseModel):
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Z0-9-]+$")
    name: str = Field(min_length=1, max_length=120)
    line: Line
    description: str = ""
    base_rate: float = Field(gt=0)
    coverage_options: list[float] = Field(min_length=1)
    deductible_options: list[float] = Field(min_length=1)


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    base_rate: float | None = Field(default=None, gt=0)
    coverage_options: list[float] | None = Field(default=None, min_length=1)
    deductible_options: list[float] | None = Field(default=None, min_length=1)
    active: bool | None = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    line: str
    description: str
    base_rate: float
    coverage_options: list[float]
    deductible_options: list[float]
    active: bool


class PolicyIn(BaseModel):
    customer_id: int
    customer_email: str
    product_code: str
    coverage_amount: float = Field(gt=0)
    deductible: float = Field(ge=0)
    premium: float = Field(ge=0)
    term_months: int = Field(default=12, ge=1, le=360)
    risk_data: dict = Field(default_factory=dict)


class PolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    policy_number: str
    customer_id: int
    customer_email: str
    product_code: str
    line: str
    coverage_amount: float
    deductible: float
    premium: float
    term_months: int
    start_date: date
    end_date: date
    status: str
    risk_data: dict
    created_at: datetime


class PolicyStats(BaseModel):
    total: int
    by_status: dict[str, int]
    by_line: dict[str, int]
    active_premium: float
