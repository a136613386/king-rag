from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.constants import BUILTIN_PERMISSIONS, BUILTIN_ROLES, SYSTEM_ADMIN_ROLE
from app.auth.models import Permission, Role, User
from app.auth.security import hash_password, verify_password
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_engine


def create_tables() -> None:
    from app.auth import models  # noqa: F401
    from app.documents import models as document_models  # noqa: F401
    from app.kb import models as kb_models  # noqa: F401
    from app.rag import models as rag_models  # noqa: F401

    Base.metadata.create_all(bind=get_engine())


def seed_builtin_auth_data(db: Session, settings: Settings) -> None:
    permissions_by_code: dict[str, Permission] = {}
    for code, name in BUILTIN_PERMISSIONS:
        permission = db.scalar(select(Permission).where(Permission.code == code))
        if permission is None:
            permission = Permission(code=code, name=name)
            db.add(permission)
            db.flush()
        permissions_by_code[code] = permission

    roles_by_code: dict[str, Role] = {}
    for code, name, permission_codes in BUILTIN_ROLES:
        role = db.scalar(
            select(Role).options(selectinload(Role.permissions)).where(Role.code == code)
        )
        if role is None:
            role = Role(code=code, name=name, is_builtin=True)
            db.add(role)
            db.flush()
        role.permissions = [permissions_by_code[item] for item in permission_codes]
        roles_by_code[code] = role

    admin = db.scalar(
        select(User)
        .options(selectinload(User.roles))
        .where(
            User.tenant_id == settings.initial_admin_tenant_id,
            User.username == settings.initial_admin_username,
        )
    )
    if admin is None:
        admin = User(
            tenant_id=settings.initial_admin_tenant_id,
            username=settings.initial_admin_username,
            display_name="系统管理员",
            password_hash=hash_password(settings.initial_admin_password),
            is_active=True,
            is_superuser=True,
        )
        db.add(admin)
        db.flush()
    admin.roles = [roles_by_code[SYSTEM_ADMIN_ROLE]]
    db.commit()


def initialize_auth(settings: Settings) -> None:
    if not settings.auto_create_tables:
        return
    create_tables()
    from app.db.session import get_session_factory

    with get_session_factory()() as db:
        seed_builtin_auth_data(db, settings)


def authenticate_user(
    db: Session, tenant_id: str, username: str, password: str
) -> User | None:
    user = db.scalar(
        select(User)
        .options(selectinload(User.roles).selectinload(Role.permissions))
        .where(User.tenant_id == tenant_id, User.username == username)
    )
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def get_role_codes(user: User) -> list[str]:
    return sorted({role.code for role in user.roles})


def get_permission_codes(user: User) -> list[str]:
    if user.is_superuser:
        return sorted({code for code, _ in BUILTIN_PERMISSIONS})
    return sorted({permission.code for role in user.roles for permission in role.permissions})


def create_user(
    db: Session,
    *,
    tenant_id: str,
    username: str,
    password: str,
    display_name: str,
    role_codes: list[str],
    is_active: bool,
) -> User:
    roles = list(db.scalars(select(Role).where(Role.code.in_(role_codes))).all())
    user = User(
        tenant_id=tenant_id,
        username=username,
        display_name=display_name or username,
        password_hash=hash_password(password),
        is_active=is_active,
        is_superuser=False,
        roles=roles,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
