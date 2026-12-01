"""Password hashing, JWT access tokens, opaque refresh tokens and feedback-token encryption."""
import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core import clock
from app.core.config import get_settings

_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("timing-equaliser")


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str | None) -> bool:
    try:
        return _ph.verify(hashed or _DUMMY_HASH, pw) and hashed is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_problems(pw: str) -> list[str]:
    errs = []
    if len(pw) < 10:
        errs.append("Password must be at least 10 characters.")
    if pw.lower() == pw or pw.upper() == pw or not any(c.isdigit() for c in pw):
        errs.append("Use upper and lower case letters and at least one digit.")
    return errs


# ---- access tokens (short-lived JWT) ----
def create_access_token(user_id: uuid.UUID, role: str, session_id: uuid.UUID) -> tuple[str, datetime]:
    s = get_settings()
    exp = clock.now() + timedelta(minutes=s.access_token_minutes)
    payload = {"sub": str(user_id), "role": role, "sid": str(session_id), "exp": exp, "iat": clock.now(), "typ": "access"}
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256"), exp


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub", "sid"]})


# ---- refresh tokens and feedback tokens: random, stored only as a hash ----
def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(value: str) -> str:
    key = get_settings().jwt_secret.encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def _fernet() -> Fernet:
    key = get_settings().token_key
    try:
        return Fernet(key)
    except (ValueError, TypeError):
        # Accept any 32-byte secret by deriving a Fernet key from it.
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str | None:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None
