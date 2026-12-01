"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from yrfp.models.audit import AuditEvent
from yrfp.models.documents import AiCall, DocumentPage, RfpSummary
from yrfp.models.iam import AppRole, DomainMembership, Permission, RolePermission, User, UserSession
from yrfp.models.jobs import Job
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
    "DocumentPage",
    "DomainMembership",
    "ExtractionFinding",
    "ExtractionRun",
    "ExtractionSnapshot",
    "Job",
    "Permission",
    "ProposalType",
    "ReviewAction",
    "Rfp",
    "RfpFile",
    "RfpMember",
    "RfpProposalType",
    "RfpSummary",
    "RolePermission",
    "Section",
    "SectionAssignee",
    "SectionComment",
    "SectionResponse",
    "Tenant",
    "TenantSettings",
    "User",
    "UserSession",
]
