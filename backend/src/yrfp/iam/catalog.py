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
