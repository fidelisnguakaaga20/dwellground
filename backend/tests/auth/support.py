import asyncio
import os
import secrets
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import delete, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import BACKEND_DIRECTORY, Settings
from app.main import create_app
from app.models import Base
from app.models.area_observation import (
    AreaAssignment,
    AreaAssignmentEvent,
    AreaCorrection,
    AreaCorrectionEvent,
    AreaObservation,
    AreaObservationEvent,
)
from app.models.assignment import VerificationAssignment, VerificationAssignmentEvent
from app.models.auth import (
    AccountClosureRequest,
    AccountLifecycleEvent,
    AuthAuditLog,
    AuthChallenge,
    AuthRateLimit,
    AuthSession,
    ExternalIdentity,
    GoogleAttempt,
    MfaBackupCode,
    PhoneChallenge,
    StaffInvite,
    StaffMfa,
    User,
    UserRole,
)
from app.models.availability import AvailabilityEvent, RentalAvailability
from app.models.compensation import VerificationCompensation, VerificationCompensationEvent
from app.models.enquiry import ContactReveal, EnquiryMessage, ListingEnquiry
from app.models.evidence import EvidenceDocument, EvidenceEvent
from app.models.evidence_access import EvidenceAccessEvent, EvidenceAccessGrant
from app.models.evidence_policy import EvidencePolicyHead, EvidencePolicyRevision
from app.models.evidence_render import (
    EvidenceDerivativePage,
    EvidenceRenderAttempt,
    EvidenceRenderJob,
)
from app.models.evidence_scan import EvidenceScanAttempt, EvidenceScanJob
from app.models.field_visit import FieldVisitEvent, FieldVisitSchedule
from app.models.geography import GeographyNode, PropertyLocation, PropertyLocationEvent
from app.models.house_alert import HouseAlert
from app.models.listing_details import ListingDetails, ListingDetailsEvent
from app.models.media import MediaJob
from app.models.notice import Notice, NoticeDelivery, NotificationPreference
from app.models.owner_listing import OwnerListing, OwnerListingEvent
from app.models.photo import PhotoEvent, PropertyPhoto
from app.models.pilot import PilotHead, PilotRevision
from app.models.property import LandlordActivation, Property, PropertyEvent
from app.models.public_index import PublicListingChange, PublicListingRow
from app.models.publication import ListingPublication, ListingPublicationEvent
from app.models.rejection import ReviewRejection
from app.models.rental import RentalCharge, RentalEvent, RentalOffer
from app.models.report import (
    RentalOutcome,
    RentalOutcomeEvent,
    UserReport,
    UserReportEvent,
    ViewingFeedback,
)
from app.models.retention import MediaErasure, PropertyRetirement
from app.models.review import ListingReview, ReviewEvent
from app.models.saved_listing import SavedListing
from app.models.staff import StaffEvent
from app.models.stay_demand import StayDemandAnswer
from app.models.street_facts import StreetFactCheck, StreetFacts
from app.models.triage import ReviewChangeRequest
from app.models.verification_finding import VerificationFinding, VerificationFindingEvent
from app.models.viewing import Viewing, ViewingAddressReveal, ViewingEvent
from app.models.visit_photo import (
    VisitPhoto,
    VisitPhotoConsent,
    VisitPhotoConsentEvent,
    VisitPhotoEvent,
)
from app.models.visit_photo_access import VisitPhotoAccessEvent, VisitPhotoAccessGrant
from app.models.visit_photo_render import (
    VisitPhotoDerivative,
    VisitPhotoRenderAttempt,
    VisitPhotoRenderJob,
)
from app.models.visit_photo_scan import VisitPhotoScanAttempt, VisitPhotoScanJob

PASSWORD = "Synthetic account passphrase 2026!"


async def assert_owned_auth_database(engine: AsyncEngine, database_url: SecretStr) -> None:
    url = make_url(database_url.get_secret_value())
    if url.host != "127.0.0.1" or url.port != 15432 or url.database != "dwellground_auth_test":
        raise RuntimeError(
            "Refusing authentication tests outside the dedicated local test database."
        )
    async with engine.connect() as connection:
        actual = await connection.scalar(text("SHOW data_directory"))
        expected = BACKEND_DIRECTORY.parent / ".local" / "postgres" / "data"
        actual_path, expected_path = await asyncio.gather(
            asyncio.to_thread(Path(actual).resolve),
            asyncio.to_thread(expected.resolve),
        )
        if actual_path != expected_path:
            raise RuntimeError("Refusing authentication tests on another PostgreSQL cluster.")
        result = await connection.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        )
        if not set(result.scalars()) <= {"alembic_version", *Base.metadata.tables}:
            raise RuntimeError("Unrelated tables exist in the authentication test database.")


