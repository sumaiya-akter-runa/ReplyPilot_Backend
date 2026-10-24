from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_business, get_current_user
from ..models import AIDraft, Business, Lead, Message, User, utcnow
from ..schemas import (
    DraftFeedbackIn, DraftOut, ExtractIn, ExtractOut, FollowupIn, RefineIn, ReplyIn, ReplyOut,
)
from ..services import ai_service, usage_service
from .leads import own_lead

router = APIRouter(prefix="/ai", tags=["6 - AI"])


def _save_draft(db, biz, lead, kind, input_message, result) -> AIDraft:
    d = AIDraft(business_id=biz.id, lead_id=lead.id if lead else None, kind=kind,
                input_message=input_message, draft_text=result.reply, intent=result.intent,
                needs_seller_check=result.needs_seller_check)
    db.add(d)
    return d


@router.post("/reply", response_model=ReplyOut)
def reply(data: ReplyIn, user: User = Depends(get_current_user), biz: Business = Depends(get_business),
          db: Session = Depends(get_db)):
    lead = own_lead(db, biz, data.lead_id) if data.lead_id else None
    usage_service.ensure_quota(db, user)
    result, warnings = ai_service.generate_reply(
        db, biz, lead, data.message, data.language or biz.default_language,
        data.tone or biz.tone, data.instruction)
    if lead and data.save_message:
        db.add(Message(lead_id=lead.id, direction="customer", text=data.message))
        lead.updated_at = utcnow()
    draft = _save_draft(db, biz, lead, "reply", data.message, result)
    db.commit()
    usage = usage_service.record_usage(db, user, "reply")
    return ReplyOut(draft_id=draft.id, reply=result.reply, intent=result.intent,
                    needs_seller_check=result.needs_seller_check, missing_info=result.missing_info,
                    warnings=warnings, usage=usage)


@router.post("/reply/{draft_id}/refine", response_model=ReplyOut)
def refine(draft_id: int, data: RefineIn, user: User = Depends(get_current_user),
           biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Quick actions like 'make it shorter'. Creates a NEW draft (the old one is kept) and costs 1 AI use."""
    old = db.get(AIDraft, draft_id)
    if old is None or old.business_id != biz.id:
        raise HTTPException(404, "Draft not found")
    lead = db.get(Lead, old.lead_id) if old.lead_id else None
    message = old.input_message or next(
        (m.text for m in reversed(lead.messages) if m.direction == "customer"), "") if lead else old.input_message
    usage_service.ensure_quota(db, user)
    result, warnings = ai_service.refine_reply(
        db, biz, lead, message, old.final_text or old.draft_text, data.instruction, biz.default_language, biz.tone)
    draft = _save_draft(db, biz, lead, old.kind, message, result)
    db.commit()
    usage = usage_service.record_usage(db, user, "refine")
    return ReplyOut(draft_id=draft.id, reply=result.reply, intent=result.intent,
                    needs_seller_check=result.needs_seller_check, missing_info=result.missing_info,
                    warnings=warnings, usage=usage)


@router.post("/followup", response_model=ReplyOut)
def followup(data: FollowupIn, user: User = Depends(get_current_user), biz: Business = Depends(get_business),
             db: Session = Depends(get_db)):
    lead = own_lead(db, biz, data.lead_id)
    usage_service.ensure_quota(db, user)
    result, warnings = ai_service.generate_followup(
        db, biz, lead, data.language or biz.default_language, data.tone or biz.tone)
    draft = _save_draft(db, biz, lead, "followup", "", result)
    db.commit()
    usage = usage_service.record_usage(db, user, "followup")
    return ReplyOut(draft_id=draft.id, reply=result.reply, intent=result.intent,
                    needs_seller_check=result.needs_seller_check, missing_info=result.missing_info,
                    warnings=warnings, usage=usage)


@router.post("/extract-order", response_model=ExtractOut)
def extract_order(data: ExtractIn, user: User = Depends(get_current_user),
                  biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Returns an EDITABLE suggestion. Nothing is saved; the seller reviews and calls POST /orders."""
    lead = own_lead(db, biz, data.lead_id) if data.lead_id else None
    usage_service.ensure_quota(db, user)
    result, items = ai_service.extract_order(db, biz, lead, data.message)
    missing = set(result.missing_fields)
    if any(not i.matched for i in items):
        missing.add("items")
    usage = usage_service.record_usage(db, user, "extract")
    return ExtractOut(customer_name=result.customer_name, phone=result.phone, address=result.address,
                      items=items, missing_fields=sorted(missing), usage=usage)


@router.get("/drafts", response_model=list[DraftOut])
def list_drafts(lead_id: Optional[int] = None, limit: int = Query(30, ge=1, le=100),
                biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    qs = db.query(AIDraft).filter(AIDraft.business_id == biz.id)
    if lead_id:
        qs = qs.filter(AIDraft.lead_id == lead_id)
    return qs.order_by(AIDraft.id.desc()).limit(limit).all()


@router.patch("/drafts/{draft_id}", response_model=DraftOut)
def draft_feedback(draft_id: int, data: DraftFeedbackIn, biz: Business = Depends(get_business),
                   db: Session = Depends(get_db)):
    """The app sends what the seller actually copied. Gives the 'sent without editing' quality metric."""
    d = db.get(AIDraft, draft_id)
    if d is None or d.business_id != biz.id:
        raise HTTPException(404, "Draft not found")
    d.final_text = data.final_text
    d.was_edited = data.final_text.strip() != d.draft_text.strip()
    db.commit()
    return d
