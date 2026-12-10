from __future__ import annotations

from typing import Literal

from pydantic import Field

from yrfp.core.schemas import ApiModel


class CatalogSectionOut(ApiModel):
    number: str
    title: str
    level: int
    include: str
    when: str
    triggers: list[str]
    codes: list[str]
    owners: list[str]
    source: str
    evidence: str


class MasterCodeOut(ApiModel):
    code: str
    subject: str
    group: str
    answered_in: str | None


class CatalogOut(ApiModel):
    id: str
    version: int
    name: str
    proposal_type: str
    groups: dict[str, str]
    codes: list[MasterCodeOut]
    sections: list[CatalogSectionOut]


class RuleHintOut(ApiModel):
    rule: str
    value: bool
    clause: str
    section_id: str
    quote: str


class RulesOut(ApiModel):
    deviations_allowed: bool | None
    assumptions_allowed: bool | None
    separate_commercial: bool
    buyer_structure: bool
    confirmed: bool
    hints: list[RuleHintOut]


class RulesIn(ApiModel):
    deviations_allowed: bool | None = None
    assumptions_allowed: bool | None = None
    separate_commercial: bool = False
    buyer_structure: bool = False
    confirmed: bool = True


class OutlineEntryOut(ApiModel):
    key: str
    number: str
    title: str
    level: int
    kind: str
    included: bool
    reason: str
    auto_included: bool
    overridden: bool
    owner_roles: list[str]
    owner_user_id: str | None
    owner_name: str | None
    codes: list[str]
    requirement_count: int
    trigger_clauses: list[str]
    volume: str
    variant: str | None


class ClauseOut(ApiModel):
    id: str
    clause: str
    name: str
    code: str
    reason: str | None = None


class TaggingStats(ApiModel):
    leaves: int
    tagged: int
    untagged: int
    unmapped: int
    reviewed: int


class CrossRefOut(ApiModel):
    section_id: str
    clause: str
    name: str
    outline_key: str | None
    outline_number: str | None


class ArchitectureOut(ApiModel):
    asset_id: str | None
    source_item_id: str | None
    source_name: str | None
    caption: str | None
    replaced: bool
    reviewed: bool
    reviewed_by: str | None
    flagged_names: list[str]
    checklist: list[ClauseOut]


class OutlineOut(ApiModel):
    rfp_id: str
    catalog_id: str
    catalog_version: int
    catalog_name: str
    rules: RulesOut
    entries: list[OutlineEntryOut]
    unmapped: list[ClauseOut]
    out_of_scope: list[ClauseOut]
    unplaced: list[ClauseOut]
    compliance_only: int
    tagging: TaggingStats
    cross_refs: list[CrossRefOut]
    role_owners: dict[str, str]
    architecture: ArchitectureOut
    can_edit: bool
    version: int


class SectionOverrideIn(ApiModel):
    key: str = Field(min_length=1, max_length=80)
    include: bool | None = None
    reason: str | None = Field(default=None, max_length=500)
    title: str | None = Field(default=None, max_length=300)
    owner_id: str | None = None


class BuyerChapterIn(ApiModel):
    id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=300)
    after: str | None = Field(default=None, max_length=80)
    owner_id: str | None = None


class OutlinePatch(ApiModel):
    version: int
    rules: RulesIn | None = None
    sections: list[SectionOverrideIn] | None = Field(default=None, max_length=200)
    order: list[str] | None = Field(default=None, max_length=200)
    buyer_chapters: list[BuyerChapterIn] | None = Field(default=None, max_length=50)
    cross_refs: dict[str, str | None] | None = None
    role_owners: dict[str, str | None] | None = None


class MasterCodeIn(ApiModel):
    code: str = Field(min_length=1, max_length=12)


class TagRunOut(ApiModel):
    job_id: str
    status: str


class ApplyOwnersOut(ApiModel):
    assigned: int
    skipped: int


class OutlineExportIn(ApiModel):
    variant: Literal["internal", "customer"]
    include_pdf: bool = False
    generate: bool = True  # AI drafts for 'Generated' sections (cached per section between exports)
    override_reason: str | None = Field(default=None, max_length=500)


class ArchitectureCandidate(ApiModel):
    asset_id: str
    item_id: str
    item_name: str
    caption: str | None
    heading: str | None
    score: float
    flagged_names: list[str]


class ArchitectureChoiceIn(ApiModel):
    asset_id: str | None = None
    reviewed: bool | None = None
