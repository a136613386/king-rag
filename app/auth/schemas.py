from datetime import datetime

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)
    tenant_id: str = Field(default="default", min_length=1, max_length=64)


class PermissionOut(BaseModel):
    id: int
    code: str
    name: str

    model_config = {"from_attributes": True}


class RoleOut(BaseModel):
    id: int
    code: str
    name: str
    is_builtin: bool
    permissions: list[PermissionOut] = []

    model_config = {"from_attributes": True}


class UserOut(BaseModel):
    id: int
    tenant_id: str
    username: str
    display_name: str
    is_active: bool
    is_superuser: bool
    roles: list[RoleOut] = []

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserOut
    roles: list[str]
    permissions: list[str]


class CurrentUserResponse(BaseModel):
    user: UserOut
    role_ids: list[int]
    role_codes: list[str]
    permission_codes: list[str]
    tenant_id: str


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=6, max_length=256)
    tenant_id: str = Field(default="default", min_length=1, max_length=64)
    display_name: str = Field(default="", max_length=128)
    role_codes: list[str] = Field(default_factory=list)
    is_active: bool = True


class UpdateUserStatusRequest(BaseModel):
    is_active: bool
