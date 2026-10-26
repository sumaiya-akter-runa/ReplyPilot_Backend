import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import (
    BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, PlainSerializer, field_validator,
)

LeadStatus = Literal["new", "interested", "follow_up", "ordered", "lost"]
OrderStatus = Literal["pending", "confirmed", "shipped", "delivered", "cancelled"]
Language = Literal["bangla", "banglish", "english"]
Tone = Literal["friendly", "professional", "fun", "premium"]


def _to_naive_utc(v):
    if isinstance(v, str):
        v = datetime.fromisoformat(v.replace("Z", "+00:00"))
    if isinstance(v, datetime) and v.tzinfo is not None:
        v = v.astimezone(timezone.utc).replace(tzinfo=None)
    return v


def _ser_dt(d: datetime) -> str:
    return d.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


UTCDateTime = Annotated[
    datetime, BeforeValidator(_to_naive_utc), PlainSerializer(_ser_dt, return_type=str, when_used="json")
]
Money = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]
Phone = Annotated[str, Field(pattern=r"^\+?[0-9 \-]{7,18}$")]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- auth ----------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    first_name: str = Field(default="", max_length=100)
    business_name: str = Field(default="", max_length=150)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class RefreshIn(BaseModel):
    refresh: str


class TokenOut(BaseModel):
    access: str
    refresh: str
    token_type: str = "bearer"


# ---------- business ----------
class BusinessOut(ORM):
    id: int
    name: str
    phone: str
    address: str
    delivery_policy: str
    return_policy: str
    payment_methods: str
    tone: str
    default_language: str
    default_delivery_charge: Money


class BusinessUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    phone: Optional[str] = Field(default=None, max_length=30)
    address: Optional[str] = Field(default=None, max_length=300)
    delivery_policy: Optional[str] = Field(default=None, max_length=2000)
    return_policy: Optional[str] = Field(default=None, max_length=2000)
    payment_methods: Optional[str] = Field(default=None, max_length=300)
    tone: Optional[Tone] = None
    default_language: Optional[Language] = None
    default_delivery_charge: Optional[Decimal] = Field(default=None, ge=0, max_digits=10, decimal_places=2)


class UserOut(ORM):
    id: int
    email: str
    first_name: str
    plan: str


class MeOut(UserOut):
    business: BusinessOut


# ---------- products ----------
class VariantIn(BaseModel):
    label: str = Field(default="Default", min_length=1, max_length=80)
    stock_qty: int = Field(default=0, ge=0)
    low_stock_threshold: int = Field(default=3, ge=0)


class VariantUpdate(BaseModel):
    label: Optional[str] = Field(default=None, min_length=1, max_length=80)
    stock_qty: Optional[int] = Field(default=None, ge=0)
    low_stock_threshold: Optional[int] = Field(default=None, ge=0)


class VariantOut(ORM):
    id: int
    product_id: int
    label: str
    stock_qty: int
    low_stock_threshold: int
    is_low_stock: bool = False

    @classmethod
    def from_orm_variant(cls, v):
        o = cls.model_validate(v)
        o.is_low_stock = v.stock_qty <= v.low_stock_threshold
        return o


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(default="", max_length=2000)
    price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    variants: list[VariantIn] = Field(default_factory=lambda: [VariantIn()])


class ProductUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    description: Optional[str] = Field(default=None, max_length=2000)
    price: Optional[Decimal] = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    is_active: Optional[bool] = None


class ProductOut(BaseModel):
    id: int
    name: str
    description: str
    price: Money
    is_active: bool
    total_stock: int
    has_low_stock: bool
    variants: list[VariantOut]


class LowStockOut(BaseModel):
    variant_id: int
    product_id: int
    product_name: str
    label: str
    stock_qty: int
    low_stock_threshold: int


