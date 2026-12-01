from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query

from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession, require_permission
from yrfp.core.errors import AppError
from yrfp.core.schemas import Page
from yrfp.iam import service
from yrfp.iam.schemas import (
    PermissionMatrix,
    PermissionToggle,
    RoleOut,
    UserCreate,
    UserDomainsUpdate,
    UserOut,
    UserUpdate,
)

router = APIRouter(tags=["users"], dependencies=[Depends(require_permission("manage_users"))])


def _if_match(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.strip().strip('"'))
    except ValueError as exc:
        raise AppError("If-Match must be the record version number.", code="bad_if_match") from exc


@router.get("/users", response_model=Page[UserOut])
def list_users(
    principal: CurrentPrincipal,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=200)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, alias="pageSize")] = 10,
) -> Page[UserOut]:
    items, total = service.list_users(db, principal, q=q, page=page, page_size=page_size)
    return Page[UserOut](items=items, total=total, page=page, page_size=page_size)


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> UserOut:
    return service.create_user(db, principal, body, settings)


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> UserOut:
    return service.user_out(db, service.get_user(db, principal, user_id))


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    principal: CurrentPrincipal,
    db: DbSession,
    if_match: Annotated[str | None, Header()] = None,
) -> UserOut:
    return service.update_user(db, principal, user_id, body, _if_match(if_match))


@router.put("/users/{user_id}/domains", response_model=UserOut)
def set_user_domains(
    user_id: uuid.UUID, body: UserDomainsUpdate, principal: CurrentPrincipal, db: DbSession
) -> UserOut:
    return service.set_user_domains(db, principal, user_id, body.domain_codes)


@router.get("/roles", response_model=list[RoleOut])
def list_roles(principal: CurrentPrincipal, db: DbSession) -> list[RoleOut]:
    return service.list_roles(db, principal.tenant_id)


@router.get("/permissions", response_model=PermissionMatrix)
def get_permissions(principal: CurrentPrincipal, db: DbSession) -> PermissionMatrix:
    return service.permission_matrix(db, principal.tenant_id)


@router.put("/permissions", response_model=PermissionMatrix)
def set_permission(body: PermissionToggle, principal: CurrentPrincipal, db: DbSession) -> PermissionMatrix:
    return service.set_permission(db, principal, body.role, body.permission, body.enabled)
