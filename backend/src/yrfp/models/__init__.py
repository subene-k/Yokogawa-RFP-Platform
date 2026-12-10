"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from yrfp.models.audit import AuditEvent
from yrfp.models.chat import ChatMessage, ChatThread
from yrfp.models.collab import DueReminder, Notification, NotificationPreference
from yrfp.models.compliance import (
    ComplianceRow,
    ComplianceRun,
    ComplianceVerdict,
    ComplianceVocabulary,
    RfpCompliance,
    SectionEvidence,
)
from yrfp.models.documents import AiCall, DocumentPage, RfpSummary
from yrfp.models.evaluation import EvalCriteriaSet, EvalCriterion, EvalPillar, RfpScorecard
from yrfp.models.export import Export, ExportTemplate, TemplatePlaceholder, TemplateSection
from yrfp.models.iam import AppRole, DomainMembership, Permission, RolePermission, User, UserSession
from yrfp.models.jobs import Job
from yrfp.models.library import (
    DomainGuideline,
    DraftRun,
    LibraryChunk,
    LibraryItem,
    LibraryItemProposalType,
    LibraryItemTag,
    LibraryPage,
    ResponseCitation,
    RfpGuideline,
    TagDimension,
    TagValue,
)
from yrfp.models.outline import LibraryAsset, ProposalOutline
from yrfp.models.requirements import (
    ExtractionFinding,
    ExtractionRun,
    ExtractionSnapshot,
    ReviewAction,
    Section,
    SectionAssignee,
    SectionComment,
    SectionResponse,
)
from yrfp.models.rfp import ProposalType, Rfp, RfpFile, RfpMember, RfpProposalType
from yrfp.models.tenancy import BusinessDomain, Tenant, TenantSettings

__all__ = [
    "AiCall",
    "AppRole",
    "AuditEvent",
    "BusinessDomain",
    "ChatMessage",
    "ChatThread",
    "ComplianceRow",
    "ComplianceRun",
    "ComplianceVerdict",
    "ComplianceVocabulary",
    "DocumentPage",
    "DomainGuideline",
    "DomainMembership",
    "DraftRun",
    "DueReminder",
    "EvalCriteriaSet",
    "EvalCriterion",
    "EvalPillar",
    "Export",
    "ExportTemplate",
    "ExtractionFinding",
    "ExtractionRun",
    "ExtractionSnapshot",
    "Job",
    "LibraryAsset",
    "LibraryChunk",
    "LibraryItem",
    "LibraryItemProposalType",
    "LibraryItemTag",
    "LibraryPage",
    "Notification",
    "NotificationPreference",
    "Permission",
    "ProposalOutline",
    "ProposalType",
    "ResponseCitation",
    "ReviewAction",
    "Rfp",
    "RfpCompliance",
    "RfpFile",
    "RfpGuideline",
    "RfpMember",
    "RfpProposalType",
    "RfpScorecard",
    "RfpSummary",
    "RolePermission",
    "Section",
    "SectionAssignee",
    "SectionComment",
    "SectionEvidence",
    "SectionResponse",
    "TagDimension",
    "TagValue",
    "TemplatePlaceholder",
    "TemplateSection",
    "Tenant",
    "TenantSettings",
    "User",
    "UserSession",
]
