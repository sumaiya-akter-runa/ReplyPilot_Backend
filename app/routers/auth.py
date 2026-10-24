from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Business, User
from ..schemas import LoginIn, MeOut, RefreshIn, RegisterIn, TokenOut, UserOut
from ..security import (
    create_access_token, create_refresh_token, decode_token, hash_password, verify_password,
)

router = APIRouter(prefix="/auth", tags=["1 - Auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    email = data.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "Email already registered")
    user = User(email=email, password_hash=hash_password(data.password), first_name=data.first_name.strip())
    user.business = Business(name=data.business_name.strip() or f"{data.first_name.strip() or 'My'} Shop")
    db.add(user)
    db.commit()
    return user


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email.lower()).first()
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return TokenOut(access=create_access_token(user.id), refresh=create_refresh_token(user.id))


@router.post("/refresh")
def refresh(data: RefreshIn, db: Session = Depends(get_db)):
    uid = decode_token(data.refresh, "refresh")
    if uid is None or db.get(User, uid) is None:
        raise HTTPException(401, "Invalid or expired refresh token")
    return {"access": create_access_token(uid), "token_type": "bearer"}


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user)):
    return user
