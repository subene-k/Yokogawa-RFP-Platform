# User Roles and Permissions (Phase 0)

| Item | Value |
|---|---|
| Project | Yokogawa AI RFP Management Platform |
| Document status | Phase 0 discovery draft. Section 1 describes Emplay as observed; sections 2 onward are **proposals pending Phase 0 approval** |
| Date | 1 Dec 2026 |
| Companion document | `EMPLAY_FUNCTIONAL_ANALYSIS.md` (evidence labels and gap IDs G-xx) |

Evidence labels: **[L]** verified live 1 Dec 2026 · **[S]** snapshot 21 Oct 2026 · **[B]** bundle-only, unverified UI · **[I]** inferred.

---

## 1. Emplay's actual model

Emplay has **two independent layers**: a global app role with an editable permission matrix, and a per-section assignment role. There is **no business-domain layer** [L].

### 1.1 App roles

| Display name | Internal key | Observed holders | Evidence |
|---|---|---|---|
| Admin | `admin` | Yes (logged-in account; several users) | [L] |
| Manager | `creator` | Yes (snapshot: 4 of 9 users) | [S] |
| Team Member | `contributor` | Yes (snapshot: 2 of 9 users) | [S] |
| Approver | `approver` | **No user holds it** | [L]/[S] |

Self-registered users "land in the workspace as a Manager" [B].

### 1.2 Permission matrix (8 permissions, observed live values)

"Default permissions auto-mapped by role. Override as needed." Editable by Admin [L]/[S].

| Permission | Admin | Manager | Team Member | Approver |
|---|---|---|---|---|
| Create RFP | on | on | off | off |
| Edit Sections | on | on | on | off |
| Submit for Review | on | on | on | off |
| Approve RFP | on | **off** | off | on |
| Assign Sections | on | on | off | off |
| View Analytics | on | on | off | off |
| Manage Users | on | off | off | off |
| Export RFP | on | on | off | on |

Source: [L] (live values 1100 / 1110 / 1110 / 1001 / 1100 / 1100 / 1000 / 1101 in column order admin, creator, contributor, approver); identical in [S].

### 1.3 Section roles

| Role | Meaning (as observed) | Evidence |
|---|---|---|
| Owner | Accountable for the section; needed for bulk assign | [L] role, [B] rule |
| Reviewer | Can approve per the rule text below | [L] role, [B] rule |
| Contributor | Works on the section | [L] |

- Assigned in the section page: "Add user" with role select Contributor / Reviewer / Owner; "Assign me: Owner · Reviewer · Contributor" [L].
- **RFP creator is the default Owner of every section** [L] ("Every section defaults to the RFP creator as owner").
- **Owner replace rule:** adding an Owner replaces the existing owner (`replaceExisting: role === "owner"`) [B]. So a section has at most one Owner.
- Bulk assign requires owner permission on every selected section [B].
- **Bulk-approve rule text:** "Approval requires Admin, Manager, section Owner, or Reviewer" [B].

### 1.4 Route guards [B]

| Guard | Protects |
|---|---|
| `view_rfps` | Home |
| `view_analytics` | Usage and Impact; Dashboard group visibility |
| `view_win_loss` | Win-Loss Analysis |
| `view_opportunities` | Opportunity Finder |
| `manage_users` | Manage Users, Export Templates, RFP Eval Instructions, Tenant Settings, Tag Vocabulary, Tender Sources, API usage; RFP Settings group visibility |

Other role-specific statements [B]: compliance assessment run is "Admin / Manager only. Contributors and reviewers can view results"; Export Templates "managed by tenant administrators"; Library flush "(admin)"; Knowledge-base asset added to Content Library "if you are an Admin". Server-side enforcement of any of these was **not verified**.

### 1.5 Observed conflicts

| ID | Conflict | Effect |
|---|---|---|
| R-G1 | Matrix: Manager "Approve RFP" off; rule text: Manager may approve | Unclear whether "Approve RFP" means RFP sign-off or section approval (G-04/G-05) |
| R-G2 | Approver role defined but unused; it may Approve and Export but not Edit/Submit/Assign | Purpose unclear (G-06) |
| R-G3 | Approval is not required for export (export gated on "all drafted") | Approval has no enforcement effect (G-07) |
| R-G4 | Self sign-up defaults to Manager | Over-privileged default (G-15) |
| R-G5 | No domain separation | Every user sees every RFP and library item (G-03) |

---

## 2. User's requested roles and mapping