# ---------- faq ----------
class FaqIn(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    answer: str = Field(min_length=1, max_length=2000)


class FaqUpdate(BaseModel):
    question: Optional[str] = Field(default=None, min_length=1, max_length=300)
    answer: Optional[str] = Field(default=None, min_length=1, max_length=2000)


class FaqOut(ORM):
    id: int
    question: str
    answer: str


# ---------- leads ----------
class LeadCreate(BaseModel):
    customer_name: str = Field(default="", max_length=150)
    phone: str = Field(default="", max_length=30)
    source: str = Field(default="messenger", max_length=30)
    notes: str = Field(default="", max_length=2000)
    status: LeadStatus = "new"
    next_followup_at: Optional[UTCDateTime] = None


class LeadUpdate(BaseModel):
    customer_name: Optional[str] = Field(default=None, max_length=150)
    phone: Optional[str] = Field(default=None, max_length=30)
    source: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = Field(default=None, max_length=2000)
    status: Optional[LeadStatus] = None
    next_followup_at: Optional[UTCDateTime] = None  # send null to clear


class LeadOut(ORM):
    id: int
    customer_name: str
    phone: str
    source: str
    status: str
    notes: str
    next_followup_at: Optional[UTCDateTime]
    created_at: UTCDateTime
    updated_at: UTCDateTime


class MessageIn(BaseModel):
    direction: Literal["customer", "seller"]
    text: str = Field(min_length=1, max_length=4000)


class MessageOut(ORM):
    id: int
    lead_id: int
    direction: str
    text: str
    created_at: UTCDateTime


class LeadDetail(LeadOut):
    messages: list[MessageOut]


# ---------- orders ----------
class OrderItemIn(BaseModel):
    variant_id: int
    quantity: int = Field(gt=0, le=1000)


class OrderCreate(BaseModel):
    lead_id: Optional[int] = None
    customer_name: str = Field(min_length=1, max_length=150)
    phone: Phone
    address: str = Field(min_length=3, max_length=400)
    delivery_charge: Optional[Decimal] = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    note: str = Field(default="", max_length=1000)
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)


class SummaryOut(BaseModel):
    text: str  # plain text the seller copies and sends to the customer


class OrderStatusIn(BaseModel):
    status: OrderStatus


class OrderItemOut(ORM):
    id: int
    variant_id: Optional[int]
    product_name: str
    variant_label: str
    quantity: int
    unit_price: Money
    line_total: Money = Decimal(0)


class OrderOut(ORM):
    id: int
    lead_id: Optional[int]
    customer_name: str
    phone: str
    address: str
    delivery_charge: Money
    subtotal: Money
    total: Money
    status: str
    note: str
    created_at: UTCDateTime
    items: list[OrderItemOut]


# ---------- AI ----------
class ReplyIn(BaseModel):
    message: str = Field(min_length=1, max_length=3000)
    lead_id: Optional[int] = None
    save_message: bool = True  # store the customer's message in the lead history
    language: Optional[Language] = None
    tone: Optional[Tone] = None
    instruction: str = Field(default="", max_length=300)  # e.g. "make it shorter"


class FollowupIn(BaseModel):
    lead_id: int
    language: Optional[Language] = None
    tone: Optional[Tone] = None


class ExtractIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    lead_id: Optional[int] = None


class UsageInfo(BaseModel):
    plan: str
    used: int
    limit: int
    remaining: int


class ReplyOut(BaseModel):
    draft_id: int
    reply: str
    intent: str
    needs_seller_check: bool
    missing_info: list[str]
    warnings: list[str]
    usage: UsageInfo


class ExtractItemOut(BaseModel):
    matched: bool
    product_id: Optional[int] = None
    variant_id: Optional[int] = None
    product_name: str
    variant_label: str = ""
    quantity: int = 1
    unit_price: Optional[Money] = None
    in_stock: Optional[bool] = None


class ExtractOut(BaseModel):
    customer_name: str = ""
    phone: str = ""
    address: str = ""
    items: list[ExtractItemOut]
    missing_fields: list[str]
    note: str = "Suggestion only. Review and edit before creating the order."
    usage: UsageInfo


class DraftOut(ORM):
    id: int
    lead_id: Optional[int]
    kind: str
    input_message: str
    draft_text: str
    intent: str
    needs_seller_check: bool
    final_text: Optional[str]
    was_edited: Optional[bool]
    created_at: UTCDateTime


class RefineIn(BaseModel):
    instruction: str = Field(min_length=1, max_length=300)  # e.g. "make it shorter", "more friendly"


class DraftFeedbackIn(BaseModel):
    final_text: str = Field(min_length=1, max_length=4000)


# ---------- dashboard / usage ----------
class UsageOut(UsageInfo):
    drafts_total: int
    drafts_with_feedback: int
    drafts_sent_unedited: int


class DashboardOut(BaseModel):
    new_leads_today: int
    leads_by_status: dict[str, int]
    followups_due: int
    orders_today: int
    revenue_today: Money
    pending_orders: int
    low_stock_count: int
    usage: UsageInfo
    # This week / this month (the "today" fields above are kept so older app versions keep working)
    new_leads_week: int = 0
    orders_week: int = 0
    revenue_week: Money = Decimal(0)
    new_leads_month: int = 0
    orders_month: int = 0
    revenue_month: Money = Decimal(0)
