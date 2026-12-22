from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.health import ReadinessChecks


@asynccontextmanager
async def api_client():
    application = create_app(
        Settings(_env_file=None, environment="test", database_url=None, test_database_url=None)
    )
    async with LifespanManager(application):
        async with AsyncClient(
            transport=ASGITransport(app=application), base_url="http://testserver"
        ) as client:
            yield client


async def test_liveness_does_not_require_a_database() -> None:
    async with api_client() as client:
        response = await client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "dwellground-api"}
    assert response.headers["cache-control"] == "no-store"


async def test_unconfigured_database_is_not_reported_ready() -> None:
    async with api_client() as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "not_configured", "migrations": "unknown"},
    }


async def test_database_failure_is_a_service_unavailable_response(monkeypatch) -> None:
    probe = AsyncMock(return_value=ReadinessChecks(database="unavailable", migrations="unknown"))
    monkeypatch.setattr("app.api.health.probe_database", probe)
    async with api_client() as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["database"] == "unavailable"
    assert response.headers["cache-control"] == "no-store"


async def test_connected_but_unmigrated_database_is_not_ready(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.health.probe_database",
        AsyncMock(return_value=ReadinessChecks(database="ok", migrations="pending")),
    )
    async with api_client() as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"


async def test_only_current_migrations_allow_readiness(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.health.probe_database",
        AsyncMock(return_value=ReadinessChecks(database="ok", migrations="current")),
    )
    async with api_client() as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


