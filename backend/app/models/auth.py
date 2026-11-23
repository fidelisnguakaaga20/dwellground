"""Account and session persistence. Raw authentication secrets are never stored."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

ROLE_VALUES = (
    "tenant",
    "landlord",
    "field_reporter",
    "property_verifier",
    "administrator",
    "privileged_administrator",
    "founder_private",
    "research_analyst",
)
ORDINARY_ROLES = frozenset({"tenant", "landlord"})
STAFF_ROLES = frozenset(ROLE_VALUES) - ORDINARY_ROLES


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="normalized_email"),
        CheckConstraint("status IN ('active', 'suspended', 'closed')", name="valid_status"),
        CheckConstraint("lifecycle_version >= 0", name="nonnegative_lifecycle_version"),
        CheckConstraint(
            "(verified_phone IS NULL AND phone_verified_at IS NULL) OR "
            "(verified_phone IS NOT NULL AND phone_verified_at IS NOT NULL)",
            name="paired_phone_verification",
        ),
        CheckConstraint(
            "verified_phone IS NULL OR verified_phone ~ '^\\+[1-9][0-9]{7,14}$'",
            name="canonical_phone",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    full_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    phone_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_phone: Mapped[str | None] = mapped_column(String(16), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    lifecycle_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # False only for accounts created by Google sign-in until a password is set (SRS-A-002).
    has_password: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        CheckConstraint(
            "role IN (" + ", ".join(repr(role) for role in ROLE_VALUES) + ")", name="valid_role"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(32), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        CheckConstraint("idle_timeout_seconds > 0", name="positive_idle_timeout"),
        CheckConstraint("expires_at > created_at", name="valid_expiry"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    idle_timeout_seconds: Mapped[int] = mapped_column(Integer)
    remembered: Mapped[bool] = mapped_column(Boolean, default=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    role_fingerprint: Mapped[str | None] = mapped_column(String(64))
    mfa_authenticated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A fresh Google re-authentication that one password-confirmed action may use (SRS-A-002).
    google_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthRateLimit(Base):
    __tablename__ = "auth_rate_limits"
    __table_args__ = (CheckConstraint("attempts > 0", name="positive_attempts"),)

    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer)


class AuthAuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            "action IN ('registered', 'login', 'logout', 'logout_all', "
            "'email_verified', 'password_reset', 'phone_verified', 'staff_provisioned', "
            "'mfa_setup_started', 'mfa_enrolled', 'mfa_backup_used', "
            "'staff_invited', 'staff_role_changed', 'mfa_reset', 'data_exported', "
            "'google_linked', 'google_unlinked')",
            name="valid_action",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuthChallenge(Base):
    __tablename__ = "auth_challenges"
    __table_args__ = (
        CheckConstraint("purpose IN ('verify_email', 'reset_password')", name="valid_purpose"),
        CheckConstraint("expires_at > created_at", name="valid_expiry"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    purpose: Mapped[str] = mapped_column(String(20))
    email: Mapped[str] = mapped_column(String(254))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PhoneChallenge(Base):
    __tablename__ = "phone_challenges"
    __table_args__ = (
        CheckConstraint("attempts BETWEEN 0 AND 5", name="bounded_attempts"),
        CheckConstraint("expires_at > created_at", name="valid_expiry"),
        CheckConstraint("phone ~ '^\\+[1-9][0-9]{7,14}$'", name="canonical_phone"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="CASCADE")
    )
    phone: Mapped[str] = mapped_column(String(16))
    code_digest: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StaffInvite(Base):
    __tablename__ = "staff_invites"
    __table_args__ = (CheckConstraint("expires_at > created_at", name="valid_expiry"),)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Invited through the app: the person chooses their password during setup (F28).
    choose_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class StaffMfa(Base):
    __tablename__ = "staff_mfa"
    __table_args__ = (CheckConstraint("setup_attempts BETWEEN 0 AND 5", name="bounded_attempts"),)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    secret_ciphertext: Mapped[str] = mapped_column(Text)
    enrollment_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    setup_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="SET NULL")
    )
    enrollment_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_counter: Mapped[int | None] = mapped_column(BigInteger)
    setup_attempts: Mapped[int] = mapped_column(Integer, default=0)


class MfaBackupCode(Base):
    __tablename__ = "mfa_backup_codes"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountClosureRequest(Base):
    __tablename__ = "account_closure_requests"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set once the retention job anonymises the account; reopening is then impossible.
    anonymised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountLifecycleEvent(Base):
    __tablename__ = "account_lifecycle_events"
    __table_args__ = (
        CheckConstraint(
            "action IN ('suspended', 'reactivated', 'closure_requested', "
            "'closure_cancelled', 'anonymised')",
            name="valid_action",
        ),
        CheckConstraint(
            "(action IN ('closure_requested', 'closure_cancelled') "
            "AND reason = 'user_requested') OR "
            "(action = 'anonymised' AND reason = 'retention_schedule') OR "
            "(action IN ('suspended', 'reactivated') "
            "AND reason IN ('security_review', 'policy_review'))",
            name="valid_reason",
        ),
        CheckConstraint("version > 0", name="positive_version"),
        UniqueConstraint("user_id", "version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    action: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExternalIdentity(Base):
    """A Google account explicitly linked to one ordinary account (SRS-A-002).

    Matched by Google's stable subject, never by email, so accounts are never merged
    silently. No Google tokens are stored.
    """

    __tablename__ = "external_identities"
    __table_args__ = (
        CheckConstraint("provider = 'google'", name="valid_provider"),
        UniqueConstraint("provider", "subject", name="uq_external_identities_provider_subject"),
        UniqueConstraint("user_id", "provider", name="uq_external_identities_user_provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(16))
    subject: Mapped[str] = mapped_column(String(255))
    email_at_link: Mapped[str] = mapped_column(String(254))
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class GoogleAttempt(Base):
    """One single-use Google sign-in, connection or confirmation, valid for 10 minutes."""

    __tablename__ = "google_attempts"
    __table_args__ = (
        CheckConstraint("purpose IN ('sign_in', 'link', 'confirm')", name="valid_purpose"),
        CheckConstraint("expires_at > created_at", name="valid_expiry"),
        CheckConstraint(
            "(purpose = 'sign_in') = (session_id IS NULL AND user_id IS NULL)",
            name="session_for_signed_in_purposes",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    state_hash: Mapped[str] = mapped_column(String(64), unique=True)
    nonce: Mapped[str] = mapped_column(String(64))
    code_verifier: Mapped[str] = mapped_column(String(128))
    purpose: Mapped[str] = mapped_column(String(16))
    goal: Mapped[str | None] = mapped_column(String(32))
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