The user's brief requests **Owner, Contributor, Reviewer**. Yokogawa workshop decks list team roles **admin, preparer, reviewer, approver, alert receiver, content repo owner, SME** and ask to "replicate the RBAC" of the existing team.

| Requested / workshop role | Maps to (proposal) | Layer |
|---|---|---|
| Owner (user brief) | Section role **Owner**; plus RFP-level **RFP Owner** (bid lead) | RFP / section |
| Contributor (user brief) | Section role **Contributor** | Section |
| Reviewer (user brief) | Section role **Reviewer** | Section |
| admin | App role **Admin** | Global |
| preparer (bid lead / proposal engineer) | App role **Manager** + RFP Owner on their RFPs | Global + RFP |
| reviewer | Section **Reviewer** (app role Team Member or Manager) | Section |
| approver | App role **Approver** (RFP sign-off, compliance verification, export) | Global, domain-scoped |
| SME | App role **Team Member** + section **Contributor** | Global + section |
| content repo owner | Capability **Library Curator** (permission bundle, domain-scoped) | Global, domain-scoped |
| alert receiver | Notification subscription (RFP Finder, later phase) | n/a in MVP |

---

## 3. Proposed Yokogawa model

### 3.1 Structure

```mermaid
flowchart LR
    U[User] --> AR["App role<br/>Admin / Manager / Team Member / Approver"]
    U --> DM["Domain memberships<br/>RSBM, DES (one or both)"]
    U --> CAP["Optional capability<br/>Library Curator"]
    U --> RR["RFP role<br/>RFP Owner"]
    U --> SR["Section roles<br/>Owner / Reviewer / Contributor"]
    AR --> EP{{"Effective permission"}}
    DM --> EP
    CAP --> EP
    RR --> EP
    SR --> EP
```

**Effective permission = app-role permission AND domain membership of the resource AND (where required) RFP/section role.** Evaluated server-side on every request.

1. **Layer 1 – app role (global):** what kinds of action a user may perform. Keep Emplay's four roles and an Admin-editable matrix, expanded to the permission keys in section 4. Admin-only permissions are locked (cannot be granted to others via the matrix).
2. **Layer 2 – RFP and section roles (per assignment):** which RFPs/sections the user acts on.
   - **RFP Owner** (new, explicit): bid lead for one RFP; defaults to the creator; at least one required at all times.
   - **Section Owner / Reviewer / Contributor** (Emplay parity). Default: RFP Owner is Owner of every section (Emplay behaviour), shown explicitly in the UI.
   - Assignment on a group section cascades to descendant leaves unless overridden.
3. **Business-domain membership:** every RFP, library item, export template, eval-criteria set, guideline default and (optionally) tag value belongs to exactly one domain (RSBM or DES) **or is SHARED**. A user sees and acts only within domains they belong to. Admin is not implicitly a member of all domains; Admin manages memberships (including their own) with audit.
4. **SHARED content authorisation:** only an Admin can mark an item SHARED (or revert it), with a mandatory reason; audited. SHARED items are **readable** by members of any domain and usable in retrieval for any domain; **writes** to SHARED items require Admin or a Library Curator holding SHARED curation (open question RP-05).

### 3.2 Default role intent

| App role | Intent |
|---|---|
| Admin | Configuration, users, memberships, templates, vocabularies, SHARED authorisation, overrides. Not automatically a content approver |
| Manager | Bid lead/preparer: create RFPs, assign, draft, run compliance, export within their domains |
| Team Member | SME/contributor/reviewer: work on assigned sections only |
| Approver | Sign-off: approve responses and the RFP, verify compliance, export; can read every RFP in their domains |

---

## 4. Proposed permission matrix

Legend: **Y** = allowed in the user's domains · **N** = denied · **A** = only on RFPs/sections where the user holds the listed RFP/section role · **O** = own records only · **cfg** = configurable by Admin (default shown). Every row is additionally limited to resources in the user's domains (plus SHARED for reads).

### 4.1 RFP, sections and responses

