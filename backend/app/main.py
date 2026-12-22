"""Application factory with explicit resource ownership."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from anyio import CapacityLimiter, Semaphore, to_thread
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.area_observation import router as area_observation_router
from app.api.assignment import router as assignment_router
from app.api.auth import router as auth_router
from app.api.availability import router as availability_router
from app.api.compensation import router as compensation_router
from app.api.enquiry import router as enquiry_router
from app.api.evidence import router as evidence_router
from app.api.evidence_access import router as evidence_access_router
from app.api.evidence_policy import router as evidence_policy_router
from app.api.field_visit import router as field_visit_router
from app.api.finding_review import router as finding_review_router
from app.api.geography import router as geography_router
from app.api.google import router as google_router
from app.api.health import router as health_router
from app.api.house_alert import router as house_alert_router
from app.api.lifecycle import router as lifecycle_router
from app.api.listing_details import router as listing_details_router
from app.api.mfa import router as mfa_router
from app.api.notice import router as notice_router
from app.api.owner_listing import router as owner_listing_router
from app.api.phone import router as phone_router
from app.api.photo import router as photo_router
from app.api.pilot import router as pilot_router
from app.api.privacy import router as privacy_router
from app.api.property import enrollment_router
from app.api.property import router as property_router
from app.api.public_listing import router as public_listing_router
from app.api.publication import router as publication_router
from app.api.recovery import router as recovery_router
from app.api.rental import router as rental_router
from app.api.report import router as report_router
from app.api.review import router as review_router
from app.api.staff import router as staff_router
from app.api.stay_demand import router as stay_demand_router
from app.api.street_facts import router as street_facts_router
from app.api.triage import router as triage_router
from app.api.verification_finding import router as finding_router
from app.api.viewing import router as viewing_router
from app.api.visit_photo import router as visit_photo_router
from app.api.visit_photo_access import router as visit_photo_access_router
from app.core.auth_middleware import AuthSecurityMiddleware
from app.core.auth_security import PASSWORD_HASHER, new_session_secret
from app.core.config import Settings
from app.core.database import create_database_engine, migration_heads
from app.core.logging import configure_logging
from app.services import phone_rule, public_index
from app.services.smtp_mail import mailbox_for
from app.services.termii_sms import sms_for


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings if settings is not None else Settings()
    configure_logging()
    phone_rule.configure(configured)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine = create_database_engine(configured)
        application.state.database_engine = engine
        application.state.session_factory = (
            async_sessionmaker(engine, expire_on_commit=False) if engine is not None else None
        )
        application.state.password_limiter = CapacityLimiter(2)
        application.state.photo_intake_limiter = Semaphore(2)
        application.state.evidence_intake_limiter = Semaphore(2)
        application.state.mailbox = mailbox_for(configured)
        application.state.sms_mailbox = sms_for(configured)
        application.state.dummy_password_hash = await to_thread.run_sync(
            PASSWORD_HASHER.hash,
            new_session_secret(),
            limiter=application.state.password_limiter,
        )
        # Re-checks changed public listings in the background (decision 177).
        maintainer = (
            asyncio.create_task(
                public_index.maintain(
                    application.state.session_factory, configured.public_index_refresh_seconds
                )
            )
            if engine is not None and configured.public_index_refresh_seconds > 0
            else None
        )
        try:
            yield
        finally:
            if maintainer is not None:
                maintainer.cancel()
                with suppress(asyncio.CancelledError):
                    await maintainer
            if engine is not None:
                await engine.dispose()

    application = FastAPI(
        title="DWELLGROUND API",
        version="0.1.0",
        description=(
            "Local private rental drafts, preliminary review and evidence policy metadata. "
            "No publication, payments or live delivery."
        ),
        # The live-test profile turns the API reference pages off (decision 165).
        docs_url="/api/v1/docs" if configured.api_docs else None,
        redoc_url=None,
        openapi_url="/api/v1/openapi.json" if configured.api_docs else None,
        lifespan=lifespan,
    )
    application.state.settings = configured
    application.state.migration_heads = migration_heads()
    application.add_middleware(AuthSecurityMiddleware, settings=configured)
    application.include_router(health_router, prefix="/api/v1")
    application.include_router(google_router, prefix="/api/v1")
    application.include_router(privacy_router, prefix="/api/v1")
    application.include_router(assignment_router, prefix="/api/v1")
    application.include_router(geography_router, prefix="/api/v1")
    application.include_router(pilot_router, prefix="/api/v1")
    application.include_router(area_observation_router, prefix="/api/v1")
    application.include_router(evidence_policy_router, prefix="/api/v1")
    application.include_router(evidence_router, prefix="/api/v1")
    application.include_router(evidence_access_router, prefix="/api/v1")
    application.include_router(field_visit_router, prefix="/api/v1")
    application.include_router(finding_router, prefix="/api/v1")
    application.include_router(finding_review_router, prefix="/api/v1")
    application.include_router(compensation_router, prefix="/api/v1")
    application.include_router(publication_router, prefix="/api/v1")
    application.include_router(owner_listing_router, prefix="/api/v1")
    application.include_router(public_listing_router, prefix="/api/v1")
    application.include_router(enquiry_router, prefix="/api/v1")
    application.include_router(viewing_router, prefix="/api/v1")
    application.include_router(report_router, prefix="/api/v1")
    application.include_router(stay_demand_router, prefix="/api/v1")
    application.include_router(notice_router, prefix="/api/v1")
    application.include_router(staff_router, prefix="/api/v1")
    application.include_router(visit_photo_router, prefix="/api/v1")
    application.include_router(visit_photo_access_router, prefix="/api/v1")
    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(recovery_router, prefix="/api/v1")
    application.include_router(phone_router, prefix="/api/v1")
    application.include_router(mfa_router, prefix="/api/v1")
    application.include_router(lifecycle_router, prefix="/api/v1")
    application.include_router(enrollment_router, prefix="/api/v1")
    application.include_router(property_router, prefix="/api/v1")
    application.include_router(rental_router, prefix="/api/v1")
    application.include_router(availability_router, prefix="/api/v1")
    application.include_router(review_router, prefix="/api/v1")
    application.include_router(listing_details_router, prefix="/api/v1")
    application.include_router(street_facts_router, prefix="/api/v1")
    application.include_router(house_alert_router, prefix="/api/v1")
    application.include_router(triage_router, prefix="/api/v1")
    application.include_router(photo_router, prefix="/api/v1")

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        safe_fields = {"email", "password", "full_name", "remember_me", "phone", "code"}
        problems = []
        for item in error.errors():
            location = item.get("loc", ())
            field = location[-1] if location and location[-1] in safe_fields else "form"
            message = (
                "Unsupported fields were supplied."
                if item["type"] == "extra_forbidden"
                else item["msg"].removeprefix("Value error, ")
                if field != "form"
                else "Check the submitted form."
            )
            problems.append({"field": field, "message": message})
        return JSONResponse(
            status_code=422, content={"detail": "Check the form fields.", "errors": problems}
        )

    @application.exception_handler(SQLAlchemyError)
    @application.exception_handler(OSError)
    @application.exception_handler(TimeoutError)
    async def database_error(request: Request, error: Exception) -> JSONResponse:
        logging.getLogger("dwellground.database").warning(
            "database_operation_failed", extra={"error_type": type(error).__name__}
        )
        return JSONResponse(
            status_code=503, content={"detail": "The account service is temporarily unavailable."}
        )

    return application


app = create_app()
