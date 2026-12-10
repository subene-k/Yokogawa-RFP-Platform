from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import Field

from yrfp.core.schemas import ApiModel
from yrfp.rfps.schemas import UserBrief

NodeRole = Literal["requirement", "informational", "instruction", "evaluation_criteria"]
RequiredLevel = Literal["mandatory", "good_to_have", "none"]
ResponseFormat = Literal["prose", "yesno", "grid", "numeric", "upload", "review"]
SectionType = Literal[
    "scope",
    "technical",
    "compliance",
    "commercial",
    "legal",
    "security",
    "quality",
    "safety",
    "delivery",
    "training",
    "support",
    "admin",
    "submission",
    "timeline",
    "pricing",
    "evidence",
    "other",
]
AssigneeRole = Literal["owner", "contributor", "reviewer"]
Preset = Literal["all", "my_open", "submitted", "approved"]


class Citation(ApiModel):
    file_id: str
    filename: str
    label: str
    page: int


class AssigneeOut(ApiModel):
    user: UserBrief
    role: str
    assigned_at: datetime


class SectionCapabilities(ApiModel):
    can_edit_details: bool
    can_assign: bool
    can_respond: bool
    can_submit: bool
    can_review: bool
    can_confirm: bool


class SectionItem(ApiModel):
    id: str
    parent_id: str | None
    path: str
    number: str | None
    depth: int
    ordinal: int
    node_kind: str
    node_role: str
    node_role_overridden: bool
    name: str
    requirement_text: str
    required_level: str | None
    response_format: str
    section_type: str
    section_type_overridden: bool
    status: str | None
    needs_reapproval: bool
    confidence: int | None
    target_date: date | None
    source: str
    citations: list[Citation]
    assignees: list[AssigneeOut]
    changed_by_extraction: bool
    previous_text: str | None
    requirement_count: int  # leaves needing a response below a group (Emplay "28 requirements")
    responses_count: int
    draft_error: str | None = None
    matched: bool = True
    # Phase 12: master section code (DES-TMS catalogue); U1 = unmapped, held for review
    master_code: str | None = None
    master_code_source: str | None = None
    master_code_reviewed: bool = False
    version: int
    updated_at: datetime


class RequirementStats(ApiModel):
    sections: int
    groups: int
    leaves: int
    requirements: int
    requirements_drafted: int
    requirements_approved: int
    instructions: int
    instructions_confirmed: int
    informational: int
    drafted_pct: int


class SnapshotOut(ApiModel):
    id: str
    created_at: datetime
    added: list[dict[str, Any]]
    changed: list[dict[str, Any]]
    removed: list[dict[str, Any]]


class ExtractionOut(ApiModel):
    status: str  # none | pending | running | ready | failed
    ai_enabled: bool
    error: str | None
    model: str | None
    provider: str | None
    stats: dict[str, Any]
    started_at: datetime | None
    finished_at: datetime | None
    open_findings: int
    snapshot: SnapshotOut | None
    can_extract: bool


class SectionList(ApiModel):
    items: list[SectionItem]
    stats: RequirementStats
    extraction: ExtractionOut
    can_manage: bool
    can_assign: bool


class SectionCreate(ApiModel):
    parent_id: str | None = None
    name: str = Field(min_length=1, max_length=300)
    requirement_text: str = Field(default="", max_length=20000)
    node_role: NodeRole = "requirement"
    required_level: RequiredLevel = "mandatory"
    response_format: ResponseFormat = "prose"
    section_type: SectionType = "other"


class SectionUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    requirement_text: str | None = Field(default=None, max_length=20000)
    node_role: NodeRole | None = None
    required_level: RequiredLevel | None = None
    response_format: ResponseFormat | None = None
    section_type: SectionType | None = None


class TargetDateIn(ApiModel):
    target_date: date | None = None


class AssignIn(ApiModel):
    user_id: str
    role: AssigneeRole


class BulkAssignIn(ApiModel):
    section_ids: list[str] = Field(min_length=1, max_length=2000)
    user_id: str
    role: AssigneeRole
    target_date: date | None = None


class BulkResult(ApiModel):
    updated: int


class ResponseIn(ApiModel):
    body: str = Field(min_length=1, max_length=100_000)
    base_version_no: int | None = Field(
        default=None, description="Version the edit started from; a newer current version returns 409."
    )


class ResponseCitationOut(ApiModel):
    paragraph: int
    label: str
    chunk_id: str | None
    item_id: str | None
    item_name: str
    page_from: int | None
    snippet: str


class ResponseOut(ApiModel):
    id: str
    version_no: int
    body: str
    origin: str
    is_current: bool
    created_by: UserBrief | None
    created_at: datetime
    # Phase 5: AI drafts
    citations: list[ResponseCitationOut] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    unsupported: list[int] = Field(default_factory=list)
    confidence: int | None = None
    model: str | None = None
    refine_instruction: str | None = None
    guideline_version: int | None = None
    dropped_citations: int = 0


class CommentIn(ApiModel):
    body: str = Field(min_length=1, max_length=10_000)
    response_id: str | None = None
    parent_comment_id: str | None = None


class CommentOut(ApiModel):
    id: str
    body: str
    author: UserBrief | None
    response_id: str | None
    parent_comment_id: str | None
    resolved_by: UserBrief | None
    resolved_at: datetime | None
    created_at: datetime


class ReviewIn(ApiModel):
    comment: str | None = Field(default=None, max_length=10_000)


class ReviewOut(ApiModel):
    id: str
    action: str
    actor: UserBrief | None
    comment: str | None
    response_id: str | None
    created_at: datetime


class AncestorOut(ApiModel):
    id: str
    path: str
    name: str


class SectionDetail(ApiModel):
    section: SectionItem
    ancestors: list[AncestorOut]
    responses: list[ResponseOut]
    comments: list[CommentOut]
    reviews: list[ReviewOut]
    capabilities: SectionCapabilities
    rfp_id: str
    rfp_title: str
    ai_enabled: bool = False


class ActivityOut(ApiModel):
    id: str
    action: str
    actor: UserBrief | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    created_at: datetime


class ExtractIn(ApiModel):
    file_ids: list[str] = Field(default_factory=list, max_length=200)


class FindingOut(ApiModel):
    id: str
    file_id: str | None
    filename: str | None
    page_no: int | None
    text: str
    status: str


class RestoreIn(ApiModel):
    section_ids: list[str] = Field(default_factory=list, max_length=2000)