| Action (permission key) | Admin | Manager | Team Member | Approver | Required RFP/section role (for A) |
|---|---|---|---|---|---|
| View RFP list/detail (`rfp.view`) | Y | Y | A | Y | Any section role or RFP Owner |
| Create RFP (`rfp.create`) | Y | Y | N | N | - |
| Edit RFP metadata, due date (`rfp.edit`) | Y | A | N | N | RFP Owner |
| Delete RFP, soft (`rfp.delete`) | Y | A | N | N | RFP Owner |
| Change RFP status / mark submitted (`rfp.transition`) | Y | A | N | Y | RFP Owner |
| Record outcome (`rfp.record_outcome`) | Y | A | N | Y | RFP Owner |
| Assign RFP Owner (`rfp.assign_owner`) | Y | A | N | N | Current RFP Owner |
| Upload/replace tender files, set roles, supersede (`asset.manage`) | Y | A | N | N | RFP Owner or section Owner |
| View tender files (`asset.view`) | Y | Y | A | Y | Any section role |
| Re-extract requirements (`rfp.extract`) | Y | A | N | N | RFP Owner |
| Add/edit/delete sections, override type (`section.edit_structure`) | Y | A | N | N | RFP Owner or section Owner |
| Assign section users (`section.assign`) | Y | A | N | N | RFP Owner or section Owner |
| Set target date (`section.set_target`) | Y | A | N | N | RFP Owner or section Owner |
| AI draft / regenerate / refine (`response.draft`) | Y | A | A | N | Owner or Contributor |
| Bulk draft (`response.bulk_draft`) | Y | A | N | N | RFP Owner |
| Edit response text (`response.edit`) | Y | A | A | N | Owner or Contributor |
| Comment on response (`response.comment`) | Y | Y | A | Y | Any section role |
| Attach evidence / link library item (`response.evidence`) | Y | A | A | N | Owner or Contributor |
| Submit for review (`response.submit`) | Y | A | A | N | Owner or Contributor |
| Request changes (`response.request_changes`) | Y | A | A | Y | Reviewer or Owner |
| Approve response/section (`response.approve`) | cfg N | A | A | Y | Reviewer or Owner; never the author (section 6.4) |
| Bulk approve (`response.bulk_approve`) | cfg N | A | N | Y | Reviewer or Owner on every selected section |
| Approve RFP / sign-off (`rfp.approve`) | cfg N | N | N | Y | - |
| Edit RFP response guidelines (`rfp.guidelines`) | Y | A | N | N | RFP Owner |

Notes: Admin approval defaults to **N** (separation of configuration and content approval), configurable (RP-03). Team Members reach A-rows only through section roles.

### 4.2 Compliance, export, templates

| Action (permission key) | Admin | Manager | Team Member | Approver | Required role (for A) |
|---|---|---|---|---|---|
| View compliance (`compliance.view`) | Y | Y | A | Y | Any section role |
| Run AI assessment (`compliance.run`) | Y | A | N | Y | RFP Owner |
| Set customer-facing compliance code + remark (`compliance.edit`) | Y | A | A | N | Owner or Contributor |
| Verify compliance row (`compliance.verify`) | cfg N | A | A | Y | Reviewer; not the person who set the code |
| Skip row from assessment (`compliance.skip`) | Y | A | N | Y | RFP Owner |
| Generate export (`export.generate`) | Y | A | N | Y | RFP Owner |
| Override failed pre-export validation (`export.override`) | Y | N | N | Y | Reason mandatory; audited |
| Download export versions (`export.download`) | Y | A | A | Y | Any section role (cfg) |
| Delete export version (`export.delete`) | Y | A | N | N | RFP Owner |
| Publish export to Library (`export.publish_library`) | Y | A | N | Y | Lands as library "draft" for curation |
| Manage export templates & manifest (`template.manage`) | Y | N | N | N | - |
| Select template on RFP (`template.use`) | Y | A | N | Y | RFP Owner |

*Implemented in Phase 9 (D-083, D-087):* generate, regenerate and download = `export_rfp` (Admin, Manager, Approver) on RFPs the user can open; anyone who can open the RFP sees the export history. Override = `override_export_validation` (**Admin only by default**; can be granted to Approver in Manage Users), reason ≥ 10 characters, audited with the bypassed checks. Delete = `export_rfp` and (creator of the version, RFP owner or `manage_rfps`). Publish to Library = RFP owner / `manage_rfps` or `manage_library`; lands as a draft library item. Templates = `manage_templates` (Admin) within the user's domains; SHARED needs `share_library_content`. Downloads are audited (`export.download`).

### 4.3 Library, chat, analytics, administration

