from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from yrfp.core.schemas import ApiModel

TenderType = Literal["RFP", "RFQ", "RFI", "Tender", "EOI", "Budgetary", "Other"]
MemberRole = Literal["owner", "contributor", "reviewer"]
FileRole = Literal["main", "tender_file", "knowledge_base", "reference_only"]
AddableFileRole = Literal["tender_file", "knowledge_base", "reference_only"]
Outcome = Literal["won", "lost", "no_decision"]


def _blank_to_none(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


class RfpCreate(ApiModel):
    title: str = Field(min_length=1, max_length=300)
    proposal_types: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="Proposal type codes, e.g. DES-BLENDING, DES-TMS, RSBM. One or more; may span domains.",
    )
    business_domain: str | None = Field(
        default=None,
        min_length=1,
        max_length=16,
        description="Lead domain code (RSBM or DES). Optional when proposal types are given (Phase 2 clients).",
    )
    customer: str | None = Field(default=None, max_length=300)
    vertical: str | None = Field(default=None, max_length=120)
    reference_number: str | None = Field(default=None, max_length=120)
    tender_type: TenderType | None = None
    brief: str | None = Field(default=None, max_length=10_000)
    due_at: datetime | None = None
    owner_id: str | None = Field(default=None, description="Defaults to the creator")
    main_file_index: int = Field(default=0, ge=0, description="Which uploaded file is the main document")
    include_in_extraction: list[int] = Field(default_factory=list, description="Indexes of supporting files to extract")

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Title is required")
        return v

    _norm = field_validator("customer", "vertical", "reference_number", "brief")(_blank_to_none)

    @model_validator(mode="after")
    def _types_or_domain(self) -> RfpCreate:
        if not self.proposal_types and not self.business_domain:
            raise ValueError("Select at least one proposal type")
        return self


class RfpUpdate(ApiModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    customer: str | None = Field(default=None, max_length=300)
    vertical: str | None = Field(default=None, max_length=120)
    reference_number: str | None = Field(default=None, max_length=120)
    tender_type: TenderType | None = None
    brief: str | None = Field(default=None, max_length=10_000)
    due_at: datetime | None = None
    owner_id: str | None = None
    proposal_types: list[str] | None = Field(default=None, min_length=1, max_length=20)

    _norm = field_validator("customer", "vertical", "reference_number", "brief")(_blank_to_none)


class DomainBrief(ApiModel):
    id: str
    code: str
    name: str


class ProposalTypeBrief(ApiModel):
    id: str
    code: str
    name: str
    domain_code: str


class ProposalTypeOut(ProposalTypeBrief):
    description: str | None
    ai_context: str | None
    sort_order: int
    is_active: bool


class ProposalTypeCreate(ApiModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=120)
    domain_code: str = Field(min_length=1, max_length=16)
    description: str | None = Field(default=None, max_length=2000)
    ai_context: str | None = Field(default=None, max_length=4000)
    sort_order: int = Field(default=100, ge=0, le=10_000)


class ProposalTypeUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    ai_context: str | None = Field(default=None, max_length=4000)
    sort_order: int | None = Field(default=None, ge=0, le=10_000)
    is_active: bool | None = None


class UserBrief(ApiModel):
    id: str
    display_name: str
    email: str


class RfpCapabilities(ApiModel):
    can_edit: bool
    can_manage_files: bool
    can_manage_team: bool
    can_archive: bool
    can_transition: list[str]
    can_record_outcome: bool


class RfpListItem(ApiModel):
    id: str
    title: str
    customer: str | None
    reference_number: str | None
    status: str
    outcome: str | None
    due_at: datetime | None
    domain: DomainBrief  # lead domain
    domains: list[DomainBrief]  # every domain the RFP is visible in
    proposal_types: list[ProposalTypeBrief]
    owner: UserBrief
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    file_count: int


class RfpFileOut(ApiModel):
    id: str
    role: str
    filename: str
    file_type: str
    content_type: str
    size_bytes: int
    sha256: str
    scan_status: str
    include_in_extraction: bool
    note: str | None
    superseded_at: datetime | None
    uploaded_by_name: str | None
    created_at: datetime
    downloadable: bool
    # Phase 3: processing
    parent_file_id: str | None = None
    parse_status: str = "pending"
    parse_error: str | None = None
    page_count: int | None = None
    ocr_pages: int = 0
    flags: dict[str, Any] = Field(default_factory=dict)
    explainer: str | None = None
    explainer_source: str | None = None
    explainer_confirmed: bool = False


class MemberOut(ApiModel):
    user: UserBrief
    role: str
    added_at: datetime


class RfpDetail(RfpListItem):
    vertical: str | None
    tender_type: str | None
    brief: str | None
    outcome_reason: str | None
    outcome_reason_code: str | None = None
    outcome_competitor: str | None = None
    outcome_price_position: str | None = None
    submitted_at: datetime | None
    version: int
    members: list[MemberOut]
    files: list[RfpFileOut]
    capabilities: RfpCapabilities


class FileRejection(ApiModel):
    filename: str
    reason: str


class RfpCreateResult(ApiModel):
    rfp: RfpDetail
    rejected_files: list[FileRejection]


class FilesAddResult(ApiModel):
    files: list[RfpFileOut]
    rejected_files: list[FileRejection]


class FileUpdate(ApiModel):
    role: AddableFileRole | None = None
    include_in_extraction: bool | None = None
    note: str | None = Field(default=None, max_length=2000)
    superseded: bool | None = None
    explainer: str | None = Field(default=None, max_length=2000)  # human edit of the explainer
    confirm_explainer: bool | None = None  # accept the AI draft as-is


class MemberAdd(ApiModel):
    user_id: str
    role: Literal["contributor", "reviewer"]


class TransitionRequest(ApiModel):
    to: str


class OutcomeRequest(ApiModel):
    outcome: Outcome
    reason: str | None = Field(default=None, max_length=4000)
    # Phase 10 (M15): structured details for win-loss analysis.
    reason_code: (
        Literal["price", "technical_fit", "compliance_gap", "delivery_time", "references_experience",
                "relationship_incumbent", "local_content", "scope_cancelled", "other"] | None
    ) = None  # fmt: skip
    competitor: str | None = Field(default=None, max_length=200)
    price_position: Literal["lower", "similar", "higher", "unknown"] | None = None


class AssignableUser(ApiModel):
    id: str
    display_name: str
    email: str
    role: str
