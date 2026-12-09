"""SeatDesk security: bcrypt hashing, JWT tokens, current-user and role dependencies."""
import os
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from db import get_db
from models import User

load_dotenv()

JWT_SECRET = os.getenv("JWT_SECRET")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))
JWT_ALGORITHM = "HS256"

if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET is not set. Copy .env.example to .env first.")

# auto_error=False so WE raise the 401 (works on every FastAPI version).
bearer_scheme = HTTPBearer(auto_error=False)


# ---------- Passwords ----------
def hash_password(plain):
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain, hashed):
    """True only for a matching password. Never raises: bad input is just 'no match'."""
    plain_bytes = plain.encode("utf-8")
    if len(plain_bytes) > 72:  # bcrypt 5 raises on this; treat it as a wrong password
        return False
    try:
        return bcrypt.checkpw(plain_bytes, hashed.encode("utf-8"))
    except ValueError:
        return False


# ---------- Tokens ----------
def create_access_token(user):
    # Real wall clock on purpose: DESK_NOW is fixed in 2026 and is only for booking rules.
    expire = datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {"sub": str(user.id), "role": user.role, "exp": expire}  # sub MUST be a string
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def _unauthorized(detail="Invalid or missing token"):
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def decode_access_token(token):
    """Return the user id (int) from a valid token, or raise 401."""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:  # bad signature, altered payload, expired, malformed
        raise _unauthorized()
    try:
        return int(payload["sub"])
    except (KeyError, ValueError, TypeError):
        raise _unauthorized()


# ---------- Dependencies ----------
def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """One reusable dependency: header -> token -> user row. Missing/invalid token = 401."""
    if credentials is None:
        raise _unauthorized()
    user_id = decode_access_token(credentials.credentials)
    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    return user


def require_roles(*allowed):
    """Build a role check on top of get_current_user. Wrong role = 403."""

    def checker(user: User = Depends(get_current_user)) -> User:
        # Trust the role stored in the database, not the one inside the token.
        if user.role not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed for your role")
        return user

    return checker