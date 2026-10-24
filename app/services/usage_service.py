from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..models import UsageRecord, User
from ..schemas import UsageInfo


def plan_limit(plan: str) -> int:
    return settings.starter_monthly_ai_limit if plan == "starter" else settings.free_monthly_ai_limit


def _month_start() -> datetime:
    n = datetime.now(timezone.utc)
    return datetime(n.year, n.month, 1)


def usage_info(db: Session, user: User) -> UsageInfo:
    used = (
        db.query(func.count(UsageRecord.id))
        .filter(UsageRecord.user_id == user.id, UsageRecord.created_at >= _month_start())
        .scalar()
        or 0
    )
    limit = plan_limit(user.plan)
    return UsageInfo(plan=user.plan, used=used, limit=limit, remaining=max(limit - used, 0))


def ensure_quota(db: Session, user: User) -> None:
    """Checked on the server BEFORE any AI call. The app UI is not a security boundary."""
    if usage_info(db, user).remaining <= 0:
        raise HTTPException(429, "Monthly AI limit reached. Upgrade your plan or wait for next month.")


def record_usage(db: Session, user: User, feature: str) -> UsageInfo:
    db.add(UsageRecord(user_id=user.id, feature=feature))
    db.commit()
    return usage_info(db, user)
