from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.models import Role, User
from app.auth.service import get_permission_codes
from app.core.config import get_settings
from app.db.session import get_db
from app.auth.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class UserContext:
    user: User
    user_id: int
    tenant_id: str
    role_ids: list[int]
    role_codes: list[str]
    permission_codes: list[str]


_revoked_tokens: set[str] = set()


def revoke_token(token: str) -> None:
    _revoked_tokens.add(token)


def is_token_revoked(token: str) -> bool:
    return token in _revoked_tokens


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> UserContext:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    if is_token_revoked(token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token revoked")

    payload = decode_access_token(get_settings(), token)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    user_id = int(payload["sub"])
    user = db.scalar(
        select(User)
        .options(selectinload(User.roles).selectinload(Role.permissions))
        .where(User.id == user_id)
    )
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user")

    role_ids = sorted({role.id for role in user.roles})
    role_codes = sorted({role.code for role in user.roles})
    permission_codes = get_permission_codes(user)
    return UserContext(
        user=user,
        user_id=user.id,
        tenant_id=user.tenant_id,
        role_ids=role_ids,
        role_codes=role_codes,
        permission_codes=permission_codes,
    )


def require_permission(permission_code: str):
    def dependency(context: Annotated[UserContext, Depends(current_user)]) -> UserContext:
        if permission_code not in context.permission_codes:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied")
        return context

    return dependency
