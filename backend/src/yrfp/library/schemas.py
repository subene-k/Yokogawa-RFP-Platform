from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from yrfp.core.schemas import ApiModel
from yrfp.rfps.schemas import UserBrief

Approval = Literal["draft", "approved", "outdated"]


class FolderOut(ApiModel):
    path: str
    count: int  # items in this folder and all its sub-folders


class TagOut(ApiModel):
    id: str
    dimension: str
    dimension_label: str
    value: str
    source: str


class TypeOut(ApiModel):
    code: str
    name: str
    source: str


class ItemCapabilities(ApiModel):
    can_edit: bool
    can_approve: bool
    can_share: bool
    can_archive: bool


class LibraryItemOut(ApiModel):
    id: str
    name: str
    kind: str
    source: str
    folder: str | None
    filename: str | None
    file_type: str | None
    size_bytes: int | None
    domain_code: str
    is_shared: bool
    approval: str
    index_status: str
    index_error: str | None
    version_no: int
    superseded: bool
    archived: bool
    page_count: int | None
    chunk_count: int
    tags: list[TagOut]
    proposal_types: list[TypeOut]
    notes: str | None
    created_by: UserBrief | None
    created_at: datetime
    updated_at: datetime
    version: int


class VersionOut(ApiModel):
    id: str
    version_no: int
    created_at: datetime
    current: bool


class LibraryItemDetail(LibraryItemOut):
    shared_reason: str | None
    approved_by: UserBrief | None
    approved_at: datetime | None
    embedding_model: str | None
    ocr_pages: int
    body_text: str | None
    source_rfp_id: str | None
    versions: list[VersionOut]
    capabilities: ItemCapabilities


class UploadResult(ApiModel):
    items: list[LibraryItemOut]
    rejected: list[dict[str, str]]


class ItemUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    notes: str | None = Field(default=None, max_length=5000)
    folder: str | None = Field(default=None, max_length=500)
    approval: Approval | None = None
    tag_value_ids: list[str] | None = Field(default=None, max_length=50)
    proposal_types: list[str] | None = Field(default=None, max_length=20)


class ShareIn(ApiModel):
    shared: bool
    reason: str | None = Field(default=None, max_length=1000)


class SearchIn(ApiModel):
    query: str = Field(min_length=2, max_length=2000)
    domain: str | None = None
    k: int = Field(default=10, ge=1, le=30)
    approved_only: bool = False


class SearchHit(ApiModel):
    chunk_id: str
    item_id: str
    item_name: str
    page_from: int | None
    page_to: int | None
    heading: str | None
    snippet: str
    score: float
    domain_code: str
    is_shared: bool


class LibraryPageOut(ApiModel):
    item_id: str
    page_no: int
    page_count: int
    label: str | None
    text: str


class TagValueOut(ApiModel):
    id: str
    value: str
    domain_code: str | None
    is_active: bool


class DimensionOut(ApiModel):
    key: str
    label: str
    values: list[TagValueOut]


class TagValueIn(ApiModel):
    value: str = Field(min_length=1, max_length=120)
    domain: str | None = None


class TagValueUpdate(ApiModel):
    is_active: bool


class GuidelineOut(ApiModel):
    text: str
    version: int
    source: str
    updated_at: datetime | None
    updated_by: UserBrief | None
    can_edit: bool


class GuidelineIn(ApiModel):
    text: str = Field(default="", max_length=2000)
