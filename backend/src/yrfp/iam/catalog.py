"""Roles, permissions and default matrix.

Emplay's matrix (verified live 1 Dec 2026) has four role columns admin / creator / contributor / approver,
shown as Admin / Manager / Team Member / Approver, and eight permissions. We keep those keys and values
and add Yokogawa permissions (marked ``yokogawa=True``) needed by later phases. See
docs/USER_ROLES_PERMISSIONS.md.
"""

from __future__ import annotations

from dataclasses import dataclass

ROLE_ADMIN = "admin"
ROLE_MANAGER = "manager"
ROLE_TEAM_MEMBER = "team_member"
ROLE_APPROVER = "approver"

ROLES: list[tuple[str, str]] = [
    (ROLE_ADMIN, "Admin"),
    (ROLE_MANAGER, "Manager"),
    (ROLE_TEAM_MEMBER, "Team Member"),
    (ROLE_APPROVER, "Approver"),
]


@dataclass(frozen=True)
class PermissionDef:
    key: str
    label: str
    category: str
    defaults: frozenset[str]
    description: str = ""
    yokogawa: bool = False


A, M, T, P = ROLE_ADMIN, ROLE_MANAGER, ROLE_TEAM_MEMBER, ROLE_APPROVER

PERMISSIONS: list[PermissionDef] = [
    # --- Emplay permissions (live values) ---
    PermissionDef("create_rfp", "Create RFP", "rfp", frozenset({A, M})),
    PermissionDef("edit_sections", "Edit Sections", "rfp", frozenset({A, M, T})),
    PermissionDef("submit_for_review", "Submit for Review", "rfp", frozenset({A, M, T})),
    PermissionDef("approve_rfp", "Approve RFP", "rfp", frozenset({A, P})),
    PermissionDef("assign_sections", "Assign Sections", "rfp", frozenset({A, M})),
    PermissionDef("view_analytics", "View Analytics", "analytics", frozenset({A, M})),
    PermissionDef("manage_users", "Manage Users", "admin", frozenset({A})),
    PermissionDef("export_rfp", "Export RFP", "rfp", frozenset({A, M, P})),
    # --- Yokogawa additions ---
    PermissionDef(
        "manage_settings",
        "Manage Tenant Settings",
        "admin",
        frozenset({A}),
        "Tenant settings, eval instructions, tag vocabulary",
        yokogawa=True,
    ),
    PermissionDef("manage_templates", "Manage Export Templates", "admin", frozenset({A}), yokogawa=True),
    PermissionDef("manage_library", "Manage Content Library", "library", frozenset({A, M}), yokogawa=True),
    PermissionDef(
        "share_library_content",
        "Share Content Across Domains",
        "library",
        frozenset({A}),
        "Mark library items or templates as SHARED between RSBM and DES",
        yokogawa=True,
    ),
    PermissionDef(
        "override_export_validation",
        "Override Export Validation",
        "rfp",
        frozenset({A}),
        "Export despite blocking validation issues (reason required, audited)",
        yokogawa=True,
    ),
    PermissionDef("view_audit", "View Audit Log", "admin", frozenset({A}), yokogawa=True),
    PermissionDef(
        "run_compliance",
        "Run Compliance Assessment",
        "rfp",
        frozenset({A, M, P}),
        "Run the AI compliance assessment and skip rows (RFP owners can always do this on their own RFPs)",
        yokogawa=True,
    ),
    PermissionDef(
        "verify_compliance",
        "Verify Compliance Statements",
        "rfp",
        frozenset({M, T, P}),
        "Verify customer-facing compliance codes as a reviewer (never a row you set yourself)",
        yokogawa=True,
    ),
    PermissionDef(
        "use_chat",
        "Chat on RFP",
        "rfp",
        frozenset({A, M, T, P}),
        "Ask questions about RFPs you can open (answers from the tender and your domains' approved library)",
        yokogawa=True,
    ),
    PermissionDef(
        "view_all_chat_threads",
        "View Others' Chat Threads",
        "rfp",
        frozenset(),
        "Read (not write in) other users' chats on RFPs you can open; off by default for privacy",
        yokogawa=True,
    ),
    PermissionDef(
        "view_all_rfps",
        "View All RFPs in My Domains",
        "rfp",
        frozenset({A, M, P}),
        "Without it, users see only RFPs where they are on the team",
        yokogawa=True,
    ),
    PermissionDef(
        "manage_rfps",
        "Manage Any RFP in My Domains",
        "rfp",
        frozenset({A, M}),
        "Edit, archive and manage files and team of any RFP (RFP owners can always manage their own)",
        yokogawa=True,
    ),
]

PERMISSION_KEYS = frozenset(p.key for p in PERMISSIONS)

# Permissions that must always stay enabled for Admin, to prevent locking everyone out.
ADMIN_LOCKED_PERMISSIONS = frozenset({"manage_users", "manage_settings"})

DOMAINS: list[tuple[str, str, str]] = [
    ("RSBM", "RSBM", "Control and safety systems (DCS / SIS) proposals"),
    ("DES", "DES", "Terminal management, blending and supply-chain solution proposals"),
]


