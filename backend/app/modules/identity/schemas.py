"""Pydantic schemas for authentication, session state, and tenant discovery."""

import uuid

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.security import validate_password_strength
from app.modules.identity.models import Role


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=200)
    tenant_slug: str = Field(min_length=2, max_length=64)
    roll_number: str | None = Field(default=None, max_length=64)
    department: str = Field(default="Computer Science", min_length=2, max_length=100)
    graduation_year: int = Field(default=2027, ge=2020, le=2035)

    @field_validator("password")
    @classmethod
    def check_password_strength(cls, value: str) -> str:
        return validate_password_strength(value)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    tenant_slug: str | None = Field(default=None, max_length=64)
    # Optional explicit active role; must be an active membership in the chosen tenant.
    role: Role | None = None


class SwitchTenantRequest(BaseModel):
    """Switch the session's active tenant and/or active role (same tenant is allowed)."""

    tenant_id: uuid.UUID
    role: Role | None = None


class TenantPublicOut(BaseModel):
    """Public college directory entry (no internal identifiers)."""

    slug: str
    name: str


class MembershipOut(BaseModel):
    tenant_id: uuid.UUID
    tenant_slug: str
    tenant_name: str
    role: Role
    status: str


class UserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_active: bool


class AuthSessionOut(BaseModel):
    user: UserOut
    active_tenant_id: uuid.UUID | None
    # Database-verified active role, or null when none is selected/valid.
    active_role: Role | None
    # Active roles the user holds in the active tenant.
    available_roles: list[Role] = Field(default_factory=list)
    # True when the user must pick one of available_roles before tenant-scoped APIs work.
    role_selection_required: bool = False
    memberships: list[MembershipOut]
