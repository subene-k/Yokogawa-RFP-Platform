"""Test fixtures.

Tests run against a real PostgreSQL 16 + pgvector (embedded via ``pgserver``; or an external database when
``YRFP_TEST_DATABASE_URL`` is set, e.g. in CI with a service container). The schema is created by running
the Alembic migrations, so migrations are exercised by every test run.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

# --- environment must be set before importing the application -------------------------------------------
_PGDATA = Path(tempfile.gettempdir()) / "yrfp-test-pg"
_external = os.environ.get("YRFP_TEST_DATABASE_URL")
if _external:
    DB_URL = _external
    _srv = None
else:
    import pgserver

    shutil.rmtree(_PGDATA, ignore_errors=True)
    _srv = pgserver.get_server(str(_PGDATA), cleanup_mode="stop")
    DB_URL = _srv.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)

os.environ.update(
    {
        "YRFP_ENV": "test",
        "YRFP_DATABASE_URL": DB_URL,
        "YRFP_SECRET_KEY": "test-secret-key-not-for-production-use-0123456789",
        "YRFP_LOCAL_LOGIN_ENABLED": "true",
        "YRFP_COOKIE_SECURE": "false",
        "YRFP_CELERY_TASK_ALWAYS_EAGER": "true",
        "YRFP_LOG_JSON": "false",
        "YRFP_LOG_LEVEL": "WARNING",
        "YRFP_ALLOWED_ORIGINS": '["http://localhost:5173"]',
        "YRFP_EMBED_RETRY_SECONDS": "0",
        "YRFP_LIBRARY_AUTOTAG": "ai",  # the AI tagger is what the library tests check; keyword mode has its own test
    }
)

from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from alembic import command  # noqa: E402
from yrfp.auth import router as auth_router  # noqa: E402
from yrfp.core.config import get_settings  # noqa: E402
from yrfp.core.db import get_engine, session_factory  # noqa: E402
from yrfp.core.security import hash_password  # noqa: E402
from yrfp.files.storage import LocalStorage, set_storage  # noqa: E402
from yrfp.main import create_app  # noqa: E402
from yrfp.models import AppRole, BusinessDomain, DomainMembership, User  # noqa: E402
from yrfp.seed import seed_reference_data  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
PASSWORD = "Correct-Horse-Battery-9"  # test-only credential
ORIGIN = "http://localhost:5173"


def _alembic_config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


@pytest.fixture(scope="session", autouse=True)
def _migrated() -> Iterator[None]:
    with get_engine().begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;"))
    command.upgrade(_alembic_config(), "head")
    yield
    get_engine().dispose()


_TABLES = [
    "response_citations",
    "section_evidence",
    "compliance_verdicts",
    "compliance_runs",
    "compliance_rows",
    "rfp_compliance",
    "compliance_vocabularies",
    "rfp_scorecards",
    "eval_pillars",
    "eval_criteria",
    "eval_criteria_sets",
    "exports",
    "template_placeholders",
    "template_sections",
    "export_templates",
    "chat_messages",
    "chat_threads",
    "notifications",
    "notification_preferences",
    "due_reminders",
    "draft_runs",
    "rfp_guidelines",
    "domain_guidelines",
    "library_item_tags",
    "library_item_proposal_types",
    "library_chunks",
    "library_pages",
    "library_items",
    "tag_values",
    "tag_dimensions",
    "review_actions",
    "section_comments",
    "responses",
    "section_assignees",
    "sections",
    "extraction_findings",
    "extraction_snapshots",
    "rfp_extractions",
    "ai_calls",
    "document_pages",
    "rfp_summaries",
    "rfp_files",
    "rfp_proposal_types",
    "rfp_members",
    "rfps",
    "proposal_types",
    "sessions",
    "domain_memberships",
    "users",
    "role_permissions",
    "permissions",
    "app_roles",
    "business_domains",
    "tenant_settings",
    "tenants",
    "jobs",
    "audit_events",
]


@pytest.fixture(autouse=True)
def _clean_db() -> Iterator[None]:
    yield
    with get_engine().begin() as conn:
        conn.execute(text("ALTER TABLE audit_events DISABLE TRIGGER USER"))
        conn.execute(text(f"TRUNCATE {', '.join(_TABLES)} CASCADE"))
        conn.execute(text("ALTER TABLE audit_events ENABLE TRIGGER USER"))
    auth_router._limiter = None  # reset login rate limiter between tests


@pytest.fixture(autouse=True)
def _storage(tmp_path: Path) -> Iterator[LocalStorage]:
    storage = LocalStorage(tmp_path / "storage")
    set_storage(storage)
    yield storage
    set_storage(None)


@pytest.fixture
def db() -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
    finally:
        s.close()


@dataclass
class Seeded:
    tenant_id: object
    admin: User
    manager: User
    member: User
    approver: User
    rsbm_id: object
    des_id: object


def _make_user(db: Session, tenant_id: object, email: str, name: str, role_key: str, domains: list[object]) -> User:
    role = db.execute(select(AppRole).where(AppRole.tenant_id == tenant_id, AppRole.key == role_key)).scalar_one()
    u = User(
        tenant_id=tenant_id, email=email, display_name=name, app_role_id=role.id, password_hash=hash_password(PASSWORD)
    )
    db.add(u)
    db.flush()
    for d in domains:
        db.add(DomainMembership(user_id=u.id, business_domain_id=d))
    return u


@pytest.fixture
def seeded(db: Session) -> Seeded:
    tenant = seed_reference_data(db, get_settings().default_tenant_slug)
    rsbm = db.execute(select(BusinessDomain).where(BusinessDomain.code == "RSBM")).scalar_one()
    des = db.execute(select(BusinessDomain).where(BusinessDomain.code == "DES")).scalar_one()
    admin = _make_user(db, tenant.id, "admin@example.com", "Ada Admin", "admin", [rsbm.id, des.id])
    manager = _make_user(db, tenant.id, "manager@example.com", "Max Manager", "manager", [rsbm.id])
    member = _make_user(db, tenant.id, "member@example.com", "Tess Member", "team_member", [des.id])
    approver = _make_user(db, tenant.id, "approver@example.com", "Avi Approver", "approver", [])
    db.commit()
    return Seeded(tenant.id, admin, manager, member, approver, rsbm.id, des.id)


@pytest.fixture
def app():  # type: ignore[no-untyped-def]
    return create_app(get_settings())


@pytest.fixture
def client(app) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    with TestClient(app, base_url="http://testserver", headers={"X-Requested-With": "yrfp"}) as c:
        yield c


def login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 204, r.text


@pytest.fixture
def as_admin(client: TestClient, seeded: Seeded) -> TestClient:
    login(client, seeded.admin.email)
    return client
