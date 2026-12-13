import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import jwt
from cryptography.fernet import Fernet, MultiFernet
from werkzeug.security import check_password_hash, generate_password_hash

from app.config.settings import settings


def hash_password(password: str) -> str:
    # 600,000 rounds is OWASP's recommendation. The library's default (1,000,000) needs several seconds per
    # sign-in on a small free server. Passwords saved with the old number keep working.
    return generate_password_hash(password, method="pbkdf2:sha256:600000")


def verify_password(plain_password: str, hashed: str) -> bool:
    return check_password_hash(hashed, plain_password)


def create_access_token(user_id: str, role: str, extra: Optional[dict[str, Any]] = None) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "role": role,
        "type": "access",
        "jti": secrets.token_hex(16),  # lets logout revoke this exact token
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.JWT_EXP_HOURS)).timestamp()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS256"])


def _fernet_from(secret: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest()))


def get_fernet() -> MultiFernet:
    """Encrypts with VAULT_ENCRYPTION_KEY. Files saved before that key existed (encrypted with a key
    from SECRET_KEY) can still be opened."""
    secrets_in_order = [s for s in (settings.VAULT_ENCRYPTION_KEY, settings.SECRET_KEY) if s]
    return MultiFernet([_fernet_from(s) for s in secrets_in_order])


def generate_token(prefix: str = "sc") -> str:
    return f"{prefix}-{secrets.token_urlsafe(12)}"