async def test_api_exposes_only_authorized_operations() -> None:
    async with api_client() as client:
        schema = (await client.get("/api/v1/openapi.json")).json()
        missing = await client.get("/api/v1/rentals")
    assert set(schema["paths"]) == {
        "/api/v1/health/live",
        "/api/v1/health/ready",
        "/api/v1/auth/csrf",
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/me",
        "/api/v1/auth/logout",
        "/api/v1/auth/logout-all",
        "/api/v1/auth/email-verification/request",
        "/api/v1/auth/email-verification/confirm",
        "/api/v1/auth/password-reset/request",
        "/api/v1/auth/password-reset/confirm",
        "/api/v1/auth/phone-verification",
        "/api/v1/auth/phone-verification/request",
        "/api/v1/auth/phone-verification/confirm",
        "/api/v1/auth/mfa/enrollment/start",
        "/api/v1/auth/mfa/enrollment/confirm",
        "/api/v1/auth/security",
        "/api/v1/auth/security/audit",
        "/api/v1/auth/closure-request",
        "/api/v1/auth/admin/accounts",
        "/api/v1/auth/verification-assignments",
        "/api/v1/auth/field-visits/{property_id}",
        "/api/v1/auth/visit-photos/{property_id}",
        "/api/v1/auth/visit-photo-access/{property_id}",
        "/api/v1/auth/visit-photo-access/{property_id}/grants",
        "/api/v1/auth/visit-photo-access/grants/{grant_id}/read",
        "/api/v1/auth/visit-photo-access/grants/{grant_id}/revoke",
        "/api/v1/auth/visit-photos/{property_id}/{consent_version}/{request_id}/upload",
        "/api/v1/auth/visit-photos/{property_id}/{photo_id}/remove",
        "/api/v1/landlord/properties/{property_id}/visit-photo-consent",
        "/api/v1/auth/verification-findings/{property_id}",
        "/api/v1/auth/verification-findings/{property_id}/{category}/save",
        "/api/v1/auth/verification-findings/{property_id}/{category}/submit",
        "/api/v1/auth/verification-findings/{property_id}/{category}/withdraw",
        "/api/v1/auth/finding-reviews/{property_id}",
        "/api/v1/auth/finding-reviews/{property_id}/{category}/decide",
        "/api/v1/auth/verification-compensation/{property_id}",
        "/api/v1/auth/verification-compensation/{property_id}/{assignment_version}/act",
        "/api/v1/auth/publication-decisions/{property_id}",
        "/api/v1/auth/publication-decisions/{property_id}/decide",
        "/api/v1/landlord/properties/{property_id}/publication",
        "/api/v1/landlord/properties/{property_id}/listing",
        "/api/v1/landlord/properties/{property_id}/listing/publish",
        "/api/v1/landlord/properties/{property_id}/listing/unpublish",
        "/api/v1/landlord/properties/{property_id}/field-visit",
        "/api/v1/auth/verification-assignments/verifiers",
        "/api/v1/auth/verification-assignments/{property_id}",
        "/api/v1/auth/verification-assignments/{property_id}/assign",
        "/api/v1/auth/verification-assignments/{property_id}/respond",
        "/api/v1/auth/verification-assignments/{property_id}/cancel",
        "/api/v1/auth/geography",
        "/api/v1/areas",
        "/api/v1/areas/{area_id}",
        "/api/v1/listings",
        "/api/v1/listings/areas",
        "/api/v1/listings/saved",
        "/api/v1/listings/{property_id}",
        "/api/v1/listings/{property_id}/saved",
        "/api/v1/listings/{property_id}/contact",
        "/api/v1/auth/enquiries",
        "/api/v1/auth/enquiries/{enquiry_id}",
        "/api/v1/auth/enquiries/{enquiry_id}/messages",
        "/api/v1/auth/enquiries/{enquiry_id}/close",
        "/api/v1/auth/enquiries/{enquiry_id}/read",
        "/api/v1/auth/contact-reveals",
        "/api/v1/auth/viewings",
        "/api/v1/auth/viewings/{viewing_id}",
        "/api/v1/auth/viewings/{viewing_id}/confirm",
        "/api/v1/auth/viewings/{viewing_id}/propose",
        "/api/v1/auth/viewings/{viewing_id}/decline",
        "/api/v1/auth/viewings/{viewing_id}/cancel",
        "/api/v1/auth/viewings/{viewing_id}/outcome",
        "/api/v1/auth/viewings/{viewing_id}/address",
        "/api/v1/auth/viewings/{viewing_id}/feedback",
        "/api/v1/auth/viewings/{viewing_id}/street-check",
        "/api/v1/auth/reports",
        "/api/v1/auth/reports/{report_id}/withdraw",
        "/api/v1/auth/outcomes",
        "/api/v1/auth/outcomes/{context}/{context_id}",
        "/api/v1/auth/moderation/reports",
        "/api/v1/auth/moderation/reports/{report_id}/claim",
        "/api/v1/auth/moderation/reports/{report_id}/suspend-listing",
        "/api/v1/auth/moderation/reports/{report_id}/resolve",
        "/api/v1/auth/moderation/outcomes",
        "/api/v1/auth/moderation/outcomes/{outcome_id}/review",
        "/api/v1/auth/moderation/activity",
        "/api/v1/auth/moderation/feedback",
        "/api/v1/auth/moderation/stay-demand",
        "/api/v1/auth/stay-demand",
        "/api/v1/auth/house-alerts",
        "/api/v1/auth/house-alerts/{alert_id}/remove",
        "/api/v1/auth/stay-demand/remove",
        "/api/v1/auth/google",
        "/api/v1/auth/google/start",
        "/api/v1/auth/google/callback",
        "/api/v1/auth/google/unlink",
        "/api/v1/auth/notices",
        "/api/v1/auth/notices/read",
        "/api/v1/auth/notice-settings",
        "/api/v1/auth/notice-deliveries",
        "/api/v1/auth/notice-deliveries/{delivery_id}/retry",
        "/api/v1/auth/staff",
        "/api/v1/auth/staff/{user_id}/change",
        "/api/v1/auth/staff/{user_id}/events",
        "/api/v1/privacy/retention",
        "/api/v1/auth/privacy/export",
        "/api/v1/auth/closure-reopen",
        "/api/v1/listings/{property_id}/photos/{photo_id}",
        "/api/v1/auth/area-observations",
        "/api/v1/auth/area-observations/places",
        "/api/v1/auth/area-observations/mine",
        "/api/v1/auth/area-observations/queue",
        "/api/v1/auth/area-observations/{observation_id}/withdraw",
        "/api/v1/auth/area-observations/{observation_id}/decision",
        "/api/v1/auth/area-assignments",
        "/api/v1/auth/area-assignments/reporters",
        "/api/v1/auth/area-assignments/mine",
        "/api/v1/auth/area-assignments/{assignment_id}/cancel",
        "/api/v1/auth/area-corrections",
        "/api/v1/auth/area-corrections/mine",
        "/api/v1/auth/area-corrections/queue",
        "/api/v1/auth/area-corrections/upheld",
        "/api/v1/auth/area-corrections/{correction_id}/decision",
        "/api/v1/auth/pilot",
        "/api/v1/auth/pilot/history",
        "/api/v1/auth/evidence-access/{property_id}/{category}",
        "/api/v1/auth/evidence-access/{property_id}/{category}/grants",
        "/api/v1/auth/evidence-access/grants/{grant_id}/read",
        "/api/v1/auth/evidence-access/grants/{grant_id}/revoke",
        "/api/v1/auth/evidence-policy",
        "/api/v1/auth/evidence-policy/history",
        "/api/v1/landlord/properties/{property_id}/evidence",
        "/api/v1/landlord/properties/{property_id}/evidence/{purpose}/{request_id}/upload",
        "/api/v1/landlord/properties/{property_id}/evidence/{document_id}/remove",
        "/api/v1/landlord/properties/{property_id}/evidence-status",
        "/api/v1/landlord/properties/{property_id}/location",
        "/api/v1/landlord/properties/{property_id}/coverage",
        "/api/v1/auth/admin/listing-reviews",
        "/api/v1/auth/admin/listing-reviews/{property_id}/reject",
        "/api/v1/auth/admin/listing-reviews/{property_id}",
        "/api/v1/auth/admin/listing-reviews/{property_id}/request-changes",
        "/api/v1/auth/admin/accounts/{user_id}/status",
        "/api/v1/auth/admin/accounts/{user_id}/events",
        "/api/v1/auth/landlord-enrollment",
        "/api/v1/landlord/properties",
        "/api/v1/landlord/properties/{property_id}",
        "/api/v1/landlord/properties/{property_id}/archive",
        "/api/v1/landlord/properties/{property_id}/events",
        "/api/v1/landlord/properties/{property_id}/rental-offer",
        "/api/v1/landlord/properties/{property_id}/availability",
        "/api/v1/landlord/properties/{property_id}/details",
        "/api/v1/landlord/properties/{property_id}/street",
        "/api/v1/landlord/properties/{property_id}/review",
        "/api/v1/landlord/properties/{property_id}/review/submit",
        "/api/v1/landlord/properties/{property_id}/review/withdraw",
        "/api/v1/landlord/properties/{property_id}/photos",
        "/api/v1/landlord/properties/{property_id}/photos/{request_id}/upload",
        "/api/v1/landlord/properties/{property_id}/photos/{photo_id}/remove",
        "/api/v1/landlord/properties/{property_id}/photos/{photo_id}/retry",
        "/api/v1/landlord/properties/{property_id}/photos/{photo_id}/preview",
    }
    assert "503" in schema["paths"]["/api/v1/health/ready"]["get"]["responses"]
    for path in (
        "/api/v1/auth/field-visits/{property_id}",
        "/api/v1/landlord/properties/{property_id}/field-visit",
    ):
        assert set(schema["paths"][path]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/auth/pilot"]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/auth/pilot/history"]) == {"get"}
    assert set(schema["paths"]["/api/v1/auth/evidence-policy"]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/auth/evidence-policy/history"]) == {"get"}
    assert set(schema["paths"]["/api/v1/auth/visit-photos/{property_id}"]) == {"get"}
    assert set(schema["paths"]["/api/v1/auth/visit-photo-access/{property_id}"]) == {"get"}
    for suffix in ("/{property_id}/grants", "/grants/{grant_id}/read", "/grants/{grant_id}/revoke"):
        assert set(schema["paths"]["/api/v1/auth/visit-photo-access" + suffix]) == {"post"}
    assert set(
        schema["paths"]["/api/v1/landlord/properties/{property_id}/visit-photo-consent"]
    ) == {"get", "post"}
    for suffix in ("/{consent_version}/{request_id}/upload", "/{photo_id}/remove"):
        assert set(schema["paths"]["/api/v1/auth/visit-photos/{property_id}" + suffix]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/verification-findings/{property_id}"]) == {"get"}
    assert set(schema["paths"]["/api/v1/auth/finding-reviews/{property_id}"]) == {"get"}
    compensation = "/api/v1/auth/verification-compensation/{property_id}"
    assert set(schema["paths"][compensation]) == {"get"}
    assert set(schema["paths"][compensation + "/{assignment_version}/act"]) == {"post"}
    decisions = "/api/v1/auth/publication-decisions/{property_id}"
    assert set(schema["paths"][decisions]) == {"get"}
    assert set(schema["paths"][decisions + "/decide"]) == {"post"}
    owner_publication = "/api/v1/landlord/properties/{property_id}/publication"
    assert set(schema["paths"][owner_publication]) == {"get"}
    # SRS-A-003: owners list and unlist their own houses.
    owner_listing = "/api/v1/landlord/properties/{property_id}/listing"
    assert set(schema["paths"][owner_listing]) == {"get"}
    for action in ("publish", "unpublish"):
        assert set(schema["paths"][f"{owner_listing}/{action}"]) == {"post"}
    for path in ("", "/areas", "/saved", "/{property_id}", "/{property_id}/photos/{photo_id}"):
        assert set(schema["paths"]["/api/v1/listings" + path]) == {"get"}
    assert set(schema["paths"]["/api/v1/listings/{property_id}/saved"]) == {"put", "delete"}
    assert set(schema["paths"]["/api/v1/listings/{property_id}/contact"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/enquiries"]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/auth/enquiries/{enquiry_id}"]) == {"get"}
    for action in ("messages", "close", "read"):
        assert set(schema["paths"][f"/api/v1/auth/enquiries/{{enquiry_id}}/{action}"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/contact-reveals"]) == {"get"}
    assert set(schema["paths"]["/api/v1/auth/viewings"]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/auth/viewings/{viewing_id}"]) == {"get"}
    for action in ("confirm", "propose", "decline", "cancel", "outcome", "address"):
        assert set(schema["paths"][f"/api/v1/auth/viewings/{{viewing_id}}/{action}"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/viewings/{viewing_id}/feedback"]) == {"get", "post"}
    for street in (
        "/api/v1/auth/viewings/{viewing_id}/street-check",
        "/api/v1/landlord/properties/{property_id}/street",
    ):
        assert set(schema["paths"][street]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/auth/reports"]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/auth/outcomes"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/outcomes/{context}/{context_id}"]) == {"get"}
    for path in ("reports", "outcomes", "feedback"):
        assert set(schema["paths"][f"/api/v1/auth/moderation/{path}"]) == {"get"}
    for action in ("claim", "suspend-listing", "resolve"):
        assert set(schema["paths"][f"/api/v1/auth/moderation/reports/{{report_id}}/{action}"]) == {
            "post"
        }
    assert set(schema["paths"]["/api/v1/auth/reports/{report_id}/withdraw"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/notices"]) == {"get"}
    assert set(schema["paths"]["/api/v1/auth/notices/read"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/notice-settings"]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/auth/notice-deliveries"]) == {"get"}
    assert set(schema["paths"]["/api/v1/auth/notice-deliveries/{delivery_id}/retry"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/staff"]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/auth/staff/{user_id}/change"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/staff/{user_id}/events"]) == {"get"}
    assert set(schema["paths"]["/api/v1/privacy/retention"]) == {"get"}
    assert set(schema["paths"]["/api/v1/auth/privacy/export"]) == {"post"}
    # SRS-A-002: Google sign-in (start and callback are browser navigations).
    for path in (
        "/api/v1/auth/google",
        "/api/v1/auth/google/start",
        "/api/v1/auth/google/callback",
    ):
        assert set(schema["paths"][path]) == {"get"}
    assert set(schema["paths"]["/api/v1/auth/google/unlink"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/closure-reopen"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/moderation/outcomes/{outcome_id}/review"]) == {"post"}
    assert set(schema["paths"]["/api/v1/auth/finding-reviews/{property_id}/{category}/decide"]) == {
        "post"
    }
    for action in ("save", "submit", "withdraw"):
        assert set(
            schema["paths"][
                f"/api/v1/auth/verification-findings/{{property_id}}/{{category}}/{action}"
            ]
        ) == {"post"}
    for path, methods in (
        ("/api/v1/landlord/properties/{property_id}/evidence", {"get"}),
        (
            "/api/v1/landlord/properties/{property_id}/evidence/{purpose}/{request_id}/upload",
            {"post"},
        ),
        ("/api/v1/landlord/properties/{property_id}/evidence/{document_id}/remove", {"post"}),
    ):
        assert set(schema["paths"][path]) == methods
    assert set(schema["paths"]["/api/v1/landlord/properties/{property_id}/evidence-status"]) == {
        "get"
    }
    assert set(schema["paths"]["/api/v1/landlord/properties/{property_id}/coverage"]) == {"get"}
    assert missing.status_code == 404