| Action (permission key) | Admin | Manager | Team Member | Approver | Library Curator capability |
|---|---|---|---|---|---|
| Search/view library, domain + SHARED (`library.view`) | Y | Y | Y | Y | Y |
| Upload item to own domain as draft (`library.contribute`) | Y | Y | Y | Y | Y |
| Approve/publish, edit metadata, mark outdated, retag (`library.curate`) | Y | N | N | N | Y (own domains) |
| Remove item, soft (`library.remove`) | Y | N | N | N | Y (own domains) |
| Bulk ingest folder (`library.ingest`) | Y | N | N | N | Y (own domains) |
| Mark/unmark SHARED (`library.share`) | Y | N | N | N | N |
| Flush domain corpus (`library.flush`) | Y (typed confirmation) | N | N | N | N |
| Chat on RFP (`chat.use`) *(implemented as `use_chat`, all roles, on RFPs they can open — D-077)* | Y | A | A | Y | - |
| View others' chat threads (`chat.view_all`) *(implemented as `view_all_chat_threads`, off by default, read only)* | cfg N | N | N | N | - |
| View analytics, own domains (`analytics.view`) | Y | Y | N | Y | - |
| View AI cost/usage (`analytics.cost`) | Y | cfg Y | N | N | - |
| Manage eval criteria per domain (`eval.manage`) | Y | N | N | N | - |
| Manage tag/compliance vocabularies (`vocabulary.manage`) | Y | N | N | N | Y (own domains, tags only) |
| Organisation settings, feature flags (`settings.manage`) | Y | N | N | N | - |
| Manage users, roles, matrix (`users.manage`) | Y | N | N | N | - |
| Manage domain memberships (`domains.manage`) | Y | N | N | N | - |
| View audit log (`audit.view`) | Y | A (own RFPs) | N | A (own domains) | - |
| Send feedback (`feedback.send`) | Y | Y | Y | Y | Y |

Matrix guardrails: `users.manage`, `domains.manage`, `settings.manage`, `library.share`, `library.flush`, `template.manage` are **locked to Admin** and cannot be granted via the matrix; the system refuses changes that would leave zero active Admins.

---

## 4.4 As implemented in Phase 4 (sections and responses)

| Action | Who (all checks server-side; anything not visible is 404) |
|---|---|
| See sections, answers, comments, history | Anyone who can see the RFP (domain + team rule, joint RFPs: either domain) |
| Extract / re-extract, add, edit details, change type or category, delete, restore, handle findings | RFP owner or `manage_rfps` |
| Assign (owner / contributor / reviewer), target dates, bulk assign | The above, or `assign_sections` |
| Write an answer, make an earlier version current, confirm an instruction | `edit_sections` AND (RFP manager, or section owner / contributor) |
| Submit for review | `submit_for_review` AND (RFP manager, or section owner / contributor) |
| Approve, request changes (comment required) | Section reviewer or owner, `approve_rfp`, or RFP manager — never the author of the current answer |
| Comment | Anyone who can see the RFP; resolve: the author, the section owner or an RFP manager |
| Archived RFP | Read-only for everyone |

## 4.5 As implemented in Phase 5 (library and drafting)

| Action | Who (server-side) |
|---|---|
| See / search library content | Items of the user's domains + SHARED items (SQL); others 404 |
| Upload (as draft) | Any user, into one of their domains |
| Approve, mark outdated, curate tags / types, new version, re-index, re-tag | `manage_library` in the item's domain (SHARED items: also `share_library_content`); the uploader may edit / archive their own draft |
| Share across domains / stop sharing | `share_library_content` (Admin), reason required, audited |
| Tag vocabulary, default guidelines | `manage_settings` |
| AI draft, refine, use a library passage | Same as writing an answer (`edit_sections` + RFP manager or section owner / contributor) |
| Bulk draft, RFP response guidelines | RFP owner or `manage_rfps` |
| Publish an approved answer to the library | RFP manager or `manage_library` (lands as a draft item) |

## 4.6 As implemented in Phase 6 (evidence and compliance)

| Action | Who (server-side) |
|---|---|
| See compliance and evidence | Anyone who can see the RFP |
| Run the AI assessment, re-assess a row, skip / unskip, change the RFP's vocabulary | `run_compliance` (Admin, Manager, Approver) or the RFP owner |
| Run the full assessment before every requirement has an answer | `override_export_validation` (Admin), reason required, audited |
| Set the compliance statement (code, remark, impact; accept AI suggestion) | `edit_sections` + RFP manager or section owner / contributor |
| Verify / reject a statement | `verify_compliance` (Manager, Team Member, Approver) + RFP manager, `approve_rfp` or section owner / reviewer; never the person who set the code |
| Link / upload / remove evidence, set "evidence required" | Same as writing an answer |
| Compliance vocabularies | `manage_settings` |
| Export the matrix | Anyone who can see the RFP (audited) |

