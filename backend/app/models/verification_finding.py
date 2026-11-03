"""Versioned preliminary observations; no approved outcome or publication authority."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class VerificationFinding(Base):
    __tablename__ = "verification_findings"
    __table_args__ = (
        CheckConstraint("version BETWEEN 1 AND 256", name="bounded_version"),
        CheckConstraint(
            "category IN ('identity','letting_authority','photo_location','property_visit')",
            name="category",
        ),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("properties.id", ondelete="RESTRICT"), primary_key=True
    )
    category: Mapped[str] = mapped_column(String(20), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    digest: Mapped[str] = mapped_column(String(64))


class VerificationFindingEvent(Base):
    __tablename__ = "verification_finding_events"
    __table_args__ = (
        UniqueConstraint("property_id", "category", "version"),
        ForeignKeyConstraint(
            ["property_id", "category"],
            ["verification_findings.property_id", "verification_findings.category"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["property_id", "review_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["property_id", "assignment_version"],
            [
                "verification_assignment_events.property_id",
                "verification_assignment_events.version",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "version BETWEEN 1 AND 256 AND review_version > 0 AND assignment_version > 0",
            name="versions",
        ),
        CheckConstraint(
            "action IN ('draft','submitted','withdrawn','cancelled','accepted','returned')",
            name="action",
        ),
        CheckConstraint(
            (
                "owner_id <> verifier_id AND (action IN ('cancelled','accepted','returned') OR "
                "actor_id=verifier_id) AND (action NOT IN ('accepted','returned') OR (actor_id <> "
                "verifier_id AND actor_id <> owner_id))"
            ),
            name="actors",
        ),
        CheckConstraint(
            (
                "(action='returned' AND return_reason IN ('source_unclear','wrong_source',"
                "'outcome_unsupported','new_visit_needed') AND review_grant_id IS NULL AND "
                "review_visit_grant_id IS NULL) OR (action='accepted' AND return_reason IS NULL "
                "AND (review_grant_id IS NULL OR grant_id IS NOT NULL) AND "
                "(review_visit_grant_id IS NULL OR visit_grant_id IS NOT NULL) AND "
                "((outcome='not_established' AND "
                "review_grant_id IS NULL AND review_visit_grant_id IS NULL) OR "
                "(outcome<>'not_established' AND (review_grant_id IS NULL) <> "
                "(review_visit_grant_id IS NULL)))) OR (action NOT IN ('accepted','returned') AND "
                "return_reason IS NULL AND review_grant_id IS NULL AND review_visit_grant_id IS "
                "NULL)"
            ),
            name="review_shape",
        ),
        CheckConstraint("expires_at > observed_at AND created_at >= observed_at", name="dates"),
        CheckConstraint(
            (
                "(version=1 AND previous_digest IS NULL) OR (version>1 AND previous_digest IS NOT "
                "NULL)"
            ),
            name="history_link",
        ),
        CheckConstraint(
            (
                "digest ~ '^[0-9a-f]{64}$' AND context_digest ~ '^[0-9a-f]{64}$' AND policy_digest "
                "~ '^[0-9a-f]{64}$' AND (previous_digest IS NULL OR previous_digest ~ "
                "'^[0-9a-f]{64}$')"
            ),
            name="digests",
        ),
        CheckConstraint(
            (
                "(outcome='not_established' AND grant_id IS NULL AND visit_grant_id IS NULL AND "
                "binding_digest IS NULL AND NOT attested AND reason IN "
                "('evidence_missing','unable_to_review','visit_pending')) OR (outcome IN "
                "('supports_review','inconsistent') AND (grant_id IS NULL) <> (visit_grant_id IS "
                "NULL) AND binding_digest IS NOT NULL AND binding_digest ~ '^[0-9a-f]{64}$' AND "
                "attested AND ((outcome='supports_review' AND reason='review_observation') OR "
                "(outcome='inconsistent' AND reason='evidence_conflict')))"
            ),
            name="outcome_source",
        ),
        CheckConstraint(
            (
                "(category='property_visit' AND grant_id IS NULL) OR (category<>'property_visit' "
                "AND reason<>'visit_pending' AND visit_grant_id IS NULL)"
            ),
            name="visit_boundary",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(index=True)
    category: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer)
    review_version: Mapped[int] = mapped_column(Integer)
    assignment_version: Mapped[int] = mapped_column(Integer)
    context_digest: Mapped[str] = mapped_column(String(64))
    policy_version: Mapped[int] = mapped_column(
        ForeignKey("evidence_policy_revisions.version", ondelete="RESTRICT")
    )
    policy_digest: Mapped[str] = mapped_column(String(64))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    verifier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    grant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evidence_access_grants.id", ondelete="RESTRICT")
    )
    visit_grant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("visit_photo_access_grants.id", ondelete="RESTRICT")
    )
    review_grant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evidence_access_grants.id", ondelete="RESTRICT")
    )
    review_visit_grant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("visit_photo_access_grants.id", ondelete="RESTRICT")
    )
    return_reason: Mapped[str | None] = mapped_column(String(24))
    binding_digest: Mapped[str | None] = mapped_column(String(64))
    attested: Mapped[bool] = mapped_column(Boolean)
    action: Mapped[str] = mapped_column(String(12))
    outcome: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(24))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    previous_digest: Mapped[str | None] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