# Proposal (report) types. Code, name, domain code, description, AI context. Admins can rename, describe or
# deactivate them; new types can be added per tenant. The AI context is sent with every AI task for RFPs of that
# type, so drafting and extraction use the right domain vocabulary and knowledge.
PROPOSAL_TYPES: list[tuple[str, str, str, str, str]] = [
    (
        "DES-BLENDING",
        "DES - Blending",
        "DES",
        "On-line / in-line blending automation proposals (AMB- references).",
        "Yokogawa DES on-line blending solutions (AMB- proposal family): in-line and batch blending of gasoline, "
        "diesel and other fuels; blend order management, ratio control and Blend Property Control on CENTUM VP; "
        "on-line analysers; recipes, product specifications, component data and giveaway optimisation; "
        "integration with tank farm and laboratory systems. Proposals are either a full proposal (executive "
        "summary, technical overview, proposed system, scope of supply, project execution, commercial) or a short "
        "quotation letter.",
    ),
    (
        "DES-TMS",
        "DES - TMS",
        "DES",
        "Terminal management / terminal automation proposals (TLS- references).",
        "Yokogawa DES terminal management (TMS = Terminal Management System, not D365 Transportation Management) "
        "and terminal automation (TAS / TLSVP, TLS- proposal family): truck, rail, pipeline and jetty loading; "
        "bay allocation, weighbridges, RFID and ANPR gates, seal tracking, bills of lading; inventory and "
        "movement monitoring (VisaOM); ERP integration; ISA-95 architecture and IEC 62443 security zones. "
        "Proposals use the TLS template with module chapters (master data, order, terminal operation, inventory, "
        "system integration, documents, reports, security, audit trail, user interface).",
    ),
    (
        "RSBM",
        "RSBM",
        "RSBM",
        "Process control and safety system proposals.",
        "Yokogawa RSBM: process control and safety systems - DCS (CENTUM VP), SIS (ProSafe-RS), fire and gas, "
        "integrated control and safety systems; engineering, FAT/SAT, installation, commissioning and lifecycle "
        "services; compliance with IEC 61508/61511 and IEC 62443.",
    ),
]


# Content Library tag vocabulary (Emplay Tag Vocabulary, adapted for Yokogawa; Phase 5). Each value is either for
# every domain (None) or one domain. Auto-tagging may only pick from these values; admins can add or deactivate.
TAG_VOCABULARY: list[tuple[str, str, list[tuple[str, str | None]]]] = [
    (
        "content_type",
        "Content type",
        [
            ("Proposal", None),
            ("RFP Response", None),
            ("Technical Specification", None),
            ("General Specification (GS)", None),
            ("Product Brochure", None),
            ("Datasheet", None),
            ("Certificate", None),
            ("Company Profile", None),
            ("Reference List", None),
            ("CV", None),
            ("Boilerplate Chapter", None),
            ("Template", None),
            ("FAQ", None),
        ],
    ),
    (
        "industry",
        "Industry",
        [
            ("Oil & Gas", None),
            ("Refining", None),
            ("Petrochemicals", None),
            ("Chemicals", None),
            ("Power", None),
            ("LNG", None),
            ("Terminals & Storage", None),
            ("Water", None),
            ("Pharmaceuticals", None),
        ],
    ),
    (
        "product",
        "Product / solution",
        [
            ("CENTUM VP", "RSBM"),
            ("ProSafe-RS", "RSBM"),
            ("Exaquantum", "RSBM"),
            ("Terminal Management System", "DES"),
            ("Terminal Automation System", "DES"),
            ("On-line Blending", "DES"),
            ("Tank Gauging", "DES"),
        ],
    ),
    ("outcome", "Outcome", [("Won", None), ("Lost", None), ("No decision", None)]),
    ("region", "Region", [("Middle East", None), ("Asia Pacific", None), ("Europe", None), ("Americas", None)]),
]


# Compliance vocabularies (Phase 6, BR-060): Yokogawa house Table of Compliance per domain. Each code maps to one
# internal canonical status. Admins add customer vocabularies (e.g. MODEC "In Compliance / Noted / Deviation ...").
# "Noted" counts as "comply with clarification" until Yokogawa decides otherwise (Q-18).
COMPLIANCE_VOCABULARIES: list[tuple[str, str, str, list[tuple[str, str, str]]]] = [
    (
        "YEA Table of Compliance (DES)",
        "DES",
        "Yokogawa house codes used in DES tables of compliance.",
        [
            ("C", "Comply", "comply"),
            ("CC", "Comply with Comments", "comply_with_clarification"),
            ("N", "Noted & Understood", "comply_with_clarification"),
            ("E", "Enhancement", "enhancement"),
            ("A", "Alternate", "alternative"),
            ("V", "Variation", "deviation"),
            ("na", "Not Applicable", "not_applicable"),
        ],
    ),
    (
        "YEA Table of Compliance (RSBM)",
        "RSBM",
        "Yokogawa house codes used in RSBM tables of compliance.",
        [
            ("C", "Comply", "comply"),
            ("N", "Noted", "comply_with_clarification"),
            ("E", "Enhancement", "enhancement"),
            ("A", "Alternate", "alternative"),
            ("V", "Variation", "deviation"),
        ],
    ),
]