## 4.7 As implemented in Phase 7 (assignments, notifications, audit)

| Action | Who (server-side) |
|---|---|
| Assignments page | Everyone; rows only for RFPs they can see |
| Reassign work | RFP owner or `assign_sections` / `manage_rfps`; target must be in the RFP's domain |
| Request a review on a section | Section owner / contributor, or whoever can assign |
| Notifications | Each user sees and marks only their own |
| Audit viewer and CSV export | `view_audit` (Admin) |

## 4.8 As implemented in Phase 10 (settings and analytics)

| Action | Who (server-side) |
|---|---|
| Read RFP Eval Instructions | Members of the domain |
| Change RFP Eval Instructions (new version) | `manage_settings` (Admin), member of the domain |
| See an RFP's scorecard | Anyone who can see the RFP |
| Score, decide bid / no bid, ask AI to suggest | RFP owner or `manage_rfps` |
| Record outcome and its details | As before (RFP owner or `manage_rfps`, once submitted) |
| Usage and Impact, Win-Loss Analysis | `view_analytics` (Admin, Manager); only RFPs in the user's domains. The separate `view_win_loss` guard of §1.4 was not added: one analytics permission covers both pages |

## 5. Enforcement rules

1. **Backend is the only authority.** UI hiding is cosmetic. Every API route declares its permission key; a startup test fails if any business route lacks one.
2. **Deny by default.** Unknown permission, missing membership or missing role means 403. Out-of-domain resources return **404** (no existence disclosure).
3. **Row-level domain filters in SQL**, applied in the repository/query layer for lists, detail, search, retrieval (vector + full-text), chat, library matches, analytics and exports. Never post-filter in Python. Library chunks carry `domain_id`; RFP of domain X retrieves only X + SHARED.
4. **Permission evaluation per request** from current DB state (role changes and deactivation take effect immediately; session revalidation on WebSocket messages).
5. **Background jobs carry the actor** (user ID, domain set) and re-check permissions when they start; AI gateway calls are tagged with user, RFP and domain.
6. **IDs, not emails**, in paths and assignments.
7. **Bulk operations are checked per item** and return per-item results; no partial silent success.
8. **Automated tests:** a permission matrix test (every role x every key x A/N/Y) and a cross-domain leakage suite across search, chat, drafting, export, analytics.
9. **Audit is append-only** (DB-level protection), includes actor, timestamp, resource, domain, before/after, reason where required, request ID. Audit cannot be disabled from the UI.

### 5.1 Audit events (minimum)

| Area | Events |
|---|---|
| Auth/users | login success/failure, logout, session revoked, user created/deactivated/reactivated, role changed, matrix changed, domain membership added/removed |
| RFP | created, metadata edited, due date changed, status transitioned, deleted/restored, outcome recorded, RFP Owner changed |
| Files | uploaded, quarantined (virus), role changed, superseded, removed, explainer confirmed |
| Extraction | extract/re-extract started/completed/failed, section added/edited/deleted/restored, type overridden |
| Assignment | assignee added/removed/role changed, owner replaced, target date set |
| Responses | draft generated (model, guideline version, sources), edited, refined, version promoted, submitted, changes requested, approved, approval invalidated (needs re-approval), comment added/resolved, evidence attached/removed |
| Compliance | assessment run, row code set, row verified/unverified, row skipped |
| Export | validation failed, override used (bypassed checks + reason), export generated, downloaded, deleted, published to library |
| Library | item uploaded, approved, edited, retagged, marked outdated, removed, marked/unmarked SHARED, ingest run, flush |
| Config | template uploaded/accepted/changed, vocabulary changed, eval criteria changed, guideline default changed, settings/feature flag changed |
| AI | gateway call (metadata only: skill, tokens, cost, verdict), prompt-injection block, PII redaction count |

---

## 6. Edge cases

