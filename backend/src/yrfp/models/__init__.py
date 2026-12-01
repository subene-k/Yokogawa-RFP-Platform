"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from yrfp.models.audit import AuditEvent
from yrfp.models.documents import AiCall, DocumentPage, RfpSummary
from yrfp.models.iam import AppRole, DomainMembership, Permission, RolePermission, User, UserSession
from yrfp.models.jobs import Job
from yrfp.models.rfp import ProposalType, Rfp, RfpFile, RfpMember, RfpProposalType
from yrfp.models.tenancy import BusinessDomain, Tenant, TenantSettings

__all__ = [
    "AiCall",
    "AppRole",
    "AuditEvent",
    "BusinessDomain",
    "DocumentPage",
    "DomainMembership",
    "Job",
    "Permission",
    "ProposalType",
    "Rfp",
    "RfpFile",
    "RfpMember",
    "RfpProposalType",
    "RfpSummary",
    "RolePermission",
    "Tenant",
    "TenantSettings",
    "User",
    "UserSession",
]
