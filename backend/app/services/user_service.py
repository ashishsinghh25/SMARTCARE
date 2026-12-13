"""User accounts: the SQL `users` table is the single source of truth.

Before Stage 3 every account existed twice (SQL `users` and the `users` document collection), and
different code read different copies: a doctor verified in one copy lost the verification at the next
login. All reads and writes now go through this module. The old `users` documents are left untouched
(never deleted) but are no longer read or written.

Core columns always win over keys stored in `extra_data`, so extra data can never override a role.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

from sqlalchemy import or_

from app.db.models import UserAccount
from app.db.session import get_db_session

CORE_FIELDS = (
    "id",
    "email",
    "phone",
    "full_name",
    "role",
    "approved_roles",
    "verification_status",
    "is_verified",
    "is_active",
    "preferred_language",
    "theme_preference",
)
UPDATABLE_COLUMNS = {
    "email",
    "phone",
    "full_name",
    "role",
    "approved_roles",
    "verification_status",
    "is_verified",
    "is_active",
    "preferred_language",
    "theme_preference",
    "password_hash",
}


def normalize_email(value: Optional[str]) -> Optional[str]:
    value = (value or "").strip().lower()
    return value or None


def normalize_phone(value: Optional[str]) -> Optional[str]:
    value = "".join((value or "").split())
    return value or None


def user_to_dict(row: UserAccount, *, include_password_hash: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = dict(row.extra_data or {})
    data.update(
        {
            "id": row.id,
            "email": row.email,
            "phone": row.phone,
            "full_name": row.full_name,
            "role": row.role,
            "approved_roles": list(row.approved_roles or [row.role]),
            "verification_status": row.verification_status,
            "is_verified": bool(row.is_verified),
            "is_active": bool(row.is_active),
            "preferred_language": row.preferred_language,
            "theme_preference": row.theme_preference,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
    )
    data.pop("password_hash", None)
    if include_password_hash:
        data["password_hash"] = row.password_hash
    return data


def public_user_view(user: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in user.items() if k != "password_hash"}


def get_user(user_id: Optional[str], *, include_password_hash: bool = False) -> Optional[dict[str, Any]]:
    if not user_id:
        return None
    with get_db_session() as db:
        row = db.get(UserAccount, user_id)
        return user_to_dict(row, include_password_hash=include_password_hash) if row else None


def find_user_by_identifier(identifier: str) -> Optional[dict[str, Any]]:
    """Look up a login identifier (e-mail, case-insensitive, or phone). Includes the password hash."""
    email = normalize_email(identifier)
    phone = normalize_phone(identifier)
    conditions = []
    if email:
        conditions.append(UserAccount.email == email)
    if phone:
        conditions.append(UserAccount.phone == phone)
    if not conditions:  # never compare with NULL: "email IS NULL" would match unrelated accounts
        return None
    with get_db_session() as db:
        row = db.query(UserAccount).filter(or_(*conditions)).first()
        return user_to_dict(row, include_password_hash=True) if row else None


def identity_in_use(email: Optional[str], phone: Optional[str]) -> Optional[str]:
    """Return 'email' or 'phone' if another account already uses it."""
    email, phone = normalize_email(email), normalize_phone(phone)
    with get_db_session() as db:
        if email and db.query(UserAccount.id).filter(UserAccount.email == email).first():
            return "email"
        if phone and db.query(UserAccount.id).filter(UserAccount.phone == phone).first():
            return "phone"
    return None


def create_user(
    *,
    user_id: str,
    email: Optional[str],
    phone: Optional[str],
    password_hash: str,
    full_name: str,
    role: str,
    verification_status: str,
    is_verified: bool,
    preferred_language: str = "en",
    approved_roles: Optional[list[str]] = None,
    extra: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Insert a user. A concurrent duplicate raises IntegrityError (reported as 409 by the app)."""
    with get_db_session() as db:
        row = UserAccount(
            id=user_id,
            email=normalize_email(email),
            phone=normalize_phone(phone),
            password_hash=password_hash,
            full_name=full_name,
            role=role,
            approved_roles=approved_roles or [role],
            verification_status=verification_status,
            is_verified=is_verified,
            is_active=True,
            preferred_language=preferred_language or "en",
            theme_preference="system",
            extra_data={k: v for k, v in (extra or {}).items() if k not in CORE_FIELDS and k != "password_hash"},
        )
        db.add(row)
        db.flush()
        return user_to_dict(row)


def update_user(user_id: str, changes: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Update columns and/or extra_data keys of one user. Returns the updated user (no hash)."""
    with get_db_session() as db:
        row = db.get(UserAccount, user_id)
        if row is None:
            return None
        extra = dict(row.extra_data or {})
        for key, value in changes.items():
            if key == "id":
                continue
            if key in UPDATABLE_COLUMNS:
                if key == "email":
                    value = normalize_email(value)
                elif key == "phone":
                    value = normalize_phone(value)
                setattr(row, key, value)
            else:
                extra[key] = value
        row.extra_data = extra
        db.flush()
        return user_to_dict(row)


def list_users(roles: Optional[Iterable[str]] = None) -> list[dict[str, Any]]:
    with get_db_session() as db:
        query = db.query(UserAccount)
        if roles:
            query = query.filter(UserAccount.role.in_(list(roles)))
        return [user_to_dict(r) for r in query.order_by(UserAccount.created_at).all()]
