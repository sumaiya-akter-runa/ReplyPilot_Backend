from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_business
from ..models import Business, Faq
from ..schemas import FaqIn, FaqOut, FaqUpdate

router = APIRouter(prefix="/faqs", tags=["4 - FAQs"])


def _own(db, biz, fid) -> Faq:
    f = db.get(Faq, fid)
    if f is None or f.business_id != biz.id:
        raise HTTPException(404, "FAQ not found")
    return f


@router.get("", response_model=list[FaqOut])
def list_faqs(biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    return db.query(Faq).filter(Faq.business_id == biz.id).order_by(Faq.id).all()


@router.post("", response_model=FaqOut, status_code=201)
def create_faq(data: FaqIn, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    f = Faq(business_id=biz.id, **data.model_dump())
    db.add(f)
    db.commit()
    return f


@router.patch("/{faq_id}", response_model=FaqOut)
def update_faq(faq_id: int, data: FaqUpdate, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    f = _own(db, biz, faq_id)
    for k, v in data.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(f, k, v)
    db.commit()
    return f


@router.delete("/{faq_id}", status_code=204)
def delete_faq(faq_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    db.delete(_own(db, biz, faq_id))
    db.commit()
