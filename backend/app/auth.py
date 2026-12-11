"""Teacher credentials and server-side sessions."""
import hashlib
import hmac
import math
import os
import re
import secrets
from collections import OrderedDict
from datetime import timedelta
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session as DatabaseSession

from .models import Account, LoginSession, Session, Upload, now

router = APIRouter(prefix="/api/v1/auth", tags=["teacher session"])
SESSION_COOKIE = "markwise_session"
COOKIE_PATH = "/api/v1"
SESSION_AGE = timedelta(hours=12)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
DUMMY_HASH = "scrypt$" + "0" * 32 + "$" + "0" * 64
LOGIN_WINDOW = 60
LOGIN_LIMIT = 12
_attempts: OrderedDict[str, tuple[float, int]] = OrderedDict()
_attempt_lock = Lock()


class Credentials(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def password_digest(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2, dklen=32)


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 256 or not password.strip():
        raise ValueError("Use a password of 12 to 256 characters.")
    salt = secrets.token_bytes(16)
    return "$".join(("scrypt", salt.hex(), password_digest(password, salt).hex()))


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, salt, expected = encoded.split("$")
        if algorithm != "scrypt":
            return False
        return hmac.compare_digest(password_digest(password, bytes.fromhex(salt)), bytes.fromhex(expected))
    except ValueError:
        return False


def throttle_login(client: str) -> None:
    current = monotonic()
    with _attempt_lock:
        expiry, attempts = _attempts.pop(client, (current + LOGIN_WINDOW, 0))
        if expiry <= current:
            expiry, attempts = current + LOGIN_WINDOW, 0
        _attempts[client] = (expiry, attempts + 1)
        if len(_attempts) > 4096:
            _attempts.popitem(last=False)
        if attempts >= LOGIN_LIMIT:
            raise HTTPException(429, "Too many sign-in attempts. Wait a minute and try again.",
                                headers={"Retry-After": str(math.ceil(expiry - current))})


def session_digest(request: Request) -> str | None:
    token = request.cookies.get(SESSION_COOKIE, "")
    return hashlib.sha256(token.encode()).hexdigest() if TOKEN.fullmatch(token) else None


def secure_cookie(request: Request) -> bool:
    return request.url.scheme == "https" or os.getenv("MARKWISE_SECURE_COOKIES") == "1"


def current_teacher(request: Request) -> Account:
    if digest := session_digest(request):
        with Session() as db:
            teacher = db.scalar(
                select(Account).join(LoginSession, LoginSession.account_id == Account.id).where(
                    LoginSession.token_hash == digest, LoginSession.expires_at > now(), Account.role == "teacher",
                )
            )
            if teacher is not None:
                return teacher
    raise HTTPException(401, "Sign in to MarkWise to continue.")


ActiveTeacher = Annotated[Account, Depends(current_teacher)]


def require_upload(db: DatabaseSession, upload_id: UUID, teacher: Account) -> Upload:
    upload = db.scalar(select(Upload).where(Upload.id == upload_id, Upload.owner_id == teacher.id))
    if upload is None:
        raise HTTPException(404, "Upload not found.")
    return upload


def teacher_profile(teacher: Account) -> dict:
    return {"id": teacher.id, "email": teacher.email}


@router.post("/login")
def login(payload: Credentials, request: Request, response: Response):
    throttle_login(request.client.host if request.client else "unknown")
    with Session.begin() as db:
        teacher = db.scalar(select(Account).where(Account.email == normalize_email(payload.email),
                                                  Account.role == "teacher"))
        if not verify_password(payload.password, teacher.password_hash if teacher else DUMMY_HASH) or teacher is None:
            raise HTTPException(401, "The email address or password is incorrect.")
        timestamp = now()
        db.execute(delete(LoginSession).where(or_(
            LoginSession.token_hash == session_digest(request), LoginSession.expires_at <= timestamp,
        )))
        token = secrets.token_urlsafe(32)
        db.add(LoginSession(token_hash=hashlib.sha256(token.encode()).hexdigest(),
                            account_id=teacher.id, expires_at=timestamp + SESSION_AGE))
    response.set_cookie(SESSION_COOKIE, token, path=COOKIE_PATH, httponly=True, samesite="lax",
                        secure=secure_cookie(request), max_age=int(SESSION_AGE.total_seconds()))
    return teacher_profile(teacher)


@router.get("/me")
def profile(teacher: ActiveTeacher):
    return teacher_profile(teacher)


@router.post("/logout")
def logout(request: Request, response: Response):
    if digest := session_digest(request):
        with Session.begin() as db:
            db.execute(delete(LoginSession).where(LoginSession.token_hash == digest))
    response.delete_cookie(SESSION_COOKIE, path=COOKIE_PATH, httponly=True, samesite="lax",
                           secure=secure_cookie(request))
    return {"signed_out": True}
