from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_business, get_current_user
from ..models import AIDraft, Business, Lead, Order, Product, ProductVariant, User, utcnow
from ..schemas import DashboardOut, UsageOut
from ..services import usage_service

router = APIRouter(tags=["8 - Dashboard & Usage"])
DHAKA = ZoneInfo("Asia/Dhaka")


WEEK_STARTS_ON = 5  # 0=Monday ... 5=Saturday (a Bangladesh week starts on Saturday). Change if you prefer.


def _midnight_dhaka() -> datetime:
    return datetime.now(DHAKA).replace(hour=0, minute=0, second=0, microsecond=0)


def _to_utc(local: datetime) -> datetime:
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def _today_start_utc() -> datetime:
    return _to_utc(_midnight_dhaka())


def _week_start_utc() -> datetime:
    today = _midnight_dhaka()
    return _to_utc(today - timedelta(days=(today.weekday() - WEEK_STARTS_ON) % 7))


def _month_start_utc() -> datetime:
    return _to_utc(_midnight_dhaka().replace(day=1))


@router.get("/dashboard/summary", response_model=DashboardOut)
def summary(user: User = Depends(get_current_user), biz: Business = Depends(get_business),
            db: Session = Depends(get_db)):
    start = _today_start_utc()
    by_status = dict(db.query(Lead.status, func.count(Lead.id)).filter(Lead.business_id == biz.id)
                     .group_by(Lead.status).all())
    live = Order.status != "cancelled"

    def leads_since(t):
        return db.query(func.count(Lead.id)).filter(Lead.business_id == biz.id, Lead.created_at >= t).scalar()

    def orders_since(t):
        return db.query(func.count(Order.id)).filter(Order.business_id == biz.id, Order.created_at >= t, live).scalar()

    def revenue_since(t):
        return Decimal(db.query(func.coalesce(func.sum(Order.total), 0))
                       .filter(Order.business_id == biz.id, Order.created_at >= t, live).scalar() or 0)

    week, month = _week_start_utc(), _month_start_utc()
    return DashboardOut(
        new_leads_today=leads_since(start),
        leads_by_status={s: by_status.get(s, 0) for s in ("new", "interested", "follow_up", "ordered", "lost")},
        followups_due=db.query(func.count(Lead.id)).filter(
            Lead.business_id == biz.id, Lead.next_followup_at.is_not(None), Lead.next_followup_at <= utcnow(),
            Lead.status.notin_(["ordered", "lost"])).scalar(),
        orders_today=orders_since(start),
        revenue_today=revenue_since(start),
        pending_orders=db.query(func.count(Order.id)).filter(Order.business_id == biz.id, Order.status == "pending").scalar(),
        low_stock_count=db.query(func.count(ProductVariant.id)).join(Product, Product.id == ProductVariant.product_id).filter(
            Product.business_id == biz.id, Product.is_active.is_(True),
            ProductVariant.stock_qty <= ProductVariant.low_stock_threshold).scalar(),
        usage=usage_service.usage_info(db, user),
        new_leads_week=leads_since(week), orders_week=orders_since(week), revenue_week=revenue_since(week),
        new_leads_month=leads_since(month), orders_month=orders_since(month), revenue_month=revenue_since(month),
    )


@router.get("/usage", response_model=UsageOut)
def usage(user: User = Depends(get_current_user), biz: Business = Depends(get_business),
          db: Session = Depends(get_db)):
    info = usage_service.usage_info(db, user)
    drafts = db.query(AIDraft).filter(AIDraft.business_id == biz.id)
    fb = drafts.filter(AIDraft.was_edited.is_not(None))
    return UsageOut(**info.model_dump(), drafts_total=drafts.count(), drafts_with_feedback=fb.count(),
                    drafts_sent_unedited=fb.filter(AIDraft.was_edited.is_(False)).count())
