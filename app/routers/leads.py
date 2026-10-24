from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_business
from ..models import Business, Lead, Message, utcnow
from ..schemas import (
    LeadCreate, LeadDetail, LeadOut, LeadStatus, LeadUpdate, MessageIn, MessageOut,
)

router = APIRouter(prefix="/leads", tags=["5 - Leads"])


def own_lead(db: Session, biz: Business, lead_id: int) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None or lead.business_id != biz.id:
        raise HTTPException(404, "Lead not found")
    return lead


@router.get("", response_model=list[LeadOut])
def list_leads(
    status: Optional[LeadStatus] = None, q: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    biz: Business = Depends(get_business), db: Session = Depends(get_db),
):
    qs = db.query(Lead).filter(Lead.business_id == biz.id)
    if status:
        qs = qs.filter(Lead.status == status)
    if q:
        qs = qs.filter(or_(Lead.customer_name.ilike(f"%{q}%"), Lead.phone.ilike(f"%{q}%")))
    return qs.order_by(Lead.updated_at.desc()).limit(limit).offset(offset).all()


@router.post("", response_model=LeadOut, status_code=201)
def create_lead(data: LeadCreate, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    lead = Lead(business_id=biz.id, **data.model_dump())
    db.add(lead)
    db.commit()
    return lead


@router.get("/followups", response_model=list[LeadOut])
def followups(biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Leads whose follow-up time has arrived (today + overdue). Ordered, lost leads are excluded."""
    return (
        db.query(Lead)
        .filter(Lead.business_id == biz.id, Lead.next_followup_at.is_not(None),
                Lead.next_followup_at <= utcnow(), Lead.status.notin_(["ordered", "lost"]))
        .order_by(Lead.next_followup_at)
        .all()
    )


@router.get("/{lead_id}", response_model=LeadDetail)
def get_lead(lead_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    return own_lead(db, biz, lead_id)


@router.patch("/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: int, data: LeadUpdate, biz: Business = Depends(get_business),
                db: Session = Depends(get_db)):
    lead = own_lead(db, biz, lead_id)
    for k, v in data.model_dump(exclude_unset=True).items():
        if v is None and k != "next_followup_at":
            continue
        setattr(lead, k, v)
    db.commit()
    return lead


@router.delete("/{lead_id}", status_code=204)
def delete_lead(lead_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    from ..models import AIDraft, Order
    lead = own_lead(db, biz, lead_id)
    db.query(Order).filter(Order.lead_id == lead.id).update({Order.lead_id: None})
    db.query(AIDraft).filter(AIDraft.lead_id == lead.id).update({AIDraft.lead_id: None})
    db.delete(lead)
    db.commit()


@router.get("/{lead_id}/messages", response_model=list[MessageOut])
def list_messages(lead_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    return own_lead(db, biz, lead_id).messages


@router.post("/{lead_id}/messages", response_model=MessageOut, status_code=201)
def add_message(lead_id: int, data: MessageIn, biz: Business = Depends(get_business),
                db: Session = Depends(get_db)):
    lead = own_lead(db, biz, lead_id)
    m = Message(lead_id=lead.id, **data.model_dump())
    db.add(m)
    lead.updated_at = utcnow()
    db.commit()
    return m
