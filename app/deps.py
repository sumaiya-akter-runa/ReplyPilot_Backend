from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import Business, User
from .security import decode_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    if creds is None:
        raise HTTPException(401, "Not authenticated")
    uid = decode_token(creds.credentials, "access")
    user = db.get(User, uid) if uid else None
    if user is None:
        raise HTTPException(401, "Invalid or expired token")
    return user


def get_business(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Business:
    biz = db.query(Business).filter(Business.owner_id == user.id).first()
    if biz is None:  # register always creates one; this is a safety net
        raise HTTPException(409, "Business profile missing")
    return biz
