from datetime import datetime, timezone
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


def _today_start_utc() -> datetime:
    local = datetime.now(DHAKA).replace(hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


@router.get("/dashboard/summary", response_model=DashboardOut)
def summary(user: User = Depends(get_current_user), biz: Business = Depends(get_business),
            db: Session = Depends(get_db)):
    start = _today_start_utc()
    by_status = dict(db.query(Lead.status, func.count(Lead.id)).filter(Lead.business_id == biz.id)
                     .group_by(Lead.status).all())
    live = Order.status != "cancelled"
    revenue = (db.query(func.coalesce(func.sum(Order.total), 0))
               .filter(Order.business_id == biz.id, Order.created_at >= start, live).scalar())
    return DashboardOut(
        new_leads_today=db.query(func.count(Lead.id)).filter(Lead.business_id == biz.id, Lead.created_at >= start).scalar(),
        leads_by_status={s: by_status.get(s, 0) for s in ("new", "interested", "follow_up", "ordered", "lost")},
        followups_due=db.query(func.count(Lead.id)).filter(
            Lead.business_id == biz.id, Lead.next_followup_at.is_not(None), Lead.next_followup_at <= utcnow(),
            Lead.status.notin_(["ordered", "lost"])).scalar(),
        orders_today=db.query(func.count(Order.id)).filter(Order.business_id == biz.id, Order.created_at >= start, live).scalar(),
        revenue_today=Decimal(revenue or 0),
        pending_orders=db.query(func.count(Order.id)).filter(Order.business_id == biz.id, Order.status == "pending").scalar(),
        low_stock_count=db.query(func.count(ProductVariant.id)).join(Product, Product.id == ProductVariant.product_id).filter(
            Product.business_id == biz.id, Product.is_active.is_(True),
            ProductVariant.stock_qty <= ProductVariant.low_stock_threshold).scalar(),
        usage=usage_service.usage_info(db, user),
    )


@router.get("/usage", response_model=UsageOut)
def usage(user: User = Depends(get_current_user), biz: Business = Depends(get_business),
          db: Session = Depends(get_db)):
    info = usage_service.usage_info(db, user)
    drafts = db.query(AIDraft).filter(AIDraft.business_id == biz.id)
    fb = drafts.filter(AIDraft.was_edited.is_not(None))
    return UsageOut(**info.model_dump(), drafts_total=drafts.count(), drafts_with_feedback=fb.count(),
                    drafts_sent_unedited=fb.filter(AIDraft.was_edited.is_(False)).count())
