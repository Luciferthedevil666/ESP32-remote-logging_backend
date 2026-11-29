import hashlib
import secrets
import time
from collections import defaultdict, deque
from fastapi import HTTPException, Request
from argon2 import PasswordHasher
from argon2.low_level import Type
from argon2.exceptions import VerifyMismatchError, VerificationError
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from .config import get_settings

hasher = PasswordHasher(type=Type.ID)
_attempts: dict[str, deque[float]] = defaultdict(deque)


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_api_key() -> str:
    return "wms_" + secrets.token_urlsafe(36)


def serializer() -> URLSafeTimedSerializer:
    secret = get_settings().session_secret
    if not secret:
        raise RuntimeError("SESSION_SECRET is required")
    return URLSafeTimedSerializer(secret, salt="wms-session-v1")


def rate_limit(ip: str):
    now = time.monotonic()
    attempts = _attempts[ip]
    while attempts and attempts[0] < now - 300:
        attempts.popleft()
    if len(attempts) >= 5:
        raise HTTPException(429, "Too many login attempts; retry in five minutes")
    attempts.append(now)


def clear_rate_limit(ip: str):
    _attempts.pop(ip, None)


def admin_session(request: Request) -> dict:
    raw = request.cookies.get("wms_session")
    if not raw:
        raise HTTPException(401, "Login required")
    try:
        data = serializer().loads(raw, max_age=get_settings().session_expire_minutes * 60)
        if not isinstance(data, dict) or not data.get("u") or not data.get("c"):
            raise BadSignature("invalid session")
        return data
    except (BadSignature, SignatureExpired):
        raise HTTPException(401, "Session expired or invalid")


def require_admin(request: Request) -> str:
    data = admin_session(request)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        supplied = request.headers.get("X-CSRF-Token", "")
        if not secrets.compare_digest(supplied, data["c"]):
            raise HTTPException(403, "CSRF token missing or invalid")
    return data["u"]


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, ValueError):
        return False
