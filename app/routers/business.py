from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_business
from ..models import Business
from ..schemas import BusinessOut, BusinessUpdate

router = APIRouter(prefix="/business", tags=["2 - Business"])


@router.get("", response_model=BusinessOut)
def get_profile(biz: Business = Depends(get_business)):
    return biz


@router.put("", response_model=BusinessOut)
def update_profile(data: BusinessUpdate, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    for k, v in data.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(biz, k, v)
    db.commit()
    return biz
