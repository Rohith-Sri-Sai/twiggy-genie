"""Web credentials and expiring sessions; legacy eval IDs remain valid only for eval users."""
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from fastapi import HTTPException
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import User
from app.models.commerce import AuthSession

password_hasher = PasswordHash.recommended()
_dummy_hash = password_hasher.hash('not-a-real-account-password')


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def resolve_user(db: Session, token: str) -> User | None:
    if not token or len(token) > 512:
        return None
    session = db.get(AuthSession, token_digest(token))
    if session:
        expiry = session.expires_at
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry <= datetime.now(timezone.utc):
            return None
        return db.get(User, session.user_id)
    # A registered account's public ID is NEVER a bearer credential.
    user = db.get(User, token)
    return user if user and user.password_hash is None and user.email is None else None


def issue_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=token_digest(token), user_id=user.id,
                       expires_at=datetime.now(timezone.utc) + timedelta(days=7)))
    db.commit()
    return token


def authenticate(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.strip().casefold()))
    valid = password_hasher.verify(password, user.password_hash if user and user.password_hash else _dummy_hash)
    if not user or not user.password_hash or not valid:
        raise HTTPException(401, 'Invalid email or password')
    return user


def profile(user: User) -> dict:
    return {key: getattr(user, key) for key in ('email', 'address', 'diet', 'allergens', 'city', 'budget')}
