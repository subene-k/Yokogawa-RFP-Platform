from __future__ import annotations

from datetime import datetime

from pydantic import EmailStr, Field, field_validator

from yrfp.core.schemas import ApiModel


class DomainRef(ApiModel):
    id: str
    code: str
    name: str


class UserOut(ApiModel):
    id: str
    email: str
    display_name: str
    role: str
    role_label: str
    is_active: bool
    domains: list[DomainRef]
    last_login_at: datetime | None
    created_at: datetime
    version: int


class UserCreate(ApiModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=200)
    role: str
    domain_codes: list[str] = Field(default_factory=list)
    # Only honoured when local login is enabled (dev/test). Production users sign in via SSO.
    password: str | None = Field(default=None, max_length=256)

    @field_validator("display_name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Display name is required")
        return v


class UserUpdate(ApiModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    role: str | None = None
    is_active: bool | None = None


class UserDomainsUpdate(ApiModel):
    domain_codes: list[str]


class RoleOut(ApiModel):
    key: str
    label: str


class PermissionRow(ApiModel):
    key: str
    label: str
    category: str
    description: str | None
    yokogawa: bool
    roles: dict[str, bool]
    locked_roles: list[str]


class PermissionMatrix(ApiModel):
    roles: list[RoleOut]
    permissions: list[PermissionRow]


class PermissionToggle(ApiModel):
    role: str
    permission: str
    enabled: bool
