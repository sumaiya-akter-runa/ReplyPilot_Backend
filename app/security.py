from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError

from .config import settings

_ph = PasswordHasher()
ALGO = "HS256"


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _make(sub: int, kind: str, delta: timedelta) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(sub), "type": kind, "iat": now, "exp": now + delta},
        settings.secret_key,
        algorithm=ALGO,
    )


def create_access_token(user_id: int) -> str:
    return _make(user_id, "access", timedelta(minutes=settings.access_minutes))


def create_refresh_token(user_id: int) -> str:
    return _make(user_id, "refresh", timedelta(days=settings.refresh_days))


def decode_token(token: str, expected_type: str) -> int | None:
    try:
        data = jwt.decode(token, settings.secret_key, algorithms=[ALGO])
    except jwt.PyJWTError:
        return None
    if data.get("type") != expected_type:
        return None
    try:
        return int(data["sub"])
    except (KeyError, ValueError):
        return None
