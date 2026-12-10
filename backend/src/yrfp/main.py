"""FastAPI application factory. Run with: uvicorn --factory yrfp.main:create_app"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from yrfp.ai.usage import router as ai_usage_router
from yrfp.audit.router import router as audit_router
from yrfp.auth.router import router as auth_router
from yrfp.chat.router import router as chat_router
from yrfp.collab.router import router as collab_router
from yrfp.compliance.router import rfp_router as compliance_rfp_router
from yrfp.compliance.router import router as compliance_router
from yrfp.compliance.router import section_router as compliance_section_router
from yrfp.core.config import Settings, get_settings
from yrfp.core.errors import install_error_handlers
from yrfp.core.logging import configure_logging
from yrfp.core.middleware import CSRFMiddleware, RequestContextMiddleware, SecurityHeadersMiddleware
from yrfp.domains.router import router as domains_router
from yrfp.drafting.router import rfp_router as drafting_rfp_router
from yrfp.drafting.router import section_router as drafting_section_router
from yrfp.evaluation.router import router as evaluation_router
from yrfp.export.router import rfp_router as export_rfp_router
from yrfp.export.router import router as export_router
from yrfp.export.router import templates_router as export_templates_router
from yrfp.health.router import router as health_router
from yrfp.home.router import router as home_router
from yrfp.iam.router import router as iam_router
from yrfp.jobs.router import router as jobs_router
from yrfp.library.router import router as library_router
from yrfp.outline.router import catalog_router as outline_catalog_router
from yrfp.outline.router import rfp_router as outline_rfp_router
from yrfp.outline.router import section_router as outline_section_router
from yrfp.requirements.router import rfp_router as requirements_router
from yrfp.requirements.router import section_router
from yrfp.rfps.proposal_types import router as proposal_types_router
from yrfp.rfps.router import router as rfps_router
from yrfp.settings.router import router as settings_router
from yrfp.summary.router import router as summary_router

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    docs = settings.env in ("dev", "test")
    app = FastAPI(
        title="Yokogawa AI RFP Platform API",
        version="0.1.0",
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
    )

    # Order: last added runs first. Request context wraps everything.
    app.add_middleware(CSRFMiddleware, allowed_origins=settings.allowed_origins)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Requested-With", "If-Match", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "ETag"],
    )
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)

    api = APIRouter(prefix=API_PREFIX)
    for r in (
        health_router,
        auth_router,
        iam_router,
        domains_router,
        settings_router,
        audit_router,
        jobs_router,
        home_router,
        summary_router,
        requirements_router,
        section_router,
        drafting_section_router,
        drafting_rfp_router,
        library_router,
        compliance_rfp_router,
        compliance_section_router,
        compliance_router,
        collab_router,
        chat_router,
        ai_usage_router,
        evaluation_router,
        export_templates_router,
        export_rfp_router,
        export_router,
        outline_catalog_router,
        outline_rfp_router,
        outline_section_router,
        proposal_types_router,
        rfps_router,
    ):
        api.include_router(r)
    app.include_router(api)
    return app
