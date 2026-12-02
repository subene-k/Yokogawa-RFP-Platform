from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from yrfp.core.schemas import ApiModel
from yrfp.rfps.schemas import UserBrief

AiStatus = Literal[
    "fully_compliant", "partially_compliant", "non_compliant", "missing", "requires_manual_check", "not_applicable"
]


class VocabularyCode(ApiModel):
    code: str = Field(min_length=1, max_length=16)
    label: str = Field(default="", max_length=80)
    canonical: str


class VocabularyOut(ApiModel):
    id: str
    name: str
    description: str | None
    domain_code: str | None
    codes: list[VocabularyCode]
    is_default: bool
    is_active: bool
    is_system: bool


class VocabularyIn(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    domain: str | None = None  # None = usable in every domain
    codes: list[VocabularyCode] = Field(min_length=1, max_length=40)
    is_default: bool = False


class VocabularyPatch(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    codes: list[VocabularyCode] | None = Field(default=None, min_length=1, max_length=40)
    is_default: bool | None = None
    is_active: bool | None = None


class CanonicalOut(ApiModel):
    key: str
    label: str


class EvidenceOut(ApiModel):
    id: str
    kind: Literal["library_item", "file"]
    library_item_id: str | None
    name: str
    approval: str | None  # library item approval (draft / approved / outdated)
    unavailable: bool  # library item archived or no longer visible
    filename: str | None
    size_bytes: int | None
    note: str | None
    added_by: UserBrief | None
    added_at: datetime


class EvidenceLinkIn(ApiModel):
    library_item_id: str
    note: str | None = Field(default=None, max_length=500)


class EvidenceRequiredIn(ApiModel):
    required: bool | None  # None = automatic


class SectionEvidenceOut(ApiModel):
    section_id: str
    required: bool
    required_auto: bool
    can_edit: bool
    items: list[EvidenceOut]


class EvidenceSummaryRow(ApiModel):
    section_id: str
    path: str
    name: str
    required_level: str | None
    required: bool
    count: int
    items: list[EvidenceOut]


class EvidenceSummary(ApiModel):
    total_links: int
    required: int
    missing: int
    rows: list[EvidenceSummaryRow]


class VerdictOut(ApiModel):
    ai_status: AiStatus
    risk: Literal["high", "medium", "low"]
    reason: str
    suggested_fix: str
    suggested_code: str | None
    suggested_remark: str | None
    downgraded: bool
    model: str | None
    assessed_at: datetime
    stale: bool


class RowCapabilities(ApiModel):
    can_edit: bool
    can_verify: bool
    can_skip: bool
    can_assess: bool


class ComplianceRowOut(ApiModel):
    section_id: str
    path: str
    number: str | None
    name: str
    requirement_text: str
    required_level: str | None
    section_type: str
    has_response: bool
    response_version: int | None
    response_excerpt: str | None
    verdict: VerdictOut | None
    skipped: bool
    code: str | None
    code_label: str | None
    canonical: str | None
    remark: str | None
    impact: str | None
    code_source: str | None
    set_by: UserBrief | None
    set_at: datetime | None
    verification: Literal["pending_verification", "verified", "rejected"]
    verified_by: UserBrief | None
    verified_at: datetime | None
    verification_comment: str | None
    changed_since_verification: bool
    evidence_required: bool
    evidence_count: int
    capabilities: RowCapabilities


class ComplianceStats(ApiModel):
    total: int
    assessed: int
    assessable: int
    score: float | None
    fully: int
    partially: int
    non_compliant: int
    missing: int
    manual: int
    not_applicable: int
    not_assessed: int
    skipped: int
    high_risk: int
    stale: int
    with_code: int
    verified: int
    pending_verification: int
    rejected: int
    missing_evidence: int
    codes: dict[str, int]


class RunOut(ApiModel):
    id: str
    status: str
    scope: str
    total: int
    done: int
    failed: int
    override_reason: str | None
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class GateOut(ApiModel):
    ready: bool
    unanswered: int


class ComplianceOut(ApiModel):
    rfp_id: str
    vocabulary: VocabularyOut
    vocabularies: list[VocabularyOut]
    canonical: list[CanonicalOut]
    gate: GateOut
    can_run: bool
    can_override: bool
    can_change_vocabulary: bool
    ai_enabled: bool
    run: RunOut | None
    stats: ComplianceStats
    rows: list[ComplianceRowOut]


class SectionComplianceOut(ApiModel):
    row: ComplianceRowOut
    vocabulary: VocabularyOut
    ai_enabled: bool
    running: bool  # an assessment is running for this RFP


class AssessIn(ApiModel):
    override_reason: str | None = Field(default=None, max_length=500)


class RowPatch(ApiModel):
    code: str | None = None
    remark: str | None = Field(default=None, max_length=4000)
    impact: str | None = Field(default=None, max_length=500)
    skipped: bool | None = None
    accept_suggestion: bool = False
    clear_code: bool = False


class VerifyIn(ApiModel):
    decision: Literal["verified", "rejected"]
    comment: str | None = Field(default=None, max_length=500)


class VocabularyChoiceIn(ApiModel):
    vocabulary_id: str