async def migrate(database_url: SecretStr, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["DWELLGROUND_DATABASE_URL"] = database_url.get_secret_value()
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "alembic",
        "-c",
        str(BACKEND_DIRECTORY / "alembic.ini"),
        *arguments,
        cwd=BACKEND_DIRECTORY,
        env=environment,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    output, _ = await process.communicate()
    safe = output.decode(errors="replace").replace(database_url.get_secret_value(), "[redacted]")
    password = make_url(database_url.get_secret_value()).password
    if password:
        safe = safe.replace(password, "[redacted]")
    if process.returncode != 0:
        raise RuntimeError(f"Test migration failed: {safe}")


async def clear_auth_records(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        for model in (
            StaffEvent,
            NoticeDelivery,
            Notice,
            NotificationPreference,
            UserReportEvent,
            UserReport,
            RentalOutcomeEvent,
            RentalOutcome,
            StreetFactCheck,
            StreetFacts,
            ViewingFeedback,
            ViewingAddressReveal,
            ViewingEvent,
            Viewing,
            ContactReveal,
            EnquiryMessage,
            ListingEnquiry,
            SavedListing,
            HouseAlert,
            StayDemandAnswer,
            GoogleAttempt,
            ExternalIdentity,
            AreaCorrectionEvent,
            AreaCorrection,
            AreaAssignmentEvent,
            AreaObservationEvent,
            AreaObservation,
            AreaAssignment,
            PublicListingRow,
            OwnerListingEvent,
            OwnerListing,
            ListingPublicationEvent,
            ListingPublication,
            VerificationCompensationEvent,
            VerificationCompensation,
            VerificationFindingEvent,
            VerificationFinding,
            VisitPhotoAccessEvent,
            VisitPhotoAccessGrant,
            VisitPhotoDerivative,
            VisitPhotoRenderAttempt,
            VisitPhotoRenderJob,
            VisitPhotoScanAttempt,
            VisitPhotoScanJob,
            VisitPhotoEvent,
            VisitPhoto,
            VisitPhotoConsentEvent,
            VisitPhotoConsent,
            FieldVisitEvent,
            FieldVisitSchedule,
            EvidenceAccessEvent,
            EvidenceAccessGrant,
            EvidenceDerivativePage,
            EvidenceRenderAttempt,
            EvidenceRenderJob,
            EvidenceScanAttempt,
            EvidenceScanJob,
            EvidenceEvent,
            EvidenceDocument,
            EvidencePolicyHead,
            EvidencePolicyRevision,
            PilotHead,
            PilotRevision,
            VerificationAssignmentEvent,
            VerificationAssignment,
            PropertyLocationEvent,
            PropertyLocation,
            ReviewChangeRequest,
            ReviewRejection,
            ListingDetailsEvent,
            ListingDetails,
            ReviewEvent,
            ListingReview,
            MediaJob,
            PhotoEvent,
            PropertyPhoto,
            AvailabilityEvent,
            RentalAvailability,
            RentalEvent,
            RentalCharge,
            RentalOffer,
            MediaErasure,
            PropertyRetirement,
            PropertyEvent,
            Property,
            LandlordActivation,
            AccountLifecycleEvent,
            AccountClosureRequest,
            AuthAuditLog,
            MfaBackupCode,
            StaffMfa,
            StaffInvite,
            PhoneChallenge,
            AuthChallenge,
            AuthSession,
            UserRole,
            GeographyNode,
            User,
            AuthRateLimit,
            PublicListingChange,
        ):
            exists = await connection.scalar(
                text("SELECT to_regclass(:name)"), {"name": model.__tablename__}
            )
            if exists:
                if model is GeographyNode:
                    # Delete child levels first: immutable self-FKs are restrictive.
                    for kind in (
                        "locality",
                        "neighborhood",
                        "administrative_unit",
                        "region",
                        "country",
                    ):
                        await connection.execute(delete(model).where(model.kind == kind))
                elif model is AreaObservation:
                    # Retained corrections point at earlier rows; test cleanup only.
                    await connection.execute(update(AreaAssignment).values(replaces_id=None))
                    await connection.execute(
                        update(model).values(
                            replaces_id=None, corroborates_id=None, assignment_id=None
                        )
                    )
                    await connection.execute(delete(model))
                elif model in (PilotRevision, EvidencePolicyRevision):
                    # Retained self-references must be removed latest-first in tests only.
                    versions = (
                        (
                            await connection.execute(
                                model.__table__.select()
                                .with_only_columns(model.version)
                                .order_by(model.version.desc())
                            )
                        )
                        .scalars()
                        .all()
                    )
                    for version in versions:
                        await connection.execute(delete(model).where(model.version == version))
                else:
                    await connection.execute(delete(model))


@dataclass
class AuthEnvironment:
    database_url: SecretStr = field(repr=False)
    engine: AsyncEngine = field(repr=False)
    mailbox: Path = field(repr=False)
    phone_otp_key: SecretStr = field(
        default_factory=lambda: SecretStr(secrets.token_urlsafe(32)), repr=False
    )
    mfa_encryption_key: SecretStr = field(
        default_factory=lambda: SecretStr(Fernet.generate_key().decode("ascii")), repr=False
    )

    def settings(self, **overrides):
        values = dict(
            environment="test",
            database_url=self.database_url,
            auth_allowed_origins=["http://testserver"],
            auth_csrf_ip_limit=1000,
            auth_register_ip_limit=100,
            auth_login_ip_limit=1000,
            auth_login_account_limit=100,
            auth_challenge_account_limit=100,
            auth_link_origin="http://127.0.0.1:3000",
            local_mailbox=str(self.mailbox),
            local_sms_mailbox=str(self.mailbox / "sms"),
            local_photo_quarantine=str(self.mailbox / "photos"),
            local_photo_derivatives=str(self.mailbox / "derivatives"),
            local_evidence_quarantine=str(self.mailbox / "evidence"),
            local_evidence_derivatives=str(self.mailbox / "evidence-derivatives"),
            phone_otp_key=self.phone_otp_key,
            mfa_encryption_key=self.mfa_encryption_key,
            auth_mfa_enroll_ip_limit=1000,
            auth_mfa_enroll_account_limit=100,
            auth_mfa_confirm_ip_limit=1000,
            auth_phone_request_ip_limit=1000,
            auth_phone_request_account_limit=100,
            auth_phone_request_number_limit=100,
            auth_phone_confirm_ip_limit=1000,
            # This laptop's PostgreSQL sometimes needs several seconds to start a new
            # backend (checkpoint sync stalls, Windows error 487 retries; decision 172).
            # The application default stays 3 seconds; tests may set their own. Stalls
            # past 15 seconds stopped full release checks three times (decision 233).
            database_timeout_seconds=30,
            # Tests rely on reads re-checking what they show; a background task would
            # race with the per-test cleanup (decision 177).
            public_index_refresh_seconds=0,
        )
        values.update(overrides)
        return Settings(_env_file=None, **values)

    @asynccontextmanager
    async def client(self, **overrides):
        settings = self.settings(**overrides)
        application = create_app(settings)
        origin = settings.auth_allowed_origins[0]
        async with LifespanManager(application, startup_timeout=30, shutdown_timeout=30):
            async with AsyncClient(
                transport=ASGITransport(app=application, client=("127.0.0.1", 43210)),
                base_url=origin,
                headers={"Origin": origin},
            ) as client:
                yield client


async def csrf(client: AsyncClient) -> str:
    result = await client.get("/api/v1/auth/csrf")
    assert result.status_code == 200, f"CSRF token request returned {result.status_code}"
    return result.json()["csrf_token"]


async def post(client: AsyncClient, path: str, payload: dict):
    token = await csrf(client)
    return await client.post(f"/api/v1/auth/{path}", json=payload, headers={"X-CSRF-Token": token})


async def register(
    client: AsyncClient, email: str = "synthetic@example.com", password: str = PASSWORD
):
    payload = {"full_name": "Synthetic Resident", "email": email, "password": password}
    result = await post(client, "register", payload)
    assert result.status_code == 202
    return payload


async def login(client: AsyncClient, payload: dict, remember: bool = False):
    return await post(
        client,
        "login",
        {
            "email": payload["email"],
            "password": payload["password"],
            "remember_me": remember,
        },
    )
