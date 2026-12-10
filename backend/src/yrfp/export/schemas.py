"""API schemas for export templates and exports (Phase 9)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from yrfp.core.schemas import ApiModel
from yrfp.rfps.schemas import UserBrief

FillMode = Literal["synthesise", "keep", "placeholders_only", "responses"]
Binding = Literal[
    "rfp.title",
    "rfp.customer",
    "rfp.reference_number",
    "rfp.vertical",
    "rfp.due_date",
    "rfp.owner",
    "rfp.domain",
    "today",
    "actor.name",
    "export.version",
    "ask",
    "constant",
    "remove",
]


class DomainRef(ApiModel):
    id: str
    code: str
    name: str


class TemplateIn(ApiModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    business_domain: str = Field(min_length=1, max_length=16, description="Domain code (RSBM or DES)")
    proposal_type_codes: list[str] = Field(default_factory=list, max_length=20)
    is_shared: bool = False
    depth: int = Field(default=1, ge=1, le=3, description="Manifest depth: 1 = chapters, 2 = + sub-chapters")


class TemplatePatch(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    proposal_type_codes: list[str] | None = Field(default=None, max_length=20)
    is_shared: bool | None = None


class TemplateOut(ApiModel):
    id: str
    family_id: str
    version_no: int
    name: str
    description: str | None
    domain: DomainRef
    is_shared: bool
    proposal_type_codes: list[str]
    filename: str
    size_bytes: int
    sha256: str
    status: Literal["needs_review", "ready", "failed", "unsupported"]
    analysis_error: str | None
    archetype: str
    sections: int
    placeholders: int
    warnings: list[str]
    is_active: bool
    is_default: bool
    created_at: datetime
    created_by: UserBrief | None
    accepted_at: datetime | None
    accepted_by: UserBrief | None
    archived_at: datetime | None
    version: int
    can_manage: bool


class TemplateSectionOut(ApiModel):
    id: str
    ordinal: int
    heading_text: str
    heading_level: int
    style_name: str | None
    body_chars: int
    subheadings: list[str]
    guidance: str
    guidance_source: Literal["title", "ai", "human"]
    fill_mode: FillMode
    is_optional: bool
    is_excluded: bool
    requirement_types: list[str]
    edited: bool


class TemplatePlaceholderOut(ApiModel):
    id: str
    token: str
    label: str
    binding: Binding
    constant_value: str | None
    occurrences: int


class BoilerplateItem(ApiModel):
    text: str = Field(max_length=500)
    reason: str = Field(default="", max_length=200)
    strip: bool = True


class TemplateSettings(ApiModel):
    chapter_title: str = Field(default="Response to Customer Requirements", min_length=1, max_length=200)
    # False = no requirement-by-requirement chapter (narrative proposals such as TLS-22-03-050); the approved
    # answers still feed the chapters written from answers.
    include_responses: bool = True
    include_requirement_text: bool = True
    include_compliance: bool = False
    update_toc: bool = True
    depth: int = Field(default=1, ge=1, le=3)  # 1 = chapters only, 2 = chapters and sub-chapters


class ManifestOut(ApiModel):
    template: TemplateOut
    sections: list[TemplateSectionOut]
    placeholders: list[TemplatePlaceholderOut]
    boilerplate: list[BoilerplateItem]
    settings: TemplateSettings
    bindings: dict[str, str]
    requirement_types: list[str]
    styles: dict[str, Any]


class SectionEdit(ApiModel):
    id: str
    guidance: str | None = Field(default=None, max_length=2000)
    fill_mode: FillMode | None = None
    is_optional: bool | None = None
    is_excluded: bool | None = None
    requirement_types: list[str] | None = Field(default=None, max_length=20)


class PlaceholderEdit(ApiModel):
    id: str
    binding: Binding
    constant_value: str | None = Field(default=None, max_length=500)


class ManifestIn(ApiModel):
    version: int
    sections: list[SectionEdit] = Field(default_factory=list, max_length=200)
    placeholders: list[PlaceholderEdit] = Field(default_factory=list, max_length=200)
    boilerplate: list[BoilerplateItem] | None = Field(default=None, max_length=500)
    settings: TemplateSettings | None = None
    accept: bool = False


class OutlineItem(ApiModel):
    type: Literal["heading", "p", "table"]
    level: int | None = None
    text: str | None = None
    rows: list[list[str]] | None = None


# ------------------------------------------------------------------------------------------------ exports


class CheckItem(ApiModel):
    section_id: str
    path: str
    name: str


class ReadinessCheck(ApiModel):
    key: str
    label: str
    count: int
    blocking: bool
    items: list[CheckItem]


class PlaceholderValue(ApiModel):
    token: str
    label: str
    binding: str
    value: str | None
    needs_value: bool


class ReadinessOut(ApiModel):
    kind: Literal["proposal", "questionnaire"]
    template_id: str | None
    file_id: str | None
    ready: bool
    hard_block: str | None
    checks: list[ReadinessCheck]
    placeholders: list[PlaceholderValue]
    warnings: list[str]
    can_export: bool
    can_override: bool
    ai_enabled: bool


class OverrideIn(ApiModel):
    reason: str = Field(min_length=10, max_length=2000)


class ExportIn(ApiModel):
    kind: Literal["proposal", "questionnaire"] = "proposal"
    template_id: str | None = None
    file_id: str | None = None
    include_pdf: bool = True
    include_compliance: bool | None = None
    include_requirement_text: bool | None = None
    include_responses: bool | None = None  # None = the template's setting
    values: dict[str, str] = Field(default_factory=dict, max_length=100)
    override: OverrideIn | None = None


class TemplateOption(ApiModel):
    id: str
    name: str
    version_no: int
    domain_code: str
    is_shared: bool
    is_default: bool
    proposal_type_codes: list[str]
    suggested: bool


class QuestionnaireOption(ApiModel):
    file_id: str
    filename: str
    requirements: int


class ExportOptionsOut(ApiModel):
    templates: list[TemplateOption]
    questionnaires: list[QuestionnaireOption]
    can_export: bool
    can_override: bool
    pdf_available: bool


class ExportOut(ApiModel):
    id: str
    rfp_id: str
    kind: Literal["proposal", "questionnaire"]
    version_no: int
    status: Literal["queued", "rendering", "ready", "failed"]
    pdf_status: Literal["none", "pending", "ready", "failed", "unavailable"]
    template_id: str | None
    template_name: str | None
    template_version_no: int | None
    template_sha256: str | None
    source_file_id: str | None
    options: dict[str, Any]
    validation: dict[str, Any]
    override_reason: str | None
    override_by: UserBrief | None
    stats: dict[str, Any]
    error: str | None
    output_sha256: str | None
    published_item_id: str | None
    created_at: datetime
    created_by: UserBrief | None
    finished_at: datetime | None
    downloads: list[Literal["docx", "pdf", "xlsx"]]


class PublishIn(ApiModel):
    name: str | None = Field(default=None, max_length=300)
