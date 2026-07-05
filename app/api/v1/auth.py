from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import bearer_scheme, current_user, require_permission, revoke_token
from app.auth.models import Permission, Role, User
from app.auth.schemas import (
    CreateUserRequest,
    CurrentUserResponse,
    LoginRequest,
    LoginResponse,
    PermissionOut,
    RoleOut,
    UpdateUserStatusRequest,
    UserOut,
)
from app.auth.security import create_access_token
from app.auth.service import authenticate_user, create_user, get_permission_codes, get_role_codes
from app.core.config import get_settings
from app.core.responses import ApiResponse, success
from app.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=ApiResponse[LoginResponse])
def login(payload: LoginRequest, db: Annotated[Session, Depends(get_db)]) -> ApiResponse[LoginResponse]:
    user = authenticate_user(db, payload.tenant_id, payload.username, payload.password)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    token, expires_at = create_access_token(get_settings(), user.id)
    return success(
        LoginResponse(
            access_token=token,
            expires_at=expires_at,
            user=UserOut.model_validate(user),
            roles=get_role_codes(user),
            permissions=get_permission_codes(user),
        )
    )


@router.post("/logout", response_model=ApiResponse[dict[str, bool]])
def logout(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    context=Depends(current_user),
) -> ApiResponse[dict[str, bool]]:
    if credentials is not None:
        revoke_token(credentials.credentials)
    return success({"revoked": True})


@router.get("/me", response_model=ApiResponse[CurrentUserResponse])
def me(context=Depends(current_user)) -> ApiResponse[CurrentUserResponse]:
    return success(
        CurrentUserResponse(
            user=UserOut.model_validate(context.user),
            role_ids=context.role_ids,
            role_codes=context.role_codes,
            permission_codes=context.permission_codes,
            tenant_id=context.tenant_id,
        )
    )


@router.get("/users", response_model=ApiResponse[list[UserOut]])
def list_users(
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("user:manage")),
) -> ApiResponse[list[UserOut]]:
    users = list(
        db.scalars(
            select(User)
            .options(selectinload(User.roles).selectinload(Role.permissions))
            .where(User.tenant_id == context.tenant_id)
            .order_by(User.id.desc())
        )
    )
    return success([UserOut.model_validate(user) for user in users])


@router.post("/users", response_model=ApiResponse[UserOut])
def create_user_endpoint(
    payload: CreateUserRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("user:manage")),
) -> ApiResponse[UserOut]:
    if payload.tenant_id != context.tenant_id and "role:manage" not in context.permission_codes:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot create user in another tenant")
    existing = db.scalar(
        select(User).where(User.tenant_id == payload.tenant_id, User.username == payload.username)
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User already exists")
    user = create_user(
        db,
        tenant_id=payload.tenant_id,
        username=payload.username,
        password=payload.password,
        display_name=payload.display_name,
        role_codes=payload.role_codes,
        is_active=payload.is_active,
    )
    return success(UserOut.model_validate(user))


@router.patch("/users/{user_id}/status", response_model=ApiResponse[UserOut])
def update_user_status(
    user_id: int,
    payload: UpdateUserStatusRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("user:manage")),
) -> ApiResponse[UserOut]:
    user = db.scalar(
        select(User)
        .options(selectinload(User.roles).selectinload(Role.permissions))
        .where(User.id == user_id, User.tenant_id == context.tenant_id)
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    user.is_active = payload.is_active
    db.commit()
    db.refresh(user)
    return success(UserOut.model_validate(user))


@router.get("/roles", response_model=ApiResponse[list[RoleOut]])
def list_roles(
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("role:manage")),
) -> ApiResponse[list[RoleOut]]:
    roles = list(
        db.scalars(select(Role).options(selectinload(Role.permissions)).order_by(Role.id.asc()))
    )
    return success([RoleOut.model_validate(role) for role in roles])


@router.get("/permissions", response_model=ApiResponse[list[PermissionOut]])
def list_permissions(
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("role:manage")),
) -> ApiResponse[list[PermissionOut]]:
    permissions = list(db.scalars(select(Permission).order_by(Permission.id.asc())))
    return success([PermissionOut.model_validate(permission) for permission in permissions])