| # | Case | Proposed rule |
|---|---|---|
| 6.1 | **Reassignment** of a section Owner | Adding an Owner replaces the previous one (Emplay parity) only via explicit "Replace owner" confirmation; previous owner notified; their versions keep authorship; pending reviews stay with the Reviewer |
| 6.2 | **User deactivation** | Sessions revoked immediately; user cannot log in; assignments remain but are flagged "inactive assignee" on grids and Assignments; Admin is prompted with a bulk reassignment list; authored content and audit retained |
| 6.3 | **Last-owner protection** | An RFP must always have at least one active RFP Owner; removing/deactivating the last one is refused until a replacement is named. Same for the last active Admin of the organisation and the last Library Curator/Admin able to curate a domain (warning) |
| 6.4 | **Self-approval** | **Proposal: a user may not approve a response version they authored or last edited, nor verify a compliance row they set** (applies to every role including Owner). AI-generated drafts are attributed to the user who triggered them. Configurable per domain by Admin for very small teams, default OFF, every self-approval audited and flagged in reports (RP-02) |
| 6.5 | Edit after approval | Any change to an approved response creates a new version, sets "needs re-approval", and removes it from approved counts; compliance verification on that row is reset |
| 6.6 | Domain membership removed | Access to that domain's RFPs and library ends immediately; assignments in that domain flagged for reassignment; RFP Owner role in that domain triggers last-owner protection |
| 6.7 | Role downgrade (e.g. Manager to Team Member) | Existing RFP Owner roles remain but A-rows needing Manager no longer apply; Admin prompted to reassign RFP ownership |
| 6.8 | RFP domain change | Admin only, audited; blocked if any assignee lacks membership in the new domain or if the RFP's library citations would cross domains (requires re-draft review) |
| 6.9 | Concurrent edits | Optimistic concurrency (version check, 409 on conflict) |
| 6.10 | Deleted RFP | Soft delete; hidden from lists and retrieval; restorable by Admin within the retention period |
| 6.11 | User in both domains | Sees both; every RFP still belongs to exactly one domain; retrieval for an RFP never mixes the other domain |
| 6.12 | Approver without section assignment | May read all RFPs in their domains and approve; does not need a section role (sign-off role) |
| 6.13 | Admin wants to read content | Admin reads only within domains they are a member of; adding themselves to a domain is audited |
| 6.14 | Externally decided approvals | If Yokogawa keeps approval outside the platform, the Approver records the external decision (reference + date) as the approval event (RP-04) |

---

## 7. Acceptance criteria (roles and permissions)

- Matrix test covers every permission key x role x {in-domain, out-of-domain, SHARED} and passes.
- A Team Member without a section role receives 404 for any RFP detail call.
- A DES-only user gets zero RSBM results across list, search, chat, library matches, analytics, export download (leakage suite).
- Self-approval attempt returns 403 with reason "author cannot approve" when the domain setting is off.
- Removing the last RFP Owner or last Admin is refused with a clear message.
- Every action in section 5.1 produces exactly one audit event with actor, resource, domain and timestamp.
- Changing the matrix to remove `users.manage` from Admin is refused.

---

## 8. Open questions

| ID | Question |
|---|---|
| RP-01 | Confirm the two-layer model (app role + RFP/section role) plus domain membership, and adding an explicit RFP Owner role. |
| RP-02 | Self-approval: confirm "author may not approve own response / verify own compliance row", and whether a per-domain exception for small teams is allowed. |
| RP-03 | Should Admins be able to approve content, or is approval reserved for Approver / Reviewer / Owner (default proposal: Admin cannot approve)? |
| RP-04 | Is Approver a real role at Yokogawa (bid sign-off), and do approvals happen inside the platform or are external decisions only recorded? |
| RP-05 | Who may edit SHARED library items: Admin only, or also Library Curators of either domain? |
| RP-06 | Is "Library Curator" (content repo owner) a separate capability as proposed, or an app role? |
| RP-07 | **Resolved (D-117):** Admin and Manager see analytics, Win-Loss and AI cost; Team Members see no analytics. Should Managers see AI cost data, and should Team Members see any analytics? |
| RP-08 | **Resolved (D-117):** no; export and download need `export_rfp` (Admin, Manager, Approver). Can Team Members download export versions of RFPs they contribute to? |
| RP-09 | Do RSBM commercial sections need restricted access (commercial-only contributors) beyond section assignment? |
| RP-10 | Do we need a read-only "Viewer" role (e.g. management or affiliate staff)? |
| RP-11 | DES intra-group bids: do affiliate staff (e.g. the customer-facing bidder entity) get platform access, and in which role? |
| RP-12 | Provisioning: JIT from the IdP with group-to-role/domain mapping, or SCIM? Which IdP groups map to RSBM/DES? |
| RP-13 | Retention period for soft-deleted RFPs, deactivated users' data and audit events. |
